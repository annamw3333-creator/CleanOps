"""Insights endpoints — jobs/hour, margin proxy, weak clients."""
from __future__ import annotations
from app.services import tenant
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException
from app.db import db
from app.deps.authz import is_owner_role, is_admin
from app.services.audit import now_utc

router = APIRouter(tags=["insights"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

@router.get("/insights/summary")
async def insights_summary(user=Depends(_cu)):
    if not (is_owner_role(user) or is_admin(user)):
        raise HTTPException(403, "Owners/admins only")
    q = await tenant.company_job_filter(db, user)
    jobs = await db.jobs.find(q).to_list(2000)
    completed = [j for j in jobs if j.get("status") == "completed"]
    total_hours = sum(float(j.get("logged_hours") or j.get("estimated_duration") or 0) for j in completed) or 1
    total_rev = sum(float(j.get("logged_pay") or 0) for j in completed)
    jobs_per_hour = round(len(completed) / total_hours, 3)
    # margin proxy: revenue - payroll (logged_pay is cleaner pay; use pay_rate*hours as cost if needed)
    payroll = total_rev  # logged_pay already cleaner cost in this schema
    # revenue estimate: pay_rate * hours * 1.6 markup proxy when client_charge absent
    revenue_proxy = sum(float(j.get("client_charge") or (j.get("pay_rate") or 0) * float(j.get("logged_hours") or j.get("estimated_duration") or 0) * 1.6) for j in completed)
    margin_proxy = round(revenue_proxy - payroll, 2)
    margin_pct = round((margin_proxy / revenue_proxy * 100) if revenue_proxy else 0, 1)

    # weak clients: low frequency + low ratings / many redos
    by_client = defaultdict(lambda: {"jobs": 0, "completed": 0, "redos": 0, "ratings": [], "revenue": 0.0})
    for j in jobs:
        key = (j.get("client_name") or "Unknown").strip() or "Unknown"
        by_client[key]["jobs"] += 1
        if j.get("status") == "completed":
            by_client[key]["completed"] += 1
            by_client[key]["revenue"] += float(j.get("logged_pay") or 0)
        if j.get("redo_flagged"):
            by_client[key]["redos"] += 1
        if j.get("quality_rating"):
            by_client[key]["ratings"].append(float(j["quality_rating"]))

    weak = []
    for name, s in by_client.items():
        avg_r = sum(s["ratings"]) / len(s["ratings"]) if s["ratings"] else None
        score = 0
        if s["jobs"] <= 2:
            score += 2
        if s["redos"] > 0:
            score += 3 * s["redos"]
        if avg_r is not None and avg_r <= 3:
            score += 3
        if score >= 3:
            weak.append({
                "client_name": name,
                "jobs": s["jobs"],
                "completed": s["completed"],
                "redos": s["redos"],
                "avg_rating": round(avg_r, 2) if avg_r is not None else None,
                "revenue": round(s["revenue"], 2),
                "weak_score": score,
            })
    weak.sort(key=lambda x: -x["weak_score"])

    return {
        "as_of": now_utc().isoformat(),
        "jobs_completed": len(completed),
        "total_hours": round(total_hours, 2),
        "jobs_per_hour": jobs_per_hour,
        "revenue_proxy": round(revenue_proxy, 2),
        "payroll_cost": round(payroll, 2),
        "margin_proxy": margin_proxy,
        "margin_pct": margin_pct,
        "weak_clients": weak[:15],
    }
