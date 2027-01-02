"""Read-only public download for published Android builds stored in GridFS."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse, Response
from motor.motor_asyncio import AsyncIOMotorGridFSBucket
from app.db import db

router = APIRouter(tags=["downloads"])
APK_TYPE = "application/vnd.android.package-archive"
PUBLISHED = {"CleanOps-1.2.2.apk", "CleanOps-1.2.3.apk", "CleanOps-1.2.4.apk"}


@router.api_route("/downloads/{filename}", methods=["GET", "HEAD"])
async def download(filename: str, request: Request):
    if filename not in PUBLISHED:
        raise HTTPException(status_code=404, detail="File not found")
    meta = await db["app_downloads.files"].find_one({"filename": filename}, sort=[("uploadDate", -1)])
    if not meta:
        raise HTTPException(status_code=404, detail="File not found")
    headers = {
        "Content-Length": str(meta["length"]),
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "public, max-age=300",
        "X-Content-SHA256": (meta.get("metadata") or {}).get("sha256", ""),
    }
    if request.method == "HEAD":
        return Response(headers=headers, media_type=APK_TYPE)

    async def stream():
        bucket = AsyncIOMotorGridFSBucket(db, bucket_name="app_downloads")
        f = await bucket.open_download_stream(meta["_id"])
        while True:
            chunk = await f.read(1024 * 1024)
            if not chunk:
                break
            yield chunk

    return StreamingResponse(stream(), media_type=APK_TYPE, headers=headers)
