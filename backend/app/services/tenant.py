"""Tenant (company) scoping.

Every company admin — including accounts whose role is "admin" — only sees operational data that
belongs to their own company. Platform staff get no cross-company view of clients, staff, jobs,
schedules, photos, payroll or notes.

Company key:
- user.company_id when set (shared by admins of the same company, e.g. the Aesthetic Abodes admins)
- otherwise the employer's company for staff created by an employer
- otherwise the user's own user_id
"""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException


def company_key(user: dict) -> Optional[str]:
    if not user:
        return None
    return user.get("company_id") or user.get("employer_id") or user.get("user_id")


async def company_member_ids(db, user: dict) -> list:
    """user_ids of everyone in the caller's company (admins, owners, managers, staff)."""
    key = company_key(user)
    if not key:
        return [user.get("user_id")]
    ids = {key, user.get("user_id")}
    rows = await db.users.find(
        {"$or": [{"company_id": key}, {"user_id": key}, {"employer_id": key}]},
        {"user_id": 1, "employer_id": 1},
    ).to_list(5000)
    for r in rows:
        ids.add(r["user_id"])
    # staff created by another admin of the same company
    owners = list(ids)
    staff = await db.users.find({"employer_id": {"$in": owners}}, {"user_id": 1}).to_list(5000)
    for r in staff:
        ids.add(r["user_id"])
    ids.discard(None)
    return list(ids)


async def company_job_filter(db, user: dict) -> dict:
    ids = await company_member_ids(db, user)
    key = company_key(user)
    return {"$or": [{"poster_id": {"$in": ids}}, {"company_id": key}]}


async def job_in_company(db, user: dict, job: dict) -> bool:
    if not job:
        return False
    key = company_key(user)
    if job.get("company_id") and job.get("company_id") == key:
        return True
    ids = await company_member_ids(db, user)
    return job.get("poster_id") in ids


async def assert_job_in_company(db, user: dict, job: dict, detail: str = "Not authorized for this job"):
    if not await job_in_company(db, user, job):
        raise HTTPException(status_code=403, detail=detail)


async def user_in_company(db, actor: dict, target: dict) -> bool:
    if not target:
        return False
    if target.get("user_id") == actor.get("user_id"):
        return True
    ids = await company_member_ids(db, actor)
    return target.get("user_id") in ids or company_key(target) == company_key(actor)


def is_company_manager(user: dict) -> bool:
    return (user or {}).get("role") in {
        "admin", "company_owner", "owner_cleaner", "business_owner", "manager", "district_manager", "client",
    }
