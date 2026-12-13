import asyncio
import os
import tempfile
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix fallback
    fcntl = None

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session as ORMSession

from ...core.database import get_db
from ...models import ApiToken, AuditLog, SettingsRecord, User
from ...models import Session as SessionModel
from ...schemas import (
    ApiTokenCreate,
    ApiTokenCreated,
    ApiTokenOut,
    BindUpdate,
    Candidate,
    FirewallUpdate,
    PasswordChange,
    RecordCreate,
    RecordUpdate,
    ReservationCreate,
    SessionOut,
    SettingsUpdate,
    SubnetApply,
    SubnetCandidate,
    SubnetCreate,
    SubnetUpdate,
    TokenOut,
    UserLogin,
    UserOut,
    ZoneApply,
    ZoneCreate,
    ZoneUpdate,
)
from ...security import (
    DUMMY_PASSWORD_HASH,
    clear_auth_cookies,
    create_user,
    get_current_user,
    get_request_token,
    hash_password,
    issue_api_token,
    issue_session,
    list_api_tokens,
    list_sessions,
    login_limiter,
    normalize_username,
    purge_expired_sessions,
    record_audit,
    require_roles,
    revoke_all_api_tokens,
    revoke_all_sessions,
    revoke_api_token,
    revoke_session,
    set_auth_cookies,
    verify_password,
)
from ...services import monitoring
from ...services.agent_client import AgentError, call_agent
from .servers import router as servers_router
from .wirerouter import router as wirerouter_router

router = APIRouter()
router.include_router(wirerouter_router)
router.include_router(servers_router)


def _user_out(user: User) -> dict:
    return {"id": str(user.id), "username": user.username, "role": user.role, "is_active": user.is_active}


def _client_ip(request: Request) -> str:
    from ...core import config as _core_config
    from ...core.proxy import effective_client_ip

    peer = request.client.host if request.client else None
    return effective_client_ip(request.headers, peer, _core_config.settings.trusted_proxies)


def _rate_limit(request: Request, label: str, username: str) -> None:
    key = f"{label}:{_client_ip(request)}:{username}"
    retry_after = login_limiter.retry_after(key)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts",
            headers={"Retry-After": str(retry_after)},
        )


def _token_out(user: User) -> dict:
    return {"access_token": "", "token_type": "cookie", "user": _user_out(user)}


_bootstrap_thread_lock = threading.Lock()


@contextmanager
def _bootstrap_guard(db: ORMSession):
    """Serialize the count-check plus first-admin insert across threads and processes."""
    with _bootstrap_thread_lock:
        try:
            database = str(db.get_bind().url.database or "")
        except Exception:
            database = ""
        if database and database != ":memory:":
            lock_path = Path(f"{database}.bootstrap.lock")
        else:
            lock_path = Path(tempfile.gettempdir()) / "dasher-bootstrap.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "a+")
        try:
            if fcntl is not None:
                fcntl.flock(handle, fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                try:
                    fcntl.flock(handle, fcntl.LOCK_UN)
                except OSError:
                    pass
            handle.close()


@router.get("/auth/status")
async def auth_status(db: ORMSession = Depends(get_db)):
    return {"bootstrap_required": db.query(User).count() == 0}


@router.post("/auth/bootstrap", response_model=TokenOut)
async def bootstrap(
    payload: UserLogin,
    request: Request,
    response: Response,
    db: ORMSession = Depends(get_db),
):
    _rate_limit(request, "bootstrap", payload.username)
    with _bootstrap_guard(db):
        if db.query(User).count() > 0:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Administrator already initialized")
        admin = create_user(db, payload.username, payload.password, "Administrator")
        token = issue_session(db, admin.id)
        login_limiter.reset(f"bootstrap:{_client_ip(request)}:{payload.username}")
        record_audit(db, "auth.bootstrap", payload.username, "success", request, admin.id)
        set_auth_cookies(response, token)
        return _token_out(admin)


@router.post("/auth/login", response_model=TokenOut)
async def login(
    payload: UserLogin,
    request: Request,
    response: Response,
    db: ORMSession = Depends(get_db),
):
    username = normalize_username(payload.username)
    key = f"login:{_client_ip(request)}:{username}"
    retry_after = login_limiter.retry_after(key)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.query(User).filter(User.username == username).first()
    stored_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    if user is None or not verify_password(stored_hash, payload.password):
        login_limiter.record(key)
        record_audit(db, "auth.login", username, "failed", request, user.id if user is not None else None)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        login_limiter.record(key)
        record_audit(db, "auth.login", username, "inactive", request, user.id)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")

    purge_expired_sessions(db)
    token = issue_session(db, user.id)
    login_limiter.reset(key)
    record_audit(db, "auth.login", username, "success", request, user.id)
    set_auth_cookies(response, token)
    return _token_out(user)


@router.post("/auth/logout")
async def logout(
    request: Request,
    response: Response,
    db: ORMSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    token = get_request_token(request)
    if token:
        revoke_session(db, token)
    record_audit(db, "auth.logout", user.username, "success", request, user.id)
    clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.post("/auth/logout-all")
async def logout_all(
    request: Request,
    response: Response,
    db: ORMSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    count = revoke_all_sessions(db, user.id)
    record_audit(db, "auth.logout_all", user.username, f"revoked:{count}", request, user.id)
    clear_auth_cookies(response)
    return {"revoked_sessions": count}


@router.get("/auth/me", response_model=UserOut)
async def current_user(user: User = Depends(get_current_user)):
    return _user_out(user)


@router.get("/auth/users", response_model=list[UserOut])
async def list_users(
    db: ORMSession = Depends(get_db),
    admin: User = Depends(require_roles("Administrator")),
):
    return [_user_out(user) for user in db.query(User).order_by(User.username).all()]


@router.post("/auth/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: UserLogin,
    request: Request,
    role: str = "Viewer",
    db: ORMSession = Depends(get_db),
    admin: User = Depends(require_roles("Administrator")),
):
    username = normalize_username(payload.username)
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists")
    if role not in ("Administrator", "Operator", "Viewer"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid role")
    created = create_user(db, username, payload.password, role)
    record_audit(db, "auth.user.create", username, role, request, admin.id)
    return _user_out(created)


@router.post("/auth/change-password")
async def change_password(
    payload: PasswordChange,
    request: Request,
    response: Response,
    db: ORMSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect")
    if verify_password(user.password_hash, payload.new_password):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="New password must differ")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    revoke_all_sessions(db, user.id)
    revoke_all_api_tokens(db, user.id)
    record_audit(db, "auth.password.change", user.username, "success", request, user.id)
    clear_auth_cookies(response)
    return {"status": "password_changed"}


@router.get("/auth/sessions", response_model=list[SessionOut])
async def sessions(
    db: ORMSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return [
        {
            "id": str(session.id),
            "expires_at": session.expires_at.isoformat(),
            "created_at": session.created_at.isoformat() if session.created_at else None,
        }
        for session in list_sessions(db, user.id)
    ]


def _api_token_out(record: ApiToken, token: str | None = None) -> dict:
    result = {
        "id": str(record.id),
        "name": record.name,
        "scopes": record.scopes,
        "expires_at": record.expires_at.isoformat(),
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "revoked": record.revoked,
    }
    if token is not None:
        result["token"] = token
    return result


@router.post("/auth/tokens", response_model=ApiTokenCreated, status_code=status.HTTP_201_CREATED)
async def create_api_token(
    payload: ApiTokenCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    admin: User = Depends(require_roles("Administrator")),
):
    token, record = issue_api_token(db, admin.id, payload.name, payload.scopes, payload.days)
    record_audit(db, "auth.token.create", payload.name, "success", request, admin.id)
    return _api_token_out(record, token)


@router.get("/auth/tokens", response_model=list[ApiTokenOut])
async def get_api_tokens(
    db: ORMSession = Depends(get_db),
    admin: User = Depends(require_roles("Administrator")),
):
    return [_api_token_out(record) for record in list_api_tokens(db, admin.id)]


@router.delete("/auth/tokens/{identifier}")
async def revoke_api_token_endpoint(
    identifier: str,
    request: Request,
    db: ORMSession = Depends(get_db),
    admin: User = Depends(require_roles("Administrator")),
):
    try:
        token_id = uuid.UUID(identifier)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API token not found")
    if not revoke_api_token(db, admin.id, token_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API token not found")
    record_audit(db, "auth.token.revoke", identifier, "success", request, admin.id)
    return {"id": identifier, "revoked": True}


@router.delete("/auth/sessions/{session_id}")
async def revoke_session_endpoint(
    session_id: str,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        identifier = uuid.UUID(session_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    record = db.query(SessionModel).filter(SessionModel.id == identifier, SessionModel.user_id == user.id).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    db.delete(record)
    db.commit()
    record_audit(db, "auth.session.revoke", session_id, "success", request, user.id)
    return {"id": session_id, "revoked": True}


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/system/overview")
async def overview(user: User = Depends(get_current_user), db: ORMSession = Depends(get_db)):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(5).all()
    activities = [
        {
            "id": str(log.id),
            "action": log.action,
            "resource": log.resource,
            "result": log.result,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log in logs
    ]
    return {
        **monitoring.get_os_info(),
        "cpu": await monitoring.get_cpu(),
        "memory": monitoring.get_memory(),
        "disk": monitoring.get_disk(),
        "network": monitoring.get_network(),
        "uptime": monitoring.get_uptime(),
        "services": monitoring.get_services(),
        "recent_activities": activities,
    }


@router.get("/system/resources")
async def resources(user: User = Depends(get_current_user)):
    return {
        "cpu": await monitoring.get_cpu(),
        "memory": monitoring.get_memory(),
        "disk": monitoring.get_disk(),
    }


@router.get("/system/monitor/cpu")
async def cpu(user: User = Depends(get_current_user)):
    return await monitoring.get_cpu()


@router.get("/system/monitor/memory")
async def memory(user: User = Depends(get_current_user)):
    return monitoring.get_memory()


@router.get("/system/monitor/disk")
async def disk(user: User = Depends(get_current_user)):
    return monitoring.get_disk()


@router.get("/system/monitor/network")
async def network(user: User = Depends(get_current_user)):
    return monitoring.get_network()


@router.get("/system/monitor/uptime")
async def uptime(user: User = Depends(get_current_user)):
    return monitoring.get_uptime()


@router.get("/system/services")
async def services(user: User = Depends(get_current_user)):
    return {"services": monitoring.get_services()}


@router.get("/network/interfaces")
async def interfaces(user: User = Depends(get_current_user)):
    return {"interfaces": monitoring.get_interfaces()}


@router.get("/network/routes")
async def routes(user: User = Depends(get_current_user)):
    return {"routes": monitoring.get_routes()}


@router.get("/system/bind")
async def get_system_bind(user: User = Depends(require_roles("Administrator", "Operator"))):
    try:
        port = int(os.getenv("DASHER_BIND_PORT") or 8000)
    except ValueError:
        port = 8000
    return {
        "host": os.getenv("DASHER_BIND_HOST", "0.0.0.0"),
        "port": port,
        "addresses": monitoring.get_interfaces(),
    }


@router.put("/system/bind")
async def update_system_bind(
    data: BindUpdate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    try:
        result = await asyncio.to_thread(call_agent, "system.bind.set", {"host": data.host}, 20)
    except (AgentError, TimeoutError, OSError) as exc:
        code = exc.code if isinstance(exc, AgentError) else "agent_unavailable"
        record_audit(db, "system.bind.update", data.host, f"error:{code}", request, user.id)
        if code == "invalid_parameters":
            http_status = status.HTTP_422_UNPROCESSABLE_ENTITY
        elif code == "conflict":
            http_status = status.HTTP_409_CONFLICT
        else:
            http_status = status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=http_status, detail=str(exc)) from exc
    record_audit(db, "system.bind.update", data.host, "scheduled", request, user.id)
    return result


@router.get("/system/firewall")
async def get_system_firewall(user: User = Depends(require_roles("Administrator", "Operator"))):
    try:
        return await asyncio.to_thread(call_agent, "system.firewall.list", {}, 20)
    except (AgentError, TimeoutError, OSError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.put("/system/firewall")
async def update_system_firewall(
    data: FirewallUpdate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    params = {"rules": [rule.model_dump() for rule in data.rules]}
    try:
        result = await asyncio.to_thread(call_agent, "system.firewall.set", params, 20)
    except (AgentError, TimeoutError, OSError) as exc:
        code = exc.code if isinstance(exc, AgentError) else "agent_unavailable"
        record_audit(db, "system.firewall.update", "host-firewall", f"error:{code}", request, user.id)
        if code == "invalid_parameters":
            http_status = status.HTTP_422_UNPROCESSABLE_ENTITY
        elif code == "conflict":
            http_status = status.HTTP_409_CONFLICT
        else:
            http_status = status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=http_status, detail=str(exc)) from exc
    record_audit(db, "system.firewall.update", "host-firewall", "success", request, user.id)
    return result


@router.get("/network/resolvers")
async def resolvers(user: User = Depends(get_current_user)):
    return {"resolvers": monitoring.get_resolvers()}


def _agent_http_status(exc: AgentError) -> int:
    if exc.code == "not_found":
        return status.HTTP_404_NOT_FOUND
    if exc.code == "conflict":
        return status.HTTP_409_CONFLICT
    if exc.code == "invalid_parameters":
        return status.HTTP_422_UNPROCESSABLE_ENTITY
    if exc.code == "permission_denied":
        return status.HTTP_403_FORBIDDEN
    return status.HTTP_502_BAD_GATEWAY


async def _agent_call(operation: str, parameters: dict, user: User, request: Request, db: ORMSession, action: str) -> dict:
    from ...services import circuit_breaker, server_context

    server = server_context.resolve(db, request)
    token = server_context.set_active(server)
    resource = server_context.audit_resource(action)
    try:
        if not circuit_breaker.allow(server.id):
            record_audit(db, action, resource, "error:circuit_open", request, user.id)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Server '{server.name}' is temporarily unreachable after repeated failures; retry shortly",
            )
        target = server.target if not server.is_local else None
        try:
            result = await asyncio.to_thread(call_agent, operation, parameters, 5.0, target)
        except AgentError as exc:
            if exc.code in circuit_breaker.UNREACHABLE_CODES:
                circuit_breaker.record_failure(server.id)
            record_audit(db, action, resource, f"error:{exc.code}", request, user.id)
            raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc
        circuit_breaker.record_success(server.id)
    finally:
        server_context.reset_active(token)
    record_audit(db, action, resource, "success", request, user.id)
    return result


@router.post("/dhcp/subnets")
async def create_subnet(
    data: SubnetCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    parameters = data.model_dump(exclude_none=True)
    if parameters["family"] not in (4, 6):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="family must be 4 or 6")
    parameters["pool"] = parameters.get("pool") or (await _agent_call(
        "dhcp.kea.calculate", {"subnet": data.subnet}, user, request, db, "dhcp.subnet.calculate"
    ))["suggested_pool"]
    result = await _agent_call("dhcp.kea.subnet.create", parameters, user, request, db, "dhcp.subnet.create")
    return {"created": True, **result}


@router.get("/dhcp/status")
async def get_dhcp_status(user: User = Depends(get_current_user)):
    try:
        v4 = await asyncio.to_thread(call_agent,"dhcp.kea.status")
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    try:
        v6 = await asyncio.to_thread(call_agent,"dhcp.kea6.status")
    except AgentError:
        v6 = {"installed": False, "state": "unknown"}
    return {"v4": v4, "v6": v6, "backend": "Kea DHCP"}


@router.get("/dhcp/subnets")
async def get_subnets(family: int = 4, user: User = Depends(get_current_user)):
    if family not in (4, 6):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="family must be 4 or 6")
    operation = "dhcp.kea.subnets" if family == 4 else "dhcp.kea6.detect"
    try:
        if family == 4:
            return await asyncio.to_thread(call_agent,operation, {"family": 4})
        config = await asyncio.to_thread(call_agent,"dhcp.kea.config", {"family": 6})
        return {"subnets": config.get("subnets", []), "family": 6}
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.put("/dhcp/subnets/{identifier:path}")
async def update_subnet(
    identifier: str,
    data: SubnetUpdate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    parameters = data.model_dump(exclude_none=True)
    pool = parameters.get("pool")
    parameters = {
        "subnet": identifier,
        "family": data.family,
        "original_subnet": identifier,
        "pool": pool,
        "routers": data.routers,
        "dns_servers": data.dns_servers,
        "domain_name": data.domain_name,
        "prefix_delegation": data.prefix_delegation,
    }
    parameters = {key: value for key, value in parameters.items() if value is not None}
    result = await _agent_call("dhcp.kea.subnet.update", parameters, user, request, db, "dhcp.subnet.update")
    return {"updated": True, **result}


@router.delete("/dhcp/subnets/{identifier:path}")
async def delete_subnet(
    identifier: str,
    request: Request,
    family: int = 4,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    if family not in (4, 6):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="family must be 4 or 6")
    result = await _agent_call(
        "dhcp.kea.subnet.delete", {"subnet": identifier, "family": family}, user, request, db, "dhcp.subnet.delete"
    )
    return {"deleted": True, **result}


@router.get("/dhcp/subnets/calculate")
async def calculate_subnet(subnet: str, user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dhcp.kea.calculate", {"subnet": subnet})
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/dhcp/leases")
async def get_leases(
    lease_file: str | None = None,
    family: int = 4,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
):
    if family not in (4, 6):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="family must be 4 or 6")
    parameters = {"family": family}
    if lease_file:
        parameters["lease_file"] = lease_file
    try:
        result = await asyncio.to_thread(call_agent,"dhcp.kea.leases", parameters)
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    leases = result.get("leases", [])
    return {
        "leases": leases[offset:offset + limit],
        "total": len(leases),
        "limit": limit,
        "offset": offset,
        "family": result.get("family", family),
    }


@router.get("/dhcp/reservations")
async def get_reservations(family: int = 4, user: User = Depends(get_current_user)):
    if family not in (4, 6):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="family must be 4 or 6")
    try:
        config = await asyncio.to_thread(call_agent,"dhcp.kea.config", {"family": family})
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    reservations = []
    for subnet in config.get("subnets", []):
        for reservation in subnet.get("reservations", []):
            reservations.append({"subnet": subnet.get("subnet"), **reservation})
    return {"reservations": reservations}


@router.post("/dhcp/reservations")
async def create_reservation(
    data: ReservationCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    result = await _agent_call(
        "dhcp.kea.reservation.add",
        {"subnet": data.subnet, "family": data.family, "reservation": data.model_dump()},
        user,
        request,
        db,
        "dhcp.reservation.create",
    )
    return {"created": True, **result}


@router.post("/dhcp/preview")
async def preview_subnet(
    data: SubnetCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    parameters = data.model_dump(exclude_none=True)
    parameters["pool"] = parameters.get("pool") or (await _agent_call(
        "dhcp.kea.calculate", {"subnet": data.subnet}, user, request, db, "dhcp.preview.calculate"
    ))["suggested_pool"]
    return await _agent_call("dhcp.kea.subnet.preview", parameters, user, request, db, "dhcp.preview")


@router.post("/dhcp/validate")
async def validate(
    candidate: SubnetCandidate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    family = 6 if ":" in candidate.subnet else 4
    try:
        validation = await asyncio.to_thread(call_agent,
            "dhcp.kea.validate",
            {"subnet": candidate.subnet, "content": candidate.content or "", "family": family},
        )
    except AgentError as exc:
        record_audit(db, "dhcp.validate", candidate.subnet, f"error:{exc.code}", request, user.id)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    record_audit(db, "dhcp.validate", candidate.subnet, "success" if validation.get("valid") else "invalid", request, user.id)
    if not validation.get("valid"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=validation.get("message"))
    return validation


@router.post("/dhcp/apply")
async def apply(
    data: SubnetApply,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    if data.dry_run and not data.candidate_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="dry_run requires candidate_id")
    if data.candidate_id:
        result = await _agent_call(
            "config.apply.staged",
            {
                "config": "kea6" if data.family == 6 else "kea",
                "candidate_id": data.candidate_id,
                "dry_run": data.dry_run,
            },
            user,
            request,
            db,
            "dhcp.apply",
        )
        return {"applied": True, **result}

    parameters = data.model_dump(exclude_none=True)
    parameters["pool"] = parameters.get("pool") or (await _agent_call(
        "dhcp.kea.calculate", {"subnet": data.subnet}, user, request, db, "dhcp.apply.calculate"
    ))["suggested_pool"]
    result = await _agent_call("dhcp.kea.subnet.create", parameters, user, request, db, "dhcp.apply")
    return {"applied": True, **result}


@router.get("/dhcp/isc/status")
async def isc_status(family: int = 4, user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dhcp.isc.status", {"family": family})
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/dhcp/isc/subnets")
async def isc_subnets(family: int = 4, user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dhcp.isc.subnets", {"family": family})
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/dhcp/isc/calculate")
async def isc_calculate(subnet: str, family: int = 4, user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dhcp.isc.calculate", {"subnet": subnet, "family": family})
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/dhcp/isc/preview")
async def isc_preview(
    data: SubnetCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    parameters = data.model_dump(exclude_none=True)
    parameters["pool"] = parameters.get("pool") or (await _agent_call(
        "dhcp.isc.calculate", {"subnet": data.subnet, "family": data.family}, user, request, db, "dhcp.isc.calculate"
    ))["suggested_pool"]
    result = await _agent_call("dhcp.isc.subnet.preview", parameters, user, request, db, "dhcp.isc.preview")
    return {**result, "end_of_life": True, "warning": "ISC DHCP is end-of-life. Migrate to Kea DHCP."}


@router.post("/dhcp/isc/apply")
async def isc_apply(
    data: SubnetApply,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    if data.family == 6:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ISC DHCPv6 is read-only")
    if not data.candidate_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="candidate_id is required")
    result = await _agent_call(
        "config.apply.staged",
        {"config": "isc", "candidate_id": data.candidate_id, "dry_run": data.dry_run},
        user,
        request,
        db,
        "dhcp.isc.apply",
    )
    return {**result, "applied": not data.dry_run}


@router.get("/dhcp/conflicts")
async def dhcp_conflicts(user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dhcp.conflicts")
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/dhcp/backend")
async def get_backend(user: User = Depends(get_current_user)):
    return {"backend": "Kea DHCP", "recommended": True}


@router.get("/dns/status")
async def dns_status(user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dns.bind9.status")
    except AgentError as exc:
        raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc


@router.get("/dns/zones")
async def list_zones(user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dns.bind9.zones")
    except AgentError as exc:
        raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc


@router.get("/dns/zones/{identifier}")
async def get_dns_zone(identifier: str, user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dns.bind9.zone", {"zone": identifier})
    except AgentError as exc:
        raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc


@router.post("/dns/zones")
async def create_dns_zone(
    data: ZoneCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    result = await _agent_call(
        "dns.bind9.zone.preview",
        {"zone": data.zone_name, "name": "@", "record_type": "NS", "value": f"ns1.{data.zone_name}.", "action": "add"},
        user,
        request,
        db,
        "dns.zone.create",
    )
    return {"zone": data.zone_name, **result}


@router.put("/dns/zones/{identifier}")
async def update_dns_zone(
    identifier: str,
    data: ZoneUpdate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    result = await _agent_call(
        "dns.bind9.zone.rename",
        {"zone": identifier, "new_zone": data.zone_name},
        user,
        request,
        db,
        "dns.zone.rename",
    )
    return {"renamed": True, **result}


@router.get("/dns/zones/{identifier}/adoption-token")
async def zone_adoption_token(identifier: str, user: User = Depends(require_roles("Administrator"))):
    try:
        return await asyncio.to_thread(call_agent,"dns.bind9.adoption.token", {"action": "zone", "target": identifier})
    except AgentError as exc:
        raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc


@router.delete("/dns/zones/{identifier}")
async def delete_dns_zone(
    identifier: str,
    request: Request,
    adoption_token: str = Header(default="", alias="X-Adoption-Token"),
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    result = await _agent_call(
        "dns.bind9.zone.delete",
        {"zone": identifier, "adoption_token": adoption_token},
        user,
        request,
        db,
        "dns.zone.delete",
    )
    return {"deleted": True, **result}


@router.get("/dns/zones/{identifier}/records")
async def get_records(identifier: str, user: User = Depends(get_current_user)):
    try:
        zone = await asyncio.to_thread(call_agent,"dns.bind9.zone", {"zone": identifier})
        return {"records": zone.get("records", [])}
    except AgentError as exc:
        raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc


@router.post("/dns/zones/{identifier}/records")
async def create_record(
    identifier: str,
    record: RecordCreate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    parameters = record.model_dump()
    parameters.update({"zone": identifier, "action": "add"})
    result = await _agent_call("dns.bind9.zone.preview", parameters, user, request, db, "dns.record.create")
    return {"created": True, **result}


@router.put("/dns/records/{identifier}")
async def update_record(
    identifier: str,
    record: RecordUpdate,
    request: Request,
    zone: str,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    parameters = record.model_dump()
    parameters.update({"zone": zone, "name": identifier, "action": "update"})
    result = await _agent_call("dns.bind9.zone.preview", parameters, user, request, db, "dns.record.update")
    return {"updated": True, **result}


@router.get("/dns/records/{identifier}/adoption-token")
async def record_adoption_token(
    identifier: str,
    zone: str,
    record_type: str = 'A',
    user: User = Depends(require_roles("Administrator")),
):
    target = f"{zone}:{identifier}:{record_type.upper()}"
    try:
        return await asyncio.to_thread(call_agent,"dns.bind9.adoption.token", {"action": "record", "target": target})
    except AgentError as exc:
        raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc


@router.delete("/dns/records/{identifier}")
async def delete_record(
    identifier: str,
    request: Request,
    zone: str,
    record_type: str = 'A',
    adoption_token: str = Header(default="", alias="X-Adoption-Token"),
    value: str = '',
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    preview_parameters = {
        "zone": zone,
        "name": identifier,
        "record_type": record_type.upper(),
        "action": "delete",
        "adoption_token": adoption_token,
    }
    if value:
        preview_parameters["value"] = value
    result = await _agent_call(
        "dns.bind9.zone.preview",
        preview_parameters,
        user,
        request,
        db,
        "dns.record.delete",
    )
    applied = await _agent_call(
        "dns.bind9.zone.apply",
        {"zone": zone, "candidate_id": result["candidate_id"]},
        user,
        request,
        db,
        "dns.record.delete.apply",
    )
    return {"deleted": True, "preview": result["preview"], **applied}


@router.get("/dns/calculate")
async def dns_calculate(network: str, user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"dns.bind9.calculate", {"network": network})
    except AgentError as exc:
        raise HTTPException(status_code=_agent_http_status(exc), detail=str(exc)) from exc


@router.post("/dns/validate")
async def validate_dns(
    candidate: Candidate,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    if not candidate.zone or not candidate.candidate_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="candidate_id and zone are required to validate a staged DNS candidate",
        )
    result = await _agent_call(
        "dns.bind9.zone.apply",
        {"zone": candidate.zone, "candidate_id": candidate.candidate_id, "dry_run": True},
        user,
        request,
        db,
        "dns.validate",
    )
    validation = result.get("validation") or {}
    if not validation.get("valid"):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=validation.get("message"))
    return validation


@router.post("/dns/apply")
async def apply_dns(
    data: ZoneApply,
    request: Request,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator", "Operator")),
):
    result = await _agent_call(
        "dns.bind9.zone.apply",
        {"zone": data.zone, "candidate_id": data.candidate_id, "dry_run": data.dry_run},
        user,
        request,
        db,
        "dns.apply",
    )
    return {"applied": True, **result}


@router.get("/operations")
async def operations(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
):
    try:
        records = await asyncio.to_thread(call_agent,"operations.list")
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    operations_list = records.get("operations", [])
    return {
        "operations": operations_list[offset:offset + limit],
        "total": len(operations_list),
        "limit": limit,
        "offset": offset,
    }


@router.get("/audit/logs")
async def audit_logs(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    action: str | None = None,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    query = db.query(AuditLog)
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


@router.get("/operations/{identifier}")
async def operation_details(identifier: str, user: User = Depends(get_current_user)):
    try:
        return await asyncio.to_thread(call_agent,"operations.get", {"operation_id": identifier})
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/operations/{identifier}/rollback")
async def rollback(
    identifier: str,
    backup_id: str | None = None,
    user: User = Depends(require_roles("Administrator")),
):
    if not backup_id:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="backup_id is required")
    try:
        return await asyncio.to_thread(call_agent,"config.rollback", {"backup_id": backup_id})
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/settings")
async def list_settings(
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    records = db.query(SettingsRecord).order_by(SettingsRecord.key).all()
    return {"settings": [{"key": record.key, "value": record.value} for record in records]}


@router.patch("/settings")
async def update_setting(
    payload: SettingsUpdate,
    db: ORMSession = Depends(get_db),
    user: User = Depends(require_roles("Administrator")),
):
    setting = db.query(SettingsRecord).filter(SettingsRecord.key == payload.key).first()
    if setting is None:
        setting = SettingsRecord(key=payload.key, value=payload.value)
        db.add(setting)
    else:
        setting.value = payload.value
    db.add(AuditLog(user_id=user.id, action="settings.update", resource=payload.key, result="success"))
    db.commit()
    db.refresh(setting)
    return {"key": setting.key, "value": setting.value}
