"""Minimal WireGuard config model: parse/render preserving unknown keys, atomic write, backup/restore."""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

# Keys understood for peers/interfaces; anything else is preserved verbatim as `extra`.
PEER_KNOWN = {"PublicKey", "PresharedKey", "AllowedIPs", "Endpoint", "PersistentKeepalive"}
INTERFACE_KNOWN = {"PrivateKey", "ListenPort", "Address", "DNS", "MTU", "Table", "FwMark",
                   "PreUp", "PostUp", "PreDown", "PostDown", "SaveConfig"}


@dataclass
class WgPeer:
    public_key: str
    preshared_key: str | None = None
    endpoint: str | None = None
    allowed_ips: list[str] = field(default_factory=list)
    persistent_keepalive: int | None = None
    name: str | None = None
    extra: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class WgSection:
    header: str
    entries: list[tuple[str, str]] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    name: str | None = None

    @property
    def is_interface(self) -> bool:
        return self.header.strip().lower() == "[interface]"

    @property
    def is_peer(self) -> bool:
        return self.header.strip().lower() == "[peer]"

    def get(self, key: str) -> str | None:
        lowered = key.lower()
        for k, v in self.entries:
            if k.lower() == lowered:
                return v
        return None

    @property
    def entries_map(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for k, v in self.entries:
            result[k] = v
        return result

    def set(self, key: str, value: str | None) -> None:
        lowered = key.lower()
        for index, (k, _v) in enumerate(self.entries):
            if k.lower() == lowered:
                if value is None:
                    del self.entries[index]
                else:
                    self.entries[index] = (k, value)
                return
        if value is not None:
            self.entries.append((key, value))


@dataclass
class WgConfig:
    sections: list[WgSection] = field(default_factory=list)
    preamble: list[str] = field(default_factory=list)

    def find_interface(self) -> WgSection | None:
        for section in self.sections:
            if section.is_interface:
                return section
        return None

    def find_peer(self, public_key: str) -> WgPeer | None:
        for section in self.sections:
            if not section.is_peer:
                continue
            if section.get("PublicKey") == public_key:
                return _peer_from_section(section)
        return None

    def peers(self) -> list[WgPeer]:
        return [_peer_from_section(s) for s in self.sections if s.is_peer and s.get("PublicKey")]

    def add_peer(self, peer: WgPeer) -> None:
        section = WgSection(header="[Peer]", name=peer.name)
        _apply_peer_to_section(section, peer)
        self.sections.append(section)

    def update_peer(self, public_key: str, **fields) -> bool:
        for section in self.sections:
            if section.is_peer and section.get("PublicKey") == public_key:
                _update_peer_section(section, fields)
                return True
        return False

    def remove_peer(self, public_key: str) -> bool:
        for index, section in enumerate(self.sections):
            if section.is_peer and section.get("PublicKey") == public_key:
                del self.sections[index]
                return True
        return False

    def set_interface(self, **fields) -> bool:
        section = self.find_interface()
        if section is None:
            return False
        if "listen_port" in fields and fields["listen_port"] is not None:
            section.set("ListenPort", str(fields["listen_port"]))
        if "address" in fields:
            section.set("Address", fields["address"])
        if "mtu" in fields:
            section.set("MTU", None if fields["mtu"] is None else str(fields["mtu"]))
        if "private_key" in fields and fields["private_key"] is not None:
            section.set("PrivateKey", fields["private_key"])
        return True

    def render(self) -> str:
        blocks: list[str] = list(self.preamble)
        for section in self.sections:
            lines = [section.header]
            for comment in section.comments:
                lines.append(comment)
            if section.is_peer and section.name:
                lines.append(f"# name={section.name}")
            for key, value in section.entries:
                lines.append(f"{key} = {value}")
            blocks.append("\n".join(lines))
        return "\n\n".join(b.strip("\n") for b in blocks if b.strip()) + "\n"


def _split_list(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _peer_from_section(section: WgSection) -> WgPeer:
    keepalive_raw = section.get("PersistentKeepalive")
    keepalive = None
    if keepalive_raw is not None:
        try:
            keepalive = int(keepalive_raw)
        except ValueError:
            keepalive = None
    known_lower = {k.lower() for k in PEER_KNOWN}
    extra = [(k, v) for k, v in section.entries if k.lower() not in known_lower]
    name = section.name
    return WgPeer(
        public_key=section.get("PublicKey") or "",
        preshared_key=section.get("PresharedKey"),
        endpoint=section.get("Endpoint"),
        allowed_ips=_split_list(section.get("AllowedIPs")),
        persistent_keepalive=keepalive,
        name=name,
        extra=extra,
    )


def _apply_peer_to_section(section: WgSection, peer: WgPeer) -> None:
    section.set("PublicKey", peer.public_key)
    section.set("PresharedKey", peer.preshared_key)
    section.set("AllowedIPs", ", ".join(peer.allowed_ips) if peer.allowed_ips else None)
    section.set("Endpoint", peer.endpoint)
    section.set("PersistentKeepalive", None if peer.persistent_keepalive is None else str(peer.persistent_keepalive))
    for key, value in peer.extra:
        section.set(key, value)


def _update_peer_section(section: WgSection, fields: dict) -> None:
    if fields.get("endpoint", ...) is not ...:
        section.set("Endpoint", fields["endpoint"])
    if fields.get("allowed_ips", ...) is not ...:
        section.set("AllowedIPs", ", ".join(fields["allowed_ips"] or []) or None)
    if fields.get("persistent_keepalive", ...) is not ...:
        section.set("PersistentKeepalive",
                    None if fields["persistent_keepalive"] is None else str(fields["persistent_keepalive"]))
    if fields.get("preshared_key", ...) is not ...:
        section.set("PresharedKey", fields["preshared_key"])
    if fields.get("name", ...) is not ...:
        section.name = fields["name"]


def parse_wg(text: str) -> WgConfig:
    config = WgConfig()
    current: WgSection | None = None
    pending_name: str | None = None
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            # peer name marker: `# name=...`
            body = stripped[1:].strip()
            if body.lower().startswith("name="):
                pending_name = body.split("=", 1)[1].strip()
                if current is not None and current.is_peer:
                    current.name = pending_name
                continue
            # preserve other comments on the current section
            if current is not None:
                current.comments.append(stripped)
            else:
                config.preamble.append(stripped)
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            current = WgSection(header=stripped)
            if current.is_peer and pending_name:
                current.name = pending_name
            pending_name = None
            config.sections.append(current)
            continue
        if "=" in stripped and current is not None:
            key, value = stripped.split("=", 1)
            current.entries.append((key.strip(), value.strip()))
        elif current is None:
            config.preamble.append(stripped)
    return config


def write_atomic(path: Path, content: str, mode: int = 0o600, uid: int = -1, gid: int = -1) -> None:
    path = Path(path)
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        if uid >= 0 or gid >= 0:
            try:
                os.chown(tmp, uid, gid)
            except (PermissionError, OSError):
                pass
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def backup(path: Path) -> Path:
    path = Path(path)
    backup_path = path.with_suffix(path.suffix + ".bak")
    shutil.copy2(path, backup_path)
    return backup_path


def restore(backup_path: Path, path: Path) -> None:
    shutil.copy2(backup_path, path)
