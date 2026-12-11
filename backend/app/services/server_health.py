"""Periodic per-server health pings.

A background thread in the backend process pings every enabled server's agent
and stores the outcome on its row (last_seen_at / last_error). The interval is
DASHER_SERVER_PING_SECONDS (default 60; 0 disables it). It never raises: a
failing server is recorded, not propagated.
"""

import logging
import threading
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def ping_once() -> list[dict]:
    from ..core.database import SessionLocal
    from ..models import Server
    from ..services.agent_client import AgentError, call_agent
    from ..services.remote_agent import RemoteTarget, known_hosts_path

    results = []
    db = SessionLocal()
    try:
        for server in db.query(Server).filter(Server.enabled.is_(True)).all():
            try:
                if server.is_local:
                    call_agent("system.ping", timeout=5)
                else:
                    target = RemoteTarget(
                        host=server.host,
                        ssh_user=server.ssh_user,
                        ssh_port=server.ssh_port,
                        agent_socket=server.agent_socket,
                        known_hosts=str(known_hosts_path(str(server.id))) if server.known_hosts else None,
                    )
                    call_agent("system.ping", None, 10, target)
            except AgentError as exc:
                server.last_seen_at = None
                server.last_error = str(exc)
                results.append({"server": server.name, "ok": False, "error": str(exc)})
            else:
                server.last_seen_at = _now()
                server.last_error = None
                results.append({"server": server.name, "ok": True})
        db.commit()
    finally:
        db.close()
    return results


def interval_seconds() -> int:
    import os

    try:
        return max(0, int(os.getenv("DASHER_SERVER_PING_SECONDS", "60")))
    except ValueError:
        return 60


class PingWorker:
    def __init__(self, interval: int | None = None) -> None:
        self.interval = interval_seconds() if interval is None else interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.interval <= 0 or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="dasher-server-ping", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                ping_once()
            except Exception:
                logger.exception("server health ping failed")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
