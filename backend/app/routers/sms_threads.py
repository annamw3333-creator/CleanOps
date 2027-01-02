"""2-way SMS job threads with templates + audit log."""
from __future__ import annotations
import uuid
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from app.db import db
from app.services.sms import send_sms, normalize_phone
from app.services.audit import write_audit, now_utc
from app.deps.authz import assert_job_access, is_admin, is_owner_role

router = APIRouter(tags=["sms-threads"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

TEMPLATES = {
    "on_the_way": "Hi {client_name}, your CleanOps cleaner is on the way for {title} at {time}.",
    "running_late": "Hi {client_name}, we're running a bit late for {title}. New ETA soon — thank you!",
    "completed": "Hi {client_name}, your clean at {address} is complete. Thanks for choosing CleanOps!",
    "reminder": "Reminder: CleanOps visit for {title} on {date} between {time}. Reply STOP to opt out.",
}

class SmsSendIn(BaseModel):
    to: Optional[str] = None
    template: Optional[str] = None
    body: Optional[str] = None

class SmsInboundIn(BaseModel):
    From: str
    Body: str
    To: Optional[str] = None

@router.get("/sms/templates")
async def list_templates(user=Depends(_cu)):
    return [{"key": k, "body": v} for k, v in TEMPLATES.items()]

@router.get("/jobs/{job_id}/sms")
async def job_sms_thread(job_id: str, user=Depends(_cu)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job)
    msgs = await db.sms_messages.find({"job_id": job_id}).sort("created_at", 1).to_list(500)
    for m in msgs:
        m.pop("_id", None)
    return {"job_id": job_id, "messages": msgs}

@router.post("/jobs/{job_id}/sms")
async def send_job_sms(job_id: str, body: SmsSendIn, user=Depends(_cu)):
    if not (is_owner_role(user) or is_admin(user)):
        raise HTTPException(403, "SMS send is owner/admin only")
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job)
    to = body.to
    if not to:
        # look up client profile phone
        prof = await db.client_profiles.find_one({"owner_id": job["poster_id"], "client_name": job.get("client_name")})
        to = (prof or {}).get("phone") or job.get("client_phone")
    from app.services.locale import company_locale
    dest = normalize_phone(to, (await company_locale(db, user))["country"])
    if not dest:
        raise HTTPException(400, "No destination phone")
    text = body.body
    if body.template:
        tpl = TEMPLATES.get(body.template)
        if not tpl:
            raise HTTPException(400, "Unknown template")
        text = tpl.format(
            client_name=job.get("client_name") or "there",
            title=job.get("title") or "your cleaning",
            time=f"{job.get('start_window_from')}–{job.get('start_window_to')}",
            address=job.get("address") or "",
            date=job.get("date") or "",
        )
    if not text:
        raise HTTPException(400, "body or template required")
    result = await send_sms(dest, text)
    doc = {
        "message_id": f"sms_{uuid.uuid4().hex[:10]}",
        "job_id": job_id,
        "direction": "outbound",
        "to": dest,
        "body": text,
        "result": result,
        "sent_by": user["user_id"],
        "template": body.template,
        "created_at": now_utc(),
    }
    await db.sms_messages.insert_one(doc)
    await write_audit(user, "sms_outbound", job_id, category="pii", meta={"to": dest, "sent": result.get("sent")})
    doc.pop("_id", None)
    return doc

@router.post("/sms/inbound")
async def sms_inbound(request: Request):
    """Twilio webhook for inbound SMS — matched to job threads by phone."""
    form = await request.form()
    frm = normalize_phone(form.get("From"))
    body = form.get("Body") or ""
    # find recent job with matching client phone
    job = await db.jobs.find_one({"client_phone": frm}, sort=[("created_at", -1)])
    if not job:
        prof = await db.client_profiles.find_one({"phone": frm})
        if prof:
            job = await db.jobs.find_one({"client_name": prof.get("client_name"), "poster_id": prof.get("owner_id")}, sort=[("created_at", -1)])
    job_id = (job or {}).get("job_id")
    doc = {
        "message_id": f"sms_{uuid.uuid4().hex[:10]}",
        "job_id": job_id,
        "direction": "inbound",
        "from": frm,
        "body": body,
        "created_at": now_utc(),
    }
    await db.sms_messages.insert_one(doc)
    await write_audit(None, "sms_inbound", job_id or "", category="pii", meta={"from": frm})
    return {"ok": True}
