from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field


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
    token_type: str = "bearer"
    user: UserOut


class SessionOut(BaseModel):
    id: str
    expires_at: str
    created_at: str | None


class SettingsUpdate(BaseModel):
    key: str = Field(min_length=1)
    value: dict
