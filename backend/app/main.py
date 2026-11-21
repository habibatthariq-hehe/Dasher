import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from .api.v1.router import router as v1_router
from .core.config import settings
from .core.database import init_database

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield


app = FastAPI(title="Dasher Manager", lifespan=lifespan)
app.include_router(v1_router, prefix=settings.api_prefix)


@app.middleware("http")
async def security_middleware(request, call_next):
    forwarded = request.headers.get("x-forwarded-proto", "").lower()
    if settings.require_https and request.url.scheme != "https" and forwarded != "https":
        return JSONResponse(status_code=403, content={"detail": "HTTPS required"})

    uses_cookie = bool(request.cookies.get(settings.session_cookie))
    has_bearer = request.headers.get("authorization", "").lower().startswith("bearer ")
    if request.method in MUTATING_METHODS and uses_cookie and not has_bearer:
        csrf_cookie = request.cookies.get(settings.csrf_cookie)
        csrf_header = request.headers.get(settings.csrf_header)
        if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
            return JSONResponse(status_code=403, content={"detail": "CSRF token missing or invalid"})

    return await call_next(request)


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
