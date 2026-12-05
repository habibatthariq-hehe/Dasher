"""Safe WireGuard-native CRUD helpers for WireRouter. No secrets are returned; no arbitrary shell."""

from __future__ import annotations

import ipaddress
import os
import re
import tempfile
from pathlib import Path

from ..ipc.protocol import AgentError
from . import wireguard
from .wireguard_config import backup, restore, write_atomic  # noqa: F401

KEY_RE = re.compile(r"^[A-Za-z0-9+/]{43}=$")
IFACE_RE = re.compile(r"^[A-Za-z0-9_=+.-]{1,15}$")
RESERVED_INTERFACES = {"all", "default"}
DEFAULT_WIREGUARD_DIR = "/etc/wireguard"


# ---------------------------------------------------------------- validation
def validate_interface_name(name: object) -> str:
    if not isinstance(name, str) or not name:
        raise ValueError("interface name is required")
    if not IFACE_RE.fullmatch(name):
        raise ValueError("invalid interface name (1-15 chars, [A-Za-z0-9_=+.-], no '/', no spaces)")
    if ".." in name or name.startswith("."):
        raise ValueError("invalid interface name")
    if name.lower() in RESERVED_INTERFACES:
        raise ValueError("interface name is reserved")
    return name


def validate_key(key: object, label: str) -> str:
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        raise ValueError(f"invalid {label}: expected base64 WireGuard key (44 chars, ending '=')")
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
    try:
        ipaddress.ip_interface(value)
    except ValueError as exc:
        raise ValueError(f"invalid {label}: {value!r}") from exc
    return value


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
    return text


# ---------------------------------------------------------------- settings
def wireguard_dir(settings: object) -> str:
    return getattr(settings, "wireguard_dir", None) or os.getenv("DASHER_WIREGUARD_DIR") or DEFAULT_WIREGUARD_DIR


def conf_path(settings: object, interface: str) -> Path:
    validate_interface_name(interface)
    return Path(wireguard_dir(settings)) / f"{interface}.conf"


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
def _apply_syncconf(interface: str, conf_path: Path) -> None:
    strip = wireguard._run(["wg-quick", "strip", str(conf_path)])
    if strip is None or strip.returncode != 0:
        raise AgentError("invalid_parameters", "wg-quick strip failed; config not applied")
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
    return result is not None and result.returncode == 0


def _run_ip(args: list[str]) -> None:
    result = wireguard._run(["ip", *args])
    if result is None or result.returncode != 0:
        raise AgentError("internal_error", f"ip {' '.join(args)} failed")
