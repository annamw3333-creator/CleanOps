"""Append-only audit logging for money / PII / admin / ops actions."""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.db import db


def now_utc():
    return datetime.now(timezone.utc)


now_utc = now_utc  # backward-compat alias


async def write_audit(
    actor: Optional[dict],
    action: str,
    detail: str = "",
    *,
    target: str = "",
    request=None,
    category: str = "general",
    meta: Optional[dict] = None,
):
    """Immutable-ish append: inserts only, never updates existing audit rows."""
    doc = {
        "audit_id": f"aud_{uuid.uuid4().hex[:12]}",
        "action": action,
        "detail": detail or target,
        "target": target or detail,
        "category": category,
        "actor_id": (actor or {}).get("user_id"),
        "actor_email": (actor or {}).get("email"),
        "actor_role": (actor or {}).get("role"),
        "meta": meta or {},
        "created_at": now_utc(),
        "immutable": True,
    }
    if request is not None:
        try:
            doc["ip"] = request.client.host if request.client else None
            doc["user_agent"] = request.headers.get("user-agent", "")[:200]
        except Exception:
            pass
    await db.audit_log.insert_one(doc)
    return doc
