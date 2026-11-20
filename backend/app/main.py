"""
Dasher Manager Backend (FastAPI)

- FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite
- Unprivileged user: dasher (group: dasher)
- REST API under /api/v1/
- Service adapters: Kea DHCP, ISC DHCP, BIND9 DNS, systemd
- Unix Domain Socket: /run/Dasher-manager/agent.sock for Dasher Agent (root)
"""

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, String, Boolean, DateTime, UUID as UD
from sqlalchemy.ext.declarative import Base
from sqlalchemy.orm import sessionmaker, Session
from datetime import datetime, timedelta

# --- Configuration ---
SQLITE_DB = "Dasher.db"
DASHER_USER = "dasher"
DASHER_GROUP = "dasher"

# --- Security ---
security = HTTPBearer()

# --- App ---
app = FastAPI(title="Dasher Manager")

# --- Database setup (lazy) ---
_engine = None
_SessionLocal = None

async def init_db():
    global _engine, _SessionLocal
    if _engine is None:
        _engine = create_engine("sqlite:///Dasher.db", echo=False)
        _SessionLocal = sessionmaker(bind=_engine, autocommit=False, class_=Session)
    return _SessionLocal()

SessionLocal = _SessionLocal

# --- Models ---
class User(Base):
    __tablename__ = "users"
    id = Column(UD, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(String, default="Viewer")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Session(Base):
    __tablename__ = "sessions"
    id = Column(UD, primary_key=True)
    user_id = Column(UD, nullable=False)
    token_hash = Column(String, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class ServiceInstance(Base):
    __tablename__ = "service_instances"
    id = Column(UD, primary_key=True)
    service_type = Column(String, nullable=False)
    implementation = Column(String, nullable=False)
    version = Column(String, nullable=True)
    detected = Column(Boolean, default=False)
    status = Column(String, nullable=False)
    last_detected_at = Column(DateTime, default=datetime.utcnow)

class ConfigBackup(Base):
    __tablename__ = "configuration_backups"
    id = Column(UD, primary_key=True)
    service_instance_id = Column(UD, nullable=False)
    operation_id = Column(UD, nullable=False)
    backup_location = Column(String, nullable=True)
    checksum = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class Operation(Base):
    __tablename__ = "operations"
    id = Column(UD, primary_key=True)
    user_id = Column(UD, nullable=False)
    operation_type = Column(String, nullable=False)
    service_type = Column(String, nullable=False)
    status = Column(String, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    error_summary = Column(String, nullable=True)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(UD, primary_key=True)
    user_id = Column(UD, nullable=False)
    action = Column(String, nullable=False)
    resource = Column(String, nullable=False)
    result = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class Settings(Base):
    __tablename__ = "settings"
    key = Column(String, nullable=False)
    value = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)

# --- Helpers ---
def create_user(username: str, password_hash: str, role: str = "Viewer"):
    session = SessionLocal()
    try:
        user = User(username=username, password_hash=password_hash, role=role, is_active=True)
        session.add(user)
        session.commit()
        session.refresh(user)
        return user
    except Exception as e:
        session.rollback()
        raise e
    finally:
        session.close()

def create_session(user_id: UD, token_hash: str, expires_at: datetime):
    session = SessionLocal()
    try:
        sess = Session(engine=_engine)
        sess.add(Session(user_id=user_id, token_hash=token_hash, expires_at=expires_at))
        sess.commit()
        session.close()
    except Exception:
        sess.rollback()
        raise
    finally:
        session.close()

def create_service_instance(service_type: str, implementation: str, version: str = None, detected: bool = False, status: str = "active"):
    session = SessionLocal()
    try:
        s = ServiceInstance(service_type=service_type, implementation=implementation, version=version, detected=detected, status=status)
        session.add(s)
        session.commit()
        session.refresh(s)
        return s
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

def create_config_backup(service_instance_id: UD, operation_id: UD, backup_location: str = None, checksum: str = None):
    session = SessionLocal()
    try:
        cfg = ConfigBackup(service_instance_id=service_instance_id, operation_id=operation_id, backup_location=backup_location, checksum=checksum)
        session.add(cfg)
        session.commit()
        session.refresh(cfg)
        return cfg
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

def create_operation(user_id: UD, operation_type: str, service_type: str, status: str = "pending"):
    session = SessionLocal()
    try:
        op = Operation(user_id=user_id, operation_type=operation_type, service_type=service_type, status=status)
        session.add(op)
        session.commit()
        session.refresh(op)
        return op
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

def create_audit_log(user_id: UD, action: str, resource: str, result: str):
    session = SessionLocal()
    try:
        log = AuditLog(user_id=user_id, action=action, resource=resource, result=result)
        session.add(log)
        session.commit()
        session.refresh(log)
        return log
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

def create_setting(key: str, value: dict):
    session = SessionLocal()
    try:
        s = Settings(key=key, value=value)
        session.add(s)
        session.commit()
        session.refresh(s)
        return s
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

# --- Database init ---
@app.on_event("startup")
async def on_startup():
    _engine = create_engine("sqlite:///Dasher.db", echo=False)
    _SessionLocal = sessionmaker(bind=_engine, autocommit=False, class_=Session)

async def init_database():
    """Create tables if they don't exist."""
    from sqlalchemy import MetaData
    metadata = MetaData()
    metadata.create_all(bind=_engine)

# --- Auth ---
@app.post("/auth/login", response_model=User)
async def login(payload: UserLogin = Depends(security)):
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.username == payload.username).first()
        if not user or user.password_hash != payload.password_hash:
            raise HTTPException(status_code=401, detail="Invalid credentials")
        user.is_active = True
        create_session(user.id, "token_hash", datetime.utcnow() + timedelta(hours=1))
        return user
    except Exception as e:
        raise HTTPException(status_code=500, detail="Authentication error")

# --- Dashboard ---
@app.get("/system/overview")
async def overview(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"hostname": "localhost", "os": "Linux", "kernel": "unknown", "cpu": "unknown", "memory": "unknown", "disk": "unknown", "network": {"interfaces": [], "routes": [], "resolvers": []}, "uptime": "unknown", "services": []}
    finally:
        pass

# --- System Monitoring ---
@app.get("/system/monitor/cpu")
async def cpu(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"cpu": "unknown"}

@app.get("/system/monitor/memory")
async def memory(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"memory": "unknown"}

@app.get("/system/monitor/disk")
async def disk(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"disk": "unknown"}

@app.get("/system/monitor/network")
async def network(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"interfaces": [], "routes": [], "resolvers": []}
    finally:
        pass

@app.get("/system/monitor/uptime")
async def uptime(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"uptime": "unknown"}

# --- System Services ---
@app.get("/system/services")
async def services(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"services": []}
    finally:
        pass

# --- Network ---
@app.get("/network/interfaces")
async def interfaces(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"interfaces": []}
    finally:
        pass

@app.get("/network/routes")
async def routes(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"routes": []}
    finally:
        pass

@app.get("/network/resolvers")
async def resolvers(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"resolvers": []}
    finally:
        pass

# --- DHCP ---
@app.post("/dhcp/subnets")
async def create_subnet(data: SubnetCreate = Depends()):
    return {"subnet": data.subnet, "pool": data.pool}

@app.get("/dhcp/status")
async def get_dhcp_status(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"backend": "Kea DHCP"}

@app.get("/dhcp/subnets")
async def get_subnets(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"subnets": []}
    finally:
        pass

@app.post("/dhcp/subnets")
async def post_subnet(backend: str, subnet: str, pool: str = None):
    session = SessionLocal()
    try:
        return {"subnet": subnet, "pool": pool}
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to create subnet")

@app.put("/dhcp/subnets/{id}")
async def update_subnet(id: str, data: SubnetUpdate = Depends()):
    session = SessionLocal()
    try:
        return {"id": id, "updated": data}
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to update subnet")

@app.delete("/dhcp/subnets/{id}")
async def delete_subnet(id: str):
    session = SessionLocal()
    try:
        return {"id": id, "deleted": True}
    finally:
        pass

@app.get("/dhcp/leases")
async def get_leases(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"leases": []}
    finally:
        pass

@app.get("/dhcp/reservations")
async def get_reservations(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"reservations": []}
    finally:
        pass

@app.post("/dhcp/validate")
async def validate(backend: str, candidate: SubnetCandidate = Depends()):
    session = SessionLocal()
    try:
        return {"validated": backend}
    except Exception:
        raise HTTPException(status_code=500, detail="Validation failed")

@app.post("/dhcp/apply")
async def apply(backend: str, subnet: SubnetApply = Depends()):
    session = SessionLocal()
    try:
        return {"applied": backend, "subnet": subnet}
    except Exception:
        raise HTTPException(status_code=500, detail="Apply failed")

@app.get("/dhcp/backend")
async def get_backend(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"backend": "Kea DHCP"}

@app.get("/dhcp/leases")
async def get_leases(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"leases": []}

@app.get("/dhcp/reservations")
async def get_reservations(auth: HTTPAuthorizationCredentials = Depends(security)):
    return {"reservations": []}

# --- DHCP Lease ---
@app.get("/dhcp/leases")
async def get_leases(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"leases": []}
    finally:
        pass

# --- DNS ---
@app.post("/dns/zones")
async def create_dns_zone(zone_name: str = Depends()):
    pass

@app.get("/dns/zones")
async def list_zones(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"zones": []}
    finally:
        pass

@app.post("/dns/zones/{id}")
async def create_dns_zone(id: str, data: ZoneCreate = Depends()):
    pass

@app.get("/dns/zones/{id}")
async def get_dns_zone(id: str, auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"zone": "debian.lab"}
    finally:
        pass

@app.put("/dns/zones/{id}")
async def update_dns_zone(id: str, data: ZoneUpdate = Depends()):
    pass

@app.delete("/dns/zones/{id}")
async def delete_dns_zone(id: str):
    pass

@app.get("/dns/zones/{id}/records")
async def get_records(id: str, auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"records": []}
    finally:
        pass

@app.post("/dns/zones/{id}/records")
async def create_record(id: str, record: RecordCreate = Depends()):
    pass

@app.put("/dns/records/{id}")
async def update_record(id: str, record: RecordUpdate = Depends()):
    pass

@app.delete("/dns/records/{id}")
async def delete_record(id: str):
    pass

@app.post("/dns/validate")
async def validate_dns(zone_name: str, candidate: Candidate = Depends()):
    pass

@app.post("/dns/apply")
async def apply_dns(zone: str, candidate: Candidate = Depends()):
    pass

# --- Operations ---
@app.get("/operations")
async def operations(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"operations": []}
    finally:
        pass

@app.get("/operations/{id}")
async def operation_details(id: str, auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        return {"id": id, "details": {}}
    finally:
        pass

@app.post("/operations/{id}/rollback")
async def rollback(id: str):
    pass

# --- Settings ---
@app.patch("/settings", body={"key": str, "value": dict})
async def update_setting(key: str, value: dict, auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        s = Settings(key=key, value=value)
        session.add(s)
        session.commit()
        session.refresh(s)
        return s
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

# --- Security Middleware ---
@app.get("/auth/me")
async def current_user(auth: HTTPAuthorizationCredentials = Depends(security)):
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.username == "admin").first()
        if not user:
            raise HTTPException(status_code=401, detail="Admin user not found")
        return {"user": user.username}
    finally:
        pass

# --- Health ---
@app.get("/health")
async def health():
    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
