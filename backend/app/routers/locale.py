"""Country / locale endpoints."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.db import db
from app.services import locale as L
from app.services.tenant import company_key

router = APIRouter(tags=["locale"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

MANAGER_ROLES = {"admin", "company_owner", "owner_cleaner", "business_owner", "manager", "district_manager"}


@router.get("/locale/countries")
async def list_countries():
    return {"countries": L.public_countries(), "default_country": L.DEFAULT_COUNTRY}


class GuessIn(BaseModel):
    timezone: Optional[str] = None
    locale: Optional[str] = None


@router.post("/locale/guess")
async def guess_country(body: GuessIn):
    country = None
    if body.locale and "-" in body.locale:
        country = L.normalize_country(body.locale.split("-")[-1])
    elif body.locale and "_" in body.locale:
        country = L.normalize_country(body.locale.split("_")[-1])
    country = country or L.country_for_timezone(body.timezone) or L.DEFAULT_COUNTRY
    tz = body.timezone if L.valid_timezone(body.timezone) else None
    return L.locale_for(country, tz)


class LocaleIn(BaseModel):
    country: Optional[str] = None
    timezone: Optional[str] = None


@router.get("/company/locale")
async def get_company_locale(user=Depends(_cu)):
    return await L.company_locale(db, user)


@router.patch("/company/locale")
async def set_company_locale(body: LocaleIn, user=Depends(_cu)):
    if user.get("role") not in MANAGER_ROLES:
        raise HTTPException(403, "Only company admins can change country settings")
    updates = {}
    if body.country is not None:
        c = L.normalize_country(body.country)
        if not c:
            raise HTTPException(400, "Unsupported country")
        updates["country"] = c
    if body.timezone is not None:
        if not L.valid_timezone(body.timezone):
            raise HTTPException(400, "Unknown time zone")
        updates["timezone"] = body.timezone
    elif "country" in updates:
        updates["timezone"] = L.COUNTRIES[updates["country"]]["default_timezone"]
    key = company_key(user)
    if updates:
        res = await db.users.update_one({"user_id": key}, {"$set": updates})
        if res.matched_count == 0:
            await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
    return await L.company_locale(db, user)


class AddressCheckIn(BaseModel):
    country: Optional[str] = None
    region: Optional[str] = None
    postal_code: Optional[str] = None
    phone: Optional[str] = None


@router.post("/locale/validate")
async def validate_address(body: AddressCheckIn, user=Depends(_cu)):
    loc = await L.company_locale(db, user)
    country = L.normalize_country(body.country) or loc["country"]
    info = L.COUNTRIES[country]
    errors = {}
    if not L.validate_postal(country, body.postal_code):
        errors["postal_code"] = f"Enter a valid {info['postal_label']} (e.g. {info['postal_example']})"
    if not L.validate_region(country, body.region):
        errors["region"] = f"Choose a {info['region_label'].lower()} from the list"
    phone = L.to_e164(body.phone, country) if body.phone else None
    if body.phone and (not phone or not (8 <= len(phone) <= 16)):
        errors["phone"] = "Enter a valid phone number"
    return {"ok": not errors, "errors": errors, "phone_e164": phone, "country": country}
