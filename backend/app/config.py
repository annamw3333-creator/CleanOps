"""Environment-driven configuration. Never hardcode admin emails or silent privilege grants."""
from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

ENV = os.environ.get("ENV", "development").lower()
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]

# Bootstrap-only admin elevation (empty = disabled). ADMIN_EMAIL may be a comma-separated list.
_admin_emails = [e.strip().lower() for e in (os.environ.get("ADMIN_EMAIL") or "").split(",") if e.strip()]

# Owner/platform administrator created or upgraded idempotently on startup (and by seed_demo.py).
# Password is read from env only, hashed with bcrypt, never logged.
OWNER_ADMIN_EMAIL = (os.environ.get("OWNER_ADMIN_EMAIL") or "").strip().lower() or None
OWNER_ADMIN_PASSWORD = os.environ.get("OWNER_ADMIN_PASSWORD") or None
if OWNER_ADMIN_EMAIL and OWNER_ADMIN_EMAIL not in _admin_emails:
    _admin_emails.append(OWNER_ADMIN_EMAIL)
ADMIN_EMAILS = frozenset(_admin_emails)
ADMIN_EMAIL = _admin_emails[0] if _admin_emails else None  # legacy single-value alias

# Guest / demo OAuth — always forced OFF in production regardless of env flags
_raw_guest = os.environ.get("ALLOW_GUEST_LOGIN", "false").lower() in ("1", "true", "yes")
_raw_oauth = os.environ.get("ALLOW_EMERGENT_OAUTH", "false").lower() in ("1", "true", "yes")
ALLOW_GUEST_LOGIN = False if ENV == "production" else _raw_guest
ALLOW_EMERGENT_OAUTH = False if ENV == "production" else _raw_oauth

PASSWORD_MIN_LENGTH = int(os.environ.get("PASSWORD_MIN_LENGTH", "10"))
SMS_ALLOWLIST = {
    p.strip() for p in (os.environ.get("SMS_ALLOWLIST") or "").split(",") if p.strip()
}
GEOFENCE_RADIUS_M = float(os.environ.get("GEOFENCE_RADIUS_M", "150"))
SESSION_TTL_DAYS = int(os.environ.get("SESSION_TTL_DAYS", "30"))
APP_PUBLIC_URL = (os.environ.get("APP_PUBLIC_URL") or "http://localhost:8081").rstrip("/")

# CORS: comma-separated origins. In production never fall back to "*".
CORS_ORIGINS = [o.strip() for o in (os.environ.get("CORS_ORIGINS") or "").split(",") if o.strip()]

# Optional TrustedHostMiddleware — comma-separated hostnames (e.g. api.example.com,*.onrender.com)
ALLOWED_HOSTS = [h.strip() for h in (os.environ.get("ALLOWED_HOSTS") or "").split(",") if h.strip()]

# Number of trusted reverse proxies in front of the app (Render = 1). Used to pick the real
# client IP from X-Forwarded-For (right-most untrusted hop) so rate limits can't be spoofed.
TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS", "3" if ENV == "production" else "0"))
# Header holding the real client IP set by the edge (Render → Cloudflare: cf-connecting-ip). Empty = off.
CLIENT_IP_HEADER = (os.environ.get("CLIENT_IP_HEADER", "cf-connecting-ip" if ENV == "production" else "") or "").strip().lower()

# Mongo connection pool (per worker process)
MONGO_MAX_POOL_SIZE = int(os.environ.get("MONGO_MAX_POOL_SIZE", "50"))
MONGO_SERVER_SELECTION_TIMEOUT_MS = int(os.environ.get("MONGO_SERVER_SELECTION_TIMEOUT_MS", "5000"))

STRIPE_API_KEY = os.environ.get("STRIPE_API_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
STRIPE_SUCCESS_URL = os.environ.get("STRIPE_SUCCESS_URL", f"{APP_PUBLIC_URL}/subscription?success=1")
STRIPE_CANCEL_URL = os.environ.get("STRIPE_CANCEL_URL", f"{APP_PUBLIC_URL}/subscription?canceled=1")

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
RESEND_FROM = os.environ.get("RESEND_FROM", "CleanOps <onboarding@resend.dev>")

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "")

EMERGENT_SESSION_URL = "https://demobackend.emergentagent.com/auth/v1/env/oauth/session-data"

FOUNDING_LIMIT = 10
PLANS = {
    "founding": [(1000, 1), (2999, None)],
    "professional": [(1000, 1), (2999, 3), (9900, None)],
    "enterprise": [(18900, None)],
}
CLEANER_JOB_CAPS = {"free": 5, "founding": 25, "professional": 50, "enterprise": None}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
