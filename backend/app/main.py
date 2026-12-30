import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import settings
from app.core.database import engine
from app.realtime.discord_gateway import gateway as discord_gateway
from app.realtime.gateway import router as ws_router
from app.realtime.hub import hub
from app.services.integrations import IntegrationError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    await hub.start(settings.redis_url, required=settings.is_production)
    discord_gateway.start()
    yield
    await discord_gateway.stop()
    await hub.stop()
    await engine.dispose()


app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


MAX_BODY = 26 * 1024 * 1024  # up to 25 MB of files plus the form around them

# Avatars and Markdown images come from anywhere on https; everything else is our own.
_CSP = (
    "default-src 'self'; img-src 'self' https: data: blob:; style-src 'self' 'unsafe-inline'; "
    "connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    # Turn away oversized bodies before anything reads them.
    size = request.headers.get("content-length", "0")
    if "chunked" in request.headers.get("transfer-encoding", "") or not size.isdecimal():
        return JSONResponse({"detail": "Content-Length required"}, status_code=411)
    if int(size) > MAX_BODY:
        return JSONResponse({"detail": "That is too large to upload"}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.is_production:  # the dev-only /docs page loads scripts from a CDN
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.exception_handler(IntegrationError)
async def _integration_error(_: Request, exc: IntegrationError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)


app.include_router(api_router)
app.include_router(ws_router)


# Serve the built web app from the same origin as the API (one URL, no CORS).
_static = Path(settings.static_dir).resolve()
if (_static / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path.startswith(("api/", "ws")):
            raise HTTPException(404)
        file = (_static / path).resolve()
        if path and file.is_file() and file.is_relative_to(_static):
            return FileResponse(file)
        return FileResponse(_static / "index.html")  # client-side routing
