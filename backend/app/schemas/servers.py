import ipaddress
import re

from pydantic import BaseModel, field_validator

NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _validate_host(value: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError("host is required")
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        pass
    labels = text.rstrip(".").split(".")
    if len(text) > 253 or not all(re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label) for label in labels):
        raise ValueError("host must be an IP address or a valid DNS name")
    return text


class ServerCreate(BaseModel):
    name: str
    host: str
    ssh_user: str = "dasher"
    ssh_port: int = 22
    agent_socket: str = "/run/dasher-manager/agent.sock"
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def name_valid(cls, value: str) -> str:
        if not NAME_PATTERN.fullmatch(value.strip()):
            raise ValueError("name may use letters, digits, dot, underscore and hyphen (max 64)")
        return value.strip()

    @field_validator("host")
    @classmethod
    def host_valid(cls, value: str) -> str:
        return _validate_host(value)

    @field_validator("ssh_user")
    @classmethod
    def user_valid(cls, value: str) -> str:
        text = value.strip()
        if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", text):
            raise ValueError("ssh_user must be a valid Unix user name")
        return text

    @field_validator("ssh_port")
    @classmethod
    def port_valid(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("ssh_port must be between 1 and 65535")
        return value

    @field_validator("agent_socket")
    @classmethod
    def socket_valid(cls, value: str) -> str:
        text = value.strip()
        if not text.startswith("/") or ".." in text.split("/"):
            raise ValueError("agent_socket must be an absolute path")
        if any(char.isspace() or ord(char) < 32 for char in text):
            raise ValueError("agent_socket must not contain whitespace or control characters")
        return text


class ServerUpdate(BaseModel):
    name: str | None = None
    host: str | None = None
    ssh_user: str | None = None
    ssh_port: int | None = None
    agent_socket: str | None = None
    enabled: bool | None = None

    # Same validation as ServerCreate: an update must not bypass it.
    @field_validator("name")
    @classmethod
    def name_valid(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not NAME_PATTERN.fullmatch(value.strip()):
            raise ValueError("name may use letters, digits, dot, underscore and hyphen (max 64)")
        return value.strip()

    @field_validator("host")
    @classmethod
    def host_valid(cls, value: str | None) -> str | None:
        return _validate_host(value) if value is not None else value

    @field_validator("ssh_user")
    @classmethod
    def user_valid(cls, value: str | None) -> str | None:
        if value is None:
            return value
        text = value.strip()
        if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", text):
            raise ValueError("ssh_user must be a valid Unix user name")
        return text

    @field_validator("ssh_port")
    @classmethod
    def port_valid(cls, value: int | None) -> int | None:
        if value is not None and not 1 <= value <= 65535:
            raise ValueError("ssh_port must be between 1 and 65535")
        return value

    @field_validator("agent_socket")
    @classmethod
    def socket_valid(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return ServerCreate.socket_valid(value)


class HostKeyConfirm(BaseModel):
    fingerprint: str
