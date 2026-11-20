"""
Kea DHCP Adapter

MVP features: detection, subnet/pool mgmt, reservations, leases, validation, backup, rollback.
Kea configuration is JSON-based.
"""

from abc import ABC, abstractmethod
from typing import Optional
from pydantic import BaseModel

class SubnetCandidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None

    @abstractmethod
    def validate(self, candidate: SubnetCandidate) -> bool:
        pass

    @abstractmethod
    def apply(self, candidate: SubnetCandidate) -> dict:
        pass

    @abstractmethod
    def rollback(self, backup_id: str) -> dict:
        pass
