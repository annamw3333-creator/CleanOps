"""Company availability unlock windows (cleaner self-edit gating).

Dow convention: Sunday=0 … Saturday=6 (matches JS Date.getDay / example payload).
Default: locked Mon–Fri daytime; unlocked Fri 18:00 → Sun 23:59 America/Edmonton.
"""
from __future__ import annotations
from datetime import datetime, time, timedelta
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

DEFAULT_AVAILABILITY_UNLOCKED: Dict[str, Any] = {
    "timezone": "America/Edmonton",
    "windows": [
        {"start_dow": 5, "start_time": "18:00", "end_dow": 0, "end_time": "23:59"},
    ],
}


def _parse_hhmm(s: str) -> time:
    parts = (s or "00:00").strip().split(":")
    h = int(parts[0])
    m = int(parts[1]) if len(parts) > 1 else 0
    return time(h, m)


def _minutes_since_week_start(dow: int, t: time) -> int:
    """Minutes from Sunday 00:00."""
    return dow * 24 * 60 + t.hour * 60 + t.minute


def is_within_windows(cfg: Optional[Dict[str, Any]], when: Optional[datetime] = None) -> bool:
    """Return True if `when` falls inside any unlock window."""
    cfg = cfg or DEFAULT_AVAILABILITY_UNLOCKED
    tz_name = cfg.get("timezone") or "America/Edmonton"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("America/Edmonton")
    now = when or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    else:
        now = now.astimezone(tz)
    # Python weekday: Mon=0…Sun=6 → convert to Sun=0…Sat=6
    py_wd = now.weekday()  # Mon=0
    sun0 = (py_wd + 1) % 7
    cur = _minutes_since_week_start(sun0, now.time())
    week = 7 * 24 * 60

    windows: List[Dict[str, Any]] = cfg.get("windows") or []
    if not windows:
        return False
    for w in windows:
        try:
            start = _minutes_since_week_start(int(w["start_dow"]), _parse_hhmm(w.get("start_time", "00:00")))
            end = _minutes_since_week_start(int(w["end_dow"]), _parse_hhmm(w.get("end_time", "23:59")))
        except Exception:
            continue
        if start <= end:
            if start <= cur <= end:
                return True
        else:
            # wraps across week boundary (e.g. Fri→Sun)
            if cur >= start or cur <= end:
                return True
    return False


def normalize_window_config(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not raw:
        return dict(DEFAULT_AVAILABILITY_UNLOCKED)
    tz = (raw.get("timezone") or "America/Edmonton").strip()
    windows = []
    for w in raw.get("windows") or []:
        windows.append({
            "start_dow": int(w["start_dow"]),
            "start_time": str(w.get("start_time") or "00:00"),
            "end_dow": int(w["end_dow"]),
            "end_time": str(w.get("end_time") or "23:59"),
        })
    if not windows:
        windows = list(DEFAULT_AVAILABILITY_UNLOCKED["windows"])
    return {"timezone": tz, "windows": windows}

# Aliases for alternate import spellings
