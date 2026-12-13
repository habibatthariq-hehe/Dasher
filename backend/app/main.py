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


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .services.server_health import PingWorker

    init_database()
    worker = PingWorker()
    worker.start()
    try:
        yield
    finally:
        worker.stop()


_enable_docs = os.getenv("DASHER_ENABLE_DOCS", "true").lower() == "true"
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
    has_bearer = request.headers.get("authorization", "").lower().startswith("bearer ")
    if request.method in MUTATING_METHODS and uses_cookie and not has_bearer:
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


@app.get("/metrics")
async def metrics(request: Request):
    if os.getenv("DASHER_ENABLE_METRICS", "true").lower() != "true":
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    # optional token gate for LAN/VPN; no fabricated auth
    expected = os.getenv("DASHER_METRICS_TOKEN")
    supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if expected and not secrets.compare_digest(supplied.encode(), expected.encode()):
        return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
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
        host=os.getenv("DASHER_BIND_HOST", "0.0.0.0"),
        port=int(os.getenv("DASHER_BIND_PORT", "8000")),
    )
