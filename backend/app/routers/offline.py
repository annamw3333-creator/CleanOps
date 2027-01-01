"""Offline sync queue API for cleaners."""
from __future__ import annotations
import uuid
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.audit import now_utc, write_audit

router = APIRouter(tags=["offline"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

class QueueItem(BaseModel):
    client_id: str  # idempotency key from device
    method: str = "POST"
    path: str  # e.g. /jobs/{id}/checklist
    body: Optional[dict] = None
    created_at: Optional[str] = None

class QueuePushIn(BaseModel):
    items: List[QueueItem] = Field(default_factory=list)

@router.post("/sync/queue")
async def push_queue(body: QueuePushIn, user=Depends(_cu)):
    """Accept offline-queued mutations; apply in order; return per-item results."""
    results = []
    for item in body.items:
        existing = await db.sync_queue.find_one({"user_id": user["user_id"], "client_id": item.client_id})
        if existing and existing.get("status") == "applied":
            results.append({"client_id": item.client_id, "status": "duplicate", "result": existing.get("result")})
            continue
        # Store then attempt apply for known safe endpoints
        status = "accepted"
        result = None
        try:
            result = await _apply(user, item)
            status = "applied"
        except Exception as e:
            status = "error"
            result = {"error": str(e)}
        doc = {
            "queue_id": f"q_{uuid.uuid4().hex[:10]}",
            "user_id": user["user_id"],
            "client_id": item.client_id,
            "method": item.method,
            "path": item.path,
            "body": item.body,
            "status": status,
            "result": result,
            "created_at": now_utc(),
        }
        await db.sync_queue.update_one(
            {"user_id": user["user_id"], "client_id": item.client_id},
            {"$set": doc},
            upsert=True,
        )
        results.append({"client_id": item.client_id, "status": status, "result": result})
    await write_audit(user, "offline_sync", detail=f"{len(body.items)} items")
    return {"results": results}

async def _apply(user: dict, item: QueueItem):
    """Minimal apply for checklist + location pings."""
    path = item.path or ""
    body = item.body or {}
    if path.startswith("/jobs/") and path.endswith("/checklist"):
        job_id = path.split("/")[2]
        job = await db.jobs.find_one({"job_id": job_id})
        if not job or user["user_id"] not in (job.get("assigned_cleaners") or []):
            raise PermissionError("not assigned")
        checklist = job.get("checklist") or []
        idx = body.get("index")
        if idx is not None and 0 <= idx < len(checklist):
            checklist[idx]["done"] = bool(body.get("done", True))
            if body.get("photo_base64"):
                checklist[idx]["photo_base64"] = body["photo_base64"]
            await db.jobs.update_one({"job_id": job_id}, {"$set": {"checklist": checklist}})
        return {"ok": True, "job_id": job_id}
    if path.startswith("/jobs/") and path.endswith("/location"):
        job_id = path.split("/")[2]
        await db.jobs.update_one({"job_id": job_id, "assigned_cleaners": user["user_id"]}, {"$set": {
            "live_lat": body.get("latitude"),
            "live_lng": body.get("longitude"),
            "live_at": now_utc(),
        }})
        return {"ok": True}
    if "/clock-in" in path or path.endswith("/clock-in"):
        job_id = path.split("/")[2]
        job = await db.jobs.find_one({"job_id": job_id})
        if not job or user["user_id"] not in (job.get("assigned_cleaners") or []):
            raise PermissionError("not assigned")
        await db.jobs.update_one({"job_id": job_id}, {"$set": {
            "checked_in_at": now_utc(),
            "clock_in_lat": body.get("latitude"),
            "clock_in_lng": body.get("longitude"),
            "status": "in_progress",
            "offline_clock_in": True,
        }})
        return {"ok": True, "job_id": job_id, "action": "clock-in"}
    if "/quality/photos" in path:
        job_id = path.split("/")[2]
        job = await db.jobs.find_one({"job_id": job_id})
        if not job:
            raise PermissionError("job missing")
        photo = {
            "photo_id": f"ph_{uuid.uuid4().hex[:10]}",
            "kind": body.get("kind", "after"),
            "image_base64": (body.get("image_base64") or "")[:2_000_000],
            "caption": body.get("caption", ""),
            "uploaded_by": user["user_id"],
            "uploaded_at": now_utc().isoformat(),
            "offline": True,
        }
        await db.jobs.update_one({"job_id": job_id}, {"$push": {"quality_photos": photo}})
        try:
            from app.services.documents import auto_file_quality_photo
            await auto_file_quality_photo(db, job=job, cleaner_id=user["user_id"], photo=photo, uploaded_by=user["user_id"])
        except Exception:
            pass
        return {"ok": True, "photo_id": photo["photo_id"]}
    # Unknown paths are stored for later replay by a fuller worker
    return {"queued": True, "path": path}

@router.get("/sync/queue")
async def list_queue(user=Depends(_cu)):
    rows = await db.sync_queue.find({"user_id": user["user_id"]}).sort("created_at", -1).to_list(200)
    for r in rows:
        r.pop("_id", None)
    return rows
