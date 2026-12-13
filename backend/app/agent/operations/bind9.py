import ipaddress
import json
import re
import shutil
import subprocess
from pathlib import Path

from ..core.config import AgentSettings
from ..ipc.protocol import AgentRequest
from . import bind9_zone, transaction, wireguard
from .diff import unified_diff
from .health import service_health

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
ZONE_RE = re.compile(r'zone\s+"([^"]+)"\s*\{', re.IGNORECASE)


def _zone_path(settings: AgentSettings, zone: str) -> Path:
    base = Path(settings.zone_dir).resolve()
    path = (base / f"{zone}.zone").resolve()
    if base not in path.parents:
        raise ValueError("invalid zone name or path")
    if not re.fullmatch(r"[A-Za-z0-9.-]+", zone):
        raise ValueError("invalid zone name")
    return path


def _named_conf(settings: AgentSettings) -> Path:
    return Path(settings.config_paths["bind9"])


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
    unit = "named.service"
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
        return {"available": False, "valid": True, "message": "named-checkconf not installed; skipped"}
    version = _native_version(executable)
    try:
        result = subprocess.run([executable, str(_named_conf(settings))], capture_output=True, text=True, timeout=10, check=False, env=COMMAND_ENV)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": True, "valid": False, "message": str(exc)}
    return {"available": True, "valid": result.returncode == 0, "version": version, "message": (result.stderr or result.stdout).strip()[:1000] or "valid"}


def _stage_zone(settings: AgentSettings, content: str) -> str:
    import uuid
    base = Path(settings.staging_dir)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    candidate_id = uuid.uuid4().hex
    (base / f"{candidate_id}.conf").write_text(content, encoding="utf-8")
    return candidate_id


def _checkzone(settings: AgentSettings, zone: str, content: str) -> dict:
    executable = shutil.which("named-checkzone")
    if not executable:
        return {"available": False, "valid": True, "message": "named-checkzone not installed; syntax check only"}
    bind9_zone.parse_zone(content)
    import uuid
    base = Path(settings.staging_dir)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    candidate = base / f"zone-{uuid.uuid4().hex}.conf"
    version = _native_version(executable)
    try:
        candidate.write_text(content, encoding="utf-8")
        result = subprocess.run([executable, zone, str(candidate)], capture_output=True, text=True, timeout=10, check=False, env=COMMAND_ENV)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": True, "valid": False, "message": str(exc)}
    finally:
        candidate.unlink(missing_ok=True)
    return {"available": True, "valid": result.returncode == 0, "version": version, "message": (result.stderr or result.stdout).strip()[:1000] or "valid"}


def _list_zones(settings: AgentSettings) -> list[dict]:
    conf = _named_conf(settings)
    try:
        content = conf.read_text(encoding="utf-8")
    except OSError:
        content = ""
    zones = [{"name": match.group(1), "declared_in_named_conf": True} for match in ZONE_RE.finditer(content)]
    directory = Path(settings.zone_dir)
    if directory.is_dir():
        for path in sorted(directory.glob("*.zone")):
            name = path.stem
            if not any(item["name"] == name for item in zones):
                zones.append({"name": name, "declared_in_named_conf": False})
    return zones


def _zone_records(settings: AgentSettings, zone: str) -> dict:
    path = _zone_path(settings, zone)
    if not path.is_file():
        raise ValueError("zone not found")
    return {"zone": zone, **bind9_zone.parse_zone(path.read_text(encoding="utf-8"))}


def _remove_zone_block(conf_content: str, zone: str) -> tuple[str, bool]:
    pattern = re.compile(rf'(?m)^[ \t]*zone\s+"{re.escape(zone)}"\s*\{{')
    match = pattern.search(conf_content)
    if not match:
        return conf_content, False
    start = match.start()
    if start > 0 and conf_content[start - 1] == "\n":
        start -= 1
    depth = 0
    end = None
    for index in range(match.end() - 1, len(conf_content)):
        char = conf_content[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end is None:
        return conf_content, False
    while end < len(conf_content) and conf_content[end] in " \t;":
        end += 1
    return conf_content[:start] + conf_content[end:], True


def _apply_zone(settings: AgentSettings, zone: str, content: str) -> dict:
    zone_file = _zone_path(settings, zone)
    if zone_file.exists():
        backup_dir = Path(settings.backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        import hashlib
        import uuid
        backup_id = uuid.uuid4().hex
        backup = backup_dir / f"{backup_id}.bak"
        shutil.copy2(zone_file, backup)
        (backup_dir / f"{backup_id}.json").write_text(
            f'{{"zone":"{zone}","checksum":"{hashlib.sha256(backup.read_bytes()).hexdigest()}"}}', encoding="utf-8"
        )
    else:
        zone_file.parent.mkdir(parents=True, exist_ok=True, mode=0o750)
        backup_id = "new"
    temp = zone_file.with_suffix(".zone.tmp")
    temp.write_text(content, encoding="utf-8")
    temp.replace(zone_file)
    return {"zone": zone, "backup_id": backup_id, "path": str(zone_file)}


FORWARDERS_BEGIN = "// dasher-forwarders-begin"
FORWARDERS_END = "// dasher-forwarders-end"


def _options_path(settings: AgentSettings) -> Path:
    candidate = _named_conf(settings).parent / "named.conf.options"
    return candidate if candidate.is_file() else _named_conf(settings)


def _render_forwarders(content: str, forwarders: list[str]) -> str:
    lines: list[str] = []
    skipping = False
    for line in content.splitlines(keepends=True):
        if FORWARDERS_BEGIN in line:
            skipping = True
            continue
        if FORWARDERS_END in line:
            skipping = False
            continue
        if not skipping:
            lines.append(line)
    text = "".join(lines)
    if not forwarders:
        return text
    block = [FORWARDERS_BEGIN + "\n", "    forwarders {\n"]
    block += [f"        {server};\n" for server in forwarders]
    block += ["    };\n", FORWARDERS_END + "\n"]
    out_lines = text.splitlines(keepends=True)
    for index, line in enumerate(out_lines):
        if re.search(r"\boptions\s*\{", line):
            return "".join(out_lines[: index + 1] + block + out_lines[index + 1 :])
    raise ValueError("no options block found in BIND9 configuration")


def _set_forwarders(settings: AgentSettings, parameters: dict) -> dict:
    forwarders = parameters.get("forwarders") or []
    if not isinstance(forwarders, list) or not all(isinstance(item, str) for item in forwarders):
        raise ValueError("forwarders must be a list of IP addresses")
    validated: list[str] = []
    for server in forwarders:
        try:
            validated.append(str(ipaddress.ip_address(server)))
        except ValueError as exc:
            raise ValueError(f"invalid forwarder: {server!r}") from exc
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

    backup_dir = Path(settings.backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    import hashlib
    import uuid

    if target.is_file():
        backup_id = uuid.uuid4().hex
        backup_file = backup_dir / f"{backup_id}.bak"
        shutil.copy2(target, backup_file)
        (backup_dir / f"{backup_id}.json").write_text(
            json.dumps({"path": str(target), "checksum": hashlib.sha256(backup_file.read_bytes()).hexdigest()}),
            encoding="utf-8",
        )
    else:
        backup_id = "new"
        backup_file = None

    temp = Path(str(target) + ".tmp")
    temp.write_text(updated, encoding="utf-8")
    temp.replace(target)

    validation = _checkconf(settings)
    if not validation["valid"]:
        if backup_file is not None:
            shutil.copy2(backup_file, target)
        else:
            target.unlink(missing_ok=True)
        raise ValueError(f"BIND9 validation failed: {validation['message']}")

    reload_result = "skipped"
    systemctl = shutil.which("systemctl")
    if systemctl and "named.service" in settings.service_units:
        try:
            active = subprocess.run(
                [systemctl, "is-active", "--quiet", "named.service"],
                capture_output=True, timeout=1, check=False, env=COMMAND_ENV,
            )
            if active.returncode == 0:
                reloaded = subprocess.run(
                    [systemctl, "reload", "named.service"],
                    capture_output=True, timeout=10, check=False, env=COMMAND_ENV,
                )
                reload_result = "reloaded" if reloaded.returncode == 0 else f"reload failed (rc={reloaded.returncode})"
        except (OSError, subprocess.SubprocessError):
            reload_result = "failed"

    return {
        "forwarders_applied": validated,
        "changed": True,
        "backup_id": backup_id,
        "path": str(target),
        "validation": validation,
        "reload": reload_result,
    }


_INITIAL_ZONE_ERROR_PATTERNS = ("has no address records", "has no NS records", "not loaded due to errors")


def _initial_zone_validation_ok(validation: dict) -> bool:
    """True when the only checkzone errors are missing-NS/glue errors.

    A brand-new zone cannot pass named-checkzone with only an NS record (no
    glue address yet) or only a glue record (no NS yet); the operator adds
    the missing half in the next change. Any other error stays fatal.
    """
    if validation.get("valid"):
        return True
    lines = [line.strip() for line in str(validation.get("message") or "").splitlines() if line.strip()]
    if not lines:
        return False
    return all(any(pattern in line for pattern in _INITIAL_ZONE_ERROR_PATTERNS) for line in lines)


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
        return _zone_records(settings, str(parameters["zone"]))
    if operation == "dns.bind9.calculate":
        network = str(parameters["network"]) 
        return {"reverse_zone": bind9_zone.reverse_zone_name(network), "network": network}
    if operation == "dns.bind9.zone.preview":
        zone = str(parameters["zone"])
        name = str(parameters["name"])
        rtype = str(parameters.get("record_type", "A"))
        value = str(parameters.get("value", ""))
        path = _zone_path(settings, zone)
        content = path.read_text(encoding="utf-8") if path.is_file() else ""
        action = str(parameters.get("action", "add"))
        if action == "delete":
            target = f"{zone}:{name}:{rtype}"
            bind9_zone.verify_adoption(
                "record", target, str(parameters.get("adoption_token", "")), bind9_zone._adoption_secret(settings)
            )
        if action == "add":
            candidate = bind9_zone.add_record(content, zone, name, rtype, value)
        elif action == "update":
            candidate = bind9_zone.update_record(content, zone, name, rtype, value)
        elif action == "delete":
            candidate = bind9_zone.delete_record(content, zone, name, rtype)
        else:
            raise ValueError("unknown record action")
        validation = _checkzone(settings, zone, candidate)
        if not validation["valid"]:
            if not path.is_file() and _initial_zone_validation_ok(validation):
                validation = {**validation, "valid": True, "message": "initial zone: add the matching NS/glue record next; " + str(validation.get("message") or "")}
            else:
                raise ValueError(f"zone validation failed: {validation['message']}")
        staged = _stage_zone(settings, candidate)
        return {"candidate_id": staged, "zone": zone, "preview": candidate, "diff": unified_diff(content, candidate), "validation": validation}
    if operation == "dns.bind9.zone.apply":
        zone = str(parameters["zone"])
        candidate = transaction._staged_path(settings, parameters.get("candidate_id"))
        if not candidate.is_file():
            raise ValueError("candidate not found")
        content = candidate.read_text(encoding="utf-8")
        validation = _checkzone(settings, zone, content)
        if not validation["valid"]:
            if not _zone_path(settings, zone).is_file() and _initial_zone_validation_ok(validation):
                validation = {**validation, "valid": True, "message": "initial zone: add the matching NS/glue record next; " + str(validation.get("message") or "")}
            else:
                raise ValueError(f"zone validation failed: {validation['message']}")
        if parameters.get("dry_run"):
            return {"applied": False, "dry_run": True, "zone": zone, "preview": content, "validation": validation}
        result = _apply_zone(settings, zone, content)
        conf_validation = _checkconf(settings)
        reload_result = "skipped"
        systemctl = shutil.which("systemctl")
        if systemctl and "named.service" in settings.service_units:
            try:
                result_reload = subprocess.run([systemctl, "is-active", "--quiet", "named.service"], capture_output=True, timeout=1, check=False, env=COMMAND_ENV)
                if result_reload.returncode == 0:
                    subprocess.Popen([systemctl, "reload", "named.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=COMMAND_ENV)
                    reload_result = "reload requested"
            except (OSError, subprocess.SubprocessError):
                reload_result = "failed"
        return {
            **result,
            "conf_validation": conf_validation,
            "reload": reload_result,
            "health": service_health(settings, "named.service"),
        }
    if operation == "dns.bind9.adoption.token":
        action = str(parameters["action"])
        target = str(parameters["target"])
        token = bind9_zone.adoption_token(action, target, bind9_zone._adoption_secret(settings))
        return {"action": action, "target": target, "token": token}
    if operation == "dns.bind9.forwarders.set":
        return _set_forwarders(settings, parameters)
    if operation == "dns.bind9.zone.delete":
        zone = str(parameters["zone"])
        bind9_zone.verify_adoption(
            "zone", zone, str(parameters.get("adoption_token", "")), bind9_zone._adoption_secret(settings)
        )
        zone_file = _zone_path(settings, zone)
        if not zone_file.is_file():
            raise ValueError("zone not found")
        zone_content = zone_file.read_text(encoding="utf-8")
        validation = _checkzone(settings, zone, zone_content)
        if not validation["valid"]:
            raise ValueError(f"zone validation failed: {validation['message']}")
        backup_dir = Path(settings.backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        import hashlib
        import uuid
        backup_id = uuid.uuid4().hex
        backup = backup_dir / f"{backup_id}.bak"
        shutil.copy2(zone_file, backup)
        (backup_dir / f"{backup_id}.json").write_text(
            json.dumps({"zone": zone, "checksum": hashlib.sha256(backup.read_bytes()).hexdigest()}), encoding="utf-8"
        )
        conf = _named_conf(settings)
        conf_content = conf.read_text(encoding="utf-8") if conf.is_file() else ""
        updated_conf, removed = _remove_zone_block(conf_content, zone)
        zone_file.unlink()
        if removed:
            temp = conf.with_suffix(".conf.tmp")
            temp.write_text(updated_conf, encoding="utf-8")
            temp.replace(conf)
        return {"deleted": True, "zone": zone, "backup_id": backup_id, "named_conf_updated": bool(removed), "diff": unified_diff(zone_content, ""), "validation": validation}
    raise ValueError("BIND9 operation is not implemented")
