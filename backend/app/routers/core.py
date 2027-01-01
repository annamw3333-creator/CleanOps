[... earlier output omitted: 1203 lines, 57066 characters dropped from the start ...]
    if not job or (job["poster_id"] != user["user_id"] and user["role"] != "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.delete_one({"job_id": job_id})
    await audit(user, "job_delete", job.get("title", ""), target=job_id)
    return {"ok": True}

@api_router.post("/jobs/{job_id}/checkin")
async def checkin_job(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"status": "in_progress", "checked_in_at": now_utc()}})
    await log_activity(job, "arrived", f"{user['name']} arrived on site at {job.get('title')}")
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

class ChecklistItemIn(BaseModel):
    item_id: str
    done: Optional[bool] = None
    photo_base64: Optional[str] = None

@api_router.post("/jobs/{job_id}/checklist")
async def update_checklist(job_id: str, body: ChecklistItemIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    checklist = job.get("checklist", [])
    for item in checklist:
        if item["id"] == body.item_id:
            if body.photo_base64 is not None:
                item["photo_base64"] = body.photo_base64
                item["done"] = True
            if body.done is not None:
                item["done"] = body.done
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"checklist": checklist}})
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

@api_router.post("/jobs/{job_id}/complete")
async def complete_job(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    incomplete = [i for i in job.get("checklist", []) if not i.get("done")]
    if incomplete and job.get("checklist_mandatory", True):
        raise HTTPException(status_code=400, detail=f"{len(incomplete)} checklist items incomplete")
    hours = job.get("estimated_duration", 0)
    checked_in = job.get("checked_in_at")
    if checked_in:
        if isinstance(checked_in, datetime):
            if checked_in.tzinfo is None:
                checked_in = checked_in.replace(tzinfo=timezone.utc)
            hours = round((now_utc() - checked_in).total_seconds() / 3600, 2) or job.get("estimated_duration", 0)
    pay = round(hours * job.get("pay_rate", 0), 2)
    # ---- Anomaly detection: compare against this client's usual duration for this clean type ----
    anomaly = None
    baseline = await db.jobs.find({
        "poster_id": job.get("poster_id"), "clean_type": job.get("clean_type"),
        "status": "completed", "job_id": {"$ne": job_id},
    }).to_list(300)
    prior = [b.get("logged_hours") for b in baseline if b.get("logged_hours")]
    if len(prior) >= 2 and hours:
        avg = sum(prior) / len(prior)
        if avg > 0:
            delta = (hours - avg) / avg
            if abs(delta) >= 0.30:
                anomaly = {"avg_hours": round(avg, 2), "this_hours": hours,
                           "delta_pct": abs(round(delta * 100)),
                           "direction": "longer" if delta > 0 else "shorter"}
    await db.jobs.update_one({"job_id": job_id}, {
        "$set": {"status": "completed", "completed_at": now_utc(), "logged_hours": hours, "logged_pay": pay,
                 "anomaly": anomaly,
                 "tracking": False, f"cleaner_locations.{user['user_id']}.phase": "completed",
                 f"cleaner_locations.{user['user_id']}.at": now_utc()}})
    # log to hours collection
    await db.hours_log.insert_one({
        "log_id": f"log_{uuid.uuid4().hex[:10]}", "cleaner_id": user["user_id"], "job_id": job_id,
        "job_title": job.get("title"), "hours": hours, "pay": pay, "date": now_utc(),
    })
    await log_activity(job, "completed", f"{job.get('title')} completed by {user['name']}")
    if anomaly:
        await log_activity(job, "anomaly", f"\u26a0\ufe0f {job.get('title')} took {anomaly['delta_pct']}% {anomaly['direction']} than usual ({hours}h vs {anomaly['avg_hours']}h avg)")
    # Post-clean feedback survey text to the client
    phone = job.get("client_phone") or (job.get("client_contact") or {}).get("phone")
    if phone:
        token = job.get("feedback_token") or secrets.token_urlsafe(9)
        await db.jobs.update_one({"job_id": job_id}, {"$set": {"feedback_token": token}})
        base = os.environ.get("APP_PUBLIC_URL", "").rstrip("/")
        link = f"{base}/feedback/{token}" if base else f"feedback code {token}"
        cn = job.get("client_name") or "there"
        await send_sms(phone, f"Hi {cn}, thanks for choosing {job.get('poster_name','us')}! Your {(job.get('clean_type') or 'standard').replace('_',' ')} clean is complete. We'd love your feedback: {link}")
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

# ---------------- Stats ----------------
@api_router.get("/stats")
async def stats(user=Depends(get_current_user)):
    if user["role"] == "cleaner":
        logs = await db.hours_log.find({"cleaner_id": user["user_id"]}).to_list(1000)
        total_hours = round(sum(l["hours"] for l in logs), 2)
        total_pay = round(sum(l["pay"] for l in logs), 2)
        assigned = await db.jobs.count_documents({"assigned_cleaners": user["user_id"], "status": {"$ne": "completed"}})
        completed = await db.jobs.count_documents({"assigned_cleaners": user["user_id"], "status": "completed"})
        return {"total_hours": total_hours, "total_pay": total_pay, "upcoming": assigned, "completed": completed,
                "logs": [{"job_title": l["job_title"], "hours": l["hours"], "pay": l["pay"], "date": iso(l["date"])} for l in sorted(logs, key=lambda x: x["date"], reverse=True)[:20]]}
    else:
        pending = await db.jobs.count_documents({"poster_id": user["user_id"], "status": "pending"})
        in_progress = await db.jobs.count_documents({"poster_id": user["user_id"], "status": "in_progress"})
        completed = await db.jobs.count_documents({"poster_id": user["user_id"], "status": "completed"})
        return {"pending": pending, "in_progress": in_progress, "completed": completed}

# ---------------- Teams ----------------
@api_router.post("/teams")
async def create_team(body: TeamIn, user=Depends(get_current_user)):
    team_id = f"team_{uuid.uuid4().hex[:10]}"
    doc = {"team_id": team_id, "name": body.name, "owner_id": user["user_id"], "members": [], "created_at": now_utc()}
    await db.teams.insert_one(doc)
    return clean(dict(doc))

@api_router.get("/teams/mine")
async def my_teams(user=Depends(get_current_user)):
    teams = await db.teams.find({"$or": [{"owner_id": user["user_id"]}, {"members": user["user_id"]}]}).to_list(100)
    umap = await users_map([mid for t in teams for mid in t.get("members", [])])
    result = []
    for t in teams:
        members = [{"user_id": c["user_id"], "name": c["name"], "avatar": c.get("avatar", "")}
                   for mid in t.get("members", []) if (c := umap.get(mid))]
        tc = clean(dict(t))
        tc["members_info"] = members
        result.append(tc)
    return result

@api_router.post("/teams/{team_id}/members")
async def add_member(team_id: str, body: TeamMemberIn, user=Depends(get_current_user)):
    team = await db.teams.find_one({"team_id": team_id})
    if not team or team["owner_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.teams.update_one({"team_id": team_id}, {"$addToSet": {"members": body.cleaner_id}})
    return {"ok": True}

async def send_cleaner_invite(email: str, name: str, set_password_url: str) -> bool:
    """Send invite with one-time set-password link — never plaintext passwords."""
    if not resend.api_key:
        return False
    try:
        resend.Emails.send({
            "from": RESEND_FROM,
            "to": [email],
            "subject": "You've been added to CleanOps — set your password",
            "html": f"""
              <div style="font-family:Arial,sans-serif;color:#0A192F">
                <h2>Welcome to CleanOps, {name}!</h2>
                <p>Your employer set up a CleanOps account for you.</p>
                <p><a href="{set_password_url}" style="display:inline-block;background:#1A5F7A;color:#fff;padding:12px 18px;border-radius:8px;text-decoration:none;font-weight:700">Set your password</a></p>
                <p style="color:#6B7280;font-size:13px">This link is single-use and expires in 72 hours. It does not contain your password.</p>
                <p style="color:#6B7280">— The CleanOps Team</p>
              </div>
            """,
        })
        return True
    except Exception as e:
        logger.error(f"cleaner invite email failed: {e}")
        return False

class CreateCleanerIn(BaseModel):
    name: str
    email: EmailStr
    team_id: Optional[str] = None
    role: Optional[str] = "cleaner"  # cleaner | manager | district_manager
    region: Optional[str] = None
    district: Optional[str] = None
    city: Optional[str] = None
    # password removed — invite uses one-time set-password token

class SetPasswordIn(BaseModel):
    token: str
    password: str

@api_router.post("/auth/set-password")
async def set_password_with_token(body: SetPasswordIn, request: Request):
    if not rate_limit(f"setpw:{client_ip(request)}", limit=10, window_sec=900):
        raise HTTPException(status_code=429, detail="Too many attempts. Please try again later.")
    _validate_password_policy(body.password)
    inv = await db.password_tokens.find_one({"token": body.token, "used": False})
    if not inv or inv.get("expires_at") < now_utc():
        raise HTTPException(status_code=400, detail="Invalid or expired invite token")
    await db.users.update_one({"user_id": inv["user_id"]}, {"$set": {"password_hash": hash_password(body.password)}})
    await db.password_tokens.update_one({"token": body.token}, {"$set": {"used": True, "used_at": now_utc()}})
    await audit({"user_id": inv["user_id"], "email": inv.get("email")}, "password_set_via_invite", request=request)
    return {"ok": True}

@api_router.post("/teams/create-cleaner")
async def create_cleaner(body: CreateCleanerIn, user=Depends(get_current_user)):
    """Employer creates a cleaner login. Invite email uses one-time set-password link (no plaintext password)."""
    if user["role"] not in ("company_owner", "owner_cleaner", "admin", "business_owner", "manager", "district_manager"):
        raise HTTPException(status_code=403, detail="Only management can add team members")
    if await db.users.find_one({"email": body.email.lower()}):
        raise HTTPException(status_code=409, detail="That email is already registered")
    cid = f"user_{uuid.uuid4().hex[:12]}"
    from app.services.canada_geo import validate_geo
    from app.deps.authz import normalize_role, assert_full_access, is_full_access
    if not is_full_access(user) and user.get("role") not in ("company_owner", "owner_cleaner", "business_owner", "admin", "manager", "district_manager"):
        raise HTTPException(status_code=403, detail="Management only")
    role = normalize_role(body.role or "cleaner")
    if role not in ("cleaner", "manager", "district_manager"):
        role = "cleaner"
    geo = {}
    if body.region or body.district or body.city:
        geo = validate_geo(body.region, body.district, body.city, required=True)
    doc = {
        "user_id": cid, "email": body.email.lower(), "name": body.name, "role": role,
        "password_hash": None,  # set via invite token
        "phone": "", "bio": "", "avatar": "",
        "qualifications": [], "hourly_rate": 0, "auto_accept": False,
        "experience_summary": "", "portfolio": [], "availability": [],
        "tier": "free", "account_origin": "employer", "employer_id": user["user_id"],
        "created_at": now_utc(),
        **geo,
    }
    await db.users.insert_one(doc)
    if body.team_id:
        await db.teams.update_one({"team_id": body.team_id, "owner_id": user["user_id"]},
                                  {"$addToSet": {"members": cid}})
    token = secrets.token_urlsafe(32)
    await db.password_tokens.insert_one({
        "token": token, "user_id": cid, "email": body.email.lower(),
        "used": False, "expires_at": now_utc() + timedelta(hours=72), "created_at": now_utc(),
    })
    set_url = f"{APP_PUBLIC_URL}/auth?set_password={token}"
    email_sent = await send_cleaner_invite(body.email.lower(), body.name, set_url)
    await audit(user, "create_cleaner", body.email.lower(), target=cid)
    return {"user_id": cid, "name": body.name, "email": body.email.lower(), "role": "cleaner",
            "account_origin": "employer", "email_sent": email_sent, "invite_token_created": True}

# ---------------- Chat ----------------
@api_router.get("/conversations")
async def list_conversations(user=Depends(get_current_user)):
    convos = await db.conversations.find({"participants": user["user_id"]}).sort("updated_at", -1).to_list(100)
    umap = await users_map([next((p for p in c["participants"] if p != user["user_id"]), None) for c in convos])
    result = []
    for c in convos:
        other_id = next((p for p in c["participants"] if p != user["user_id"]), None)
        other = umap.get(other_id) if other_id else None
        cc = clean(dict(c))
        cc["other"] = {"user_id": other["user_id"], "name": other["name"], "avatar": other.get("avatar", "")} if other else None
        result.append(cc)
    return result

@api_router.post("/conversations")
async def create_conversation(body: ConversationIn, user=Depends(get_current_user)):
    existing = await db.conversations.find_one({"participants": {"$all": [user["user_id"], body.participant_id], "$size": 2}})
    if existing:
        return clean(dict(existing))
    conv_id = f"conv_{uuid.uuid4().hex[:10]}"
    doc = {"conv_id": conv_id, "participants": [user["user_id"], body.participant_id],
           "last_message": "", "created_at": now_utc(), "updated_at": now_utc()}
    await db.conversations.insert_one(doc)
    return clean(dict(doc))

@api_router.get("/conversations/{conv_id}/messages")
async def get_messages(conv_id: str, user=Depends(get_current_user)):
    conv = await db.conversations.find_one({"conv_id": conv_id})
    if not conv or user["user_id"] not in conv.get("participants", []):
        raise HTTPException(status_code=403, detail="Not a participant in this conversation")
    msgs = await db.messages.find({"conv_id": conv_id}).sort("created_at", 1).to_list(500)
    return [{"message_id": m["message_id"], "conv_id": m["conv_id"], "sender_id": m["sender_id"],
             "text": m["text"], "created_at": iso(m["created_at"])} for m in msgs]

@api_router.post("/conversations/{conv_id}/messages")
async def send_message(conv_id: str, body: MessageIn, user=Depends(get_current_user)):
    conv = await db.conversations.find_one({"conv_id": conv_id})
    if not conv or user["user_id"] not in conv.get("participants", []):
        raise HTTPException(status_code=403, detail="Not a participant in this conversation")
    msg_id = f"msg_{uuid.uuid4().hex[:10]}"
    doc = {"message_id": msg_id, "conv_id": conv_id, "sender_id": user["user_id"],
           "text": body.text, "created_at": now_utc()}
    await db.messages.insert_one(doc)
    await db.conversations.update_one({"conv_id": conv_id}, {"$set": {"last_message": body.text, "updated_at": now_utc()}})
    return {"message_id": msg_id, "conv_id": conv_id, "sender_id": user["user_id"], "text": body.text, "created_at": iso(doc["created_at"])}

@api_router.post("/jobs/{job_id}/review")
async def review_cleaner(job_id: str, body: ReviewIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or job["poster_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Only the job poster can review")
    if job.get("status") != "completed":
        raise HTTPException(status_code=400, detail="You can only review completed jobs")
    if body.cleaner_id not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=400, detail="That cleaner was not assigned to this job")
    await db.reviews.update_one(
        {"job_id": job_id, "cleaner_id": body.cleaner_id, "reviewer_id": user["user_id"]},
        {
            "$set": {
                "job_title": job.get("title"),
                "reviewer_name": user["name"], "rating": body.rating,
                "comment": body.comment or "", "updated_at": now_utc(),
            },
            "$setOnInsert": {
                "review_id": f"rev_{uuid.uuid4().hex[:10]}",
                "job_id": job_id, "cleaner_id": body.cleaner_id,
                "reviewer_id": user["user_id"], "created_at": now_utc(),
            },
        },
        upsert=True,
    )
    # recompute aggregate
    revs = await db.reviews.find({"cleaner_id": body.cleaner_id}).to_list(1000)
    count = len(revs)
    avg = round(sum(r["rating"] for r in revs) / count, 1) if count else 0
    await db.users.update_one({"user_id": body.cleaner_id}, {"$set": {"avg_rating": avg, "review_count": count}})
    return {"avg_rating": avg, "review_count": count}

@api_router.get("/users/{cleaner_id}/reviews")
async def get_reviews(cleaner_id: str, user=Depends(get_current_user)):
    if user["user_id"] != cleaner_id:
        raise HTTPException(status_code=403, detail="Ratings are private to the cleaner")
    revs = await db.reviews.find({"cleaner_id": cleaner_id}).sort("created_at", -1).to_list(200)
    target = await db.users.find_one({"user_id": cleaner_id})
    return {
        "avg_rating": round((target or {}).get("avg_rating", 0), 1),
        "review_count": (target or {}).get("review_count", 0),
        "reviews": [{"review_id": r["review_id"], "reviewer_name": r["reviewer_name"], "rating": r["rating"],
                     "comment": r.get("comment", ""), "job_title": r.get("job_title", ""),
                     "created_at": iso(r["created_at"])} for r in revs],
    }

@api_router.get("/")
async def root():
    return {"message": "CleanOps API"}

# ---------------- Onboarding & Quizzes ----------------
class QuizQuestion(BaseModel):
    q: str
    options: List[str]
    answer: int

class OnboardingItemIn(BaseModel):
    title: str
    type: Literal["document", "quiz"]
    content: Optional[str] = ""
    questions: Optional[List[QuizQuestion]] = []

@api_router.post("/onboarding")
async def create_onboarding(body: OnboardingItemIn, user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can create onboarding")
    item_id = f"ob_{uuid.uuid4().hex[:10]}"
    doc = {"item_id": item_id, "owner_id": user["user_id"], "title": body.title, "type": body.type,
           "content": body.content or "", "questions": [q.dict() for q in (body.questions or [])],
           "created_at": now_utc()}
    await db.onboarding.insert_one(doc)
    return clean(dict(doc))

@api_router.get("/onboarding")
async def list_onboarding(user=Depends(get_current_user)):
    items = await db.onboarding.find().sort("created_at", 1).to_list(200)
    out = []
    for it in items:
        it = clean(dict(it))
        prog = await db.onboarding_progress.find_one({"cleaner_id": user["user_id"], "item_id": it["item_id"]})
        it["completed"] = bool(prog and prog.get("completed"))
        it["score"] = prog.get("score") if prog else None
        it["total"] = prog.get("total") if prog else None
        # hide answers from non-owners
        if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
            for q in it.get("questions", []):
                q.pop("answer", None)
        out.append(it)
    return out

class OnboardingCompleteIn(BaseModel):
    answers: Optional[List[int]] = []

@api_router.post("/onboarding/{item_id}/complete")
async def complete_onboarding(item_id: str, body: OnboardingCompleteIn, user=Depends(get_current_user)):
    item = await db.onboarding.find_one({"item_id": item_id})
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    score = total = None
    if item["type"] == "quiz":
        qs = item.get("questions", [])
        total = len(qs)
        score = sum(1 for i, q in enumerate(qs) if i < len(body.answers) and body.answers[i] == q.get("answer"))
    await db.onboarding_progress.update_one(
        {"cleaner_id": user["user_id"], "item_id": item_id},
        {"$set": {"cleaner_id": user["user_id"], "item_id": item_id, "completed": True,
                  "score": score, "total": total, "updated_at": now_utc()}},
        upsert=True)
    return {"completed": True, "score": score, "total": total}

async def onboarding_pct(cleaner_id: str) -> int:
    total = await db.onboarding.count_documents({})
    if not total:
        return 0
    done = len(await db.onboarding_progress.find({"cleaner_id": cleaner_id, "completed": True}).to_list(500))
    return round(done / total * 100)

# ---------------- Client feedback link ----------------
@api_router.post("/jobs/{job_id}/feedback-link")
async def create_feedback_link(job_id: str, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or (job["poster_id"] != user["user_id"] and user["role"] != "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    token = job.get("feedback_token") or secrets.token_urlsafe(9)
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"feedback_token": token}})
    return {"token": token}

@api_router.get("/public/feedback/{token}")
async def public_feedback_get(token: str):
    job = await db.jobs.find_one({"feedback_token": token})
    if not job:
        raise HTTPException(status_code=404, detail="Invalid link")
    cleaners = []
    for cid in job.get("assigned_cleaners", []):
        c = await db.users.find_one({"user_id": cid})
        if c:
            cleaners.append(c["name"])
    return {"job_title": job.get("title"), "address": job.get("address"), "date": job.get("date"),
            "cleaners": cleaners, "submitted": bool(job.get("client_feedback"))}

class PublicFeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: Optional[str] = ""
    client_name: Optional[str] = ""

@api_router.post("/public/feedback/{token}")
async def public_feedback_post(token: str, body: PublicFeedbackIn):
    job = await db.jobs.find_one({"feedback_token": token})
    if not job:
        raise HTTPException(status_code=404, detail="Invalid link")
    await db.jobs.update_one({"job_id": job["job_id"]}, {"$set": {"client_feedback": {
        "rating": body.rating, "comment": body.comment or "", "client_name": body.client_name or "Client",
        "created_at": iso(now_utc())}}})
    await log_activity(job, "feedback", f"Client left {body.rating}★ feedback on {job.get('title')}")
    return {"ok": True}

# ---------------- Client list ----------------
def freq_label(count: int, span_days: int) -> str:
    if count <= 1:
        return "One-time"
    interval = span_days / (count - 1) if count > 1 else 0
    if interval <= 0:
        return "Recurring"
    if interval <= 10:
        return "Weekly"
    if interval <= 20:
        return "Bi-weekly"
    if interval <= 45:
        return "Monthly"
    return "Occasional"

class ClientNotesIn(BaseModel):
    key: str
    phone: Optional[str] = None
    email: Optional[str] = None
    notes: Optional[str] = None

@api_router.get("/clients")
async def list_clients(user=Depends(get_current_user)):
    is_cleaner = user["role"] == "cleaner"
    groups: dict = {}
    if is_cleaner:
        jobs = await db.jobs.find({"assigned_cleaners": user["user_id"]}).to_list(2000)
        for j in jobs:
            key = j.get("poster_id") or (j.get("poster_name") or "Client")
            groups.setdefault(key, {"name": j.get("poster_name", "Client"), "jobs": []})["jobs"].append(j)
    else:
        jobs = await db.jobs.find({"poster_id": user["user_id"]}).to_list(2000)
        for j in jobs:
            name = (j.get("client_name") or "Client").strip() or "Client"
            groups.setdefault(name.lower(), {"name": name, "jobs": []})["jobs"].append(j)

    # Prefetch all users referenced across client groups in ONE query (avoids N+1 in the loop)
    _all_ids = {cid for g in groups.values() for j in g["jobs"] for cid in j.get("assigned_cleaners", [])}
    _all_ids |= {k for k in groups.keys() if isinstance(k, str)}
    umap = await users_map(list(_all_ids))
    result = []
    for key, g in groups.items():
        gjobs = g["jobs"]
        count = len(gjobs)
        created = sorted([j.get("created_at") for j in gjobs if j.get("created_at")])
        first = created[0] if created else None
        valid_dates = []
        for j in gjobs:
            ds = j.get("date")
            if ds:
                try:
                    valid_dates.append(datetime.strptime(ds[:10], "%Y-%m-%d"))
                except Exception:
                    pass
        span_days = (max(valid_dates) - min(valid_dates)).days if len(valid_dates) >= 2 else 0
        clean_types: dict = {}
        addresses = set()
        cleaner_ids = set()
        for j in gjobs:
            ct = j.get("clean_type", "standard")
            clean_types[ct] = clean_types.get(ct, 0) + 1
            if j.get("address"):
                addresses.add(j["address"])
            for cid in j.get("assigned_cleaners", []):
                cleaner_ids.add(cid)
        primary_type = max(clean_types, key=clean_types.get) if clean_types else "standard"
        cleaners = [umap[cid]["name"] for cid in cleaner_ids if cid in umap]
        prof = await db.client_profiles.find_one({"owner_id": user["user_id"], "key": str(key)})
        # for cleaners, contact info comes from the poster user record if available
        contact_phone = (prof or {}).get("phone", "")
        contact_email = (prof or {}).get("email", "")
        if is_cleaner and not contact_phone:
            poster = await db.users.find_one({"user_id": key}) if isinstance(key, str) else None
            if poster:
                contact_phone = poster.get("phone", "")
                contact_email = poster.get("email", "")
        result.append({
            "key": str(key),
            "name": g["name"],
            "job_count": count,
            "completed": sum(1 for j in gjobs if j.get("status") == "completed"),
            "member_since": iso(first),
            "frequency": freq_label(count, span_days),
            "clean_type": primary_type,
            "addresses": sorted(addresses),
            "cleaners": sorted(set(cleaners)),
            "phone": contact_phone,
            "email": contact_email,
            "notes": (prof or {}).get("notes", ""),
            "is_company": is_cleaner,
        })
    result.sort(key=lambda x: (x["job_count"], x["name"]), reverse=True)
    return result

@api_router.put("/clients/notes")
async def update_client_notes(body: ClientNotesIn, user=Depends(get_current_user)):
    updates = {k: v for k, v in {"phone": body.phone, "email": body.email, "notes": body.notes}.items() if v is not None}
    await db.client_profiles.update_one(
        {"owner_id": user["user_id"], "key": body.key},
        {"$set": {**updates, "owner_id": user["user_id"], "key": body.key, "updated_at": now_utc()}},
        upsert=True,
    )
    return {"ok": True}

# ---------------- Driver mode (Uber-style) ----------------
def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def _aware(dt):
    if isinstance(dt, datetime) and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt

class DriverStatusIn(BaseModel):
    online: bool
    latitude: Optional[float] = None
    longitude: Optional[float] = None

@api_router.post("/driver/status")
async def driver_status(body: DriverStatusIn, user=Depends(get_current_user)):
    updates = {"is_online": body.online}
    if body.online:
        updates["online_since"] = now_utc()
    if body.latitude is not None:
        updates["last_lat"] = body.latitude
    if body.longitude is not None:
        updates["last_lng"] = body.longitude
    await db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
    return {"online": body.online}

@api_router.get("/driver/earnings")
async def driver_earnings(user=Depends(get_current_user)):
    logs = await db.hours_log.find({"cleaner_id": user["user_id"]}).to_list(2000)
    now = now_utc()
    today = week = total = 0.0
    jobs_today = 0
    for l in logs:
        d = _aware(l.get("date"))
        pay = l.get("pay", 0)
        total += pay
        if isinstance(d, datetime):
            if d.date() == now.date():
                today += pay
                jobs_today += 1
            if (now - d).days < 7:
                week += pay
    return {"today": round(today, 2), "week": round(week, 2), "total": round(total, 2),
            "jobs_today": jobs_today, "is_online": bool(user.get("is_online"))}

@api_router.get("/driver/offers")
async def driver_offers(lat: Optional[float] = None, lng: Optional[float] = None,
                        radius_km: float = 75.0, limit: int = 25, user=Depends(get_current_user)):
    if user["role"] not in ("cleaner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Driver mode is for cleaners")
    clat = lat if lat is not None else user.get("last_lat")
    clng = lng if lng is not None else user.get("last_lng")
    jobs = await db.jobs.find({"status": "pending", "assigned_cleaners": {"$size": 0},
                               **({"poster_id": user["employer_id"]} if is_employer_cleaner(user) else {})}).sort("created_at", -1).to_list(300)
    mine_quals = set(user.get("qualifications", []))
    offers = []
    for j in jobs:
        if user["user_id"] in j.get("declined_by", []):
            continue
        req = set(j.get("required_qualifications", []))
        if not req.issubset(mine_quals):
            continue
        if not availability_fit(user, j)[0]:
            continue
        dist = None
        if clat is not None and clng is not None and j.get("latitude") and j.get("longitude"):
            try:
                dist = round(haversine_km(clat, clng, j["latitude"], j["longitude"]), 1)
            except Exception:
                dist = None
            # skip jobs outside the search radius when we know the distance
            if dist is not None and dist > radius_km:
                continue
        ej = await enrich_job(j)
        ej["distance_km"] = dist
        ej["est_earnings"] = round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
        offers.append(ej)
    offers.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] if x["distance_km"] is not None else 0))
    cap = None if is_employer_cleaner(user) else job_cap(user)
    end = limit if cap is None else min(limit, cap)
    return offers[:end]

@api_router.post("/driver/decline/{job_id}")
async def driver_decline(job_id: str, user=Depends(get_current_user)):
    await db.jobs.update_one({"job_id": job_id}, {"$addToSet": {"declined_by": user["user_id"]}})
    return {"ok": True}

@api_router.post("/jobs/{job_id}/grab")
async def grab_job(job_id: str, user=Depends(get_current_user)):
    if user["role"] not in ("cleaner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only cleaners can accept jobs")
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if is_employer_cleaner(user) and job.get("poster_id") != user["employer_id"]:
        raise HTTPException(status_code=403, detail="You can only take jobs posted by your employer")
    if user["role"] in ("cleaner", "owner_cleaner") and not (user.get("experience_summary") and len(user.get("portfolio", [])) >= 10 and len(user.get("availability", [])) >= 1):
        raise HTTPException(status_code=400, detail="Complete your profile (experience, 10+ photos, availability) before accepting jobs")
    if needs_docs(user):
        raise HTTPException(status_code=400, detail="Upload your resume and proof of insurance in your profile before accepting jobs")
    if job.get("assigned_cleaners"):
        raise HTTPException(status_code=409, detail="This job was just taken by another cleaner")
    req = set(job.get("required_qualifications", []))
    if not req.issubset(set(user.get("qualifications", []))):
        raise HTTPException(status_code=403, detail="You don't meet the required qualifications")
    ok, reason = availability_fit(user, job)
    if not ok:
        raise HTTPException(status_code=400, detail=f"You're {reason}")
    res = await db.jobs.update_one(
        {"job_id": job_id, "assigned_cleaners": {"$size": 0}},
        {"$addToSet": {"assigned_cleaners": user["user_id"]}, "$pull": {"applicants": user["user_id"]},
         "$set": {f"cleaner_responses.{user['user_id']}": "accepted"}},
    )
    if res.modified_count == 0:
        raise HTTPException(status_code=409, detail="This job was just taken by another cleaner")
    updated = await db.jobs.find_one({"job_id": job_id})
    return await enrich_job(updated)

# ---------------- Live location tracking (private to job poster) ----------------
class LocationIn(BaseModel):
    latitude: float
    longitude: float

async def _set_job_location(job_id: str, user: dict, phase: str, lat=None, lng=None):
    upd = {
        f"cleaner_locations.{user['user_id']}.phase": phase,
        f"cleaner_locations.{user['user_id']}.at": now_utc(),
        f"cleaner_locations.{user['user_id']}.name": user["name"],
    }
    if lat is not None:
        upd[f"cleaner_locations.{user['user_id']}.lat"] = lat
    if lng is not None:
        upd[f"cleaner_locations.{user['user_id']}.lng"] = lng
    await db.jobs.update_one({"job_id": job_id}, {"$set": upd})

@api_router.post("/jobs/{job_id}/enroute")
async def enroute_job(job_id: str, body: LocationIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"enroute_at": now_utc(), "tracking": True}})
    await _set_job_location(job_id, user, "enroute", body.latitude, body.longitude)
    await log_activity(job, "enroute", f"{user['name']} is on the way to {job.get('title')}")
    phone = job.get("client_phone") or (job.get("client_contact") or {}).get("phone")
    if phone:
        cn = job.get("client_name") or "there"
        ct = (job.get("clean_type") or "standard").replace("_", " ")
        await send_sms(phone, f"Hi {cn}, your cleaner {user['name']} is on the way for your {ct} clean at {job.get('address','your home')}. — {job.get('poster_name','CleanOps')}")
    return await enrich_job(await db.jobs.find_one({"job_id": job_id}))

@api_router.post("/jobs/{job_id}/location")
async def ping_job_location(job_id: str, body: LocationIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job or user["user_id"] not in job.get("assigned_cleaners", []):
        raise HTTPException(status_code=403, detail="Not assigned to this job")
    existing = (job.get("cleaner_locations", {}) or {}).get(user["user_id"], {}) or {}
    phase = "on_site" if job.get("status") == "in_progress" else (existing.get("phase") or "enroute")
    await _set_job_location(job_id, user, phase, body.latitude, body.longitude)
    return {"ok": True}

@api_router.get("/fleet/live")
async def live_jobs(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "client", "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    q = {} if user["role"] == "admin" else {"poster_id": user["user_id"]}
    q["status"] = {"$in": ["pending", "in_progress"]}
    jobs = await db.jobs.find(q).sort("created_at", -1).to_list(300)
    cutoff = now_utc() - timedelta(minutes=60)
    out = []
    for j in jobs:
        live = []
        for uid, loc in (j.get("cleaner_locations", {}) or {}).items():
            if loc.get("phase") == "completed" or loc.get("lat") is None or loc.get("lng") is None:
                continue
            at = _aware(loc.get("at"))
            if isinstance(at, datetime) and at < cutoff:
                continue
            live.append({"user_id": uid, "name": loc.get("name", "Cleaner"),
                         "latitude": loc.get("lat"), "longitude": loc.get("lng"),
                         "phase": loc.get("phase", "enroute"), "updated_at": iso(at)})
        ej = await enrich_job(j)
        ej["live_cleaners"] = live
        out.append(ej)
    return out

# ---------------- Activity feed, metrics & add-ons ----------------
@api_router.get("/activity")
async def get_activity(user=Depends(get_current_user)):
    q = {} if user["role"] == "admin" else {"poster_id": user["user_id"]}
    acts = await db.activity.find(q).sort("created_at", -1).to_list(40)
    return [{"activity_id": a["activity_id"], "kind": a.get("kind"), "text": a.get("text"),
             "job_id": a.get("job_id"), "job_title": a.get("job_title"),
             "created_at": iso(a.get("created_at"))} for a in acts]

@api_router.get("/metrics")
async def get_metrics(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "client", "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    q = {} if user["role"] == "admin" else {"poster_id": user["user_id"]}
    jobs = await db.jobs.find(q).to_list(3000)
    now = now_utc()
    revenue_today = 0.0
    payroll_owed = 0.0
    completed_today = 0
    completed_total = 0
    active_cleaner_ids = set()
    for j in jobs:
        if j.get("status") == "completed":
            completed_total += 1
            if not j.get("payroll_paid"):
                payroll_owed += j.get("logged_pay") or round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
            ca = _aware(j.get("completed_at"))
            if isinstance(ca, datetime) and ca.date() == now.date():
                completed_today += 1
                revenue_today += round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
        if j.get("status") in ("pending", "in_progress"):
            for cid in j.get("assigned_cleaners", []):
                active_cleaner_ids.add(cid)
    return {"revenue_today": round(revenue_today, 2), "payroll_owed": round(payroll_owed, 2),
            "active_cleaners": len(active_cleaner_ids), "completed_today": completed_today,
            "completed_total": completed_total}

class AddonIn(BaseModel):
    name: str

class PaidIn(BaseModel):
    paid: bool = True

@api_router.post("/jobs/{job_id}/mark-paid")
async def mark_paid(job_id: str, body: PaidIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if user["role"] != "admin" and job["poster_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.update_one({"job_id": job_id}, {"$set": {"payroll_paid": body.paid, "paid_at": now_utc() if body.paid else None}})
    return {"ok": True, "paid": body.paid}

@api_router.get("/reconcile")
async def reconcile(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Not authorized")
    q = {} if user["role"] == "admin" else {"poster_id": user["user_id"]}
    jobs = await db.jobs.find({**q, "status": "completed"}).to_list(3000)
    now = now_utc()
    by_cleaner: dict = {}
    revenue_by_job = []
    payroll_owed = payroll_paid = revenue_total = revenue_today = 0.0
    for j in jobs:
        rev = round(j.get("estimated_duration", 0) * j.get("pay_rate", 0), 2)
        pay = j.get("logged_pay") or rev
        paid = bool(j.get("payroll_paid"))
        revenue_total += rev
        ca = _aware(j.get("completed_at"))
        if isinstance(ca, datetime) and ca.date() == now.date():
            revenue_today += rev
        revenue_by_job.append({"job_id": j["job_id"], "title": j.get("title"), "client_name": j.get("client_name", ""),
                               "date": j.get("date"), "completed_at": iso(ca), "revenue": rev, "pay": pay, "paid": paid})
        if paid:
            payroll_paid += pay
        else:
            payroll_owed += pay
        for cid in j.get("assigned_cleaners", []):
            g = by_cleaner.setdefault(cid, {"cleaner_id": cid, "name": "", "avatar": "", "total_owed": 0.0, "total_paid": 0.0, "jobs": []})
            g["jobs"].append({"job_id": j["job_id"], "title": j.get("title"), "date": j.get("date"),
                              "hours": j.get("logged_hours", 0), "pay": pay, "paid": paid})
            g["total_paid" if paid else "total_owed"] += pay
    for cid, g in by_cleaner.items():
        c = await db.users.find_one({"user_id": cid})
        g["name"] = c["name"] if c else "Cleaner"
        g["avatar"] = c.get("avatar", "") if c else ""
        g["total_owed"] = round(g["total_owed"], 2)
        g["total_paid"] = round(g["total_paid"], 2)
        g["jobs"].sort(key=lambda x: x.get("date") or "", reverse=True)
    cleaners = sorted(by_cleaner.values(), key=lambda x: x["total_owed"], reverse=True)
    revenue_by_job.sort(key=lambda x: x.get("completed_at") or "", reverse=True)
    return {
        "totals": {"payroll_owed": round(payroll_owed, 2), "payroll_paid": round(payroll_paid, 2),
                   "revenue_total": round(revenue_total, 2), "revenue_today": round(revenue_today, 2)},
        "payroll_by_cleaner": cleaners,
        "revenue_by_job": revenue_by_job,
    }

@api_router.post("/jobs/{job_id}/addon")
async def request_addon(job_id: str, body: AddonIn, user=Depends(get_current_user)):
    job = await db.jobs.find_one({"job_id": job_id})
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    allowed = user["role"] == "admin" or job["poster_id"] == user["user_id"] or user["user_id"] in job.get("assigned_cleaners", [])
    if not allowed:
        raise HTTPException(status_code=403, detail="Not authorized")
    await db.jobs.update_one({"job_id": job_id}, {"$addToSet": {"addons": body.name}})
    await log_activity(job, "addon", f"{body.name} add-on requested for {job.get('title')}")
    return await enrich_job(await db.jobs.find_one({"job_id": job_id}))

# ---------------- Owner-editable checklist templates ----------------
CLEAN_TYPES = ["standard", "deep", "airbnb", "move_out"]

class ChecklistTemplateIn(BaseModel):
    clean_type: Literal["standard", "deep", "airbnb", "move_out"]
    tasks: List[str]
    photos: List[str]
    mandatory: bool = True

async def checklist_mandatory_for(clean_type: str, owner_id: Optional[str]) -> bool:
    if owner_id:
        t = await db.checklist_templates.find_one({"owner_id": owner_id, "clean_type": clean_type})
        if t:
            return bool(t.get("mandatory", True))
    return True

@api_router.get("/checklist-templates")
async def list_checklist_templates(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can manage checklists")
    out = {}
    for ct in CLEAN_TYPES:
        t = await db.checklist_templates.find_one({"owner_id": user["user_id"], "clean_type": ct})
        if t:
            out[ct] = {"tasks": t.get("tasks", []), "photos": t.get("photos", []), "mandatory": t.get("mandatory", True), "custom": True}
        else:
            out[ct] = {"tasks": TASK_ITEMS.get(ct, TASK_ITEMS["standard"]),
                       "photos": DEFAULT_PHOTO_LABELS, "mandatory": True, "custom": False}
    return out

@api_router.put("/checklist-templates")
async def save_checklist_template(body: ChecklistTemplateIn, user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can manage checklists")
    tasks = [t.strip() for t in body.tasks if t.strip()]
    photos = [p.strip() for p in body.photos if p.strip()]
    if not tasks and not photos:
        raise HTTPException(status_code=400, detail="Add at least one task or photo requirement")
    await db.checklist_templates.update_one(
        {"owner_id": user["user_id"], "clean_type": body.clean_type},
        {"$set": {"owner_id": user["user_id"], "clean_type": body.clean_type,
                  "tasks": tasks, "photos": photos, "mandatory": body.mandatory, "updated_at": now_utc()}},
        upsert=True)
    return {"ok": True, "clean_type": body.clean_type, "tasks": tasks, "photos": photos, "mandatory": body.mandatory}

@api_router.delete("/checklist-templates/{clean_type}")
async def reset_checklist_template(clean_type: str, user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can manage checklists")
    await db.checklist_templates.delete_one({"owner_id": user["user_id"], "clean_type": clean_type})
    return {"ok": True}

# ---------------- Embeddable public booking form ----------------
class PublicBookingIn(BaseModel):
    client_name: str
    email: Optional[str] = ""
    phone: Optional[str] = ""
    address: str
    date: str
    clean_type: Literal["standard", "deep", "airbnb", "move_out"] = "standard"
    notes: Optional[str] = ""

@api_router.get("/public/book/{owner_id}")
async def public_book_info(owner_id: str):
    owner = await db.users.find_one({"user_id": owner_id})
    if not owner or owner.get("role") not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=404, detail="Business not found")
    return {"owner_name": owner.get("name", "Our Team"), "clean_types": CLEAN_TYPES}

@api_router.post("/public/book/{owner_id}")
async def public_book_create(owner_id: str, body: PublicBookingIn, request: Request):
    if not rate_limit(f"book:{client_ip(request)}", limit=5, window_sec=600):
        raise HTTPException(status_code=429, detail="Too many booking requests. Please try again shortly.")
    owner = await db.users.find_one({"user_id": owner_id})
    if not owner or owner.get("role") not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=404, detail="Business not found")
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    coords = await geocode_address(body.address)
    label = body.clean_type.replace("_", " ").title()
    doc = {
        "job_id": job_id, "poster_id": owner_id, "poster_name": owner.get("name", ""),
        "poster_role": owner.get("role", "company_owner"),
        "title": f"{label} clean — {body.client_name}",
        "clean_type": body.clean_type, "address": body.address,
        "latitude": coords[0] if coords else 0, "longitude": coords[1] if coords else 0,
        "date": body.date, "start_window_from": "09:00", "start_window_to": "17:00",
        "estimated_duration": 2, "client_name": body.client_name,
        "client_notes": body.notes or "", "manager_notes": "",
        "client_contact": {"email": body.email or "", "phone": body.phone or ""},
        "required_qualifications": [], "pay_rate": 0,
        "status": "pending", "assigned_cleaners": [], "applicants": [],
        "checklist": await build_checklist(body.clean_type, owner_id),
        "checklist_mandatory": await checklist_mandatory_for(body.clean_type, owner_id),
        "source": "booking_form",
        "checked_in_at": None, "completed_at": None, "logged_hours": 0,
        "created_at": now_utc(),
    }
    await db.jobs.insert_one(doc)
    await log_activity(doc, "booking", f"New online booking from {body.client_name} ({label})")
    return {"ok": True, "message": "Booking received! The team will reach out to confirm shortly."}

class SmsTestIn(BaseModel):
    to: str

@api_router.post("/admin/reset-sample-data")
async def reset_sample_data(user=Depends(get_current_user)):
    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can clear sample data")
    # Scope strictly to THIS owner's own demo-seeded jobs — never touch shared demo
    # accounts or other companies' data (keeps the guest/demo experience intact for everyone).
    demo_jobs = await db.jobs.find({"demo": True, "poster_id": user["user_id"]}, {"job_id": 1}).to_list(2000)
    ids = [j["job_id"] for j in demo_jobs]
    jobs_res = await db.jobs.delete_many({"demo": True, "poster_id": user["user_id"]})
    if ids:
        await db.hours_log.delete_many({"job_id": {"$in": ids}})
        await db.activity.delete_many({"job_id": {"$in": ids}})
    await audit(user, "reset_sample_data", f"jobs={jobs_res.deleted_count}")
    return {"ok": True, "jobs_removed": jobs_res.deleted_count, "people_removed": 0}

@api_router.get("/audit-log")
async def get_audit_log(user=Depends(get_current_user)):
    if user["role"] == "admin":
        q = {}
    elif user["role"] in ("company_owner", "owner_cleaner"):
        q = {"actor_id": user["user_id"]}
    else:
        raise HTTPException(status_code=403, detail="Audit log is available to owners and admins")
    rows = await db.audit_log.find(q).sort("created_at", -1).to_list(200)
    return [{"audit_id": r["audit_id"], "action": r["action"], "detail": r.get("detail", ""),
             "actor_email": r.get("actor_email"), "actor_role": r.get("actor_role"),
             "ip": r.get("ip"), "created_at": iso(r["created_at"])} for r in rows]

@api_router.get("/twilio/status")
async def twilio_status(user=Depends(get_current_user)):
    return {"configured": sms_configured(),
            "has_account_sid": bool(TWILIO_ACCOUNT_SID),
            "has_auth_token": bool(TWILIO_AUTH_TOKEN),
            "has_from_number": bool(TWILIO_FROM_NUMBER),
            "from_number": TWILIO_FROM_NUMBER}

@api_router.post("/twilio/test")
async def twilio_test(body: SmsTestIn, user=Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="SMS test is admin-only")
    dest = normalize_phone(body.to if hasattr(body, "to") else getattr(body, "phone", None))
    if SMS_ALLOWLIST and dest and dest not in SMS_ALLOWLIST:
        raise HTTPException(status_code=403, detail="Destination not in SMS_ALLOWLIST")

    if user["role"] not in ("company_owner", "owner_cleaner", "admin"):
        raise HTTPException(status_code=403, detail="Only owners can send test messages")
    if not rate_limit(f"smstest:{user['user_id']}", limit=5, window_sec=3600):
        raise HTTPException(status_code=429, detail="Too many test messages. Please try again later.")
    res = await send_sms(body.to, f"CleanOps test message — SMS is working for {user.get('name','your team')}! \U0001F9F9")
    if not res.get("sent"):
        reason = res.get("reason", "unknown")
        if reason == "not_configured":
            raise HTTPException(status_code=400, detail="SMS not configured. Add TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER to the backend .env.")
        raise HTTPException(status_code=400, detail=f"Send failed: {reason}")
    return res
