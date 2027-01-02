"""Smart schedule board — day view + overlap / drive-time warnings."""
from __future__ import annotations
from app.services import tenant
from typing import Optional, List
from fastapi import APIRouter, Depends, Query

from app.db import db
from app.services.geo import haversine_m

router = APIRouter(tags=["schedule"])


def _hm(s: Optional[str]) -> int:
    try:
        h, m = (s or "0:0").split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def _drive_min(a: dict, b: dict, speed_kmh: float = 40.0):
    if None in (a.get("latitude"), a.get("longitude"), b.get("latitude"), b.get("longitude")):
        return None
    meters = haversine_m(
        float(a["latitude"]), float(a["longitude"]),
        float(b["latitude"]), float(b["longitude"]),
    )
    return round((meters / 1000.0) / speed_kmh * 60.0, 1)


@router.get("/schedule/day")
async def schedule_day(
    date: str = Query(..., description="YYYY-MM-DD"),
    cleaner_id: Optional[str] = None,
    user=Depends(__import__("app.routers.core", fromlist=["get_current_user"]).get_current_user),
):
    """Jobs for a calendar day with overlap and drive-time warnings between consecutive stops."""
    q: dict = {"date": date[:10], "status": {"$ne": "cancelled"}}
    role = user.get("role")
    if role in ("company_owner", "owner_cleaner", "admin"):
        q.update(await tenant.company_job_filter(db, user))
        if cleaner_id:
            q["assigned_cleaners"] = cleaner_id
    elif role in ("cleaner", "owner_cleaner"):
        q["assigned_cleaners"] = user["user_id"]
    else:
        q["poster_id"] = user["user_id"]

    jobs = await db.jobs.find(q).sort("start_window_from", 1).to_list(200)
    # group by cleaner
    by_cleaner: dict = {}
    for j in jobs:
        cids = j.get("assigned_cleaners") or ["_unassigned"]
        for cid in cids:
            by_cleaner.setdefault(cid, []).append(j)

    warnings: List[dict] = []
    columns = []
    for cid, items in by_cleaner.items():
        items_sorted = sorted(items, key=lambda x: _hm(x.get("start_window_from")))
        for i in range(len(items_sorted)):
            a = items_sorted[i]
            a_end = _hm(a.get("start_window_to")) or (_hm(a.get("start_window_from")) + int((a.get("estimated_duration") or 2) * 60))
            for b in items_sorted[i + 1:]:
                b_start = _hm(b.get("start_window_from"))
                if b_start < a_end:
                    warnings.append({
                        "type": "overlap",
                        "cleaner_id": cid,
                        "job_a": a.get("job_id"),
                        "job_b": b.get("job_id"),
                        "message": f"Overlap: {a.get('title')} and {b.get('title')}",
                    })
                drive = _drive_min(a, b)
                gap = b_start - a_end
                if drive is not None and gap < drive:
                    warnings.append({
                        "type": "drive_time",
                        "cleaner_id": cid,
                        "job_a": a.get("job_id"),
                        "job_b": b.get("job_id"),
                        "drive_minutes": drive,
                        "gap_minutes": gap,
                        "message": f"Only {gap}m gap but ~{drive}m drive between jobs",
                    })
                break  # only consecutive
        cleaner_name = "Unassigned"
        if cid != "_unassigned":
            cu = await db.users.find_one({"user_id": cid}, {"name": 1})
            cleaner_name = (cu or {}).get("name") or "Cleaner"
        columns.append({
            "cleaner_id": cid,
            "cleaner_name": cleaner_name,
            "jobs": [
                {
                    "job_id": j.get("job_id"),
                    "title": j.get("title"),
                    "address": j.get("address"),
                    "start_window_from": j.get("start_window_from"),
                    "start_window_to": j.get("start_window_to"),
                    "status": j.get("status"),
                    "latitude": j.get("latitude"),
                    "longitude": j.get("longitude"),
                    "client_name": j.get("client_name"),
                    "estimated_duration": j.get("estimated_duration"),
                }
                for j in items_sorted
            ],
        })

    return {"date": date[:10], "columns": columns, "warnings": warnings, "job_count": len(jobs)}
