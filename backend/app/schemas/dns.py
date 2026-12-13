from pydantic import BaseModel, Field, field_validator

from ..agent.operations.bind9_zone import SUPPORTED_TYPES, valid_dns_name


def _validate_zone_name(value: str) -> str:
    cleaned = value.strip()
    if cleaned.endswith(".") and not cleaned.endswith(".."):
        cleaned = cleaned[:-1]
    if cleaned in ("@", "*") or "*" in cleaned or not valid_dns_name(cleaned):
        raise ValueError("invalid zone name")
    return cleaned


def _validate_record_type(value: str) -> str:
    cleaned = value.strip().upper()
    if cleaned not in SUPPORTED_TYPES:
        raise ValueError(f"unsupported record type: {cleaned}")
    return cleaned


def _validate_record_name(value: str) -> str:
    cleaned = value.strip()
    if not valid_dns_name(cleaned):
        raise ValueError("invalid DNS name")
    return cleaned


def _validate_record_value(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("record value must not be empty")
    if "\n" in cleaned or "\r" in cleaned:
        raise ValueError("record value must be a single line")
    return cleaned


class ZoneCreate(BaseModel):
    zone_name: str

    _zone = field_validator("zone_name", mode="after")(_validate_zone_name)


class ZoneUpdate(BaseModel):
    zone_name: str

    _zone = field_validator("zone_name", mode="after")(_validate_zone_name)


class RecordCreate(BaseModel):
    name: str
    record_type: str = "A"
    value: str = Field(min_length=1)
    ttl: int = Field(default=3600, ge=0, le=2147483647)

    _name = field_validator("name", mode="after")(_validate_record_name)
    _type = field_validator("record_type", mode="after")(_validate_record_type)
    _value = field_validator("value", mode="after")(_validate_record_value)


class RecordUpdate(BaseModel):
    name: str
    record_type: str = "A"
    value: str = Field(min_length=1)
    ttl: int = Field(default=3600, ge=0, le=2147483647)
    old_value: str = ""

    _name = field_validator("name", mode="after")(_validate_record_name)
    _type = field_validator("record_type", mode="after")(_validate_record_type)
    _value = field_validator("value", mode="after")(_validate_record_value)


class ZoneApply(BaseModel):
    zone: str
    candidate_id: str = Field(min_length=1)
    dry_run: bool = False

    _zone = field_validator("zone", mode="after")(_validate_zone_name)


class Candidate(BaseModel):
    candidate_id: str = ""
    zone: str = ""

    @field_validator("zone", mode="after")
    @classmethod
    def _candidate_zone(cls, value: str) -> str:
        if not value:
            return value
        return _validate_zone_name(value)
