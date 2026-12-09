"""Safe WireGuard-native CRUD helpers for WireRouter. No secrets are returned; no arbitrary shell."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import stat
import tempfile
import threading
from pathlib import Path

from ..ipc.protocol import AgentError
from . import wireguard
from . import wirerouter_datapath as datapath
from .wireguard_config import backup, parse_wg, restore, write_atomic  # noqa: F401

KEY_RE = re.compile(r"^[A-Za-z0-9+/]{43}=$")
IFACE_RE = re.compile(r"^[A-Za-z0-9_=+.-]{1,15}$")
RESERVED_INTERFACES = {"all", "default"}
DEFAULT_WIREGUARD_DIR = "/etc/wireguard"

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _iface_lock(name: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(name, threading.RLock())


# ---------------------------------------------------------------- validation
def validate_interface_name(name: object) -> str:
    if not isinstance(name, str) or not name:
        raise ValueError("interface name is required")
    if not IFACE_RE.fullmatch(name):
        raise ValueError("invalid interface name (1-15 chars, [A-Za-z0-9_=+.-], no '/', no spaces)")
    if any(c in name for c in ("\n", "\r", "#", " ")):
        raise ValueError("invalid interface name")
    if ".." in name or name.startswith("."):
        raise ValueError("invalid interface name")
    if name.lower() in RESERVED_INTERFACES:
        raise ValueError("interface name is reserved")
    return name


def validate_key(key: object, label: str) -> str:
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        raise ValueError(f"invalid {label}: expected base64 WireGuard key (44 chars, ending '=')")
    # WireGuard keys are base64-encoded 32-byte values; reject bad padding/trailing bits + wrong length.
    import base64
    try:
        decoded = base64.b64decode(key, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError(f"invalid {label}: not valid base64") from exc
    if len(decoded) != 32:
        raise ValueError(f"invalid {label}: expected 32-byte WireGuard key")
    return key


def validate_optional_key(key: object, label: str) -> str | None:
    if key is None or key == "":
        return None
    return validate_key(key, label)


def validate_cidr(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} is required")
    try:
        ipaddress.ip_network(value, strict=False)
    except ValueError as exc:
        raise ValueError(f"invalid {label}: {value!r}") from exc
    return value


def validate_address(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} is required")
    parts = [part.strip() for part in value.split(",")]
    if not parts or any(not part for part in parts):
        raise ValueError(f"invalid {label}: {value!r}")
    for part in parts:
        if "/" not in part:
            raise ValueError(f"invalid {label}: require CIDR prefix (e.g. 10.0.0.1/24)")
        try:
            ipaddress.ip_interface(part)
        except ValueError as exc:
            raise ValueError(f"invalid {label}: {value!r}") from exc
    return ", ".join(parts)


def validate_allowed_ips(values: object) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, list):
        raise ValueError("allowed_ips must be a list of CIDR strings")
    result = []
    for item in values:
        result.append(validate_cidr(item, "allowed_ips entry"))
    return result


def validate_port(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("listen_port must be an integer")
    if not (1 <= value <= 65535):
        raise ValueError("listen_port must be 1-65535")
    return value


def validate_keepalive(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("persistent_keepalive must be an integer 0-65535")
    if not (0 <= value <= 65535):
        raise ValueError("persistent_keepalive must be 0-65535")
    return value


def validate_mtu(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("mtu must be an integer")
    if not (1 <= value <= 65535):
        raise ValueError("mtu must be 1-65535")
    return value


def validate_endpoint(value: object) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("endpoint must be a string host:port")
    text = value.strip()
    if text.startswith("["):  # [ipv6]:port
        host, sep, port = text.rpartition("]:")
        if not sep:
            raise ValueError("invalid endpoint")
        host = host.lstrip("[")
        port_s = port
    else:
        host, sep, port_s = text.rpartition(":")
        if not sep or not host:
            raise ValueError("endpoint must be host:port")
    try:
        port = int(port_s)
    except ValueError as exc:
        raise ValueError("endpoint port must be an integer") from exc
    if not (1 <= port <= 65535):
        raise ValueError("endpoint port must be 1-65535")
    if not host:
        raise ValueError("endpoint host is required")
    if any(c.isspace() or c == "#" for c in host) or any(c in host for c in ("\n", "\r")):
        raise ValueError("endpoint host must not contain whitespace or '#'")
    return text


# ---------------------------------------------------------------- settings
def wireguard_dir(settings: object) -> str:
    return getattr(settings, "wireguard_dir", None) or os.getenv("DASHER_WIREGUARD_DIR") or DEFAULT_WIREGUARD_DIR


def conf_path(settings: object, interface: str) -> Path:
    validate_interface_name(interface)
    return Path(wireguard_dir(settings)) / f"{interface}.conf"


# ---------------------------------------------------------------- datapath
def _sidecar_path(settings: object, interface: str) -> Path:
    return Path(wireguard_dir(settings)) / f"{interface}.dasher.json"


def _read_sidecar(settings: object, interface: str) -> dict:
    try:
        data = json.loads(_sidecar_path(settings, interface).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_sidecar(settings: object, interface: str, data: dict) -> None:
    write_atomic(_sidecar_path(settings, interface), json.dumps(data, sort_keys=True) + "\n", mode=0o600)


def _collect_managed_interfaces(settings: object) -> list[dict]:
    interfaces: list[dict] = []
    directory = Path(wireguard_dir(settings))
    if not directory.is_dir():
        return interfaces
    for conf in sorted(directory.glob("*.conf")):
        name = conf.stem
        try:
            validate_interface_name(name)
            parsed = parse_wg(conf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        section = parsed.find_interface()
        address = section.get("Address") if section else None
        sidecar = _read_sidecar(settings, name)
        routes = sidecar.get("routes") if isinstance(sidecar.get("routes"), list) else []
        interfaces.append({
            "name": name,
            "address": address,
            "routing_enabled": bool(sidecar.get("routing_enabled", False)),
            "nat6": bool(sidecar.get("nat6", False)),
            "boot_persistent": bool(sidecar.get("boot_persistent", True)),
            "routes": [r for r in routes if isinstance(r, str)],
        })
    return interfaces


def _default_egress() -> str | None:
    result = wireguard._run(["ip", "route", "show", "default"])
    if result is None or result.returncode != 0 or not result.stdout.strip():
        return None
    tokens = result.stdout.split()
    if "dev" in tokens:
        index = tokens.index("dev")
        if index + 1 < len(tokens):
            return tokens[index + 1]
    return None


def _run_checked(argv: list[str]) -> None:
    result = wireguard._run(argv)
    if result is None:
        raise AgentError("internal_error", f"required command unavailable: {argv[0]}")
    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()[0][:200] if result.stderr else ""
        raise AgentError("internal_error", f"command failed: {argv[0]} {argv[1] if len(argv) > 1 else ''}".strip() + (f": {detail}" if detail else ""))


def _run_tolerant(argv: list[str]) -> None:
    wireguard._run(argv)


def _apply_datapath(settings: object) -> dict:
    interfaces = _collect_managed_interfaces(settings)
    routing = [i for i in interfaces if i["routing_enabled"]]
    egress = _default_egress() if routing else None
    ruleset = datapath.render_nft_ruleset(interfaces, egress)
    directory = Path(wireguard_dir(settings))
    ruleset_path = directory / datapath.RULESET_NAME

    if ruleset:
        tmp_path = directory / (datapath.RULESET_NAME + ".tmp")
        write_atomic(tmp_path, ruleset, mode=0o644)
        validation = wireguard._run(["nft", "-c", "-f", str(tmp_path)])
        if validation is None or validation.returncode != 0:
            tmp_path.unlink(missing_ok=True)
            raise AgentError("internal_error", "nftables ruleset validation failed")
        write_atomic(ruleset_path, ruleset, mode=0o644)
        tmp_path.unlink(missing_ok=True)
        _run_tolerant(["nft", "delete", "table", "inet", datapath.NFT_TABLE])
        _run_checked(["nft", "-f", str(ruleset_path)])
    else:
        _run_tolerant(["nft", "delete", "table", "inet", datapath.NFT_TABLE])
        ruleset_path.unlink(missing_ok=True)

    queue_v4 = any(isinstance(n, ipaddress.IPv4Network) for i in routing for n in datapath.parse_networks(i.get("address")))
    queue_v6 = any(isinstance(n, ipaddress.IPv6Network) for i in routing for n in datapath.parse_networks(i.get("address")))
    sysctl_path = Path(getattr(settings, "sysctl_conf", None) or "/etc/sysctl.d/99-dasher-wirerouter.conf")
    write_atomic(sysctl_path, datapath.render_sysctl_dropin(queue_v4, queue_v6), mode=0o644)
    _run_checked(["sysctl", "-w", f"net.ipv4.ip_forward={1 if queue_v4 else 0}"])
    _run_checked(["sysctl", "-w", f"net.ipv6.conf.all.forwarding={1 if queue_v6 else 0}"])

    for iface in routing:
        for route in iface["routes"]:
            _run_checked(["ip", "route", "replace", route, "dev", iface["name"]])

    return {
        "egress": egress,
        "forward_v4": queue_v4,
        "forward_v6": queue_v6,
        "interfaces": [i["name"] for i in routing],
        "ruleset_path": str(ruleset_path) if ruleset else None,
    }


def _remove_managed_hooks(settings: object, interface: str) -> None:
    conf = conf_path(settings, interface)
    if not conf.exists():
        return
    original = conf.read_text(encoding="utf-8")
    stripped = datapath.strip_managed_hooks(original)
    if stripped != original:
        write_atomic(conf, stripped, mode=0o600)


# ---------------------------------------------------------------- keys
def genkey() -> tuple[str, str]:
    """Generate a WireGuard keypair. Returns (private, public). Private is stored, never returned by CRUD."""
    priv = wireguard._run(["wg", "genkey"])
    if priv is None or priv.returncode != 0 or not priv.stdout.strip():
        raise AgentError("internal_error", "wg genkey failed")
    private = priv.stdout.strip()
    pub = wireguard._run(["wg", "pubkey"], input=private + "\n")
    if pub is None or pub.returncode != 0 or not pub.stdout.strip():
        raise AgentError("internal_error", "wg pubkey failed")
    public = pub.stdout.strip()
    validate_key(private, "private key")
    validate_key(public, "public key")
    return private, public


# ---------------------------------------------------------------- safe apply
def _write_preserve(conf: Path, content: str) -> None:
    try:
        st = conf.stat()
        write_atomic(conf, content, mode=stat.S_IMODE(st.st_mode), uid=st.st_uid, gid=st.st_gid)
    except FileNotFoundError:
        write_atomic(conf, content, mode=0o600)


def _apply_syncconf(interface: str, conf_path: Path) -> None:
    strip = wireguard._run(["wg-quick", "strip", str(conf_path)])
    if strip is None or strip.returncode != 0:
        raise AgentError("internal_error", "wg-quick strip failed; config not applied")
    stripped = strip.stdout or ""
    fd, tmp = tempfile.mkstemp(prefix=".wgstrip-", dir=str(conf_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(stripped)
        result = wireguard._run(["wg", "syncconf", interface, tmp])
        if result is None or result.returncode != 0:
            raise AgentError("internal_error", "wg syncconf failed")
    finally:
        Path(tmp).unlink(missing_ok=True)


def _verify(interface: str) -> bool:
    result = wireguard._run(["wg", "show", interface])
    if result is None or result.returncode != 0:
        return False
    return bool((result.stdout or "").strip())  # non-empty read-back, not just exit code


def _run_ip(args: list[str]) -> None:
    result = wireguard._run(["ip", *args])
    if result is None or result.returncode != 0:
        raise AgentError("internal_error", f"ip {' '.join(args)} failed")


# ---------------------------------------------------------------- interface CRUD
def _public_from_private(private: str) -> str | None:
    result = wireguard._run(["wg", "pubkey"], input=private + "\n")
    if result is None or result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _interface_create_inner(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("name"))
    listen_port = validate_port(params.get("listen_port", 51820))
    address = params.get("address")
    if address is not None:
        address = validate_address(address, "address")
    mtu = validate_mtu(params.get("mtu"))
    conf = conf_path(settings, name)
    if conf.exists():
        raise AgentError("conflict", f"interface {name} already exists")

    private, public = genkey()
    lines = ["[Interface]", f"PrivateKey = {private}", f"ListenPort = {listen_port}", "SaveConfig = false"]
    if address:
        lines.append(f"Address = {address}")
    if mtu:
        lines.append(f"MTU = {mtu}")
    content = "\n".join(lines) + "\n"

    created_link = False
    try:
        write_atomic(conf, content, mode=0o600)
        _run_ip(["link", "add", "dev", name, "type", "wireguard"])
        created_link = True
        _apply_syncconf(name, conf)
        if address:
            _run_ip(["address", "add", address, "dev", name])
        link_args = ["link", "set", "dev", name]
        if mtu:
            link_args += ["mtu", str(mtu)]
        link_args.append("up")
        _run_ip(link_args)
        if not _verify(name):
            raise AgentError("internal_error", "wg verify failed after create")
    except Exception:
        # rollback: remove link + file, no partial persisted CRUD
        if created_link:
            wireguard._run(["ip", "link", "del", name])
        conf.unlink(missing_ok=True)
        raise

    return {
        "interface_id": name,
        "name": name,
        "public_key": public,
        "private_key_status": "present",
        "listen_port": listen_port,
        "address": address,
        "mtu": mtu,
        "created": True,
    }


def _interface_update_inner(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    conf = conf_path(settings, name)
    if not conf.exists():
        raise AgentError("not_found", f"interface {name} not found")
    listen_port = params.get("listen_port")
    if listen_port is not None:
        listen_port = validate_port(listen_port)
    address_provided = "address" in params
    address = params.get("address")
    if address is not None:
        address = validate_address(address, "address")
    mtu_provided = "mtu" in params
    mtu = validate_mtu(params.get("mtu"))


    original_text = conf.read_text(encoding="utf-8")
    backup_path = backup(conf)
    try:
        new_text = _render_update(original_text, name, listen_port, address_provided, address, mtu_provided, mtu)
        _write_preserve(conf, new_text)
        _apply_syncconf(name, conf)
        if address_provided:
            wireguard._run(["ip", "address", "flush", "dev", name])
            if address:
                _run_ip(["address", "add", address, "dev", name])
        if mtu_provided:
            link_args = ["link", "set", "dev", name] + (["mtu", str(mtu)] if mtu else []) + ["up"]
            _run_ip(link_args)
        if not _verify(name):
            raise AgentError("internal_error", "wg verify failed after update")
    except Exception:
        restore(backup_path, conf)
        try:
            _apply_syncconf(name, conf)  # restore runtime (wg) from backed-up config
            _restore_kernel_address_mtu(name, original_text)  # restore kernel Address/MTU
        except Exception:
            pass
        backup_path.unlink(missing_ok=True)
        raise
    backup_path.unlink(missing_ok=True)
    public = _public_from_private(_read_private_key(conf))
    return {
        "interface_id": name,
        "name": name,
        "public_key": public,
        "private_key_status": "present",
        "listen_port": listen_port if listen_port is not None else _read_listen_port(conf),
        "updated": True,
    }


def interface_create(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("name"))
    with _iface_lock(name):
        return _interface_create_inner(settings, params)


def interface_update(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    with _iface_lock(name):
        return _interface_update_inner(settings, params)


def interface_delete(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    with _iface_lock(name):
        return _interface_delete_inner(settings, params)

def _render_update(original_text, name, listen_port, address_provided, address, mtu_provided, mtu):
    from .wireguard_config import parse_wg
    cfg = parse_wg(original_text)
    section = cfg.find_interface()
    if section is None:
        raise AgentError("not_found", f"interface {name} not found")
    if listen_port is not None:
        section.set("ListenPort", str(listen_port))
    if address_provided:
        section.set("Address", address)
    if mtu_provided:
        section.set("MTU", None if mtu is None else str(mtu))
    return cfg.render()


def _read_private_key(conf: Path) -> str:
    from .wireguard_config import parse_wg
    section = parse_wg(conf.read_text(encoding="utf-8")).find_interface()
    return (section.get("PrivateKey") if section else None) or ""


def _read_listen_port(conf: Path) -> int | None:
    from .wireguard_config import parse_wg
    section = parse_wg(conf.read_text(encoding="utf-8")).find_interface()
    raw = section.get("ListenPort") if section else None
    try:
        return int(raw) if raw else None
    except ValueError:
        return None


def _interface_delete_inner(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    conf = conf_path(settings, name)
    if not conf.exists():
        raise AgentError("not_found", f"interface {name} not found")
    backup_path = backup(conf)
    # Safe delete: no `wg-quick down` (runs config hooks/shell + hardcodes /etc/wireguard). Use ip link del.
    try:
        result = wireguard._run(["ip", "link", "del", name])
        if result is None or result.returncode != 0:
            raise AgentError("internal_error", "ip link del failed")
        conf.unlink(missing_ok=True)
        if not _verify_link_removed(name):
            raise AgentError("internal_error", "interface still present after delete")
    except Exception:
        restore(backup_path, conf)
        _reapply_original(conf)  # restore runtime from backed-up config
        backup_path.unlink(missing_ok=True)
        raise
    backup_path.unlink(missing_ok=True)
    return {"interface_id": name, "name": name, "deleted": True}


def _verify_link_removed(name: str) -> bool:
    result = wireguard._run(["ip", "link", "show", name])
    if result is None:
        return True  # can't check; trust ip link del
    return result.returncode != 0


# ---------------------------------------------------------------- peer CRUD
def _load_conf(settings: object, interface: str) -> tuple[Path, "object", str]:
    from .wireguard_config import parse_wg

    name = validate_interface_name(interface)
    conf = conf_path(settings, name)
    if not conf.exists():
        raise AgentError("not_found", f"interface {name} not found")
    original = conf.read_text(encoding="utf-8")
    return conf, parse_wg(original), original


def _peer_create_inner(settings: object, params: dict) -> dict:
    from .wireguard_config import WgPeer

    interface = params.get("interface_id") or params.get("interface")
    conf, cfg, original = _load_conf(settings, interface)
    public_key = validate_key(params.get("public_key"), "public_key")
    preshared_key = validate_optional_key(params.get("preshared_key"), "preshared_key")
    endpoint = validate_endpoint(params.get("endpoint"))
    allowed_ips = validate_allowed_ips(params.get("allowed_ips", []))
    keepalive = validate_keepalive(params.get("persistent_keepalive"))
    name = params.get("name")
    if name is not None and (not isinstance(name, str) or any(c in name for c in ("\n", "\r", "#"))):
        raise ValueError("name must be a single-line string without '#'")
    if cfg.find_peer(public_key) is not None:
        raise AgentError("conflict", f"peer {public_key} already exists")

    peer = WgPeer(public_key=public_key, preshared_key=preshared_key, endpoint=endpoint,
                  allowed_ips=allowed_ips, persistent_keepalive=keepalive, name=name)
    backup_path = backup(conf)
    try:
        cfg.add_peer(peer)
        _write_preserve(conf, cfg.render())
        _apply_syncconf(conf.stem, conf)
        if not _verify(conf.stem):
            raise AgentError("internal_error", "wg verify failed after peer create")
    except Exception:
        try:
            restore(backup_path, conf)
            _reapply_original(conf)
        finally:
            backup_path.unlink(missing_ok=True)
        raise
    backup_path.unlink(missing_ok=True)
    return {
        "peer_id": public_key,
        "public_key": public_key,
        "interface_id": conf.stem,
        "tunnel_id": f"tunnel-{conf.stem}",
        "endpoint": endpoint,
        "allowed_ips": allowed_ips,
        "routes": allowed_ips,
        "persistent_keepalive": keepalive,
        "name": name,
        "created": True,
    }


def _peer_update_inner(settings: object, params: dict) -> dict:
    interface = params.get("interface_id") or params.get("interface")
    peer_id = params.get("peer_id") or params.get("public_key")
    conf, cfg, original = _load_conf(settings, interface)
    # public_key is immutable identity
    for immutable in ("public_key", "new_public_key"):
        if immutable in params and params[immutable] is not None and params[immutable] != peer_id:
            raise ValueError("public_key is immutable; delete + recreate the peer to change key")
    peer_id = validate_key(peer_id, "peer_id")
    if cfg.find_peer(peer_id) is None:
        raise AgentError("not_found", f"peer {peer_id} not found")

    fields: dict = {}
    if "endpoint" in params:
        fields["endpoint"] = validate_endpoint(params["endpoint"])
    if "allowed_ips" in params:
        fields["allowed_ips"] = validate_allowed_ips(params["allowed_ips"])
    if "persistent_keepalive" in params:
        fields["persistent_keepalive"] = validate_keepalive(params["persistent_keepalive"])
    if "preshared_key" in params:
        fields["preshared_key"] = validate_optional_key(params["preshared_key"], "preshared_key")
    if "name" in params:
        if params["name"] is not None and (not isinstance(params["name"], str) or any(c in params["name"] for c in ("\n", "\r", "#"))):
            raise ValueError("name must be a single-line string without '#'")
        fields["name"] = params["name"]

    backup_path = backup(conf)
    try:
        cfg.update_peer(peer_id, **fields)
        _write_preserve(conf, cfg.render())
        _apply_syncconf(conf.stem, conf)
        if not _verify(conf.stem):
            raise AgentError("internal_error", "wg verify failed after peer update")
    except Exception:
        try:
            restore(backup_path, conf)
            _reapply_original(conf)
        finally:
            backup_path.unlink(missing_ok=True)
        raise
    backup_path.unlink(missing_ok=True)
    updated = cfg.find_peer(peer_id)
    return {
        "peer_id": peer_id,
        "public_key": peer_id,
        "interface_id": conf.stem,
        "endpoint": updated.endpoint if updated else None,
        "allowed_ips": updated.allowed_ips if updated else [],
        "persistent_keepalive": updated.persistent_keepalive if updated else None,
        "name": updated.name if updated else None,
        "updated": True,
    }


def _peer_delete_inner(settings: object, params: dict) -> dict:
    interface = params.get("interface_id") or params.get("interface")
    peer_id = validate_key(params.get("peer_id") or params.get("public_key"), "peer_id")
    conf, cfg, original = _load_conf(settings, interface)
    if cfg.find_peer(peer_id) is None:
        raise AgentError("not_found", f"peer {peer_id} not found")
    backup_path = backup(conf)
    try:
        cfg.remove_peer(peer_id)
        _write_preserve(conf, cfg.render())
        _apply_syncconf(conf.stem, conf)
        if not _verify(conf.stem):
            raise AgentError("internal_error", "wg verify failed after peer delete")
    except Exception:
        try:
            restore(backup_path, conf)
            _reapply_original(conf)
        finally:
            backup_path.unlink(missing_ok=True)
        raise
    backup_path.unlink(missing_ok=True)
    return {"peer_id": peer_id, "interface_id": conf.stem, "deleted": True}



def peer_create(settings: object, params: dict) -> dict:
    interface = validate_interface_name(params.get("interface_id") or params.get("interface"))
    with _iface_lock(interface):
        return _peer_create_inner(settings, params)


def peer_update(settings: object, params: dict) -> dict:
    interface = validate_interface_name(params.get("interface_id") or params.get("interface"))
    with _iface_lock(interface):
        return _peer_update_inner(settings, params)


def peer_delete(settings: object, params: dict) -> dict:
    interface = validate_interface_name(params.get("interface_id") or params.get("interface"))
    with _iface_lock(interface):
        return _peer_delete_inner(settings, params)


def _restore_kernel_address_mtu(name: str, original_text: str) -> None:
    from .wireguard_config import parse_wg
    section = parse_wg(original_text).find_interface()
    if section is None:
        return
    orig_addr = section.get("Address")
    orig_mtu = section.get("MTU")
    wireguard._run(["ip", "address", "flush", "dev", name])
    if orig_addr:
        wireguard._run(["ip", "address", "add", orig_addr, "dev", name])
    link = ["ip", "link", "set", "dev", name]
    if orig_mtu:
        link += ["mtu", orig_mtu]
    link.append("up")
    wireguard._run(link)

def _reapply_original(conf: Path) -> None:
    name = conf.stem
    result = wireguard._run(["wg-quick", "strip", str(conf)])
    if result is None or result.returncode != 0:
        return
    check = wireguard._run(["ip", "link", "show", name])
    if check is None or check.returncode != 0:
        wireguard._run(["ip", "link", "add", "dev", name, "type", "wireguard"])  # best-effort re-add
    fd, tmp = tempfile.mkstemp(prefix=".wgstrip-", dir=str(conf.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(result.stdout or "")
        wireguard._run(["wg", "syncconf", name, tmp])  # best-effort restore runtime
    finally:
        Path(tmp).unlink(missing_ok=True)
