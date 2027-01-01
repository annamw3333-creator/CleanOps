"""Seed CleanOps accounts (owner admin, Aesthetic Abodes, partner trial admins, optional demo data).

Run:  cd backend && python seed_demo.py

Passwords are NEVER stored in this file (the repo is public). They come from env vars, or
from local untracked files loaded below (both gitignored, mode 600):
  backend/.seed_passwords.env          DEMO_PASSWORD, ADMIN_BOOTSTRAP_PASSWORD,
                                       HELLAMAID_TRIAL_PASSWORD, BRIGHTSPACE_TRIAL_PASSWORD
  $OWNER_ADMIN_ENV_FILE                OWNER_ADMIN_EMAIL, OWNER_ADMIN_PASSWORD
                                       (default ../../.cleanops_owner_admin.env)
Any account whose password is not provided is skipped. Demo data (owner/cleaner/client
@cleanops.demo + demo jobs) is only seeded when SEED_DEMO=true. Idempotent — safe to re-run.
"""
from __future__ import annotations
import asyncio, os, sys, uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
load_dotenv(HERE / ".env")
load_dotenv(HERE / ".seed_passwords.env")  # does not override real env vars
load_dotenv(os.environ.get("OWNER_ADMIN_ENV_FILE") or (HERE.parent.parent / ".cleanops_owner_admin.env"))

# Compatible with both naming conventions
MONGO = os.environ.get("MONGO_URL") or os.environ.get("MONGODB_URL")
DB = os.environ.get("DB_NAME") or "cleanops"
if not MONGO or not DB:
    raise SystemExit("Set MONGO_URL and DB_NAME in backend/.env")

db = AsyncIOMotorClient(MONGO)[DB]

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SEED_DEMO = os.environ.get("SEED_DEMO", "false").lower() in ("1", "true", "yes")
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD")

# Aesthetic Abodes company account (first ADMIN_EMAIL entry)
AA_EMAIL = ((os.environ.get("ADMIN_EMAIL") or "hello@aestheticabodes.ca").split(",")[0]).strip().lower()
AA_PASSWORD = os.environ.get("ADMIN_BOOTSTRAP_PASSWORD")

OWNER_ADMIN_EMAIL = (os.environ.get("OWNER_ADMIN_EMAIL") or "").strip().lower() or None
OWNER_ADMIN_PASSWORD = os.environ.get("OWNER_ADMIN_PASSWORD") or None


def hash_password(pw: str) -> str:
    try:
        from server import hash_password as hp
        return hp(pw)
    except Exception:
        pass
    try:
        from app.services.passwords import hash_password as hp
        return hp(pw)
    except Exception:
        pass
    import bcrypt
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


RESET_PASSWORDS = os.environ.get("SEED_RESET_PASSWORDS", "false").lower() in ("1", "true", "yes")
# Fields only written when the account is first created, so re-running the seed never
# resets a running trial or a password the user has since changed.
INSERT_ONLY = {"trial_first_signin_at", "trial_ends_at", "trial_reminder_sent_at", "trial_expired", "trial_admin_active"}


async def upsert_user(email, name, role, password=None, **extra):
    password = password or DEMO_PASSWORD
    if not password:
        raise ValueError(f"no password configured for {email}")
    email = email.lower()
    existing = await db.users.find_one({"email": email})
    uid = existing["user_id"] if existing else f"user_{uuid.uuid4().hex[:12]}"
    tier = extra.pop("tier", "free")
    on_insert = {k: extra.pop(k) for k in list(extra) if k in INSERT_ONLY}
    doc = {"email": email, "name": name, "role": role, "tier": tier, **extra}
    if not existing:
        doc.update(on_insert)
        doc["user_id"] = uid
        doc["created_at"] = datetime.now(timezone.utc) - timedelta(days=120)
        doc["password_hash"] = hash_password(password)
    elif RESET_PASSWORDS or not existing.get("password_hash"):
        doc["password_hash"] = hash_password(password)
    await db.users.update_one({"email": email}, {"$set": doc}, upsert=True)
    return uid


async def main():
    # 0) Owner / platform administrator (highest role, all permissions) — idempotent
    if OWNER_ADMIN_EMAIL and OWNER_ADMIN_PASSWORD:
        from app.services.bootstrap import ensure_owner_admin
        result = await ensure_owner_admin(db, OWNER_ADMIN_EMAIL, OWNER_ADMIN_PASSWORD)
        print(f"Owner admin {OWNER_ADMIN_EMAIL}: {result} (role=admin, tier=enterprise)")
    else:
        print("Owner admin: skipped (OWNER_ADMIN_EMAIL / OWNER_ADMIN_PASSWORD not set)")

    if not AA_PASSWORD:
        print(f"Skipping {AA_EMAIL}: ADMIN_BOOTSTRAP_PASSWORD not set")
        existing_aa = await db.users.find_one({"email": AA_EMAIL})
        aa = existing_aa["user_id"] if existing_aa else None
    else:
        aa = await _seed_aa()
    await _seed_trials()
    if not SEED_DEMO:
        print("Demo accounts/jobs: skipped (set SEED_DEMO=true and DEMO_PASSWORD to seed them)")
        return
    if not DEMO_PASSWORD or not aa:
        print("Demo accounts/jobs: skipped (need DEMO_PASSWORD and the Aesthetic Abodes account)")
        return
    await _seed_demo(aa)


async def _seed_aa():
    # Full-privilege Aesthetic Abodes business owner / admin
    aa = await upsert_user(
        AA_EMAIL,
        "Aesthetic Abodes",
        "business_owner",
        password=AA_PASSWORD,
        phone="403-555-0100",
        tier="enterprise",
        company_name="Aesthetic Abodes",
        region="Western Canada",
        district="Alberta",
        city="Calgary",
        company_settings={
            "availability_unlocked": {
                "timezone": "America/Edmonton",
                "windows": [{"start_dow": 5, "start_time": "18:00", "end_dow": 0, "end_time": "23:59"}],
            },
            "google_reviews_url": "",
        },
        company_theme={
            "preset": "ocean",
            "primary": "#1A5F7A",
            "secondary": "#3A7CA5",
            "background": "#0E1420",
            "text": "#EAECEF",
            "button": "#1A5F7A",
            "font_family": "System",
        },
        totp_enabled=False,
        account_origin="seed",
    )
    # Also mark as admin-capable platform elevation target when ADMIN_EMAIL matches
    await db.users.update_one(
        {"email": AA_EMAIL},
        {"$set": {"role": "business_owner", "tier": "enterprise", "is_company_admin": True}},
    )
    print(f"Seeded Aesthetic Abodes owner ({AA_EMAIL}) as business_owner / enterprise")
    return aa


async def _seed_demo(aa):

    owner = await upsert_user("owner@cleanops.demo", "Alex Rivera", "business_owner", phone="403-555-0101",
                              company_name="Demo Clean Co", region="Western Canada", district="Alberta", city="Calgary")
    client = await upsert_user("client@cleanops.demo", "Sam Patel", "client", phone="403-555-0200")
    cleaner = await upsert_user(
        "cleaner@cleanops.demo", "Jordan Hale", "cleaner", phone="403-555-0300",
        employer_id=aa, account_origin="employer",
        region="Western Canada", district="Alberta", city="Calgary",
        qualifications=["Background Checked", "Insured"], hourly_rate=30, auto_accept=False,
        experience_summary="5 years residential and STR turnover cleaning across Calgary.",
        portfolio=[PNG] * 12, availability=DAYS[:],
        availability_schedule={d: {"mode": "all"} for d in DAYS},
    )


    await db.jobs.delete_many({"demo": True})
    today = datetime.now(timezone.utc)

    def mk_job(i, title, client_name, lat, lng, status, assigned, days_offset):
        d = (today + timedelta(days=days_offset)).strftime("%Y-%m-%d")
        return {
            "job_id": f"demojob_{i}", "demo": True, "poster_id": aa, "poster_name": "Aesthetic Abodes",
            "poster_role": "business_owner", "title": title, "clean_type": "standard",
            "address": f"{100+i} 8 Ave SW, Calgary, AB", "latitude": lat, "longitude": lng,
            "date": d, "start_window_from": "09:00", "start_window_to": "11:00",
            "estimated_duration": 3, "client_name": client_name, "client_notes": "Gate code 1234.",
            "manager_notes": "", "required_qualifications": [], "pay_rate": 30,
            "status": status, "assigned_cleaners": assigned, "applicants": [],
            "checklist": [], "checked_in_at": None,
            "completed_at": today if status == "completed" else None,
            "region": "Western Canada", "district": "Alberta", "city": "Calgary",
            "created_at": today - timedelta(days=60 - days_offset),
        }

    jobs = [
        mk_job(1, "Weekly clean - Riverbend", "The Smith Family", 51.0460, -114.0700, "pending", [], 1),
        mk_job(2, "Airbnb turnover - Beltline", "Mountain Stays Inc", 51.0420, -114.0750, "pending", [], 2),
        mk_job(3, "Office clean - Eau Claire", "Northstar Realty", 51.0500, -114.0680, "pending", [], 3),
        mk_job(4, "Move-out deep clean", "The Smith Family", 51.0400, -114.0800, "completed", [cleaner], -10),
        mk_job(5, "Condo refresh", "The Smith Family", 51.0470, -114.0710, "completed", [cleaner], -3),
    ]
    await db.jobs.insert_many(jobs)
    print("Seeded demo: owner@cleanops.demo / cleaner@cleanops.demo / client@cleanops.demo + 5 demo jobs")

async def _seed_trials():
    # --- Partner trial admins (50 days from first sign-in; reminder at day 43) ---
    TRIAL_EXTRA = {
        "trial_admin": True,
        "trial_admin_active": True,
        "trial_days": 50,
        "trial_reminder_day": 43,
        "trial_first_signin_at": None,  # set on first login
        "trial_ends_at": None,
        "trial_reminder_sent_at": None,
        "trial_expired": False,
        "requires_enterprise_subscription": False,
        "tier": "enterprise",
        "is_company_admin": True,
        "account_origin": "partner_trial",
    }
    hm_pw = os.environ.get("HELLAMAID_TRIAL_PASSWORD")
    bs_pw = os.environ.get("BRIGHTSPACE_TRIAL_PASSWORD")
    if hm_pw:
      await upsert_user(
        "hannah@hellamaid.com",
        "Hannah",
        "business_owner",
        password=hm_pw,
        phone="",
        company_name="Hella Maid",
        region="Central Canada",
        district="Ontario",
        city="",
        **TRIAL_EXTRA,
    )
    if bs_pw:
      await upsert_user(
        "hello@brightspaceclean.ca",
        "Kayla",
        "business_owner",
        password=bs_pw,
        phone="",
        company_name="Bright Space Clean",
        region="Western Canada",
        district="Alberta",
        city="",
        **TRIAL_EXTRA,
    )
    print(f"Trial admins seeded: hellamaid={bool(hm_pw)} brightspace={bool(bs_pw)}")
    print("Trial = 50 days from first sign-in; email reminder at day 43; then Enterprise subscription required.")



if __name__ == "__main__":
    asyncio.run(main())
