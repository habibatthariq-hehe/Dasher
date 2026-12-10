import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..core.config import AgentSettings
from .wireguard_config import parse_wg

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
RECENT_HANDSHAKE_SECONDS = 180
SIZE_UNITS = {"B": 1, "KIB": 1024, "MIB": 1024 ** 2, "GIB": 1024 ** 3, "TIB": 1024 ** 4}
AGE_UNITS = {"day": 86400, "hour": 3600, "minute": 60, "second": 1}


def _run(argv: list[str], timeout: float = 3, input: str | None = None) -> subprocess.CompletedProcess[str] | None:
    executable = shutil.which(argv[0])
    if executable is None:
        return None
    try:
        return subprocess.run(
            [executable, *argv[1:]],
            input=input,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=COMMAND_ENV,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _parse_size(value: str) -> int:
    match = re.fullmatch(r"([\d.]+)\s*([A-Za-z]*)", value.strip())
    if not match:
        return 0
    amount = float(match.group(1))
    unit = match.group(2).upper() or "B"
    return int(amount * SIZE_UNITS.get(unit, 1))


def _handshake(value: str, now: datetime) -> tuple[str | None, int | None]:
    if "ago" not in value:
        return None, None
    parts = re.findall(r"(\d+)\s*(day|hour|minute|second)s?", value)
    seconds = sum(int(amount) * AGE_UNITS[unit] for amount, unit in parts)
    return (now - timedelta(seconds=seconds)).isoformat(), seconds


def _parse_wg_show(text: str, now: datetime) -> tuple[list[dict], list[dict]]:
    interfaces: list[dict] = []
    peers: list[dict] = []
    current_interface: dict | None = None
    current_peer: dict | None = None

    for raw in text.splitlines():
        line = raw.strip()
        if raw.startswith("interface:"):
            current_interface = {
                "name": raw.split(":", 1)[1].strip(),
                "public_key": None,
                "listen_port": 0,
                "private_key_present": False,
                "peers": [],
            }
            interfaces.append(current_interface)
            current_peer = None
            continue
        if line.startswith("peer:"):
            current_peer = {
                "public_key": line.split(":", 1)[1].strip(),
                "interface": current_interface["name"] if current_interface else None,
                "endpoint": None,
                "allowed_ips": [],
                "persistent_keepalive": None,
                "last_handshake": None,
                "handshake_age": None,
                "rx_bytes": 0,
                "tx_bytes": 0,
            }
            if current_interface is not None:
                current_interface["peers"].append(current_peer)
            peers.append(current_peer)
            continue
        if not raw[:1].isspace() or ":" not in line:
            continue
        key, value = (part.strip() for part in line.split(":", 1))

        if current_peer is not None and key in (
            "endpoint",
            "allowed ips",
            "latest handshake",
            "transfer",
            "persistent keepalive",
        ):
            if key == "endpoint":
                current_peer["endpoint"] = value or None
            elif key == "allowed ips":
                current_peer["allowed_ips"] = [item.strip() for item in value.split(",") if item.strip()]
            elif key == "latest handshake":
                current_peer["last_handshake"], current_peer["handshake_age"] = _handshake(value, now)
            elif key == "transfer":
                transfer = re.match(r"(.+?) received,\s*(.+?) sent", value)
                if transfer:
                    current_peer["rx_bytes"] = _parse_size(transfer.group(1))
                    current_peer["tx_bytes"] = _parse_size(transfer.group(2))
            else:
                keepalive = re.search(r"every\s+(\d+)", value)
                current_peer["persistent_keepalive"] = int(keepalive.group(1)) if keepalive else None
            continue

        if current_interface is None:
            continue
        if key == "public key":
            current_interface["public_key"] = value or None
        elif key == "listening port":
            port = re.search(r"\d+", value)
            current_interface["listen_port"] = int(port.group()) if port else 0
        elif key == "private key":
            # Only the presence flag is kept. No key material leaves the agent.
            current_interface["private_key_present"] = value != "(absent)"

    for interface in interfaces:
        interface.pop("peers", None)
    return interfaces, peers


def _ip_address_data() -> dict[str, dict]:
    result = _run(["ip", "-j", "addr", "show"])
    if result is None:
        return {}
    try:
        rows = json.loads(result.stdout or "[]")
    except ValueError:
        return {}
    details: dict[str, dict] = {}
    for row in rows:
        name = row.get("ifname")
        if not isinstance(name, str):
            continue
        address = None
        for item in row.get("addr_info", []):
            if item.get("family") == "inet" and item.get("local"):
                address = f"{item['local']}/{item.get('prefixlen', 0)}"
                break
        if address is None:
            for item in row.get("addr_info", []):
                if item.get("family") == "inet6" and item.get("scope") == "global" and item.get("local"):
                    address = f"{item['local']}/{item.get('prefixlen', 0)}"
                    break
        details[name] = {
            "address": address,
            "mtu": int(row.get("mtu") or 0),
            "up": "UP" in (row.get("flags") or []),
        }
    return details


def _ip_routes() -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple] = set()
    for argv in (["ip", "-j", "route", "show"], ["ip", "-6", "-j", "route", "show"]):
        result = _run(argv)
        if result is None:
            continue
        try:
            parsed = json.loads(result.stdout or "[]")
        except ValueError:
            continue
        for row in parsed if isinstance(parsed, list) else []:
            if not isinstance(row, dict):
                continue
            key = (row.get("dst"), row.get("dev"), row.get("metric"), row.get("via"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    return rows


def _norm_dest(destination: str) -> str:
    if destination == "default":
        return destination
    try:
        network = ipaddress.ip_network(destination, strict=False)
    except ValueError:
        return destination
    if network.prefixlen == network.max_prefixlen:
        return str(network.network_address)
    return str(network)


def _resource_usage() -> tuple[float | None, float | None]:
    cpu = None
    try:
        load = float(Path("/proc/loadavg").read_text(encoding="utf-8").split()[0])
        cpu = round(min(100.0, load / max(1, os.cpu_count() or 1) * 100), 1)
    except (OSError, ValueError, IndexError):
        pass

    memory = None
    try:
        values = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            key, separator, rest = line.partition(":")
            if separator:
                values[key] = int(rest.split()[0])
        total = values.get("MemTotal", 0)
        available = values.get("MemAvailable", values.get("MemFree", 0))
        if total:
            memory = round((total - available) / total * 100, 1)
    except (OSError, ValueError, IndexError):
        pass
    return cpu, memory


def _egress_ip() -> str | None:
    result = _run(["ip", "route", "get", "1.1.1.1"])
    if result is None or result.returncode != 0:
        return None
    tokens = (result.stdout or "").split()
    if "src" in tokens:
        index = tokens.index("src")
        if index + 1 < len(tokens):
            return tokens[index + 1]
    return None


def _disk_configs(settings: object) -> dict[str, dict]:
    directory = Path(getattr(settings, "wireguard_dir", None) or os.getenv("DASHER_WIREGUARD_DIR") or "/etc/wireguard")
    try:
        paths = sorted(directory.glob("*.conf"))
    except OSError:
        return {}
    configs: dict[str, dict] = {}
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
            parsed = parse_wg(text)
        except (OSError, ValueError):
            continue
        section = parsed.find_interface()
        if section is None:
            continue

        def _int_or_zero(raw):
            try:
                return int(raw) if raw else 0
            except (TypeError, ValueError):
                return 0

        sidecar: dict = {}
        try:
            loaded = json.loads((directory / f"{path.stem}.dasher.json").read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                sidecar = loaded
        except (OSError, ValueError):
            sidecar = {}
        sidecar_routes = sidecar.get("routes") if isinstance(sidecar.get("routes"), list) else []
        configs[path.stem] = {
            "address": section.get("Address"),
            "listen_port": _int_or_zero(section.get("ListenPort")),
            "mtu": _int_or_zero(section.get("MTU")),
            "routing_enabled": bool(sidecar.get("routing_enabled", False)),
            "nat6": bool(sidecar.get("nat6", False)),
            "boot_persistent": bool(sidecar.get("boot_persistent", True)),
            "routes": [r for r in sidecar_routes if isinstance(r, str)],
            "private_key": section.get("PrivateKey") or "",
            "peers": [
                {
                    "public_key": peer.public_key,
                    "name": peer.name,
                    "endpoint": peer.endpoint,
                    "allowed_ips": peer.allowed_ips,
                    "persistent_keepalive": peer.persistent_keepalive,
                }
                for peer in parsed.peers()
                if peer.public_key
            ],
            "managed_routes": {(dev, _norm_dest(dst)) for dst, dev in re.findall(r"ip route replace (\S+) dev (\S+)", text)},
            "boot_persistent_applied": (
                directory.parent / "systemd/system/multi-user.target.wants" / f"wg-quick@{path.stem}.service"
            ).is_symlink(),
        }
    return configs


def _disk_public_key(private_key: str) -> str | None:
    if not private_key:
        return None
    result = _run(["wg", "pubkey"], input=private_key + "\n")
    if result is None or result.returncode != 0:
        return None
    return (result.stdout or "").strip() or None


def _resolver_count() -> int | None:
    try:
        text = Path("/etc/resolv.conf").read_text(encoding="utf-8")
    except OSError:
        return None
    return sum(1 for line in text.splitlines() if line.strip().startswith("nameserver "))


def snapshot(settings: AgentSettings) -> dict:
    now = datetime.now(timezone.utc)
    wg = _run(["wg", "show", "all"])
    available = wg is not None and wg.returncode == 0
    reason = None
    if wg is None:
        reason = "WireGuard tooling is not installed"
    elif wg.returncode != 0:
        reason = (wg.stderr.strip() or "wg show failed")[:300]

    raw_interfaces, raw_peers = _parse_wg_show(wg.stdout, now) if available else ([], [])
    disk_configs = _disk_configs(settings) if available else {}
    link_data = _ip_address_data() if available else {}
    raw_routes = _ip_routes() if available else []
    hostname = socket.gethostname()
    core_id = hostname
    cpu_percent, memory_percent = _resource_usage() if available else (None, None)

    egress_ip_value = _egress_ip() if available else None
    interfaces = []
    for item in raw_interfaces:
        name = item["name"]
        link = link_data.get(name, {})
        peers = [peer for peer in raw_peers if peer["interface"] == name]
        disk_entry = disk_configs.get(name, {})
        interfaces.append({
            "interface_id": name,
            "name": name,
            "core_id": core_id,
            "state": "up" if link.get("up") else "unknown" if name not in link_data else "down",
            "listen_port": item["listen_port"],
            "address": link.get("address"),
            "private_key_status": "present" if item["private_key_present"] else "absent",
            "public_key": item["public_key"],
            "mtu": link.get("mtu", 0),
            "peer_count": len(peers),
            "rx_bytes": sum(peer["rx_bytes"] for peer in peers),
            "tx_bytes": sum(peer["tx_bytes"] for peer in peers),
            "routing_enabled": bool(disk_entry.get("routing_enabled", False)),
            "nat6": bool(disk_entry.get("nat6", False)),
            "boot_persistent": bool(disk_entry.get("boot_persistent", True)),
            "boot_persistent_applied": bool(disk_entry.get("boot_persistent_applied", False)),
            "routes": list(disk_entry.get("routes", [])),
            "egress_ip": egress_ip_value,
        })

    tunnels = []
    formatted_peers = []
    disk_peer_names = {
        (iface_name, peer["public_key"]): peer["name"]
        for iface_name, entry in disk_configs.items()
        for peer in entry["peers"]
        if peer.get("name")
    }
    for peer in raw_peers:
        handshake_age = peer["handshake_age"]
        if handshake_age is None:
            state = "never_connected"
        elif handshake_age <= RECENT_HANDSHAKE_SECONDS:
            state = "connected"
        else:
            state = "disconnected"
        formatted_peers.append({
            "peer_id": peer["public_key"],
            "name": disk_peer_names.get((peer["interface"], peer["public_key"])) or f"peer-{peer['public_key'][:8]}",
            "tunnel_id": f"tunnel-{peer['interface']}",
            "public_key": peer["public_key"],
            "endpoint": peer["endpoint"],
            "allowed_ips": peer["allowed_ips"],
            "persistent_keepalive": peer["persistent_keepalive"],
            "state": state,
            "last_handshake": peer["last_handshake"],
            "handshake_age": peer["handshake_age"],
            "rx_bytes": peer["rx_bytes"],
            "tx_bytes": peer["tx_bytes"],
            "routes": peer["allowed_ips"],
        })

    live_interface_names = {item["name"] for item in raw_interfaces}
    live_peer_keys = {(peer["interface"], peer["public_key"]) for peer in raw_peers}
    for iface_name, entry in disk_configs.items():
        for peer in entry["peers"]:
            if (iface_name, peer["public_key"]) in live_peer_keys:
                continue
            formatted_peers.append({
                "peer_id": peer["public_key"],
                "name": peer.get("name") or f"peer-{peer['public_key'][:8]}",
                "tunnel_id": f"tunnel-{iface_name}",
                "public_key": peer["public_key"],
                "endpoint": peer["endpoint"],
                "allowed_ips": peer["allowed_ips"],
                "persistent_keepalive": peer["persistent_keepalive"],
                "state": "never_connected",
                "last_handshake": None,
                "handshake_age": None,
                "rx_bytes": 0,
                "tx_bytes": 0,
                "routes": peer["allowed_ips"],
            })
        if iface_name not in live_interface_names:
            interfaces.append({
                "interface_id": iface_name,
                "name": iface_name,
                "core_id": core_id,
                "state": "down",
                "listen_port": entry["listen_port"],
                "address": entry["address"],
                "private_key_status": "present" if entry["private_key"] else "absent",
                "public_key": _disk_public_key(entry["private_key"]),
                "mtu": entry["mtu"],
                "peer_count": len(entry["peers"]),
                "rx_bytes": 0,
                "tx_bytes": 0,
                "routing_enabled": entry["routing_enabled"],
                "nat6": entry["nat6"],
                "boot_persistent": entry["boot_persistent"],
                "boot_persistent_applied": entry["boot_persistent_applied"],
                "routes": entry["routes"],
                "egress_ip": egress_ip_value,
            })

    union_interface_names = [item["name"] for item in raw_interfaces] + [
        name for name in disk_configs if name not in live_interface_names
    ]
    for name in union_interface_names:
        tunnel_peers = [peer for peer in formatted_peers if peer["tunnel_id"] == f"tunnel-{name}"]
        connected = [peer for peer in tunnel_peers if peer["state"] == "connected"]
        if not tunnel_peers:
            state = "inactive"
        elif connected:
            state = "active"
        else:
            state = "pending"
        endpoints = {peer["endpoint"] for peer in tunnel_peers if peer["endpoint"]}
        tunnels.append({
            "tunnel_id": f"tunnel-{name}",
            "name": name,
            "core_id": core_id,
            "state": state,
            "local_interface": name,
            "remote_endpoint": next(iter(endpoints)) if len(endpoints) == 1 else None,
            "peers": tunnel_peers,
            "rx_bytes": sum(peer["rx_bytes"] for peer in tunnel_peers),
            "tx_bytes": sum(peer["tx_bytes"] for peer in tunnel_peers),
            "last_handshake": max(
                (peer["last_handshake"] for peer in tunnel_peers if peer["last_handshake"]),
                default=None,
            ),
        })

    managed_routes = set()
    for entry in disk_configs.values():
        managed_routes.update(entry["managed_routes"])
    routes = []
    for item in raw_routes:
        device = item.get("dev")
        if device not in set(union_interface_names):
            continue
        destination = item.get("dst") or "default"
        metric = int(item.get("metric") or 0)
        routes.append({
            "route_id": f"{device}:{destination}:{metric}",
            "destination": destination,
            "gateway": item.get("via"),
            "interface": device,
            "core_id": core_id,
            "metric": metric,
            "state": "active" if link_data.get(device, {}).get("up") else "inactive",
            "is_primary": destination == "default",
            "managed": (device, _norm_dest(destination)) in managed_routes,
        })

    cores = []
    if available:
        cores.append({
            "core_id": core_id,
            "name": hostname,
            "role": "member",
            "endpoint_type": "unknown",
            "endpoint_address": None,
            "endpoint_port": None,
            "provider": None,
            "location": None,
            "state": "online",
            "capabilities": ["wireguard"],
            "last_seen": now.isoformat(),
            "cpu_percent": cpu_percent,
            "memory_percent": memory_percent,
            "interfaces": interfaces,
            "tunnels": tunnels,
        })

    nodes = []
    links = []
    if cores:
        nodes.append({
            "node_id": core_id,
            "label": hostname,
            "type": "core",
            "state": "online",
            "x": 120,
            "y": 300,
            "core_id": core_id,
        })
        for index, peer in enumerate(formatted_peers):
            peer_node = f"peer:{peer['peer_id']}"
            nodes.append({
                "node_id": peer_node,
                "label": peer["name"],
                "type": "peer",
                "state": peer["state"] if peer["state"] != "never_connected" else "offline",
                "x": 420 + (index // 6) * 180,
                "y": 60 + (index % 6) * 90,
            })
            links.append({
                "link_id": f"link:{core_id}:{peer['peer_id']}",
                "source": core_id,
                "target": peer_node,
                "state": "up" if peer["state"] == "connected" else "down",
                "type": "site_to_core",
            })

    active_interfaces = sum(1 for interface in interfaces if interface["state"] == "up")
    active_routes = sum(1 for route in routes if route["state"] == "active")
    resolvers = _resolver_count()
    alerts = []
    if reason:
        alerts.append({
            "alert_id": "wireguard-unavailable",
            "severity": "critical",
            "message": reason,
            "created_at": now.isoformat(),
        })
    for interface in interfaces:
        if interface["state"] == "down":
            alerts.append({
                "alert_id": f"interface-down:{interface['name']}",
                "severity": "warning",
                "message": f"Interface {interface['name']} is down",
                "core_id": core_id,
                "created_at": now.isoformat(),
            })

    if not interfaces:
        routing_health = "unknown"
    elif active_routes and active_routes == len(routes):
        routing_health = "healthy"
    elif active_routes:
        routing_health = "degraded"
    else:
        routing_health = "unhealthy"
    # A configured system resolver is the only DNS signal read here, not reachability.
    dns_health = "unhealthy" if resolvers == 0 else "unknown"

    return {
        "available": available,
        "reason": reason,
        "egress_ip": egress_ip_value,
        "cores": cores,
        "interfaces": interfaces,
        "tunnels": tunnels,
        "peers": formatted_peers,
        "routes": routes,
        "topology": {
            "topology_type": "hub_spoke" if len(cores) == 1 else "custom",
            "nodes": nodes,
            "links": links,
        },
        "failover": {
            "state": "unknown",
            "primary_core": None,
            "secondary_core": None,
            "failover_history": [],
        },
        "dashboard": {
            "total_cores": len(cores),
            "online_cores": sum(1 for core in cores if core["state"] == "online"),
            "offline_cores": sum(1 for core in cores if core["state"] == "offline"),
            "active_interfaces": active_interfaces,
            "inactive_interfaces": len(interfaces) - active_interfaces,
            "active_tunnels": sum(1 for tunnel in tunnels if tunnel["state"] == "active"),
            "inactive_tunnels": sum(1 for tunnel in tunnels if tunnel["state"] != "active"),
            "total_peers": len(formatted_peers),
            "connected_peers": sum(1 for peer in formatted_peers if peer["state"] == "connected"),
            "rx_bytes": sum(interface["rx_bytes"] for interface in interfaces),
            "tx_bytes": sum(interface["tx_bytes"] for interface in interfaces),
            "dns_health": dns_health,
            "routing_health": routing_health,
            "inter_core_connectivity": "unknown",
            "alerts": alerts,
        },
    }
