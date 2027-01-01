"""Canada geography tree: Region → District (province/territory) → free-text City."""
from __future__ import annotations
from typing import Optional, List, Dict, Any
from fastapi import HTTPException

# Exact regions and districts per CleanOps org requirements.
CANADA_GEO: List[Dict[str, Any]] = [
    {
        "id": "atlantic",
        "name": "Atlantic Canada",
        "districts": [
            {"id": "nb", "name": "New Brunswick"},
            {"id": "ns", "name": "Nova Scotia"},
            {"id": "pei", "name": "PEI"},
            {"id": "nl", "name": "Newfoundland and Labrador"},
        ],
    },
    {
        "id": "central",
        "name": "Central Canada",
        "districts": [
            {"id": "qc", "name": "Quebec"},
            {"id": "on", "name": "Ontario"},
            {"id": "nu", "name": "Nunavut"},
        ],
    },
    {
        "id": "prairies",
        "name": "Prairies",
        "districts": [
            {"id": "mb", "name": "Manitoba"},
            {"id": "sk", "name": "Saskatchewan"},
        ],
    },
    {
        "id": "western",
        "name": "Western Canada",
        "districts": [
            {"id": "nt", "name": "Northwest Territories"},
            {"id": "yt", "name": "Yukon"},
            {"id": "ab", "name": "Alberta"},
            {"id": "bc", "name": "British Columbia"},
        ],
    },
]

_REGION_BY_NAME = {r["name"].lower(): r for r in CANADA_GEO}
_REGION_BY_ID = {r["id"]: r for r in CANADA_GEO}


def geo_tree() -> List[Dict[str, Any]]:
    return CANADA_GEO


def resolve_region(region: str) -> Optional[Dict[str, Any]]:
    if not region:
        return None
    key = region.strip().lower()
    return _REGION_BY_ID.get(key) or _REGION_BY_NAME.get(key)


def resolve_district(region_doc: Dict[str, Any], district: str) -> Optional[Dict[str, Any]]:
    if not district or not region_doc:
        return None
    key = district.strip().lower()
    for d in region_doc.get("districts") or []:
        if d["id"] == key or d["name"].lower() == key:
            return d
    return None


def validate_geo(region: Optional[str], district: Optional[str], city: Optional[str] = None, *, required: bool = True) -> Dict[str, str]:
    """Validate Region → District cascade. City is free text when provided."""
    if not region and not district and not city:
        if required:
            raise HTTPException(status_code=400, detail="region, district, and city are required")
        return {}
    if required and (not region or not district or not (city or "").strip()):
        raise HTTPException(status_code=400, detail="region, district, and city are required")
    r = resolve_region(region or "")
    if not r:
        raise HTTPException(status_code=400, detail=f"Unknown region: {region}")
    d = resolve_district(r, district or "")
    if not d:
        raise HTTPException(
            status_code=400,
            detail=f"District '{district}' does not belong to region '{r['name']}'",
        )
    out = {"region": r["name"], "district": d["name"]}
    if city is not None:
        out["city"] = (city or "").strip()
    return out

# Aliases
geo_tree = geo_tree
validate_geo = validate_geo
