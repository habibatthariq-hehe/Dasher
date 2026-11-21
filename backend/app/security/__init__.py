import hashlib
import hmac
import logging
import secrets
import time
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session as ORMSession

from ..core.config import settings
from ..core.database import get_db
from ..models import AuditLog, User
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


def utcnow():
    return datetime.utcnow()


def normalize_username(username: str) -> str:
    return username.strip().lower()


def hash_password(password: str) -> str:
    if _hasher is not None:
        return _hasher.hash(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(stored: str, password: str) -> bool:
    if stored.startswith("$argon2"):
        if _hasher is None:
            return False
        try:
            return _hasher.verify(stored, password)
        except (VerifyMismatchError, VerificationError):
            return False
    try:
        algorithm, iterations, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(iterations)
        )
        return hmac.compare_digest(candidate.hex(), digest)
    except (ValueError, TypeError):
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_user(db: ORMSession, username: str, password: str, role: str = "Viewer") -> User:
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


def get_request_token(request: Request) -> str | None:
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return request.cookies.get(settings.session_cookie)


def get_current_user(request: Request, db: ORMSession = Depends(get_db)) -> User:
    token = get_request_token(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    record = db.query(SessionModel).filter(
        SessionModel.token_hash == hash_token(token)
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
    db.add(AuditLog(
        user_id=user_id,
        action=action,
        resource=resource,
        result=result,
        ip_address=request.client.host if request is not None and request.client else None,
        user_agent=(request.headers.get("user-agent", "")[:512] if request is not None else None),
    ))
    db.commit()


class RateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, list[float]] = {}

    def retry_after(self, key: str) -> int:
        now = time.monotonic()
        attempts = [moment for moment in self._attempts.get(key, []) if now - moment < self.window_seconds]
        self._attempts[key] = attempts
        if len(attempts) < self.max_attempts:
            return 0
        return int(self.window_seconds - (now - attempts[0])) + 1

    def record(self, key: str) -> None:
        self._attempts.setdefault(key, []).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._attempts.pop(key, None)

    def clear(self) -> None:
        self._attempts.clear()


login_limiter = RateLimiter(settings.login_rate_limit, settings.login_window_seconds)
