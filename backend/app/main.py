"""CleanOps FastAPI entrypoint — modular routers, production docs gated."""
from __future__ import annotations
import logging
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request

from app.config import ENV, CORS_ORIGINS, ALLOWED_HOSTS, OWNER_ADMIN_EMAIL, OWNER_ADMIN_PASSWORD
from app.db import client, db, ensure_indexes
from app.routers import (
    core,
    billing_ext,
    schedule,
    portal,
    quality,
    payroll_time,
    recurring,
    today,
    insights,
    sms_threads,
    offline,
    trust,
    reports,
    org,
    shifts,
    extras,
    shoutouts,
    downloads,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cleanops")

docs_url = None if ENV == "production" else "/docs"
redoc_url = None if ENV == "production" else "/redoc"
openapi_url = None if ENV == "production" else "/openapi.json"

app = FastAPI(
    title="CleanOps API",
    version="1.2.1",
    docs_url=docs_url,
    redoc_url=redoc_url,
    openapi_url=openapi_url,
)

# CORS: production never uses "*". Empty allowlist = credentials-safe empty list.
if ENV == "production":
    _origins = CORS_ORIGINS  # may be empty → browsers get no ACAO wildcard
else:
    _origins = CORS_ORIGINS or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

if ALLOWED_HOSTS:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

app.add_middleware(GZipMiddleware, minimum_size=1024)

MAX_BODY_BYTES = 25 * 1024 * 1024  # photos/docs are base64 JSON; reject anything larger early


@app.middleware("http")
async def security_headers(request: Request, call_next):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_BODY_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Request too large"})
    response = await call_next(request)
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "no-referrer")
    h.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
    if ENV == "production":
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith("/api/auth"):
        h["Cache-Control"] = "no-store"
    return response

# Core legacy routes + new feature routers under /api
app.include_router(core.api_router, prefix="/api")
app.include_router(billing_ext.router, prefix="/api")
app.include_router(schedule.router, prefix="/api")
app.include_router(portal.router, prefix="/api")
app.include_router(quality.router, prefix="/api")
app.include_router(payroll_time.router, prefix="/api")
app.include_router(recurring.router, prefix="/api")
app.include_router(today.router, prefix="/api")
app.include_router(insights.router, prefix="/api")
app.include_router(sms_threads.router, prefix="/api")
app.include_router(offline.router, prefix="/api")
app.include_router(trust.router, prefix="/api")
app.include_router(reports.router, prefix="/api")
app.include_router(org.router, prefix="/api")
app.include_router(shifts.router, prefix="/api")
app.include_router(extras.router, prefix="/api")
app.include_router(shoutouts.router, prefix="/api")
app.include_router(downloads.router, prefix="/api")
from app.routers import platform, locale as locale_router
app.include_router(platform.router, prefix="/api")
app.include_router(locale_router.router, prefix="/api")


async def ensure_company_links():
    """Idempotent: admins of the same company share one company_id (Aesthetic Abodes: owner + hello@).
    Only sets company_id; never touches passwords or access rules."""
    owner = await db.users.find_one({"is_platform_owner": True}, {"user_id": 1})
    if not owner:
        return
    await db.users.update_one(
        {"user_id": owner["user_id"], "company_id": {"$exists": False}},
        {"$set": {"company_id": owner["user_id"]}},
    )
    await db.users.update_many(
        {"company_name": "Aesthetic Abodes", "role": "admin", "company_id": {"$exists": False}},
        {"$set": {"company_id": owner["user_id"]}},
    )
    async for u in db.users.find({"company_id": {"$exists": False}, "employer_id": {"$in": [None, ""]}}, {"user_id": 1}):
        await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"company_id": u["user_id"]}})
    # Existing companies default to Canada / America/Regina (currency CAD follows from country).
    await db.users.update_many(
        {"country": {"$exists": False}},
        {"$set": {"country": "CA", "timezone": "America/Regina"}},
    )


@app.on_event("startup")
async def startup():
    await ensure_indexes()
    try:
        from app.services.bootstrap import ensure_owner_admin
        result = await ensure_owner_admin(db, OWNER_ADMIN_EMAIL, OWNER_ADMIN_PASSWORD)
        if result:
            logger.info("Owner admin bootstrap result: %s", result)
    except Exception as e:  # never block startup on bootstrap
        logger.error("Owner admin bootstrap failed: %s", type(e).__name__)
    try:
        await ensure_company_links()
    except Exception as e:
        logger.error("Company link setup failed: %s", type(e).__name__)
    if ENV == "production":
        logger.info(
            "Production mode: guest login and Emergent OAuth forced OFF; "
            "CORS origins=%s; TrustedHost=%s",
            CORS_ORIGINS or "(none — set CORS_ORIGINS)",
            ALLOWED_HOSTS or "(disabled)",
        )


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()


def _health_payload():
    return {"ok": True, "service": "CleanOps", "env": ENV, "version": "1.2.1"}


@app.get("/health")
async def health_root():
    return _health_payload()


@app.get("/api/health")
async def health_api():
    return _health_payload()


@app.get("/api/ready")
async def ready():
    """Readiness: Mongo ping. Returns 503 if DB unreachable."""
    try:
        await db.command("ping")
        return {"ok": True, "service": "CleanOps", "mongo": "up"}
    except Exception as e:
        logger.warning("ready check failed: %s", e)
        return JSONResponse(
            status_code=503,
            content={"ok": False, "service": "CleanOps", "mongo": "down"},
        )
