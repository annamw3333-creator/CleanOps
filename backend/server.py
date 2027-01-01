"""Compatibility shim — prefer `uvicorn app.main:app`.
Re-exports app and helpers used by seed_demo / tests.
"""
from app.main import app
from app.routers.core import (
    hash_password,
    verify_password,
    build_checklist,
    get_current_user,
    clean,
    with_perks,
    create_session,
    now_utc,
)

__all__ = [
    "app",
    "hash_password",
    "verify_password",
    "build_checklist",
    "get_current_user",
    "clean",
    "with_perks",
    "create_session",
    "now_utc",
]
