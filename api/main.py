"""The finances API.

Behind the web container's nginx, which serves the app at /finances/ and
proxies /finances/_api/ here with the prefix stripped, so routes are at the
root: /budget, /transactions, /auth/login.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import config
from routers import (
    ai_admin,
    auth,
    backup,
    balance_sheet,
    budget,
    categories,
    fifty_thirty_twenty,
    income,
    investments,
    money_schedule,
    money_transfers,
    net_worth,
    notifications,
    rent,
    reports,
    retirement,
    rules,
    settings,
    spending,
    simplefin_admin,
    transactions,
    updates_admin,
)
from scripts import db
from security import logscrub
from security.deps import PUBLIC

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("finances")
# Keys are never logged on purpose; this catches the accidental cases.
logscrub.install()

# State-changing requests must carry this header. A cross-site form cannot set
# it, and a cross-site fetch() that does triggers a CORS preflight, which only
# configured origins pass. SameSite=Lax cookies are the first layer.
CSRF_HEADER = "x-requested-with"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    from migrations import migrate

    conn = db.connect(retries=30)
    try:
        ran = migrate(conn)
        if ran:
            log.info("migrations applied: %s", ", ".join(ran))
        # An admin's time zone and sync time, before any job is placed.
        from routers.settings import apply_schedule_settings

        with conn.cursor() as cur:
            apply_schedule_settings(cur)
        conn.rollback()
    finally:
        conn.close()
    if config.settings.demo:
        import demo

        log.warning("DEMO MODE: generated household, no outbound AI, nightly reset")
        demo.reset()
    if config.settings.scheduler_enabled:
        from scheduler import start_scheduler

        start_scheduler()
    else:
        log.info("scheduler: disabled by SCHEDULER_ENABLED=false")
    yield
    if config.settings.scheduler_enabled:
        from scheduler import stop_scheduler

        stop_scheduler()
    db.reset_pool()


app = FastAPI(
    title="Finances API",
    version=config.settings.version,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

if config.settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def csrf_and_headers(request: Request, call_next):
    if request.method not in SAFE_METHODS and not request.headers.get(CSRF_HEADER):
        return JSONResponse(status_code=403, content={"detail": "Missing X-Requested-With header"})
    started = time.monotonic()
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-store")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    elapsed = int((time.monotonic() - started) * 1000)
    if request.url.path != "/health":
        log.info("%s %s %s %dms", request.method, request.url.path, response.status_code, elapsed)
    return response


ROUTER_MODULES = (
    auth, ai_admin, backup, balance_sheet, budget, categories, fifty_thirty_twenty, income, investments,
    money_schedule, money_transfers, net_worth, notifications, rent, reports, retirement, rules, settings, spending, simplefin_admin, transactions,
    updates_admin,
)
for module in ROUTER_MODULES:
    app.include_router(module.router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # Field names and messages only; never echo the submitted values back.
    errors = [{"loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/health", dependencies=[PUBLIC])
def health():
    try:
        with db.pooled() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
        return {"status": "ok"}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "database unavailable"})
