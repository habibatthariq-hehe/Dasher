import hashlib
import ipaddress
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix fallback
    fcntl = None

from ...core.distro import bind_service_unit
from ..core.config import AgentSettings
from ..ipc.protocol import AgentError, AgentRequest
from . import bind9_zone, transaction, wireguard
from .diff import unified_diff
from .health import service_health

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
ZONE_RE = re.compile(r'zone\s+"([^"]+)"\s*\{', re.IGNORECASE)
NAMED_UNIT = bind_service_unit()
SELINUXFS = Path("/sys/fs/selinux")
STAGED_CANDIDATE_MAX_AGE_SECONDS = 86400


def _param(parameters: dict, key: str):
    if key not in parameters or parameters[key] is None:
        raise ValueError(f"missing parameter: {key}")
    return parameters[key]


def _str_param(parameters: dict, key: str) -> str:
    return str(_param(parameters, key))


def _normalize_zone(zone: str) -> str:
    cleaned = zone.strip()
    if cleaned.endswith(".") and not cleaned.endswith(".."):
        cleaned = cleaned[:-1]
    return cleaned


def _ttl_param(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("ttl must be an integer")
    if isinstance(value, int):
        ttl = value
    elif isinstance(value, str) and value.strip().isdigit():
        ttl = int(value.strip())
    else:
        raise ValueError("ttl must be an integer")
    if not 0 <= ttl <= 2147483647:
        raise ValueError("ttl must be between 0 and 2147483647")
    return ttl


def _zone_path(settings: AgentSettings, zone: str) -> Path:
    base = Path(settings.zone_dir).resolve()
    normalized = _normalize_zone(zone)
    if normalized in ("@", "*") or "*" in normalized or not bind9_zone.valid_dns_name(normalized):
        raise ValueError("invalid zone name")
    path = (base / f"{normalized}.zone").resolve()
    if base not in path.parents:
        raise ValueError("invalid zone name or path")
    return path


def _named_conf(settings: AgentSettings) -> Path:
    return Path(settings.config_paths["bind9"])


# --- named.conf scanning (comment/string aware, offsets preserved) ---


def _conf_without_comments(content: str) -> str:
    out: list[str] = []
    index = 0
    in_quote = False
    while index < len(content):
        char = content[index]
        nxt = content[index + 1] if index + 1 < len(content) else ""
        if in_quote:
            out.append(char)
            if char == "\\" and nxt:
                out.append(nxt)
                index += 2
                continue
            if char == '"':
                in_quote = False
            index += 1
            continue
        if char == '"':
            in_quote = True
            out.append(char)
            index += 1
            continue
        if char == "/" and nxt == "/":
            while index < len(content) and content[index] != "\n":
                out.append(" ")
                index += 1
            continue
        if char == "/" and nxt == "*":
            out.append("  ")
            index += 2
            while index < len(content) and content[index:index + 2] != "*/":
                out.append("\n" if content[index] == "\n" else " ")
                index += 1
            if index < len(content):
                out.append("  ")
                index += 2
            continue
        if char == "#":
            while index < len(content) and content[index] != "\n":
                out.append(" ")
                index += 1
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _blank_strings(content: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(content):
        char = content[index]
        if char != '"':
            out.append(char)
            index += 1
            continue
        out.append('"')
        index += 1
        while index < len(content) and content[index] != '"':
            if content[index] == "\\" and index + 1 < len(content):
                out.append("  ")
                index += 2
            else:
                out.append("\n" if content[index] == "\n" else " ")
                index += 1
        if index < len(content):
            out.append('"')
            index += 1
    return "".join(out)


def _unescape_conf_string(value: str) -> str:
    return re.sub(r"\\(.)", r"\1", value)


def _find_zone_blocks(content: str) -> list[tuple[int, int, str]]:
    clean = _conf_without_comments(content)
    blocks: list[tuple[int, int, str]] = []
    for match in re.finditer(r'\bzone\s+(?:"((?:\\.|[^"\\])*)"|([A-Za-z0-9_.\-]+))\s*\{', clean):
        name = _unescape_conf_string(match.group(1) if match.group(1) is not None else match.group(2))
        depth = 0
        in_quote = False
        escaped = False
        end = None
        for index in range(match.end() - 1, len(clean)):
            char = clean[index]
            if escaped:
                escaped = False
                continue
            if in_quote and char == "\\":
                escaped = True
            elif char == '"':
                in_quote = not in_quote
            elif not in_quote and char == "{":
                depth += 1
            elif not in_quote and char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end is None:
            continue
        while end < len(clean) and clean[end] in " \t":
            end += 1
        if end < len(clean) and clean[end] == ";":
            end += 1
        blocks.append((match.start(), end, name))
    return blocks


def _conf_events(content: str) -> list[tuple[int, str, object]]:
    clean = _conf_without_comments(content)
    events: list[tuple[int, str, object]] = [(start, "zone", (start, end, name)) for start, end, name in _find_zone_blocks(content)]
    for match in re.finditer(r'\binclude\s+"((?:\\.|[^"\\])*)"\s*;', clean):
        events.append((match.start(), "include", _unescape_conf_string(match.group(1))))
    events.sort(key=lambda item: item[0])
    return events


def _declared_zones(settings: AgentSettings) -> list[dict]:
    results: list[dict] = []
    seen_files: set[Path] = set()

    def scan(path: Path, depth: int) -> None:
        if depth > 8:
            return
        try:
            resolved = path.resolve()
        except OSError:
            return
        if resolved in seen_files:
            return
        seen_files.add(resolved)
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            return
        clean = _conf_without_comments(content)
        for _pos, kind, payload in _conf_events(content):
            if kind == "zone":
                start, end, name = payload  # type: ignore[misc]
                file_match = re.search(r'\bfile\s+"((?:\\.|[^"\\])*)"\s*;', clean[start:end])
                declared_file = _unescape_conf_string(file_match.group(1)) if file_match else None
                type_match = re.search(r"\btype\s+([A-Za-z]+)\s*;", clean[start:end])
                declared_type = type_match.group(1).lower() if type_match else None
                results.append({"name": name, "file": declared_file, "source": str(path), "type": declared_type})
            else:
                included = Path(str(payload))
                if not included.is_absolute():
                    included = path.parent / included
                scan(included, depth + 1)

    scan(_named_conf(settings), 0)
    return results


def _declared_zone_file(settings: AgentSettings, zone: str) -> Path | None:
    wanted = _normalize_zone(zone).lower()
    for entry in _declared_zones(settings):
        if entry["name"].lower() == wanted and entry.get("file"):
            declared = Path(entry["file"])
            if declared.is_absolute():
                return declared
            candidates = [
                _named_conf(settings).parent / declared,
                Path(settings.zone_dir) / declared,
                Path(settings.zone_dir) / declared.name,
            ]
            for candidate in candidates:
                if candidate.is_file():
                    return candidate
            return candidates[1]
    return None


def _effective_zone_path(settings: AgentSettings, zone: str) -> Path:
    declared = _declared_zone_file(settings, zone)
    managed = _zone_path(settings, zone)
    if declared is not None and declared.is_file():
        return declared
    if managed.is_file():
        return managed
    return declared or managed


def _zone_declared(settings: AgentSettings, zone: str) -> bool:
    wanted = _normalize_zone(zone).lower()
    return any(entry["name"].lower() == wanted for entry in _declared_zones(settings))


def _escape_conf_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _append_zone_block(conf_content: str, zone: str, zone_file: Path) -> str:
    cleaned = _normalize_zone(zone)
    block = (
        f'zone "{_escape_conf_string(cleaned)}" {{\n'
        f'    type master;\n    file "{_escape_conf_string(str(zone_file))}";\n}};\n'
    )
    if not conf_content:
        return block
    prefix = conf_content if conf_content.endswith("\n") else conf_content + "\n"
    return prefix + block


def _restore_selinux_context(target: Path) -> None:
    """Best-effort SELinux relabel of a file the agent just rewrote.

    Fedora and Rocky Linux run SELinux in enforcing mode by default. Zone
    and named.conf files written by the agent must carry the context that
    the distro file labelling expects or named.service cannot read them.
    No-op when SELinux is not mounted (Debian/Ubuntu) or restorecon is
    unavailable; failures never fail the already-validated write.
    """
    restorecon = shutil.which("restorecon")
    if not restorecon or not SELINUXFS.is_dir():
        return
    try:
        subprocess.run([restorecon, str(target)], capture_output=True, timeout=5, check=False, env=COMMAND_ENV)
    except (OSError, subprocess.SubprocessError):
        pass


def _write_file(settings: AgentSettings, target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
    if target.is_file() and not target.is_symlink():
        stat = target.stat()
        mode, uid, gid = stat.st_mode & 0o777, stat.st_uid, stat.st_gid
    else:
        mode, uid, gid = 0o644, os.getuid(), os.getgid()
    transaction._atomic_write(target, content, mode, uid, gid)
    _restore_selinux_context(target)


def _backup_existing(settings: AgentSettings, source: Path, backup_id: str, extra: dict | None = None) -> Path:
    backup_dir = Path(settings.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup = backup_dir / f"{backup_id}.bak"
    shutil.copy2(source, backup)
    metadata = {"path": str(source), "checksum": hashlib.sha256(backup.read_bytes()).hexdigest()}
    if extra:
        metadata.update(extra)
    (backup_dir / f"{backup_id}.json").write_text(json.dumps(metadata), encoding="utf-8")
    return backup


def _restore_backup(backup: Path, target: Path, settings: AgentSettings) -> None:
    _write_file(settings, target, backup.read_text(encoding="utf-8"))


def _reload_named(settings: AgentSettings) -> str:
    systemctl = shutil.which("systemctl")
    if not systemctl or NAMED_UNIT not in settings.service_units:
        return "skipped"
    try:
        active = subprocess.run(
            [systemctl, "is-active", "--quiet", NAMED_UNIT],
            capture_output=True, timeout=1, check=False, env=COMMAND_ENV,
        )
        if active.returncode != 0:
            return "skipped"
        reloaded = subprocess.run(
            [systemctl, "reload", NAMED_UNIT],
            capture_output=True, timeout=10, check=False, env=COMMAND_ENV,
        )
        return "reloaded" if reloaded.returncode == 0 else f"reload failed (rc={reloaded.returncode})"
    except (OSError, subprocess.SubprocessError):
        return "failed"


def _service_was_active(settings: AgentSettings) -> bool:
    try:
        return bool(service_health(settings, NAMED_UNIT).get("active"))
    except Exception:
        return False


def _service_now_active(settings: AgentSettings) -> tuple[bool, str]:
    try:
        health = service_health(settings, NAMED_UNIT)
        return bool(health.get("active")), str(health.get("detail", ""))
    except Exception as exc:
        return False, str(exc)


def _consume_adoption_token(settings: AgentSettings, token: str) -> None:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    try:
        issued_at = int(token.split(":", 1)[0])
    except (ValueError, IndexError):
        issued_at = int(time.time())
    expires_at = issued_at + bind9_zone.ADOPTION_TOKEN_MAX_AGE_SECONDS
    backup_dir = Path(settings.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = backup_dir / "consumed-adoption-tokens.lock"
    store_path = backup_dir / "consumed-adoption-tokens.json"
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        try:
            entries = json.loads(store_path.read_text(encoding="utf-8")) if store_path.is_file() else []
            if not isinstance(entries, list):
                entries = []
        except (OSError, ValueError):
            entries = []
        now = int(time.time())
        entries = [entry for entry in entries if isinstance(entry, dict) and int(entry.get("expires_at", 0)) > now]
        if any(entry.get("hash") == token_hash for entry in entries):
            raise ValueError("adoption token has already been used; fetch a new token")
        entries.append({"hash": token_hash, "expires_at": expires_at})
        transaction._atomic_write(store_path, json.dumps(entries), 0o600, os.getuid(), os.getgid())
    finally:
        os.close(descriptor)


def _detect(settings: AgentSettings) -> dict:
    named = shutil.which("named")
    checkconf = shutil.which("named-checkconf")
    checkzone = shutil.which("named-checkzone")
    version = "unknown"
    if named:
        try:
            result = subprocess.run([named, "-v"], capture_output=True, text=True, timeout=5, check=False, env=COMMAND_ENV)
            output = (result.stdout or result.stderr).strip()
            version = output.splitlines()[0] if output else "unknown"
        except (OSError, subprocess.SubprocessError):
            version = "unknown"
    unit = NAMED_UNIT
    state = "unknown"
    systemctl = shutil.which("systemctl")
    if systemctl and unit in settings.service_units:
        try:
            result = subprocess.run([systemctl, "show", "-p", "ActiveState", "--value", unit], capture_output=True, text=True, timeout=3, check=False, env=COMMAND_ENV)
            state = result.stdout.strip() or "unknown"
        except (OSError, subprocess.SubprocessError):
            state = "unknown"
    return {
        "backend": "BIND9 DNS",
        "installed": named is not None,
        "executable": named,
        "version": version,
        "config_path": str(_named_conf(settings)),
        "zone_dir": settings.zone_dir,
        "checkconf_available": checkconf is not None,
        "checkzone_available": checkzone is not None,
        "service": unit,
        "state": state,
        "active": state == "active",
    }


def _native_version(executable: str) -> str:
    try:
        result = subprocess.run(
            [executable, "-v"], capture_output=True, text=True, timeout=3, check=False, env=COMMAND_ENV
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    match = re.search(r"\b\d+\.\d+(?:\.\d+)?\b", result.stdout + result.stderr)
    return match.group(0) if match else "unknown"


def _checkconf(settings: AgentSettings) -> dict:
    executable = shutil.which("named-checkconf")
    if not executable:
        return {"available": False, "valid": False, "message": "named-checkconf not installed; cannot validate BIND9 configuration"}
    version = _native_version(executable)
    try:
        result = subprocess.run([executable, str(_named_conf(settings))], capture_output=True, text=True, timeout=10, check=False, env=COMMAND_ENV)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": True, "valid": False, "message": str(exc)}
    return {"available": True, "valid": result.returncode == 0, "version": version, "message": (result.stderr or result.stdout).strip()[:8000] or "valid"}


def _sweep_stale_candidates(base: Path) -> None:
    try:
        metas = list(base.glob("*.meta.json"))
    except OSError:
        return
    for meta_path in metas:
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if "zone" not in meta:
                continue
            if time.time() - meta_path.stat().st_mtime > STAGED_CANDIDATE_MAX_AGE_SECONDS:
                meta_path.unlink(missing_ok=True)
                (base / f"{meta_path.name.removesuffix('.meta.json')}.conf").unlink(missing_ok=True)
        except (OSError, ValueError):
            continue


def _stage_zone(settings: AgentSettings, content: str, zone: str = "", base_serial: int | None = None) -> str:
    base = Path(settings.staging_dir)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    _sweep_stale_candidates(base)
    candidate_id = uuid.uuid4().hex
    path = base / f"{candidate_id}.conf"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    meta = {
        "zone": _normalize_zone(zone),
        "base_serial": base_serial,
        "checksum": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "created_at": int(time.time()),
    }
    meta_path = base / f"{candidate_id}.meta.json"
    meta_descriptor = os.open(meta_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(meta_descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(meta))
        handle.flush()
        os.fsync(handle.fileno())
    return candidate_id


def _load_candidate(settings: AgentSettings, zone: str, candidate_id: object) -> tuple[Path, str, dict]:
    candidate = transaction._staged_path(settings, candidate_id)
    if not candidate.is_file():
        raise ValueError("candidate not found")
    meta_path = transaction._staged_meta_path(settings, candidate_id)
    if not meta_path.is_file():
        raise ValueError("candidate metadata missing; regenerate the preview")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("candidate metadata is invalid; regenerate the preview") from exc
    if _normalize_zone(str(meta.get("zone", ""))).lower() != _normalize_zone(zone).lower():
        raise ValueError("candidate was generated for a different zone")
    content = candidate.read_text(encoding="utf-8")
    expected_checksum = meta.get("checksum")
    if expected_checksum and hashlib.sha256(content.encode("utf-8")).hexdigest() != expected_checksum:
        raise ValueError("candidate was modified after staging")
    zone_file = _effective_zone_path(settings, zone)
    base_serial = meta.get("base_serial")
    if zone_file.is_file():
        current_serial = bind9_zone.parse_zone(zone_file.read_text(encoding="utf-8"))["serial"]
        if base_serial != current_serial:
            raise ValueError("zone changed since the preview; regenerate the preview")
    elif base_serial is not None:
        raise ValueError("zone changed since the preview; regenerate the preview")
    return candidate, content, meta


def _checkzone(settings: AgentSettings, zone: str, content: str) -> dict:
    executable = shutil.which("named-checkzone")
    if not executable:
        return {"available": False, "valid": False, "message": "named-checkzone not installed; cannot validate zone"}
    import uuid as _uuid

    base = Path(settings.staging_dir)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    candidate = base / f"zone-{_uuid.uuid4().hex}.conf"
    version = _native_version(executable)
    try:
        descriptor = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
        result = subprocess.run([executable, _normalize_zone(zone), str(candidate)], capture_output=True, text=True, timeout=10, check=False, env=COMMAND_ENV)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": True, "valid": False, "message": str(exc)}
    finally:
        candidate.unlink(missing_ok=True)
    message = (result.stderr or result.stdout).strip()[:8000] or ("valid" if result.returncode == 0 else f"named-checkzone failed (rc={result.returncode})")
    return {"available": True, "valid": result.returncode == 0, "version": version, "message": message}


def _list_zones(settings: AgentSettings) -> list[dict]:
    zones: list[dict] = []
    seen: set[str] = set()
    for entry in _declared_zones(settings):
        if entry["name"] == "." or entry.get("type") == "hint":
            continue
        key = entry["name"].lower()
        if key in seen:
            continue
        seen.add(key)
        zones.append({"name": entry["name"], "declared_in_named_conf": True})
    directory = Path(settings.zone_dir)
    if directory.is_dir():
        for path in sorted(directory.glob("*.zone")):
            name = path.stem
            if not name or name == "." or name.lower() in seen:
                continue
            seen.add(name.lower())
            zones.append({"name": name, "declared_in_named_conf": False})
    return zones


def _zone_records(settings: AgentSettings, zone: str) -> dict:
    if zone.strip() == ".":
        raise ValueError("the root hint zone '.' is not managed by Dasher")
    cleaned = _normalize_zone(zone)
    path = _effective_zone_path(settings, cleaned)
    if not path.is_file():
        raise AgentError("not_found", "zone not found")
    return {"zone": cleaned, **bind9_zone.parse_zone(path.read_text(encoding="utf-8"))}


def _remove_zone_block(conf_content: str, zone: str) -> tuple[str, bool]:
    wanted = _normalize_zone(zone).lower()
    removals: list[tuple[int, int]] = []
    for start, end, name in _find_zone_blocks(conf_content):
        if name.lower() != wanted:
            continue
        seg_start = start
        line_start = conf_content.rfind("\n", 0, start) + 1
        if not conf_content[line_start:start].strip():
            seg_start = line_start
        seg_end = end
        if seg_end < len(conf_content) and conf_content[seg_end] == "\n":
            seg_end += 1
        removals.append((seg_start, seg_end))
    if not removals:
        return conf_content, False
    pieces: list[str] = []
    cursor = 0
    for seg_start, seg_end in removals:
        pieces.append(conf_content[cursor:seg_start])
        cursor = seg_end
    pieces.append(conf_content[cursor:])
    return "".join(pieces), True


def _apply_zone(settings: AgentSettings, zone: str, content: str) -> dict:
    cleaned = _normalize_zone(zone)
    zone_file = _effective_zone_path(settings, cleaned)
    zone_existed = zone_file.is_file()
    backup_id = "new"
    backup: Path | None = None
    if zone_existed:
        backup_id = uuid.uuid4().hex
        backup = _backup_existing(settings, zone_file, backup_id, {"zone": cleaned})

    conf = _named_conf(settings)
    conf_existed = conf.is_file()
    conf_content = conf.read_text(encoding="utf-8") if conf_existed else ""
    new_conf = conf_content if _zone_declared(settings, cleaned) else _append_zone_block(conf_content, cleaned, zone_file)
    conf_changed = new_conf != conf_content
    conf_backup_id = None
    conf_backup: Path | None = None
    if conf_changed and conf_existed:
        conf_backup_id = uuid.uuid4().hex
        conf_backup = _backup_existing(settings, conf, conf_backup_id)

    was_active = _service_was_active(settings)
    try:
        _write_file(settings, zone_file, content)
        if conf_changed:
            _write_file(settings, conf, new_conf)
        conf_validation = _checkconf(settings)
        if not conf_validation["valid"]:
            raise ValueError(f"BIND9 validation failed: {conf_validation['message']}")
        reload_result = _reload_named(settings)
        if reload_result == "failed" or reload_result.startswith("reload failed"):
            raise ValueError(f"BIND9 reload failed: {reload_result}")
        if was_active and reload_result == "reloaded":
            now_active, detail = _service_now_active(settings)
            if not now_active:
                raise ValueError(f"BIND9 service unhealthy after reload ({detail}); changes rolled back")
    except Exception:
        try:
            if conf_changed:
                if conf_backup is not None:
                    _restore_backup(conf_backup, conf, settings)
                elif not conf_existed:
                    conf.unlink(missing_ok=True)
            if backup is not None:
                _restore_backup(backup, zone_file, settings)
            elif not zone_existed:
                zone_file.unlink(missing_ok=True)
            _reload_named(settings)
        except OSError:
            pass
        raise
    return {
        "zone": cleaned,
        "backup_id": backup_id,
        "conf_backup_id": conf_backup_id,
        "named_conf_updated": conf_changed,
        "path": str(zone_file),
        "conf_validation": conf_validation,
        "reload": reload_result,
    }


FORWARDERS_BEGIN = "// dasher-forwarders-begin"
FORWARDERS_END = "// dasher-forwarders-end"


def _find_options_brace(content: str) -> int | None:
    search = _blank_strings(_conf_without_comments(content))
    for match in re.finditer(r"\boptions\b", search):
        index = match.end()
        while index < len(search) and search[index] in " \t\r\n":
            index += 1
        if index < len(search) and search[index] == "{":
            return index
    return None


def _render_forwarders(content: str, forwarders: list[str]) -> str:
    text = content
    if FORWARDERS_BEGIN in text:
        start = text.index(FORWARDERS_BEGIN)
        end_marker = text.find(FORWARDERS_END, start)
        if end_marker == -1:
            raise ValueError("unterminated dasher-forwarders block in BIND9 configuration")
        seg_start = text.rfind("\n", 0, start) + 1
        if text[seg_start:start].strip():
            seg_start = start
        elif seg_start > 0 and text[seg_start - 1] == "\n":
            seg_start -= 1
        seg_end = end_marker + len(FORWARDERS_END)
        text = text[:seg_start] + text[seg_end:]
    elif FORWARDERS_END in text:
        raise ValueError("stray dasher-forwarders-end marker in BIND9 configuration")
    if not forwarders:
        return text
    brace = _find_options_brace(text)
    if brace is None:
        raise ValueError("no options block found in BIND9 configuration")
    block = "\n" + FORWARDERS_BEGIN + "\n    forwarders {\n"
    block += "".join(f"        {server};\n" for server in forwarders)
    block += "    };\n" + FORWARDERS_END
    return text[: brace + 1] + block + text[brace + 1:]


def _options_path(settings: AgentSettings) -> Path:
    main = _named_conf(settings)
    candidates: list[Path] = []
    seen: set[Path] = set()

    def collect(path: Path, depth: int) -> None:
        if depth > 8:
            return
        try:
            resolved = path.resolve()
        except OSError:
            return
        if resolved in seen:
            return
        seen.add(resolved)
        candidates.append(path)
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            return
        for _pos, kind, payload in _conf_events(content):
            if kind == "include":
                included = Path(str(payload))
                collect(included if included.is_absolute() else path.parent / included, depth + 1)

    collect(main, 0)
    for candidate in candidates:
        try:
            if _find_options_brace(candidate.read_text(encoding="utf-8")) is not None:
                return candidate
        except OSError:
            continue
    # Fall back to the historical behaviour for single-file configurations.
    sibling = main.parent / "named.conf.options"
    return sibling if sibling.is_file() else main


def _set_forwarders(settings: AgentSettings, parameters: dict) -> dict:
    forwarders = parameters.get("forwarders") or []
    if not isinstance(forwarders, list) or not all(isinstance(item, str) for item in forwarders):
        raise ValueError("forwarders must be a list of IP addresses")
    validated: list[str] = []
    for server in forwarders:
        try:
            canonical = str(ipaddress.ip_address(server))
        except ValueError as exc:
            raise ValueError(f"invalid forwarder: {server!r}") from exc
        if canonical not in validated:
            validated.append(canonical)
    excluded = set()
    for item in parameters.get("server_addresses") or []:
        try:
            excluded.add(str(ipaddress.ip_address(str(item))))
        except ValueError:
            continue
    # A forwarder pointing at any local address would loop through this
    # resolver. Client DNS settings are not local addresses by themselves,
    # so the authoritative exclusion set is derived from interfaces here.
    addr_result = wireguard._run(["ip", "-j", "addr", "show"])
    if addr_result is not None and addr_result.returncode == 0:
        try:
            for row in json.loads(addr_result.stdout or "[]"):
                for info in row.get("addr_info") or []:
                    if info.get("local"):
                        excluded.add(str(ipaddress.ip_address(info["local"])))
        except (ValueError, TypeError):
            pass
    if set(validated) & excluded:
        raise ValueError("a forwarder must not point to this server itself")

    target = _options_path(settings)
    original = target.read_text(encoding="utf-8") if target.is_file() else ""
    updated = _render_forwarders(original, validated)
    if updated == original:
        return {"forwarders_applied": validated, "changed": False, "path": str(target)}

    backup_id = "new"
    backup_file: Path | None = None
    if target.is_file():
        backup_id = uuid.uuid4().hex
        backup_file = _backup_existing(settings, target, backup_id)

    was_active = _service_was_active(settings)
    _write_file(settings, target, updated)

    validation = _checkconf(settings)
    if not validation["valid"]:
        if backup_file is not None:
            _restore_backup(backup_file, target, settings)
        else:
            target.unlink(missing_ok=True)
        raise ValueError(f"BIND9 validation failed: {validation['message']}")

    reload_result = _reload_named(settings)
    if was_active and reload_result == "reloaded":
        now_active, detail = _service_now_active(settings)
        if not now_active:
            if backup_file is not None:
                _restore_backup(backup_file, target, settings)
            else:
                target.unlink(missing_ok=True)
            _reload_named(settings)
            raise ValueError(f"BIND9 service unhealthy after reload ({detail}); forwarders rolled back")
    return {
        "forwarders_applied": validated,
        "changed": True,
        "backup_id": backup_id,
        "path": str(target),
        "validation": validation,
        "reload": reload_result,
    }


_INITIAL_ZONE_ERROR_PATTERNS = ("has no address records", "has no NS records", "not loaded due to errors")


def _zone_is_initial_zone(content: str, zone: str) -> bool:
    """True while a zone still lacks its NS records or in-zone NS glue."""
    parsed = bind9_zone.parse_zone(content)
    records = parsed["records"]
    glue_names = {
        str(record["name"]).rstrip(".").lower()
        for record in records
        if str(record["type"]).upper() in ("A", "AAAA")
    }
    zone_clean = _normalize_zone(zone).lower()
    has_ns = False
    for record in records:
        if str(record["type"]).upper() != "NS":
            continue
        has_ns = True
        target = str(record["value"]).rstrip(".")
        if target.lower() == zone_clean:
            relative = "@"
        elif target.lower().endswith(f".{zone_clean}"):
            relative = target[: -(len(zone_clean) + 1)]
        else:
            continue  # external nameserver needs no glue in this zone
        if relative.lower() not in glue_names:
            return True
    return not has_ns


def _initial_zone_validation_ok(validation: dict) -> bool:
    """True when the only checkzone errors are missing-NS/glue errors.

    A brand-new zone cannot pass named-checkzone with only an NS record (no
    glue address yet) or only a glue record (no NS yet); the operator adds
    the missing half in the next change. Any other error stays fatal.
    """
    if validation.get("valid"):
        return True
    if not validation.get("available", True):
        return False
    lines = [line.strip() for line in str(validation.get("message") or "").splitlines() if line.strip()]

    def informational(line: str) -> bool:
        return (
            "loaded serial" in line
            or line == "OK"
            or ("loading from master file" in line and "failed" in line)
        )

    error_lines = [line for line in lines if not informational(line)]
    if not error_lines:
        return False
    return all(any(pattern in line for pattern in _INITIAL_ZONE_ERROR_PATTERNS) for line in error_lines)


def _rename_zone_suffix(token: str, old: str, new: str) -> str:
    if not token.endswith("."):
        return token
    core = token[:-1]
    if core.lower() == old.lower():
        return f"{new}."
    suffix = f".{old}"
    if core.lower().endswith(suffix.lower()):
        return core[: len(core) - len(suffix)] + f".{new}."
    return token


def _rename_zone(settings: AgentSettings, parameters: dict) -> dict:
    old_raw = _str_param(parameters, "zone")
    if old_raw.strip() == ".":
        raise ValueError("the root hint zone '.' is not managed by Dasher")
    old = _normalize_zone(old_raw)
    if any(entry["name"].lower() == old.lower() and entry.get("type") == "hint" for entry in _declared_zones(settings)):
        raise ValueError(f"zone '{old}' is a hint zone and is not managed by Dasher")
    new = _normalize_zone(_str_param(parameters, "new_zone"))
    _zone_path(settings, new)
    if old.lower() == new.lower():
        raise ValueError("new zone name must differ from the current zone name")
    old_path = _effective_zone_path(settings, old)
    if not old_path.is_file():
        raise AgentError("not_found", "zone not found")
    new_path = _zone_path(settings, new)
    if _zone_declared(settings, new) or new_path.is_file():
        raise AgentError("conflict", "target zone already exists")

    old_content = old_path.read_text(encoding="utf-8")
    parsed = bind9_zone.parse_zone(old_content)
    records = []
    for record in parsed["records"]:
        renamed_value = record["value"]
        if record["type"] not in ("TXT", "A", "AAAA"):
            renamed_value = " ".join(_rename_zone_suffix(token, old, new) for token in renamed_value.split())
        records.append({**record, "value": renamed_value})
    serial = (parsed["serial"] or 0) + 1
    new_content = bind9_zone.render_zone(new, records, serial, old_content, ttl=int(parsed.get("default_ttl") or 3600))
    soa = parsed.get("soa") or {}
    if soa.get("mname") and soa.get("rname"):
        new_mname = _rename_zone_suffix(soa["mname"], old, new)
        new_rname = _rename_zone_suffix(soa["rname"], old, new)
        new_content = new_content.replace(f"SOA {soa['mname']} {soa['rname']}", f"SOA {new_mname} {new_rname}", 1)

    validation = _checkzone(settings, new, new_content)
    if not validation["valid"]:
        raise ValueError(f"zone validation failed: {validation['message']}")

    sources: list[Path] = []
    for entry in _declared_zones(settings):
        if entry["name"].lower() == old.lower():
            source = Path(entry["source"])
            if source not in sources:
                sources.append(source)
    if not sources:
        sources = [_named_conf(settings)]

    backup_id = uuid.uuid4().hex
    zone_backup = _backup_existing(settings, old_path, backup_id, {"zone": old})
    conf_backups: list[tuple[Path, Path]] = []
    conf_updates: list[tuple[Path, str]] = []
    for index, source in enumerate(sources):
        source_content = source.read_text(encoding="utf-8") if source.is_file() else ""
        updated_source, _removed = _remove_zone_block(source_content, old)
        updated_source = _append_zone_block(updated_source, new, new_path)
        if source.is_file():
            conf_backups.append((source, _backup_existing(settings, source, uuid.uuid4().hex)))
        conf_updates.append((source, updated_source))

    was_active = _service_was_active(settings)
    conf_validation: dict = {"available": False, "valid": True, "message": "ok"}
    reload_result = "skipped"
    try:
        _write_file(settings, new_path, new_content)
        for source, updated_source in conf_updates:
            _write_file(settings, source, updated_source)
        conf_validation = _checkconf(settings)
        if not conf_validation["valid"]:
            raise ValueError(f"BIND9 validation failed: {conf_validation['message']}")
        old_path.unlink()
        reload_result = _reload_named(settings)
        if reload_result == "failed" or reload_result.startswith("reload failed"):
            raise ValueError(f"BIND9 reload failed: {reload_result}")
        if was_active and reload_result == "reloaded":
            now_active, detail = _service_now_active(settings)
            if not now_active:
                raise ValueError(f"BIND9 service unhealthy after reload ({detail}); rename rolled back")
    except Exception:
        for source, conf_backup in conf_backups:
            try:
                _restore_backup(conf_backup, source, settings)
            except OSError:
                pass
        try:
            _restore_backup(zone_backup, old_path, settings)
        except OSError:
            pass
        new_path.unlink(missing_ok=True)
        try:
            _reload_named(settings)
        except Exception:
            pass
        raise
    return {
        "renamed": True,
        "zone": new,
        "previous": old,
        "backup_id": backup_id,
        "named_conf_updated": True,
        "path": str(new_path),
        "validation": validation,
        "conf_validation": conf_validation,
        "reload": reload_result,
    }


def dispatch_bind9(settings: AgentSettings, request: AgentRequest) -> dict:
    operation = request.operation
    parameters = request.parameters

    if operation in ("dns.bind9.detect", "dns.bind9.status"):
        return _detect(settings)
    if operation == "dns.bind9.checkconf":
        return _checkconf(settings)
    if operation == "dns.bind9.zones":
        return {"zones": _list_zones(settings)}
    if operation == "dns.bind9.zone":
        return _zone_records(settings, _str_param(parameters, "zone"))
    if operation == "dns.bind9.calculate":
        network = _str_param(parameters, "network")
        return {"reverse_zone": bind9_zone.reverse_zone_name(network), "network": network}
    if operation == "dns.bind9.zone.preview":
        raw_zone = _str_param(parameters, "zone")
        zone = _normalize_zone(raw_zone)
        _zone_path(settings, zone)  # validate early (declared external files are still checked below)
        name = _str_param(parameters, "name")
        rtype = str(parameters.get("record_type", "A"))
        value = str(parameters.get("value", ""))
        ttl = _ttl_param(parameters.get("ttl", 3600))
        path = _effective_zone_path(settings, zone)
        content = path.read_text(encoding="utf-8") if path.is_file() else ""
        action = str(parameters.get("action", "add"))
        if action == "delete":
            target = f"{raw_zone}:{name}:{rtype.strip().upper()}"
            token = str(parameters.get("adoption_token", ""))
            bind9_zone.verify_adoption(
                "record", target, token, bind9_zone._adoption_secret(settings)
            )
            _consume_adoption_token(settings, token)
            candidate = bind9_zone.delete_record(content, zone, name, rtype, str(parameters.get("value", "")))
        elif action == "add":
            candidate = bind9_zone.add_record(content, zone, name, rtype, value, ttl=ttl)
        elif action == "update":
            candidate = bind9_zone.update_record(
                content, zone, name, rtype, value, ttl=ttl, old_value=str(parameters.get("old_value", ""))
            )
        else:
            raise ValueError("unknown record action")
        validation = _checkzone(settings, zone, candidate)
        if not validation["valid"]:
            if (not path.is_file() or _zone_is_initial_zone(content, zone)) and _initial_zone_validation_ok(validation):
                validation = {**validation, "valid": True, "message": "initial zone: add the matching NS/glue record next; " + str(validation.get("message") or "")}
            else:
                hint = "; add the missing NS or glue A/AAAA record (for example ns1." + zone + ") to complete the zone" if _initial_zone_validation_ok(validation) else ""
                raise ValueError(f"zone validation failed: {validation['message']}{hint}")
        base_serial = bind9_zone.parse_zone(content)["serial"] if path.is_file() else None
        staged = _stage_zone(settings, candidate, zone, base_serial)
        return {"candidate_id": staged, "zone": zone, "preview": candidate, "diff": unified_diff(content, candidate), "validation": validation}
    if operation == "dns.bind9.zone.apply":
        zone = _normalize_zone(_str_param(parameters, "zone"))
        candidate_path, content, meta = _load_candidate(settings, zone, parameters.get("candidate_id"))
        validation = _checkzone(settings, zone, content)
        if not validation["valid"]:
            apply_zone_path = _effective_zone_path(settings, zone)
            current_content = apply_zone_path.read_text(encoding="utf-8") if apply_zone_path.is_file() else ""
            if (not apply_zone_path.is_file() or _zone_is_initial_zone(current_content, zone)) and _initial_zone_validation_ok(validation):
                validation = {**validation, "valid": True, "message": "initial zone: add the matching NS/glue record next; " + str(validation.get("message") or "")}
            else:
                hint = "; add the missing NS or glue A/AAAA record (for example ns1." + zone + ") to complete the zone" if _initial_zone_validation_ok(validation) else ""
                raise ValueError(f"zone validation failed: {validation['message']}{hint}")
        if parameters.get("dry_run"):
            return {"applied": False, "dry_run": True, "zone": zone, "preview": content, "validation": validation}
        result = _apply_zone(settings, zone, content)
        candidate_path.unlink(missing_ok=True)
        transaction._staged_meta_path(settings, parameters.get("candidate_id")).unlink(missing_ok=True)
        return {
            "applied": True,
            **result,
            "validation": validation,
            "health": service_health(settings, NAMED_UNIT),
        }
    if operation == "dns.bind9.adoption.token":
        action = _str_param(parameters, "action")
        target = _str_param(parameters, "target")
        if action not in ("zone", "record"):
            raise ValueError(f"unsupported adoption action: {action}")
        token = bind9_zone.adoption_token(action, target, bind9_zone._adoption_secret(settings))
        return {"action": action, "target": target, "token": token}
    if operation == "dns.bind9.zone.rename":
        return _rename_zone(settings, parameters)
    if operation == "dns.bind9.forwarders.set":
        return _set_forwarders(settings, parameters)
    if operation == "dns.bind9.zone.delete":
        raw_zone = _str_param(parameters, "zone")
        if raw_zone.strip() == ".":
            raise ValueError("the root hint zone '.' is not managed by Dasher and cannot be deleted")
        zone = _normalize_zone(raw_zone)
        if any(entry["name"].lower() == zone.lower() and entry.get("type") == "hint" for entry in _declared_zones(settings)):
            raise ValueError(f"zone '{zone}' is a hint zone and is not managed by Dasher")
        adoption_token = str(parameters.get("adoption_token", ""))
        bind9_zone.verify_adoption(
            "zone", raw_zone, adoption_token, bind9_zone._adoption_secret(settings)
        )
        _consume_adoption_token(settings, adoption_token)
        zone_file = _effective_zone_path(settings, zone)
        if not zone_file.is_file():
            raise AgentError("not_found", "zone not found")
        zone_content = zone_file.read_text(encoding="utf-8")

        # Locate every config file declaring this zone (main file and includes).
        sources: list[Path] = []
        for entry in _declared_zones(settings):
            if entry["name"].lower() == zone.lower():
                source = Path(entry["source"])
                if source not in sources:
                    sources.append(source)

        backup_id = uuid.uuid4().hex
        zone_backup = _backup_existing(settings, zone_file, backup_id, {"zone": zone})
        conf_backups: list[tuple[Path, Path, str]] = []
        conf_updates: list[tuple[Path, str]] = []
        removed_any = False
        for index, source in enumerate(sources):
            source_content = source.read_text(encoding="utf-8") if source.is_file() else ""
            updated_source, removed = _remove_zone_block(source_content, zone)
            if removed:
                removed_any = True
                conf_backup_id = f"{backup_id}-{index}" if index else backup_id
                # Zone backup above already used backup_id; give conf backups their own ids.
                conf_backup_id = uuid.uuid4().hex
                conf_backups.append((source, _backup_existing(settings, source, conf_backup_id), conf_backup_id))
                conf_updates.append((source, updated_source))

        conf_validation: dict = {"available": False, "valid": True, "message": "named.conf unchanged"}
        was_active = _service_was_active(settings)
        reload_result = "skipped"
        try:
            for source, updated_source in conf_updates:
                _write_file(settings, source, updated_source)
            if conf_updates:
                conf_validation = _checkconf(settings)
                if not conf_validation["valid"]:
                    raise ValueError(f"BIND9 validation failed: {conf_validation['message']}")
            zone_file.unlink()
            reload_result = _reload_named(settings) if removed_any else "skipped"
            if reload_result == "failed" or reload_result.startswith("reload failed"):
                raise ValueError(f"BIND9 reload failed: {reload_result}")
            if was_active and reload_result == "reloaded":
                now_active, detail = _service_now_active(settings)
                if not now_active:
                    raise ValueError(f"BIND9 service unhealthy after reload ({detail}); delete rolled back")
        except Exception:
            for source, conf_backup, _cid in conf_backups:
                try:
                    _restore_backup(conf_backup, source, settings)
                except OSError:
                    pass
            try:
                _restore_backup(zone_backup, zone_file, settings)
            except OSError:
                pass
            try:
                _reload_named(settings)
            except Exception:
                pass
            raise
        return {
            "deleted": True,
            "zone": zone,
            "backup_id": backup_id,
            "named_conf_updated": bool(removed_any),
            "diff": unified_diff(zone_content, ""),
            "validation": conf_validation,
            "conf_validation": conf_validation,
            "reload": reload_result,
        }
    raise ValueError("BIND9 operation is not implemented")
