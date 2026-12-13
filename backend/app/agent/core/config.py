import grp
import json
import os
import pwd
from dataclasses import dataclass, field

from ...core.distro import (
    default_config_paths as _default_config_paths,
)
from ...core.distro import (
    default_service_units as _default_service_units,
)
from ...core.distro import (
    default_zone_dir as _default_zone_dir,
)
from ...core.distro import (
    host_distro,
)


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


def _resolve_distro_family() -> str:
    raw = os.getenv("DASHER_DISTRO_FAMILY")
    if raw:
        family = raw.strip().lower()
        if family not in ("debian", "rhel", "unknown"):
            raise ValueError(f"DASHER_DISTRO_FAMILY must be 'debian', 'rhel' or 'unknown', got {raw!r}")
        return family
    return host_distro().family


# Debian-family defaults, kept for backwards compatibility. The RHEL-family
# equivalents (Fedora, Rocky Linux) come from backend.app.core.distro.
DEFAULT_CONFIGS = _default_config_paths("debian")

DEFAULT_ZONE_DIR = _default_zone_dir("debian")

DEFAULT_UNITS = _default_service_units("debian")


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
    distro_family: str = field(default_factory=_resolve_distro_family)
    zone_dir: str | None = field(default_factory=lambda: os.getenv("DASHER_AGENT_ZONE_DIR") or None)
    wireguard_dir: str = os.getenv("DASHER_WIREGUARD_DIR", "/etc/wireguard")
    systemd_system_dir: str = os.getenv("DASHER_SYSTEMD_DIR", "/etc/systemd/system")
    bind_port: int = field(default_factory=lambda: _int_env("DASHER_BIND_PORT", 8000))
    host_firewall_path: str = os.getenv("DASHER_HOST_FIREWALL_NFT", "/etc/dasher-manager/host-firewall.nft")
    watchdog_handshake_max_age_minutes: int = field(
        default_factory=lambda: _int_env("DASHER_WATCHDOG_HANDSHAKE_MINUTES", _int_env("DASHER_WATCHDOG_HANDSHAKE_MAX_AGE", 30))
    )
    # None means "derive from the detected distribution family in
    # __post_init__"; an explicitly passed value is always honoured.
    config_paths: dict[str, str] | None = None
    service_units: frozenset[str] | None = None

    def __post_init__(self) -> None:
        if self.distro_family not in ("debian", "rhel", "unknown"):
            raise ValueError(f"distro_family must be 'debian', 'rhel' or 'unknown', got {self.distro_family!r}")
        if self.zone_dir is None:
            object.__setattr__(self, "zone_dir", os.getenv("DASHER_AGENT_ZONE_DIR") or _default_zone_dir(self.distro_family))
        if self.config_paths is None:
            object.__setattr__(
                self,
                "config_paths",
                {**_default_config_paths(self.distro_family), **_json_env("DASHER_AGENT_CONFIGS", {})},
            )
        if self.service_units is None:
            object.__setattr__(
                self,
                "service_units",
                frozenset(_json_list_env("DASHER_AGENT_UNITS", _default_service_units(self.distro_family))),
            )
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
