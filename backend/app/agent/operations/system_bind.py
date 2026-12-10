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
import sys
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
    targets = [_health_target(host)]
    if host == "::":
        targets.append("127.0.0.1")
    for target in dict.fromkeys(targets):
        try:
            connection = http.client.HTTPConnection(target, port, timeout=2)
            connection.request("GET", "/health")
            response = connection.getresponse()
            response.read()
            connection.close()
            if response.status == 200:
                return True
        except (OSError, http.client.HTTPException):
            continue
    return False


_BIND_GUARD = threading.Lock()
_bind_in_progress = False


def _wait_healthy(host: str, port: int, attempts: int, delay: float) -> bool:
    for _attempt in range(attempts):
        if _health_ok(host, port):
            return True
        time.sleep(delay)
    return False


def _previous_host(previous_content: str | None) -> str:
    if previous_content:
        for line in previous_content.splitlines():
            if "DASHER_BIND_HOST=" in line:
                return line.split("DASHER_BIND_HOST=", 1)[1].strip().strip('"')
    return "0.0.0.0"


def _restart_and_check(settings: object, host: str, port: int, previous_content: str | None) -> None:
    global _bind_in_progress
    attempts = int(getattr(settings, "bind_health_attempts", 10) or 10)
    delay = float(getattr(settings, "bind_health_delay", 1.0) or 1.0)
    try:
        restarted = _systemctl(["restart", "dasher-backend.service"])
        restart_ok = restarted is not None and restarted.returncode == 0
        if restart_ok and _wait_healthy(host, port, attempts, delay):
            return
        # Roll back: restore previous drop-in, reload, restart, verify old bind.
        try:
            path = _dropin_path(settings)
            if previous_content is None:
                path.unlink(missing_ok=True)
            else:
                _write_text(path, previous_content)
            reloaded = _systemctl(["daemon-reload"])
            restarted_old = _systemctl(["restart", "dasher-backend.service"])
            if reloaded is None or reloaded.returncode != 0 or restarted_old is None or restarted_old.returncode != 0:
                print("system.bind rollback: systemctl reload/restart failed", file=sys.stderr, flush=True)
                return
            old_host = _previous_host(previous_content)
            if not _wait_healthy(old_host, port, attempts, delay):
                print(f"system.bind rollback: previous listen address {old_host}:{port} still unhealthy", file=sys.stderr, flush=True)
        except Exception as exc:  # rollback must never crash the timer thread silently
            print(f"system.bind rollback failed: {exc!r}", file=sys.stderr, flush=True)
    finally:
        with _BIND_GUARD:
            _bind_in_progress = False


def set_bind(settings: object, params: dict, *, schedule_delay: float = 3.0) -> dict:
    global _bind_in_progress
    host = _validate_host(params.get("host"))
    with _BIND_GUARD:
        if _bind_in_progress:
            raise AgentError("conflict", "a listen address change is already in progress")
        _bind_in_progress = True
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
        with _BIND_GUARD:
            _bind_in_progress = False
        raise AgentError("internal_error", "systemctl daemon-reload failed")
    timer = threading.Timer(schedule_delay, _restart_and_check, args=(settings, host, port, previous))
    timer.daemon = True
    timer.start()
    return {"host": host, "port": port, "restarting": True}
