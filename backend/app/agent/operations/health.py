import shutil
import subprocess

from ..core.config import AgentSettings

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}


def service_health(settings: AgentSettings, unit: str) -> dict:
    if unit not in settings.service_units:
        return {"unit": unit, "active": False, "detail": "unit not allowed"}
    executable = shutil.which("systemctl")
    if executable is None:
        return {"unit": unit, "active": False, "detail": "systemctl unavailable"}
    try:
        result = subprocess.run(
            [executable, "is-active", "--quiet", unit],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            env=COMMAND_ENV,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"unit": unit, "active": False, "detail": str(exc)}
    return {"unit": unit, "active": result.returncode == 0, "detail": "active" if result.returncode == 0 else "inactive"}
