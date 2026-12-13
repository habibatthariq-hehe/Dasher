import os
from dataclasses import dataclass, field

from .proxy import parse_trusted_proxies

_TRUE_VALUES = {"true", "1", "yes", "on"}
_FALSE_VALUES = {"false", "0", "no", "off"}


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    value = raw.strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    raise ValueError(f"{name} must be a boolean (true/false), got {raw!r}")


def _int_env(name: str, default: int, *, minimum: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        value = default
    else:
        try:
            value = int(raw)
        except ValueError:
            raise ValueError(f"{name} must be an integer, got {raw!r}") from None
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be at least {minimum}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    db_path: str = os.getenv("DASHER_DB_PATH", "Dasher.db")
    api_prefix: str = "/api/v1"
    session_hours: int = field(default_factory=lambda: _int_env("DASHER_SESSION_HOURS", 1, minimum=1))
    token_bytes: int = 32
    cookie_secure: bool = field(default_factory=lambda: _bool_env("DASHER_COOKIE_SECURE", False))
    require_https: bool = field(default_factory=lambda: _bool_env("DASHER_REQUIRE_HTTPS", False))
    trusted_proxies: tuple = field(default_factory=lambda: parse_trusted_proxies(os.getenv("DASHER_TRUSTED_PROXY")))
    login_rate_limit: int = field(default_factory=lambda: _int_env("DASHER_LOGIN_RATE_LIMIT", 5, minimum=1))
    login_window_seconds: int = field(default_factory=lambda: _int_env("DASHER_LOGIN_WINDOW", 900, minimum=1))
    session_cookie: str = "dasher_session"
    csrf_cookie: str = "dasher_csrf"
    csrf_header: str = "X-CSRF-Token"
    bind_host: str = os.getenv("DASHER_BIND_HOST", "0.0.0.0")
    bind_port: int = field(default_factory=lambda: _int_env("DASHER_BIND_PORT", 8000, minimum=1))

    def __post_init__(self) -> None:
        if not 1 <= self.bind_port <= 65535:
            raise ValueError("bind_port must be between 1 and 65535")
        if self.session_hours < 1:
            raise ValueError("session_hours must be at least 1")
        if self.login_rate_limit < 1:
            raise ValueError("login_rate_limit must be at least 1")
        if self.login_window_seconds < 1:
            raise ValueError("login_window_seconds must be at least 1")


settings = Settings()
