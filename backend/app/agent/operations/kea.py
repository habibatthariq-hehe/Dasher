import os
import pwd
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ...core.distro import isc_service_unit, kea_service_unit
from ..core.config import AgentSettings
from ..ipc.operations.adapters.dhcp.kea import KeaDHCPServiceAdapter
from ..ipc.protocol import AgentRequest
from . import transaction
from .diff import unified_diff
from .health import service_health
from .kea_config import calculate_subnet, list_leases, list_subnets, mutate_config

ADAPTER = KeaDHCPServiceAdapter()
COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}


def _kea_config(settings: AgentSettings, family: int = 4) -> str:
    config_key = "kea6" if family == 6 and "kea6" in settings.config_paths else "kea"
    path = Path(settings.config_paths[config_key])
    return path.read_text(encoding="utf-8")


def _kea_user() -> str | None:
    for name in ("_kea", "kea-dhcp", "kea"):
        try:
            pwd.getpwnam(name)
            return name
        except KeyError:
            continue
    return None


def _native_version(executable: str) -> str:
    try:
        result = subprocess.run(
            [executable, "-V"], capture_output=True, text=True, timeout=3, check=False, env=COMMAND_ENV
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    match = re.search(r"\b\d+\.\d+(?:\.\d+)?\b", result.stdout + result.stderr)
    return match.group(0) if match else "unknown"


def _native_validate(content: str, settings: AgentSettings, family: int = 4) -> dict:
    executable = shutil.which("kea-dhcp4" if family == 4 else "kea-dhcp6")
    if executable is None:
        return {"available": False, "valid": True, "message": "native validator not installed; skipped"}
    config_key = "kea6" if family == 6 and "kea6" in settings.config_paths else "kea"
    directory = Path(settings.config_paths[config_key]).parent
    if not directory.is_dir():
        directory = Path(tempfile.gettempdir())
    candidate_path: str | None = None
    try:
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".conf", dir=directory, delete=False, encoding="utf-8") as handle:
                handle.write(content)
                candidate_path = handle.name
        except OSError:
            with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False, encoding="utf-8") as handle:
                handle.write(content)
                candidate_path = handle.name
        os.chmod(candidate_path, 0o644)
        version = _native_version(executable)
        major = int(version.split(".", 1)[0]) if version.split(".", 1)[0].isdigit() else None
        command = [executable, "-t", "-c", candidate_path] if major is not None and major < 2 else [executable, "-t", candidate_path]
        user = _kea_user()
        runuser = shutil.which("runuser")
        if user and runuser and os.geteuid() == 0:
            command = [runuser, "-u", user, "--", *command]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env=COMMAND_ENV,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": True, "valid": False, "message": str(exc)}
    finally:
        if candidate_path is not None:
            try:
                os.unlink(candidate_path)
            except OSError:
                pass
    return {
        "available": True,
        "valid": result.returncode == 0,
        "version": version,
        "message": (result.stderr or result.stdout).strip()[:1000],
    }


def _reload_kea(settings: AgentSettings, family: int = 4) -> str:
    executable = shutil.which("systemctl")
    if executable is None:
        return "unavailable"
    unit = "kea-dhcp4.service" if family == 4 else "kea-dhcp6.service"
    if unit not in settings.service_units:
        return "skipped: unit not allowed"
    try:
        result = subprocess.run(
            [executable, "is-active", "--quiet", unit],
            capture_output=True, text=True, timeout=1, check=False, env=COMMAND_ENV,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"skipped: {type(exc).__name__}"
    if result.returncode != 0:
        return "skipped: service not active"
    try:
        subprocess.Popen(
            [executable, "reload", unit],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=COMMAND_ENV,
        )
    except OSError as exc:
        return f"failed: {exc}"
    return "reload requested"


def _family(parameters: dict) -> int:
    family = parameters.get("family", 4)
    if family in ("6", 6, "ipv6"):
        return 6
    if family in ("4", 4, "ipv4"):
        return 4
    raise ValueError("family must be 4 or 6")


def _list_subnets(settings: AgentSettings, parameters: dict) -> dict:
    family = _family(parameters)
    content = _kea_config(settings, family)
    return {"subnets": list_subnets(content, family), "family": family}


def _build_candidate(settings: AgentSettings, parameters: dict, action: str) -> tuple[int, str, str, dict]:
    family = _family(parameters)
    content = _kea_config(settings, family)
    subnet = parameters.get("subnet")
    calculation = calculate_subnet(str(subnet))
    options = {
        "routers": parameters.get("routers"),
        "dns_servers": parameters.get("dns_servers"),
        "domain_name": parameters.get("domain_name"),
    }
    candidate = mutate_config(
        content,
        action=action,
        subnet=str(subnet),
        pool=str(parameters["pool"]) if parameters.get("pool") else None,
        options={key: value for key, value in options.items() if value is not None},
        original_subnet=str(parameters.get("original_subnet") or subnet),
        family=family,
        prefix_delegation=parameters.get("prefix_delegation") if isinstance(parameters.get("prefix_delegation"), dict) else None,
    )
    validation = _native_validate(candidate, settings, family)
    if not validation["valid"]:
        raise ValueError(f"native validation failed: {validation['message']}")
    return family, content, candidate, calculation


def _preview(settings: AgentSettings, parameters: dict) -> dict:
    family, original, candidate, calculation = _build_candidate(settings, parameters, "create")
    diff = unified_diff(original, candidate)
    staged = transaction.stage(settings, {"config": "kea6" if family == 6 else "kea", "content": candidate, "diff": diff})
    return {
        "candidate_id": staged["candidate_id"],
        "preview": candidate,
        "diff": diff,
        "family": family,
        "calculation": calculation,
        "validation": _native_validate(candidate, settings, family),
    }


def _modify(settings: AgentSettings, parameters: dict, action: str) -> dict:
    family = _family(parameters)
    content = _kea_config(settings, family)
    subnet = parameters.get("subnet")
    calculation = calculate_subnet(str(subnet))
    options = {
        "routers": parameters.get("routers"),
        "dns_servers": parameters.get("dns_servers"),
        "domain_name": parameters.get("domain_name"),
    }
    candidate = mutate_config(
        content,
        action=action,
        subnet=str(subnet),
        pool=str(parameters["pool"]) if parameters.get("pool") else None,
        options={key: value for key, value in options.items() if value is not None},
        original_subnet=str(parameters.get("original_subnet") or subnet),
        family=family,
        prefix_delegation=parameters.get("prefix_delegation") if isinstance(parameters.get("prefix_delegation"), dict) else None,
    )
    validation = _native_validate(candidate, settings, family)
    if not validation["valid"]:
        raise ValueError(f"native validation failed: {validation['message']}")
    config_key = "kea6" if family == 6 and "kea6" in settings.config_paths else "kea"
    staged = transaction.stage(settings, {"config": config_key, "content": candidate})
    applied = transaction.apply(settings, {"config": config_key, "candidate_id": staged["candidate_id"]})
    reload_result = _reload_kea(settings, family)
    return {
        "subnet": str(subnet),
        "family": family,
        "calculation": calculation,
        "backup_id": applied["backup_id"],
        "reload": reload_result,
        "health": service_health(settings, f"kea-dhcp{family}.service"),
    }


def dispatch_kea(settings: AgentSettings, request: AgentRequest) -> dict:
    operation = request.operation
    parameters = request.parameters

    if operation == "dhcp.kea.detect":
        if _family(parameters) == 6:
            return {"backend": "Kea DHCP", "family": 6, "detected": ADAPTER.detect(settings)["installed"]}
        return ADAPTER.detect(settings)
    if operation == "dhcp.kea.status":
        return ADAPTER.get_status(settings, _family(parameters))
    if operation == "dhcp.kea.config":
        return ADAPTER.get_config(settings, _family(parameters))
    if operation == "dhcp.kea.subnets":
        return _list_subnets(settings, parameters)
    if operation == "dhcp.kea.calculate":
        return calculate_subnet(str(parameters["subnet"]))
    if operation == "dhcp.kea.validate":
        candidate = str(parameters.get("content", ""))
        return _native_validate(candidate, settings, _family(parameters))
    if operation in (
        "dhcp.kea.subnet.preview",
        "dhcp.kea.subnet.create",
        "dhcp.kea.subnet.update",
        "dhcp.kea.subnet.delete",
    ):
        action = operation.rsplit(".", 1)[1]
        if action == "preview":
            return _preview(settings, parameters)
        return _modify(settings, parameters, action)
    if operation == "dhcp.kea.reservation.add":
        family = _family(parameters)
        content = _kea_config(settings, family)
        candidate = mutate_config(
            content,
            action="reservation",
            subnet=str(parameters["subnet"]),
            reservation=parameters.get("reservation"),
            family=family,
        )
        config_key = "kea6" if family == 6 and "kea6" in settings.config_paths else "kea"
        staged = transaction.stage(settings, {"config": config_key, "content": candidate})
        applied = transaction.apply(settings, {"config": config_key, "candidate_id": staged["candidate_id"]})
        return {"backup_id": applied["backup_id"], "reload": _reload_kea(settings, family)}
    if operation == "dhcp.conflicts":
        conflicts = []
        services = [
            (kea_service_unit(4), kea_service_unit(6)),
            (isc_service_unit(4, settings), isc_service_unit(6, settings)),
        ]
        systemctl = shutil.which("systemctl")
        active = {}
        if systemctl:
            for v4, v6 in services:
                for unit in (v4, v6):
                    try:
                        result = subprocess.run(
                            [systemctl, "is-active", "--quiet", unit],
                            capture_output=True, timeout=1, check=False, env=COMMAND_ENV,
                        )
                        active[unit] = result.returncode == 0
                    except (OSError, subprocess.SubprocessError):
                        active[unit] = False
        if active.get(services[0][0]) and active.get(services[1][0]):
            conflicts.append({"family": 4, "services": [services[0][0], services[1][0]]})
        if active.get(services[0][1]) and active.get(services[1][1]):
            conflicts.append({"family": 6, "services": [services[0][1], services[1][1]]})
        return {"conflicts": conflicts, "safe": not conflicts}

    if operation == "dhcp.kea.leases":
        family = _family(parameters)
        default_lease = "/var/lib/kea/kea-leases6.csv" if family == 6 else "/var/lib/kea/kea-leases4.csv"
        lease_file = str(parameters.get("lease_file", default_lease))
        return {"leases": list_leases(lease_file), "family": family}
    raise ValueError("Kea operation is not implemented")
