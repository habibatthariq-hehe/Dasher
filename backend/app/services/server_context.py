"""Per-request server selection for the agent calls.

The active server comes from the `X-Dasher-Server` header (an id or name).
Absent means the local server. The resolution is validated once per request
and the resulting target is passed to the agent client.
"""

import contextvars
from dataclasses import dataclass

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session as ORMSession

from ..models import Server
from .remote_agent import RemoteTarget, known_hosts_path

HEADER = "X-Dasher-Server"

_active: contextvars.ContextVar["ResolvedServer | None"] = contextvars.ContextVar("dasher_active_server", default=None)


@dataclass(frozen=True)
class ResolvedServer:
    id: str
    name: str
    is_local: bool
    target: RemoteTarget | None


def resolve(db: ORMSession, request: Request) -> ResolvedServer:
    identifier = (request.headers.get(HEADER) or "").strip()
    query = db.query(Server)
    if identifier:
        import uuid

        server = None
        try:
            server = query.filter(Server.id == uuid.UUID(identifier)).first()
        except ValueError:
            pass
        if server is None:
            server = query.filter(Server.name == identifier).first()
        if server is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown server: {identifier}")
    else:
        server = query.filter(Server.is_local.is_(True)).first()
        if server is None:
            return ResolvedServer(id="local", name="This server", is_local=True, target=None)
    if not server.enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Server '{server.name}' is disabled")
    target = None
    if not server.is_local:
        target = RemoteTarget(
            host=server.host,
            ssh_user=server.ssh_user,
            ssh_port=server.ssh_port,
            agent_socket=server.agent_socket,
            known_hosts=str(known_hosts_path(str(server.id))) if server.known_hosts else None,
        )
    return ResolvedServer(id=str(server.id), name=server.name, is_local=server.is_local, target=target)


def set_active(server: ResolvedServer) -> contextvars.Token:
    return _active.set(server)


def reset_active(token: contextvars.Token) -> None:
    _active.reset(token)


def current() -> ResolvedServer | None:
    return _active.get()


def audit_resource(action: str) -> str:
    server = current()
    if server is None or server.is_local:
        return action
    return f"server:{server.name}/{action}"
