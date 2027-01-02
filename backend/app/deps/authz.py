"""Authorization helpers — roles, IDOR guards, management permissions.

Never trust client-supplied role/tier; always read role from the DB session user.
"""
from __future__ import annotations
from typing import Optional
from fastapi import HTTPException

# Canonical org roles (+ legacy aliases for existing accounts)
BUSINESS_OWNER_ROLES = {"business_owner", "company_owner", "owner_cleaner"}
MANAGER_ROLES = {"manager", "district_manager"}
FULL_ACCESS_ROLES = BUSINESS_OWNER_ROLES | MANAGER_ROLES | {"admin"}
CLEANER_ROLES = {"cleaner", "owner_cleaner"}
OWNER_ROLES = BUSINESS_OWNER_ROLES | {"admin"}
# 2FA-required roles
TFA_REQUIRED_ROLES = BUSINESS_OWNER_ROLES | MANAGER_ROLES


def is_admin(user: dict) -> bool:
    return user.get("role") == "admin"


def is_owner_role(user: dict) -> bool:
    return user.get("role") in OWNER_ROLES


def is_full_access(user: dict) -> bool:
    """business_owner / manager / district_manager (+ legacy owners + admin)."""
    return user.get("role") in FULL_ACCESS_ROLES


def is_cleaner(user: dict) -> bool:
    return user.get("role") in CLEANER_ROLES


def is_management(user: dict) -> bool:
    return is_full_access(user)


def requires_2fa(user: dict) -> bool:
    return user.get("role") in TFA_REQUIRED_ROLES


def assert_full_access(user: dict, detail: str = "Management permission required"):
    if not is_full_access(user):
        raise HTTPException(status_code=403, detail=detail)


def assert_management(user: dict, detail: str = "Management permission required"):
    assert_full_access(user, detail)


def company_id_for(user: dict) -> Optional[str]:
    """Resolve company (owner) id. Independent cleaners → their own user_id."""
    if user.get("company_id"):
        return user["company_id"]
    role = user.get("role")
    if role in BUSINESS_OWNER_ROLES or role == "admin":
        return user.get("user_id")
    if user.get("employer_id"):
        return user["employer_id"]
    return user.get("company_id") or user.get("user_id")


def same_company(actor: dict, target: dict) -> bool:
    a = company_id_for(actor)
    t = company_id_for(target) or target.get("employer_id") or target.get("user_id")
    if not a or not t:
        return False
    if a == t or target.get("user_id") == a:
        return True
    if target.get("employer_id") == actor.get("user_id"):
        return True
    return False


def _admin_same_company(actor: dict, target: dict) -> bool:
    from app.services.tenant import company_key
    return company_key(actor) == company_key(target) or target.get("employer_id") == company_key(actor)


def assert_same_company(actor: dict, target: dict, detail: str = "Not in the same company"):
    if is_admin(actor) and _admin_same_company(actor, target):
        return
    if not same_company(actor, target):
        raise HTTPException(status_code=403, detail=detail)


def can_view_private_docs(actor: dict, cleaner: dict) -> bool:
    if actor.get("user_id") == cleaner.get("user_id"):
        return True
    if is_admin(actor):
        return _admin_same_company(actor, cleaner)
    if is_full_access(actor):
        return same_company(actor, cleaner)
    return False


def assert_can_view_private_docs(actor: dict, cleaner: dict):
    if not can_view_private_docs(actor, cleaner):
        raise HTTPException(status_code=403, detail="Private documents — not authorized")


def job_participant_ids(job: dict) -> set:
    ids = set()
    if job.get("poster_id"):
        ids.add(job["poster_id"])
    for cid in job.get("assigned_cleaners") or []:
        ids.add(cid)
    for aid in job.get("applicants") or []:
        ids.add(aid)
    if job.get("client_user_id"):
        ids.add(job["client_user_id"])
    return ids


def assert_job_access(
    user: dict,
    job: dict,
    *,
    allow_applicant: bool = True,
    allow_assigned: bool = True,
    allow_poster: bool = True,
    admin_ok: bool = True,
):
    if admin_ok and is_admin(user):
        from app.services.tenant import company_key
        key = company_key(user)
        if job.get("poster_id") in (user.get("user_id"), key) or (job.get("company_id") and job.get("company_id") == key):
            return
        # fall through: company colleagues' jobs are allowed by the poster/company checks below
    uid = user.get("user_id")
    if allow_poster and job.get("poster_id") == uid:
        return
    if allow_assigned and uid in (job.get("assigned_cleaners") or []):
        return
    if allow_applicant and uid in (job.get("applicants") or []):
        return
    if is_full_access(user) and job.get("poster_id") in {
        uid, user.get("employer_id"), company_id_for(user)
    }:
        return
    raise HTTPException(status_code=403, detail="Not authorized for this job")


def assert_poster_or_admin(user: dict, job: dict):
    if is_admin(user):
        from app.services.tenant import company_key
        key = company_key(user)
        if job.get("poster_id") in (user.get("user_id"), key) or (job.get("company_id") and job.get("company_id") == key):
            return
    if job.get("poster_id") == user.get("user_id"):
        return
    if is_full_access(user) and job.get("poster_id") == company_id_for(user):
        return
    raise HTTPException(status_code=403, detail="Only the job poster or admin can do that")


def assert_admin(user: dict):
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Admin only")


def normalize_role(role: str) -> str:
    r = (role or "").strip().lower()
    aliases = {
        "company_owner": "business_owner",
        "owner": "business_owner",
        "businessowner": "business_owner",
        "district-manager": "district_manager",
        "districtmanager": "district_manager",
    }
    return aliases.get(r, r)
