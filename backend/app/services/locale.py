"""Country / locale settings per company for English-speaking markets.

Supported: US, CA, GB, AU, NZ, IE. Existing companies default to Canada / America/Regina / CAD.
Plan prices use the same numbers in each country's currency (Anna's decision).
"""
from __future__ import annotations

import re
from typing import Optional
from zoneinfo import ZoneInfo

US_STATES = [
    ("AL", "Alabama"), ("AK", "Alaska"), ("AZ", "Arizona"), ("AR", "Arkansas"), ("CA", "California"),
    ("CO", "Colorado"), ("CT", "Connecticut"), ("DE", "Delaware"), ("DC", "District of Columbia"),
    ("FL", "Florida"), ("GA", "Georgia"), ("HI", "Hawaii"), ("ID", "Idaho"), ("IL", "Illinois"),
    ("IN", "Indiana"), ("IA", "Iowa"), ("KS", "Kansas"), ("KY", "Kentucky"), ("LA", "Louisiana"),
    ("ME", "Maine"), ("MD", "Maryland"), ("MA", "Massachusetts"), ("MI", "Michigan"), ("MN", "Minnesota"),
    ("MS", "Mississippi"), ("MO", "Missouri"), ("MT", "Montana"), ("NE", "Nebraska"), ("NV", "Nevada"),
    ("NH", "New Hampshire"), ("NJ", "New Jersey"), ("NM", "New Mexico"), ("NY", "New York"),
    ("NC", "North Carolina"), ("ND", "North Dakota"), ("OH", "Ohio"), ("OK", "Oklahoma"), ("OR", "Oregon"),
    ("PA", "Pennsylvania"), ("RI", "Rhode Island"), ("SC", "South Carolina"), ("SD", "South Dakota"),
    ("TN", "Tennessee"), ("TX", "Texas"), ("UT", "Utah"), ("VT", "Vermont"), ("VA", "Virginia"),
    ("WA", "Washington"), ("WV", "West Virginia"), ("WI", "Wisconsin"), ("WY", "Wyoming"),
    ("PR", "Puerto Rico"),
]
CA_PROVINCES = [
    ("AB", "Alberta"), ("BC", "British Columbia"), ("MB", "Manitoba"), ("NB", "New Brunswick"),
    ("NL", "Newfoundland and Labrador"), ("NS", "Nova Scotia"), ("NT", "Northwest Territories"),
    ("NU", "Nunavut"), ("ON", "Ontario"), ("PE", "Prince Edward Island"), ("QC", "Quebec"),
    ("SK", "Saskatchewan"), ("YT", "Yukon"),
]
GB_NATIONS = [("ENG", "England"), ("SCT", "Scotland"), ("WLS", "Wales"), ("NIR", "Northern Ireland")]
AU_STATES = [
    ("ACT", "Australian Capital Territory"), ("NSW", "New South Wales"), ("NT", "Northern Territory"),
    ("QLD", "Queensland"), ("SA", "South Australia"), ("TAS", "Tasmania"), ("VIC", "Victoria"),
    ("WA", "Western Australia"),
]
NZ_REGIONS = [(n, n) for n in [
    "Northland", "Auckland", "Waikato", "Bay of Plenty", "Gisborne", "Hawke's Bay", "Taranaki",
    "Manawatu-Whanganui", "Wellington", "Tasman", "Nelson", "Marlborough", "West Coast",
    "Canterbury", "Otago", "Southland",
]]
IE_COUNTIES = [(n, n) for n in [
    "Carlow", "Cavan", "Clare", "Cork", "Donegal", "Dublin", "Galway", "Kerry", "Kildare", "Kilkenny",
    "Laois", "Leitrim", "Limerick", "Longford", "Louth", "Mayo", "Meath", "Monaghan", "Offaly",
    "Roscommon", "Sligo", "Tipperary", "Waterford", "Westmeath", "Wexford", "Wicklow",
]]

COUNTRIES = {
    "US": {
        "name": "United States", "currency": "USD", "currency_symbol": "$", "dial_code": "1",
        "region_label": "State", "regions": US_STATES, "postal_label": "ZIP code",
        "postal_regex": r"^\d{5}(-\d{4})?$", "postal_example": "90210",
        "date_format": "MM/DD/YYYY", "hour_cycle": 12, "tax_label": "Sales tax",
        "default_timezone": "America/New_York", "week_start": "sunday",
        "timezones": ["America/New_York", "America/Chicago", "America/Denver", "America/Phoenix",
                      "America/Los_Angeles", "America/Anchorage", "Pacific/Honolulu"],
    },
    "CA": {
        "name": "Canada", "currency": "CAD", "currency_symbol": "$", "dial_code": "1",
        "region_label": "Province", "regions": CA_PROVINCES, "postal_label": "Postal code",
        "postal_regex": r"^[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z][ ]?\d[ABCEGHJ-NPRSTV-Z]\d$",
        "postal_example": "T2P 1J9",
        "date_format": "DD/MM/YYYY", "hour_cycle": 12, "tax_label": "GST/HST/PST",
        "default_timezone": "America/Regina", "week_start": "monday",
        "timezones": ["America/St_Johns", "America/Halifax", "America/Toronto", "America/Winnipeg",
                      "America/Regina", "America/Edmonton", "America/Vancouver"],
    },
    "GB": {
        "name": "United Kingdom", "currency": "GBP", "currency_symbol": "\u00a3", "dial_code": "44",
        "region_label": "Country", "regions": GB_NATIONS, "postal_label": "Postcode",
        "postal_regex": r"^(GIR ?0AA|[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2})$", "postal_example": "SW1A 1AA",
        "date_format": "DD/MM/YYYY", "hour_cycle": 24, "tax_label": "VAT",
        "default_timezone": "Europe/London", "week_start": "monday",
        "timezones": ["Europe/London"],
    },
    "AU": {
        "name": "Australia", "currency": "AUD", "currency_symbol": "$", "dial_code": "61",
        "region_label": "State", "regions": AU_STATES, "postal_label": "Postcode",
        "postal_regex": r"^\d{4}$", "postal_example": "2000",
        "date_format": "DD/MM/YYYY", "hour_cycle": 12, "tax_label": "GST",
        "default_timezone": "Australia/Sydney", "week_start": "monday",
        "timezones": ["Australia/Sydney", "Australia/Melbourne", "Australia/Brisbane", "Australia/Adelaide",
                      "Australia/Darwin", "Australia/Perth", "Australia/Hobart"],
    },
    "NZ": {
        "name": "New Zealand", "currency": "NZD", "currency_symbol": "$", "dial_code": "64",
        "region_label": "Region", "regions": NZ_REGIONS, "postal_label": "Postcode",
        "postal_regex": r"^\d{4}$", "postal_example": "6011",
        "date_format": "DD/MM/YYYY", "hour_cycle": 12, "tax_label": "GST",
        "default_timezone": "Pacific/Auckland", "week_start": "monday",
        "timezones": ["Pacific/Auckland", "Pacific/Chatham"],
    },
    "IE": {
        "name": "Ireland", "currency": "EUR", "currency_symbol": "\u20ac", "dial_code": "353",
        "region_label": "County", "regions": IE_COUNTIES, "postal_label": "Eircode",
        "postal_regex": r"^(?:D6W|[AC-FHKNPRTV-Y]\d{2}) ?[0-9AC-FHKNPRTV-Y]{4}$", "postal_example": "D02 X285",
        "date_format": "DD/MM/YYYY", "hour_cycle": 24, "tax_label": "VAT",
        "default_timezone": "Europe/Dublin", "week_start": "monday",
        "timezones": ["Europe/Dublin"],
    },
}
DEFAULT_COUNTRY = "CA"
ALIASES = {"UK": "GB", "USA": "US", "CAN": "CA", "AUS": "AU", "NZL": "NZ", "IRL": "IE"}


def normalize_country(code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    c = str(code).strip().upper()
    c = ALIASES.get(c, c)
    return c if c in COUNTRIES else None


def valid_timezone(tz: Optional[str]) -> bool:
    if not tz:
        return False
    try:
        ZoneInfo(tz)
        return True
    except Exception:
        return False


def country_for_timezone(tz: Optional[str]) -> Optional[str]:
    if not tz:
        return None
    if tz in ("Europe/London", "Europe/Belfast"):
        return "GB"
    if tz == "Europe/Dublin":
        return "IE"
    if tz.startswith("Australia/"):
        return "AU"
    if tz.startswith("Pacific/Auckland") or tz.startswith("Pacific/Chatham"):
        return "NZ"
    ca = set(COUNTRIES["CA"]["timezones"]) | {"America/Edmonton", "America/Vancouver", "America/Toronto",
                                              "America/Montreal", "America/Halifax", "America/Whitehorse",
                                              "America/Yellowknife", "America/Iqaluit", "America/Moncton"}
    if tz in ca:
        return "CA"
    if tz.startswith("America/") or tz == "Pacific/Honolulu":
        return "US"
    return None


def locale_for(country: Optional[str], tz: Optional[str] = None) -> dict:
    c = normalize_country(country) or DEFAULT_COUNTRY
    info = COUNTRIES[c]
    zone = tz if valid_timezone(tz) else info["default_timezone"]
    return {
        "country": c,
        "country_name": info["name"],
        "timezone": zone,
        "currency": info["currency"],
        "currency_symbol": info["currency_symbol"],
        "dial_code": info["dial_code"],
        "region_label": info["region_label"],
        "postal_label": info["postal_label"],
        "postal_example": info["postal_example"],
        "date_format": info["date_format"],
        "hour_cycle": info["hour_cycle"],
        "tax_label": info["tax_label"],
        "week_start": info["week_start"],
    }


def public_countries() -> list:
    out = []
    for code, info in COUNTRIES.items():
        out.append({
            "code": code, **{k: v for k, v in info.items() if k != "regions"},
            "regions": [{"code": c, "name": n} for c, n in info["regions"]],
        })
    return out


def validate_postal(country: str, value: Optional[str]) -> bool:
    if value is None or str(value).strip() == "":
        return True
    c = normalize_country(country) or DEFAULT_COUNTRY
    return re.match(COUNTRIES[c]["postal_regex"], str(value).strip().upper()) is not None


def validate_region(country: str, value: Optional[str]) -> bool:
    if value is None or str(value).strip() == "":
        return True
    c = normalize_country(country) or DEFAULT_COUNTRY
    v = str(value).strip().lower()
    return any(v == code.lower() or v == name.lower() for code, name in COUNTRIES[c]["regions"])


def to_e164(phone: Optional[str], country: Optional[str] = None) -> Optional[str]:
    """Convert a phone number to E.164 using the company's country when no + prefix is given."""
    if not phone:
        return None
    raw = str(phone).strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not digits:
        return None
    if raw.startswith("+"):
        return "+" + digits
    if digits.startswith("00"):
        return "+" + digits[2:]
    c = normalize_country(country) or DEFAULT_COUNTRY
    dial = COUNTRIES[c]["dial_code"]
    if dial == "1":
        if len(digits) == 11 and digits.startswith("1"):
            return "+" + digits
        return "+1" + digits
    if digits.startswith("0"):
        digits = digits.lstrip("0")
    elif digits.startswith(dial) and len(digits) > len(dial) + 6:
        return "+" + digits
    return "+" + dial + digits


def stripe_currency(country: Optional[str]) -> str:
    c = normalize_country(country) or DEFAULT_COUNTRY
    return COUNTRIES[c]["currency"].lower()


def format_money(amount: float, country: Optional[str] = None, with_code: bool = False) -> str:
    loc = locale_for(country)
    s = f"{loc['currency_symbol']}{amount:,.2f}".replace(".00", "")
    return f"{s} {loc['currency']}" if with_code else s


async def company_locale(db, user: dict) -> dict:
    """Locale of the user's company (stored on the company lead account)."""
    from app.services.tenant import company_key
    key = company_key(user or {})
    lead = None
    if key:
        lead = await db.users.find_one({"user_id": key}, {"country": 1, "timezone": 1})
    src = lead or user or {}
    if not src.get("country") and (user or {}).get("country"):
        src = user
    loc = locale_for(src.get("country") or DEFAULT_COUNTRY, src.get("timezone"))
    loc["country_set"] = bool(src.get("country"))
    return loc


async def attach_locale(db, user: dict) -> dict:
    if user:
        user["locale"] = await company_locale(db, user)
    return user
