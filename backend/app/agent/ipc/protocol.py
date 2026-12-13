import json
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator


class AgentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


ALLOWED_OPERATIONS = frozenset({
    "system.ping",
    "system.bind.set",
    "system.firewall.list",
    "system.firewall.set",
    "system.status",
    "config.list",
    "config.stage",
    "config.validate",
    "config.apply",
    "config.apply.staged",
    "config.apply.plan",
    "config.rollback",
    "operations.list",
    "operations.get",
    "dhcp.kea.detect",
    "dhcp.kea.status",
    "dhcp.kea.config",
    "dhcp.kea.subnets",
    "dhcp.kea.calculate",
    "dhcp.kea.validate",
    "dhcp.kea.subnet.preview",
    "dhcp.kea.subnet.create",
    "dhcp.kea.subnet.update",
    "dhcp.kea.subnet.delete",
    "dhcp.kea.reservation.add",
    "dhcp.kea.leases",
    "dhcp.kea6.detect",
    "dhcp.kea6.status",
    "dhcp.conflicts",
    "dhcp.isc.detect",
    "dhcp.isc.status",
    "dhcp.isc.config",
    "dhcp.isc.subnets",
    "dhcp.isc.calculate",
    "dhcp.isc.validate",
    "dhcp.isc.subnet.preview",
    "dhcp.isc.subnet.delete",
    "dns.bind9.detect",
    "dns.bind9.status",
    "dns.bind9.checkconf",
    "dns.bind9.zones",
    "dns.bind9.zone",
    "dns.bind9.calculate",
    "dns.bind9.zone.preview",
    "dns.bind9.zone.apply",
    "dns.bind9.adoption.token",
    "dns.bind9.zone.delete",
    "dns.bind9.zone.rename",
    "dns.bind9.forwarders.set",
    "systemd.status",
    "systemd.restart",
    "wirerouter.snapshot",
    "wirerouter.interface.create",
    "wirerouter.interface.update",
    "wirerouter.interface.delete",
    "wirerouter.interface.start",
    "wirerouter.interface.stop",
    "wirerouter.peer.create",
    "wirerouter.peer.update",
    "wirerouter.peer.delete",
    "wirerouter.client_profile.create",
    "wirerouter.rollback.list",
    "wirerouter.rollback.apply",
})


class AgentRequest(BaseModel):
    operation: str
    request_id: str = Field(min_length=1, max_length=128)
    parameters: dict[str, object] = Field(default_factory=dict)

    @field_validator("operation")
    @classmethod
    def operation_allowed(cls, value: str) -> str:
        if value not in ALLOWED_OPERATIONS:
            raise ValueError(f"operation '{value}' is not allowed")
        return value


class AgentResponse(BaseModel):
    request_id: str
    status: Literal["ok", "error"]
    result: dict[str, object] | None = None
    error: str | None = None
    code: str | None = None


def parse_request(raw: bytes, max_bytes: int) -> AgentRequest:
    if len(raw) > max_bytes:
        raise ValueError("request exceeds size limit")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("invalid JSON request") from exc
    try:
        return AgentRequest.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc
