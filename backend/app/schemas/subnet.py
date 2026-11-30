from typing import Optional

from pydantic import BaseModel


class SubnetCreate(BaseModel):
    subnet: str
    family: int = 4
    pool: Optional[str] = None
    routers: Optional[list[str]] = None
    dns_servers: Optional[list[str]] = None
    domain_name: Optional[str] = None
    prefix_delegation: Optional[dict[str, str]] = None


class SubnetUpdate(BaseModel):
    subnet: str
    family: int = 4
    original_subnet: Optional[str] = None
    pool: Optional[str] = None
    routers: Optional[list[str]] = None
    dns_servers: Optional[list[str]] = None
    domain_name: Optional[str] = None
    prefix_delegation: Optional[dict[str, str]] = None


class SubnetApply(BaseModel):
    subnet: str
    family: int = 4
    pool: Optional[str] = None
    candidate_id: Optional[str] = None
    prefix_delegation: Optional[dict[str, str]] = None
    dry_run: bool = False


class SubnetCandidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None
    content: Optional[str] = None


class ReservationCreate(BaseModel):
    subnet: str
    hw_address: str | None = None
    duid: str | None = None
    ip_address: str
    family: int = 4


class SubnetCalculateParams(BaseModel):
    subnet: str
