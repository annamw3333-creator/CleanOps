"""Twilio SMS — admin-gated + allowlisted destinations."""
from __future__ import annotations
import asyncio, logging
from typing import Optional
from ..config import (
    TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER, SMS_ALLOWLIST, ENV,
)

logger = logging.getLogger("cleanops.sms")
_twilio_client = None
if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
    try:
        from twilio.rest import Client as TwilioClient
        _twilio_client = TwilioClient(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    except Exception as e:
        logger.error(f"Twilio init failed: {e}")

def sms_configured() -> bool:
    return bool(_twilio_client and TWILIO_FROM_NUMBER)

def normalize_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return None
    p = "".join(ch for ch in phone if ch.isdigit() or ch == "+")
    if not p:
        return None
    if p.startswith("+"):
        return p
    digits = "".join(ch for ch in p if ch.isdigit())
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    return f"+{digits}"

def destination_allowed(dest: str) -> bool:
    """In production, allow any configured send; otherwise require allowlist when set."""
    if not SMS_ALLOWLIST:
        return ENV == "production"
    return dest in SMS_ALLOWLIST

async def send_sms(to: Optional[str], body: str, *, force_admin: bool = False) -> dict:
    dest = normalize_phone(to)
    if not sms_configured():
        logger.info(f"SMS SEND BLOCKED (not configured) -> {dest}: {(body or '')[:60]}")
        return {"sent": False, "reason": "not_configured"}
    if not dest:
        return {"sent": False, "reason": "no_phone"}
    if not force_admin and not destination_allowed(dest):
        logger.info(f"SMS SEND BLOCKED (not allowlisted) -> {dest}")
        return {"sent": False, "reason": "not_allowlisted"}
    try:
        msg = await asyncio.to_thread(
            lambda: _twilio_client.messages.create(to=dest, from_=TWILIO_FROM_NUMBER, body=body)
        )
        return {"sent": True, "sid": msg.sid}
    except Exception as e:
        logger.error(f"SMS send failed -> {dest}: {e}")
        return {"sent": False, "reason": str(e)}
