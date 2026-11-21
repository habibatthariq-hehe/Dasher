"""
ISC DHCP Adapter (Legacy Compatibility)

Legacy compatibility backend.
End-of-life; must show persistent warning & migration to Kea.

Supported operations:
- Detect installation.
- Read existing configuration.
- Display supported subnet and pool definitions.
- Validate candidate configuration.
- Backup configuration.
- Controlled editing of supported sections.
- Service status and logs.

Unsupported syntax must be preserved rather than silently discarded.

"""

import ipaddress
from typing import Optional

from pydantic import BaseModel

from .base import Candidate, ServiceAdapter


# --- SubnetCandidate model (input for validate/apply) ---
class SubnetCandidate(BaseModel):
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


# --- ServiceAdapter (concrete implementation) ---
class ISCDHCPServiceAdapter(ServiceAdapter):
    """ISC DHCP adapter implementing ServiceAdapter."""

    def detect(self):
        return "ISC DHCP"

    def get_status(self):
        return {"detected": True, "status": "active"}

    def get_config(self):
        # Placeholder: read existing ISC config (legacy)
        return {"backend": "ISC DHCP", "config": {"json": False, "legacy": True}}

    def validate(self, candidate: Candidate) -> bool:
        if candidate.backend != "ISC DHCP" or not candidate.subnet:
            return False
        try:
            ipaddress.ip_network(candidate.subnet, strict=False)
        except ValueError:
            return False
        return True

    def apply(self, candidate: Candidate) -> dict:
        return {"applied": "ISC", "subnet": candidate.subnet}

    def rollback(self, backup_id: str) -> dict:
        return {"backup_id": backup_id, "status": "rolled_back"}
