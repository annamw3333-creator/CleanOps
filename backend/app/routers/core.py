"""Core CleanOps routes (patched migration of server.py)."""
from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Header, Request
from dotenv import load_dotenv
from motor.motor_asyncio import AsyncIOMotorClient
import os, logging, uuid, hashlib, hmac, secrets, math
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional, Literal, Dict, Any
from datetime import datetime, timezone, timedelta
import httpx, stripe, asyncio, resend
from tax_data import PROVINCES, PAY_FREQUENCIES, compute_paystub, TAX_YEAR

from app.services.trial_admin import process_trial_admin
from app.services.self_serve_trial import process_self_serve_trial, new_trial_fields
from app.services import tenant
from app.services import locale as locale_svc
from app.services.account_access import access_expired, assert_access_not_expired, assert_password_change_not_required, start_access_window_if_needed
from app.config import (
    ADMIN_EMAIL, ADMIN_EMAILS, SESSION_TTL_DAYS, ALLOW_GUEST_LOGIN, ALLOW_EMERGENT_OAUTH, APP_PUBLIC_URL,
    STRIPE_API_KEY, STRIPE_WEBHOOK_SECRET, STRIPE_SUCCESS_URL, STRIPE_CANCEL_URL,
    RESEND_FROM, EMERGENT_SESSION_URL, FOUNDING_LIMIT, PLANS, CLEANER_JOB_CAPS, WEEKDAYS,
    SMS_ALLOWLIST, GEOFENCE_RADIUS_M, ENV,
)
from app.db import db, client

api_router = APIRouter()
logger = logging.getLogger("cleanops")
stripe.api_key = STRIPE_API_KEY or os.environ.get("STRIPE_API_KEY", "")
resend.api_key = os.environ.get("RESEND_API_KEY", "")
RESEND_FROM = os.environ.get("RESEND_FROM", RESEND_FROM)
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "")
_twilio_client = None
if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
    try:
        from twilio.rest import Client as TwilioClient
        _twilio_client = TwilioClient(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    except Exception as e:
        logger.error(f"Twilio init failed: {e}")


def sms_configured() -> bool:
    return bool(_twilio_client and TWILIO_FROM_NUMBER)

def normalize_phone(phone: Optional[str], country: Optional[str] = None) -> Optional[str]:
    """Best-effort E.164. Assumes North American (+1) when no country code given."""
    if not phone:
        return None
    p = "".join(ch for ch in phone if ch.isdigit() or ch == "+")
    if not p:
        return None
    if p.startswith("+"):
        return p
    from app.services.locale import to_e164
    return to_e164(phone, country)

async def send_sms(to: Optional[str], body: str, *, bypass_allowlist: bool = False, country: Optional[str] = None) -> dict:
    """Send an SMS via Twilio. Gracefully no-ops when not configured. Respects SMS_ALLOWLIST when set."""
    dest = normalize_phone(to, country)
    if not sms_configured():
        logging.getLogger(__name__).info(f"SMS SEND BLOCKED (not configured) -> {dest}: {(body or '')[:60]}")
        return {"sent": False, "reason": "not_configured"}
    if not dest:
        return {"sent": False, "reason": "no_phone"}
    if SMS_ALLOWLIST and not bypass_allowlist and dest not in SMS_ALLOWLIST:
        logging.getLogger(__name__).info(f"SMS SEND BLOCKED (not allowlisted) -> {dest}")
        return {"sent": False, "reason": "not_allowlisted"}
    try:
        msg = await asyncio.to_thread(
            lambda: _twilio_client.messages.create(to=dest, from_=TWILIO_FROM_NUMBER, body=body)
        )
        return {"sent": True, "sid": msg.sid}
    except Exception as e:
        logging.getLogger(__name__).error(f"SMS send failed -> {dest}: {e}")
        return {"sent": False, "reason": str(e)}

# Phased pricing (amounts in cents). Checkout charges the FIRST phase price; a Stripe
# subscription schedule then auto-steps through the remaining phases. months=None => final ongoing phase.
FOUNDING_LIMIT = 10
PLANS: dict = {
    "founding": [(1000, 1), (2999, None)],                 # $10 first month, then $29.99/mo for life
    "professional": [(1000, 1), (2999, 3), (9900, None)],  # $10 -> $29.99 x3 -> $99/mo
    "enterprise": [(18900, None)],                         # flat $189/mo
}
_price_cache: dict = {}

async def get_price_id(amount: int, currency: str = "usd") -> str:
    """Look up or create the monthly price for `amount` (minor units) in `currency`.
    Same price numbers in every supported currency (usd, cad, gbp, eur, aud, nzd)."""
    currency = (currency or "usd").lower()
    cache_key = (amount, currency)
    if cache_key in _price_cache:
        return _price_cache[cache_key]
    # Keep the original USD lookup key so existing USD prices are reused.
    lookup = f"cleanops_monthly_{amount}" if currency == "usd" else f"cleanops_monthly_{amount}_{currency}"
    existing = stripe.Price.list(lookup_keys=[lookup], limit=1)
    if existing.data and (existing.data[0].currency or "").lower() == currency:
        _price_cache[cache_key] = existing.data[0].id
        return existing.data[0].id
    product = stripe.Product.create(name=f"CleanOps {amount/100:.2f} {currency.upper()}/mo")
    price = stripe.Price.create(
        product=product.id, unit_amount=amount, currency=currency,
        recurring={"interval": "month"}, lookup_key=lookup,
    )
    _price_cache[cache_key] = price.id
    return price.id

async def founding_spots_taken() -> int:
    return await db.users.count_documents({"founding_member": True})

# Marketplace visibility caps for INDEPENDENT cleaners (None = unlimited).
CLEANER_JOB_CAPS = {"free": 5, "founding": 25, "professional": 50, "enterprise": None}

def is_employer_cleaner(user: dict) -> bool:
    """A cleaner whose login was created by an employer — locked to that employer's jobs."""
    return user.get("account_origin") == "employer" and bool(user.get("employer_id"))

def needs_docs(user: dict) -> bool:
    """Cleaners must upload a resume + proof of insurance before taking jobs."""
    return user.get("role") in ("cleaner", "owner_cleaner") and not (user.get("resume_base64") and user.get("insurance_base64"))

def job_cap(user: dict):
    return CLEANER_JOB_CAPS.get(user.get("tier", "free"), 5)

async def ensure_admin(user: dict) -> dict:
    """Elevate ONLY when ADMIN_EMAIL env is configured and matches. No silent auto-enterprise."""
    if not user or not ADMIN_EMAILS:
        return user
    if (user.get("email") or "").lower() in ADMIN_EMAILS and (user.get("role") != "admin" or user.get("tier") != "enterprise"):
        await db.users.update_one({"user_id": user["user_id"]}, {"$set": {"role": "admin", "tier": "enterprise"}})
        user["role"] = "admin"
        user["tier"] = "enterprise"
    return user

def with_perks(u: dict) -> dict:
    tier = u.get("tier", "free")
    u["ads_enabled"] = (tier == "free" and u.get("role") != "admin")
    if u.get("role") in ("cleaner", "owner_cleaner"):
        u["docs_complete"] = bool(u.get("resume_base64")) and bool(u.get("insurance_base64"))
        u["profile_complete"] = (bool(u.get("experience_summary")) and len(u.get("portfolio", [])) >= 10
                                 and len(u.get("availability", [])) >= 1 and u["docs_complete"])
    else:
        u["docs_complete"] = True
        u["profile_complete"] = True
    u["theme_accent"] = u.get("company_color") or "#1A5F7A"
    u["company_logo"] = u.get("company_logo", "")
    return u

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

def job_weekday(date_str: str):
    try:
        return WEEKDAYS[datetime.strptime(date_str[:10], "%Y-%m-%d").weekday()]
    except Exception:
        return None

def availability_fit(user: dict, job: dict):
    """Returns (ok, reason). True if the cleaner is available for the job's day AND its start window
    fits within one of their available time windows (or they're available all day)."""
    wd = job_weekday(job.get("date", ""))
    if not wd:
        return True, ""
    sched = user.get("availability_schedule") or {}
    avail = user.get("availability", [])
    if not sched:
        # legacy day-only availability
        if avail and wd not in avail:
            return False, f"not available on {wd}"
        return True, ""
    day = sched.get(wd)
    if not day:
        return False, f"not available on {wd}"
    if day.get("mode") == "all":
        return True, ""
    jf, jt = job.get("start_window_from"), job.get("start_window_to")
    if not jf or not jt:
        return True, ""
    for w in day.get("windows", []):
        if w.get("from", "") <= jf and w.get("to", "") >= jt:
            return True, ""
    return False, f"the {jf}\u2013{jt} start window is outside your {wd} hours"

async def completed_count(cid: str) -> int:
    return await db.jobs.count_documents({"assigned_cleaners": cid, "status": "completed"})

async def completed_counts(ids: list) -> dict:
    """Batch version of completed_count — one aggregation for many cleaner ids."""
    ids = list({i for i in ids if i})
    if not ids:
        return {}
    rows = await db.jobs.aggregate([
        {"$match": {"assigned_cleaners": {"$in": ids}, "status": "completed"}},
        {"$unwind": "$assigned_cleaners"},
        {"$match": {"assigned_cleaners": {"$in": ids}}},
        {"$group": {"_id": "$assigned_cleaners", "count": {"$sum": 1}}},
    ]).to_list(len(ids) + 10)
    return {r["_id"]: r["count"] for r in rows}

async def users_map(ids: list) -> dict:
    """Fetch many users in a single $in query, keyed by user_id."""
    ids = list({i for i in ids if i})
    if not ids:
        return {}
    docs = await db.users.find({"user_id": {"$in": ids}}).to_list(len(ids) + 10)
    return {u["user_id"]: u for u in docs}

COMPANY_PALETTE = ["#1A5F7A", "#2B7043", "#D4AF37", "#9C5FB5", "#C1666B", "#3A7CA5", "#E08A3C", "#4D9078"]

def company_color(poster_id: Optional[str], custom: Optional[str] = None) -> str:
    """Owner-picked brand color, else a stable auto color derived from the poster id."""
    if custom:
        return custom
    if not poster_id:
        return COMPANY_PALETTE[0]
    return COMPANY_PALETTE[sum(ord(c) for c in poster_id) % len(COMPANY_PALETTE)]

# ---------------- Helpers ----------------
def now_utc():
    return datetime.now(timezone.utc)

def iso(dt):
    return dt.isoformat() if isinstance(dt, datetime) else dt

import bcrypt
from base64 import b64encode

def _bcrypt_input(pw: str) -> bytes:
    """bcrypt only uses the first 72 bytes; pre-hash longer passwords so nothing is silently dropped."""
    raw = pw.encode("utf-8")
    if len(raw) <= 72:
        return raw
    return b64encode(hashlib.sha256(raw).digest())

def _validate_password_policy(pw: str) -> None:
    min_len = int(os.environ.get("PASSWORD_MIN_LENGTH", "10"))
    if not pw or len(pw) < min_len:
        raise HTTPException(status_code=400, detail=f"Password must be at least {min_len} characters")
    if not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        raise HTTPException(status_code=400, detail="Password must include letters and numbers")

def hash_password(pw: str) -> str:
    return bcrypt.hashpw(_bcrypt_input(pw), bcrypt.gensalt(rounds=12)).decode()

def _is_legacy_hash(stored: str) -> bool:
    return bool(stored) and not stored.startswith("$2")

def _verify_legacy(pw: str, stored: str) -> bool:
    try:
        salt, h = stored.split("$")
        return hmac.compare_digest(hashlib.sha256((salt + pw).encode()).hexdigest(), h)
    except Exception:
        return False

def verify_password(pw: str, stored: str) -> bool:
    if not stored:
        return False
    if _is_legacy_hash(stored):
        return _verify_legacy(pw, stored)
    try:
        return bcrypt.checkpw(_bcrypt_input(pw), stored.encode())
    except Exception:
        return False

def clean(doc: dict) -> dict:
    if not doc:
        return doc
    doc.pop("_id", None)
    doc.pop("password_hash", None)
    return doc

# ---------------- Simple in-memory rate limiting & upload caps ----------------
# CAVEAT: in-memory only — with multiple uvicorn workers each process has its own
# buckets (effective limit ≈ workers × limit). Use Redis for shared limits at scale.
from collections import defaultdict
_rate_buckets: dict = defaultdict(list)

def rate_limit(key: str, limit: int, window_sec: int) -> bool:
    """Sliding-window limiter. Returns False when the key has exceeded `limit` hits in `window_sec`."""
    now = datetime.now(timezone.utc).timestamp()
    bucket = _rate_buckets[key]
    cutoff = now - window_sec
    while bucket and bucket[0] < cutoff:
        bucket.pop(0)
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True

from app.services.rate_limit import client_ip  # noqa: E402  (shared, proxy-aware)

async def audit(actor: Optional[dict], action: str, detail: str = "",
                request: Optional[Request] = None, target: Optional[str] = None):
    """Lightweight security/audit trail. Best-effort; never breaks the request."""
    try:
        await db.audit_log.insert_one({
            "audit_id": f"aud_{uuid.uuid4().hex[:10]}",
            "actor_id": (actor or {}).get("user_id"),
            "actor_email": (actor or {}).get("email"),
            "actor_role": (actor or {}).get("role"),
            "action": action, "detail": detail, "target": target,
            "ip": client_ip(request), "created_at": now_utc(),
        })
    except Exception:
        pass

# Cap a single base64 field (~8M chars ≈ 6MB decoded) to prevent DB-bloat DoS.
MAX_DOC_CHARS = 8_000_000
def _too_big(val) -> bool:
    return isinstance(val, str) and len(val) > MAX_DOC_CHARS

PRIVILEGED_PROFILE_FIELDS = {"role", "tier", "account_origin", "employer_id", "founding_member",
                             "user_id", "email", "password_hash", "avg_rating", "review_count"}

# ---------------- Checklist templates ----------------
PHOTO_ITEMS = [
    {"id": "under_sink", "label": "Under kitchen sink", "photo": True},
    {"id": "inside_fridge", "label": "Inside fridge / freezer", "photo": True},
    {"id": "under_furniture", "label": "Under couches & beds", "photo": True},
    {"id": "full_bathroom", "label": "Full bathroom photo", "photo": True},
    {"id": "full_kitchen", "label": "Full kitchen photo", "photo": True},
]
TASK_ITEMS = {
    "standard": ["Dust all surfaces", "Vacuum & mop floors", "Clean & sanitize bathrooms", "Wipe kitchen counters", "Empty trash bins"],
    "deep": ["Dust all surfaces", "Vacuum & mop floors", "Deep scrub bathrooms", "Clean inside appliances", "Baseboards & vents", "Wipe walls & doors", "Empty trash bins"],
    "airbnb": ["Strip & remake beds", "Restock amenities", "Vacuum & mop floors", "Sanitize bathrooms", "Clean kitchen & dishes", "Stage & final walkthrough"],
    "move_out": ["Empty & wipe all cabinets/drawers", "Clean inside all appliances", "Deep scrub bathrooms & descale", "Clean inside windows & tracks", "Baseboards, doors & light switches", "Spot-clean walls & remove marks", "Vacuum & mop all floors", "Remove all trash & debris", "Final walkthrough photos"],
}

DEFAULT_PHOTO_LABELS = [p["label"] for p in PHOTO_ITEMS]

async def build_checklist(clean_type: str, owner_id: Optional[str] = None):
    task_labels = TASK_ITEMS.get(clean_type, TASK_ITEMS["standard"])
    photo_labels = DEFAULT_PHOTO_LABELS
    if owner_id:
        tmpl = await db.checklist_templates.find_one({"owner_id": owner_id, "clean_type": clean_type})
        if tmpl:
            task_labels = tmpl.get("tasks", task_labels) or task_labels
            photo_labels = tmpl.get("photos", photo_labels)
    tasks = [{"id": f"task_{i}", "label": t, "photo": False, "done": False, "photo_base64": None}
             for i, t in enumerate(task_labels)]
    photos = [{"id": f"photo_{i}", "label": lbl, "photo": True, "done": False, "photo_base64": None}
              for i, lbl in enumerate(photo_labels)]
    return tasks + photos

async def geocode_address(address: str):
    """Best-effort geocoding via OpenStreetMap Nominatim (no API key)."""
    if not address:
        return None
    try:
        async with httpx.AsyncClient(timeout=8) as hc:
            r = await hc.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": address, "format": "json", "limit": 1},
                headers={"User-Agent": "AutoAbodes/1.0"},
            )
        if r.status_code == 200 and r.json():
            d = r.json()[0]
            return float(d["lat"]), float(d["lon"])
    except Exception:
        pass
    return None

# ---------------- Models ----------------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str
    name: str
    role: Literal["cleaner", "company_owner", "client", "owner_cleaner"] = "client"
    country: Optional[str] = None
    timezone: Optional[str] = None
    company_name: Optional[str] = None

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class GoogleIn(BaseModel):
    session_id: str
    role: Optional[Literal["cleaner", "company_owner", "client"]] = None

class ProfileIn(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    bio: Optional[str] = None
    avatar: Optional[str] = None
    qualifications: Optional[List[str]] = None
    hourly_rate: Optional[float] = None
    auto_accept: Optional[bool] = None
    experience_summary: Optional[str] = None
    portfolio: Optional[List[str]] = None
    availability: Optional[List[str]] = None
    availability_schedule: Optional[Dict[str, Any]] = None
    resume_base64: Optional[str] = None
    resume_name: Optional[str] = None
    insurance_base64: Optional[str] = None
    insurance_name: Optional[str] = None
    company_color: Optional[str] = None
    company_name: Optional[str] = None
    company_logo: Optional[str] = None

class SubscriptionIn(BaseModel):
    tier: Literal["free", "founding", "professional", "enterprise"]

class JobIn(BaseModel):
    title: str
    clean_type: Literal["standard", "deep", "airbnb", "move_out"] = "standard"
    address: str
    latitude: float
    longitude: float
    date: str
    start_window_from: str
    start_window_to: str
    estimated_duration: float
    client_name: str
    client_phone: Optional[str] = ""
    client_notes: Optional[str] = ""
    manager_notes: Optional[str] = ""
    required_qualifications: List[str] = []
    pay_rate: float = 0

class MessageIn(BaseModel):
    text: str

class ReviewIn(BaseModel):
    cleaner_id: str
    rating: int = Field(ge=1, le=5)
    comment: Optional[str] = ""

class JobStatusIn(BaseModel):
    status: Literal["pending", "in_progress", "completed", "cancelled"]

class ConversationIn(BaseModel):
    participant_id: str

class TeamIn(BaseModel):
    name: str

class TeamMemberIn(BaseModel):
    cleaner_id: str
    reason: Optional[str] = None

# ---------------- Auth dependency ----------------
async def get_current_user(request: Request, authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    token = authorization.split(" ", 1)[1]
    session = await db.user_sessions.find_one({"session_token": token})
    if not session:
        raise HTTPException(status_code=401, detail="Invalid session")
    exp = session.get("expires_at")
    if isinstance(exp, datetime):
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now_utc():
            raise HTTPException(status_code=401, detail="Session expired")
    user = await db.users.find_one({"user_id": session["user_id"]})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if access_expired(user):
        await db.user_sessions.delete_many({"user_id": user["user_id"]})
        assert_access_not_expired(user)
    assert_password_change_not_required(user, request.url.path)
    return user

async def create_session(user_id: str, token: Optional[str] = None) -> str:
    token = token or secrets.token_urlsafe(32)
    await db.user_sessions.insert_one({
        "session_token": token,
        "user_id": user_id,
        "created_at": now_utc(),
        "expires_at": now_utc() + timedelta(days=SESSION_TTL_DAYS),
    })
    return token

# ---------------- Auth routes ----------------
@api_router.post("/auth/register")
async def register(body: RegisterIn, request: Request):
    _validate_password_policy(body.password)
    if not rate_limit(f"register:{client_ip(request)}", limit=8, window_sec=3600):
        raise HTTPException(status_code=429, detail="Too many sign-up attempts. Please try again later.")
    if await db.users.find_one({"email": body.email.lower()}):
        raise HTTPException(status_code=409, detail="Email already registered")
    user_id = f"user_{uuid.uuid4().hex[:12]}"
    doc = {
        "user_id": user_id,
        "email": body.email.lower(),
        "name": body.name,
        "role": body.role,
        "password_hash": await asyncio.to_thread(hash_password, body.password),
        "phone": "", "bio": "", "avatar": "",
        "qualifications": [], "hourly_rate": 0, "auto_accept": False,
        "experience_summary": "", "portfolio": [], "availability": [],
        "tier": "free",
        "account_origin": "independent",
        "created_at": now_utc(),
    }
    doc["company_id"] = user_id  # a self-serve sign-up starts its own company
    country = locale_svc.normalize_country(body.country) or locale_svc.country_for_timezone(body.timezone) or locale_svc.DEFAULT_COUNTRY
    doc["country"] = country
    doc["timezone"] = body.timezone if locale_svc.valid_timezone(body.timezone) else locale_svc.COUNTRIES[country]["default_timezone"]
    if body.company_name and body.company_name.strip():
        doc["company_name"] = body.company_name.strip()[:120]
    doc.update(new_trial_fields(doc["created_at"]))  # free 10-day trial, full access, no card
    await db.users.insert_one(doc)
    doc = await ensure_admin(doc)
    doc = await process_self_serve_trial(db, doc)
    doc = await locale_svc.attach_locale(db, doc)
    token = await create_session(user_id)
    await audit(doc, "register", f"role={body.role}", request)
    return {"token": token, "user": with_perks(clean(dict(doc)))}

@api_router.post("/auth/login")
async def login(body: LoginIn, request: Request):
    email_key = body.email.lower()
    if not rate_limit(f"login:{client_ip(request)}", limit=20, window_sec=300):
        raise HTTPException(status_code=429, detail="Too many login attempts. Please wait a minute and try again.")
    # Per-account limit stops distributed password guessing against one email
    if not rate_limit(f"login_email:{email_key}", limit=10, window_sec=900):
        raise HTTPException(status_code=429, detail="Too many login attempts for this account. Please wait and try again.")
    user = await db.users.find_one({"email": email_key})
    # bcrypt is CPU-heavy: run off the event loop so one login can't stall other requests
    ok = bool(user and user.get("password_hash")) and await asyncio.to_thread(
        verify_password, body.password, user["password_hash"]
    )
    if not ok:
        await audit({"email": body.email.lower()}, "login_failed", body.email.lower(), request)
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    if access_expired(user):
        await audit(user, "login_blocked_expired", request=request)
        assert_access_not_expired(user)
    if _is_legacy_hash(user["password_hash"]):
        await db.users.update_one({"user_id": user["user_id"]}, {"$set": {"password_hash": hash_password(body.password)}})
    user = await ensure_admin(user)
    user = await process_trial_admin(db, user)
    user = await process_self_serve_trial(db, user)
    user = await start_access_window_if_needed(db, user)
    token = await create_session(user["user_id"])
    await audit(user, "login", request=request)
    out = with_perks(clean(dict(user)))
    must_change = bool(user.get("must_change_password"))
    out["must_change_password"] = must_change
    out = await locale_svc.attach_locale(db, out)
    return {"token": token, "user": out, "must_change_password": must_change}

@api_router.post("/auth/google")
async def google_auth(body: GoogleIn, request: Request):
    if not ALLOW_EMERGENT_OAUTH:
        raise HTTPException(status_code=403, detail="Emergent/demo OAuth is disabled. Configure real OAuth or set ALLOW_EMERGENT_OAUTH=true for demos only.")
    async with httpx.AsyncClient() as hc:
        r = await hc.get(EMERGENT_SESSION_URL, headers={"X-Session-ID": body.session_id})
    if r.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid Google session")
    data = r.json()
    email = data["email"].lower()
    existing = await db.users.find_one({"email": email})
    if existing:
        user_id = existing["user_id"]
        doc = existing
    else:
        user_id = f"user_{uuid.uuid4().hex[:12]}"
        doc = {
            "user_id": user_id, "email": email, "name": data.get("name", email),
            "role": body.role or "client", "password_hash": None,
            "phone": "", "bio": "", "avatar": data.get("picture", ""),
            "qualifications": [], "hourly_rate": 0, "auto_accept": False,
            "experience_summary": "", "portfolio": [], "availability": [],
            "tier": "free",
            "account_origin": "independent",
            "created_at": now_utc(),
        }
        await db.users.insert_one(doc)
    doc = await ensure_admin(doc)
    token = await create_session(user_id, data.get("session_token"))
    return {"token": token, "user": with_perks(clean(dict(doc)))}

@api_router.post("/auth/guest")
async def guest_login():
    """Demo guest login — DISABLED by default (ALLOW_GUEST_LOGIN=false).
    Never falls back to an arbitrary company_owner (prevents owner-session hijack).
    """
    if not ALLOW_GUEST_LOGIN:
        raise HTTPException(status_code=403, detail="Guest/demo login is disabled")
    # Only the dedicated seeded demo owner — never first company_owner
    user = await db.users.find_one({"email": "owner@cleanops.demo"})
    if not user:
        user = await db.users.find_one({"email": "owner@abodeops.com", "demo": True})
    if not user:
        raise HTTPException(status_code=404, detail="Demo account unavailable — run seed_demo.py")
    # Do NOT call ensure_admin on guest sessions
    token = await create_session(user["user_id"])
    return {"token": token, "user": with_perks(clean(dict(user))), "guest": True}

@api_router.get("/auth/me")
async def me(user=Depends(get_current_user)):
    user = await ensure_admin(user)
    user = await process_trial_admin(db, user)
    user = await process_self_serve_trial(db, user)
    out = with_perks(clean(dict(user)))
    # Cleaners inherit their employer's brand (accent + logo) so the whole company matches.
    if out.get("role") == "cleaner" and out.get("employer_id"):
        emp = await db.users.find_one({"user_id": out["employer_id"]})
        if emp:
            out["theme_accent"] = emp.get("company_color") or out["theme_accent"]
            out["company_logo"] = emp.get("company_logo") or out.get("company_logo", "")
    out = await locale_svc.attach_locale(db, out)
    return {"user": out}

@api_router.post("/subscription/upgrade")
async def upgrade_subscription(body: SubscriptionIn, user=Depends(get_current_user)):
    # Paid tiers may ONLY be granted through the verified Stripe checkout flow (see /billing/*).
    # This endpoint is limited to self-service cancellation (downgrade to free).
    if body.tier != "free" and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Paid plans are activated through secure checkout")
    updates = {"tier": body.tier}
    if body.tier == "free":
        updates["founding_member"] = False
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
    await audit(user, "subscription_change", f"tier={body.tier}")
    updated = await db.users.find_one({"user_id": user["user_id"]})
    return {"user": with_perks(clean(dict(updated)))}

# ---------------- Billing helpers ----------------
async def setup_subscription_schedule(subscription_id: str, tier: str, currency: str = "usd"):
    """After first payment, attach a Stripe subscription schedule that auto-steps prices."""
    phases_def = PLANS.get(tier) or []
    if len(phases_def) <= 1 or not subscription_id:
        return  # flat plan (enterprise) — no schedule needed
    try:
        sched = stripe.SubscriptionSchedule.create(from_subscription=subscription_id)
        phases = []
        for amount, months in phases_def:
            pid = await get_price_id(amount, currency)
            ph = {"items": [{"price": pid, "quantity": 1}], "proration_behavior": "none"}
            if months is not None:
                ph["duration"] = {"interval": "month", "interval_count": months}
            phases.append(ph)
        stripe.SubscriptionSchedule.modify(sched.id, end_behavior="release", phases=phases)
    except Exception as e:
        logger.error(f"subscription schedule setup failed: {e}")

async def send_renewal_reminder(user: dict, starts_on: str) -> bool:
    if not resend.api_key:
        return False
    try:
        resend.Emails.send({
            "from": RESEND_FROM,
            "to": [user["email"]],
            "subject": "Heads up: your CleanOps Professional rate changes soon",
            "html": f"""
              <div style="font-family:Arial,sans-serif;color:#0A192F">
                <h2>Hi {user.get('name','there')},</h2>
                <p>Thanks for growing with <b>CleanOps</b>! This is a friendly reminder that your
                Professional plan moves to the standard <b>$99/month</b> rate starting <b>{starts_on}</b>.</p>
                <p>No action needed — your unlimited users and every feature stay exactly the same.
                You can cancel anytime from your profile.</p>
                <p style="color:#6B7280">— The CleanOps Team</p>
              </div>
            """,
        })
        return True
    except Exception as e:
        logger.error(f"renewal reminder email failed: {e}")
        return False

async def send_due_reminders():
    if not resend.api_key:
        return
    soon = now_utc() + timedelta(days=7)
    cursor = db.users.find({
        "tier": "professional",
        "renewal_reminder_sent": {"$ne": True},
        "pro_99_starts_at": {"$lte": soon, "$gte": now_utc()},
    })
    async for u in cursor:
        starts = u.get("pro_99_starts_at")
        label = starts.strftime("%B %d, %Y") if isinstance(starts, datetime) else "soon"
        if await send_renewal_reminder(u, label):
            await db.users.update_one({"user_id": u["user_id"]}, {"$set": {"renewal_reminder_sent": True}})

async def reminder_loop():
    while True:
        try:
            await send_due_reminders()
        except Exception as e:
            logger.error(f"reminder_loop error: {e}")
        await asyncio.sleep(6 * 3600)

async def send_cleaner_reminders():
    """Text cleaners about cleans happening tomorrow, and about missed start times today."""
    if not sms_configured():
        return
    now = now_utc()
    today = now.strftime("%Y-%m-%d")
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    jobs = await db.jobs.find({"status": {"$in": ["pending", "in_progress"]},
                               "assigned_cleaners.0": {"$exists": True}}).to_list(1000)
    for j in jobs:
        d = (j.get("date") or "")[:10]
        cids = j.get("assigned_cleaners", [])
        umap = await users_map(cids)
        ct = (j.get("clean_type") or "standard").replace("_", " ")
        poster = j.get("poster_name", "CleanOps")
        _pl = await locale_svc.company_locale(db, (await db.users.find_one({"user_id": j.get("poster_id")})) or {})
        _country = _pl["country"]
        try:
            from zoneinfo import ZoneInfo
            _local_now = now.astimezone(ZoneInfo(_pl["timezone"]))
            today = _local_now.strftime("%Y-%m-%d")
            tomorrow = (_local_now + timedelta(days=1)).strftime("%Y-%m-%d")
        except Exception:
            pass
        if d == tomorrow and not j.get("sms_upcoming_sent"):
            for cid in cids:
                c = umap.get(cid)
                if c and c.get("phone"):
                    await send_sms(c["phone"], f"Reminder: you have a {ct} clean tomorrow at {j.get('start_window_from','')} — {j.get('address','')}. — {poster}", country=_country)
            await db.jobs.update_one({"job_id": j["job_id"]}, {"$set": {"sms_upcoming_sent": True}})
        if d == today and j.get("status") == "pending" and not j.get("checked_in_at") and not j.get("sms_missed_sent"):
            to_t = j.get("start_window_to")
            start_dt = None
            try:
                start_dt = datetime.strptime(f"{d} {to_t}", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(_pl["timezone"])).astimezone(timezone.utc)
            except Exception:
                pass
            if start_dt and now > start_dt + timedelta(minutes=15):
                for cid in cids:
                    c = umap.get(cid)
                    if c and c.get("phone"):
                        await send_sms(c["phone"], f"Heads up: your {ct} clean at {j.get('address','')} was due to start by {to_t} and hasn't been checked in. Please update the client. — {poster}", country=_country)
                await db.jobs.update_one({"job_id": j["job_id"]}, {"$set": {"sms_missed_sent": True}})

async def sms_reminder_loop():
    while True:
        try:
            await send_cleaner_reminders()
        except Exception as e:
            logger.error(f"sms_reminder_loop error: {e}")
        await asyncio.sleep(30 * 60)

class CheckoutIn(BaseModel):
    tier: Literal["founding", "professional", "enterprise"]
    redirect_url: str

@api_router.get("/billing/founding-status")
async def founding_status():
    taken = await founding_spots_taken()
    return {"taken": taken, "limit": FOUNDING_LIMIT, "spots_left": max(0, FOUNDING_LIMIT - taken)}

@api_router.post("/billing/checkout")
async def create_checkout(body: CheckoutIn, user=Depends(get_current_user)):
    if not stripe.api_key:
        raise HTTPException(status_code=503, detail="Billing not configured")
    if body.tier == "founding" and await founding_spots_taken() >= FOUNDING_LIMIT:
        raise HTTPException(status_code=409, detail="Founding Partner spots are all claimed")
    intro_amount = PLANS[body.tier][0][0]
    currency = locale_svc.stripe_currency((await locale_svc.company_locale(db, user))["country"])
    price_id = await get_price_id(intro_amount, currency)
    session = stripe.checkout.Session.create(
        mode="subscription",
        line_items=[{"price": price_id, "quantity": 1}],
        success_url=f"{body.redirect_url}?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{body.redirect_url}?canceled=1",
        customer_email=user["email"],
        metadata={"user_id": user["user_id"], "tier": body.tier},
        subscription_data={"metadata": {"user_id": user["user_id"], "tier": body.tier}},
    )
    await db.payment_transactions.update_one(
        {"stripe_session_id": session.id},
        {"$setOnInsert": {
            "stripe_session_id": session.id, "user_id": user["user_id"],
            "tier": body.tier, "amount": intro_amount, "currency": currency,
            "status": "pending", "created_at": now_utc(),
        }},
        upsert=True,
    )
    return {"checkout_url": session.url, "session_id": session.id}

@api_router.get("/billing/status/{session_id}")
async def billing_status(session_id: str, user=Depends(get_current_user)):
    if not stripe.api_key:
        raise HTTPException(status_code=503, detail="Billing not configured")
    s = stripe.checkout.Session.retrieve(session_id)
    txn = await db.payment_transactions.find_one({"stripe_session_id": session_id})
    if txn and txn.get("user_id") != user["user_id"]:
        raise HTTPException(status_code=403, detail="Not your checkout session")
    paid = s.payment_status == "paid"
    if paid and txn and txn.get("status") != "paid":
        tier = (s.metadata or {}).get("tier") or (txn or {}).get("tier")
        await db.payment_transactions.update_one(
            {"stripe_session_id": session_id, "status": {"$ne": "paid"}},
            {"$set": {"status": "paid", "subscription_id": s.subscription, "updated_at": now_utc()}},
        )
        if tier:
            updates: dict = {"tier": tier}
            if tier == "founding":
                updates["founding_member"] = True
            if tier == "professional":
                # $99 rate begins after month 1 ($10) + months 2-4 ($29.99) ≈ 4 months in
                updates["pro_99_starts_at"] = now_utc() + timedelta(days=120)
                updates["renewal_reminder_sent"] = False
            await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
            await setup_subscription_schedule(s.subscription, tier, (txn or {}).get("currency") or "usd")
    updated = await db.users.find_one({"user_id": user["user_id"]})
    return {"payment_status": s.payment_status, "paid": paid, "user": with_perks(clean(dict(updated)))}

class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str

@api_router.post("/auth/change-password")
async def change_password(body: ChangePasswordIn, request: Request, user=Depends(get_current_user)):
    """Signed-in password change. Also satisfies a forced change (must_change_password)."""
    if not rate_limit(f"chpw:{user['user_id']}", limit=10, window_sec=900):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")
    stored = user.get("password_hash") or ""
    if not stored or not await asyncio.to_thread(verify_password, body.current_password, stored):
        await audit(user, "password_change_failed", request=request)
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    _validate_password_policy(body.new_password)
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="New password must be different from the current password")
    new_hash = await asyncio.to_thread(hash_password, body.new_password)
    await db.users.update_one({"user_id": user["user_id"]},
                              {"$set": {"password_hash": new_hash, "must_change_password": False,
                                        "password_changed_at": now_utc()}})
    # Sign out other sessions; keep the one making this request.
    auth = request.headers.get("authorization") or ""
    current = auth.split(" ", 1)[1] if auth.lower().startswith("bearer ") else None
    await db.user_sessions.delete_many({"user_id": user["user_id"], "session_token": {"$ne": current}})
    await audit(user, "password_changed", request=request)
    updated = await db.users.find_one({"user_id": user["user_id"]})
    return {"ok": True, "must_change_password": False, "user": with_perks(clean(dict(updated)))}

@api_router.post("/auth/logout")
async def logout(authorization: Optional[str] = Header(None)):
    if authorization and authorization.startswith("Bearer "):
        await db.user_sessions.delete_one({"session_token": authorization.split(" ", 1)[1]})
    return {"ok": True}

@api_router.put("/profile")
async def update_profile(body: ProfileIn, user=Depends(get_current_user)):
    updates = {k: v for k, v in body.dict().items() if v is not None and k not in PRIVILEGED_PROFILE_FIELDS}
    for f in ("resume_base64", "insurance_base64", "avatar", "company_logo"):
        if _too_big(updates.get(f)):
            raise HTTPException(status_code=413, detail="That file is too large (max ~6MB). Please upload a smaller file.")
    if updates.get("company_logo") and not str(updates["company_logo"]).startswith("data:image/"):
        raise HTTPException(status_code=400, detail="Logo must be an image")
    if isinstance(updates.get("company_name"), str) and len(updates["company_name"]) > 120:
        updates["company_name"] = updates["company_name"][:120]
    if "portfolio" in updates:
        if len(updates["portfolio"]) > 25:
            raise HTTPException(status_code=400, detail="You can upload at most 25 photos")
        if any(_too_big(p) for p in updates["portfolio"]):
            raise HTTPException(status_code=413, detail="One of those photos is too large (max ~6MB each).")
    if body.availability_schedule is not None:
        # keep day-level availability in sync with the detailed schedule (days that have any availability)
        updates["availability"] = list(body.availability_schedule.keys())
    if updates:
        await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
    updated = await db.users.find_one({"user_id": user["user_id"]})
    return {"user": with_perks(clean(dict(updated)))}

@api_router.get("/geocode")
async def geocode(address: str, user=Depends(get_current_user)):
    coords = await geocode_address(address)
    if not coords:
        raise HTTPException(status_code=404, detail="Could not locate that address")
    return {"latitude": coords[0], "longitude": coords[1]}

@api_router.get("/users")
async def list_users(user=Depends(get_current_user)):
    member_ids = await tenant.company_member_ids(db, user)
    users = await db.users.find({"user_id": {"$ne": user["user_id"], "$in": member_ids}}).to_list(200)
    counts = await completed_counts([u["user_id"] for u in users if u["role"] in ("cleaner", "owner_cleaner")])
    result = []
    for u in users:
        result.append({"user_id": u["user_id"], "name": u["name"], "role": u["role"], "avatar": u.get("avatar", ""),
                       "completed_count": counts.get(u["user_id"], 0)})
    return result

@api_router.get("/users/{user_id}")
async def get_public_user(user_id: str, user=Depends(get_current_user)):
    u = await db.users.find_one({"user_id": user_id})
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    return {
        "user_id": u["user_id"], "name": u["name"], "role": u["role"], "avatar": u.get("avatar", ""),
        "bio": u.get("bio", ""), "experience_summary": u.get("experience_summary", ""),
        "portfolio": u.get("portfolio", []), "qualifications": u.get("qualifications", []),
        "hourly_rate": u.get("hourly_rate", 0), "availability": u.get("availability", []),
        "availability_schedule": u.get("availability_schedule", {}),
        "completed_count": await completed_count(user_id), "member_since": iso(u.get("created_at")),
        "onboarding_pct": await onboarding_pct(user_id),
    }

class PayrollIn(BaseModel):
    province: str
    hourly_rate: float
    hours_per_week: float
    pay_frequency: Literal["weekly", "biweekly", "semimonthly", "monthly"] = "biweekly"
    worker_type: Literal["employee", "freelancer", "subcontractor"] = "employee"

@api_router.get("/payroll/provinces")
async def payroll_provinces(user=Depends(get_current_user)):
    return {"tax_year": TAX_YEAR,
            "provinces": [{"code": k, "name": v["name"]} for k, v in sorted(PROVINCES.items(), key=lambda x: x[1]["name"])],
            "pay_frequencies": list(PAY_FREQUENCIES.keys())}

@api_router.post("/payroll/calculate")
async def payroll_calculate(body: PayrollIn, user=Depends(get_current_user)):
    try:
        return compute_paystub(body.province, body.hourly_rate, body.hours_per_week, body.pay_frequency, body.worker_type)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# ---------------- Jobs ----------------
async def enrich_job(job: dict):
    job = clean(dict(job))
    job.pop("cleaner_locations", None)  # live locations are private; exposed only via /fleet/live to the poster
    cids = job.get("assigned_cleaners", [])
    umap = await users_map(cids + [job.get("poster_id")])
    poster = umap.get(job.get("poster_id"))
    job["company_color"] = company_color(job.get("poster_id"), poster.get("company_color") if poster else None)
    job["company_name"] = (poster.get("company_name") or poster.get("name")) if poster else job.get("poster_name")
    counts = await completed_counts(cids)
    assigned = []
    for cid in cids:
        c = umap.get(cid)
        if c:
            assigned.append({"user_id": c["user_id"], "name": c["name"], "avatar": c.get("avatar", ""),
                             "completed_count": counts.get(cid, 0)})
    job["assigned_cleaners_info"] = assigned
    return job

async def log_activity(job: dict, kind: str, text: str):
    try:
        await db.activity.insert_one({
            "activity_id": f"act_{uuid.uuid4().hex[:10]}",
            "poster_id": job.get("poster_id"),
            "job_id": job.get("job_id"),
            "job_title": job.get("title"),
            "kind": kind, "text": text, "created_at": now_utc(),
        })
    except Exception:
        pass

def match_score(cleaner: dict, job: dict, completed: int = 0) -> int:
    score = 55
    req = set(job.get("required_qualifications", []))
    have = set(cleaner.get("qualifications", []))
    if req:
        score += int(25 * len(req & have) / len(req))
    else:
        score += 12
    wd = job_weekday(job.get("date", ""))
    avail = cleaner.get("availability", [])
    if wd and avail:
        score += 12 if wd in avail else -15
    elif avail:
        score += 6
    if cleaner.get("experience_summary"):
        score += 6
    if len(cleaner.get("portfolio", [])) >= 10:
        score += 5
    score += min(10, completed * 2)
    return max(20, min(99, score))

@api_router.post("/jobs")
async def create_job(body: JobIn, user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "client", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners or clients can post jobs")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    data = body.dict()
    coords = await geocode_address(body.address)
    if coords:
        data["latitude"], data["longitude"] = coords
    doc = {
        "job_id": job_id,
        "poster_id": user["user_id"],
        "poster_name": user["name"],
        "poster_role": user["role"],
        "company_id": tenant.company_key(user),
        **data,
        "status": "pending",
        "assigned_cleaners": [],
        "applicants": [],
        "checklist": await build_checklist(body.clean_type, user["user_id"]),
        "checklist_mandatory": await checklist_mandatory_for(body.clean_type, user["user_id"]),
        "checked_in_at": None,
        "completed_at": None,
        "logged_hours": 0,
        "created_at": now_utc(),
    }
    await db.jobs.insert_one(doc)
    await log_activity(doc, "created", f"New job posted: {body.title}")
    return await enrich_job(doc)

@api_router.get("/jobs")
async def list_jobs(scope: str = "available", status: Optional[str] = None, user=Depends(get_current_user)):
    q = {}
    if scope == "mine":
        if tenant.is_company_manager(user):
            q.update(await tenant.company_job_filter(db, user))
        else:
            q["poster_id"] = user["user_id"]
    elif scope == "assigned":
        q["assigned_cleaners"] = user["user_id"]
    elif scope == "available":
        # jobs that are pending and not yet assigned; cleaners see ones they qualify for
        q["status"] = "pending"
        q["assigned_cleaners"] = {"$size": 0}
        if is_employer_cleaner(user):
            q["poster_id"] = user["employer_id"]  # employer-onboarded cleaners only see their employer's jobs
        elif tenant.is_company_manager(user) and user["role"] != "cleaner":
            # Company admins/owners/managers only see their own company's unassigned jobs.
            q.update(await tenant.company_job_filter(db, user))
    if status:
        q["status"] = status
    jobs = await db.jobs.find(q).sort("created_at", -1).to_list(300)
    result = []
    for j in jobs:
        if scope == "available" and user["role"] in ("cleaner", "owner_cleaner"):
            req = set(j.get("required_qualifications", []))
            mine = set(user.get("qualifications", []))
            if not req.issubset(mine):
                continue
        ej = await enrich_job(j)
        if user["role"] in ("cleaner", "owner_cleaner"):
            ok, reason = availability_fit(user, j)
            ej["fits_availability"] = ok
            ej["fit_reason"] = reason
        result.append(ej)
    if scope == "available" and user["role"] in ("cleaner", "owner_cleaner") and not is_employer_cleaner(user):
        cap = job_cap(user)  # independent cleaners see a tier-limited slice of the marketplace
        if cap is not None:
            result = result[:cap]
    return result

@api_router.get("/jobs/{job_id}")
async def get_job(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    # IDOR guard: poster, assignee, applicant, or admin only (marketplace "available" list is separate)
    uid = user["user_id"]
    is_party = (
        (user.get("role") == "admin" and await tenant.job_in_company(db, user, job))
        or job.get("poster_id") == uid
        or uid in (job.get("assigned_cleaners") or [])
        or uid in (job.get("applicants") or [])
    )
    # Pending unassigned jobs remain visible to eligible cleaners browsing marketplace
    marketplace_ok = (
        job.get("status") == "pending"
        and not (job.get("assigned_cleaners") or [])
        and user.get("role") in ("cleaner", "owner_cleaner")
    )
    if is_employer_cleaner(user) and job.get("poster_id") != user["employer_id"] and uid not in (job.get("assigned_cleaners") or []):
        raise HTTPException(status_code=403, detail="This job isn't available to you")
    if not is_party and not marketplace_ok:
        raise HTTPException(status_code=403, detail="Not authorized for this job")
    enriched = await enrich_job(job)
    # attach applicant info
    apps = []
    for aid in job.get("applicants", []):
        c = await db.users.find_one({"user_id": aid})
        if c:
            cc = await completed_count(c["user_id"])
            apps.append({"user_id": c["user_id"], "name": c["name"], "avatar": c.get("avatar", ""),
                         "qualifications": c.get("qualifications", []), "hourly_rate": c.get("hourly_rate", 0),
                         "bio": c.get("bio", ""), "experience_summary": c.get("experience_summary", ""),
                         "portfolio": c.get("portfolio", []), "completed_count": cc,
                         "match_score": match_score(c, job, cc)})
    apps.sort(key=lambda a: a["match_score"], reverse=True)
    enriched["applicants_info"] = apps
    if user["role"] in ("cleaner", "owner_cleaner"):
        ok, reason = availability_fit(user, job)
        enriched["fits_availability"] = ok
        enriched["fit_reason"] = reason
    return enriched

@api_router.post("/jobs/{job_id}/apply")
async def apply_job(job_id: str, user=Depends(get_current_user)):
    if user["role"] not in ("cleaner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only cleaners can apply")
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if is_employer_cleaner(user) and job.get("poster_id") != user["employer_id"]:
        raise HTTPException(status_code=403, detail="You can only take jobs posted by your employer")
    if user["role"] in ("cleaner", "owner_cleaner") and not (user.get("experience_summary") and len(user.get("portfolio", [])) >= 10 and len(user.get("availability", [])) >= 1):
        raise HTTPException(status_code=400, detail="Complete your profile: add an experience summary, at least 10 work photos, and your availability before applying")
    if needs_docs(user):
        raise HTTPException(status_code=400, detail="Upload your resume and proof of insurance in your profile before taking jobs")
    ok, reason = availability_fit(user, job)
    if not ok:
        raise HTTPException(status_code=400, detail=f"You're {reason}. Update your availability to take this job.")
    req = set(job.get("required_qualifications", []))
    mine = set(user.get("qualifications", []))
    if not req.issubset(mine):
        raise HTTPException(status_code=403, detail="You don't meet the required qualifications")
    # auto-accept: if cleaner has auto_accept and no other applicant, assign directly
    if user.get("auto_accept") and not job.get("assigned_cleaners"):
        await db.jobs.update_one({"job_id": job_id}, {
            "$addToSet": {"assigned_cleaners": user["user_id"]},
            "$pull": {"applicants": user["user_id"]},
        })
        return {"status": "assigned", "auto_accepted": True}
    await db.jobs.update_one({"job_id": job_id}, {"$addToSet": {"applicants": user["user_id"]}})
    return {"status": "applied", "auto_accepted": False}

@api_router.post("/jobs/{job_id}/assign")
async def assign_job(job_id: str, body: TeamMemberIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or (job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job))):
        raise HTTPException(status_code=403, detail="Not authorized")
    cleaner = await db.users.find_one({"user_id": body.cleaner_id})
    ok, reason = availability_fit(cleaner, job) if cleaner else (True, "")
    if not ok:
        raise HTTPException(status_code=400, detail=f"{cleaner['name']} is {reason}")
    await db.jobs.update_one({"job_id": job_id}, {
        "$addToSet": {"assigned_cleaners": body.cleaner_id},
        "$pull": {"applicants": body.cleaner_id},
    })
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

@api_router.post("/jobs/{job_id}/unassign")
async def unassign_job(job_id: str, body: TeamMemberIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or (job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job))):
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.update_one({"job_id": job_id}, {"$pull": {"assigned_cleaners": body.cleaner_id}})
    updated = await db.jobs.find_one({"job_id": job_id})
    umap = await users_map([body.cleaner_id])
    who = (umap.get(body.cleaner_id) or {}).get("name", "A cleaner")
    reason = (body.reason or "").strip()
    # If no cleaners remain and the job isn't done/cancelled, send it back to "needs a cleaner".
    reverted = False
    if not updated.get("assigned_cleaners") and updated.get("status") in ("pending", "in_progress"):
        await db.jobs.update_one({"job_id": job_id}, {"$set": {"status": "pending"}})
        reverted = True
        updated["status"] = "pending"
    await log_activity(updated, "unassigned", f"{who} removed from {job.get('title')}" + (f" ({reason})" if reason else ""))
    out = await enrich_job(updated)
    out["reverted_to_pending"] = reverted
    return out

class AdjustHoursIn(BaseModel):
    hours: Optional[float] = None
    start_time: Optional[str] = None  # "HH:MM"
    end_time: Optional[str] = None    # "HH:MM"

@api_router.post("/jobs/{job_id}/adjust-hours")
async def adjust_hours(job_id: str, body: AdjustHoursIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job)):
        raise HTTPException(status_code=403, detail="Only the job owner can adjust worked time")
    hours = body.hours
    checked_in = None
    completed = None
    if hours is None and body.start_time and body.end_time:
        try:
            d = (job.get("date") or now_utc().strftime("%Y-%m-%d"))[:10]
            s = datetime.strptime(f"{d} {body.start_time}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            e = datetime.strptime(f"{d} {body.end_time}", "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            if e <= s:
                raise HTTPException(status_code=400, detail="End time must be after start time")
            hours = round((e - s).total_seconds() / 3600, 2)
            checked_in, completed = s, e
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="Use times like 09:00 and 13:30")
    if hours is None or hours < 0 or hours > 24:
        raise HTTPException(status_code=400, detail="Enter valid hours (0–24) or a start & end time")
    hours = round(float(hours), 2)
    pay = round(hours * job.get("pay_rate", 0), 2)
    updates = {"logged_hours": hours, "logged_pay": pay, "status": "completed",
               "hours_adjusted": True}
    if not job.get("completed_at"):
        updates["completed_at"] = completed or now_utc()
    if checked_in and not job.get("checked_in_at"):
        updates["checked_in_at"] = checked_in
    await db.jobs.update_one({"job_id": job_id}, {"$set": updates})
    updated = await db.jobs.find_one({"job_id": job_id})
    await log_activity(updated, "completed", f"{user['name']} set worked time to {hours}h on {job.get('title')}")
    return await enrich_job(updated)

@api_router.post("/jobs/{job_id}/assign-self")
async def assign_self(job_id: str, user=Depends(get_current_user)):
    """Owner/manager assigns themselves to clean their own posted job."""
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or (job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job))):
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.update_one({"job_id": job_id}, {
        "$addToSet": {"assigned_cleaners": user["user_id"]},
        "$pull": {"applicants": user["user_id"]},
    })
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

class JobRespondIn(BaseModel):
    action: Literal["accept", "decline", "info"]

@api_router.post("/jobs/{job_id}/respond")
async def respond_job(job_id: str, body: JobRespondIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="You are not assigned to this job")
    if body.action == "decline":
        await db.jobs.update_one({"job_id": job_id}, {
            "$pull": {"assigned_cleaners": user["user_id"]},
            "$set": {f"cleaner_responses.{user['user_id']}": "declined"},
        })
    else:
        status = "accepted" if body.action == "accept" else "info_requested"
        await db.jobs.update_one({"job_id": job_id}, {"$set": {f"cleaner_responses.{user['user_id']}": status}})
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

@api_router.post("/jobs/{job_id}/status")
async def set_job_status(job_id: str, body: JobStatusIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or (job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job))):
        raise HTTPException(status_code=403, detail="Not authorized")
    updates = {"status": body.status}
    if body.status == "in_progress" and not job.get("checked_in_at"):
        updates["checked_in_at"] = now_utc()
    if body.status == "completed":
        updates["completed_at"] = now_utc()
    await db.jobs.update_one({"job_id": job_id}, {"$set": updates})
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

@api_router.delete("/jobs/{job_id}")
async def delete_job(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or (job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job))):
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.delete_one({"job_id": job_id})
    await audit(user, "job_delete", job.get("title", ""), target=job_id)
    return {"ok": True}

@api_router.post("/jobs/{job_id}/checkin")
async def checkin_job(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"status": "in_progress", "checked_in_at": now_utc()}})
    await log_activity(job, "arrived", f"{user['name']} arrived on site at {job.get('title')}")
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

class ChecklistItemIn(BaseModel):
    item_id: str
    done: Optional[bool] = None
    photo_base64: Optional[str] = None

@api_router.post("/jobs/{job_id}/checklist")
async def update_checklist(job_id: str, body: ChecklistItemIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    checklist = job.get("checklist", [])
    for item in checklist:
        if item["id"] == body.item_id:
            if body.photo_base64 is not None:
                item["photo_base64"] = body.photo_base64
                item["done"] = True
            if body.done is not None:
                item["done"] = body.done
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"checklist": checklist}})
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

@api_router.post("/jobs/{job_id}/complete")
async def complete_job(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    incomplete = [i for i in job.get("checklist", []) if not i.get("done")]
    if incomplete and job.get("checklist_mandatory", True):
        raise HTTPException(status_code=400, detail=f"{len(incomplete)} checklist items incomplete")
    hours = job.get("estimated_duration", 0)
    checked_in = job.get("checked_in_at")
    if checked_in:
        if isinstance(checked_in, datetime):
            if checked_in.tzinfo is None:
                checked_in = checked_in.replace(tzinfo=timezone.utc)
            hours = round((now_utc() - checked_in).total_seconds() / 3600, 2) or job.get("estimated_duration", 0)
    pay = round(hours * job.get("pay_rate", 0), 2)
    # ---- Anomaly detection: compare against this client's usual duration for this clean type ----
    anomaly = None
    baseline = await db.jobs.find({
        "poster_id": job.get("poster_id"), "clean_type": job.get("clean_type"),
        "status": "completed", "job_id": {"$ne": job_id},
    }).to_list(300)
    prior = [b.get("logged_hours") for b in baseline if b.get("logged_hours")]
    if len(prior) >= 2 and hours:
        avg = sum(prior) / len(prior)
        if avg > 0:
            delta = (hours - avg) / avg
            if abs(delta) >= 0.30:
                anomaly = {"avg_hours": round(avg, 2), "this_hours": hours,
                           "delta_pct": abs(round(delta * 100)),
                           "direction": "longer" if delta > 0 else "shorter"}
    await db.jobs.update_one({"job_id": job_id}, {
        "$set": {"status": "completed", "completed_at": now_utc(), "logged_hours": hours, "logged_pay": pay,
                 "anomaly": anomaly,
                 "tracking": False, f"cleaner_locations.{user['user_id']}.phase": "completed",
                 f"cleaner_locations.{user['user_id']}.at": now_utc()}})
    # log to hours collection
    await db.hours_log.insert_one({
        "log_id": f"log_{uuid.uuid4().hex[:10]}", "cleaner_id": user["user_id"], "job_id": job_id,
        "job_title": job.get("title"), "hours": hours, "pay": pay, "date": now_utc(),
    })
    await log_activity(job, "completed", f"{job.get('title')} completed by {user['name']}")
    if anomaly:
        await log_activity(job, "anomaly", f"\u26a0\ufe0f {job.get('title')} took {anomaly['delta_pct']}% {anomaly['direction']} than usual ({hours}h vs {anomaly['avg_hours']}h avg)")
    # Post-clean feedback survey text to the client
    phone = job.get("client_phone") or (job.get("client_contact") or {}).get("phone")
    if phone:
        token = job.get("feedback_token") or secrets.token_urlsafe(9)
        await db.jobs.update_one({"job_id": job_id}, {"$set": {"feedback_token": token}})
        base = os.environ.get("APP_PUBLIC_URL", "").rstrip("/")
        link = f"{base}/feedback/{token}" if base else f"feedback code {token}"
        cn = job.get("client_name") or "there"
        await send_sms(phone, f"Hi {cn}, thanks for choosing {job.get('poster_name','us')}! Your {(job.get('clean_type') or 'standard').replace('_',' ')} clean is complete. We'd love your feedback: {link}", country=(await locale_svc.company_locale(db, user))["country"])
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

# ---------------- Stats ----------------
@api_router.get("/stats")
async def stats(user=Depends(get_current_user)):
    if user["role"] == "cleaner":
        logs = await db.hours_log.find({"cleaner_id": user["user_id"]}).to_list(1000)
        total_hours = round(sum(l["hours"] for l in logs), 2)
        total_pay = round(sum(l["pay"] for l in logs), 2)
        assigned = await db.jobs.count_documents({"assigned_cleaners": user["user_id"], "status": {"$ne": "completed"}})
        completed = await db.jobs.count_documents({"assigned_cleaners": user["user_id"], "status": "completed"})
        return {"total_hours": total_hours, "total_pay": total_pay, "upcoming": assigned, "completed": completed,
                "logs": [{"job_title": l["job_title"], "hours": l["hours"], "pay": l["pay"], "date": iso(l["date"])} for l in sorted(logs, key=lambda x: x["date"], reverse=True)[:20]]}
    else:
        pending = await db.jobs.count_documents({"poster_id": user["user_id"], "status": "pending"})
        in_progress = await db.jobs.count_documents({"poster_id": user["user_id"], "status": "in_progress"})
        completed = await db.jobs.count_documents({"poster_id": user["user_id"], "status": "completed"})
        return {"pending": pending, "in_progress": in_progress, "completed": completed}

# ---------------- Teams ----------------
@api_router.post("/teams")
async def create_team(body: TeamIn, user=Depends(get_current_user)):
    team_id = f"team_{uuid.uuid4().hex[:10]}"
    doc = {"team_id": team_id, "name": body.name, "owner_id": user["user_id"], "members": [], "created_at": now_utc()}
    await db.teams.insert_one(doc)
    return clean(dict(doc))

@api_router.get("/teams/mine")
async def my_teams(user=Depends(get_current_user)):
    teams = await db.teams.find({"$or": [{"owner_id": user["user_id"]}, {"members": user["user_id"]}]}).to_list(100)
    umap = await users_map([mid for t in teams for mid in t.get("members", [])])
    result = []
    for t in teams:
        members = [{"user_id": c["user_id"], "name": c["name"], "avatar": c.get("avatar", "")}
                   for mid in t.get("members", []) if (c := umap.get(mid))]
        tc = clean(dict(t))
        tc["members_info"] = members
        result.append(tc)
    return result

@api_router.post("/teams/{team_id}/members")
async def add_member(team_id: str, body: TeamMemberIn, user=Depends(get_current_user)):
    team = await db.teams.find_one({"team_id": team_id})
    if not team or team["owner_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.teams.update_one({"team_id": team_id}, {"$addToSet": {"members": body.cleaner_id}})
    return {"ok": True}

async def send_cleaner_invite(email: str, name: str, set_password_url: str) -> bool:
    """Send invite with one-time set-password link — never plaintext passwords."""
    if not resend.api_key:
        return False
    try:
        resend.Emails.send({
            "from": RESEND_FROM,
            "to": [email],
            "subject": "You've been added to CleanOps — set your password",
            "html": f"""
              <div style="font-family:Arial,sans-serif;color:#0A192F">
                <h2>Welcome to CleanOps, {name}!</h2>
                <p>Your employer set up a CleanOps account for you.</p>
                <p><a href="{set_password_url}" style="display:inline-block;background:#1A5F7A;color:#fff;padding:12px 18px;border-radius:8px;text-decoration:none;font-weight:700">Set your password</a></p>
                <p style="color:#6B7280;font-size:13px">This link is single-use and expires in 72 hours. It does not contain your password.</p>
                <p style="color:#6B7280">— The CleanOps Team</p>
              </div>
            """,
        })
        return True
    except Exception as e:
        logger.error(f"cleaner invite email failed: {e}")
        return False

class CreateCleanerIn(BaseModel):
    name: str
    email: EmailStr
    team_id: Optional[str] = None
    role: Optional[str] = "cleaner"  # cleaner | manager | district_manager
    region: Optional[str] = None
    district: Optional[str] = None
    city: Optional[str] = None
    # password removed — invite uses one-time set-password token

class SetPasswordIn(BaseModel):
    token: str
    password: str

@api_router.post("/auth/set-password")
async def set_password_with_token(body: SetPasswordIn, request: Request):
    if not rate_limit(f"setpw:{client_ip(request)}", limit=10, window_sec=900):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")
    _validate_password_policy(body.password)
    inv = await db.password_tokens.find_one({"token": body.token, "used": False})
    if not inv or inv.get("expires_at") < now_utc():
        raise HTTPException(status_code=400, detail="Invalid or expired invite token")
    await db.users.update_one({"user_id": inv["user_id"]}, {"$set": {"password_hash": hash_password(body.password)}})
    await db.password_tokens.update_one({"token": body.token}, {"$set": {"used": True, "used_at": now_utc()}})
    await audit({"user_id": inv["user_id"], "email": inv.get("email")}, "password_set_via_invite", request=request)
    return {"ok": True}

@api_router.post("/teams/create-cleaner")
async def create_cleaner(body: CreateCleanerIn, user=Depends(get_current_user)):
    """Employer creates a cleaner login. Invite email uses one-time set-password link (no plaintext password)."""
    if user["role"] not in ("company_owner", "owner_cleaner", "admin", "business_owner", "manager", "district_manager"):
        raise HTTPException(status_code=403, detail="Only management can add team members")
    if await db.users.find_one({"email": body.email.lower()}):
        raise HTTPException(status_code=409, detail="That email is already registered")
    cid = f"user_{uuid.uuid4().hex[:12]}"
    from app.services.canada_geo import validate_geo
    from app.deps.authz import normalize_role, assert_full_access, is_full_access
    if not is_full_access(user) and user.get("role") not in ("company_owner", "owner_cleaner", "business_owner", "admin", "manager", "district_manager"):
        raise HTTPException(status_code=403, detail="Management only")
    role = normalize_role(body.role or "cleaner")
    if role not in ("cleaner", "manager", "district_manager"):
        role = "cleaner"
    geo = {}
    if body.region or body.district or body.city:
        geo = validate_geo(body.region, body.district, body.city, required=True)
    doc = {
        "user_id": cid, "email": body.email.lower(), "name": body.name, "role": role,
        "password_hash": None,  # set via invite token
        "phone": "", "bio": "", "avatar": "",
        "qualifications": [], "hourly_rate": 0, "auto_accept": False,
        "experience_summary": "", "portfolio": [], "availability": [],
        "tier": "free", "account_origin": "employer", "employer_id": user["user_id"],
        "company_id": tenant.company_key(user),
        "created_at": now_utc(),
        **geo,
    }
    await db.users.insert_one(doc)
    if body.team_id:
        await db.teams.update_one({"team_id": body.team_id, "owner_id": user["user_id"]},
                                  {"$addToSet": {"members": cid}})
    token = secrets.token_urlsafe(32)
    await db.password_tokens.insert_one({
        "token": token, "user_id": cid, "email": body.email.lower(),
        "used": False, "expires_at": now_utc() + timedelta(hours=72), "created_at": now_utc(),
    })
    set_url = f"{APP_PUBLIC_URL}/auth?set_password={token}"
    email_sent = await send_cleaner_invite(body.email.lower(), body.name, set_url)
    await audit(user, "create_cleaner", body.email.lower(), target=cid)
    return {"user_id": cid, "name": body.name, "email": body.email.lower(), "role": "cleaner",
            "account_origin": "employer", "email_sent": email_sent, "invite_token_created": True}

# ---------------- Chat ----------------
@api_router.get("/conversations")
async def list_conversations(user=Depends(get_current_user)):
    convos = await db.conversations.find({"participants": user["user_id"]}).sort("updated_at", -1).to_list(100)
    umap = await users_map([next((p for p in c["participants"] if p != user["user_id"]), None) for c in convos])
    result = []
    for c in convos:
        other_id = next((p for p in c["participants"] if p != user["user_id"]), None)
        other = umap.get(other_id) if other_id else None
        cc = clean(dict(c))
        cc["other"] = {"user_id": other["user_id"], "name": other["name"], "avatar": other.get("avatar", "")} if other else None
        result.append(cc)
    return result

@api_router.post("/conversations")
async def create_conversation(body: ConversationIn, user=Depends(get_current_user)):
    existing = await db.conversations.find_one({"participants": {"$all": [user["user_id"], body.participant_id], "$size": 2}})
    if existing:
        return clean(dict(existing))
    conv_id = f"conv_{uuid.uuid4().hex[:10]}"
    doc = {"conv_id": conv_id, "participants": [user["user_id"], body.participant_id],
           "last_message": "", "created_at": now_utc(), "updated_at": now_utc()}
    await db.conversations.insert_one(doc)
    return clean(dict(doc))

@api_router.get("/conversations/{conv_id}/messages")
async def get_messages(conv_id: str, user=Depends(get_current_user)):
    conv = await db.conversations.find_one({"conv_id": conv_id})
    if not conv or user["user_id"] not in conv.get("participants", []):
        raise HTTPException(status_code=403, detail="Not a participant in this conversation")
    msgs = await db.messages.find({"conv_id": conv_id}).sort("created_at", 1).to_list(500)
    return [{"message_id": m["message_id"], "conv_id": m["conv_id"], "sender_id": m["sender_id"],
             "text": m["text"], "created_at": iso(m["created_at"])} for m in msgs]

@api_router.post("/conversations/{conv_id}/messages")
async def send_message(conv_id: str, body: MessageIn, user=Depends(get_current_user)):
    conv = await db.conversations.find_one({"conv_id": conv_id})
    if not conv or user["user_id"] not in conv.get("participants", []):
        raise HTTPException(status_code=403, detail="Not a participant in this conversation")
    msg_id = f"msg_{uuid.uuid4().hex[:10]}"
    doc = {"message_id": msg_id, "conv_id": conv_id, "sender_id": user["user_id"],
           "text": body.text, "created_at": now_utc()}
    await db.messages.insert_one(doc)
    await db.conversations.update_one({"conv_id": conv_id}, {"$set": {"last_message": body.text, "updated_at": now_utc()}})
    return {"message_id": msg_id, "conv_id": conv_id, "sender_id": user["user_id"], "text": body.text, "created_at": iso(doc["created_at"])}

@api_router.post("/jobs/{job_id}/review")
async def review_cleaner(job_id: str, body: ReviewIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or job["poster_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only the job poster can review")
    if job.get("status") != "completed":
        raise HTTPException(status_code=400, detail="You can only review completed jobs")
    if body.cleaner_id not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=400, detail="That cleaner was not assigned to this job")
    await db.reviews.update_one(
        {"job_id": job_id, "cleaner_id": body.cleaner_id, "reviewer_id": user["user_id"]},
        {
            "$set": {
                "job_title": job.get("title"),
                "reviewer_name": user["name"], "rating": body.rating,
                "comment": body.comment or "", "updated_at": now_utc(),
            },
            "$setOnInsert": {
                "review_id": f"rev_{uuid.uuid4().hex[:10]}",
                "job_id": job_id, "cleaner_id": body.cleaner_id,
                "reviewer_id": user["user_id"], "created_at": now_utc(),
            },
        },
        upsert=True,
    )
    # recompute aggregate
    revs = await db.reviews.find({"cleaner_id": body.cleaner_id}).to_list(1000)
    count = len(revs)
    avg = round(sum(r["rating"] for r in revs) / count, 1) if count else 0
    await db.users.update_one({"user_id": body.cleaner_id}, {"$set": {"avg_rating": avg, "review_count": count}})
    return {"avg_rating": avg, "review_count": count}

@api_router.get("/users/{cleaner_id}/reviews")
async def get_reviews(cleaner_id: str, user=Depends(get_current_user)):
    if user["user_id"] != cleaner_id:
        raise HTTPException(status_code=403, detail="Ratings are private to the cleaner")
    revs = await db.reviews.find({"cleaner_id": cleaner_id}).sort("created_at", -1).to_list(200)
    target = await db.users.find_one({"user_id": cleaner_id})
    return {
        "avg_rating": round((target or {}).get("avg_rating", 0), 1),
        "review_count": (target or {}).get("review_count", 0),
        "reviews": [{"review_id": r["review_id"], "reviewer_name": r["reviewer_name"], "rating": r["rating"],
                     "comment": r.get("comment", ""), "job_title": r.get("job_title", ""),
                     "created_at": iso(r["created_at"])} for r in revs],
    }

@api_router.get("/")
async def root():
    return {"message": "CleanOps API"}

# ---------------- Onboarding & Quizzes ----------------
class QuizQuestion(BaseModel):
    q: str
    options: List[str]
    answer: int

class OnboardingItemIn(BaseModel):
    title: str
    type: Literal["document", "quiz"]
    content: Optional[str] = ""
    questions: Optional[List[QuizQuestion]] = []

@api_router.post("/onboarding")
async def create_onboarding(body: OnboardingItemIn, user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can create onboarding")
    item_id = f"ob_{uuid.uuid4().hex[:10]}"
    doc = {"item_id": item_id, "owner_id": user["user_id"], "title": body.title, "type": body.type,
           "content": body.content or "", "questions": [q.dict() for q in (body.questions or [])],
           "created_at": now_utc()}
    await db.onboarding.insert_one(doc)
    return clean(dict(doc))

@api_router.get("/onboarding")
async def list_onboarding(user=Depends(get_current_user)):
    owner_ids = await tenant.company_member_ids(db, user)
    items = await db.onboarding.find({"owner_id": {"$in": owner_ids}}).sort("created_at", 1).to_list(200)
    out = []
    for it in items:
        it = clean(dict(it))
        prog = await db.onboarding_progress.find_one({"cleaner_id": user["user_id"], "item_id": it["item_id"]})
        it["completed"] = bool(prog and prog.get("completed"))
        it["score"] = prog.get("score") if prog else None
        it["total"] = prog.get("total") if prog else None
        # hide answers from non-owners
        if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
            for q in it.get("questions", []):
                q.pop("answer", None)
        out.append(it)
    return out

class OnboardingCompleteIn(BaseModel):
    answers: Optional[List[int]] = []

@api_router.post("/onboarding/{item_id}/complete")
async def complete_onboarding(item_id: str, body: OnboardingCompleteIn, user=Depends(get_current_user)):
    item = await db.onboarding.find_one({"item_id": item_id})
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    score = total = None
    if item["type"] == "quiz":
        qs = item.get("questions", [])
        total = len(qs)
        score = sum(1 for i, q in enumerate(qs) if i < len(body.answers) and body.answers[i] == q.get("answer"))
    await db.onboarding_progress.update_one(
        {"cleaner_id": user["user_id"], "item_id": item_id},
        {"$set": {"cleaner_id": user["user_id"], "item_id": item_id, "completed": True,
                  "score": score, "total": total, "updated_at": now_utc()}},
        upsert=True)
    return {"completed": True, "score": score, "total": total}

async def onboarding_pct(cleaner_id: str) -> int:
    total = await db.onboarding.count_documents({})
    if not total:
        return 0
    done = len(await db.onboarding_progress.find({"cleaner_id": cleaner_id, "completed": True}).to_list(500))
    return round(done / total * 100)

# ---------------- Client feedback link ----------------
@api_router.post("/jobs/{job_id}/feedback-link")
async def create_feedback_link(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or (job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job))):
        raise HTTPException(status_code=403, detail="Not authorized")
    token = job.get("feedback_token") or secrets.token_urlsafe(9)
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"feedback_token": token}})
    return {"token": token}

@api_router.get("/public/feedback/{token}")
async def public_feedback_get(token: str):
    job = await db.jobs.find_one({"feedback_token": token})
    if not job:
        raise HTTPException(status_code=404, detail="Invalid link")
    cleaners = []
    for cid in job.get("assigned_cleaners", []):
        c = await db.users.find_one({"user_id": cid})
        if c:
            cleaners.append(c["name"])
    return {"job_title": job.get("title"), "address": job.get("address"), "date": job.get("date"),
            "cleaners": cleaners, "submitted": bool(job.get("client_feedback"))}

class PublicFeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: Optional[str] = ""
    client_name: Optional[str] = ""

@api_router.post("/public/feedback/{token}")
async def public_feedback_post(token: str, body: PublicFeedbackIn):
    job = await db.jobs.find_one({"feedback_token": token})
    if not job:
        raise HTTPException(status_code=404, detail="Invalid link")
    await db.jobs.update_one({"job_id": job["job_id"]}, {"$set": {"client_feedback": {
        "rating": body.rating, "comment": body.comment or "", "client_name": body.client_name or "Client",
        "created_at": iso(now_utc())}}})
    await log_activity(job, "feedback", f"Client left {body.rating}★ feedback on {job.get('title')}")
    return {"ok": True}

# ---------------- Client list ----------------
def freq_label(count: int, span_days: int) -> str:
    if count <= 1:
        return "One-time"
    interval = span_days / (count - 1) if count > 1 else 0
    if interval <= 0:
        return "Recurring"
    if interval <= 10:
        return "Weekly"
    if interval <= 20:
        return "Bi-weekly"
    if interval <= 45:
        return "Monthly"
    return "Occasional"

class ClientNotesIn(BaseModel):
    key: str
    phone: Optional[str] = None
    email: Optional[str] = None
    notes: Optional[str] = None

@api_router.get("/clients")
async def list_clients(user=Depends(get_current_user)):
    is_cleaner = user["role"] == "cleaner"
    groups: dict = {}
    if is_cleaner:
        jobs = await db.jobs.find({"assigned_cleaners": user["user_id"]}).to_list(2000)
        for j in jobs:
            key = j.get("poster_id") or (j.get("poster_name") or "Client")
            groups.setdefault(key, {"name": j.get("poster_name", "Client"), "jobs": []})["jobs"].append(j)
    else:
        jobs = await db.jobs.find(await tenant.company_job_filter(db, user)).to_list(2000)
        for j in jobs:
            name = (j.get("client_name") or "Client").strip() or "Client"
            groups.setdefault(name.lower(), {"name": name, "jobs": []})["jobs"].append(j)

    # Prefetch all users referenced across client groups in ONE query (avoids N+1 in the loop)
    _all_ids = {cid for g in groups.values() for j in g["jobs"] for cid in j.get("assigned_cleaners", [])}
    _all_ids |= {k for k in groups.keys() if isinstance(k, str)}
    umap = await users_map(list(_all_ids))
    result = []
    for key, g in groups.items():
        gjobs = g["jobs"]
        count = len(gjobs)
        created = sorted([j.get("created_at") for j in gjobs if j.get("created_at")])
        first = created[0] if created else None
        valid_dates = []
        for j in gjobs:
            ds = j.get("date")
            if ds:
                try:
                    valid_dates.append(datetime.strptime(ds[:10], "%Y-%m-%d"))
                except Exception:
                    pass
        span_days = (max(valid_dates) - min(valid_dates)).days if len(valid_dates) >= 2 else 0
        clean_types: dict = {}
        addresses = set()
        cleaner_ids = set()
        for j in gjobs:
            ct = j.get("clean_type", "standard")
            clean_types[ct] = clean_types.get(ct, 0) + 1
            if j.get("address"):
                addresses.add(j["address"])
            for cid in j.get("assigned_cleaners", []):
                cleaner_ids.add(cid)
        primary_type = max(clean_types, key=clean_types.get) if clean_types else "standard"
        cleaners = [umap[cid]["name"] for cid in cleaner_ids if cid in umap]
        prof = await db.client_profiles.find_one({"owner_id": user["user_id"], "key": str(key)})
        # for cleaners, contact info comes from the poster user record if available
        contact_phone = (prof or {}).get("phone", "")
        contact_email = (prof or {}).get("email", "")
        if is_cleaner and not contact_phone:
            poster = await db.users.find_one({"user_id": key}) if isinstance(key, str) else None
            if poster:
                contact_phone = poster.get("phone", "")
                contact_email = poster.get("email", "")
        result.append({
            "key": str(key),
            "name": g["name"],
            "job_count": count,
            "completed": sum(1 for j in gjobs if j.get("status") == "completed"),
            "member_since": iso(first),
            "frequency": freq_label(count, span_days),
            "clean_type": primary_type,
            "addresses": sorted(addresses),
            "cleaners": sorted(set(cleaners)),
            "phone": contact_phone,
            "email": contact_email,
            "notes": (prof or {}).get("notes", ""),
            "is_company": is_cleaner,
        })
    result.sort(key=lambda x: (x["job_count"], x["name"]), reverse=True)
    return result

@api_router.put("/clients/notes")
async def update_client_notes(body: ClientNotesIn, user=Depends(get_current_user)):
    updates = {k: v for k, v in {"phone": body.phone, "email": body.email, "notes": body.notes}.items() if v is not None}
    await db.client_profiles.update_one(
        {"owner_id": user["user_id"], "key": body.key},
        {"$set": {**updates, "owner_id": user["user_id"], "key": body.key, "updated_at": now_utc()}},
        upsert=True,
    )
    return {"ok": True}

# ---------------- Driver mode (Uber-style) ----------------
def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def _aware(dt):
    if isinstance(dt, datetime) and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt

class DriverStatusIn(BaseModel):
    online: bool
    latitude: Optional[float] = None
    longitude: Optional[float] = None

@api_router.post("/driver/status")
async def driver_status(body: DriverStatusIn, user=Depends(get_current_user)):
    updates = {"is_online": body.online}
    if body.online:
        updates["online_since"] = now_utc()
    if body.latitude is not None:
        updates["last_lat"] = body.latitude
    if body.longitude is not None:
        updates["last_lng"] = body.longitude
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
    return {"online": body.online}

@api_router.get("/driver/earnings")
async def driver_earnings(user=Depends(get_current_user)):
    logs = await db.hours_log.find({"cleaner_id": user["user_id"]}).to_list(2000)
    now = now_utc()
    today = week = total = 0.0
    jobs_today = 0
    for l in logs:
        d = _aware(l.get("date"))
        pay = l.get("pay", 0)
        total += pay
        if isinstance(d, datetime):
            if d.date() == now.date():
                today += pay
                jobs_today += 1
            if (now - d).days < 7:
                week += pay
    return {"today": round(today, 2), "week": round(week, 2), "total": round(total, 2),
            "jobs_today": jobs_today, "is_online": bool(user.get("is_online"))}

@api_router.get("/driver/offers")
async def driver_offers(lat: Optional[float] = None, lng: Optional[float] = None,
                        radius_km: float = 75.0, limit: int = 25, user=Depends(get_current_user)):
    if user["role"] not in ("cleaner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Driver mode is for cleaners")
    clat = lat if lat is not None else user.get("last_lat")
    clng = lng if lng is not None else user.get("last_lng")
    jobs = await db.jobs.find({"status": "pending", "assigned_cleaners": {"$size": 0},
                               **({"poster_id": user["employer_id"]} if is_employer_cleaner(user) else {})}).sort("created_at", -1).to_list(300)
    mine_quals = set(user.get("qualifications", []))
    offers = []
    for j in jobs:
        if user["user_id"] in j.get("declined_by", []):
            continue
        req = set(j.get("required_qualifications", []))
        if not req.issubset(mine_quals):
            continue
        if not availability_fit(user, j)[0]:
            continue
        dist = None
        if clat is not None and clng is not None and j.get("latitude") and j.get("longitude"):
            try:
                dist = round(haversine_km(clat, clng, j["latitude"], j["longitude"]), 1)
            except Exception:
                dist = None
            # skip jobs outside the search radius when we know the distance
            if dist is not None and dist > radius_km:
                continue
        ej = await enrich_job(j)
        ej["distance_km"] = dist
        ej["est_earnings"] = round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
        offers.append(ej)
    offers.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] if x["distance_km"] is not None else 0))
    cap = None if is_employer_cleaner(user) else job_cap(user)
    end = limit if cap is None else min(limit, cap)
    return offers[:end]

@api_router.post("/driver/decline/{job_id}")
async def driver_decline(job_id: str, user=Depends(get_current_user)):
    await db.jobs.update_one({"job_id": job_id}, {"$addToSet": {"declined_by": user["user_id"]}})
    return {"ok": True}

@api_router.post("/jobs/{job_id}/grab")
async def grab_job(job_id: str, user=Depends(get_current_user)):
    if user["role"] not in ("cleaner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only cleaners can accept jobs")
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if is_employer_cleaner(user) and job.get("poster_id") != user["employer_id"]:
        raise HTTPException(status_code=403, detail="You can only take jobs posted by your employer")
    if user["role"] in ("cleaner", "owner_cleaner") and not (user.get("experience_summary") and len(user.get("portfolio", [])) >= 10 and len(user.get("availability", [])) >= 1):
        raise HTTPException(status_code=400, detail="Complete your profile (experience, 10+ photos, availability) before accepting jobs")
    if needs_docs(user):
        raise HTTPException(status_code=400, detail="Upload your resume and proof of insurance in your profile before accepting jobs")
    if job.get("assigned_cleaners"):
        raise HTTPException(status_code=409, detail="This job was just taken by another cleaner")
    req = set(job.get("required_qualifications", []))
    if not req.issubset(set(user.get("qualifications", []))):
        raise HTTPException(status_code=403, detail="You don't meet the required qualifications")
    ok, reason = availability_fit(user, job)
    if not ok:
        raise HTTPException(status_code=400, detail=f"You're {reason}")
    res = await db.jobs.update_one(
        {"job_id": job_id, "assigned_cleaners": {"$size": 0}},
        {"$addToSet": {"assigned_cleaners": user["user_id"]}, "$pull": {"applicants": user["user_id"]},
         "$set": {f"cleaner_responses.{user['user_id']}": "accepted"}},
    )
    if res.modified_count == 0:
        raise HTTPException(status_code=409, detail="This job was just taken by another cleaner")
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

# ---------------- Live location tracking (private to job poster) ----------------
class LocationIn(BaseModel):
    latitude: float
    longitude: float

async def _set_job_location(job_id: str, user: dict, phase: str, lat=None, lng=None):
    upd = {
        f"cleaner_locations.{user['user_id']}.phase": phase,
        f"cleaner_locations.{user['user_id']}.at": now_utc(),
        f"cleaner_locations.{user['user_id']}.name": user["name"],
    }
    if lat is not None:
        upd[f"cleaner_locations.{user['user_id']}.lat"] = lat
    if lng is not None:
        upd[f"cleaner_locations.{user['user_id']}.lng"] = lng
    await db.jobs.update_one({"job_id": job_id}, {"$set": upd})

@api_router.post("/jobs/{job_id}/enroute")
async def enroute_job(job_id: str, body: LocationIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"enroute_at": now_utc(), "tracking": True}})
    await _set_job_location(job_id, user, "enroute", body.latitude, body.longitude)
    await log_activity(job, "enroute", f"{user['name']} is on the way to {job.get('title')}")
    phone = job.get("client_phone") or (job.get("client_contact") or {}).get("phone")
    if phone:
        cn = job.get("client_name") or "there"
        ct = (job.get("clean_type") or "standard").replace("_", " ")
        await send_sms(phone, f"Hi {cn}, your cleaner {user['name']} is on the way for your {ct} clean at {job.get('address','your home')}. — {job.get('poster_name','CleanOps')}", country=(await locale_svc.company_locale(db, user))["country"])
    return await enrich_job(await db.jobs.find_one({"job_id": job_id}))

@api_router.post("/jobs/{job_id}/location")
async def ping_job_location(job_id: str, body: LocationIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    existing = (job.get("cleaner_locations", {}) or {}).get(user["user_id"], {}) or {}
    phase = "on_site" if job.get("status") == "in_progress" else (existing.get("phase") or "enroute")
    await _set_job_location(job_id, user, phase, body.latitude, body.longitude)
    return {"ok": True}

@api_router.get("/fleet/live")
async def live_jobs(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "client", "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    q = await tenant.company_job_filter(db, user) if tenant.is_company_manager(user) else {"poster_id": user["user_id"]}
    q["status"] = {"$in": ["pending", "in_progress"]}
    jobs = await db.jobs.find(q).sort("created_at", -1).to_list(300)
    cutoff = now_utc() - timedelta(minutes=60)
    out = []
    for j in jobs:
        live = []
        for uid, loc in (j.get("cleaner_locations", {}) or {}).items():
            if loc.get("phase") == "completed" or loc.get("lat") is None or loc.get("lng") is None:
                continue
            at = _aware(loc.get("at"))
            if isinstance(at, datetime) and at < cutoff:
                continue
            live.append({"user_id": uid, "name": loc.get("name", "Cleaner"),
                         "latitude": loc.get("lat"), "longitude": loc.get("lng"),
                         "phase": loc.get("phase", "enroute"), "updated_at": iso(at)})
        ej = await enrich_job(j)
        ej["live_cleaners"] = live
        out.append(ej)
    return out

# ---------------- Activity feed, metrics & add-ons ----------------
@api_router.get("/activity")
async def get_activity(user=Depends(get_current_user)):
    q = await tenant.company_job_filter(db, user) if tenant.is_company_manager(user) else {"poster_id": user["user_id"]}
    acts = await db.activity.find(q).sort("created_at", -1).to_list(40)
    return [{"activity_id": a["activity_id"], "kind": a.get("kind"), "text": a.get("text"),
             "job_id": a.get("job_id"), "job_title": a.get("job_title"),
             "created_at": iso(a.get("created_at"))} for a in acts]

@api_router.get("/metrics")
async def get_metrics(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "client", "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    q = await tenant.company_job_filter(db, user) if tenant.is_company_manager(user) else {"poster_id": user["user_id"]}
    jobs = await db.jobs.find(q).to_list(3000)
    now = now_utc()
    revenue_today = 0.0
    payroll_owed = 0.0
    completed_today = 0
    completed_total = 0
    active_cleaner_ids = set()
    for j in jobs:
        if j.get("status") == "completed":
            completed_total += 1
            if not j.get("payroll_paid"):
                payroll_owed += j.get("logged_pay") or round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
            ca = _aware(j.get("completed_at"))
            if isinstance(ca, datetime) and ca.date() == now.date():
                completed_today += 1
                revenue_today += round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
        if j.get("status") in ("pending", "in_progress"):
            for cid in j.get("assigned_cleaners", []):
                active_cleaner_ids.add(cid)
    return {"revenue_today": round(revenue_today, 2), "payroll_owed": round(payroll_owed, 2),
            "active_cleaners": len(active_cleaner_ids), "completed_today": completed_today,
            "completed_total": completed_total}

class AddonIn(BaseModel):
    name: str

class PaidIn(BaseModel):
    paid: bool = True

@api_router.post("/jobs/{job_id}/mark-paid")
async def mark_paid(job_id: str, body: PaidIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["poster_id"] != user["user_id"] and not (user["role"] == "admin" and await tenant.job_in_company(db, user, job)):
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"payroll_paid": body.paid, "paid_at": now_utc() if body.paid else None}})
    return {"ok": True, "paid": body.paid}

@api_router.get("/reconcile")
async def reconcile(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    q = await tenant.company_job_filter(db, user) if tenant.is_company_manager(user) else {"poster_id": user["user_id"]}
    jobs = await db.jobs.find({**q, "status": "completed"}).to_list(3000)
    now = now_utc()
    by_cleaner: dict = {}
    revenue_by_job = []
    payroll_owed = payroll_paid = revenue_total = revenue_today = 0.0
    for j in jobs:
        rev = round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
        pay = j.get("logged_pay") or rev
        paid = bool(j.get("payroll_paid"))
        revenue_total += rev
        ca = _aware(j.get("completed_at"))
        if isinstance(ca, datetime) and ca.date() == now.date():
            revenue_today += rev
        revenue_by_job.append({"job_id": j["job_id"], "title": j.get("title"), "client_name": j.get("client_name", ""),
                               "date": j.get("date"), "completed_at": iso(ca), "revenue": rev, "pay": pay, "paid": paid})
        if paid:
            payroll_paid += pay
        else:
            payroll_owed += pay
        for cid in j.get("assigned_cleaners", []):
            g = by_cleaner.setdefault(cid, {"cleaner_id": cid, "name": "", "avatar": "", "total_owed": 0.0, "total_paid": 0.0, "jobs": []})
            g["jobs"].append({"job_id": j["job_id"], "title": j.get("title"), "date": j.get("date"),
                              "hours": j.get("logged_hours", 0), "pay": pay, "paid": paid})
            g["total_paid" if paid else "total_owed"] += pay
    for cid, g in by_cleaner.items():
        c = await db.users.find_one({"user_id": cid})
        g["name"] = c["name"] if c else "Cleaner"
        g["avatar"] = c.get("avatar", "") if c else ""
        g["total_owed"] = round(g["total_owed"], 2)
        g["total_paid"] = round(g["total_paid"], 2)
        g["jobs"].sort(key=lambda x: x.get("date") or "", reverse=True)
    cleaners = sorted(by_cleaner.values(), key=lambda x: x["total_owed"], reverse=True)
    revenue_by_job.sort(key=lambda x: x.get("completed_at") or "", reverse=True)
    return {
        "totals": {"payroll_owed": round(payroll_owed, 2), "payroll_paid": round(payroll_paid, 2),
                   "revenue_total": round(revenue_total, 2), "revenue_today": round(revenue_today, 2)},
        "payroll_by_cleaner": cleaners,
        "revenue_by_job": revenue_by_job,
    }

@api_router.post("/jobs/{job_id}/addon")
async def request_addon(job_id: str, body: AddonIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    allowed = (user["role"] == "admin" and await tenant.job_in_company(db, user, job)) or job["poster_id"] == user["user_id"] or user["user_id"] in job.get("assigned_cleaners", [])
    if not allowed:
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.update_one({"job_id": job_id}, {"$addToSet": {"addons": body.name}})
    await log_activity(job, "addon", f"{body.name} add-on requested for {job.get('title')}")
    return await enrich_job(await db.jobs.find_one({"job_id": job_id}))

# ---------------- Owner-editable checklist templates ----------------
CLEAN_TYPES = ["standard", "deep", "airbnb", "move_out"]

class ChecklistTemplateIn(BaseModel):
    clean_type: Literal["standard", "deep", "airbnb", "move_out"]
    tasks: List[str]
    photos: List[str]
    mandatory: bool = True

async def checklist_mandatory_for(clean_type: str, owner_id: Optional[str]) -> bool:
    if owner_id:
        t = await db.checklist_templates.find_one({"owner_id": owner_id, "clean_type": clean_type})
        if t:
            return bool(t.get("mandatory", True))
    return True

@api_router.get("/checklist-templates")
async def list_checklist_templates(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can manage checklists")
    out = {}
    for ct in CLEAN_TYPES:
        t = await db.checklist_templates.find_one({"owner_id": user["user_id"], "clean_type": ct})
        if t:
            out[ct] = {"tasks": t.get("tasks", []), "photos": t.get("photos", []), "mandatory": t.get("mandatory", True), "custom": True}
        else:
            out[ct] = {"tasks": TASK_ITEMS.get(ct, TASK_ITEMS["standard"]),
                       "photos": DEFAULT_PHOTO_LABELS, "mandatory": True, "custom": False}
    return out

@api_router.put("/checklist-templates")
async def save_checklist_template(body: ChecklistTemplateIn, user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can manage checklists")
    tasks = [t.strip() for t in body.tasks if t.strip()]
    photos = [p.strip() for p in body.photos if p.strip()]
    if not tasks and not photos:
        raise HTTPException(status_code=400, detail="Add at least one task or photo requirement")
    await db.checklist_templates.update_one(
        {"owner_id": user["user_id"], "clean_type": body.clean_type},
        {"$set": {"owner_id": user["user_id"], "clean_type": body.clean_type,
                  "tasks": tasks, "photos": photos, "mandatory": body.mandatory, "updated_at": now_utc()}},
        upsert=True)
    return {"ok": True, "clean_type": body.clean_type, "tasks": tasks, "photos": photos, "mandatory": body.mandatory}

@api_router.delete("/checklist-templates/{clean_type}")
async def reset_checklist_template(clean_type: str, user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can manage checklists")
    await db.checklist_templates.delete_one({"owner_id": user["user_id"], "clean_type": clean_type})
    return {"ok": True}

# ---------------- Embeddable public booking form ----------------
class PublicBookingIn(BaseModel):
    client_name: str
    email: Optional[str] = ""
    phone: Optional[str] = ""
    address: str
    date: str
    clean_type: Literal["standard", "deep", "airbnb", "move_out"] = "standard"
    notes: Optional[str] = ""

@api_router.get("/public/book/{owner_id}")
async def public_book_info(owner_id: str):
    owner = await db.users.find_one({"user_id": owner_id})
    if not owner or owner.get("role") not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=404, detail="Business not found")
    return {"owner_name": owner.get("name", "Our Team"), "clean_types": CLEAN_TYPES}

@api_router.post("/public/book/{owner_id}")
async def public_book_create(owner_id: str, body: PublicBookingIn, request: Request):
    if not rate_limit(f"book:{client_ip(request)}", limit=5, window_sec=600):
        raise HTTPException(status_code=429, detail="Too many booking requests. Please try again shortly.")
    owner = await db.users.find_one({"user_id": owner_id})
    if not owner or owner.get("role") not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=404, detail="Business not found")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    coords = await geocode_address(body.address)
    label = body.clean_type.replace("_", " ").title()
    doc = {
        "job_id": job_id, "poster_id": owner_id, "poster_name": owner.get("name", ""),
        "poster_role": owner.get("role", "company_owner"),
        "title": f"{label} clean — {body.client_name}",
        "clean_type": body.clean_type, "address": body.address,
        "latitude": coords[0] if coords else 0, "longitude": coords[1] if coords else 0,
        "date": body.date, "start_window_from": "09:00", "start_window_to": "17:00",
        "estimated_duration": 2, "client_name": body.client_name,
        "client_notes": body.notes or "", "manager_notes": "",
        "client_contact": {"email": body.email or "", "phone": body.phone or ""},
        "required_qualifications": [], "pay_rate": 0,
        "status": "pending", "assigned_cleaners": [], "applicants": [],
        "checklist": await build_checklist(body.clean_type, owner_id),
        "checklist_mandatory": await checklist_mandatory_for(body.clean_type, owner_id),
        "source": "booking_form",
        "checked_in_at": None, "completed_at": None, "logged_hours": 0,
        "created_at": now_utc(),
    }
    await db.jobs.insert_one(doc)
    await log_activity(doc, "booking", f"New online booking from {body.client_name} ({label})")
    return {"ok": True, "message": "Booking received! The team will reach out to confirm shortly."}

class SmsTestIn(BaseModel):
    to: str

@api_router.post("/admin/reset-sample-data")
async def reset_sample_data(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can clear sample data")
    # Scope strictly to THIS owner's own demo-seeded jobs — never touch shared demo
    # accounts or other companies' data (keeps the guest/demo experience intact for everyone).
    demo_jobs = await db.jobs.find({"demo": True, "poster_id": user["user_id"]}, {"job_id": 1}).to_list(2000)
    ids = [j["job_id"] for j in demo_jobs]
    jobs_res = await db.jobs.delete_many({"demo": True, "poster_id": user["user_id"]})
    if ids:
        await db.hours_log.delete_many({"job_id": {"$in": ids}})
        await db.activity.delete_many({"job_id": {"$in": ids}})
    await audit(user, "reset_sample_data", f"jobs={jobs_res.deleted_count}")
    return {"ok": True, "jobs_removed": jobs_res.deleted_count, "people_removed": 0}

@api_router.get("/audit-log")
async def get_audit_log(user=Depends(get_current_user)):
    if user["role"] == "admin":
        q = {"actor_id": {"$in": await tenant.company_member_ids(db, user)}}
    elif user["role"] in ("company_owner", "owner_cleaner"):
        q = {"actor_id": user["user_id"]}
    else:
        raise HTTPException(status_code=403, detail="Audit log is available to owners and admins")
    rows = await db.audit_log.find(q).sort("created_at", -1).to_list(200)
    return [{"audit_id": r["audit_id"], "action": r["action"], "detail": r.get("detail", ""),
             "actor_email": r.get("actor_email"), "actor_role": r.get("actor_role"),
             "ip": r.get("ip"), "created_at": iso(r["created_at"])} for r in rows]

@api_router.get("/twilio/status")
async def twilio_status(user=Depends(get_current_user)):
    return {"configured": sms_configured(),
            "has_account_sid": bool(TWILIO_ACCOUNT_SID),
            "has_auth_token": bool(TWILIO_AUTH_TOKEN),
            "has_from_number": bool(TWILIO_FROM_NUMBER),
            "from_number": TWILIO_FROM_NUMBER}

@api_router.post("/twilio/test")
async def twilio_test(body: SmsTestIn, user=Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="SMS test is admin-only")
    dest = normalize_phone(body.to if hasattr(body, "to") else getattr(body, "phone", None))
    if SMS_ALLOWLIST and dest and dest not in SMS_ALLOWLIST:
        raise HTTPException(status_code=403, detail="Destination not in SMS_ALLOWLIST")

    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can send test messages")
    if not rate_limit(f"smstest:{user['user_id']}", limit=5, window_sec=3600):
        raise HTTPException(status_code=429, detail="Too many test messages. Please try again later.")
    res = await send_sms(body.to, f"CleanOps test message — SMS is working for {user.get('name','your team')}! \U0001F9F9")
    if not res.get("sent"):
        reason = res.get("reason", "unknown")
        if reason == "not_configured":
            raise HTTPException(status_code=400, detail="SMS not configured. Add TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER to the backend .env.")
        raise HTTPException(status_code=400, detail=f"Send failed: {reason}")
    return res
