"""Org features: Canada geo, company theme/settings, team promote, docs, clean photos, availability window."""
from __future__ import annotations
import uuid
from typing import Any, Dict, List, Optional, Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.db import db
from app.services import tenant
from app.deps.authz import (
    assert_full_access,
    assert_can_view_private_docs,
    assert_same_company,
    is_full_access,
    is_admin,
    company_id_for,
    normalize_role,
    FULL_ACCESS_ROLES,
)
from app.services.canada_geo import geo_tree, validate_geo
from app.services.availability_window import (
    DEFAULT_AVAILABILITY_UNLOCKED,
    is_within_windows,
    normalize_window_config,
)
from app.services.audit import write_audit, now_utc

router = APIRouter(tags=["org"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

THEME_PRESETS = [
    {"id": "ocean", "name": "Ocean", "primary": "#1A5F7A", "secondary": "#3A7CA5", "background": "#0E1420", "text": "#EAECEF", "button": "#1A5F7A"},
    {"id": "forest", "name": "Forest", "primary": "#2B7043", "secondary": "#4D9078", "background": "#0E1420", "text": "#EAECEF", "button": "#2B7043"},
    {"id": "gold", "name": "Gold", "primary": "#D4AF37", "secondary": "#E08A3C", "background": "#0E1420", "text": "#EAECEF", "button": "#D4AF37"},
    {"id": "plum", "name": "Plum", "primary": "#9C5FB5", "secondary": "#C1666B", "background": "#0E1420", "text": "#EAECEF", "button": "#9C5FB5"},
    {"id": "slate", "name": "Slate", "primary": "#3E4C5F", "secondary": "#9AA5B4", "background": "#0E1420", "text": "#EAECEF", "button": "#3E4C5F"},
    {"id": "coral", "name": "Coral", "primary": "#C1666B", "secondary": "#E08A3C", "background": "#0E1420", "text": "#EAECEF", "button": "#C1666B"},
]

FONT_OPTIONS = [
    {"id": "System", "label": "System Default", "expo": None},
    {"id": "Inter", "label": "Inter", "expo": "@expo-google-fonts/inter"},
    {"id": "PoiretOne", "label": "Poiret One", "expo": "@expo-google-fonts/poiret-one"},
    {"id": "Roboto", "label": "Roboto", "expo": None},
    {"id": "OpenSans", "label": "Open Sans", "expo": None},
    {"id": "Montserrat", "label": "Montserrat", "expo": None},
]

DEFAULT_THEME = {
    "preset": "ocean",
    "primary": "#1A5F7A",
    "secondary": "#3A7CA5",
    "background": "#0E1420",
    "text": "#EAECEF",
    "button": "#1A5F7A",
    "font_family": "System",
}


async def _company_owner_doc(user: dict) -> dict:
    cid = company_id_for(user)
    if not cid:
        raise HTTPException(400, "No company associated")
    owner = await db.users.find_one({"user_id": cid})
    if not owner:
        owner = user
    return owner


def _get_settings(owner: dict) -> dict:
    return owner.get("company_settings") or {}


# ---------- Geo ----------
@router.get("/geo/regions")
async def get_geo_regions():
    return {"regions": geo_tree()}


# ---------- Theme ----------
class ThemeIn(BaseModel):
    preset: Optional[str] = None
    primary: Optional[str] = None
    secondary: Optional[str] = None
    background: Optional[str] = None
    text: Optional[str] = None
    button: Optional[str] = None
    font_family: Optional[str] = None


@router.get("/company/theme")
async def get_theme(user=Depends(_cu)):
    owner = await _company_owner_doc(user)
    theme = {**DEFAULT_THEME, **(owner.get("company_theme") or {})}
    return {
        "theme": theme,
        "presets": THEME_PRESETS,
        "fonts": FONT_OPTIONS,
        "company_id": owner.get("user_id"),
    }


@router.patch("/company/theme")
async def patch_theme(body: ThemeIn, user=Depends(_cu)):
    assert_full_access(user)
    owner = await _company_owner_doc(user)
    theme = {**DEFAULT_THEME, **(owner.get("company_theme") or {})}
    if body.preset:
        preset = next((p for p in THEME_PRESETS if p["id"] == body.preset), None)
        if preset:
            theme.update({k: preset[k] for k in ("primary", "secondary", "background", "text", "button")})
            theme["preset"] = body.preset
    for field in ("primary", "secondary", "background", "text", "button", "font_family"):
        val = getattr(body, field, None)
        if val is not None:
            theme[field] = val
            if field != "font_family":
                theme["preset"] = "custom"
    if theme.get("font_family") and theme["font_family"] not in {f["id"] for f in FONT_OPTIONS}:
        raise HTTPException(400, f"Unknown font_family: {theme['font_family']}")
    await db.users.update_one({"user_id": owner["user_id"]}, {"$set": {"company_theme": theme, "company_color": theme.get("primary")}})
    await write_audit(user, "company_theme_update", owner["user_id"], category="settings", meta=theme)
    return {"theme": theme}


# ---------- Availability window ----------
class AvailabilityWindowIn(BaseModel):
    timezone: str = "America/Edmonton"
    windows: List[Dict[str, Any]] = Field(default_factory=list)


@router.get("/company/settings/availability-window")
async def get_availability_window(user=Depends(_cu)):
    owner = await _company_owner_doc(user)
    settings = _get_settings(owner)
    cfg = normalize_window_config(settings.get("availability_unlocked"))
    unlocked = is_within_windows(cfg)
    return {"availability_unlocked": cfg, "currently_unlocked": unlocked}


@router.patch("/company/settings/availability-window")
async def patch_availability_window(body: AvailabilityWindowIn, user=Depends(_cu)):
    assert_full_access(user)
    owner = await _company_owner_doc(user)
    cfg = normalize_window_config(body.dict())
    await db.users.update_one(
        {"user_id": owner["user_id"]},
        {"$set": {"company_settings.availability_unlocked": cfg}},
    )
    await write_audit(user, "availability_window_update", owner["user_id"], category="settings", meta=cfg)
    return {"availability_unlocked": cfg, "currently_unlocked": is_within_windows(cfg)}


@router.get("/company/settings")
async def get_company_settings(user=Depends(_cu)):
    owner = await _company_owner_doc(user)
    settings = _get_settings(owner)
    cfg = normalize_window_config(settings.get("availability_unlocked"))
    theme = {**DEFAULT_THEME, **(owner.get("company_theme") or {})}
    return {
        "company_id": owner["user_id"],
        "company_name": owner.get("company_name") or owner.get("name"),
        "region": owner.get("region"),
        "district": owner.get("district"),
        "city": owner.get("city"),
        "availability_unlocked": cfg,
        "currently_unlocked": is_within_windows(cfg),
        "theme": theme,
        "google_reviews_url": settings.get("google_reviews_url") or "",
        "push_prefs_defaults": settings.get("push_prefs_defaults") or {},
    }


class CompanyGeoIn(BaseModel):
    region: str
    district: str
    city: str


@router.patch("/company/geo")
async def patch_company_geo(body: CompanyGeoIn, user=Depends(_cu)):
    assert_full_access(user)
    owner = await _company_owner_doc(user)
    geo = validate_geo(body.region, body.district, body.city, required=True)
    await db.users.update_one({"user_id": owner["user_id"]}, {"$set": geo})
    await write_audit(user, "company_geo_update", owner["user_id"], category="settings", meta=geo)
    return geo


# ---------- Team promote + availability force ----------
class PromoteIn(BaseModel):
    to_role: Literal["manager", "district_manager"] = "manager"


@router.post("/team/{user_id}/promote")
async def promote_team_member(user_id: str, body: PromoteIn, user=Depends(_cu)):
    assert_full_access(user)
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    assert_same_company(user, target)
    if target.get("role") not in ("cleaner", "manager"):
        raise HTTPException(400, "Can only promote cleaners (or managers to district_manager)")
    new_role = body.to_role
    if target.get("role") == "manager" and body.to_role != "district_manager":
        new_role = "district_manager"
    await db.users.update_one({"user_id": user_id}, {"$set": {"role": new_role}})
    await write_audit(user, "team_promote", user_id, category="hr", meta={"from": target.get("role"), "to": new_role})
    return {"ok": True, "user_id": user_id, "role": new_role}


class AvailabilityForceIn(BaseModel):
    availability: Optional[List[str]] = None
    availability_schedule: Optional[Dict[str, Any]] = None
    manager_override: bool = False


@router.patch("/team/{user_id}/availability")
async def set_team_availability(user_id: str, body: AvailabilityForceIn, user=Depends(_cu)):
    """Cleaner self-edit gated by unlock window; managers can force anytime."""
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    self_edit = user["user_id"] == user_id
    if not self_edit:
        assert_full_access(user)
        assert_same_company(user, target)
    else:
        if not is_full_access(user):
            owner = await _company_owner_doc(user)
            cfg = normalize_window_config((_get_settings(owner)).get("availability_unlocked"))
            if not is_within_windows(cfg) and not body.manager_override:
                raise HTTPException(
                    403,
                    detail="Availability is locked. Cleaners can only edit during the company unlock window (default Fri 18:00–Sun 23:59 America/Edmonton).",
                )
    updates: Dict[str, Any] = {}
    if body.availability is not None:
        updates["availability"] = body.availability
    if body.availability_schedule is not None:
        updates["availability_schedule"] = body.availability_schedule
        updates["availability"] = list(body.availability_schedule.keys())
    if updates:
        await db.users.update_one({"user_id": user_id}, {"$set": updates})
        await write_audit(user, "availability_update", user_id, category="hr", meta={"override": not self_edit or body.manager_override})
    updated = await db.users.find_one({"user_id": user_id})
    return {
        "user_id": user_id,
        "availability": updated.get("availability"),
        "availability_schedule": updated.get("availability_schedule"),
    }


# ---------- Documents ----------
class DocumentIn(BaseModel):
    title: str
    doc_type: str = "hire"  # hire|signed|other
    content_base64: Optional[str] = None
    mime: str = "application/pdf"
    notes: str = ""


@router.get("/team/{user_id}/documents")
async def list_documents(user_id: str, user=Depends(_cu)):
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    assert_can_view_private_docs(user, target)
    rows = await db.cleaner_documents.find({
        "cleaner_id": user_id,
        "doc_type": {"$ne": "clean_photo_folder"},
    }).sort("created_at", -1).to_list(200)
    out = []
    for r in rows:
        r.pop("_id", None)
        # don't dump huge base64 in list
        if r.get("content_base64"):
            r["has_content"] = True
            r["content_base64"] = None
        out.append(r)
    return {"documents": out}


@router.post("/team/{user_id}/documents")
async def upload_document(user_id: str, body: DocumentIn, user=Depends(_cu)):
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    self_ok = user["user_id"] == user_id
    if not self_ok:
        assert_full_access(user)
        assert_same_company(user, target)
    cid = company_id_for(target) or company_id_for(user)
    doc = {
        "doc_id": f"doc_{uuid.uuid4().hex[:12]}",
        "company_id": cid,
        "cleaner_id": user_id,
        "title": body.title,
        "doc_type": body.doc_type,
        "mime": body.mime,
        "notes": body.notes,
        "content_base64": (body.content_base64 or "")[:2_000_000] or None,
        "private": True,
        "uploaded_by": user["user_id"],
        "created_at": now_utc(),
    }
    await db.cleaner_documents.insert_one(doc)
    await write_audit(user, "document_upload", user_id, category="pii", meta={"doc_id": doc["doc_id"], "title": body.title})
    doc.pop("_id", None)
    doc["content_base64"] = None
    doc["has_content"] = bool(body.content_base64)
    return doc


@router.get("/team/{user_id}/clean-photos")
async def list_clean_photos(user_id: str, date: Optional[str] = None, user=Depends(_cu)):
    target = await db.users.find_one({"user_id": user_id})
    if not target:
        raise HTTPException(404, "User not found")
    assert_can_view_private_docs(user, target)
    q: dict = {"cleaner_id": user_id}
    if date:
        q["clean_date"] = date[:10]
    folders = await db.cleaner_documents.find({
        "cleaner_id": user_id,
        "doc_type": "clean_photo_folder",
        **({"folder_name": date[:10]} if date else {}),
    }).sort("folder_name", -1).to_list(200)
    files = await db.clean_photo_files.find(q).sort("created_at", -1).to_list(500)
    folder_out = []
    for f in folders:
        f.pop("_id", None)
        folder_out.append(f)
    file_out = []
    for f in files:
        f.pop("_id", None)
        f.pop("image_base64", None)
        f["has_image"] = True
        file_out.append(f)
    return {"folders": folder_out, "files": file_out}


# ---------- Job hide from cleaners + checklist override (mgmt) ----------
class HideJobIn(BaseModel):
    hidden_from_cleaners: bool = True
    reason: str = ""


@router.post("/jobs/{job_id}/hide")
async def hide_job(job_id: str, body: HideJobIn, user=Depends(_cu)):
    assert_full_access(user)
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {
        "hidden_from_cleaners": body.hidden_from_cleaners,
        "hidden_reason": body.reason,
    }})
    await write_audit(user, "hide_job", job_id, category="ops", meta={"hidden": body.hidden_from_cleaners, "reason": body.reason})
    return {"ok": True, "hidden_from_cleaners": body.hidden_from_cleaners}


class ChecklistOverrideIn(BaseModel):
    item_id: str
    done: bool = True
    note: str = "manager override"
    photo_base64: Optional[str] = None


@router.post("/jobs/{job_id}/checklist/override")
async def checklist_override(job_id: str, body: ChecklistOverrideIn, user=Depends(_cu)):
    assert_full_access(user)
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(404, "Job not found")
    await tenant.assert_job_in_company(db, user, job)
    checklist = job.get("checklist") or []
    found = False
    for item in checklist:
        if item.get("id") == body.item_id or item.get("item_id") == body.item_id:
            item["done"] = body.done
            if body.photo_base64:
                item["photo_base64"] = body.photo_base64[:2_000_000]
                item["done"] = True
            item["overridden_by"] = user["user_id"]
            item["override_note"] = body.note
            found = True
            break
    if not found:
        raise HTTPException(404, "Checklist item not found")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"checklist": checklist}})
    await write_audit(user, "checklist_override", job_id, category="ops", meta={"item_id": body.item_id, "done": body.done})
    return {"ok": True, "checklist": checklist}
