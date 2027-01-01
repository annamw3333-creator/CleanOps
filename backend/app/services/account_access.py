"""Account expiry and forced password change.

Two optional per-user fields:
- access_expires_at (datetime, UTC): once reached, the account can no longer sign in and any
  existing session is rejected (and deleted). Absent/None = no expiry.
- access_duration_days (number): time-boxed access that starts at the FIRST successful sign-in.
  On that sign-in, access_expires_at is set to now + access_duration_days (only if unset), and
  access_started_at records when it began. Later sign-ins never move the expiry.
- must_change_password (bool): while true, the session may only call /auth/me, /auth/logout and
  /auth/change-password. Changing the password clears the flag.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException

PASSWORD_CHANGE_ALLOWED_PATHS = frozenset({
    "/api/auth/me",
    "/api/auth/logout",
    "/api/auth/change-password",
})


def _as_utc(dt) -> Optional[datetime]:
    if not dt:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(dt, datetime):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def access_expired(user: dict, now: Optional[datetime] = None) -> bool:
    exp = _as_utc((user or {}).get("access_expires_at"))
    if exp is None:
        return False
    return (now or datetime.now(timezone.utc)) >= exp


def assert_access_not_expired(user: dict) -> None:
    if access_expired(user):
        raise HTTPException(status_code=403, detail="This account's access has expired. Contact your administrator.")


def assert_password_change_not_required(user: dict, path: str) -> None:
    if (user or {}).get("must_change_password") and path.rstrip("/") not in PASSWORD_CHANGE_ALLOWED_PATHS:
        raise HTTPException(
            status_code=403,
            detail={"code": "password_change_required",
                    "message": "You must change your temporary password before continuing."},
        )


async def start_access_window_if_needed(db, user: dict) -> dict:
    """Set access_expires_at = now + access_duration_days on the first successful sign-in (idempotent)."""
    if not user or user.get("access_expires_at"):
        return user
    try:
        days = float(user.get("access_duration_days") or 0)
    except (TypeError, ValueError):
        return user
    if days <= 0:
        return user
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=days)
    res = await db.users.update_one(
        {"user_id": user["user_id"], "$or": [{"access_expires_at": None}, {"access_expires_at": {"$exists": False}}]},
        {"$set": {"access_expires_at": expires, "access_started_at": now}},
    )
    if res.modified_count:
        user["access_expires_at"] = expires
        user["access_started_at"] = now
    else:  # another concurrent first login won the race; use its value
        fresh = await db.users.find_one({"user_id": user["user_id"]})
        if fresh:
            return fresh
    return user
