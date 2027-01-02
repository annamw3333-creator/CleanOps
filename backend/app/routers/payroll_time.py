"""Payroll time — geofence clock-in, job timer, hours CSV export."""
from __future__ import annotations
import csv, io
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from app.db import db
from app.config import GEOFENCE_RADIUS_M
from app.services.geo import within_geofence
from app.services.audit import write_audit, now_utc
from app.deps.authz import assert_job_access, is_owner_role, is_admin
from app.services import tenant

router = APIRouter(tags=["payroll-time"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

class ClockIn(BaseModel):
    latitude: float
    longitude: float

class TimerIn(BaseModel):
    action: str  # start|stop

@router.post("/jobs/{job_id}/clock-in")
async def geofence_clock_in(job_id: str, body: ClockIn, user=Depends(_cu)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    if user["user_id"] not in (job.get("assigned_cleaners") or []) and not (user.get("role") == "admin" and await tenant.job_in_company(db, user, job)):
        raise HTTPException(403, "Only assigned cleaners can clock in")
    ok, dist = within_geofence(body.latitude, body.longitude, job.get("latitude"), job.get("longitude"), GEOFENCE_RADIUS_M)
    if not ok:
        raise HTTPException(400, detail=f"Outside geofence ({dist:.0f}m > {GEOFENCE_RADIUS_M:.0f}m)")
    ts = now_utc()
    await db.jobs.update_one({"job_id": job_id}, {"$set": {
        "checked_in_at": ts,
        "clock_in_lat": body.latitude,
        "clock_in_lng": body.longitude,
        "clock_in_distance_m": dist,
        "status": "in_progress",
        "timer_started_at": ts,
    }})
    await write_audit(user, "geofence_clock_in", job_id, category="general", meta={"distance_m": dist})
    return {"ok": True, "checked_in_at": ts.isoformat(), "distance_m": dist}

@router.post("/jobs/{job_id}/timer")
async def job_timer(job_id: str, body: TimerIn, user=Depends(_cu)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job, allow_applicant=False)
    if body.action == "start":
        await db.jobs.update_one({"job_id": job_id}, {"$set": {"timer_started_at": now_utc(), "timer_accumulated_sec": job.get("timer_accumulated_sec") or 0}})
        return {"ok": True, "running": True}
    if body.action == "stop":
        started = job.get("timer_started_at")
        acc = int(job.get("timer_accumulated_sec") or 0)
        if started:
            if getattr(started, "tzinfo", None) is None:
                started = started.replace(tzinfo=timezone.utc)
            acc += int((now_utc() - started).total_seconds())
        await db.jobs.update_one({"job_id": job_id}, {"$set": {"timer_started_at": None, "timer_accumulated_sec": acc}})
        return {"ok": True, "running": False, "accumulated_sec": acc}
    raise HTTPException(400, "action must be start or stop")

@router.get("/payroll/hours.csv")
async def export_hours_csv(
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    user=Depends(_cu),
):
    if not (is_owner_role(user) or is_admin(user)):
        raise HTTPException(403, "Owners/admins only")
    member_ids = await tenant.company_member_ids(db, user)
    cleaner_ids = [x["user_id"] for x in await db.users.find({"user_id": {"$in": member_ids}}, {"user_id": 1}).to_list(500)]
    job_ids = [j["job_id"] for j in await db.jobs.find(await tenant.company_job_filter(db, user), {"job_id": 1}).to_list(5000)]
    logs = await db.hours_log.find({"$or": [{"job_id": {"$in": job_ids}}, {"cleaner_id": {"$in": cleaner_ids}}]}).to_list(5000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["log_id", "cleaner_id", "job_id", "job_title", "hours", "pay", "date"])
    for row in logs:
        d = row.get("date")
        ds = d.isoformat() if hasattr(d, "isoformat") else str(d or "")
        if from_date and ds[:10] < from_date:
            continue
        if to_date and ds[:10] > to_date:
            continue
        w.writerow([row.get("log_id"), row.get("cleaner_id"), row.get("job_id"), row.get("job_title"), row.get("hours"), row.get("pay"), ds])
    buf.seek(0)
    await write_audit(user, "hours_csv_export", category="money")
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=cleanops_hours.csv"})
