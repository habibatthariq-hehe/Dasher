"""Pydantic schemas for WireRouter WireGuard-native CRUD. No private/preshared key outputs."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..agent.operations.wirerouter_crud import (
    validate_address,
    validate_allowed_ips,
    validate_cidr,  # noqa: F401
    validate_endpoint,
    validate_interface_name,
    validate_keepalive,
    validate_key,
    validate_mtu,
    validate_optional_key,
    validate_port,
)


class WireRouterInterfaceCreate(BaseModel):
    name: str
    listen_port: int = 51820
    address: str | None = None
    mtu: int | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return validate_interface_name(v)

    @field_validator("listen_port")
    @classmethod
    def _port(cls, v: int) -> int:
        return validate_port(v)

    @field_validator("address")
    @classmethod
    def _address(cls, v: str | None) -> str | None:
        return None if v is None else validate_address(v, "address")

    @field_validator("mtu")
    @classmethod
    def _mtu(cls, v: int | None) -> int | None:
        return validate_mtu(v)


class WireRouterInterfaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    listen_port: int | None = None
    address: str | None = None
    mtu: int | None = None

    @field_validator("listen_port")
    @classmethod
    def _port(cls, v: int | None) -> int | None:
        return None if v is None else validate_port(v)

    @field_validator("address")
    @classmethod
    def _address(cls, v: str | None) -> str | None:
        return None if v is None else validate_address(v, "address")

    @field_validator("mtu")
    @classmethod
    def _mtu(cls, v: int | None) -> int | None:
        return validate_mtu(v)


class WireRouterPeerCreate(BaseModel):
    public_key: str
    preshared_key: str | None = None
    endpoint: str | None = None
    allowed_ips: list[str] = Field(default_factory=list)
    persistent_keepalive: int | None = None
    name: str | None = None
    interface_id: str | None = None

    @field_validator("public_key")
    @classmethod
    def _pub(cls, v: str) -> str:
        return validate_key(v, "public_key")

    @field_validator("preshared_key")
    @classmethod
    def _psk(cls, v: str | None) -> str | None:
        return validate_optional_key(v, "preshared_key")

    @field_validator("endpoint")
    @classmethod
    def _endpoint(cls, v: str | None) -> str | None:
        return validate_endpoint(v)

    @field_validator("allowed_ips")
    @classmethod
    def _allowed(cls, v: list[str]) -> list[str]:
        return validate_allowed_ips(v)

    @field_validator("persistent_keepalive")
    @classmethod
    def _ka(cls, v: int | None) -> int | None:
        return validate_keepalive(v)

    @field_validator("interface_id")
    @classmethod
    def _iface(cls, v: str | None) -> str | None:
        return None if v is None else validate_interface_name(v)


class WireRouterPeerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preshared_key: str | None = None
    endpoint: str | None = None
    allowed_ips: list[str] | None = None
    persistent_keepalive: int | None = None
    name: str | None = None

    @field_validator("preshared_key")
    @classmethod
    def _psk(cls, v: str | None) -> str | None:
        return validate_optional_key(v, "preshared_key")

    @field_validator("endpoint")
    @classmethod
    def _endpoint(cls, v: str | None) -> str | None:
        return validate_endpoint(v)

    @field_validator("allowed_ips")
    @classmethod
    def _allowed(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else validate_allowed_ips(v)

    @field_validator("persistent_keepalive")
    @classmethod
    def _ka(cls, v: int | None) -> int | None:
        return validate_keepalive(v)
