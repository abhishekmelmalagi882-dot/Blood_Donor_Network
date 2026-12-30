"""Shared constants and helper functions for the Community Blood Donor Network."""

from typing import Optional

BLOOD_GROUPS = [
    "A+", "A-", "B+", "B-",
    "AB+", "AB-", "O+", "O-"
]

# Official 31 districts of Karnataka (alphabetical order)
KARNATAKA_DISTRICTS = [
    "Bagalkot",
    "Ballari",
    "Belagavi",
    "Bengaluru Rural",
    "Bengaluru Urban",
    "Bidar",
    "Chamarajanagar",
    "Chikkaballapur",
    "Chikkamagaluru",
    "Chitradurga",
    "Dakshina Kannada",
    "Davanagere",
    "Dharwad",
    "Gadag",
    "Hassan",
    "Haveri",
    "Kalaburagi",
    "Kodagu",
    "Kolar",
    "Koppal",
    "Mandya",
    "Mysuru",
    "Raichur",
    "Ramanagara",
    "Shivamogga",
    "Tumakuru",
    "Udupi",
    "Uttara Kannada",
    "Vijayanagara",
    "Vijayapura",
    "Yadgir",
]

# Helpful lookup for legacy casing / old names / major city aliases in existing data
_DISTRICT_ALIASES = {
    "bagalkote": "Bagalkot",
    "bellary": "Ballari",
    "belgaum": "Belagavi",
    "bangalore": "Bengaluru Urban",
    "bangalore urban": "Bengaluru Urban",
    "bengaluru": "Bengaluru Urban",
    "bangalore rural": "Bengaluru Rural",
    "chickmagalur": "Chikkamagaluru",
    "chikmagalur": "Chikkamagaluru",
    "chickballapur": "Chikkaballapur",
    "chikballapur": "Chikkaballapur",
    "chamarajanagara": "Chamarajanagar",
    "mangalore": "Dakshina Kannada",
    "mangaluru": "Dakshina Kannada",
    "davangere": "Davanagere",
    "hubli": "Dharwad",
    "hubballi": "Dharwad",
    "dharwar": "Dharwad",
    "gulbarga": "Kalaburagi",
    "coorg": "Kodagu",
    "mysore": "Mysuru",
    "shimoga": "Shivamogga",
    "tumkur": "Tumakuru",
    "karwar": "Uttara Kannada",
    "north kanara": "Uttara Kannada",
    "south kanara": "Dakshina Kannada",
    "bijapur": "Vijayapura",
    "yadgiri": "Yadgir",
}

_CANONICAL_DISTRICTS = {d.lower(): d for d in KARNATAKA_DISTRICTS}

# Standard whole blood unit volume in India (350 mL or 450 mL)
DEFAULT_ML_PER_UNIT = 350
STANDARD_BAG_VOLUMES_ML = [350, 450]

COMPONENT_TYPES = [
    "Whole Blood",
    "Packed RBC (PRBC)",
    "Platelets",
    "Plasma",
    "Cryoprecipitate",
]

BLOOD_BANK_TYPES = [
    "Government",
    "Hospital-Based",
    "Charitable / Red Cross",
    "Private",
]

REQUEST_STATUSES = [
    "Pending",
    "Contacted",
    "In Progress",
    "Completed",
    "Cancelled",
]

EMERGENCY_LEVELS = [
    "Normal",
    "Urgent",
    "Critical",
]

RESPONSE_STATUSES = [
    "Pending",
    "Accepted",
    "Declined",
    "No Response",
    "Donated",
]

COORDINATION_STATUSES = [
    "Not Assigned",
    "Requested from Blood Bank",
    "Reserved",
    "Partially Issued",
    "Issued / Fulfilled",
    "Unavailable",
]

MONTH_NAMES = [
    "January", "February", "March", "April",
    "May", "June", "July", "August",
    "September", "October", "November", "December",
]


def normalize_district(raw: Optional[str]) -> str:
    """Map casing variants, old names, or city aliases to official Karnataka district names."""
    if not raw:
        return "Unspecified"
    cleaned = raw.strip()
    if not cleaned:
        return "Unspecified"
    key = cleaned.lower()
    if key in _CANONICAL_DISTRICTS:
        return _CANONICAL_DISTRICTS[key]
    if key in _DISTRICT_ALIASES:
        return _DISTRICT_ALIASES[key]
    # Handle strings like "Gadag, Gadag" or "Hulkoti, Gadag"
    if "," in cleaned:
        for part in reversed([p.strip().lower() for p in cleaned.split(",")]):
            if part in _CANONICAL_DISTRICTS:
                return _CANONICAL_DISTRICTS[part]
            if part in _DISTRICT_ALIASES:
                return _DISTRICT_ALIASES[part]
    return cleaned.title()


def district_query_aliases(canonical: str) -> list[str]:
    """Return lowercase strings matching a district in legacy unnormalized DB rows."""
    canon_lower = canonical.strip().lower()
    aliases = {canon_lower}
    for alias, target in _DISTRICT_ALIASES.items():
        if target.lower() == canon_lower:
            aliases.add(alias)
    return sorted(aliases)


def ml_to_litres(ml: Optional[float]) -> float:
    """Convert millilitres to litres rounded to 2 decimal places."""
    if ml is None:
        return 0.0
    return round(float(ml) / 1000.0, 2)


def format_volume(ml: Optional[float], include_litres: bool = True) -> str:
    """Format a blood volume clearly in millilitres and litres."""
    value_ml = int(round(float(ml or 0)))
    if include_litres:
        return f"{value_ml:,} mL ({value_ml / 1000:.2f} L)"
    return f"{value_ml:,} mL"
