"""Management and runtime HTTP entry points."""
import asyncio
from contextlib import asynccontextmanager, suppress
import os
from pathlib import Path
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .contracts import Fault
from .management import management_router
from .inference import runtime_router
from .mcp_gateway import mcp_router
from .runtime import Runtime
from .settings import check_production, installation, positive_env
from .boundary import ValidatedRequests, access_record
from .correlation import correlation_id, request_id
from .store import Store
from .telemetry import Telemetry, audit_failure, emit, span

WEB = Path(__file__).resolve().parents[2] / "web/dist"


def failure(code, status, trace=None):
    return JSONResponse({"error":{"code":code}, "trace_id":trace or uuid4().hex},
                        status_code=status, headers={"Cache-Control":"no-store"})


def create_app(dsn: str | Path | None = None, mode: str | None = None) -> FastAPI:
    mode = mode or os.getenv("RB_MODE", "all")
    if mode not in ("all","admin","runtime"):
        raise ValueError("Unexpected RB_MODE")
    tenant, production = installation(mode)
    database = str(dsn or os.getenv("RB_DATABASE", "railbind.db"))
    if production and not database.startswith(("postgres://","postgresql://")):
        raise ValueError("Production requires a tenant-specific PostgreSQL database")
    hosts = os.getenv("RB_HOSTS", "localhost,127.0.0.1,testserver").split(",")
    external = os.getenv("RB_PUBLIC_ORIGIN", "").rstrip("/")
    if production:
        check_production(mode, database, hosts, external)
    store = Store(database, tenant, production, initialize=not production)
    telemetry = store.telemetry = Telemetry(store, mode)
    runtime = Runtime(store, cache=mode=="runtime")
    days = positive_env("RB_RETENTION_DAYS", 30, 3650)
    slots = asyncio.Semaphore(positive_env("RB_CONCURRENCY", 32, 500))

    async def cleanup():
        while True:
            try:
                removed = await run_in_threadpool(store.expire, int((time.time()-days*86400)*1000))
                app.state.retention_ok = True
            except Exception:
                removed = 0
                app.state.retention_ok = False
                emit({"event": "retention_failure", "mode": mode}, "ERROR")
            if removed >= 1000:
                await asyncio.sleep(.1)
                continue
            await asyncio.sleep(3600 if app.state.retention_ok else 5)

    async def sample_journal():
        while True:
            await run_in_threadpool(telemetry.sample_journal)
            await asyncio.sleep(30)

    @asynccontextmanager
    async def lifespan(_):
        telemetry.start()
        tasks = []
        if mode != "runtime":
            tasks.append(asyncio.create_task(cleanup()))
            if telemetry.enabled:
                tasks.append(asyncio.create_task(sample_journal()))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            await run_in_threadpool(telemetry.close)
            await run_in_threadpool(store.close)

    app = FastAPI(title="RailBind",version="0.10.0",docs_url=None,redoc_url=None,lifespan=lifespan)
    app.state.store = store
    app.state.retention_ok = True
    app.state.runtime = runtime
    app.add_middleware(ValidatedRequests, origin=external, failure=failure)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        expensive = request.url.path.startswith(("/api/","/v1/"))
        if expensive and slots.locked():
            if telemetry.enabled:
                telemetry.overload.inc()
            return failure("OVERLOADED",429)
        try:
            if expensive:
                async with slots, asyncio.timeout(120):
                    response = await call_next(request)
            else:
                response = await call_next(request)
        except TimeoutError:
            response = failure("DEADLINE",503)
        except Exception:
            if not production:
                raise
            if request.url.path in ("/api/action", "/api/drafts", "/api/drafts/discard"):
                audit_failure(store, {"request_id": request_id.get()}, "management")
            response = failure("SERVICE_UNAVAILABLE", 503)
        response.headers["Cache-Control"] = ("public, max-age=31536000, immutable"
            if request.url.path.startswith("/assets/") and response.status_code == 200 else "no-store")
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    @app.middleware("http")
    async def correlate(request: Request, call_next):
        with span("railbind.http"):
            return await serve(request, call_next)

    async def serve(request: Request, call_next):
        ids = request.headers.getlist("x-request-id")
        trace = correlation_id(ids[0] if len(ids) == 1 else None)
        context = request_id.set(trace)
        status = 500
        started = time.perf_counter()
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = trace
            if store.site:
                response.headers["X-RailBind-Site"] = store.site.name
            return response
        finally:
            telemetry.response(request.scope, status, started)
            request_id.reset(context)
            if production:
                access_record(request.scope, trace, status, started, mode, store.site)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        return failure("INVALID_REQUEST",422)

    @app.exception_handler(Fault)
    async def fault(request, exc):
        if (production and exc.code in {"DATABASE_UNAVAILABLE", "DATABASE_NOT_READY"}
                and request.url.path in ("/api/action", "/api/drafts", "/api/drafts/discard")):
            audit_failure(store, {"request_id": request_id.get()}, "management")
        response = failure(exc.code, exc.status, exc.trace)
        if exc.trace:
            response.headers["X-Trace-Id"] = exc.trace
        return response

    @app.get("/live")
    async def live():
        return {"status":"ok"}

    @app.get("/health")
    def health():
        details = {}
        if store.site:
            (rev, routes), digest = runtime.fresh()
            details = {"site": store.site.name, "catalog_sha256": digest, "version": app.version}
        else:
            if production:
                store.check_schema()
            rev, routes = runtime.snapshot()
        if telemetry.enabled:
            telemetry.revision.set(rev)
        if not app.state.retention_ok:
            raise Fault("RETENTION_FAILURE",503)
        if mode=="runtime" and production and not routes:
            raise Fault("NO_ACTIVE_ROUTES",503)
        return {"status":"ok","revision":rev,"mode":mode, **details}

    if mode != "admin":
        app.include_router(runtime_router(runtime, store))
        app.include_router(mcp_router(runtime, store))

    if mode != "runtime":
        app.include_router(management_router(store, days, mode))
        app.mount("/assets", StaticFiles(directory=WEB / "assets", check_dir=False), name="assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(WEB / "index.html")

    return app
