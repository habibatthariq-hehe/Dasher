from abc import ABC, abstractmethod
from typing import Optional

from pydantic import BaseModel


class SubnetCandidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


class SubnetApply(BaseModel):
    subnet: str


class SubnetUpdate(BaseModel):
    subnet: str
    pool: Optional[str] = None


class SubnetCreate(BaseModel):
    backend: str
    subnet: str
    pool: Optional[str] = None


class ZoneCandidate(BaseModel):
    zone: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


class Candidate(BaseModel):
    backend: str = ""
    candidate_id: str = ""
    subnet: str = ""
    pool: Optional[str] = None
    zone: str = ""
    backup_id: Optional[str] = None


class Zone(BaseModel):
    zone_name: str


class Record(BaseModel):
    key: str
    value: dict


class RecordUpdate(BaseModel):
    key: str
    value: dict


class ZoneUpdate(BaseModel):
    zone_name: str


class ValidatorInput(BaseModel):
    candidate: Candidate


class SystemdService(BaseModel):
    service_type: str
    implementation: str


class ServiceAdapterInput(BaseModel):
    operation: str
    request_id: str
    parameters: Optional[dict] = None


class ServiceAdapter(ABC):
    @abstractmethod
    def detect(self):
        pass

    @abstractmethod
    def get_status(self):
        pass

    @abstractmethod
    def get_config(self):
        pass

    @abstractmethod
    def validate(self, candidate: Candidate):
        pass

    @abstractmethod
    def apply(self, candidate: Candidate):
        pass

    @abstractmethod
    def rollback(self, backup_id: str):
        pass
