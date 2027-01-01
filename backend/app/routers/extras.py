"""Extra org verticals: incidents, broadcasts, quotes→jobs, memberships, 2FA,
embed widget, push prefs, morning digest, multi-location rollup, supply kits,
Google review ask, signed doc URLs, job status on_my_way."""
from __future__ import annotations
import hashlib
import base64
import hmac
import os
import secrets
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field, EmailStr

from app.db import db
from app.deps.authz import (
    assert_full_access, assert_same_company, company_id_for, is_full_access,
    is_admin, assert_job_access, requires_2fa,
)
from app.services.audit import write_audit, now_utc
from app.services.rate_limit import rate_limit, client_ip
from app.services.canada_geo import validate_geo

router = APIRouter(tags=["extras"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user
DOC_SIGN_SECRET = os.environ.get("DOC_SIGN_SECRET") or os.environ.get("SESSION_SECRET") or "cleanops-dev-doc-sign"


def _sign(path: str, exp: int) -> str:
    msg = f"{path}:{exp}".encode()
    return hmac.new(DOC_SIGN_SECRET.encode(), msg, hashlib.sha256).hexdigest()[:32]


# ---------- 1-ish: Job live status (on_my_way / started / completed) ----------
class JobLiveStatusIn(BaseModel):
    status: Literal["on_my_way", "started", "completed"]
    latitude: Optional[float] = None
    longitude: Optional[float] = None


@router.post("/jobs/{job_id}/live-status")
async def set_live_status(job_id: str, body: JobLiveStatusIn, user=Depends(_cu)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job, allow_applicant=False)
    mapping = {"on_my_way": "on_my_way", "started": "in_progress", "completed": "completed"}
    updates: Dict[str, Any] = {
        "live_status": body.status,
        "status": mapping[body.status],
        f"{body.status}_at": now_utc(),
    }
    if body.latitude is not None:
        updates["live_lat"] = body.latitude
        updates["live_lng"] = body.longitude
        updates["live_at"] = now_utc()
    await db.jobs.update_one({"job_id": job_id}, {"$set": updates})
    await write_audit(user, "job_live_status", job_id, category="ops", meta={"status": body.status})
    # enqueue smart push prefs
    await db.push_outbox.insert_one({
        "event": "job_live_status",
        "job_id": job_id,
        "status": body.status,
        "company_id": job.get("poster_id"),
        "created_at": now_utc(),
    })
    return {"ok": True, "live_status": body.status, "status": mapping[body.status]}


# ---------- 6: Supply / kit checklist per job type ----------
class SupplyKitIn(BaseModel):
    clean_type: str
    items: List[str] = Field(default_factory=list)
    name: str = ""


@router.get("/supply-kits")
async def list_supply_kits(user=Depends(_cu)):
    cid = company_id_for(user)
    rows = await db.supply_kits.find({"company_id": cid}).to_list(50)
    for r in rows:
        r.pop("_id", None)
    if not rows:
        # defaults
        rows = [
            {"kit_id": "default_standard", "clean_type": "standard", "name": "Standard kit",
             "items": ["All-purpose cleaner", "Microfiber cloths", "Vacuum", "Mop", "Trash bags"]},
            {"kit_id": "default_deep", "clean_type": "deep", "name": "Deep clean kit",
             "items": ["Degreaser", "Scrub pads", "Steam mop", "Glass cleaner", "PPE"]},
        ]
    return rows


@router.put("/supply-kits/{clean_type}")
async def upsert_supply_kit(clean_type: str, body: SupplyKitIn, user=Depends(_cu)):
    assert_full_access(user)
    cid = company_id_for(user)
    doc = {
        "kit_id": f"kit_{clean_type}",
        "company_id": cid,
        "clean_type": clean_type,
        "name": body.name or f"{clean_type} kit",
        "items": body.items,
        "updated_at": now_utc(),
    }
    await db.supply_kits.update_one({"company_id": cid, "clean_type": clean_type}, {"$set": doc}, upsert=True)
    await write_audit(user, "supply_kit_upsert", clean_type, category="ops")
    return doc


@router.get("/jobs/{job_id}/supply-kit")
async def job_supply_kit(job_id: str, user=Depends(_cu)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    assert_job_access(user, job)
    cid = job.get("poster_id")
    kit = await db.supply_kits.find_one({"company_id": cid, "clean_type": job.get("clean_type") or "standard"})
    if kit:
        kit.pop("_id", None)
        return kit
    return {"clean_type": job.get("clean_type") or "standard", "items": ["All-purpose cleaner", "Cloths", "Vacuum"]}


# ---------- 8: Incidents / damage (mgmt-only list) ----------
class IncidentIn(BaseModel):
    job_id: Optional[str] = None
    title: str
    description: str = ""
    severity: Literal["low", "medium", "high"] = "medium"
    photo_base64: Optional[str] = None


@router.post("/incidents")
async def create_incident(body: IncidentIn, user=Depends(_cu)):
    doc = {
        "incident_id": f"inc_{uuid.uuid4().hex[:10]}",
        "company_id": company_id_for(user),
        "job_id": body.job_id,
        "title": body.title,
        "description": body.description,
        "severity": body.severity,
        "photo_base64": (body.photo_base64 or "")[:1_500_000] or None,
        "reported_by": user["user_id"],
        "visibility": "management_only",
        "created_at": now_utc(),
    }
    await db.incidents.insert_one(doc)
    await write_audit(user, "incident_create", doc["incident_id"], category="ops", meta={"severity": body.severity})
    doc.pop("_id", None)
    doc.pop("photo_base64", None)
    return doc


@router.get("/incidents")
async def list_incidents(user=Depends(_cu)):
    assert_full_access(user)
    rows = await db.incidents.find({"company_id": company_id_for(user)}).sort("created_at", -1).to_list(200)
    for r in rows:
        r.pop("_id", None)
        if r.get("photo_base64"):
            r["has_photo"] = True
            r.pop("photo_base64", None)
    return rows


# ---------- 9: Broadcasts by region/district ----------
class BroadcastIn(BaseModel):
    title: str
    body: str
    region: Optional[str] = None
    district: Optional[str] = None
    city: Optional[str] = None
    audience: Literal["all", "cleaners", "managers"] = "all"


@router.post("/broadcasts")
async def create_broadcast(body: BroadcastIn, user=Depends(_cu)):
    assert_full_access(user)
    if body.region or body.district:
        validate_geo(body.region or "", body.district or "", body.city, required=False)
    doc = {
        "broadcast_id": f"bc_{uuid.uuid4().hex[:10]}",
        "company_id": company_id_for(user),
        "title": body.title,
        "body": body.body,
        "region": body.region,
        "district": body.district,
        "city": body.city,
        "audience": body.audience,
        "created_by": user["user_id"],
        "created_at": now_utc(),
    }
    await db.broadcasts.insert_one(doc)
    await write_audit(user, "broadcast_create", doc["broadcast_id"], category="ops")
    doc.pop("_id", None)
    return doc


@router.get("/broadcasts")
async def list_broadcasts(user=Depends(_cu)):
    cid = company_id_for(user)
    q: dict = {"company_id": cid}
    # cleaners only see broadcasts matching their geo (or company-wide)
    if not is_full_access(user):
        or_clauses = [{"region": None}, {"region": user.get("region")}]
        if user.get("district"):
            or_clauses.append({"district": user.get("district")})
        q["$or"] = or_clauses
    rows = await db.broadcasts.find(q).sort("created_at", -1).to_list(100)
    for r in rows:
        r.pop("_id", None)
    return rows


# ---------- 11: Quote → accepted job + invoice ----------
class QuoteIn(BaseModel):
    client_name: str
    client_email: Optional[EmailStr] = None
    address: str
    clean_type: str = "standard"
    amount_cents: int = Field(ge=0)
    notes: str = ""
    date: Optional[str] = None


@router.post("/quotes")
async def create_quote(body: QuoteIn, user=Depends(_cu)):
    assert_full_access(user)
    doc = {
        "quote_id": f"qt_{uuid.uuid4().hex[:10]}",
        "company_id": company_id_for(user),
        "status": "draft",
        **body.dict(),
        "created_by": user["user_id"],
        "created_at": now_utc(),
    }
    await db.quotes.insert_one(doc)
    await write_audit(user, "quote_create", doc["quote_id"], category="money")
    doc.pop("_id", None)
    return doc


@router.post("/quotes/{quote_id}/accept")
async def accept_quote(quote_id: str, user=Depends(_cu)):
    assert_full_access(user)
    q = await db.quotes.find_one({"quote_id": quote_id, "company_id": company_id_for(user)})
    if not q:
        raise HTTPException(404, "Quote not found")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    invoice_id = f"inv_{uuid.uuid4().hex[:10]}"
    job = {
        "job_id": job_id,
        "poster_id": company_id_for(user),
        "title": f"Cleaning — {q['client_name']}",
        "clean_type": q.get("clean_type") or "standard",
        "address": q["address"],
        "date": (q.get("date") or now_utc().date().isoformat())[:10],
        "client_name": q["client_name"],
        "client_email": q.get("client_email"),
        "pay_rate": (q.get("amount_cents") or 0) / 100.0,
        "status": "pending",
        "quote_id": quote_id,
        "invoice_id": invoice_id,
        "assigned_cleaners": [],
        "created_at": now_utc(),
    }
    inv = {
        "invoice_id": invoice_id,
        "quote_id": quote_id,
        "job_id": job_id,
        "company_id": company_id_for(user),
        "amount_cents": q.get("amount_cents") or 0,
        "status": "open",
        "client_name": q["client_name"],
        "created_at": now_utc(),
    }
    await db.jobs.insert_one(job)
    await db.invoices.insert_one(inv)
    await db.quotes.update_one({"quote_id": quote_id}, {"$set": {"status": "accepted", "job_id": job_id, "invoice_id": invoice_id}})
    await write_audit(user, "quote_accept", quote_id, category="money", meta={"job_id": job_id})
    return {"ok": True, "job_id": job_id, "invoice_id": invoice_id}


@router.get("/quotes")
async def list_quotes(user=Depends(_cu)):
    assert_full_access(user)
    rows = await db.quotes.find({"company_id": company_id_for(user)}).sort("created_at", -1).to_list(100)
    for r in rows:
        r.pop("_id", None)
    return rows


# ---------- 12: Memberships / flat-rate plans ----------
class MembershipIn(BaseModel):
    plan: Literal["basic", "plus", "premium"] = "basic"
    client_name: str
    client_email: Optional[EmailStr] = None
    monthly_cents: int = Field(ge=0)
    cleans_per_month: int = Field(default=2, ge=1, le=31)
    region: Optional[str] = None
    district: Optional[str] = None
    city: Optional[str] = None


@router.post("/memberships")
async def create_membership(body: MembershipIn, user=Depends(_cu)):
    assert_full_access(user)
    doc = {
        "membership_id": f"mem_{uuid.uuid4().hex[:10]}",
        "company_id": company_id_for(user),
        "status": "active",
        **body.dict(),
        "created_at": now_utc(),
    }
    await db.memberships.insert_one(doc)
    await write_audit(user, "membership_create", doc["membership_id"], category="money")
    doc.pop("_id", None)
    return doc


@router.get("/memberships")
async def list_memberships(user=Depends(_cu)):
    assert_full_access(user)
    rows = await db.memberships.find({"company_id": company_id_for(user)}).to_list(200)
    for r in rows:
        r.pop("_id", None)
    return rows


# ---------- 13: Post-complete review ask ----------
class ReviewAskSettingsIn(BaseModel):
    google_reviews_url: str = ""
    enabled: bool = True
    message_template: str = "Thanks for choosing us! Leave a Google review: {url}"


@router.get("/company/settings/review-ask")
async def get_review_ask(user=Depends(_cu)):
    owner = await db.users.find_one({"user_id": company_id_for(user)})
    s = (owner or {}).get("company_settings") or {}
    return {
        "google_reviews_url": s.get("google_reviews_url") or "",
        "enabled": s.get("review_ask_enabled", True),
        "message_template": s.get("review_ask_template") or "Thanks for choosing us! Leave a Google review: {url}",
    }


@router.patch("/company/settings/review-ask")
async def patch_review_ask(body: ReviewAskSettingsIn, user=Depends(_cu)):
    assert_full_access(user)
    cid = company_id_for(user)
    await db.users.update_one({"user_id": cid}, {"$set": {
        "company_settings.google_reviews_url": body.google_reviews_url,
        "company_settings.review_ask_enabled": body.enabled,
        "company_settings.review_ask_template": body.message_template,
    }})
    return body.dict()


@router.post("/jobs/{job_id}/review-ask")
async def trigger_review_ask(job_id: str, user=Depends(_cu)):
    assert_full_access(user)
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    owner = await db.users.find_one({"user_id": company_id_for(user)})
    s = (owner or {}).get("company_settings") or {}
    url = s.get("google_reviews_url") or ""
    tmpl = s.get("review_ask_template") or "Thanks! Review us: {url}"
    msg = tmpl.replace("{url}", url)
    await db.review_asks.insert_one({
        "ask_id": f"ra_{uuid.uuid4().hex[:8]}",
        "job_id": job_id,
        "message": msg,
        "url": url,
        "created_at": now_utc(),
        "created_by": user["user_id"],
    })
    await write_audit(user, "review_ask", job_id, category="ops")
    return {"ok": True, "message": msg, "url": url}


# ---------- 14: Multi-location reporting rollup ----------
@router.get("/reports/geo-rollup")
async def geo_rollup(from_date: Optional[str] = None, to_date: Optional[str] = None, user=Depends(_cu)):
    assert_full_access(user)
    cid = company_id_for(user)
    q: dict = {"poster_id": cid, "status": {"$ne": "cancelled"}}
    jobs = await db.jobs.find(q).to_list(5000)
    # Join cleaner geo from assigned cleaners
    rollup: Dict[str, Any] = {}
    for j in jobs:
        ds = str(j.get("date") or "")[:10]
        if from_date and ds < from_date:
            continue
        if to_date and ds > to_date:
            continue
        cids = j.get("assigned_cleaners") or []
        cleaner = await db.users.find_one({"user_id": cids[0]}) if cids else None
        region = (cleaner or {}).get("region") or (j.get("region") or "Unspecified")
        district = (cleaner or {}).get("district") or (j.get("district") or "Unspecified")
        city = (cleaner or {}).get("city") or (j.get("city") or "Unspecified")
        rollup.setdefault(region, {}).setdefault(district, {}).setdefault(city, {"jobs": 0, "completed": 0, "revenue": 0.0})
        cell = rollup[region][district][city]
        cell["jobs"] += 1
        if j.get("status") == "completed":
            cell["completed"] += 1
            cell["revenue"] += float(j.get("pay_rate") or 0)
    return {"company_id": cid, "rollup": rollup}


# ---------- 16: TOTP 2FA for owners/managers ----------
class TotpEnrollOut(BaseModel):
    secret: str
    otpauth_url: str


class TotpVerifyIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


def _totp_code(secret: str, for_time: Optional[datetime] = None) -> str:
    """Minimal TOTP (SHA1, 30s) without pyotp dependency."""
    import struct
    import base64
    t = for_time or datetime.now(timezone.utc)
    counter = int(t.timestamp()) // 30
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    msg = struct.pack(">Q", counter)
    h = hmac.new(key, msg, hashlib.sha1).digest()
    o = h[-1] & 0x0F
    code = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000
    return f"{code:06d}"


@router.post("/auth/2fa/enroll")
async def totp_enroll(user=Depends(_cu)):
    if not requires_2fa(user) and not is_admin(user):
        raise HTTPException(403, "2FA enrollment is for business_owner / manager / district_manager")
    secret = base64_b32_secret()
    email = user.get("email") or "user"
    url = f"otpauth://totp/CleanOps:{email}?secret={secret}&issuer=CleanOps&period=30"
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": {
        "totp_secret_pending": secret,
        "totp_enabled": False,
    }})
    await write_audit(user, "2fa_enroll_start", user["user_id"], category="auth")
    return {"secret": secret, "otpauth_url": url}


def base64_b32_secret() -> str:
    import base64
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


@router.post("/auth/2fa/verify")
async def totp_verify(body: TotpVerifyIn, user=Depends(_cu)):
    u = await db.users.find_one({"user_id": user["user_id"]})
    secret = (u or {}).get("totp_secret") or (u or {}).get("totp_secret_pending")
    if not secret:
        raise HTTPException(400, "Enroll 2FA first")
    ok = body.code.strip() == _totp_code(secret) or body.code.strip() == _totp_code(secret, datetime.now(timezone.utc) - timedelta(seconds=30))
    if not ok:
        raise HTTPException(401, "Invalid 2FA code")
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": {
        "totp_secret": secret,
        "totp_enabled": True,
        "totp_secret_pending": None,
        "totp_verified_at": now_utc(),
    }})
    await write_audit(user, "2fa_enabled", user["user_id"], category="auth")
    return {"ok": True, "totp_enabled": True}


@router.get("/auth/2fa/status")
async def totp_status(user=Depends(_cu)):
    u = await db.users.find_one({"user_id": user["user_id"]})
    return {
        "required": requires_2fa(user),
        "enabled": bool((u or {}).get("totp_enabled")),
        "role": user.get("role"),
    }


# ---------- 17: PIPEDA export/delete for cleaner (extend trust) ----------
@router.get("/trust/cleaners/{user_id}/export")
async def export_cleaner(user_id: str, user=Depends(_cu)):
    assert_full_access(user)
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    assert_same_company(user, target)
    docs = await db.cleaner_documents.find({"cleaner_id": user_id}).to_list(500)
    photos = await db.clean_photo_files.find({"cleaner_id": user_id}).to_list(500)
    jobs = await db.jobs.find({"assigned_cleaners": user_id}).to_list(2000)
    for d in docs + photos + jobs:
        d.pop("_id", None)
        d.pop("content_base64", None)
        d.pop("image_base64", None)
    profile = {k: target.get(k) for k in ("user_id", "email", "name", "phone", "role", "region", "district", "city", "created_at", "availability")}
    await write_audit(user, "cleaner_pipeda_export", user_id, category="pii")
    return {"profile": profile, "documents_meta": docs, "photos_meta": photos, "jobs": [
        {"job_id": j.get("job_id"), "date": j.get("date"), "address": j.get("address"), "status": j.get("status")} for j in jobs
    ]}


class DeleteCleanerIn(BaseModel):
    confirm: str  # must equal user_id


@router.post("/trust/cleaners/{user_id}/delete")
async def delete_cleaner_pii(user_id: str, body: DeleteCleanerIn, user=Depends(_cu)):
    if body.confirm != user_id:
        raise HTTPException(400, "confirm must match user_id")
    assert_full_access(user)
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    assert_same_company(user, target)
    await db.users.update_one({"user_id": user_id}, {"$set": {
        "name": "[deleted]",
        "email": f"deleted_{user_id}@invalid.local",
        "phone": "",
        "avatar": "",
        "resume_base64": None,
        "insurance_base64": None,
        "pii_deleted_at": now_utc(),
    }})
    await db.cleaner_documents.update_many({"cleaner_id": user_id}, {"$set": {"content_base64": None, "redacted": True}})
    await db.clean_photo_files.update_many({"cleaner_id": user_id}, {"$set": {"image_base64": None, "redacted": True}})
    await write_audit(user, "cleaner_pipeda_delete", user_id, category="pii")
    return {"ok": True}


# ---------- 18: Book-with-CleanOps embed widget ----------
@router.get("/public/embed/{company_id}", response_class=HTMLResponse)
async def embed_widget(company_id: str, request: Request):
    rate_limit(f"embed:{client_ip(request)}", limit=60, window_sec=60)
    owner = await db.users.find_one({"user_id": company_id})
    name = (owner or {}).get("company_name") or (owner or {}).get("name") or "CleanOps"
    accent = (owner or {}).get("company_color") or "#1A5F7A"
    html = f"""<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Book with {name}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;padding:16px;background:#0E1420;color:#EAECEF}}
.card{{max-width:420px;margin:auto;background:#182231;border-radius:12px;padding:20px}}
h1{{font-size:1.25rem;margin:0 0 12px}}
label{{display:block;margin:10px 0 4px;font-size:.85rem;color:#9AA5B4}}
input,textarea,select{{width:100%;padding:10px;border-radius:8px;border:1px solid #2C3849;background:#0E1420;color:#EAECEF;box-sizing:border-box}}
button{{margin-top:14px;width:100%;padding:12px;border:0;border-radius:8px;background:{accent};color:#fff;font-weight:700;cursor:pointer}}
.ok{{color:#2B7043;margin-top:12px}}
.err{{color:#D64045;margin-top:12px}}
</style></head><body><div class=card>
<h1>Book with {name}</h1>
<form id=f>
<label>Name</label><input name=client_name required>
<label>Email</label><input name=client_email type=email>
<label>Address</label><input name=address required>
<label>Preferred date</label><input name=date type=date required>
<label>Notes</label><textarea name=client_notes rows=3></textarea>
<button type=submit>Request booking</button>
</form><div id=msg></div>
<script>
const companyId={company_id!r};
document.getElementById('f').onsubmit=async(e)=>{{
  e.preventDefault();
  const fd=new FormData(e.target);
  const body=Object.fromEntries(fd.entries());
  body.company_id=companyId;
  const r=await fetch('/api/public/embed/'+companyId+'/book',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(body)}});
  const j=await r.json().catch(()=>({{}}));
  document.getElementById('msg').className=r.ok?'ok':'err';
  document.getElementById('msg').textContent=r.ok?(j.message||'Booked!'):(j.detail||'Failed');
}};
</script></div></body></html>"""
    return HTMLResponse(html)


class EmbedBookIn(BaseModel):
    company_id: str
    client_name: str
    client_email: Optional[EmailStr] = None
    address: str
    date: str
    client_notes: str = ""


@router.post("/public/embed/{company_id}/book")
async def embed_book(company_id: str, body: EmbedBookIn, request: Request):
    rate_limit(f"embed-book:{client_ip(request)}:{company_id}", limit=10, window_sec=3600)
    owner = await db.users.find_one({"user_id": company_id})
    if not owner:
        raise HTTPException(404, "Company not found")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    await db.jobs.insert_one({
        "job_id": job_id,
        "poster_id": company_id,
        "title": f"Web booking — {body.client_name}",
        "address": body.address,
        "date": body.date[:10],
        "client_name": body.client_name,
        "client_email": body.client_email,
        "client_notes": body.client_notes,
        "status": "pending",
        "source": "embed_widget",
        "assigned_cleaners": [],
        "created_at": now_utc(),
    })
    await write_audit({"user_id": "public", "email": body.client_email}, "embed_book", job_id, category="ops")
    return {"ok": True, "job_id": job_id, "message": "Booking received! The team will confirm shortly."}


@router.get("/public/embed/{company_id}/snippet", response_class=PlainTextResponse)
async def embed_snippet(company_id: str):
    snippet = f'<iframe src="/api/public/embed/{company_id}" style="width:100%;max-width:440px;height:560px;border:0;border-radius:12px" title="Book with CleanOps"></iframe>'
    return PlainTextResponse(snippet)


# ---------- 19: Smart push prefs ----------
class PushPrefsIn(BaseModel):
    on_my_way: bool = True
    swap_approved: bool = True
    schedule_change: bool = True
    broadcast: bool = True
    review_ask: bool = False


@router.get("/me/push-prefs")
async def get_push_prefs(user=Depends(_cu)):
    u = await db.users.find_one({"user_id": user["user_id"]})
    return (u or {}).get("push_prefs") or PushPrefsIn().dict()


@router.patch("/me/push-prefs")
async def patch_push_prefs(body: PushPrefsIn, user=Depends(_cu)):
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": {"push_prefs": body.dict()}})
    return body.dict()


# ---------- 20: Owner morning digest ----------
@router.get("/digest/morning")
async def morning_digest(date: Optional[str] = None, user=Depends(_cu)):
    assert_full_access(user)
    day = (date or now_utc().date().isoformat())[:10]
    cid = company_id_for(user)
    jobs = await db.jobs.find({"poster_id": cid, "date": day, "status": {"$ne": "cancelled"}}).to_list(500)
    swaps = await db.shift_swaps.find({"company_id": cid, "status": "pending"}).to_list(50)
    timeoffs = await db.time_off.find({"company_id": cid, "status": "pending"}).to_list(50)
    summary = {
        "date": day,
        "job_count": len(jobs),
        "unassigned": sum(1 for j in jobs if not (j.get("assigned_cleaners") or [])),
        "in_progress": sum(1 for j in jobs if j.get("status") == "in_progress"),
        "pending_swaps": len(swaps),
        "pending_time_off": len(timeoffs),
        "jobs": [{"job_id": j.get("job_id"), "title": j.get("title"), "status": j.get("status"),
                  "start": j.get("start_window_from"), "cleaners": j.get("assigned_cleaners")} for j in jobs],
    }
    # email stub — record intent; actual send if RESEND configured
    await db.digest_log.insert_one({
        "company_id": cid,
        "date": day,
        "summary": {k: summary[k] for k in ("job_count", "unassigned", "pending_swaps")},
        "email_stub": True,
        "created_at": now_utc(),
    })
    await write_audit(user, "morning_digest", day, category="ops")
    return summary


# ---------- Signed short-lived doc download token ----------
@router.post("/team/{user_id}/documents/{doc_id}/signed-url")
async def signed_doc_url(user_id: str, doc_id: str, user=Depends(_cu)):
    from app.deps.authz import assert_can_view_private_docs
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    assert_can_view_private_docs(user, target)
    doc = await db.cleaner_documents.find_one({"doc_id": doc_id, "cleaner_id": user_id})
    if not doc:
        raise HTTPException(404, "Document not found")
    exp = int((now_utc() + timedelta(minutes=15)).timestamp())
    path = f"/api/public/docs/{doc_id}"
    sig = _sign(path, exp)
    return {"url": f"{path}?exp={exp}&sig={sig}", "expires_in_sec": 900}


@router.get("/public/docs/{doc_id}")
async def public_doc_download(doc_id: str, exp: int = Query(...), sig: str = Query(...), request: Request = None):
    rate_limit(f"doc:{client_ip(request) if request else 'x'}", limit=30, window_sec=60)
    path = f"/api/public/docs/{doc_id}"
    if int(datetime.now(timezone.utc).timestamp()) > exp:
        raise HTTPException(403, "Link expired")
    if not hmac.compare_digest(_sign(path, exp), sig):
        raise HTTPException(403, "Invalid signature")
    doc = await db.cleaner_documents.find_one({"doc_id": doc_id})
    if not doc or not doc.get("content_base64"):
        raise HTTPException(404, "Not found")
    return {"doc_id": doc_id, "title": doc.get("title"), "mime": doc.get("mime"), "content_base64": doc.get("content_base64")}
