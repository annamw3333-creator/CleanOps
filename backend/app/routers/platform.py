"""Platform operations view — deliberately limited.

The platform owner can see, per company: company name, account status, plan/billing, user counts,
and sign-in audit events. No clients, staff lists, jobs, schedules, photos, payroll or notes.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.db import db
from app.services.tenant import company_key

router = APIRouter(tags=["platform"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

SIGNIN_ACTIONS = ["login", "login_failed", "login_blocked_expired", "register", "logout"]


def _require_platform_owner(user: dict):
    if not user.get("is_platform_owner"):
        raise HTTPException(status_code=403, detail="Platform owner only")


@router.get("/platform/companies")
async def platform_companies(user=Depends(_cu)):
    _require_platform_owner(user)
    users = await db.users.find({}, {"password_hash": 0, "_id": 0}).to_list(10000)
    companies: dict = {}
    for u in users:
        key = company_key(u)
        c = companies.setdefault(key, {
            "company_id": key, "company_name": None, "accounts": 0, "staff_count": 0,
            "plan": None, "subscription_active": False, "account_status": "active",
            "trial": None, "created_at": None,
        })
        c["accounts"] += 1
        if u.get("account_origin") == "employer":
            c["staff_count"] += 1
        is_lead = u.get("user_id") == key or u.get("is_platform_owner")
        if is_lead or not c["company_name"]:
            c["company_name"] = u.get("company_name") or c["company_name"] or u.get("name")
        if is_lead or c["plan"] is None:
            c["plan"] = u.get("tier", "free")
            c["subscription_active"] = bool(u.get("stripe_subscription_id"))
            if u.get("self_serve_trial"):
                c["trial"] = "expired" if u.get("trial_expired") else ("converted" if u.get("self_serve_trial_converted") else "active")
        if u.get("access_expires_at") and is_lead:
            from app.services.account_access import access_expired
            if access_expired(u):
                c["account_status"] = "expired"
        created = u.get("created_at")
        if created and (c["created_at"] is None or str(created) < str(c["created_at"])):
            c["created_at"] = created.isoformat() if hasattr(created, "isoformat") else str(created)
    return {"companies": sorted(companies.values(), key=lambda c: (c["company_name"] or "").lower())}


@router.get("/platform/signins")
async def platform_signins(limit: int = 100, user=Depends(_cu)):
    _require_platform_owner(user)
    rows = await db.audit_log.find({"action": {"$in": SIGNIN_ACTIONS}}).sort("created_at", -1).to_list(min(limit, 500))
    out = []
    for r in rows:
        at = r.get("created_at")
        out.append({
            "action": r.get("action"),
            "actor_email": r.get("actor_email"),
            "actor_role": r.get("actor_role"),
            "created_at": at.isoformat() if hasattr(at, "isoformat") else at,
        })
    return {"signins": out}
