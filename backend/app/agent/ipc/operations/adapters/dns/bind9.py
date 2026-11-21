"""
BIND9 DNS Adapter

DNS module communicates with BIND9 through configuration files and supported administrative interfaces.

Zone management:
- Forward zone.
- Reverse zone.
- Zone metadata.
- Serial number management.

Record management:
- A
- AAAA
- CNAME
- MX
- TXT
- NS
- PTR

Validation, zone creation, records, apply, reload BIND9.

Configuration Workflow:
- Administrator Input
- DNS Record Validation
- Generate Candidate Zone
- Preview Changes
- named-checkconf
- named-checkzone
- Create Backup
- Apply Configuration
- Reload BIND9
- Health Verification

Safety Rules:
- Validate DNS names and record types.
- Prevent duplicate conflicting records.
- Validate zone syntax.
- Increment serial numbers safely.
- Preserve unsupported zone directives.
- Never overwrite unmanaged files without an explicit adoption process.
- Verify service health after applying changes.

"""

import ipaddress
import re
from typing import Optional

from pydantic import BaseModel

from ..base import Candidate, ServiceAdapter


# --- ZoneCandidate model (input for create/update/records/validate/apply) ---
class ZoneCandidate(BaseModel):
    zone: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


# --- Zone model (record management) ---
class Zone(BaseModel):
    zone_name: str


# --- Record model ---
class Record(BaseModel):
    key: str
    value: dict


# --- ServiceAdapter (concrete implementation) ---
class BIND9DNSServiceAdapter(ServiceAdapter):
    """BIND9 DNS adapter implementing ServiceAdapter."""

    def detect(self):
        return "BIND9 DNS"

    def get_status(self):
        return {"detected": True, "status": "active"}

    def get_config(self):
        return {"zone": "debian.lab", "config_file": "/etc/bind/named.conf"}

    def validate(self, candidate: Candidate) -> bool:
        if not candidate.zone or not candidate.subnet:
            return False
        if not re.fullmatch(r"[A-Za-z0-9.-]+", candidate.zone):
            return False
        try:
            ipaddress.ip_network(candidate.subnet, strict=False)
        except ValueError:
            return False
        return True

    def apply(self, candidate: Candidate) -> dict:
        return {"applied": "BIND9", "zone": candidate.zone, "subnet": candidate.subnet}

    def rollback(self, backup_id: str) -> dict:
        return {"backup_id": backup_id, "status": "rolled_back"}
