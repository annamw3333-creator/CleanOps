"""Signed Stripe webhook + customer portal."""
from __future__ import annotations
from typing import Optional
import logging
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
import stripe
from app.config import STRIPE_API_KEY, STRIPE_WEBHOOK_SECRET, APP_PUBLIC_URL
from app.db import db
from app.services.audit import write_audit

router = APIRouter(tags=["billing"])
logger = logging.getLogger("cleanops.billing")
stripe.api_key = STRIPE_API_KEY

class PortalIn(BaseModel):
    return_url: Optional[str] = None

async def _auth_user(request: Request) -> dict:
    auth = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = auth.split(" ", 1)[1]
    sess = await db.user_sessions.find_one({"token": token})
    if not sess:
        raise HTTPException(status_code=401, detail="Invalid session")
    user = await db.users.find_one({"user_id": sess["user_id"]})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user

@router.post("/billing/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    if not STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=503, detail="STRIPE_WEBHOOK_SECRET not configured")
    try:
        event = stripe.Webhook.construct_event(payload, sig, STRIPE_WEBHOOK_SECRET)
    except Exception as e:
        logger.error(f"webhook signature failed: {e}")
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    etype = event["type"]
    data = event["data"]["object"]
    await db.stripe_events.update_one(
        {"event_id": event["id"]},
        {"$set": {"event_id": event["id"], "type": etype, "created_at": event.get("created"), "payload_type": etype}},
        upsert=True,
    )

    if etype in ("checkout.session.completed", "customer.subscription.updated", "invoice.paid"):
        meta = data.get("metadata") or {}
        user_id = meta.get("user_id") or data.get("client_reference_id")
        tier = meta.get("tier")
        customer = data.get("customer")
        sub_id = data.get("subscription") if str(etype).startswith("checkout") else data.get("id")
        if user_id and tier:
            updates = {"tier": tier, "stripe_customer_id": customer, "stripe_subscription_id": sub_id}
            if tier == "founding":
                updates["founding_member"] = True
            await db.users.update_one({"user_id": user_id}, {"$set": updates})
            await write_audit({"user_id": user_id}, "stripe_webhook_tier", f"{etype} -> {tier}", category="money", meta={"event_id": event["id"]})
    elif etype in ("customer.subscription.deleted", "invoice.payment_failed"):
        customer = data.get("customer")
        if customer:
            await db.users.update_one(
                {"stripe_customer_id": customer},
                {"$set": {"tier": "free", "founding_member": False}},
            )
            await write_audit(None, "stripe_webhook_downgrade", etype, category="money", meta={"customer": customer})

    return {"received": True}

@router.post("/billing/portal")
async def customer_portal(body: PortalIn, request: Request):
    user = await _auth_user(request)
    cust = user.get("stripe_customer_id")
    if not cust:
        raise HTTPException(status_code=400, detail="No Stripe customer on file — subscribe first")
    if not STRIPE_API_KEY:
        raise HTTPException(status_code=503, detail="Stripe not configured")
    session = stripe.billing_portal.Session.create(
        customer=cust,
        return_url=body.return_url or f"{APP_PUBLIC_URL}/subscription",
    )
    await write_audit(user, "stripe_portal", category="money")
    return {"url": session.url}
