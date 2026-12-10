"""Backend listen-address management via a systemd drop-in.

The running backend reads DASHER_BIND_HOST only at startup, so changing the
bind means: validate the requested host, write the drop-in, daemon-reload,
restart the backend (delayed so the in-flight API response completes), then
health-check the new bind from the agent and roll the drop-in back on
failure. This module executes only fixed-argv systemctl commands; host
values are re-rendered from parsed ipaddress objects.
"""

import http.client
import ipaddress
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from ..ipc.protocol import AgentError
from . import wireguard

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
_WILDCARDS = {"0.0.0.0", "::"}
_LOOPBACKS = {"127.0.0.1", "::1"}


def _systemctl(args: list[str]):
    executable = shutil.which("systemctl")
    if executable is None:
        return None
    try:
        return subprocess.run(
            [executable, *args], capture_output=True, text=True, timeout=15, check=False, env=COMMAND_ENV
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _local_addresses() -> set[str]:
    result = wireguard._run(["ip", "-j", "addr", "show"])
    if result is None or result.returncode != 0:
        return set()
    addresses: set[str] = set()
    try:
        rows = json.loads(result.stdout or "[]")
    except ValueError:
        return set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        for info in row.get("addr_info") or []:
            local = info.get("local") if isinstance(info, dict) else None
            if local:
                try:
                    addresses.add(str(ipaddress.ip_address(local)))
                except ValueError:
                    continue
    return addresses


def _validate_host(value: object, local: set[str] | None = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("host is required")
    text = value.strip()
    if text in _WILDCARDS:
        return text
    try:
        parsed = ipaddress.ip_address(text)
    except ValueError as exc:
        raise ValueError(f"invalid listen address: {value!r}") from exc
    canonical = str(parsed)
    if canonical in _LOOPBACKS:
        return canonical
    if local is None:
        local = _local_addresses()
    if canonical in local:
        return canonical
    raise ValueError(f"listen address {canonical} is not assigned to this host")


def _dropin_path(settings: object) -> Path:
    base = (
        getattr(settings, "systemd_system_dir", None)
        or os.getenv("DASHER_SYSTEMD_DIR")
        or "/etc/systemd/system"
    )
    return Path(base) / "dasher-backend.service.d" / "bind.conf"


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.chmod(0o644)
    tmp.replace(path)


def _health_target(host: str) -> str:
    if host == "0.0.0.0":
        return "127.0.0.1"
    if host == "::":
        return "::1"
    return host


def _health_ok(host: str, port: int) -> bool:
    try:
        connection = http.client.HTTPConnection(_health_target(host), port, timeout=2)
        connection.request("GET", "/health")
        response = connection.getresponse()
        response.read()
        connection.close()
        return response.status == 200
    except (OSError, http.client.HTTPException):
        return False


def _restart_and_check(settings: object, host: str, port: int, previous_content: str | None) -> None:
    attempts = int(getattr(settings, "bind_health_attempts", 10) or 10)
    delay = float(getattr(settings, "bind_health_delay", 1.0) or 1.0)
    _systemctl(["restart", "dasher-backend.service"])
    for _attempt in range(attempts):
        if _health_ok(host, port):
            return
        time.sleep(delay)
    path = _dropin_path(settings)
    if previous_content is None:
        path.unlink(missing_ok=True)
    else:
        _write_text(path, previous_content)
    _systemctl(["daemon-reload"])
    _systemctl(["restart", "dasher-backend.service"])


def set_bind(settings: object, params: dict, *, schedule_delay: float = 1.0) -> dict:
    host = _validate_host(params.get("host"))
    port_value = getattr(settings, "bind_port", None) or os.getenv("DASHER_BIND_PORT") or 8000
    try:
        port = int(port_value)
    except (TypeError, ValueError):
        port = 8000
    path = _dropin_path(settings)
    previous = path.read_text(encoding="utf-8") if path.is_file() else None
    _write_text(path, f"[Service]\nEnvironment=DASHER_BIND_HOST={host}\n")
    reloaded = _systemctl(["daemon-reload"])
    if reloaded is None or reloaded.returncode != 0:
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            _write_text(path, previous)
        raise AgentError("internal_error", "systemctl daemon-reload failed")
    timer = threading.Timer(schedule_delay, _restart_and_check, args=(settings, host, port, previous))
    timer.daemon = True
    timer.start()
    return {"host": host, "port": port, "restarting": True}
