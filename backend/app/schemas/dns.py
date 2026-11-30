from pydantic import BaseModel


class ZoneCreate(BaseModel):
    zone_name: str


class ZoneUpdate(BaseModel):
    zone_name: str


class RecordCreate(BaseModel):
    name: str
    record_type: str = "A"
    value: str = ""
    ttl: int = 3600


class RecordUpdate(BaseModel):
    name: str
    record_type: str = "A"
    value: str = ""
    ttl: int = 3600


class ZoneApply(BaseModel):
    zone: str
    candidate_id: str
    dry_run: bool = False


class Candidate(BaseModel):
    candidate_id: str = ""
