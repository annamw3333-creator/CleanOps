"""Mongo client + startup index helpers."""
from __future__ import annotations
import logging
from motor.motor_asyncio import AsyncIOMotorClient
from .config import MONGO_URL, DB_NAME, MONGO_MAX_POOL_SIZE, MONGO_SERVER_SELECTION_TIMEOUT_MS

logger = logging.getLogger("cleanops")

client = AsyncIOMotorClient(
    MONGO_URL,
    maxPoolSize=MONGO_MAX_POOL_SIZE,
    serverSelectionTimeoutMS=MONGO_SERVER_SELECTION_TIMEOUT_MS,
    retryWrites=True,
    appname="cleanops-api",
)
db = client[DB_NAME]


async def ensure_indexes() -> None:
    """Create production indexes (idempotent). Org-scoped jobs use poster_id as company key."""
    try:
        await db.users.create_index("email", unique=True)
        await db.users.create_index("user_id", unique=True)
        await db.users.create_index("employer_id")
        await db.users.create_index([("role", 1), ("tier", 1)])

        await db.jobs.create_index("job_id", unique=True)
        await db.jobs.create_index([("poster_id", 1), ("date", 1)])
        await db.jobs.create_index([("poster_id", 1), ("status", 1)])
        await db.jobs.create_index("assigned_cleaners")
        await db.jobs.create_index([("demo", 1), ("poster_id", 1)])

        await db.user_sessions.create_index("session_token", unique=True)
        await db.user_sessions.create_index("user_id")
        # TTL: Mongo deletes expired sessions automatically (keeps the collection small at scale)
        try:
            await db.user_sessions.create_index("expires_at", expireAfterSeconds=0, name="expires_at_ttl")
        except Exception as e:  # an older non-TTL index with the same key may exist
            logger.warning("sessions TTL index not created (%s); keeping existing index", e)
        await db.audit_log.create_index([("actor_id", 1), ("created_at", -1)])
        await db.password_tokens.create_index("expires_at", expireAfterSeconds=7 * 86400, name="pwtok_ttl")

        await db.memberships.create_index([("org_id", 1), ("user_id", 1)], unique=True, sparse=True)
        await db.teams.create_index([("owner_id", 1), ("name", 1)], sparse=True)
        await db.notifications.create_index([("user_id", 1), ("created_at", -1)])
        await db.audit_log.create_index([("created_at", -1)])
        await db.stripe_events.create_index("event_id", unique=True, sparse=True)
        await db.password_tokens.create_index("token", unique=True, sparse=True)
        await db.recurring_series.create_index([("owner_id", 1), ("active", 1)], sparse=True)

        logger.info("Mongo indexes ensured")
    except Exception as e:
        logger.exception("ensure_indexes failed: %s", e)
        raise
