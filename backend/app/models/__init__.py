import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String

from ..core.database import Base
from ..core.sqltypes import Uuid


def _id():
    return uuid.uuid4()


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id = Column(Uuid, primary_key=True, default=_id)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, default="Viewer", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=_now)


class Session(Base):
    __tablename__ = "sessions"

    id = Column(Uuid, primary_key=True, default=_id)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String, unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=_now)


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id = Column(Uuid, primary_key=True, default=_id)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String, nullable=False)
    token_hash = Column(String, unique=True, nullable=False)
    scopes = Column(JSON, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=_now)
    revoked = Column(Boolean, default=False, nullable=False)


class ServiceInstance(Base):
    __tablename__ = "service_instances"

    id = Column(Uuid, primary_key=True, default=_id)
    service_type = Column(String, nullable=False)
    implementation = Column(String, nullable=False)
    version = Column(String, nullable=True)
    detected = Column(Boolean, default=False)
    status = Column(String, nullable=False)
    last_detected_at = Column(DateTime, default=_now)


class ConfigBackup(Base):
    __tablename__ = "configuration_backups"

    id = Column(Uuid, primary_key=True, default=_id)
    service_instance_id = Column(Uuid, ForeignKey("service_instances.id", ondelete="CASCADE"), nullable=False)
    operation_id = Column(Uuid, ForeignKey("operations.id", ondelete="CASCADE"), nullable=False)
    backup_location = Column(String, nullable=True)
    checksum = Column(String, nullable=False)
    created_at = Column(DateTime, default=_now)


class Operation(Base):
    __tablename__ = "operations"

    id = Column(Uuid, primary_key=True, default=_id)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    operation_type = Column(String, nullable=False)
    service_type = Column(String, nullable=False)
    status = Column(String, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    error_summary = Column(String, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Uuid, primary_key=True, default=_id)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String, nullable=False)
    resource = Column(String, nullable=False)
    result = Column(String, nullable=False)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)
    created_at = Column(DateTime, default=_now)


class SettingsRecord(Base):
    __tablename__ = "settings"

    key = Column(String, primary_key=True)
    value = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=_now)


class Server(Base):
    __tablename__ = "servers"

    id = Column(Uuid, primary_key=True, default=_id)
    name = Column(String, unique=True, nullable=False)
    host = Column(String, nullable=False, default="localhost")
    ssh_user = Column(String, nullable=False, default="dasher")
    ssh_port = Column(Integer, nullable=False, default=22)
    agent_socket = Column(String, nullable=False, default="/run/Dasher-manager/agent.sock")
    known_hosts = Column(String, nullable=True)
    host_key_fingerprint = Column(String, nullable=True)
    enabled = Column(Boolean, default=True, nullable=False)
    is_local = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=_now)
    last_seen_at = Column(DateTime, nullable=True)
    last_error = Column(String, nullable=True)


Settings = SettingsRecord

__all__ = [
    "User", "Session", "ApiToken", "ServiceInstance", "ConfigBackup", "Operation",
    "AuditLog", "SettingsRecord", "Settings", "Server",
]
