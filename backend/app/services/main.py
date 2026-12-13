from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session as ORMSession

from ..core.database import get_db
from ..models import User
from ..schemas import UserLogin, UserOut
from ..security import DUMMY_PASSWORD_HASH, get_current_user, issue_session, revoke_session, verify_password

bearer = HTTPBearer()

router = APIRouter(prefix="/services")


def authenticate(db: ORMSession, username: str, password: str) -> User:
    user = db.query(User).filter(User.username == username).first()
    stored_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    if user is None or not verify_password(stored_hash, password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Inactive user")
    return user


def to_user_out(user: User) -> dict:
    return {"id": str(user.id), "username": user.username, "role": user.role, "is_active": user.is_active}


@router.post("/auth/login", response_model=dict)
async def login(payload: UserLogin, db: ORMSession = Depends(get_db)):
    user = authenticate(db, payload.username, payload.password)
    return {"access_token": issue_session(db, user.id), "user": to_user_out(user)}


@router.get("/auth/me", response_model=UserOut)
async def current_user(user: User = Depends(get_current_user)):
    return to_user_out(user)


@router.post("/auth/logout")
async def logout(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: ORMSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    revoke_session(db, credentials.credentials)
    return {"status": "logged_out"}
