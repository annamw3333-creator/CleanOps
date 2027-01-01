"""Password hashing + policy."""
from __future__ import annotations
import hashlib, hmac, secrets
from passlib.context import CryptContext
from ..config import PASSWORD_MIN_LENGTH

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")

def validate_password(pw: str) -> None:
    from fastapi import HTTPException
    if not pw or len(pw) < PASSWORD_MIN_LENGTH:
        raise HTTPException(status_code=400, detail=f"Password must be at least {PASSWORD_MIN_LENGTH} characters")
    if not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        raise HTTPException(status_code=400, detail="Password must include letters and numbers")

def _prehash(pw: str) -> str:
    """bcrypt only uses first 72 bytes; pre-hash longer passwords."""
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()

def hash_password(pw: str) -> str:
    return _pwd.hash(_prehash(pw))

def _is_legacy_hash(stored: str) -> bool:
    return bool(stored) and not stored.startswith("$2")

def verify_password(pw: str, stored: str) -> bool:
    if not stored:
        return False
    if _is_legacy_hash(stored):
        # legacy sha256-hex
        return hmac.compare_digest(hashlib.sha256(pw.encode()).hexdigest(), stored)
    try:
        return _pwd.verify(_prehash(pw), stored)
    except Exception:
        return False

def make_invite_token() -> str:
    return secrets.token_urlsafe(32)
