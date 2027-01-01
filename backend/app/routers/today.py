"""Cleaner Today — simplified one-screen flow."""
from __future__ import annotations
from fastapi import APIRouter, Depends
from app.db import db
from app.services.audit import now_utc

router = APIRouter(tags=["today"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

@router.get("/cleaner/today")
async def cleaner_today(user=Depends(_cu)):
    today = now_utc().strftime("%Y-%m-%d")
    jobs = await db.jobs.find({
        "assigned_cleaners": user["user_id"],
        "date": today,
        "status": {"$nin": ["cancelled"]},
    }).sort("start_window_from", 1).to_list(50)
    next_job = None
    agenda = []
    for j in jobs:
        item = {
            "job_id": j["job_id"],
            "title": j.get("title"),
            "address": j.get("address"),
            "start_window_from": j.get("start_window_from"),
            "start_window_to": j.get("start_window_to"),
            "status": j.get("status"),
            "client_name": j.get("client_name"),
            "client_notes": j.get("client_notes"),
            "checked_in_at": j.get("checked_in_at"),
            "latitude": j.get("latitude"),
            "longitude": j.get("longitude"),
            "checklist_done": sum(1 for c in (j.get("checklist") or []) if c.get("done")),
            "checklist_total": len(j.get("checklist") or []),
            "redo_flagged": bool(j.get("redo_flagged")),
        }
        agenda.append(item)
        if next_job is None and j.get("status") in ("pending", "in_progress"):
            next_job = item
    return {
        "date": today,
        "cleaner_id": user["user_id"],
        "next": next_job,
        "agenda": agenda,
        "completed_today": sum(1 for j in jobs if j.get("status") == "completed"),
    }
