"""Private hire docs + Clean Score photo auto-filing helpers."""
from __future__ import annotations
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional


def sanitize_address(address: str) -> str:
    s = (address or "unknown").strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return (s or "unknown")[:80]


def clean_photo_storage_path(company_id: str, cleaner_id: str, date_str: str, address: str) -> str:
    return f"companies/{company_id}/cleaners/{cleaner_id}/cleans/{date_str}/{sanitize_address(address)}/"


def now_utc():
    return datetime.now(timezone.utc)


async def auto_file_quality_photo(
    db,
    *,
    job: dict,
    cleaner_id: str,
    photo: dict,
    uploaded_by: str,
) -> dict:
    """Store metadata for a quality photo under the cleaner clean-photo folder tree."""
    company_id = job.get("poster_id") or job.get("company_id") or "unknown"
    date_raw = job.get("date") or job.get("scheduled_date") or now_utc().date().isoformat()
    if hasattr(date_raw, "isoformat"):
        date_str = date_raw.isoformat()[:10]
    else:
        date_str = str(date_raw)[:10]
    address = job.get("address") or job.get("title") or "job"
    path = clean_photo_storage_path(company_id, cleaner_id, date_str, address)
    file_id = f"cpf_{uuid.uuid4().hex[:12]}"
    doc = {
        "file_id": file_id,
        "company_id": company_id,
        "cleaner_id": cleaner_id,
        "job_id": job.get("job_id"),
        "clean_date": date_str,
        "address": address,
        "sanitized_address": sanitize_address(address),
        "storage_path": path,
        "kind": photo.get("kind", "after"),
        "caption": photo.get("caption", ""),
        "photo_id": photo.get("photo_id"),
        "image_base64": photo.get("image_base64"),
        "uploaded_by": uploaded_by,
        "created_at": now_utc(),
        "folder_name": date_str,
        "group_name": sanitize_address(address),
    }
    await db.clean_photo_files.insert_one(doc)
    # Ensure folder index entry exists for browsing
    await db.cleaner_documents.update_one(
        {
            "company_id": company_id,
            "cleaner_id": cleaner_id,
            "doc_type": "clean_photo_folder",
            "folder_name": date_str,
            "group_name": sanitize_address(address),
        },
        {
            "$set": {
                "storage_path": path,
                "address": address,
                "updated_at": now_utc(),
            },
            "$setOnInsert": {
                "doc_id": f"cdf_{uuid.uuid4().hex[:12]}",
                "created_at": now_utc(),
                "title": f"{date_str} · {address}",
                "private": True,
            },
            "$inc": {"photo_count": 1},
        },
        upsert=True,
    )
    return {k: v for k, v in doc.items() if k != "image_base64" and k != "_id"}

auto_file_quality_photo = auto_file_quality_photo
