import os
from dataclasses import dataclass, field

from .proxy import parse_trusted_proxies


@dataclass(frozen=True)
class Settings:
    db_path: str = os.getenv("DASHER_DB_PATH", "Dasher.db")
    api_prefix: str = "/api/v1"
    session_hours: int = int(os.getenv("DASHER_SESSION_HOURS", "1"))
    token_bytes: int = 32
    cookie_secure: bool = os.getenv("DASHER_COOKIE_SECURE", "false").lower() == "true"
    require_https: bool = os.getenv("DASHER_REQUIRE_HTTPS", "false").lower() == "true"
    trusted_proxies: tuple = field(default_factory=lambda: parse_trusted_proxies(os.getenv("DASHER_TRUSTED_PROXY")))
    login_rate_limit: int = int(os.getenv("DASHER_LOGIN_RATE_LIMIT", "5"))
    login_window_seconds: int = int(os.getenv("DASHER_LOGIN_WINDOW", "900"))
    session_cookie: str = "dasher_session"
    csrf_cookie: str = "dasher_csrf"
    csrf_header: str = "X-CSRF-Token"


settings = Settings()
