import asyncio
import json
import platform
import shutil
import socket
import struct
import subprocess
from pathlib import Path

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
PSEUDO_FILESYSTEMS = {
    "proc", "sysfs", "devpts", "cgroup", "cgroup2", "securityfs", "debugfs",
    "tracefs", "pstore", "bpf", "mqueue", "hugetlbfs", "fusectl", "configfs",
    "autofs", "binfmt_misc", "nsfs", "ramfs",
}


def _read_text(path, default=""):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return default


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _run_command(args):
    executable = shutil.which(args[0])
    if not executable:
        return None
    try:
        result = subprocess.run(
            [executable, *args[1:]],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            env=COMMAND_ENV,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def _cpu_snapshot():
    snapshot = {}
    for line in _read_text("/proc/stat").splitlines():
        parts = line.split()
        if parts and parts[0].startswith("cpu"):
            snapshot[parts[0]] = [_safe_int(value) for value in parts[1:]]
    return snapshot


def _cpu_percent(first, second, key):
    before = first.get(key)
    after = second.get(key)
    if not before or not after:
        return 0.0
    total_before, total_after = sum(before[:8]), sum(after[:8])
    idle_before = (before[3] + before[4]) if len(before) > 4 else before[3]
    idle_after = (after[3] + after[4]) if len(after) > 4 else after[3]
    total_delta = total_after - total_before
    if total_delta <= 0:
        return 0.0
    return round(100.0 * (1.0 - (idle_after - idle_before) / total_delta), 2)


async def get_cpu():
    first = _cpu_snapshot()
    await asyncio.sleep(0.15)
    second = _cpu_snapshot()
    load = _read_text("/proc/loadavg").split()
    per_cpu = []
    for key in sorted((k for k in second if k != "cpu" and k.startswith("cpu")), key=lambda k: _safe_int(k[3:])):
        per_cpu.append({"cpu": key, "percent": _cpu_percent(first, second, key)})
    return {
        "cpu_percent": _cpu_percent(first, second, "cpu"),
        "cores": len(per_cpu) or 1,
        "load_average": {
            "1m": _safe_float(load[0]) if len(load) > 0 else 0.0,
            "5m": _safe_float(load[1]) if len(load) > 1 else 0.0,
            "15m": _safe_float(load[2]) if len(load) > 2 else 0.0,
        },
        "per_cpu": per_cpu,
    }


def get_memory():
    fields = {}
    for line in _read_text("/proc/meminfo").splitlines():
        name, separator, value = line.partition(":")
        if separator:
            numbers = value.split()
            if numbers:
                fields[name] = _safe_int(numbers[0]) * 1024
    total = fields.get("MemTotal", 0)
    free = fields.get("MemFree", 0)
    available = fields.get("MemAvailable", free)
    used = max(total - available, 0)
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": used,
        "free_bytes": free,
        "buffers_bytes": fields.get("Buffers", 0),
        "cached_bytes": fields.get("Cached", 0),
        "swap_total_bytes": fields.get("SwapTotal", 0),
        "swap_free_bytes": fields.get("SwapFree", 0),
        "used_percent": round(100.0 * used / total, 2) if total else 0.0,
    }


def _disk_usage(path):
    try:
        usage = shutil.disk_usage(path)
    except (OSError, ValueError):
        return None
    return {
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "used_percent": round(100.0 * usage.used / usage.total, 2) if usage.total else 0.0,
    }


def get_disk():
    summary = _disk_usage("/") or {"total_bytes": 0, "used_bytes": 0, "free_bytes": 0, "used_percent": 0.0}
    partitions = []
    seen = set()
    for line in _read_text("/proc/mounts").splitlines():
        parts = line.split()
        if len(parts) < 3 or parts[2] in PSEUDO_FILESYSTEMS or parts[1] in seen:
            continue
        usage = _disk_usage(parts[1])
        if usage is None:
            continue
        seen.add(parts[1])
        partitions.append({"device": parts[0], "mountpoint": parts[1], "filesystem": parts[2], **usage})
    return {**summary, "partitions": partitions[:50]}


def _parse_net_dev():
    stats = {}
    for line in _read_text("/proc/net/dev").splitlines()[2:]:
        name, separator, values = line.partition(":")
        if not separator:
            continue
        fields = values.split()
        if len(fields) < 16:
            continue
        stats[name.strip()] = {
            "rx_bytes": _safe_int(fields[0]),
            "rx_packets": _safe_int(fields[1]),
            "rx_errors": _safe_int(fields[2]),
            "rx_dropped": _safe_int(fields[3]),
            "tx_bytes": _safe_int(fields[8]),
            "tx_packets": _safe_int(fields[9]),
            "tx_errors": _safe_int(fields[10]),
            "tx_dropped": _safe_int(fields[11]),
        }
    return stats


def get_interfaces():
    output = _run_command(["ip", "-j", "addr"])
    if output:
        try:
            devices = json.loads(output)
            interfaces = []
            for device in devices:
                addresses = []
                for info in device.get("addr_info", []):
                    addresses.append({
                        "family": info.get("family", ""),
                        "address": info.get("local", ""),
                        "prefixlen": _safe_int(info.get("prefixlen")),
                    })
                interfaces.append({
                    "name": device.get("ifname", ""),
                    "state": device.get("operstate", "unknown"),
                    "mac": device.get("address", ""),
                    "addresses": addresses,
                })
            if interfaces:
                return interfaces
        except (ValueError, TypeError, AttributeError):
            pass
    return [
        {"name": name, "state": "unknown", "mac": "", "addresses": []}
        for name in _parse_net_dev()
    ]


def _hex_to_ip(value):
    try:
        return socket.inet_ntoa(struct.pack("<I", int(value, 16)))
    except (OSError, struct.error, ValueError):
        return "0.0.0.0"


def get_routes():
    routes = []
    for line in _read_text("/proc/net/route").splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8:
            continue
        routes.append({
            "interface": fields[0],
            "destination": _hex_to_ip(fields[1]),
            "gateway": _hex_to_ip(fields[2]),
            "flags": fields[3],
            "metric": _safe_int(fields[6]),
            "netmask": _hex_to_ip(fields[7]),
            "is_default": fields[7] == "00000000",
        })
    return routes


def get_resolvers():
    resolvers = []
    for line in _read_text("/etc/resolv.conf").splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 2 and fields[0] == "nameserver":
            resolvers.append(fields[1])
    return resolvers


def get_network():
    stats = _parse_net_dev()
    interfaces = get_interfaces()
    for interface in interfaces:
        interface.update(stats.get(interface["name"], {}))
    known = {interface["name"] for interface in interfaces}
    for name, values in stats.items():
        if name not in known:
            interfaces.append({"name": name, "state": "unknown", "mac": "", "addresses": [], **values})
    return {"interfaces": interfaces, "routes": get_routes(), "resolvers": get_resolvers()}


def get_uptime():
    fields = _read_text("/proc/uptime").split()
    seconds = max(_safe_float(fields[0]) if fields else 0.0, 0.0)
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    minutes = int((seconds % 3600) // 60)
    remaining = int(seconds % 60)
    return {
        "uptime_seconds": round(seconds, 2),
        "uptime": f"{days}d {hours}h {minutes}m {remaining}s",
    }


def get_os_info():
    release = {}
    for line in _read_text("/etc/os-release").splitlines():
        key, separator, value = line.partition("=")
        if separator:
            release[key] = value.strip().strip('"')
    return {
        "hostname": socket.gethostname(),
        "os": release.get("PRETTY_NAME", platform.system()),
        "kernel": platform.release(),
    }


def get_services():
    output = _run_command([
        "systemctl", "list-units", "--type=service", "--all",
        "--no-pager", "--plain", "--no-legend",
    ])
    if not output:
        return []
    services = []
    for line in output.splitlines():
        fields = line.split(maxsplit=4)
        if len(fields) < 4 or not fields[0].endswith(".service"):
            continue
        services.append({
            "name": fields[0],
            "load": fields[1],
            "active": fields[2],
            "sub": fields[3],
            "description": fields[4] if len(fields) > 4 else "",
        })
    return services
