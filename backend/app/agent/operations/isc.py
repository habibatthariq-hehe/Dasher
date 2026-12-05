import shutil
import subprocess
import tempfile
from pathlib import Path

from ..core.config import AgentSettings
from ..ipc.protocol import AgentRequest
from . import isc_config, transaction
from .diff import unified_diff

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
EOL_WARNING = "ISC DHCP is end-of-life. Migrate to Kea DHCP. ISC is legacy compatibility only."


def _family(parameters: dict) -> int:
    family = parameters.get("family", 4)
    if family in (6, "6", "ipv6"):
        return 6
    if family in (4, "4", "ipv4"):
        return 4
    raise ValueError("family must be 4 or 6")


def _config_path(settings: AgentSettings, family: int) -> Path:
    key = "isc6" if family == 6 and "isc6" in settings.config_paths else "isc"
    return Path(settings.config_paths[key])


def _read(settings: AgentSettings, family: int) -> str:
    return _config_path(settings, family).read_text(encoding="utf-8")


def _detect(settings: AgentSettings, family: int) -> dict:
    executable = shutil.which("dhcpd")
    path = _config_path(settings, family)
    version = "unknown"
    if executable:
        try:
            result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=5, check=False, env=COMMAND_ENV)
            output = (result.stdout or result.stderr).strip()
            version = output.splitlines()[0] if output else "unknown"
        except (OSError, subprocess.SubprocessError):
            version = "unknown"
    unit = "isc-dhcp-server6.service" if family == 6 else "isc-dhcp-server.service"
    state = "unknown"
    systemctl = shutil.which("systemctl")
    if systemctl and unit in settings.service_units:
        try:
            result = subprocess.run([systemctl, "show", "-p", "ActiveState", "--value", unit], capture_output=True, text=True, timeout=3, check=False, env=COMMAND_ENV)
            state = result.stdout.strip() or "unknown"
        except (OSError, subprocess.SubprocessError):
            state = "unknown"
    return {
        "backend": "ISC DHCP",
        "family": family,
        "installed": executable is not None,
        "executable": executable,
        "version": version,
        "config_path": str(path),
        "config_present": path.is_file(),
        "service": unit,
        "state": state,
        "active": state == "active",
        "end_of_life": True,
        "warning": EOL_WARNING,
        "read_only": family == 6,
    }


def _native_validate(content: str, family: int) -> dict:
    executable = shutil.which("dhcpd")
    if executable is None:
        return {"available": False, "valid": True, "message": "native validator not installed; syntax check only"}
    syntax_ok = isc_config.validate_content(content, family)
    candidate_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False, encoding="utf-8") as handle:
            handle.write(content)
            candidate_path = handle.name
        command = [executable, *(["-6"] if family == 6 else []), "-t", "-cf", candidate_path]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env=COMMAND_ENV,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": True, "valid": bool(syntax_ok), "message": str(exc)}
    finally:
        if candidate_path is not None:
            try:
                Path(candidate_path).unlink(missing_ok=True)
            except OSError:
                pass
    return {
        "available": True,
        "valid": result.returncode == 0,
        "message": (result.stderr or result.stdout).strip()[:1000] or "valid",
    }


def _reload(settings: AgentSettings, family: int) -> str:
    unit = "isc-dhcp-server6.service" if family == 6 else "isc-dhcp-server.service"
    if unit not in settings.service_units:
        return "skipped: unit not allowed"
    systemctl = shutil.which("systemctl")
    if not systemctl:
        return "unavailable"
    try:
        result = subprocess.run([systemctl, "is-active", "--quiet", unit], capture_output=True, timeout=1, check=False, env=COMMAND_ENV)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"skipped: {type(exc).__name__}"
    if result.returncode != 0:
        return "skipped: service not active"
    try:
        subprocess.Popen([systemctl, "reload", unit], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=COMMAND_ENV)
    except OSError as exc:
        return f"failed: {exc}"
    return "reload requested"


def _stage_candidate(settings: AgentSettings, candidate: str, family: int, diff: dict | None = None) -> str:
    key = "isc6" if family == 6 and "isc6" in settings.config_paths else "isc"
    parameters: dict[str, object] = {"config": key, "content": candidate}
    if diff is not None:
        parameters["diff"] = diff
    staged = transaction.stage(settings, parameters)
    return staged["candidate_id"]


def dispatch_isc(settings: AgentSettings, request: AgentRequest) -> dict:
    operation = request.operation
    parameters = request.parameters
    family = _family(parameters)

    if operation in ("dhcp.isc.detect", "dhcp.isc.status"):
        return _detect(settings, family)
    if operation == "dhcp.isc.config":
        content = _read(settings, family)
        return {"backend": "ISC DHCP", "family": family, "content": content, "end_of_life": True, "warning": EOL_WARNING}
    if operation == "dhcp.isc.subnets":
        return {"subnets": isc_config.list_subnets(_read(settings, family), family), "family": family, "end_of_life": True}
    if operation == "dhcp.isc.calculate":
        return isc_config.calculate_subnet(str(parameters["subnet"]), family)
    if operation == "dhcp.isc.validate":
        return _native_validate(str(parameters.get("content", "")), family)
    if operation == "dhcp.isc.subnet.preview":
        if family == 6:
            raise ValueError("ISC DHCPv6 is read-only")
        original = _read(settings, family)
        candidate = isc_config.add_subnet(
            original,
            str(parameters["subnet"]),
            str(parameters["pool"]) if parameters.get("pool") else isc_config.calculate_subnet(str(parameters["subnet"]), family)["suggested_pool"],
            family,
            parameters.get("options"),
        )
        validation = _native_validate(candidate, family)
        if not validation["valid"]:
            raise ValueError(f"native validation failed: {validation['message']}")
        diff = unified_diff(original, candidate)
        return {"candidate_id": _stage_candidate(settings, candidate, family, diff), "preview": candidate, "diff": diff, "family": family, "validation": validation}
    if operation == "dhcp.isc.subnet.delete":
        if family == 6:
            raise ValueError("ISC DHCPv6 is read-only")
        original = _read(settings, family)
        candidate = isc_config.delete_subnet(original, str(parameters["subnet"]), family)
        diff = unified_diff(original, candidate)
        return {"candidate_id": _stage_candidate(settings, candidate, family, diff), "family": family, "preview": candidate, "diff": diff}
    raise ValueError("ISC operation is not implemented")
