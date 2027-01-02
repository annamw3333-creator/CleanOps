"""Self-serve 10-day free trial for new sign-ups.

- Any account created through public /auth/register gets full (top-tier / enterprise) access
  for SELF_SERVE_TRIAL_DAYS days from account creation. No card required.
- Only accounts flagged self_serve_trial=True are touched. Existing accounts (owner, provisioned
  admins, the 50-day trial_admin accounts, staff created by employers) are never modified here.
- After the trial ends without a paid subscription, the account drops to the free tier and the app
  shows a paywall. Data is never deleted.
- Subscribing (Stripe subscription id, or a paid payment transaction) ends the trial logic.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Optional

SELF_SERVE_TRIAL_DAYS = 10
PROMPT_DAYS_LEFT = 2
TOP_TIER = "enterprise"
PAID_TIERS = {"founding", "professional", "enterprise"}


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


def new_trial_fields(created: datetime) -> dict:
    return {
        "self_serve_trial": True,
        "trial_started_at": created,
        "trial_ends_at": created + timedelta(days=SELF_SERVE_TRIAL_DAYS),
        "tier": TOP_TIER,
        "trial_expired": False,
    }


async def _has_paid(db, user: dict) -> bool:
    if user.get("stripe_subscription_id") or user.get("trial_converted"):
        return True
    if user.get("tier") in PAID_TIERS:
        paid = await db.payment_transactions.find_one({"user_id": user["user_id"], "status": "paid"})
        if paid:
            return True
    return False


def trial_status(user: dict, now: Optional[datetime] = None) -> Optional[dict]:
    if not user or not user.get("self_serve_trial"):
        return None
    now = now or datetime.now(timezone.utc)
    started = _as_utc(user.get("trial_started_at")) or _as_utc(user.get("created_at")) or now
    ends = _as_utc(user.get("trial_ends_at")) or (started + timedelta(days=SELF_SERVE_TRIAL_DAYS))
    subscribed = bool(user.get("self_serve_trial_converted"))
    remaining = (ends - now).total_seconds()
    days_left = max(0, math.ceil(remaining / 86400.0))
    active = (not subscribed) and remaining > 0
    expired = (not subscribed) and remaining <= 0
    return {
        "eligible": True,
        "active": active,
        "expired": expired,
        "subscribed": subscribed,
        "days_left": days_left if active else 0,
        "trial_days": SELF_SERVE_TRIAL_DAYS,
        "ends_at": ends.isoformat(),
        "show_upgrade_prompt": active and days_left <= PROMPT_DAYS_LEFT,
    }


async def process_self_serve_trial(db, user: dict) -> dict:
    """Keep tier in sync with the trial window. Returns user (possibly refreshed)."""
    if not user or not user.get("self_serve_trial"):
        return user
    updates: dict = {}
    paid = await _has_paid(db, user)
    if paid and not user.get("self_serve_trial_converted"):
        updates["self_serve_trial_converted"] = True
        user["self_serve_trial_converted"] = True
    st = trial_status(user)
    if st and not st["subscribed"]:
        if st["active"]:
            if user.get("tier") != TOP_TIER or user.get("trial_expired"):
                updates.update({"tier": TOP_TIER, "trial_expired": False})
        elif st["expired"]:
            if user.get("tier") != "free" or not user.get("trial_expired"):
                updates.update({"tier": "free", "trial_expired": True})
    if updates:
        await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
        user.update(updates)
    st = trial_status(user)
    if st:
        user["trial"] = st
    return user


def attach_trial_status(user: dict) -> dict:
    if user and user.get("self_serve_trial") and "trial" not in user:
        user["trial"] = trial_status(user)
    return user
