"""Periodic WireRouter/service health checks with webhook alerting.

Run by `dasher-watchdog.timer` as `python -m backend.app.agent.operations.watchdog`.
Findings are appended as JSON lines to the watchdog log and, when
DASHER_ALERT_WEBHOOK_URL is set, POSTed to that webhook. Missing optional
binaries are not findings; installed-but-inactive services are.
"""

import json
import os
import shutil
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import wireguard

_SERVICE_BINARIES = (
    ("kea-dhcp4.service", "kea-dhcp4"),
    ("named.service", "named"),
)


def _service_active(unit: str) -> bool:
    result = wireguard._run(["systemctl", "is-active", unit])
    return result is not None and result.returncode == 0


def _forwarding_enabled() -> bool | None:
    result = wireguard._run(["sysctl", "-n", "net.ipv4.ip_forward"])
    if result is None or result.returncode != 0:
        return None
    try:
        return int((result.stdout or "").strip()) == 1
    except ValueError:
        return None


def _threshold_minutes(settings: object) -> int:
    raw = getattr(settings, "watchdog_handshake_max_age_minutes", None)
    if raw is None:
        raw = os.getenv("DASHER_WATCHDOG_HANDSHAKE_MINUTES") or os.getenv("DASHER_WATCHDOG_HANDSHAKE_MAX_AGE")
    try:
        return max(1, int(raw) if raw is not None else 30)
    except (TypeError, ValueError):
        return 30


def run_check(settings: object, *, now: datetime | None = None, webhook_url: str | None = None, log_path: str | None = None) -> dict:
    moment = now or datetime.now(timezone.utc)
    timestamp = moment.isoformat()
    snapshot = wireguard.snapshot(settings)
    findings: list[dict] = []

    if snapshot.get("available") is False:
        findings.append({
            "check": "wireguard_unavailable",
            "severity": "error",
            "message": snapshot.get("reason") or "WireGuard snapshot unavailable",
        })

    for iface in snapshot.get("interfaces") or []:
        if iface.get("boot_persistent") is False:
            continue
        if iface.get("state") == "down":
            findings.append({
                "check": "interface_down",
                "severity": "warning",
                "interface": iface.get("name"),
                "message": f"WireGuard interface {iface.get('name')} is down",
            })

    threshold_seconds = _threshold_minutes(settings) * 60
    for peer in snapshot.get("peers") or []:
        age = peer.get("handshake_age")
        if age is None:
            continue
        if age > threshold_seconds:
            findings.append({
                "check": "stale_handshake",
                "severity": "warning",
                "interface": str(peer.get("tunnel_id") or "").removeprefix("tunnel-") or None,
                "peer": peer.get("public_key"),
                "handshake_age_seconds": age,
                "message": f"WireGuard peer {peer.get('public_key')} last handshake is {age}s old",
            })

    for unit, binary in _SERVICE_BINARIES:
        if shutil.which(binary) is None:
            continue
        if not _service_active(unit):
            findings.append({
                "check": "service_inactive",
                "severity": "error",
                "service": unit,
                "message": f"Service {unit} is installed but not active",
            })

    if any(iface.get("routing_enabled") for iface in snapshot.get("interfaces") or []):
        if _forwarding_enabled() is False:
            findings.append({
                "check": "forwarding_disabled",
                "severity": "error",
                "message": "IPv4 forwarding is disabled while a routing-enabled interface exists",
            })

    target_log = Path(
        log_path
        or getattr(settings, "watchdog_log", None)
        or os.getenv("DASHER_WATCHDOG_LOG")
        or "/var/log/dasher-manager/watchdog.log"
    )
    try:
        target_log.parent.mkdir(parents=True, exist_ok=True)
        with target_log.open("a", encoding="utf-8") as handle:
            if findings:
                for finding in findings:
                    handle.write(json.dumps({"timestamp": timestamp, **finding}) + "\n")
            else:
                handle.write(json.dumps({"timestamp": timestamp, "status": "ok"}) + "\n")
    except OSError as exc:
        print(f"watchdog: could not write log {target_log}: {exc}", file=sys.stderr, flush=True)

    webhook_status = "skipped"
    url = webhook_url or os.getenv("DASHER_ALERT_WEBHOOK_URL")
    if url and findings:
        if not url.lower().startswith(("http://", "https://")):
            webhook_status = "failed"
            print("watchdog: webhook URL must use http or https", file=sys.stderr, flush=True)
        else:
            payload = json.dumps({"timestamp": timestamp, "findings": findings}).encode("utf-8")
            request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=5) as response:
                    response.read(65536)
                webhook_status = "sent"
            except Exception as exc:
                webhook_status = "failed"
                print(f"watchdog: webhook delivery failed: {exc}", file=sys.stderr, flush=True)

    return {"checked_at": timestamp, "findings": findings, "webhook": webhook_status}


def main() -> int:
    from ..core.config import agent_settings

    try:
        run_check(agent_settings)
    except Exception as exc:
        print(f"watchdog check failed: {exc!r}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
