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

Backend Detection
-----------------
The adapter detects installed Kea components.

Subnet Management
----------------
- Create subnet.
- Update subnet.
- Delete subnet.

Address Pool Management
-----------------------
- Create pool.
- Update pool.
- Delete pool.

Host Reservations
-----------------
- Create reservation.
- Update reservation.
- Delete reservation.

Lease Visibility
----------------
- Create lease.
- Update lease.
- Delete lease.

Configuration Validation
-----------------------
- Validate candidate configuration.

Configuration Backup & Rollback
---------------------------------
- Backup configuration.
- Apply configuration.
- Reload or restart service when necessary.

MVP features list from TECHNICAL_DESIGN.md §5.1:
  DHCP Manager
    +-- Backend Detection
    +-- Subnet management.
    +-- Address pools.
    +-- Router option.
    +-- DNS server option.
    +-- Domain name option.
    +-- Lease visibility.
    +-- Host reservations.
    +-- Validation.
    +-- Backup.
    +-- Application.

"""

from abc import ABC, abstractmethod
from typing import Optional
from pydantic import BaseModel

from .base import ServiceAdapter

# --- Candidate models (plain dicts for flexibility) ---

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
    """Generic candidate for adapters."""
    backend: str
    candidate_id: str
    subnet: str
    pool: Optional[str] = None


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
