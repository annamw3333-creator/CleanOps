"""Shift swaps + time-off requests (cleaner request → management approve/deny)."""
from __future__ import annotations
from app.services import tenant
import uuid
from typing import Optional, Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.db import db
from app.deps.authz import assert_full_access, assert_same_company, company_id_for, is_full_access
from app.services.audit import write_audit, now_utc

router = APIRouter(tags=["shifts"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user


class SwapRequestIn(BaseModel):
    job_id: str
    target_cleaner_id: Optional[str] = None
    reason: str = Field(default="", max_length=500)


class TimeOffIn(BaseModel):
    start_date: str  # YYYY-MM-DD
    end_date: str
    reason: str = Field(default="", max_length=500)


class DecisionIn(BaseModel):
    note: str = ""


@router.post("/shifts/swap-request")
async def create_swap(body: SwapRequestIn, user=Depends(_cu)):
    job = await db.jobs.find_one({"job_id": body.job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    if user["user_id"] not in (job.get("assigned_cleaners") or []) and not is_full_access(user):
        raise HTTPException(403, "Only assigned cleaners can request a swap")
    doc = {
        "swap_id": f"swap_{uuid.uuid4().hex[:10]}",
        "company_id": job.get("poster_id") or company_id_for(user),
        "job_id": body.job_id,
        "requester_id": user["user_id"],
        "target_cleaner_id": body.target_cleaner_id,
        "reason": body.reason,
        "status": "pending",
        "created_at": now_utc(),
    }
    await db.shift_swaps.insert_one(doc)
    await write_audit(user, "swap_request", body.job_id, category="hr", meta={"swap_id": doc["swap_id"]})
    doc.pop("_id", None)
    return doc


@router.post("/shifts/swap-request/{swap_id}/approve")
async def approve_swap(swap_id: str, body: DecisionIn = DecisionIn(), user=Depends(_cu)):
    assert_full_access(user)
    swap = await db.shift_swaps.find_one({"swap_id": swap_id})
    if not swap:
        raise HTTPException(404, "Swap not found")
    if swap.get("company_id") != company_id_for(user) and not (user.get("role") == "admin" and swap.get("company_id") in await tenant.company_member_ids(db, user)):
        raise HTTPException(403, "Not your company")
    updates = {"status": "approved", "decided_by": user["user_id"], "decision_note": body.note, "decided_at": now_utc()}
    await db.shift_swaps.update_one({"swap_id": swap_id}, {"$set": updates})
    if swap.get("target_cleaner_id"):
        await db.jobs.update_one(
            {"job_id": swap["job_id"]},
            {"$pull": {"assigned_cleaners": swap["requester_id"]}, "$addToSet": {"assigned_cleaners": swap["target_cleaner_id"]}},
        )
    await write_audit(user, "swap_approve", swap_id, category="hr")
    return {"ok": True, "status": "approved"}


@router.post("/shifts/swap-request/{swap_id}/deny")
async def deny_swap(swap_id: str, body: DecisionIn = DecisionIn(), user=Depends(_cu)):
    assert_full_access(user)
    swap = await db.shift_swaps.find_one({"swap_id": swap_id})
    if not swap:
        raise HTTPException(404, "Swap not found")
    await db.shift_swaps.update_one({"swap_id": swap_id}, {"$set": {
        "status": "denied", "decided_by": user["user_id"], "decision_note": body.note, "decided_at": now_utc(),
    }})
    await write_audit(user, "swap_deny", swap_id, category="hr")
    return {"ok": True, "status": "denied"}


@router.get("/shifts/swap-request")
async def list_swaps(status: Optional[str] = None, user=Depends(_cu)):
    q: dict = {}
    if is_full_access(user):
        q["company_id"] = company_id_for(user)
    else:
        q["requester_id"] = user["user_id"]
    if status:
        q["status"] = status
    rows = await db.shift_swaps.find(q).sort("created_at", -1).to_list(100)
    for r in rows:
        r.pop("_id", None)
    return rows


@router.post("/time-off")
async def create_time_off(body: TimeOffIn, user=Depends(_cu)):
    doc = {
        "timeoff_id": f"to_{uuid.uuid4().hex[:10]}",
        "company_id": company_id_for(user),
        "user_id": user["user_id"],
        "start_date": body.start_date[:10],
        "end_date": body.end_date[:10],
        "reason": body.reason,
        "status": "pending",
        "created_at": now_utc(),
    }
    await db.time_off.insert_one(doc)
    await write_audit(user, "time_off_request", doc["timeoff_id"], category="hr")
    doc.pop("_id", None)
    return doc


@router.post("/time-off/{timeoff_id}/approve")
async def approve_time_off(timeoff_id: str, body: DecisionIn = DecisionIn(), user=Depends(_cu)):
    assert_full_access(user)
    row = await db.time_off.find_one({"timeoff_id": timeoff_id})
    if not row:
        raise HTTPException(404, "Not found")
    await db.time_off.update_one({"timeoff_id": timeoff_id}, {"$set": {
        "status": "approved", "decided_by": user["user_id"], "decision_note": body.note, "decided_at": now_utc(),
    }})
    await write_audit(user, "time_off_approve", timeoff_id, category="hr")
    return {"ok": True, "status": "approved"}


@router.post("/time-off/{timeoff_id}/deny")
async def deny_time_off(timeoff_id: str, body: DecisionIn = DecisionIn(), user=Depends(_cu)):
    assert_full_access(user)
    row = await db.time_off.find_one({"timeoff_id": timeoff_id})
    if not row:
        raise HTTPException(404, "Not found")
    await db.time_off.update_one({"timeoff_id": timeoff_id}, {"$set": {
        "status": "denied", "decided_by": user["user_id"], "decision_note": body.note, "decided_at": now_utc(),
    }})
    await write_audit(user, "time_off_deny", timeoff_id, category="hr")
    return {"ok": True, "status": "denied"}


@router.get("/time-off")
async def list_time_off(user=Depends(_cu)):
    if is_full_access(user):
        q = {"company_id": company_id_for(user)}
    else:
        q = {"user_id": user["user_id"]}
    rows = await db.time_off.find(q).sort("created_at", -1).to_list(100)
    for r in rows:
        r.pop("_id", None)
    return rows
