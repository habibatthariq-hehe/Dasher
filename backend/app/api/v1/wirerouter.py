import asyncio
import socket

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session as ORMSession

from ...core.database import get_db
from ...models import AuditLog, SettingsRecord, User
from ...schemas import (
    ClientProfileCreate,
    WireRouterInterfaceCreate,
    WireRouterInterfaceUpdate,
    WireRouterPeerCreate,
    WireRouterPeerUpdate,
    WireRouterSettingsUpdate,
)
from ...security import record_audit, require_roles
from ...services.agent_client import AgentError, call_agent

router = APIRouter(prefix="/wirerouter")

AUDIT_PREFIX = "wirerouter."


_ADMIN_OP = require_roles("Administrator", "Operator")


async def _snapshot(
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
) -> dict:
    from ...services import server_context

    server = server_context.resolve(db, request)
    token = server_context.set_active(server)
    try:
        target = server.target if not server.is_local else None
        return await asyncio.to_thread(call_agent, "wirerouter.snapshot", None, 15, target)
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        server_context.reset_active(token)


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
    user: User = Depends(_ADMIN_OP),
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


# ---------------------------------------------------------------- mutations (CRUD)
_ADMIN_OP = require_roles("Administrator", "Operator")
_CREATE_STATUS = status.HTTP_201_CREATED


def _core() -> str:
    return socket.gethostname()


async def _agent_mutation(
    operation: str,
    parameters: dict,
    user: User,
    request: Request,
    db: ORMSession,
    action: str,
    resource: str,
) -> dict:
    from ...services import circuit_breaker, server_context

    server = server_context.resolve(db, request)
    token = server_context.set_active(server)
    try:
        if not circuit_breaker.allow(server.id):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Server '{server.name}' is temporarily unreachable after repeated failures; retry shortly",
            )
        target = server.target if not server.is_local else None
        result = await asyncio.to_thread(call_agent, operation, parameters, 15, target)
        circuit_breaker.record_success(server.id)
    except AgentError as exc:
        if exc.code in circuit_breaker.UNREACHABLE_CODES:
            circuit_breaker.record_failure(server.id)
        record_audit(db, action, server_context.audit_resource(resource), f"error:{exc.code}", request, user.id)
        code = exc.code
        if code == "not_found":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        if code == "conflict":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        if code == "invalid_parameters":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        server_context.reset_active(token)
    record_audit(db, action, server_context.audit_resource(resource), "success", request, user.id)
    return result


# ---- interfaces ----
@router.post("/interfaces", status_code=_CREATE_STATUS)
async def create_interface(
    data: WireRouterInterfaceCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:interface:{data.name}"
    result = await _agent_mutation(
        "wirerouter.interface.create", data.model_dump(exclude_none=True), user, request, db,
        "wirerouter.interface.create", resource,
    )
    return result


@router.patch("/interfaces/{interface_id}")
@router.put("/interfaces/{interface_id}")
async def update_interface(
    interface_id: str,
    data: WireRouterInterfaceUpdate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:interface:{interface_id}"
    params = {"interface_id": interface_id, **data.model_dump(exclude_unset=True)}
    return await _agent_mutation("wirerouter.interface.update", params, user, request, db, "wirerouter.interface.update", resource)


@router.delete("/interfaces/{interface_id}")
async def delete_interface(
    interface_id: str,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:interface:{interface_id}"
    return await _agent_mutation(
        "wirerouter.interface.delete", {"interface_id": interface_id}, user, request, db,
        "wirerouter.interface.delete", resource,
    )


@router.post("/interfaces/{interface_id}/start")
async def start_interface(
    interface_id: str,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:interface:{interface_id}"
    return await _agent_mutation(
        "wirerouter.interface.start", {"interface_id": interface_id}, user, request, db,
        "wirerouter.interface.start", resource,
    )


@router.post("/interfaces/{interface_id}/stop")
async def stop_interface(
    interface_id: str,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:interface:{interface_id}"
    return await _agent_mutation(
        "wirerouter.interface.stop", {"interface_id": interface_id}, user, request, db,
        "wirerouter.interface.stop", resource,
    )


# ---- peers ----
@router.post("/interfaces/{interface_id}/peers", status_code=_CREATE_STATUS)
async def create_peer_for_interface(
    interface_id: str,
    data: WireRouterPeerCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    return await _create_peer(interface_id, data, request, db, user)


@router.post("/peers", status_code=_CREATE_STATUS)
async def create_peer(
    data: WireRouterPeerCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    interface_id = data.interface_id
    if not interface_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="interface_id is required")
    return await _create_peer(interface_id, data, request, db, user)


async def _create_peer(interface_id: str, data: WireRouterPeerCreate, request: Request, db: ORMSession, user: User):
    params = data.model_dump(exclude_none=True)
    params["interface_id"] = interface_id
    resource = f"{_core()}:peer:{data.public_key}"
    return await _agent_mutation("wirerouter.peer.create", params, user, request, db, "wirerouter.peer.create", resource)


@router.patch("/peers/{peer_id}")
@router.put("/peers/{peer_id}")
async def update_peer(
    peer_id: str,
    data: WireRouterPeerUpdate,
    request: Request,
    interface_id: str,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:peer:{peer_id}"
    params = {"interface_id": interface_id, "peer_id": peer_id, **data.model_dump(exclude_unset=True)}
    return await _agent_mutation("wirerouter.peer.update", params, user, request, db, "wirerouter.peer.update", resource)


@router.delete("/peers/{peer_id}")
async def delete_peer(
    peer_id: str,
    request: Request,
    interface_id: str,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:peer:{peer_id}"
    params = {"interface_id": interface_id, "peer_id": peer_id}
    return await _agent_mutation("wirerouter.peer.delete", params, user, request, db, "wirerouter.peer.delete", resource)


# ---- settings and client profiles ----
_WR_SETTING_DEFAULTS = {
    "endpoint": None,
    "dns_primary": None,
    "dns_secondary": None,
    "dns_forwarders": [],
}


def _wr_settings(db: ORMSession) -> dict:
    values = dict(_WR_SETTING_DEFAULTS)
    keys = [f"wirerouter.{key}" for key in _WR_SETTING_DEFAULTS]
    for record in db.query(SettingsRecord).filter(SettingsRecord.key.in_(keys)).all():
        values[record.key.removeprefix("wirerouter.")] = record.value
    return values


@router.get("/settings")
async def get_wirerouter_settings(
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    return _wr_settings(db)


@router.patch("/settings")
async def update_wirerouter_settings(
    data: WireRouterSettingsUpdate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    updates = data.model_dump(exclude_unset=True)
    previous_forwarders = _wr_settings(db)["dns_forwarders"]
    if "dns_forwarders" in updates:
        await _agent_mutation(
            "dns.bind9.forwarders.set",
            {"forwarders": updates["dns_forwarders"] or []},
            user, request, db, "wirerouter.dns_forwarders.set", f"{_core()}:settings",
        )
    for key, value in updates.items():
        record_key = f"wirerouter.{key}"
        record = db.query(SettingsRecord).filter(SettingsRecord.key == record_key).first()
        if value is None:
            if record is not None:
                db.delete(record)
            continue
        if record is None:
            db.add(SettingsRecord(key=record_key, value=value))
        else:
            record.value = value
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        if "dns_forwarders" in updates:
            try:
                await _agent_mutation(
                    "dns.bind9.forwarders.set",
                    {"forwarders": previous_forwarders or []},
                    user, request, db, "wirerouter.dns_forwarders.set", f"{_core()}:settings",
                )
            except Exception:
                pass
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="settings save failed") from exc
    record_audit(db, "wirerouter.settings.update", f"{_core()}:settings", "success", request, user.id)
    return _wr_settings(db)


@router.post("/client-profiles", status_code=_CREATE_STATUS)
async def create_client_profile(
    data: ClientProfileCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    settings = _wr_settings(db)
    endpoint = data.endpoint or settings["endpoint"]
    if not endpoint:
        snapshot = await _snapshot(user=user)
        egress_ip = snapshot.get("egress_ip") if isinstance(snapshot, dict) else None
        if egress_ip:
            endpoint = f"{egress_ip}:51820"
    dns_servers = [
        server for server in (
            data.dns_primary or settings["dns_primary"],
            data.dns_secondary or settings["dns_secondary"],
        ) if server
    ]
    params = {
        "interface_id": data.interface_id,
        "name": data.name,
        "mode": data.mode,
        "split_networks": data.split_networks,
        "exclusions": data.exclusions,
        "dns_servers": dns_servers,
    }
    if endpoint:
        params["endpoint"] = endpoint
    if data.mtu is not None:
        params["mtu"] = data.mtu
    if data.behind_nat:
        params["persistent_keepalive"] = 25
    resource = f"{_core()}:client-profile:{data.name}"
    result = await _agent_mutation(
        "wirerouter.client_profile.create", params, user, request, db,
        "wirerouter.client_profile.create", resource,
    )
    return JSONResponse(status_code=_CREATE_STATUS, content=result, headers={"Cache-Control": "no-store"})


@router.get("/backups")
async def list_backups(
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    from ...services import server_context

    server = server_context.resolve(db, request)
    token = server_context.set_active(server)
    try:
        target = server.target if not server.is_local else None
        return await asyncio.to_thread(call_agent, "wirerouter.rollback.list", {}, 15, target)
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        server_context.reset_active(token)


@router.post("/backups/{backup_id}/rollback")
async def rollback_backup(
    backup_id: str,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(_ADMIN_OP),
):
    resource = f"{_core()}:backup:{backup_id}"
    return await _agent_mutation(
        "wirerouter.rollback.apply", {"backup_id": backup_id}, user, request, db,
        "wirerouter.backup.rollback", resource,
    )
