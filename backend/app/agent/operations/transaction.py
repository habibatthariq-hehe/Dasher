import hashlib
import json
import os
import shutil
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable

try:
    import fcntl
except ImportError:
    fcntl = None

from ..core.config import AgentSettings

STATES = (
    "CREATED", "VALIDATING", "PREVIEW_READY", "BACKUP_CREATED", "APPLYING",
    "VERIFYING", "SUCCEEDED", "ROLLING_BACK", "ROLLED_BACK", "RECOVERY_REQUIRED",
)


class OperationState(str, Enum):
    CREATED = "CREATED"
    VALIDATING = "VALIDATING"
    PREVIEW_READY = "PREVIEW_READY"
    BACKUP_CREATED = "BACKUP_CREATED"
    APPLYING = "APPLYING"
    VERIFYING = "VERIFYING"
    SUCCEEDED = "SUCCEEDED"
    ROLLING_BACK = "ROLLING_BACK"
    ROLLED_BACK = "ROLLED_BACK"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"


_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()
_operations: dict[str, dict[str, Any]] = {}


def _identifier(value: object) -> str:
    if not isinstance(value, str) or len(value) != 32:
        raise ValueError("invalid identifier")
    try:
        uuid.UUID(value)
    except ValueError as exc:
        raise ValueError("invalid identifier") from exc
    return value


@contextmanager
def _config_lock(config_key: str):
    with _locks_guard:
        lock = _locks.setdefault(config_key, threading.RLock())
    if fcntl is not None:
        lock_path = Path(tempfile.gettempdir()) / f"dasher-txn-{hashlib.sha256(config_key.encode()).hexdigest()[:16]}.lock"
        with open(lock_path, "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            with lock:
                yield
    else:
        with lock:
            yield


def _config_path(settings: AgentSettings, config_key: object) -> Path:
    if not isinstance(config_key, str) or config_key not in settings.config_paths:
        raise ValueError("unknown configuration key")
    path = Path(settings.config_paths[config_key])
    if not path.is_absolute():
        raise ValueError("configuration path must be absolute")
    return path


def _resolve(base: Path, name: str) -> Path:
    resolved_base = base.resolve()
    path = (resolved_base / name).resolve()
    if resolved_base not in path.parents:
        raise ValueError("invalid path location")
    return path


def _staged_path(settings: AgentSettings, candidate_id: object) -> Path:
    return _resolve(Path(settings.staging_dir), f"{_identifier(candidate_id)}.conf")


def _staged_meta_path(settings: AgentSettings, candidate_id: object) -> Path:
    return _resolve(Path(settings.staging_dir), f"{_identifier(candidate_id)}.meta.json")


def _backup_path(settings: AgentSettings, backup_id: object) -> Path:
    return _resolve(Path(settings.backup_dir), f"{_identifier(backup_id)}.bak")


def _metadata_path(settings: AgentSettings, backup_id: object) -> Path:
    return _resolve(Path(settings.backup_dir), f"{_identifier(backup_id)}.json")


def _operations_dir(settings: AgentSettings) -> Path:
    base = Path(settings.backup_dir).parent / "transactions"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    return base


def _operation_path(settings: AgentSettings, operation_id: str) -> Path:
    return _resolve(_operations_dir(settings), f"{operation_id}.json")


def _operation_record(operation_id: str, config_key: str, **extra: Any) -> dict[str, Any]:
    record = {
        "operation_id": operation_id,
        "config": config_key,
        "state": OperationState.CREATED.value,
        "history": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
        **extra,
    }
    _operations[operation_id] = record
    return record


def _transition(settings: AgentSettings, record: dict[str, Any], state: OperationState, detail: str = "") -> None:
    previous = record["state"]
    record["state"] = state.value
    record["history"].append({
        "from": previous,
        "to": state.value,
        "at": datetime.now(timezone.utc).isoformat(),
        "detail": detail[:500],
    })
    try:
        _operation_path(settings, record["operation_id"]).write_text(
            json.dumps(record, indent=2), encoding="utf-8"
        )
    except OSError:
        pass


def get_operation(settings: AgentSettings, operation_id: str) -> dict[str, Any]:
    path = _operation_path(settings, operation_id)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    if operation_id in _operations:
        return _operations[operation_id]
    raise ValueError("unknown operation")


def list_operations(settings: AgentSettings) -> list[dict[str, Any]]:
    records = []
    for path in sorted(_operations_dir(settings).glob("*.json")):
        try:
            records.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return records


def validate_content(settings: AgentSettings, config_key: object, content: str) -> None:
    path = _config_path(settings, config_key)
    if not isinstance(content, str) or not content.strip():
        raise ValueError("configuration content is empty")
    if config_key == "bind9":
        # Brace balance outside comments and strings; the generic count below
        # miscounts braces inside comments or quoted values.
        from . import bind9 as bind9_ops

        scanned = bind9_ops._blank_strings(bind9_ops._conf_without_comments(content))
        if scanned.count("{") != scanned.count("}"):
            raise ValueError("unbalanced braces in configuration")
        return
    if path.suffix.lower() == ".json" or path.name.startswith("kea"):
        try:
            parsed = json.loads(content)
        except ValueError as exc:
            raise ValueError("invalid JSON configuration") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JSON configuration must be an object")
        return
    if content.count("{") != content.count("}"):
        raise ValueError("unbalanced braces in configuration")


def list_configs(settings: AgentSettings) -> dict[str, object]:
    return {
        "configs": [
            {"key": key, "managed": Path(path).is_file()}
            for key, path in sorted(settings.config_paths.items())
        ]
    }


def stage(settings: AgentSettings, parameters: dict[str, object], operation_id: str | None = None) -> dict[str, object]:
    config_key = parameters.get("config")
    content = parameters.get("content")
    if not isinstance(content, str):
        raise ValueError("content must be a string")
    validate_content(settings, config_key, content)
    record = _operation_record(operation_id or uuid.uuid4().hex, str(config_key))
    _transition(settings, record, OperationState.VALIDATING)
    base = Path(settings.staging_dir)
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    candidate_id = uuid.uuid4().hex
    path = _resolve(base, f"{candidate_id}.conf")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    record["candidate_id"] = candidate_id
    record["candidate_checksum"] = hashlib.sha256(content.encode("utf-8")).hexdigest()
    metadata_check = _staged_meta_path(settings, candidate_id)
    diff = parameters.get("diff")
    if isinstance(diff, dict):
        record["diff"] = diff
    metadata_check.write_text(json.dumps({
        "candidate_checksum": record["candidate_checksum"],
        "operation_id": record["operation_id"],
        "diff": diff,
    }), encoding="utf-8")
    _transition(settings, record, OperationState.PREVIEW_READY)
    return {
        "candidate_id": candidate_id,
        "bytes": len(content.encode("utf-8")),
        "operation_id": record["operation_id"],
    }


def validate(settings: AgentSettings, parameters: dict[str, object]) -> dict[str, object]:
    path = _staged_path(settings, parameters.get("candidate_id"))
    content = path.read_text(encoding="utf-8")
    validate_content(settings, parameters.get("config"), content)
    return {"valid": True, "candidate_id": parameters["candidate_id"], "bytes": len(content.encode("utf-8"))}


def _fsync_directory(path: Path) -> None:
    try:
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    except OSError:
        pass


def recover_pending(settings: AgentSettings) -> list[str]:
    recovered = []
    for path in sorted(_operations_dir(settings).glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if record.get("state") in (OperationState.APPLYING.value, OperationState.VERIFYING.value):
            _transition(settings, record, OperationState.RECOVERY_REQUIRED, "agent restarted during transaction")
            recovered.append(str(record.get("operation_id")))
    return recovered


def apply_plan(settings: AgentSettings, steps: list[dict[str, Any]]) -> dict[str, object]:
    if not steps:
        raise ValueError("transaction plan is empty")
    operation_id = uuid.uuid4().hex
    applied: list[dict[str, Any]] = []
    record = _operation_record(operation_id, "multi-file")
    try:
        for step in steps:
            config_key = str(step.get("config"))
            result = apply(
                settings,
                {"config": config_key, "candidate_id": str(step.get("candidate_id"))},
            )
            applied.append({"config": config_key, "backup_id": result["backup_id"]})
        _transition(settings, record, OperationState.SUCCEEDED)
    except Exception as exc:
        _transition(settings, record, OperationState.ROLLING_BACK, str(exc))
        for step in reversed(applied):
            rollback(settings, {"config": step["config"], "backup_id": step["backup_id"]})
        _transition(settings, record, OperationState.ROLLED_BACK)
        raise
    return {
        "applied": True,
        "operation_id": operation_id,
        "steps": applied,
        "state": OperationState.SUCCEEDED.value,
    }


def _atomic_write(target: Path, content: str, mode: int, uid: int, gid: int) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=".dasher-", dir=str(target.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.chown(temporary, uid, gid)
        os.replace(temporary, target)
        _fsync_directory(target.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def apply(
    settings: AgentSettings,
    parameters: dict[str, object],
    verifier: Callable[[str], bool] | None = None,
    operation_id: str | None = None,
) -> dict[str, object]:
    config_key = str(parameters.get("config"))
    with _config_lock(config_key):
        candidate_id = str(parameters.get("candidate_id"))
        staged_meta_path = _staged_meta_path(settings, candidate_id)
        staged_operation_id = None
        if staged_meta_path.is_file():
            staged_operation_id = json.loads(staged_meta_path.read_text()).get("operation_id")
        record = _operation_record(operation_id or staged_operation_id or uuid.uuid4().hex, config_key)
        target = _config_path(settings, config_key)
        candidate = _staged_path(settings, candidate_id)
        if not target.is_file() or target.is_symlink():
            raise ValueError("managed configuration file is missing or a symlink")

        content = candidate.read_text(encoding="utf-8")
        _transition(settings, record, OperationState.VALIDATING)
        validate_content(settings, config_key, content)
        candidate_checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
        metadata_check = staged_meta_path
        if metadata_check.is_file():
            staged_meta = json.loads(metadata_check.read_text(encoding="utf-8"))
            if staged_meta.get("candidate_checksum") not in (None, candidate_checksum):
                raise ValueError("candidate was modified after staging")
            if staged_meta.get("diff") is not None:
                record["diff"] = staged_meta["diff"]

        if parameters.get("dry_run"):
            _transition(settings, record, OperationState.PREVIEW_READY, "dry run; no files changed")
            return {
                "applied": False,
                "dry_run": True,
                "config": config_key,
                "candidate_id": candidate_id,
                "operation_id": record["operation_id"],
                "valid": True,
                "state": OperationState.PREVIEW_READY.value,
            }

        stat = target.stat()
        backup_id = uuid.uuid4().hex
        backup_dir = Path(settings.backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        backup = _backup_path(settings, backup_id)
        shutil.copy2(target, backup)
        _fsync_directory(backup_dir)
        backup_bytes = backup.read_bytes()
        metadata = {
            "config": config_key,
            "backup_id": backup_id,
            "checksum": hashlib.sha256(backup_bytes).hexdigest(),
            "owner_uid": stat.st_uid,
            "owner_gid": stat.st_gid,
            "mode": stat.st_mode & 0o777,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "operation_id": record["operation_id"],
        }
        metadata_path = _metadata_path(settings, backup_id)
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        os.chmod(metadata_path, 0o600)
        _transition(settings, record, OperationState.BACKUP_CREATED, backup_id)

        record["backup_id"] = backup_id
        _transition(settings, record, OperationState.APPLYING)
        _atomic_write(target, content, stat.st_mode & 0o777, stat.st_uid, stat.st_gid)
        _transition(settings, record, OperationState.VERIFYING)

        verified = verifier(content) if verifier else True
        if not verified:
            _transition(settings, record, OperationState.ROLLING_BACK, "verification failed")
            try:
                _restore(settings, metadata, backup_bytes)
                _transition(settings, record, OperationState.ROLLED_BACK)
            except Exception as exc:
                _transition(settings, record, OperationState.RECOVERY_REQUIRED, str(exc))
                raise
            raise ValueError("verification failed; configuration was rolled back")
        _transition(settings, record, OperationState.SUCCEEDED)
        return {
            "applied": True,
            "config": config_key,
            "backup_id": backup_id,
            "operation_id": record["operation_id"],
            "state": OperationState.SUCCEEDED.value,
        }


def _restore(settings: AgentSettings, metadata: dict[str, Any], content_bytes: bytes) -> None:
    target = _config_path(settings, metadata["config"])
    _atomic_write(
        target,
        content_bytes.decode("utf-8"),
        metadata.get("mode", 0o600),
        metadata.get("owner_uid", os.getuid()),
        metadata.get("owner_gid", os.getgid()),
    )


def rollback(settings: AgentSettings, parameters: dict[str, object]) -> dict[str, object]:
    backup_id = _identifier(parameters.get("backup_id"))
    with _config_lock(str(parameters.get("config", backup_id))):
        metadata_path = _metadata_path(settings, backup_id)
        if not metadata_path.is_file():
            raise ValueError("unknown backup identifier")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        backup = _backup_path(settings, backup_id)
        content_bytes = backup.read_bytes()
        if hashlib.sha256(content_bytes).hexdigest() != metadata["checksum"]:
            raise ValueError("backup checksum mismatch")
        record = _operation_record(metadata.get("operation_id", uuid.uuid4().hex), metadata["config"])
        if metadata.get("operation_id"):
            record["operation_id"] = metadata["operation_id"]
        _transition(settings, record, OperationState.ROLLING_BACK)
        try:
            _restore(settings, metadata, content_bytes)
            _transition(settings, record, OperationState.ROLLED_BACK)
        except Exception as exc:
            _transition(settings, record, OperationState.RECOVERY_REQUIRED, str(exc))
            raise
        return {
            "rolled_back": True,
            "config": metadata["config"],
            "backup_id": backup_id,
            "state": OperationState.ROLLED_BACK.value,
        }
