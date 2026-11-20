"""
Kea DHCP Adapter (Primary backend for new deployments)

MVP features:
- DHCPv4 server detection.
- Subnet management.
- Address pool management.
- Router option.
- DNS server option.
- Domain name option.
- Lease visibility.
- Host reservations.
- Configuration validation.
- Configuration backup.
- Configuration application.

Kea configuration is JSON-based.

The adapter must preserve unsupported configuration sections when making changes. It must not regenerate the entire configuration from only the fields exposed in the UI.

"""

from abc import ABC, abstractmethod
from typing import Optional
from pydantic import BaseModel

from .base import ServiceAdapter

# --- SubnetCreate model (input for create_subnet) ---
class SubnetCreate(BaseModel):
    backend: str
    subnet: str
    pool: Optional[str] = None


# --- SubnetUpdate model (input for update_subnet) ---
class SubnetUpdate(BaseModel):
    subnet: str
    pool: Optional[str] = None


# --- SubnetApply model (input for apply_subnet) ---
class SubnetApply(BaseModel):
    subnet: str


# --- SubnetCandidate model (input for validate/apply) ---
class SubnetCandidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


# --- Candidate model (generic) ---
class Candidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


# --- ServiceAdapter (concrete implementation) ---
class KeaDHCPServiceAdapter(ServiceAdapter):
    """Kea DHCP adapter implementing ServiceAdapter."""

    def detect(self):
        return "Kea DHCP"

    def get_status(self):
        return {"detected": True, "status": "active"}

    def get_config(self):
        # Placeholder: return JSON-based Kea config
        return {"backend": "Kea", "config": {"json": True}}

    def validate(self, candidate: Candidate) -> bool:
        # Placeholder: basic validation
        return candidate.backend == "Kea DHCP" and candidate.subnet != "0.0.0.0/0"

    def apply(self, candidate: Candidate) -> dict:
        return {"applied": "Kea", "subnet": candidate.subnet}

    def rollback(self, backup_id: str) -> dict:
        return {"backup_id": backup_id, "status": "rolled_back"}
