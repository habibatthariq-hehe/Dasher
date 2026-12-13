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
        raise ValueError(f"{name} must be an integer, got {raw!r}") from None


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {raw!r}") from None


def _json_env(name: str, default: dict[str, str]) -> dict[str, str]:
    raw = os.getenv(name)
    if not raw:
        return dict(default)
    try:
        value = json.loads(raw)
    except ValueError:
        raise ValueError(f"{name} must be valid JSON object of strings") from None
    if isinstance(value, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        return value
    raise ValueError(f"{name} must be a JSON object of strings")


def _json_list_env(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return list(default)
    try:
        value = json.loads(raw)
    except ValueError:
        raise ValueError(f"{name} must be valid JSON list of strings") from None
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    raise ValueError(f"{name} must be a JSON list of strings")


def _resolve_uid() -> int:
    raw = os.getenv("DASHER_BACKEND_UID")
    if raw:
        try:
            return int(raw)
        except ValueError:
            try:
                return pwd.getpwnam(raw).pw_uid
            except KeyError:
                raise ValueError(
                    f"DASHER_BACKEND_UID must be a numeric UID or an existing user name, got {raw!r}"
                ) from None
    try:
        return pwd.getpwnam("dasher").pw_uid
    except KeyError:
        return os.getuid()


def _resolve_gid() -> int:
    raw = os.getenv("DASHER_BACKEND_GID")
    if raw:
        try:
            return int(raw)
        except ValueError:
            try:
                return grp.getgrnam(raw).gr_gid
            except KeyError:
                raise ValueError(
                    f"DASHER_BACKEND_GID must be a numeric GID or an existing group name, got {raw!r}"
                ) from None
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
    max_request_bytes: int = field(default_factory=lambda: _int_env("DASHER_AGENT_MAX_BYTES", 65536))
    socket_timeout: float = field(default_factory=lambda: _float_env("DASHER_AGENT_TIMEOUT", 10.0))
    staging_dir: str = os.getenv("DASHER_AGENT_STAGING", "/var/lib/Dasher-manager/operations")
    backup_dir: str = os.getenv("DASHER_AGENT_BACKUPS", "/var/lib/Dasher-manager/backups")
    log_path: str = os.getenv("DASHER_AGENT_LOG", "/var/log/Dasher-manager/agent.log")
    zone_dir: str = os.getenv("DASHER_AGENT_ZONE_DIR", DEFAULT_ZONE_DIR)
    wireguard_dir: str = os.getenv("DASHER_WIREGUARD_DIR", "/etc/wireguard")
    systemd_system_dir: str = os.getenv("DASHER_SYSTEMD_DIR", "/etc/systemd/system")
    bind_port: int = field(default_factory=lambda: _int_env("DASHER_BIND_PORT", 8000))
    host_firewall_path: str = os.getenv("DASHER_HOST_FIREWALL_NFT", "/etc/dasher-manager/host-firewall.nft")
    watchdog_handshake_max_age_minutes: int = field(
        default_factory=lambda: _int_env("DASHER_WATCHDOG_HANDSHAKE_MINUTES", _int_env("DASHER_WATCHDOG_HANDSHAKE_MAX_AGE", 30))
    )
    config_paths: dict[str, str] = field(default_factory=lambda: {**DEFAULT_CONFIGS, **_json_env("DASHER_AGENT_CONFIGS", {})})
    service_units: frozenset[str] = field(default_factory=lambda: frozenset(
        _json_list_env("DASHER_AGENT_UNITS", DEFAULT_UNITS)
    ))

    def __post_init__(self) -> None:
        if self.backend_uid < 0:
            raise ValueError("backend_uid must not be negative")
        if self.backend_gid < 0:
            raise ValueError("backend_gid must not be negative")
        if self.max_request_bytes < 1:
            raise ValueError("max_request_bytes must be at least 1")
        if self.socket_timeout <= 0:
            raise ValueError("socket_timeout must be greater than 0")
        if not 1 <= self.bind_port <= 65535:
            raise ValueError("bind_port must be between 1 and 65535")
        if self.watchdog_handshake_max_age_minutes < 1:
            raise ValueError("watchdog_handshake_max_age_minutes must be at least 1")


agent_settings = AgentSettings()
