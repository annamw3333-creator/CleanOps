"""Client portal — public tokenized book / reschedule / pay / tip / photos."""
from __future__ import annotations
from app.services import tenant
import uuid, secrets
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from fastapi import APIRouter, HTTPException, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from app.db import db
from app.services.audit import write_audit, now_utc
from app.config import APP_PUBLIC_URL, STRIPE_API_KEY
import stripe

router = APIRouter(tags=["client-portal"])
stripe.api_key = STRIPE_API_KEY

class PortalBookIn(BaseModel):
    title: str = "Cleaning"
    clean_type: str = "standard"
    address: str
    date: str
    start_window_from: str = "09:00"
    start_window_to: str = "11:00"
    client_name: str
    client_email: Optional[EmailStr] = None
    client_notes: str = ""
    tip_cents: int = 0

class RescheduleIn(BaseModel):
    date: str
    start_window_from: str = "09:00"
    start_window_to: str = "11:00"

class TipIn(BaseModel):
    tip_cents: int = Field(ge=0, le=50000)

class PhotoIn(BaseModel):
    kind: str = "after"  # before|after
    image_base64: str
    caption: str = ""

async def _job_by_token(token: str) -> dict:
    job = await db.jobs.find_one({"portal_token": token})
    if not job:
        raise HTTPException(status_code=404, detail="Invalid portal link")
    return job

@router.post("/portal/jobs/{job_id}/token")
async def issue_portal_token(job_id: str, request: Request):
    """Owner issues a client portal token for a job."""
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Not authenticated")
    token = auth.split(" ", 1)[1]
    sess = await db.user_sessions.find_one({"token": token})
    if not sess:
        raise HTTPException(401, "Invalid session")
    user = await db.users.find_one({"user_id": sess["user_id"]})
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    if job.get("poster_id") != user["user_id"] and not (user.get("role") == "admin" and await tenant.job_in_company(db, user, job)):
        raise HTTPException(403, "Only poster/admin can issue portal links")
    portal = job.get("portal_token") or secrets.token_urlsafe(24)
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"portal_token": portal}})
    await write_audit(user, "portal_token_issued", job_id, category="pii")
    return {"portal_token": portal, "url": f"{APP_PUBLIC_URL}/portal/{portal}"}

@router.get("/public/portal/{token}")
async def portal_get(token: str):
    job = await _job_by_token(token)
    return {
        "job_id": job["job_id"],
        "title": job.get("title"),
        "address": job.get("address"),
        "date": job.get("date"),
        "start_window_from": job.get("start_window_from"),
        "start_window_to": job.get("start_window_to"),
        "status": job.get("status"),
        "client_name": job.get("client_name"),
        "photos": job.get("quality_photos") or [],
        "rating": job.get("client_rating"),
        "tip_cents": job.get("tip_cents") or 0,
        "pay_status": job.get("portal_pay_status") or "unpaid",
        "brand": {
            "company_name": (await db.users.find_one({"user_id": job["poster_id"]} ) or {}).get("company_name") or "CleanOps",
            "company_color": (await db.users.find_one({"user_id": job["poster_id"]} ) or {}).get("company_color") or "#1A5F7A",
            "company_logo": (await db.users.find_one({"user_id": job["poster_id"]} ) or {}).get("company_logo") or "",
        },
    }

@router.post("/public/portal/{token}/reschedule")
async def portal_reschedule(token: str, body: RescheduleIn):
    job = await _job_by_token(token)
    if job.get("status") == "completed":
        raise HTTPException(400, "Completed jobs cannot be rescheduled here")
    await db.jobs.update_one({"job_id": job["job_id"]}, {"$set": {
        "date": body.date[:10],
        "start_window_from": body.start_window_from,
        "start_window_to": body.start_window_to,
        "rescheduled_via_portal": True,
    }})
    await write_audit(None, "portal_reschedule", job["job_id"], category="pii", meta=body.dict())
    return {"ok": True}

@router.post("/public/portal/{token}/tip")
async def portal_tip(token: str, body: TipIn):
    job = await _job_by_token(token)
    await db.jobs.update_one({"job_id": job["job_id"]}, {"$set": {"tip_cents": body.tip_cents}})
    await write_audit(None, "portal_tip", job["job_id"], category="money", meta={"tip_cents": body.tip_cents})
    return {"ok": True, "tip_cents": body.tip_cents}

@router.post("/public/portal/{token}/photos")
async def portal_photos(token: str, body: PhotoIn):
    job = await _job_by_token(token)
    photo = {
        "photo_id": f"ph_{uuid.uuid4().hex[:10]}",
        "kind": body.kind,
        "image_base64": body.image_base64[:2_000_000],
        "caption": body.caption,
        "uploaded_at": now_utc().isoformat(),
        "source": "client_portal",
    }
    await db.jobs.update_one({"job_id": job["job_id"]}, {"$push": {"quality_photos": photo}})
    return {"ok": True, "photo_id": photo["photo_id"]}

@router.post("/public/portal/{token}/pay")
async def portal_pay(token: str):
    """Create Stripe Checkout for job balance + tip (tokenized, no login)."""
    job = await _job_by_token(token)
    if not STRIPE_API_KEY:
        raise HTTPException(503, "Payments not configured")
    amount = int(round(float(job.get("logged_pay") or job.get("pay_rate") or 0) * 100))
    amount += int(job.get("tip_cents") or 0)
    from app.services.locale import company_locale, stripe_currency
    _poster = await db.users.find_one({"user_id": job.get("poster_id")}) or {}
    _portal_currency = stripe_currency((await company_locale(db, _poster))["country"])
    if amount < 50:
        amount = 5000  # fallback $50 hold when hours not logged yet
    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=[{
            "price_data": {
                "currency": _portal_currency,
                "product_data": {"name": f"CleanOps — {job.get('title', 'Cleaning')}"},
                "unit_amount": amount,
            },
            "quantity": 1,
        }],
        success_url=f"{APP_PUBLIC_URL}/portal/{token}?paid=1",
        cancel_url=f"{APP_PUBLIC_URL}/portal/{token}?canceled=1",
        metadata={"job_id": job["job_id"], "portal_token": token, "kind": "portal_pay"},
    )
    await db.jobs.update_one({"job_id": job["job_id"]}, {"$set": {"portal_pay_status": "checkout_open", "portal_checkout_id": session.id}})
    await write_audit(None, "portal_pay_checkout", job["job_id"], category="money")
    return {"url": session.url, "session_id": session.id}
