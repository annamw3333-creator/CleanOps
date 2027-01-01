"""Simple in-memory rate limiter for auth / SMS / public portal / booking widget.

CAVEAT (multi-worker): buckets live in process memory. With uvicorn --workers N>1
each worker has its own counters, so effective limits are roughly N× the configured
value. For production at scale, replace with Redis (or similar shared store).
The duplicate limiter in app.routers.core has the same limitation.
"""
from __future__ import annotations
import time
from collections import defaultdict, deque
from typing import Deque, Dict
from fastapi import HTTPException, Request

_buckets: Dict[str, Deque[float]] = defaultdict(deque)


def rate_limit(key: str, limit: int = 30, window_sec: int = 60) -> None:
    now = time.time()
    q = _buckets[key]
    while q and q[0] < now - window_sec:
        q.popleft()
    if len(q) >= limit:
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again shortly.")
    q.append(now)


def client_ip(request: Request | None) -> str:
    """Real client IP. Behind N trusted proxies (Render = 1) take the N-th entry from the
    RIGHT of X-Forwarded-For — left-most values are client-controlled and spoofable."""
    if request is None:
        return "unknown"
    from app.config import TRUSTED_PROXY_HOPS, CLIENT_IP_HEADER
    peer = request.client.host if request.client else "unknown"
    if CLIENT_IP_HEADER:
        # Render fronts every service with Cloudflare, which sets CF-Connecting-IP to the real
        # client and refuses client-supplied values — the most reliable source there.
        v = (request.headers.get(CLIENT_IP_HEADER) or "").strip()
        if v:
            return v
    if TRUSTED_PROXY_HOPS <= 0:
        return peer
    fwd = request.headers.get("x-forwarded-for")
    if not fwd:
        return peer
    hops = [h.strip() for h in fwd.split(",") if h.strip()]
    if not hops:
        return peer
    idx = max(0, len(hops) - TRUSTED_PROXY_HOPS)
    return hops[idx]
