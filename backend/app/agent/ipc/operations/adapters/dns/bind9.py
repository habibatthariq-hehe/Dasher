"""
BIND9 DNS Adapter

MVP features: zone management (forward, reverse, A/AAAA, CNAME, MX, TXT, NS, PTR),
record management, validation, zone creation, etc.
"""

from abc import ABC, abstractmethod
from typing import Optional

class Zone(BaseModel):
    zone_name: str

    @abstractmethod
    def detect(self) -> str:
        pass

    @abstractmethod
    def get_status(self) -> str:
        pass

    @abstractmethod
    def get_config(self) -> dict:
        pass

    @abstractmethod
    def validate(self, candidate: dict) -> bool:
        pass

    @abstractmethod
    def apply(self, candidate: dict) -> dict:
        pass

    @abstractmethod
    def rollback(self, backup_id: str) -> dict:
        pass
