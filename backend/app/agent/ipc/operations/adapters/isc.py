"""
ISC DHCP Adapter (Legacy Compatibility)

End-of-life; must show persistent warning & migration to Kea.
"""

from abc import ABC, abstractmethod
from typing import Optional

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
