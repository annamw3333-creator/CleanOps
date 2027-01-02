"""Platform operations view — deliberately limited.

The platform owner sees, per company: company name, plan/status, trial days left, and aggregate
usage counts (staff, clients, jobs by status, jobs completed in the last 30 days, last activity).
Counts only: no names of clients/staff, emails, phones, addresses, job details, photos or notes.
All counts are computed server-side with aggregation pipelines.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.db import db
from app.services.self_serve_trial import trial_status

router = APIRouter(tags=["platform"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

SIGNIN_ACTIONS = ["login", "login_failed", "login_blocked_expired", "register", "logout"]

# company key of a user: company_id, else employer_id (staff), else own user_id
USER_KEY = {"$ifNull": ["$company_id", {"$ifNull": ["$employer_id", "$user_id"]}]}


def _require_platform_owner(user: dict):
    if not user.get("is_platform_owner"):
        raise HTTPException(status_code=403, detail="Platform owner only")


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


@router.get("/platform/companies")
async def platform_companies(user=Depends(_cu)):
    _require_platform_owner(user)
    now = datetime.now(timezone.utc)

    companies: dict = {}
    user_company: dict = {}
    pipeline = [
        {"$project": {
            "_id": 0, "user_id": 1, "key": USER_KEY, "role": 1, "account_origin": 1,
            "company_name": 1, "tier": 1, "stripe_subscription_id": 1, "access_expires_at": 1,
            "self_serve_trial": 1, "self_serve_trial_converted": 1, "trial_started_at": 1,
            "trial_ends_at": 1, "created_at": 1, "is_platform_owner": 1, "country": 1,
        }},
    ]
    async for u in db.users.aggregate(pipeline):
        key = u.get("key")
        user_company[u["user_id"]] = key
        c = companies.setdefault(key, {
            "company_id": key, "company_name": None, "country": None, "accounts": 0, "staff_count": 0,
            "plan": None, "subscription_active": False, "account_status": "active",
            "trial": None, "trial_days_left": None, "created_at": None,
            "clients_count": 0, "jobs_total": 0,
            "jobs_by_status": {"scheduled": 0, "in_progress": 0, "completed": 0, "cancelled": 0},
            "jobs_completed_last_30_days": 0, "last_activity_at": None,
            "_clients": set(),
        })
        c["accounts"] += 1
        if u.get("role") in ("cleaner", "manager", "district_manager") or u.get("account_origin") == "employer":
            c["staff_count"] += 1
        is_lead = u.get("user_id") == key or u.get("is_platform_owner")
        if is_lead or not c["company_name"]:
            c["company_name"] = u.get("company_name") or c["company_name"]
        if is_lead or c["plan"] is None:
            c["plan"] = u.get("tier", "free")
            c["country"] = u.get("country") or c["country"] or "CA"
            c["subscription_active"] = bool(u.get("stripe_subscription_id"))
            if u.get("self_serve_trial"):
                st = trial_status(u, now) or {}
                c["trial"] = "converted" if st.get("subscribed") else ("expired" if st.get("expired") else "active")
                c["trial_days_left"] = st.get("days_left") if st.get("active") else 0
        exp = u.get("access_expires_at")
        if exp and is_lead:
            from app.services.account_access import access_expired
            if access_expired(u):
                c["account_status"] = "expired"
        created = u.get("created_at")
        if created and (c["created_at"] is None or str(created) < str(c["created_at"])):
            c["created_at"] = _iso(created)

    cutoff = now - timedelta(days=30)
    job_pipeline = [
        {"$group": {
            "_id": {"poster": "$poster_id", "status": "$status"},
            "n": {"$sum": 1},
            "completed_recent": {"$sum": {"$cond": [
                {"$and": [{"$eq": ["$status", "completed"]}, {"$gte": ["$completed_at", cutoff]}]}, 1, 0]}},
            "last_created": {"$max": "$created_at"},
            "last_completed": {"$max": "$completed_at"},
            "clients": {"$addToSet": {"$toLower": {"$trim": {"input": {"$ifNull": ["$client_name", ""]}}}}},
        }},
    ]
    async for g in db.jobs.aggregate(job_pipeline):
        key = user_company.get((g["_id"] or {}).get("poster"))
        c = companies.get(key)
        if not c:
            continue
        status = (g["_id"] or {}).get("status") or "pending"
        bucket = {"pending": "scheduled", "in_progress": "in_progress", "completed": "completed", "cancelled": "cancelled"}.get(status, "scheduled")
        c["jobs_by_status"][bucket] += g["n"]
        c["jobs_total"] += g["n"]
        c["jobs_completed_last_30_days"] += g.get("completed_recent", 0)
        for name in g.get("clients") or []:
            if name and name != "[deleted]":
                c["_clients"].add(name)
        for ts in (g.get("last_created"), g.get("last_completed")):
            if ts and (c["last_activity_at"] is None or str(_iso(ts)) > str(c["last_activity_at"])):
                c["last_activity_at"] = _iso(ts)

    async for g in db.audit_log.aggregate([{"$group": {"_id": "$actor_id", "last": {"$max": "$created_at"}}}]):
        c = companies.get(user_company.get(g["_id"]))
        if c and g.get("last"):
            ts = _iso(g["last"])
            if c["last_activity_at"] is None or str(ts) > str(c["last_activity_at"]):
                c["last_activity_at"] = ts

    out = []
    for c in companies.values():
        c["clients_count"] = len(c.pop("_clients"))
        if not c["company_name"]:
            c["company_name"] = "Unnamed company"
        out.append(c)
    return {"companies": sorted(out, key=lambda c: (c["company_name"] or "").lower())}


@router.get("/platform/signins")
async def platform_signins(limit: int = 100, user=Depends(_cu)):
    """Sign-in events as counts per company per day — no emails or names."""
    _require_platform_owner(user)
    user_company = {}
    async for u in db.users.aggregate([{"$project": {"_id": 0, "user_id": 1, "key": USER_KEY}}]):
        user_company[u["user_id"]] = u.get("key")
    rows = []
    pipeline = [
        {"$match": {"action": {"$in": SIGNIN_ACTIONS}}},
        {"$group": {
            "_id": {"actor": "$actor_id", "action": "$action",
                    "day": {"$dateToString": {"format": "%Y-%m-%d", "date": "$created_at"}}},
            "count": {"$sum": 1},
        }},
        {"$sort": {"_id.day": -1}},
        {"$limit": min(limit, 500)},
    ]
    async for g in db.audit_log.aggregate(pipeline):
        rows.append({
            "company_id": user_company.get(g["_id"].get("actor")),
            "action": g["_id"].get("action"),
            "day": g["_id"].get("day"),
            "count": g["count"],
        })
    return {"signins": rows}
