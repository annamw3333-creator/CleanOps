"""Recurring jobs + missed-clean recovery + membership/plan fields."""
from __future__ import annotations
from app.services import tenant
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.audit import write_audit, now_utc

router = APIRouter(tags=["recurring"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

class RecurringIn(BaseModel):
    title: str
    clean_type: str = "standard"
    address: str
    client_name: str = ""
    start_date: str  # YYYY-MM-DD
    start_window_from: str = "09:00"
    start_window_to: str = "11:00"
    estimated_duration: float = 2
    pay_rate: float = 0
    frequency: Literal["weekly", "biweekly", "monthly"] = "weekly"
    membership_plan: Optional[str] = None  # basic|plus|premium
    occurrences: int = Field(default=8, ge=1, le=52)

class MissedRecoverIn(BaseModel):
    new_date: str
    note: str = ""

def _add_freq(d: datetime, freq: str) -> datetime:
    if freq == "weekly":
        return d + timedelta(days=7)
    if freq == "biweekly":
        return d + timedelta(days=14)
    # monthly approx
    month = d.month + 1
    year = d.year + (1 if month > 12 else 0)
    month = 1 if month > 12 else month
    day = min(d.day, 28)
    return d.replace(year=year, month=month, day=day)

@router.post("/recurring")
async def create_recurring(body: RecurringIn, user=Depends(_cu)):
    if user.get("role") not in ("company_owner", "owner_cleaner", "client", "admin"):
        raise HTTPException(403, "Not allowed")
    series_id = f"series_{uuid.uuid4().hex[:10]}"
    start = datetime.strptime(body.start_date[:10], "%Y-%m-%d")
    jobs = []
    cur = start
    for i in range(body.occurrences):
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        doc = {
            "job_id": job_id,
            "series_id": series_id,
            "series_index": i,
            "poster_id": user["user_id"],
            "poster_name": user.get("name"),
            "poster_role": user.get("role"),
            "title": body.title,
            "clean_type": body.clean_type,
            "address": body.address,
            "date": cur.strftime("%Y-%m-%d"),
            "start_window_from": body.start_window_from,
            "start_window_to": body.start_window_to,
            "estimated_duration": body.estimated_duration,
            "client_name": body.client_name,
            "client_notes": "",
            "manager_notes": "",
            "required_qualifications": [],
            "pay_rate": body.pay_rate,
            "status": "pending",
            "assigned_cleaners": [],
            "applicants": [],
            "checklist": [],
            "membership_plan": body.membership_plan,
            "recurrence_frequency": body.frequency,
            "created_at": now_utc(),
        }
        jobs.append(doc)
        cur = _add_freq(cur, body.frequency)
    if jobs:
        await db.jobs.insert_many(jobs)
    await db.recurring_series.insert_one({
        "series_id": series_id,
        "owner_id": user["user_id"],
        "frequency": body.frequency,
        "membership_plan": body.membership_plan,
        "title": body.title,
        "occurrences": body.occurrences,
        "created_at": now_utc(),
    })
    await write_audit(user, "recurring_created", series_id, meta={"count": len(jobs)})
    return {"series_id": series_id, "jobs_created": len(jobs), "job_ids": [j["job_id"] for j in jobs]}

@router.get("/recurring")
async def list_recurring(user=Depends(_cu)):
    q = {"owner_id": {"$in": await tenant.company_member_ids(db, user)}} if tenant.is_company_manager(user) else {"owner_id": user["user_id"]}
    rows = await db.recurring_series.find(q).sort("created_at", -1).to_list(100)
    out = []
    for r in rows:
        r.pop("_id", None)
        out.append(r)
    return out

@router.get("/recurring/missed")
async def list_missed(user=Depends(_cu)):
    """Jobs past date still pending/in_progress — missed-clean candidates."""
    today = now_utc().strftime("%Y-%m-%d")
    q = {"date": {"$lt": today}, "status": {"$in": ["pending", "in_progress"]}}
    if tenant.is_company_manager(user):
        q.update(await tenant.company_job_filter(db, user))
    else:
        q["poster_id"] = user["user_id"]
    jobs = await db.jobs.find(q).sort("date", 1).to_list(200)
    result = []
    for j in jobs:
        j.pop("_id", None)
        j.pop("checklist", None)
        result.append(j)
    return result

@router.post("/recurring/missed/{job_id}/recover")
async def recover_missed(job_id: str, body: MissedRecoverIn, user=Depends(_cu)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    if job.get("poster_id") != user["user_id"] and not (tenant.is_company_manager(user) and await tenant.job_in_company(db, user, job)):
        raise HTTPException(403, "Not authorized")
    new_id = f"job_{uuid.uuid4().hex[:12]}"
    clone = {k: v for k, v in job.items() if k not in ("_id",)}
    clone.update({
        "job_id": new_id,
        "date": body.new_date[:10],
        "status": "pending",
        "assigned_cleaners": [],
        "applicants": [],
        "checked_in_at": None,
        "completed_at": None,
        "recovered_from": job_id,
        "recovery_note": body.note,
        "created_at": now_utc(),
    })
    await db.jobs.insert_one(clone)
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"status": "cancelled", "missed_recovered_to": new_id}})
    await write_audit(user, "missed_clean_recovered", job_id, meta={"new_job_id": new_id})
    return {"ok": True, "new_job_id": new_id}
