"""Day-at-a-glance PDF (reportlab)."""
from __future__ import annotations
from app.services import tenant
import io
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from app.db import db
from app.deps.authz import is_owner_role, is_admin
from app.services.audit import write_audit

router = APIRouter(tags=["reports"])
_cu = __import__("app.routers.core", fromlist=["get_current_user"]).get_current_user

@router.get("/reports/day.pdf")
async def day_pdf(date: str = Query(..., description="YYYY-MM-DD"), user=Depends(_cu)):
    if not (is_owner_role(user) or is_admin(user)):
        raise HTTPException(403, "Owners/admins only")
    q = {"date": date[:10]}
    q.update(await tenant.company_job_filter(db, user))
    jobs = await db.jobs.find(q).sort("start_window_from", 1).to_list(200)
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        from reportlab.lib.units import inch
    except ImportError:
        # HTML fallback
        rows = "".join(
            f"<tr><td>{j.get('start_window_from')}</td><td>{j.get('title')}</td>"
            f"<td>{j.get('address')}</td><td>{j.get('status')}</td>"
            f"<td>{', '.join(j.get('assigned_cleaners') or [])}</td></tr>"
            for j in jobs
        )
        html = f"<html><body><h1>CleanOps — {date}</h1><table border=1>{rows}</table></body></html>"
        await write_audit(user, "day_pdf", date, meta={"format": "html_fallback", "jobs": len(jobs)})
        return Response(content=html.encode(), media_type="text/html")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter
    y = height - inch
    c.setFont("Helvetica-Bold", 16)
    c.drawString(inch, y, f"CleanOps — Day at a Glance ({date})")
    y -= 24
    c.setFont("Helvetica", 10)
    c.drawString(inch, y, f"Jobs: {len(jobs)}  |  Generated for {user.get('email')}")
    y -= 20
    for j in jobs:
        if y < inch:
            c.showPage()
            y = height - inch
            c.setFont("Helvetica", 10)
        line = f"{j.get('start_window_from')}-{j.get('start_window_to')}  {j.get('status'):12}  {j.get('title')}  @ {j.get('address')}"
        c.drawString(inch, y, line[:110])
        y -= 14
        crew = j.get("assigned_cleaners") or []
        if crew:
            c.drawString(inch + 12, y, "Crew: " + ", ".join(crew)[:90])
            y -= 14
    c.save()
    pdf = buf.getvalue()
    await write_audit(user, "day_pdf", date, meta={"jobs": len(jobs)})
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="cleanops-{date}.pdf"'
    })
