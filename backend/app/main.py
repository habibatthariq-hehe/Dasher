import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from .api.v1.router import router as v1_router
from .core.config import settings
from .core.database import init_database
from .core.proxy import effective_scheme
from .services import monitoring

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_LOOPBACK_BINDS = {"127.0.0.1", "::1", "localhost"}
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .services.server_health import PingWorker

    bind_host = settings.bind_host.strip()
    if bind_host not in _LOOPBACK_BINDS and not settings.require_https:
        logger.warning(
            "Backend binds %s without HTTPS enforcement; restrict the bind "
            "address or put the backend behind an HTTPS proxy for LAN exposure",
            bind_host,
        )
    init_database()
    worker = PingWorker()
    worker.start()
    try:
        yield
    finally:
        worker.stop()


_enable_docs = os.getenv("DASHER_ENABLE_DOCS", "false").strip().lower() in {"true", "1", "yes", "on"}
app = FastAPI(
    title="Dasher Manager",
    lifespan=lifespan,
    docs_url="/docs" if _enable_docs else None,
    redoc_url="/redoc" if _enable_docs else None,
    openapi_url="/openapi.json" if _enable_docs else None,
)
app.include_router(v1_router, prefix=settings.api_prefix)


@app.middleware("http")
async def security_middleware(request, call_next):
    peer = request.client.host if request.client else None
    scheme = effective_scheme(request.headers, peer, settings.trusted_proxies, request.url.scheme)
    if settings.require_https and scheme != "https":
        return JSONResponse(status_code=403, content={"detail": "HTTPS required"})

    uses_cookie = bool(request.cookies.get(settings.session_cookie))
    if request.method in MUTATING_METHODS and uses_cookie:
        csrf_cookie = request.cookies.get(settings.csrf_cookie)
        csrf_header = request.headers.get(settings.csrf_header)
        # Compare bytes: compare_digest raises TypeError on non-ASCII str,
        # and both values are attacker-controlled.
        if (
            not csrf_cookie
            or not csrf_header
            or not secrets.compare_digest(csrf_cookie.encode(), csrf_header.encode())
        ):
            return JSONResponse(status_code=403, content={"detail": "CSRF token missing or invalid"})

    return await call_next(request)


@app.get("/health")
async def health():
    return {"status": "ok"}


def _metrics_gate(request: Request) -> JSONResponse | None:
    """Return an error response if metrics must not be served, else None."""
    expected = os.getenv("DASHER_METRICS_TOKEN")
    if expected is not None and expected == "":
        return JSONResponse(status_code=503, content={"detail": "Metrics token is configured but empty"})
    raw_enable = os.getenv("DASHER_ENABLE_METRICS")
    enabled: bool | None = None
    if raw_enable is not None:
        value = raw_enable.strip().lower()
        if value in {"true", "1", "yes", "on"}:
            enabled = True
        elif value in {"false", "0", "no", "off"}:
            enabled = False
        else:
            return JSONResponse(status_code=503, content={"detail": "DASHER_ENABLE_METRICS is invalid"})
    if enabled is False:
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    if expected:
        supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not secrets.compare_digest(supplied.encode(), expected.encode()):
            return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
        return None
    if enabled is True:
        return None
    bind_host = settings.bind_host.strip()
    if bind_host in _LOOPBACK_BINDS:
        return None
    return JSONResponse(status_code=404, content={"detail": "Not found"})


@app.get("/metrics")
async def metrics(request: Request):
    gate = _metrics_gate(request)
    if gate is not None:
        return gate
    cpu = await monitoring.get_cpu()
    memory = monitoring.get_memory()
    disk = monitoring.get_disk()
    values = {
        "dasher_cpu_percent": cpu["cpu_percent"],
        "dasher_load_1m": cpu["load_average"]["1m"],
        "dasher_load_5m": cpu["load_average"]["5m"],
        "dasher_load_15m": cpu["load_average"]["15m"],
        "dasher_memory_total_bytes": memory["total_bytes"],
        "dasher_memory_used_bytes": memory["used_bytes"],
        "dasher_memory_available_bytes": memory["available_bytes"],
        "dasher_swap_total_bytes": memory["swap_total_bytes"],
        "dasher_disk_total_bytes": disk["total_bytes"],
        "dasher_disk_used_bytes": disk["used_bytes"],
        "dasher_disk_free_bytes": disk["free_bytes"],
        "dasher_disk_used_percent": disk["used_percent"],
    }
    lines = ["# HELP dasher metrics exposed by Dasher Manager", "# TYPE dasher_cpu_percent gauge"]
    lines.extend(f"{name} {value}" for name, value in values.items())
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")


def _frontend_dir() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    candidates = [os.getenv("DASHER_FRONTEND_DIR"), root / "frontend" / "dist", root / "frontend"]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if (path / "index.html").is_file():
            return path
    return None


@app.get("/{full_path:path}")
async def frontend(full_path: str):
    if full_path.split("/", 1)[0] in ("api", "health", "metrics"):
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    directory = _frontend_dir()
    if directory is None:
        return JSONResponse(status_code=404, content={"detail": "Frontend assets are not installed"})
    base = directory.resolve()
    requested = (base / full_path).resolve()
    if base in requested.parents and requested.is_file():
        return FileResponse(requested)
    return FileResponse(base / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=settings.bind_host,
        port=settings.bind_port,
    )
