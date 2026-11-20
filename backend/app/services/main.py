"""
Backend service logic.

- Authentication
- Authorization (RBAC)
- Business logic
- Validation
- Audit logging
- Agent communication
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from .models import User, Session, ServiceInstance, ConfigBackup, Operation, AuditLog, Settings
from .schemas import SubnetCreate, SubnetUpdate, SubnetApply, SubnetCandidate, SubnetApply, SubnetCreate

router = APIRouter(prefix="/services")

# --- Dummy in-memory state (replace with real DB queries) ---
# _users, _sessions, _service_instances, _config_backups, _operations, _audit_logs, _settings

# --- Auth ---
@router.post("/auth/login")
async def login(user_login: UserLogin = Depends()):
    # placeholder
    return {"message": "login placeholder"}

# --- Authorization ---
@router.get("/auth/me")
async def current_user(auth: HTTPAuthorizationCredentials = Depends()):
    return {"user": "admin"}
