"""Quality pack — before/after photos, ratings, redo flags."""
from __future__ import annotations
import uuid
from typing import Optional, List, Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services.audit import write_audit, now_utc
from app.deps.authz import assert_job_access, assert_poster_or_admin
from app.services.documents import auto_file_quality_photo

router = APIRouter(tags=["quality"])

def _cu():
    from app.routers.core import get_current_user
    return get_current_user

class QualityPhotoIn(BaseModel):
    kind: Literal["before", "after"] = "after"
    image_base64: str
    caption: str = ""

class RatingIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = ""

class RedoIn(BaseModel):
    reason: str
    flagged: bool = True

@router.post("/jobs/{job_id}/quality/photos")
async def add_quality_photo(job_id: str, body: QualityPhotoIn, user=Depends(__import__("app.routers.core", fromlist=["get_current_user"]).get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job)
    photo = {
        "photo_id": f"ph_{uuid.uuid4().hex[:10]}",
        "kind": body.kind,
        "image_base64": body.image_base64[:2_000_000],
        "caption": body.caption,
        "uploaded_by": user["user_id"],
        "uploaded_at": now_utc().isoformat(),
    }

    await db.jobs.update_one({"job_id": job_id}, {"$push": {"quality_photos": photo}})
    # Auto-file under cleaner clean-photo folders
    cleaner_id = user["user_id"]
    if user["user_id"] not in (job.get("assigned_cleaners") or []):
        cleaner_id = (job.get("assigned_cleaners") or [user["user_id"]])[0]
    try:
        filed = await auto_file_quality_photo(db, job=job, cleaner_id=cleaner_id, photo=photo, uploaded_by=user["user_id"])
        photo["filed"] = {k: filed.get(k) for k in ("file_id", "storage_path", "folder_name", "group_name") if filed.get(k)}
    except Exception as e:
        photo["filed_error"] = str(e)
    return photo

@router.get("/jobs/{job_id}/quality")
async def get_quality(job_id: str, user=Depends(__import__("app.routers.core", fromlist=["get_current_user"]).get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job)
    return {
        "job_id": job_id,
        "photos": job.get("quality_photos") or [],
        "rating": job.get("quality_rating"),
        "rating_comment": job.get("quality_rating_comment"),
        "redo_flagged": bool(job.get("redo_flagged")),
        "redo_reason": job.get("redo_reason"),
    }

@router.post("/jobs/{job_id}/quality/rating")
async def rate_job(job_id: str, body: RatingIn, user=Depends(__import__("app.routers.core", fromlist=["get_current_user"]).get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job, allow_assigned=False)  # poster/client/admin
    await db.jobs.update_one({"job_id": job_id}, {"$set": {
        "quality_rating": body.rating,
        "quality_rating_comment": body.comment,
        "quality_rated_by": user["user_id"],
        "quality_rated_at": now_utc(),
    }})
    await write_audit(user, "quality_rating", job_id, category="general", meta={"rating": body.rating})
    return {"ok": True}

@router.post("/jobs/{job_id}/quality/redo")
async def flag_redo(job_id: str, body: RedoIn, user=Depends(__import__("app.routers.core", fromlist=["get_current_user"]).get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_poster_or_admin(user, job)
    await db.jobs.update_one({"job_id": job_id}, {"$set": {
        "redo_flagged": body.flagged,
        "redo_reason": body.reason,
        "status": "needs_redo" if body.flagged else job.get("status"),
        "needs_redo": body.flagged,
    }})
    await write_audit(user, "quality_redo", job_id, meta={"reason": body.reason, "flagged": body.flagged})
    return {"ok": True, "redo_flagged": body.flagged}


class ReassignIn(BaseModel):
    cleaner_id: str
    note: str = ""

@router.post("/jobs/{job_id}/quality/reassign")
async def reassign_redo(job_id: str, body: ReassignIn, user=Depends(__import__("app.routers.core", fromlist=["get_current_user"]).get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_poster_or_admin(user, job)
    await db.jobs.update_one({"job_id": job_id}, {"$set": {
        "assigned_cleaners": [body.cleaner_id],
        "status": "pending",
        "needs_redo": True,
        "reassign_note": body.note,
        "reassigned_at": now_utc(),
        "reassigned_by": user["user_id"],
    }})
    await write_audit(user, "quality_reassign", job_id, category="ops", meta={"cleaner_id": body.cleaner_id})
    return {"ok": True, "assigned_cleaners": [body.cleaner_id], "needs_redo": True}
