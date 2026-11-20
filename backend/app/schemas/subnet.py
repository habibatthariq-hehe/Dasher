# Pydantic models for backend

from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class UserLogin(BaseModel):
    username: str
    password_hash: str

class SubnetCreate(BaseModel):
    backend: str
    subnet: str
    pool: Optional[str] = None

class SubnetUpdate(BaseModel):
    subnet: str
    pool: Optional[str] = None

class SubnetApply(BaseModel):
    subnet: str

class SubnetCandidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None

class ZoneCreate(BaseModel):
    zone_name: str

class ZoneUpdate(BaseModel):
    zone_name: str

class RecordCreate(BaseModel):
    key: str
    value: dict

class RecordUpdate(BaseModel):
    key: str
    value: dict

class Candidate(BaseModel):
    zone: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None
