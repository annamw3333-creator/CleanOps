"""Idempotent owner/platform-admin bootstrap.

Creates or upgrades OWNER_ADMIN_EMAIL to the highest role (role=admin, tier=enterprise,
is_company_admin, is_platform_owner) with OWNER_ADMIN_PASSWORD hashed by bcrypt.
- Safe to run on every startup and from multiple workers at once (upsert + unique email index).
- Re-hashes only when the stored hash does not already verify the env password.
- Never logs or returns the password.
"""
from __future__ import annotations
import asyncio
import logging
import uuid
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError

logger = logging.getLogger("cleanops")

OWNER_ADMIN_FIELDS = {
    "role": "admin",
    "tier": "enterprise",
    "is_company_admin": True,
    "is_platform_owner": True,
    "trial_admin": False,
    "trial_expired": False,
    "requires_enterprise_subscription": False,
}


async def ensure_owner_admin(db, email: str | None, password: str | None, *, name: str = "Anna Walker") -> str | None:
    """Returns 'created' | 'upgraded' | 'unchanged' | None (not configured)."""
    if not email or not password:
        return None
    from app.routers.core import hash_password, verify_password  # same hasher as /auth/login

    email = email.strip().lower()
    now = datetime.now(timezone.utc)
    existing = await db.users.find_one({"email": email})
    if not existing:
        pw_hash = await asyncio.to_thread(hash_password, password)
        doc = {
            "user_id": f"user_{uuid.uuid4().hex[:12]}",
            "email": email,
            "name": name,
            "password_hash": pw_hash,
            "phone": "", "bio": "", "avatar": "",
            "qualifications": [], "hourly_rate": 0, "auto_accept": False,
            "experience_summary": "", "portfolio": [], "availability": [],
            "company_name": "Aesthetic Abodes",
            "account_origin": "owner_bootstrap",
            "created_at": now,
            **OWNER_ADMIN_FIELDS,
        }
        try:
            await db.users.insert_one(doc)
            logger.info("Owner admin bootstrap: created %s", email)
            return "created"
        except DuplicateKeyError:
            existing = await db.users.find_one({"email": email})  # another worker won the race

    updates = {k: v for k, v in OWNER_ADMIN_FIELDS.items() if existing.get(k) != v}
    stored = existing.get("password_hash") or ""
    if not stored or not await asyncio.to_thread(verify_password, password, stored):
        updates["password_hash"] = await asyncio.to_thread(hash_password, password)
    if updates:
        updates["updated_at"] = now
        await db.users.update_one({"email": email}, {"$set": updates})
        logger.info("Owner admin bootstrap: upgraded %s (fields: %s)", email,
                    ",".join(sorted(k for k in updates if k != "password_hash")) + (",password" if "password_hash" in updates else ""))
        return "upgraded"
    return "unchanged"
