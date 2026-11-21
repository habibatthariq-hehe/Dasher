import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .config import AgentSettings


def append_audit(
    settings: AgentSettings,
    operation: str,
    request_id: str,
    peer: tuple[int, int, int] | None,
    result: str,
    detail: str = "",
) -> None:
    path = Path(settings.log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "operation": operation,
        "request_id": request_id,
        "peer": {"pid": peer[0], "uid": peer[1], "gid": peer[2]} if peer else None,
        "result": result,
        "detail": detail[:500],
    }
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":")) + "\n")
