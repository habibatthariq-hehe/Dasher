import ipaddress
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator


def _validate_username(value: str) -> str:
    normalized = value.strip().lower()
    if not all(character.isalnum() or character in "._-" for character in normalized):
        raise ValueError("Username may contain only letters, digits, dots, dashes, and underscores")
    return normalized


def _validate_password(value: str) -> str:
    if not any(character.isalpha() for character in value):
        raise ValueError("Password must contain at least one letter")
    if not any(character.isdigit() for character in value):
        raise ValueError("Password must contain at least one digit")
    return value


Username = Annotated[str, Field(min_length=3, max_length=64), AfterValidator(_validate_username)]
Password = Annotated[str, Field(min_length=12, max_length=128), AfterValidator(_validate_password)]


class UserLogin(BaseModel):
    username: Username
    password: Password


class PasswordChange(BaseModel):
    current_password: str
    new_password: Password


class UserOut(BaseModel):
    id: str
    username: str
    role: str
    is_active: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "cookie"
    user: UserOut


class SessionOut(BaseModel):
    id: str
    expires_at: str
    created_at: str | None


class ApiTokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    scopes: list[str] = Field(default_factory=lambda: ["read"])
    days: int = Field(default=30, ge=1, le=365)

    @field_validator("scopes")
    @classmethod
    def scopes_allowed(cls, value: list[str]) -> list[str]:
        allowed = {"read", "write", "admin"}
        if not value or any(scope not in allowed for scope in value):
            raise ValueError("scopes must include read, write or admin")
        return list(dict.fromkeys(value))


class ApiTokenOut(BaseModel):
    id: str
    name: str
    scopes: list[str]
    expires_at: str
    created_at: str | None
    revoked: bool


class ApiTokenCreated(ApiTokenOut):
    token: str


class BindUpdate(BaseModel):
    host: str

    @field_validator("host")
    @classmethod
    def host_is_ip_or_wildcard(cls, value: str) -> str:
        text = value.strip()
        if text in ("0.0.0.0", "::"):
            return text
        try:
            return str(ipaddress.ip_address(text))
        except ValueError as exc:
            raise ValueError(f"invalid listen address: {value!r}") from exc


class FirewallRule(BaseModel):
    direction: Literal["input", "forward", "output"]
    action: Literal["accept", "drop", "reject"]
    protocol: Literal["tcp", "udp", "any"] = "any"
    port: int | None = None
    source: str | None = None

    @field_validator("port")
    @classmethod
    def port_range(cls, value: int | None) -> int | None:
        if value is None:
            return None
        if not (1 <= value <= 65535):
            raise ValueError("port must be 1-65535")
        return value

    @field_validator("source")
    @classmethod
    def source_network(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(ipaddress.ip_network(value, strict=False))
        except ValueError as exc:
            raise ValueError(f"invalid source network: {value!r}") from exc

    @model_validator(mode="after")
    def port_requires_protocol(self):
        if self.protocol != "any" and self.port is None:
            raise ValueError("port is required for tcp/udp rules")
        if self.protocol == "any" and self.port is not None:
            raise ValueError("port must be null for protocol 'any'")
        return self


class FirewallUpdate(BaseModel):
    rules: list[FirewallRule]


class SettingsUpdate(BaseModel):
    key: str = Field(min_length=1)

    @field_validator("key")
    @classmethod
    def key_not_secret(cls, value: str) -> str:
        lowered = value.strip().lower()
        if lowered.startswith("wirerouter."):
            raise ValueError("wirerouter.* settings are managed through the WireRouter settings endpoint")
        if any(part in lowered for part in ("password", "secret", "token", "api_key", "apikey", "private_key")):
            raise ValueError("settings cannot store secrets")
        return value

    value: dict
