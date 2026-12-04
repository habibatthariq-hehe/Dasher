from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session as ORMSession

from ...core.database import get_db
from ...models import AuditLog, User
from ...security import get_current_user, require_roles
from ...services.agent_client import AgentError, call_agent

router = APIRouter(prefix="/wirerouter")

AUDIT_PREFIX = "wirerouter."


async def _snapshot(user: User = Depends(get_current_user)) -> dict:
    try:
        return call_agent("wirerouter.snapshot", timeout=15)
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


def _find(records: list[dict], field: str, identifier: str) -> dict:
    for record in records:
        if record.get(field) == identifier:
            return record
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="WireRouter resource not found")


@router.get("/status")
async def wire_router_status(snapshot: dict = Depends(_snapshot)):
    return {"available": bool(snapshot.get("available")), "reason": snapshot.get("reason")}


@router.get("/dashboard")
async def dashboard(snapshot: dict = Depends(_snapshot)):
    return snapshot["dashboard"]


@router.get("/cores")
async def cores(snapshot: dict = Depends(_snapshot)):
    return {"cores": snapshot["cores"]}


@router.get("/cores/{core_id}")
async def core(core_id: str, snapshot: dict = Depends(_snapshot)):
    return _find(snapshot["cores"], "core_id", core_id)


@router.get("/interfaces")
async def interfaces(snapshot: dict = Depends(_snapshot)):
    return {"interfaces": snapshot["interfaces"]}


@router.get("/interfaces/{interface_id}")
async def interface(interface_id: str, snapshot: dict = Depends(_snapshot)):
    return _find(snapshot["interfaces"], "interface_id", interface_id)


@router.get("/tunnels")
async def tunnels(snapshot: dict = Depends(_snapshot)):
    return {"tunnels": snapshot["tunnels"]}


@router.get("/peers")
async def peers(snapshot: dict = Depends(_snapshot)):
    return {"peers": snapshot["peers"]}


@router.get("/routes")
async def routes(snapshot: dict = Depends(_snapshot)):
    return {"routes": snapshot["routes"]}


@router.get("/topology")
async def topology(snapshot: dict = Depends(_snapshot)):
    return snapshot["topology"]


@router.get("/failover")
async def failover(snapshot: dict = Depends(_snapshot)):
    return snapshot["failover"]


@router.get("/config/history")
async def config_history(
    db: ORMSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.action.like(f"{AUDIT_PREFIX}%"))
        .order_by(AuditLog.created_at.desc())
        .limit(100)
        .all()
    )
    revisions = []
    for log in logs:
        operator = db.query(User).filter(User.id == log.user_id).first() if log.user_id else None
        revisions.append({
            "revision_id": str(log.id),
            "core_id": log.resource.split(":", 1)[0] if log.resource else None,
            "operator": operator.username if operator else None,
            "timestamp": log.created_at.isoformat() if log.created_at else "",
            "apply_result": "success" if log.result == "success" else "failed",
            "diff_summary": "",
            "secrets_redacted": True,
        })
    return {"revisions": revisions}


@router.get("/audit")
async def audit_logs(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    action: str | None = None,
    db: ORMSession = Depends(get_db),
    admin: User = Depends(require_roles("Administrator")),
):
    query = db.query(AuditLog).filter(AuditLog.action.like(f"{AUDIT_PREFIX}%"))
    if action:
        query = query.filter(AuditLog.action == action)
    total = query.count()
    rows = query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "logs": [
            {
                "id": str(log.id),
                "user_id": str(log.user_id) if log.user_id else None,
                "action": log.action,
                "resource": log.resource,
                "result": log.result,
                "ip_address": log.ip_address,
                "user_agent": log.user_agent,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in rows
        ],
    }
