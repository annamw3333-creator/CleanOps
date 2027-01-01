"""Time-boxed trial admin privileges.

Trial starts on first successful sign-in.
- Days 0–42: full admin (business_owner + enterprise)
- Day 43: email reminder (1 week left)
- Day 50+: privileges revoked until they subscribe to highest tier (enterprise)
"""
from __future__ import annotations
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from app.config import RESEND_API_KEY, RESEND_FROM, APP_PUBLIC_URL

logger = logging.getLogger("cleanops.trial")

TRIAL_DAYS = 50
REMINDER_DAY = 43
HIGHEST_TIER = "enterprise"

# Seeded partner trial accounts (passwords only in seed_demo / env — not logged)
TRIAL_ADMIN_EMAILS = {
    "hannah@hellamaid.com",
    "hello@brightspaceclean.ca",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt) -> Optional[datetime]:
    if not dt:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


async def send_trial_email(to: str, subject: str, html: str) -> bool:
    if not RESEND_API_KEY:
        logger.warning("RESEND_API_KEY missing — trial email to %s not sent: %s", to, subject)
        return False
    try:
        import resend
        resend.api_key = RESEND_API_KEY
        resend.Emails.send({
            "from": RESEND_FROM,
            "to": [to],
            "subject": subject,
            "html": html,
        })
        return True
    except Exception as e:
        logger.exception("trial email failed: %s", e)
        return False


async def process_trial_admin(db, user: dict) -> dict:
    """Call on login /auth/me. Mutates DB as needed; returns refreshed user dict."""
    if not user:
        return user
    email = (user.get("email") or "").lower()
    if not user.get("trial_admin"):
        return user

    now = _utcnow()
    updates = {}

    # Start clock on first sign-in
    first = _as_utc(user.get("trial_first_signin_at"))
    if not first:
        first = now
        updates["trial_first_signin_at"] = first
        updates["trial_ends_at"] = first + timedelta(days=TRIAL_DAYS)
        updates["trial_reminder_sent_at"] = None
        user["trial_first_signin_at"] = first
        user["trial_ends_at"] = updates["trial_ends_at"]

    ends = _as_utc(user.get("trial_ends_at")) or (first + timedelta(days=TRIAL_DAYS))
    days_elapsed = (now - first).total_seconds() / 86400.0

    # Day-43 reminder (once)
    if days_elapsed >= REMINDER_DAY and not user.get("trial_reminder_sent_at"):
        days_left = max(0, int(round(TRIAL_DAYS - days_elapsed)))
        company = user.get("company_name") or "your company"
        html = f"""
        <p>Hi {user.get('name') or 'there'},</p>
        <p>Your free CleanOps <strong>admin trial</strong> for <strong>{company}</strong> has
        <strong>{days_left} day(s)</strong> remaining (trials last {TRIAL_DAYS} days from first sign-in).</p>
        <p>After the trial ends you will need an <strong>Enterprise</strong> subscription
        (our highest tier) to keep full admin privileges.</p>
        <p><a href="{APP_PUBLIC_URL}/subscription">Subscribe to Enterprise</a></p>
        <p>— CleanOps</p>
        """
        sent = await send_trial_email(
            email,
            "CleanOps: 1 week left on your free admin trial",
            html,
        )
        if sent or not RESEND_API_KEY:
            # Mark sent even without Resend so we don't spam attempts every login in dev;
            # still log so ops know to configure Resend in prod.
            updates["trial_reminder_sent_at"] = now
            user["trial_reminder_sent_at"] = now

    # After 50 days: revoke free enterprise admin unless subscribed
    subscribed = (user.get("tier") == HIGHEST_TIER and user.get("stripe_subscription_id")) or user.get("trial_converted")
    if now >= ends and not subscribed:
        updates.update({
            "trial_expired": True,
            "trial_admin_active": False,
            "tier": "free",
            "role": "business_owner",  # keep owner role but without enterprise perks
            "requires_enterprise_subscription": True,
            "is_company_admin": False,
        })
        user.update(updates)
    elif now < ends:
        # Ensure trial privileges stay active during window
        updates.update({
            "trial_admin_active": True,
            "trial_expired": False,
            "tier": HIGHEST_TIER,
            "role": "business_owner",
            "is_company_admin": True,
            "requires_enterprise_subscription": False,
        })
        user.update({k: updates[k] for k in (
            "trial_admin_active", "trial_expired", "tier", "role",
            "is_company_admin", "requires_enterprise_subscription"
        ) if k in updates})

    if updates:
        await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
        refreshed = await db.users.find_one({"user_id": user["user_id"]})
        if refreshed:
            return refreshed
    return user
