"""Company-wide Shout Outs bulletin — recognition posts with staff tags."""
from __future__ import annotations
import uuid
from typing import List, Optional, Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import db
from app.deps.authz import (
    company_id_for, is_full_access, is_admin, assert_full_access,
)
from app.services.audit import write_audit, now_utc

router = APIRouter(tags=["shoutouts"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

ALLOWED_POST_ROLES = {
    "cleaner", "manager", "district_manager", "business_owner",
    "company_owner", "owner_cleaner", "admin", "client",
}


def _can_post(user: dict) -> bool:
    return user.get("role") in ALLOWED_POST_ROLES or is_full_access(user)


def _company_id(user: dict) -> str:
    cid = company_id_for(user)
    if not cid:
        raise HTTPException(400, "No company associated with this account")
    return cid


class ShoutOutIn(BaseModel):
    body: str = Field(min_length=1, max_length=500)
    tagged_user_ids: List[str] = Field(default_factory=list, max_length=20)
    visibility: Literal["company"] = "company"


@router.get("/shoutouts/staff-directory")
async def staff_directory(user=Depends(_cu)):
    """Staff picker for @tags — same-company users (cleaners + management)."""
    cid = _company_id(user)
    q = {
        "$or": [
            {"user_id": cid},
            {"employer_id": cid},
            {"company_id": cid},
        ],
        "role": {"$in": [
            "cleaner", "manager", "district_manager", "business_owner",
            "company_owner", "owner_cleaner", "admin",
        ]},
    }
    rows = await db.users.find(q, {
        "user_id": 1, "name": 1, "role": 1, "avatar": 1, "email": 1, "_id": 0,
    }).to_list(500)
    # Dedupe by user_id
    seen = set()
    out = []
    for r in rows:
        uid = r.get("user_id")
        if uid and uid not in seen:
            seen.add(uid)
            out.append({
                "user_id": uid,
                "name": r.get("name") or r.get("email") or uid,
                "role": r.get("role"),
                "avatar": r.get("avatar") or "",
            })
    out.sort(key=lambda x: (x.get("name") or "").lower())
    return {"staff": out, "company_id": cid}


@router.get("/shoutouts")
async def list_shoutouts(
    limit: int = Query(30, ge=1, le=100),
    company_id: Optional[str] = None,
    user=Depends(_cu),
):
    cid = _company_id(user)
    if company_id and company_id != cid and not is_admin(user):
        raise HTTPException(403, "Not your company")
    target = company_id or cid
    rows = await db.shoutouts.find({"company_id": target, "deleted": {"$ne": True}}).sort(
        "created_at", -1
    ).to_list(limit)
    # Resolve display names for tags
    tag_ids = set()
    for r in rows:
        tag_ids.update(r.get("tagged_user_ids") or [])
        if r.get("author_id"):
            tag_ids.add(r["author_id"])
    umap = {}
    if tag_ids:
        for u in await db.users.find({"user_id": {"$in": list(tag_ids)}}, {"user_id": 1, "name": 1, "role": 1, "_id": 0}).to_list(500):
            umap[u["user_id"]] = u
    out = []
    for r in rows:
        r.pop("_id", None)
        r["author_name"] = (umap.get(r.get("author_id")) or {}).get("name") or r.get("author_name") or "Someone"
        r["tagged"] = [
            {"user_id": tid, "name": (umap.get(tid) or {}).get("name") or tid}
            for tid in (r.get("tagged_user_ids") or [])
        ]
        out.append(r)
    return {"shoutouts": out, "company_id": target}


@router.post("/shoutouts")
async def create_shoutout(body: ShoutOutIn, user=Depends(_cu)):
    if not _can_post(user):
        raise HTTPException(403, "Not allowed to post shout outs")
    cid = _company_id(user)
    text = (body.body or "").strip()
    if not text:
        raise HTTPException(400, "Body required")
    # Validate tags belong to same company
    tagged = []
    for tid in body.tagged_user_ids or []:
        u = await db.users.find_one({"user_id": tid})
        if not u:
            continue
        if company_id_for(u) != cid and u.get("user_id") != cid and not is_admin(user):
            continue
        tagged.append(tid)
    doc = {
        "shoutout_id": f"so_{uuid.uuid4().hex[:12]}",
        "company_id": cid,
        "author_id": user["user_id"],
        "author_name": user.get("name") or user.get("email"),
        "author_role": user.get("role"),
        "body": text[:500],
        "tagged_user_ids": tagged,
        "visibility": body.visibility,
        "created_at": now_utc(),
        "deleted": False,
    }
    await db.shoutouts.insert_one(doc)
    # In-app notification stub for tagged users
    for tid in tagged:
        await db.notifications.insert_one({
            "notification_id": f"n_{uuid.uuid4().hex[:10]}",
            "user_id": tid,
            "type": "shoutout_tag",
            "title": "You were shouted out!",
            "body": f"{doc['author_name']} recognized you: {text[:80]}",
            "shoutout_id": doc["shoutout_id"],
            "read": False,
            "created_at": now_utc(),
        })
    await write_audit(user, "shoutout_create", doc["shoutout_id"], category="ops", meta={"tagged": tagged})
    doc.pop("_id", None)
    doc["tagged"] = [{"user_id": t, "name": t} for t in tagged]
    # fill names
    if tagged:
        for u in await db.users.find({"user_id": {"$in": tagged}}, {"user_id": 1, "name": 1, "_id": 0}).to_list(50):
            for item in doc["tagged"]:
                if item["user_id"] == u["user_id"]:
                    item["name"] = u.get("name") or u["user_id"]
    return doc


@router.delete("/shoutouts/{shoutout_id}")
async def delete_shoutout(shoutout_id: str, user=Depends(_cu)):
    row = await db.shoutouts.find_one({"shoutout_id": shoutout_id})
    if not row or row.get("deleted"):
        raise HTTPException(404, "Shout out not found")
    cid = _company_id(user)
    if row.get("company_id") != cid and not is_admin(user):
        raise HTTPException(403, "Not your company")
    is_author = row.get("author_id") == user["user_id"]
    if not is_author and not is_full_access(user) and not is_admin(user):
        raise HTTPException(403, "Only the author or a manager can delete")
    await db.shoutouts.update_one({"shoutout_id": shoutout_id}, {"$set": {
        "deleted": True,
        "deleted_at": now_utc(),
        "deleted_by": user["user_id"],
    }})
    await write_audit(user, "shoutout_delete", shoutout_id, category="ops")
    return {"ok": True, "shoutout_id": shoutout_id}
