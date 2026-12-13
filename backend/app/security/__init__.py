import hashlib
import hmac
import json
import logging
import logging.handlers
import os
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session as ORMSession

from ..core.config import settings
from ..core.database import get_db
from ..models import ApiToken, AuditLog, User
from ..models import Session as SessionModel

logger = logging.getLogger(__name__)

try:
    from argon2 import PasswordHasher
    from argon2.exceptions import VerificationError, VerifyMismatchError
    _hasher = PasswordHasher()
except ImportError:
    _hasher = None
    logger.warning("argon2-cffi is not installed; falling back to PBKDF2-SHA256 password hashing")

PBKDF2_ITERATIONS = 600_000
PBKDF2_MIN_ITERATIONS = 100_000
PBKDF2_MAX_ITERATIONS = 10_000_000
VALID_ROLES = frozenset({"Administrator", "Operator", "Viewer"})
# Syntactically valid PBKDF2 hash verified for unknown usernames so login
# timing does not reveal whether an account exists.
DUMMY_PASSWORD_HASH = (
    f"pbkdf2_sha256${PBKDF2_ITERATIONS}${'00' * 16}${'00' * 32}"
)


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_username(username: str) -> str:
    return username.strip().lower()


def hash_password(password: str) -> str:
    if _hasher is not None:
        return _hasher.hash(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def _argon2_params_too_weak(stored: str) -> bool:
    try:
        parts = stored.split("$")
        params = next(part for part in parts if part.startswith("m="))
        values = dict(item.split("=", 1) for item in params.split(","))
        return int(values["m"]) < 8192 or int(values["t"]) < 1
    except (StopIteration, KeyError, ValueError):
        return True


def verify_password(stored: str, password: str) -> bool:
    if stored.startswith("$argon2"):
        if _hasher is None or _argon2_params_too_weak(stored):
            return False
        try:
            return _hasher.verify(stored, password)
        except (VerifyMismatchError, VerificationError):
            return False
    try:
        algorithm, iterations_text, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        if not PBKDF2_MIN_ITERATIONS <= iterations <= PBKDF2_MAX_ITERATIONS:
            return False
        salt_bytes = bytes.fromhex(salt)
        if len(salt_bytes) < 8:
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt_bytes, iterations
        )
        return hmac.compare_digest(candidate.hex(), digest)
    except (ValueError, TypeError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_user(db: ORMSession, username: str, password: str, role: str = "Viewer") -> User:
    if role not in VALID_ROLES:
        raise ValueError(f"unknown role: {role!r}")
    user = User(
        username=normalize_username(username),
        password_hash=hash_password(password),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def issue_session(db: ORMSession, user_id) -> str:
    token = secrets.token_urlsafe(settings.token_bytes)
    record = SessionModel(
        user_id=user_id,
        token_hash=hash_token(token),
        expires_at=utcnow() + timedelta(hours=settings.session_hours),
    )
    db.add(record)
    db.commit()
    return token


def revoke_session(db: ORMSession, token: str) -> None:
    record = db.query(SessionModel).filter(SessionModel.token_hash == hash_token(token)).first()
    if record is not None:
        db.delete(record)
        db.commit()


def revoke_all_sessions(db: ORMSession, user_id) -> int:
    records = db.query(SessionModel).filter(SessionModel.user_id == user_id).all()
    for record in records:
        db.delete(record)
    db.commit()
    return len(records)


def list_sessions(db: ORMSession, user_id) -> list[SessionModel]:
    return (
        db.query(SessionModel)
        .filter(SessionModel.user_id == user_id, SessionModel.expires_at > utcnow())
        .order_by(SessionModel.created_at.desc())
        .all()
    )


def purge_expired_sessions(db: ORMSession) -> None:
    expired = db.query(SessionModel).filter(SessionModel.expires_at <= utcnow()).all()
    for record in expired:
        db.delete(record)
    if expired:
        db.commit()


def set_auth_cookies(response: Response, token: str, csrf_token: str | None = None) -> None:
    max_age = settings.session_hours * 3600
    response.set_cookie(
        settings.session_cookie,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie,
        csrf_token or secrets.token_urlsafe(32),
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(settings.session_cookie, path="/")
    response.delete_cookie(settings.csrf_cookie, path="/")


def get_bearer_token(request: Request) -> str | None:
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def get_request_token(request: Request) -> str | None:
    return request.cookies.get(settings.session_cookie)


def issue_api_token(db: ORMSession, user_id, name: str, scopes: list[str], days: int):
    token = secrets.token_urlsafe(settings.token_bytes)
    record = ApiToken(
        user_id=user_id,
        name=name,
        token_hash=hash_token(token),
        scopes=list(scopes),
        expires_at=utcnow() + timedelta(days=days),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return token, record


def list_api_tokens(db: ORMSession, user_id) -> list[ApiToken]:
    return db.query(ApiToken).filter(ApiToken.user_id == user_id).order_by(ApiToken.created_at.desc()).all()


def revoke_all_api_tokens(db: ORMSession, user_id) -> int:
    records = (
        db.query(ApiToken)
        .filter(ApiToken.user_id == user_id, ApiToken.revoked.is_(False))
        .all()
    )
    for record in records:
        record.revoked = True
    if records:
        db.commit()
    return len(records)


def revoke_api_token(db: ORMSession, user_id, token_id) -> bool:
    record = db.query(ApiToken).filter(ApiToken.id == token_id, ApiToken.user_id == user_id).first()
    if record is None:
        return False
    record.revoked = True
    db.commit()
    return True


def get_current_user(request: Request, db: ORMSession = Depends(get_db)) -> User:
    bearer = get_bearer_token(request)
    if bearer:
        token = db.query(ApiToken).filter(ApiToken.token_hash == hash_token(bearer)).first()
        if token is None or token.revoked or token.expires_at <= utcnow():
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired API token")
        scopes = set(token.scopes)
        needed = "write" if request.method in {"POST", "PUT", "PATCH", "DELETE"} else "read"
        if "admin" not in scopes and needed not in scopes:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="API token scope is insufficient")
        user = db.query(User).filter(User.id == token.user_id).first()
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")
        request.state.api_scopes = sorted(scopes)
        request.state.api_token_id = str(token.id)
        return user

    session_token = get_request_token(request)
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    record = db.query(SessionModel).filter(
        SessionModel.token_hash == hash_token(session_token)
    ).first()
    if record is None or record.expires_at <= utcnow():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user = db.query(User).filter(User.id == record.user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive user")
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
        return user
    return checker


def record_audit(
    db: ORMSession,
    action: str,
    resource: str,
    result: str,
    request: Request | None = None,
    user_id=None,
) -> None:
    if request is not None:
        from ..core import config as _core_config
        from ..core.proxy import effective_client_ip

        _peer = request.client.host if request.client else None
        ip_address = effective_client_ip(request.headers, _peer, _core_config.settings.trusted_proxies)
    else:
        ip_address = None
    user_agent = request.headers.get("user-agent", "")[:512] if request is not None else None
    db.add(AuditLog(
        user_id=user_id,
        action=action,
        resource=resource,
        result=result,
        ip_address=ip_address,
        user_agent=user_agent,
    ))
    db.commit()
    audit_logger = _file_audit_logger()
    if audit_logger is not None:
        audit_logger.info(json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "user_id": str(user_id) if user_id else None,
            "action": action,
            "resource": resource,
            "result": result,
            "ip_address": ip_address,
            "user_agent": user_agent,
        }, separators=(",", ":")))


class RateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int):
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if window_seconds < 1:
            raise ValueError("window_seconds must be at least 1")
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = {}

    def _prune_expired(self, now: float | None = None) -> None:
        moment = time.monotonic() if now is None else now
        for key in list(self._attempts):
            attempts = [t for t in self._attempts[key] if moment - t < self.window_seconds]
            if attempts:
                self._attempts[key] = attempts
            else:
                del self._attempts[key]

    def retry_after(self, key: str) -> int:
        now = time.monotonic()
        attempts = [moment for moment in self._attempts.get(key, []) if now - moment < self.window_seconds]
        if attempts:
            self._attempts[key] = attempts
        else:
            self._attempts.pop(key, None)
        if len(attempts) < self.max_attempts:
            return 0
        return int(self.window_seconds - (now - attempts[0])) + 1

    def record(self, key: str) -> None:
        if len(self._attempts) > 1024:
            self._prune_expired()
        self._attempts.setdefault(key, []).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._attempts.pop(key, None)

    def clear(self) -> None:
        self._attempts.clear()


login_limiter = RateLimiter(settings.login_rate_limit, settings.login_window_seconds)

_audit_logger: logging.Logger | None = None


def _file_audit_logger() -> logging.Logger | None:
    global _audit_logger
    path = os.getenv("DASHER_AUDIT_FILE")
    if not path:
        return None
    if _audit_logger is None:
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=10_000_000, backupCount=5)
        handler.setFormatter(logging.Formatter("%(message)s"))
        configured = logging.getLogger("dasher.audit")
        configured.setLevel(logging.INFO)
        configured.addHandler(handler)
        configured.propagate = False
        _audit_logger = configured
    return _audit_logger
