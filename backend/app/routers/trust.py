"""Trust & safety — audit log, client data export/delete, admin impersonation."""
from __future__ import annotations
from app.services import tenant
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr
from app.db import db
from app.services.audit import write_audit, now_utc
from app.deps.authz import assert_admin, is_admin

router = APIRouter(tags=["trust"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

class ImpersonateIn(BaseModel):
    user_id: str
    reason: str

class DeleteClientIn(BaseModel):
    client_name: str
    confirm: str  # must equal client_name

@router.get("/trust/audit")
async def trust_audit(
    category: Optional[str] = None,
    limit: int = 100,
    user=Depends(_cu),
):
    if user.get("role") not in ("admin", "company_owner", "owner_cleaner"):
        raise HTTPException(403, "Not authorized")
    q: dict = {}
    if user.get("role") == "admin":
        q["actor_id"] = {"$in": await tenant.company_member_ids(db, user)}
    else:
        q["actor_id"] = user["user_id"]
    if category:
        q["category"] = category
    rows = await db.audit_log.find(q).sort("created_at", -1).to_list(min(limit, 500))
    for r in rows:
        r.pop("_id", None)
    return rows

@router.get("/trust/clients/{client_name}/export")
async def export_client_data(client_name: str, user=Depends(_cu)):
    if user.get("role") not in ("admin", "company_owner", "owner_cleaner"):
        raise HTTPException(403, "Not authorized")
    q_jobs = {"client_name": client_name, **(await tenant.company_job_filter(db, user))}
    jobs = await db.jobs.find(q_jobs).to_list(2000)
    for j in jobs:
        j.pop("_id", None)
        # strip large binaries from export summary? keep for GDPR completeness but truncate photos
        if j.get("quality_photos"):
            j["quality_photos"] = [{"photo_id": p.get("photo_id"), "kind": p.get("kind"), "caption": p.get("caption")} for p in j["quality_photos"]]
    prof = await db.client_profiles.find_one({"owner_id": {"$in": await tenant.company_member_ids(db, user)}, "client_name": client_name})
    if prof:
        prof.pop("_id", None)
    await write_audit(user, "client_data_export", client_name, category="pii")
    return {"client_name": client_name, "profile": prof, "jobs": jobs}

@router.post("/trust/clients/delete")
async def delete_client_data(body: DeleteClientIn, user=Depends(_cu)):
    if body.confirm != body.client_name:
        raise HTTPException(400, "confirm must match client_name")
    if user.get("role") not in ("admin", "company_owner", "owner_cleaner"):
        raise HTTPException(403, "Not authorized")
    q = {"client_name": body.client_name, **(await tenant.company_job_filter(db, user))}
    # Anonymize rather than hard-delete financial history
    res = await db.jobs.update_many(q, {"$set": {
        "client_name": "[deleted]",
        "client_notes": "",
        "client_phone": "",
        "address": "[redacted]",
        "pii_deleted_at": now_utc(),
    }})
    await db.client_profiles.delete_many({"client_name": body.client_name, "owner_id": {"$in": await tenant.company_member_ids(db, user)}})
    await write_audit(user, "client_data_delete", body.client_name, category="pii", meta={"modified": res.modified_count})
    return {"ok": True, "anonymized_jobs": res.modified_count}

@router.post("/trust/impersonate")
async def impersonate(body: ImpersonateIn, request: Request, user=Depends(_cu)):
    assert_admin(user)
    if not body.reason or len(body.reason) < 5:
        raise HTTPException(400, "reason required")
    target = await db.users.find_one({"user_id": body.user_id})
    if not target:
        raise HTTPException(404, "User not found")
    if not await tenant.user_in_company(db, user, target):
        raise HTTPException(403, "Impersonation is limited to your own company")
    import secrets
    from datetime import timedelta
    token = secrets.token_urlsafe(32)
    await db.user_sessions.insert_one({
        "session_token": token,  # field used by get_current_user + unique index
        "expires_at": now_utc() + timedelta(hours=1),  # impersonation is short-lived
        "user_id": target["user_id"],
        "impersonated_by": user["user_id"],
        "impersonation_reason": body.reason,
        "created_at": now_utc(),
    })
    await write_audit(user, "admin_impersonate", body.user_id, category="admin", request=request, meta={"reason": body.reason})
    return {"token": token, "user_id": target["user_id"], "email": target.get("email"), "impersonation": True}
