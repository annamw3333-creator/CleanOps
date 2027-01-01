"""Geofence / distance helpers."""
from __future__ import annotations
import math
from typing import Optional, Tuple

def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))

def within_geofence(
    user_lat: float, user_lng: float,
    job_lat: Optional[float], job_lng: Optional[float],
    radius_m: float,
) -> Tuple[bool, Optional[float]]:
    if job_lat is None or job_lng is None:
        return True, None  # no coords → soft-pass with warning upstream
    dist = haversine_m(user_lat, user_lng, float(job_lat), float(job_lng))
    return dist <= radius_m, dist
