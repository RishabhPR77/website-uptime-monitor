import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from . import api, auth, monitors
from .config import configure_logging, settings
from .db import engine
from .worker import run_worker


class LimitRequestBody:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if (
            scope["type"] != "http"
            or not scope["path"].startswith("/api/")
            or scope["method"]
            not in {
                "POST",
                "PUT",
            }
        ):
            await self.app(scope, receive, send)
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > 65536:
                response = JSONResponse({"detail": "Request body exceeds 64 KiB"}, status_code=413)
                await response(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body"):
                break

        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


@asynccontextmanager
async def lifespan(_):
    configure_logging()
    _ = settings.cipher
    if not settings.embedded_worker:
        yield
        return
    stop = asyncio.Event()
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(run_worker(stop))
        try:
            yield
        finally:
            stop.set()


app = FastAPI(
    title="UptimeGuard REST API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
if settings.secure:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.hosts)
app.add_middleware(LimitRequestBody)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)


@app.middleware("http")
async def response_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self' " + " ".join(settings.origins) + "; "
            "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        )
    if settings.secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_, exc):
    errors = [
        {"field": ".".join(str(part) for part in item["loc"][:2]), "message": item["msg"]}
        for item in exc.errors()
    ]
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/api/health")
def live():
    return {"status": "ok"}


@app.get("/api/ready")
def ready():
    try:
        with engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    except SQLAlchemyError:
        raise HTTPException(503, "Database or migrations unavailable") from None
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    if head != revision:
        raise HTTPException(503, "Database migrations are required")
    return {"status": "ready"}


for router in (auth.router, monitors.router, api.router):
    app.include_router(router, prefix="/api")


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "API route not found")
    root = Path(settings.frontend_dist).resolve()
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(root):
        raise HTTPException(404)
    if candidate.is_file():
        return FileResponse(candidate)
    if path.startswith("assets/") or not (root / "index.html").is_file():
        raise HTTPException(404, "Frontend build is unavailable")
    return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
