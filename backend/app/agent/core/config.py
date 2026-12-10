import grp
import json
import os
import pwd
from dataclasses import dataclass, field


def _int_env(name: str, default: int | None = None) -> int | None:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _json_env(name: str, default: dict[str, str]) -> dict[str, str]:
    raw = os.getenv(name)
    if not raw:
        return dict(default)
    try:
        value = json.loads(raw)
    except ValueError:
        return dict(default)
    if isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        return value
    return dict(default)


def _json_list_env(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return list(default)
    try:
        value = json.loads(raw)
    except ValueError:
        return list(default)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    return list(default)


def _resolve_uid() -> int:
    configured = _int_env("DASHER_BACKEND_UID")
    if configured is not None:
        return configured
    try:
        return pwd.getpwnam("dasher").pw_uid
    except KeyError:
        return os.getuid()


def _resolve_gid() -> int:
    configured = _int_env("DASHER_BACKEND_GID")
    if configured is not None:
        return configured
    for name in ("dasher", "dasher-manager"):
        try:
            return grp.getgrnam(name).gr_gid
        except KeyError:
            continue
    return os.getgid()


DEFAULT_CONFIGS = {
    "kea": "/etc/kea/kea-dhcp4.conf",
    "kea6": "/etc/kea/kea-dhcp6.conf",
    "isc": "/etc/dhcp/dhcpd.conf",
    "isc6": "/etc/dhcp/dhcpd6.conf",
    "bind9": "/etc/bind/named.conf",
}

DEFAULT_ZONE_DIR = "/etc/bind/zones"

DEFAULT_UNITS = [
    "dasher-backend.service",
    "dasher-agent.service",
    "kea-dhcp4.service",
    "kea-dhcp6.service",
    "isc-dhcp-server.service",
    "isc-dhcp-server6.service",
    "named.service",
]


@dataclass(frozen=True)
class AgentSettings:
    socket_path: str = os.getenv("DASHER_AGENT_SOCKET", "/run/Dasher-manager/agent.sock")
    backend_uid: int = field(default_factory=_resolve_uid)
    backend_gid: int = field(default_factory=_resolve_gid)
    max_request_bytes: int = field(default_factory=lambda: _int_env("DASHER_AGENT_MAX_BYTES", 65536) or 65536)
    socket_timeout: float = field(default_factory=lambda: float(os.getenv("DASHER_AGENT_TIMEOUT", "10")))
    staging_dir: str = os.getenv("DASHER_AGENT_STAGING", "/var/lib/Dasher-manager/operations")
    backup_dir: str = os.getenv("DASHER_AGENT_BACKUPS", "/var/lib/Dasher-manager/backups")
    log_path: str = os.getenv("DASHER_AGENT_LOG", "/var/log/Dasher-manager/agent.log")
    zone_dir: str = os.getenv("DASHER_AGENT_ZONE_DIR", DEFAULT_ZONE_DIR)
    wireguard_dir: str = os.getenv("DASHER_WIREGUARD_DIR", "/etc/wireguard")
    systemd_system_dir: str = os.getenv("DASHER_SYSTEMD_DIR", "/etc/systemd/system")
    bind_port: int = field(default_factory=lambda: _int_env("DASHER_BIND_PORT", 8000) or 8000)
    host_firewall_path: str = os.getenv("DASHER_HOST_FIREWALL_NFT", "/etc/dasher-manager/host-firewall.nft")
    watchdog_handshake_max_age_minutes: int = field(
        default_factory=lambda: _int_env("DASHER_WATCHDOG_HANDSHAKE_MINUTES", _int_env("DASHER_WATCHDOG_HANDSHAKE_MAX_AGE", 30)) or 30
    )
    config_paths: dict[str, str] = field(default_factory=lambda: {**DEFAULT_CONFIGS, **_json_env("DASHER_AGENT_CONFIGS", {})})
    service_units: frozenset[str] = field(default_factory=lambda: frozenset(
        _json_list_env("DASHER_AGENT_UNITS", DEFAULT_UNITS)
    ))


agent_settings = AgentSettings()
