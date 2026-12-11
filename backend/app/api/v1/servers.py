import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session as ORMSession

from ...core.database import get_db
from ...models import Server, User
from ...schemas import HostKeyConfirm, ServerCreate, ServerUpdate
from ...security import record_audit, require_roles
from ...services.agent_client import AgentError, call_agent
from ...services.remote_agent import (
    RemoteTarget,
    call_remote_agent,
    known_hosts_path,
    pin_host_key,
    probe_host_key,
)

router = APIRouter(prefix="/servers")

_ADMIN = require_roles("Administrator")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _server_out(server: Server) -> dict:
    from ...services import circuit_breaker

    return {
        "id": str(server.id),
        "name": server.name,
        "host": server.host,
        "ssh_user": server.ssh_user,
        "ssh_port": server.ssh_port,
        "agent_socket": server.agent_socket,
        "enabled": server.enabled,
        "is_local": server.is_local,
        "host_key_confirmed": bool(server.known_hosts),
        "host_key_fingerprint": server.host_key_fingerprint,
        "last_seen_at": server.last_seen_at.isoformat() if server.last_seen_at else None,
        "last_error": server.last_error,
        "circuit": circuit_breaker.snapshot(str(server.id)),
    }


def _find(db: ORMSession, identifier: str) -> Server:
    server = None
    try:
        server = db.query(Server).filter(Server.id == uuid.UUID(identifier)).first()
    except ValueError:
        pass
    if server is None:
        server = db.query(Server).filter(Server.name == identifier).first()
    if server is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Server not found")
    return server


def _target(server: Server) -> RemoteTarget:
    return RemoteTarget(
        host=server.host,
        ssh_user=server.ssh_user,
        ssh_port=server.ssh_port,
        agent_socket=server.agent_socket,
        known_hosts=str(known_hosts_path(str(server.id))) if server.known_hosts else None,
    )


@router.get("")
async def list_servers(user: User = Depends(_ADMIN), db: ORMSession = Depends(get_db)):
    servers = db.query(Server).order_by(Server.is_local.desc(), Server.name).all()
    return {"servers": [_server_out(server) for server in servers]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_server(
    data: ServerCreate,
    request: Request,
    user: User = Depends(_ADMIN),
    db: ORMSession = Depends(get_db),
):
    if db.query(Server).filter(Server.name == data.name).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A server with this name already exists")
    server = Server(
        name=data.name,
        host=data.host,
        ssh_user=data.ssh_user,
        ssh_port=data.ssh_port,
        agent_socket=data.agent_socket,
        enabled=data.enabled,
        is_local=False,
    )
    db.add(server)
    db.commit()
    db.refresh(server)
    record_audit(db, "server.create", server.name, "success", request, user.id)
    return _server_out(server)


@router.get("/{identifier}")
async def get_server(identifier: str, user: User = Depends(_ADMIN), db: ORMSession = Depends(get_db)):
    return _server_out(_find(db, identifier))


@router.put("/{identifier}")
async def update_server(
    identifier: str,
    data: ServerUpdate,
    request: Request,
    user: User = Depends(_ADMIN),
    db: ORMSession = Depends(get_db),
):
    server = _find(db, identifier)
    changes = data.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] != server.name:
        if db.query(Server).filter(Server.name == changes["name"]).first() is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A server with this name already exists")
    for key, value in changes.items():
        setattr(server, key, value)
    db.commit()
    db.refresh(server)
    record_audit(db, "server.update", server.name, ",".join(sorted(changes)) or "no-changes", request, user.id)
    return _server_out(server)


@router.delete("/{identifier}")
async def delete_server(
    identifier: str,
    request: Request,
    user: User = Depends(_ADMIN),
    db: ORMSession = Depends(get_db),
):
    server = _find(db, identifier)
    if server.is_local:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The local server cannot be removed")
    known_hosts_path(str(server.id)).unlink(missing_ok=True)
    name = server.name
    db.delete(server)
    db.commit()
    record_audit(db, "server.delete", name, "success", request, user.id)
    return {"deleted": True, "name": name}


@router.post("/{identifier}/host-key")
async def host_key(
    identifier: str,
    request: Request,
    user: User = Depends(_ADMIN),
    db: ORMSession = Depends(get_db),
):
    """Probe the SSH host key. Returns the fingerprint for the admin to confirm."""
    server = _find(db, identifier)
    if server.is_local:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The local server has no SSH host key")
    try:
        fingerprint = await asyncio.to_thread(probe_host_key, _target(server))
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    record_audit(db, "server.host_key.probe", server.name, fingerprint, request, user.id)
    return {"host": server.host, "fingerprint": fingerprint, "confirmed": bool(server.known_hosts)}


@router.post("/{identifier}/host-key/confirm")
async def confirm_host_key(
    identifier: str,
    data: HostKeyConfirm,
    request: Request,
    user: User = Depends(_ADMIN),
    db: ORMSession = Depends(get_db),
):
    server = _find(db, identifier)
    if server.is_local:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The local server has no SSH host key")
    try:
        path = await asyncio.to_thread(pin_host_key, _target(server), str(server.id), data.fingerprint)
    except AgentError as exc:
        code = status.HTTP_409_CONFLICT if exc.code == "host_key_mismatch" else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    server.known_hosts = str(path)
    server.host_key_fingerprint = data.fingerprint
    db.commit()
    record_audit(db, "server.host_key.confirm", server.name, data.fingerprint, request, user.id)
    return {"confirmed": True, "fingerprint": data.fingerprint}


@router.post("/{identifier}/test")
async def test_server(
    identifier: str,
    request: Request,
    user: User = Depends(_ADMIN),
    db: ORMSession = Depends(get_db),
):
    from ...services import circuit_breaker

    server = _find(db, identifier)
    try:
        if server.is_local:
            result = await asyncio.to_thread(call_agent, "system.ping", timeout=10)
        else:
            result = await asyncio.to_thread(call_remote_agent, _target(server), "system.ping", None, 20)
    except AgentError as exc:
        circuit_breaker.record_failure(str(server.id))
        server.last_error = str(exc)
        server.last_seen_at = None
        db.commit()
        record_audit(db, "server.test", server.name, f"error:{exc.code}", request, user.id)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    circuit_breaker.record_success(str(server.id))
    server.last_seen_at = _now()
    server.last_error = None
    db.commit()
    record_audit(db, "server.test", server.name, "success", request, user.id)
    return {"reachable": True, "server": server.name, "agent": result}
