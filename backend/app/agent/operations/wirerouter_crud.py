"""Safe WireGuard-native CRUD helpers for WireRouter. No secrets are returned; no arbitrary shell."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import uuid
from datetime import datetime, timezone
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


def _retained_dir(settings: object) -> Path:
    return Path(getattr(settings, "backup_dir", None) or "/var/lib/dasher-manager/backups") / "wireguard"


def _retain_backup(settings: object, backup_path, *, action: str, interface: str, resource: str = "",
                   sidecar_text: str | None = None, boot_persistent=None,
                   kernel_present=None, link_up=None):
    """Move a transient .bak into the retained rollback store (best effort)."""
    dest = None
    try:
        directory = _retained_dir(settings)
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            directory.chmod(0o700)
        except OSError:
            pass
        created_at = datetime.now(timezone.utc)
        stamp = created_at.strftime("%Y%m%dT%H%M%S%fZ")
        dest = directory / f"{stamp}-{interface}-{uuid.uuid4().hex[:8]}.bak"
        shutil.move(str(backup_path), str(dest))
        dest.chmod(0o600)
        import hashlib

        meta = {
            "id": dest.stem,
            "created_at": created_at.isoformat(),
            "action": action,
            "interface": interface,
            "resource": resource,
            "sidecar": sidecar_text,
            "boot_persistent": boot_persistent,
            "kernel_present": kernel_present,
            "link_up": link_up,
            "checksum": hashlib.sha256(dest.read_bytes()).hexdigest(),
        }
        dest.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")
        _prune_retained(settings, interface)
        return meta
    except OSError:
        for candidate in (dest, Path(backup_path) if backup_path else None):
            try:
                if candidate is not None:
                    candidate.unlink(missing_ok=True)
                    candidate.with_suffix(".json").unlink(missing_ok=True)
            except OSError:
                pass
        return None


def _prune_retained(settings: object, interface: str, keep: int = 20) -> None:
    directory = _retained_dir(settings)
    metas: list[tuple[str, Path, Path]] = []
    for meta_path in directory.glob("*.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict) and meta.get("interface") == interface and meta.get("id"):
            metas.append((meta.get("created_at") or "", meta_path, directory / f"{meta['id']}.bak"))
    metas.sort(key=lambda item: item[0], reverse=True)
    for _created, meta_path, bak_path in metas[keep:]:
        try:
            meta_path.unlink(missing_ok=True)
            bak_path.unlink(missing_ok=True)
        except OSError:
            pass


def _load_backup_meta(settings: object, backup_id: object):
    if not isinstance(backup_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", backup_id) or ".." in backup_id:
        raise ValueError("invalid backup_id")
    directory = _retained_dir(settings)
    meta_path = directory / f"{backup_id}.json"
    bak_path = directory / f"{backup_id}.bak"
    if not meta_path.is_file() or not bak_path.is_file():
        raise AgentError("not_found", "backup not found")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AgentError("internal_error", "backup metadata is corrupt") from exc
    if not isinstance(meta, dict) or meta.get("id") != backup_id:
        raise AgentError("internal_error", "backup metadata is corrupt")
    expected_checksum = meta.get("checksum")
    if expected_checksum:
        import hashlib
        import hmac

        try:
            actual = hashlib.sha256(bak_path.read_bytes()).hexdigest()
        except OSError as exc:
            raise AgentError("internal_error", "backup content is unreadable") from exc
        if not hmac.compare_digest(str(expected_checksum), actual):
            raise AgentError("internal_error", "backup content checksum mismatch")
    return meta, bak_path


def rollback_list(settings: object) -> dict:
    directory = _retained_dir(settings)
    items: list[dict] = []
    if directory.is_dir():
        for meta_path in sorted(directory.glob("*.json"), reverse=True):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(meta, dict) and meta.get("id"):
                items.append({
                    "id": meta.get("id"),
                    "created_at": meta.get("created_at"),
                    "action": meta.get("action"),
                    "interface": meta.get("interface"),
                    "resource": meta.get("resource", ""),
                    "boot_persistent": meta.get("boot_persistent"),
                })
    items.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return {"backups": items}


def _rollback_apply_inner(settings: object, meta: dict, bak_path: Path) -> dict:
    name = validate_interface_name(meta.get("interface"))
    conf = conf_path(settings, name)
    retained_text = bak_path.read_text(encoding="utf-8")
    current_text = conf.read_text(encoding="utf-8") if conf.exists() else None
    if current_text is None and meta.get("action") != "interface.delete":
        raise AgentError(
            "conflict",
            "interface no longer exists; only a delete rollback can recreate it",
        )
    sidecar_path = _sidecar_path(settings, name)
    current_sidecar = sidecar_path.read_text(encoding="utf-8") if sidecar_path.exists() else None
    boot_before = _read_sidecar(settings, name).get("boot_persistent", True) if current_text is not None else None
    was_present = _kernel_present(name) if current_text is not None else False
    was_up = _link_is_up(name) if was_present else False
    current_routing = bool(_read_sidecar(settings, name).get("routing_enabled", False)) if current_text is not None else False
    restored_routing = False
    if meta.get("sidecar"):
        try:
            restored_routing = bool(json.loads(str(meta["sidecar"])).get("routing_enabled", False))
        except ValueError:
            restored_routing = False
    transient = backup(conf) if current_text is not None else None
    boot_applied = None
    try:
        if current_text is None:
            write_atomic(conf, retained_text, mode=0o600)
        else:
            _write_preserve(conf, retained_text)
        if meta.get("sidecar") is None:
            sidecar_path.unlink(missing_ok=True)
        else:
            write_atomic(sidecar_path, str(meta["sidecar"]), mode=0o600)
        if meta.get("boot_persistent") is True:
            boot_applied = _enable_boot_persistence(settings, name)
        elif meta.get("boot_persistent") is False:
            _disable_boot_persistence(settings, name)
            boot_applied = True
        if current_text is None:
            _interface_start_inner(settings, {"interface_id": name})
            if meta.get("link_up") is False:
                _run_ip(["link", "set", "dev", name, "down"])
        elif was_present:
            _apply_syncconf(name, conf)
            _restore_kernel_address_mtu(name, retained_text)
            if not _verify(name):
                raise AgentError("internal_error", "wg verify failed after rollback")
            if meta.get("link_up") is False:
                _run_ip(["link", "set", "dev", name, "down"])
            if restored_routing or current_routing:
                _apply_datapath(settings)
        else:
            if parse_wg(conf.read_text(encoding="utf-8")).find_interface() is None:
                raise AgentError("internal_error", "wg config read-back failed after rollback")
            if restored_routing or current_routing:
                _apply_datapath(settings)
    except Exception:
        if current_text is None:
            conf.unlink(missing_ok=True)
            sidecar_path.unlink(missing_ok=True)
            _disable_boot_persistence(settings, name)
        else:
            restore(transient, conf)
            if current_sidecar is None:
                sidecar_path.unlink(missing_ok=True)
            else:
                write_atomic(sidecar_path, current_sidecar, mode=0o600)
            if boot_before:
                _enable_boot_persistence(settings, name)
            elif boot_before is False:
                _disable_boot_persistence(settings, name)
            if was_present:
                _reapply_original(conf, restore_runtime=True)
                _restore_kernel_address_mtu(name, current_text)
                if not was_up:
                    _run_ip(["link", "set", "dev", name, "down"])
        if current_routing or restored_routing:
            try:
                _apply_datapath(settings)
            except Exception:
                pass
        if transient is not None:
            transient.unlink(missing_ok=True)
        raise
    if transient is not None:
        _retain_backup(
            settings, transient, action="rollback.restore", interface=name,
            resource=str(meta.get("id") or ""), sidecar_text=current_sidecar,
            boot_persistent=boot_before, kernel_present=was_present, link_up=was_up,
        )
    return {
        "backup_id": meta.get("id"),
        "interface_id": name,
        "rolled_back": True,
        "boot_persistent_applied": boot_applied,
    }


def rollback_apply(settings: object, params: dict) -> dict:
    backup_id = params.get("backup_id") or params.get("id")
    meta, bak_path = _load_backup_meta(settings, backup_id)
    interface = validate_interface_name(meta.get("interface"))
    with _iface_lock(interface):
        return _rollback_apply_inner(settings, meta, bak_path)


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
            "client_subnets": datapath.client_subnets_for(
                {"peers": [{"allowed_ips": p.allowed_ips} for p in parsed.peers()]}
            ),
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


_DATAPATH_LOCK = threading.RLock()


def _apply_datapath(settings: object) -> dict:
    with _DATAPATH_LOCK:
        return _apply_datapath_locked(settings)


def _apply_datapath_locked(settings: object) -> dict:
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
    if queue_v6:
        _run_checked(["sysctl", "-w", "net.ipv6.conf.all.forwarding=1"])
    else:
        # Hosts without IPv6 have no such sysctl key; never fail datapath for it.
        _run_tolerant(["sysctl", "-w", "net.ipv6.conf.all.forwarding=0"])

    for iface in routing:
        if not _link_is_up(iface["name"]):
            continue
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


def _kernel_present(interface: str) -> bool:
    result = wireguard._run(["wg", "show", interface])
    return result is not None and result.returncode == 0 and bool((result.stdout or "").strip())


def _live_state(interface: str) -> tuple[bool, bool]:
    present = _kernel_present(interface)
    return present, (_link_is_up(interface) if present else False)


def _apply_peer_change(interface: str, conf: Path) -> None:
    """Apply a peer config change to the kernel, or config-only when stopped."""
    if _kernel_present(interface):
        _apply_syncconf(interface, conf)
        if not _verify(interface):
            raise AgentError("internal_error", "wg verify failed after peer change")
    else:
        section = parse_wg(conf.read_text(encoding="utf-8")).find_interface()
        if section is None:
            raise AgentError("internal_error", "wg config read-back failed after peer change")


def _routing_params(params: dict, base: dict | None = None) -> dict:
    merged: dict = {
        "routing_enabled": False,
        "nat6": False,
        "boot_persistent": True,
        "routes": [],
    }
    if base:
        for key in merged:
            if key in base:
                merged[key] = base[key]
    for key in ("routing_enabled", "nat6", "boot_persistent"):
        if key in params:
            if not isinstance(params[key], bool):
                raise ValueError(f"{key} must be a boolean")
            merged[key] = params[key]
    if "routes" in params:
        routes = params.get("routes")
        if not isinstance(routes, list):
            raise ValueError("routes must be a list of CIDR strings")
        merged["routes"] = [validate_cidr(route, "route") for route in routes]
    if merged["routes"] and not merged["routing_enabled"]:
        raise ValueError("routes require routing_enabled to be set on the interface")
    return merged


def _add_interface_addresses(interface: str, address: str | None) -> None:
    if not address:
        return
    for part in [p.strip() for p in str(address).split(",") if p.strip()]:
        _run_ip(["address", "add", part, "dev", interface])


def _link_is_up(interface: str) -> bool:
    result = wireguard._run(["ip", "link", "show", interface])
    return result is not None and result.returncode == 0 and "state UP" in (result.stdout or "")


def _boot_link_path(settings: object, interface: str) -> Path:
    wants_dir = getattr(settings, "systemd_wants_dir", None) or "/etc/systemd/system/multi-user.target.wants"
    return Path(wants_dir) / f"wg-quick@{interface}.service"


def _enable_boot_persistence(settings: object, interface: str) -> bool:
    target = getattr(settings, "wg_quick_service", None) or "/usr/lib/systemd/system/wg-quick@.service"
    link = _boot_link_path(settings, interface)
    try:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        os.symlink(target, link)
        return True
    except OSError:
        return False


def _disable_boot_persistence(settings: object, interface: str) -> None:
    try:
        _boot_link_path(settings, interface).unlink(missing_ok=True)
    except OSError:
        pass


def _hooks_for(settings: object, iface: dict):
    post_up, pre_down = datapath.hook_commands(
        iface,
        egress=_default_egress(),
        ruleset_path=str(Path(wireguard_dir(settings)) / datapath.RULESET_NAME),
    )
    return datapath.hooks_to_text(post_up, pre_down)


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
    routing = _routing_params(params)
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
    iface = {"name": name, "address": address, **routing}
    if routing["routing_enabled"]:
        post_text, pre_text = _hooks_for(settings, iface)
        content = datapath.apply_managed_hooks(content, post_text, pre_text)

    created_link = False
    datapath_summary = None
    boot_applied = False
    try:
        write_atomic(conf, content, mode=0o600)
        _write_sidecar(settings, name, routing)
        _run_ip(["link", "add", "dev", name, "type", "wireguard"])
        created_link = True
        _apply_syncconf(name, conf)
        _add_interface_addresses(name, address)
        link_args = ["link", "set", "dev", name]
        if mtu:
            link_args += ["mtu", str(mtu)]
        link_args.append("up")
        _run_ip(link_args)
        if not _verify(name):
            raise AgentError("internal_error", "wg verify failed after create")
        if routing["routing_enabled"]:
            datapath_summary = _apply_datapath(settings)
        if routing["boot_persistent"]:
            boot_applied = _enable_boot_persistence(settings, name)
    except Exception:
        # rollback: remove link + file, no partial persisted CRUD
        if created_link:
            wireguard._run(["ip", "link", "del", name])
        conf.unlink(missing_ok=True)
        _sidecar_path(settings, name).unlink(missing_ok=True)
        _disable_boot_persistence(settings, name)
        try:
            _apply_datapath(settings)
        except Exception:
            pass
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
        "routing_enabled": routing["routing_enabled"],
        "nat6": routing["nat6"],
        "boot_persistent": routing["boot_persistent"],
        "boot_persistent_applied": boot_applied,
        "routes": routing["routes"],
        "egress": datapath_summary["egress"] if datapath_summary else None,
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
    base_sidecar = _read_sidecar(settings, name)
    routing = _routing_params(params, base=base_sidecar)
    was_routing = bool(base_sidecar.get("routing_enabled", False))
    sidecar_path = _sidecar_path(settings, name)
    original_sidecar = sidecar_path.read_text(encoding="utf-8") if sidecar_path.exists() else None

    original_text = conf.read_text(encoding="utf-8")
    live_present_before, live_up_before = _live_state(name)
    backup_path = backup(conf)
    datapath_summary = None
    boot_applied = False
    try:
        new_text = _render_update(original_text, name, listen_port, address_provided, address, mtu_provided, mtu)
        section = parse_wg(new_text).find_interface()
        effective_address = section.get("Address") if section else address
        iface = {"name": name, "address": effective_address, **routing}
        if routing["routing_enabled"]:
            post_text, pre_text = _hooks_for(settings, iface)
        else:
            post_text, pre_text = [], []
        new_text = datapath.apply_managed_hooks(new_text, post_text, pre_text)
        _write_preserve(conf, new_text)
        _write_sidecar(settings, name, routing)
        if _kernel_present(name):
            _apply_syncconf(name, conf)
            if address_provided:
                wireguard._run(["ip", "address", "flush", "dev", name])
                _add_interface_addresses(name, address)
            if mtu_provided:
                link_args = ["link", "set", "dev", name] + (["mtu", str(mtu)] if mtu else []) + ["up"]
                _run_ip(link_args)
            if not _verify(name):
                raise AgentError("internal_error", "wg verify failed after update")
        else:
            if parse_wg(conf.read_text(encoding="utf-8")).find_interface() is None:
                raise AgentError("internal_error", "wg config read-back failed after update")
        if routing["routing_enabled"] or was_routing:
            datapath_summary = _apply_datapath(settings)
        if routing["boot_persistent"]:
            boot_applied = _enable_boot_persistence(settings, name)
        else:
            _disable_boot_persistence(settings, name)
    except Exception:
        restore(backup_path, conf)
        if original_sidecar is None:
            sidecar_path.unlink(missing_ok=True)
        else:
            write_atomic(sidecar_path, original_sidecar, mode=0o600)
        if base_sidecar.get("boot_persistent", True):
            _enable_boot_persistence(settings, name)
        else:
            _disable_boot_persistence(settings, name)
        try:
            if _kernel_present(name):
                _apply_syncconf(name, conf)  # restore runtime (wg) from backed-up config
                _restore_kernel_address_mtu(name, original_text)  # restore kernel Address/MTU
        except Exception:
            pass
        if routing["routing_enabled"] or was_routing:
            try:
                _apply_datapath(settings)
            except Exception:
                pass
        backup_path.unlink(missing_ok=True)
        raise
    _retain_backup(settings, backup_path, action="interface.update", interface=name, resource=name,
                   sidecar_text=original_sidecar, boot_persistent=base_sidecar.get("boot_persistent", True),
                   kernel_present=live_present_before, link_up=live_up_before)
    public = _public_from_private(_read_private_key(conf))
    return {
        "interface_id": name,
        "name": name,
        "public_key": public,
        "private_key_status": "present",
        "listen_port": listen_port if listen_port is not None else _read_listen_port(conf),
        "updated": True,
        "routing_enabled": routing["routing_enabled"],
        "nat6": routing["nat6"],
        "boot_persistent": routing["boot_persistent"],
        "boot_persistent_applied": boot_applied,
        "routes": routing["routes"],
        "egress": datapath_summary["egress"] if datapath_summary else None,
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
    sidecar_path = _sidecar_path(settings, name)
    original_sidecar = sidecar_path.read_text(encoding="utf-8") if sidecar_path.exists() else None
    was_routing = bool(_read_sidecar(settings, name).get("routing_enabled", False))
    was_boot = bool(_read_sidecar(settings, name).get("boot_persistent", True))
    was_present = _kernel_present(name)
    was_up = _link_is_up(name) if was_present else False
    original_text = conf.read_text(encoding="utf-8")
    backup_path = backup(conf)
    # Safe delete: no `wg-quick down` (runs config hooks/shell + hardcodes /etc/wireguard). Use ip link del.
    try:
        if was_present:
            result = wireguard._run(["ip", "link", "del", name])
            if result is None or result.returncode != 0:
                raise AgentError("internal_error", "ip link del failed")
            conf.unlink(missing_ok=True)
            if not _verify_link_removed(name):
                raise AgentError("internal_error", "interface still present after delete")
        else:
            conf.unlink(missing_ok=True)
        sidecar_path.unlink(missing_ok=True)
        _disable_boot_persistence(settings, name)
        if was_routing:
            _apply_datapath(settings)
    except Exception:
        restore(backup_path, conf)
        if original_sidecar is None:
            sidecar_path.unlink(missing_ok=True)
        else:
            write_atomic(sidecar_path, original_sidecar, mode=0o600)
        if was_present:
            _reapply_original(conf, restore_runtime=True)  # restore runtime from backed-up config
            _restore_kernel_address_mtu(name, original_text)
        if was_routing:
            try:
                _apply_datapath(settings)
            except Exception:
                pass
        backup_path.unlink(missing_ok=True)
        raise
    _retain_backup(settings, backup_path, action="interface.delete", interface=name, resource=name,
                   sidecar_text=original_sidecar, boot_persistent=was_boot,
                   kernel_present=was_present, link_up=was_up)
    return {"interface_id": name, "name": name, "deleted": True, "routing_enabled": was_routing}


def _interface_start_inner(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    conf = conf_path(settings, name)
    if not conf.exists():
        raise AgentError("not_found", f"interface {name} not found")
    section = parse_wg(conf.read_text(encoding="utf-8")).find_interface()
    if section is None:
        raise AgentError("not_found", f"interface {name} not found")
    was_present = _kernel_present(name)
    was_up = _link_is_up(name) if was_present else False
    try:
        if not was_present:
            _run_ip(["link", "add", "dev", name, "type", "wireguard"])
        _apply_syncconf(name, conf)
        wireguard._run(["ip", "address", "flush", "dev", name])
        _add_interface_addresses(name, section.get("Address"))
        mtu = section.get("MTU")
        link_args = ["link", "set", "dev", name]
        if mtu:
            link_args += ["mtu", mtu]
        link_args.append("up")
        _run_ip(link_args)
        if not _verify(name):
            raise AgentError("internal_error", "wg verify failed after start")
        summary = _apply_datapath(settings) if _read_sidecar(settings, name).get("routing_enabled") else None
    except Exception:
        try:
            _apply_datapath(settings)
        except Exception:
            pass
        if not was_up:
            wireguard._run(["ip", "link", "set", "dev", name, "down"])
        raise
    return {
        "interface_id": name,
        "name": name,
        "state": "up",
        "started": True,
        "egress": summary["egress"] if summary else None,
    }


def _interface_stop_inner(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    conf = conf_path(settings, name)
    if not conf.exists():
        raise AgentError("not_found", f"interface {name} not found")
    if _kernel_present(name):
        _run_ip(["link", "set", "dev", name, "down"])
    return {"interface_id": name, "name": name, "state": "down", "stopped": True}


def interface_start(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    with _iface_lock(name):
        return _interface_start_inner(settings, params)


def interface_stop(settings: object, params: dict) -> dict:
    name = validate_interface_name(params.get("interface_id") or params.get("name"))
    with _iface_lock(name):
        return _interface_stop_inner(settings, params)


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
    sidecar_before = _sidecar_path(settings, conf.stem)
    sidecar_text_before = sidecar_before.read_text(encoding="utf-8") if sidecar_before.exists() else None
    boot_before = _read_sidecar(settings, conf.stem).get("boot_persistent", True)
    live_present_before, live_up_before = _live_state(conf.stem)
    backup_path = backup(conf)
    try:
        cfg.add_peer(peer)
        _write_preserve(conf, cfg.render())
        _apply_peer_change(conf.stem, conf)
    except Exception:
        try:
            restore(backup_path, conf)
            _reapply_original(conf)
        finally:
            backup_path.unlink(missing_ok=True)
        raise
    _retain_backup(settings, backup_path, action="peer.create", interface=conf.stem, resource=public_key,
                   sidecar_text=sidecar_text_before, boot_persistent=boot_before,
                   kernel_present=live_present_before, link_up=live_up_before)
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

    sidecar_before = _sidecar_path(settings, conf.stem)
    sidecar_text_before = sidecar_before.read_text(encoding="utf-8") if sidecar_before.exists() else None
    boot_before = _read_sidecar(settings, conf.stem).get("boot_persistent", True)
    live_present_before, live_up_before = _live_state(conf.stem)
    backup_path = backup(conf)
    try:
        cfg.update_peer(peer_id, **fields)
        _write_preserve(conf, cfg.render())
        _apply_peer_change(conf.stem, conf)
    except Exception:
        try:
            restore(backup_path, conf)
            _reapply_original(conf)
        finally:
            backup_path.unlink(missing_ok=True)
        raise
    _retain_backup(settings, backup_path, action="peer.update", interface=conf.stem, resource=peer_id,
                   sidecar_text=sidecar_text_before, boot_persistent=boot_before,
                   kernel_present=live_present_before, link_up=live_up_before)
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
    sidecar_before = _sidecar_path(settings, conf.stem)
    sidecar_text_before = sidecar_before.read_text(encoding="utf-8") if sidecar_before.exists() else None
    boot_before = _read_sidecar(settings, conf.stem).get("boot_persistent", True)
    live_present_before, live_up_before = _live_state(conf.stem)
    backup_path = backup(conf)
    try:
        cfg.remove_peer(peer_id)
        _write_preserve(conf, cfg.render())
        _apply_peer_change(conf.stem, conf)
    except Exception:
        try:
            restore(backup_path, conf)
            _reapply_original(conf)
        finally:
            backup_path.unlink(missing_ok=True)
        raise
    _retain_backup(settings, backup_path, action="peer.delete", interface=conf.stem, resource=peer_id,
                   sidecar_text=sidecar_text_before, boot_persistent=boot_before,
                   kernel_present=live_present_before, link_up=live_up_before)
    return {"peer_id": peer_id, "interface_id": conf.stem, "deleted": True}



def _allocate_tunnel_addresses(cfg, address: str | None) -> list[str]:
    networks = datapath.parse_networks(address)
    if not networks:
        raise ValueError("interface has no address to allocate a tunnel address from")
    used: set[int] = set()
    for part in [p.strip() for p in str(address).split(",") if p.strip()]:
        used.add(int(ipaddress.ip_interface(part).ip))
    for peer in cfg.peers():
        for allowed in peer.allowed_ips or []:
            try:
                used.add(int(ipaddress.ip_interface(allowed).ip))
            except ValueError:
                continue
    peer_networks: list = []
    for peer in cfg.peers():
        for allowed in peer.allowed_ips or []:
            try:
                peer_networks.append(ipaddress.ip_network(allowed, strict=False))
            except ValueError:
                continue

    def _in_peer_subnet(candidate: int, family: int) -> bool:
        ip = ipaddress.ip_address(candidate)
        return any(net.version == family and ip in net for net in peer_networks)

    allocated: list[str] = []
    seen_families: set[int] = set()
    for network in networks:
        family = network.version
        if family in seen_families:
            continue
        seen_families.add(family)
        host = int(network.network_address) + 1
        broadcast = int(network.broadcast_address)
        while host < broadcast and (host in used or _in_peer_subnet(host, family)):
            host += 1
        if host >= broadcast:
            raise AgentError("conflict", "no free tunnel address in interface subnet")
        used.add(host)
        allocated.append(f"{ipaddress.ip_address(host)}/{network.max_prefixlen}")
    return allocated


def _client_profile_create_inner(settings: object, params: dict) -> dict:
    from .wireguard_config import WgPeer

    interface = params.get("interface_id") or params.get("interface")
    conf, cfg, original = _load_conf(settings, interface)
    section = cfg.find_interface()
    if section is None:
        raise AgentError("not_found", f"interface {interface} not found")
    name = params.get("name")
    if not isinstance(name, str) or not name.strip() or any(c in name for c in ("\n", "\r", "#")):
        raise ValueError("name must be a single-line string without '#'")
    name = name.strip()
    mode = params.get("mode")
    if mode not in ("split", "full"):
        raise ValueError("mode must be 'split' or 'full'")
    endpoint = validate_endpoint(params.get("endpoint"))
    if endpoint is None:
        raise ValueError("endpoint is required to create a client profile")
    split_networks = validate_allowed_ips(params.get("split_networks") or [])
    exclusions = validate_allowed_ips(params.get("exclusions") or [])
    dns_servers = params.get("dns_servers") or []
    if not isinstance(dns_servers, list):
        raise ValueError("dns_servers must be a list of IP addresses")
    for server in dns_servers:
        if not isinstance(server, str):
            raise ValueError("dns_servers must be a list of IP addresses")
        try:
            ipaddress.ip_address(server)
        except ValueError as exc:
            raise ValueError(f"invalid dns server: {server!r}") from exc
    keepalive = validate_keepalive(params.get("persistent_keepalive"))
    mtu = validate_mtu(params.get("mtu"))
    if mtu is None and section.get("MTU"):
        try:
            mtu = validate_mtu(int(section.get("MTU")))
        except (TypeError, ValueError):
            mtu = None

    tunnel_addresses = _allocate_tunnel_addresses(cfg, section.get("Address"))
    client_private, client_public = genkey()
    server_public = _public_from_private(_read_private_key(conf))
    if not server_public:
        raise AgentError("internal_error", "could not derive server public key")

    sidecar_before = _sidecar_path(settings, conf.stem)
    sidecar_text_before = sidecar_before.read_text(encoding="utf-8") if sidecar_before.exists() else None
    boot_before = _read_sidecar(settings, conf.stem).get("boot_persistent", True)
    live_present_before, live_up_before = _live_state(conf.stem)
    backup_path = backup(conf)
    try:
        cfg.add_peer(WgPeer(public_key=client_public, allowed_ips=tunnel_addresses, name=name))
        _write_preserve(conf, cfg.render())
        _apply_peer_change(conf.stem, conf)
    except Exception:
        try:
            restore(backup_path, conf)
            _reapply_original(conf)
        finally:
            backup_path.unlink(missing_ok=True)
        raise
    _retain_backup(settings, backup_path, action="client_profile.create", interface=conf.stem, resource=client_public,
                   sidecar_text=sidecar_text_before, boot_persistent=boot_before,
                   kernel_present=live_present_before, link_up=live_up_before)

    if mode == "full":
        mode_networks = list(exclusions) + ["0.0.0.0/0"]
        if any(isinstance(n, ipaddress.IPv6Network) for n in datapath.parse_networks(section.get("Address"))):
            mode_networks.append("::/0")
    else:
        mode_networks = split_networks or [str(n) for n in datapath.parse_networks(section.get("Address"))]

    client_lines = [
        "[Interface]",
        f"PrivateKey = {client_private}",
        f"Address = {', '.join(tunnel_addresses)}",
    ]
    if dns_servers:
        client_lines.append(f"DNS = {', '.join(dns_servers)}")
    if mtu:
        client_lines.append(f"MTU = {mtu}")
    client_lines += [
        "",
        "[Peer]",
        f"PublicKey = {server_public}",
        f"Endpoint = {endpoint}",
        f"AllowedIPs = {', '.join(mode_networks)}",
    ]
    if keepalive:
        client_lines.append(f"PersistentKeepalive = {keepalive}")

    return {
        "peer_public_key": client_public,
        "tunnel_addresses": tunnel_addresses,
        "client_config": "\n".join(client_lines) + "\n",
        "mode": mode,
        "interface_id": conf.stem,
        "name": name,
    }


def client_profile_create(settings: object, params: dict) -> dict:
    interface = validate_interface_name(params.get("interface_id") or params.get("interface"))
    with _iface_lock(interface):
        return _client_profile_create_inner(settings, params)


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
        for part in [p.strip() for p in str(orig_addr).split(",") if p.strip()]:
            wireguard._run(["ip", "address", "add", part, "dev", name])
    link = ["ip", "link", "set", "dev", name]
    if orig_mtu:
        link += ["mtu", orig_mtu]
    link.append("up")
    wireguard._run(link)

def _reapply_original(conf: Path, restore_runtime: bool | None = None) -> None:
    name = conf.stem
    if restore_runtime is None:
        # Peer/profile rollback on a stopped interface must not resurrect it;
        # only re-apply when the kernel interface is actually present now.
        restore_runtime = _kernel_present(name)
    if not restore_runtime:
        return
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
