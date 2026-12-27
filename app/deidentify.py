"""PHI masking and de-identified research export.

Direct identifiers are masked for display; research export generalises
quasi-identifiers (age -> 10-year band, ZIP -> 3-digit prefix) and applies
small-cell suppression: any (age_band, zip_prefix, condition_group) group
with fewer than k patients is dropped, so no exported row can single out
a rare patient. Only patients who consented to research are exported.
"""
from __future__ import annotations

from collections import Counter

CURRENT_YEAR = 2026


def mask_phone(phone: str) -> str:
    digits = "".join(c for c in phone if c.isdigit())
    return f"+**-*****-{digits[-4:]}" if len(digits) >= 4 else "***"


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}"


def mask_national_id(national_id: str) -> str:
    digits = "".join(c for c in national_id if c.isdigit())
    return f"XXXX-XXXX-{digits[-4:]}" if len(digits) >= 4 else "XXXX"


def age_band(birth_year: int, current_year: int = CURRENT_YEAR) -> str:
    age = max(0, current_year - birth_year)
    low = (age // 10) * 10
    return f"{low}-{low + 9}"


def zip_prefix(zip_code: str) -> str:
    return zip_code[:3] + "***"


def masked_view(patient, visible_fields) -> dict:
    """Render a patient honouring an access Decision's visible fields."""
    raw = {
        "name": patient.name,
        "phone": patient.phone,
        "email": patient.email,
        "national_id": patient.national_id,
        "diagnosis": patient.diagnosis,
        "notes": "(clinical notes)",
        "medications": "(medication list)",
        "appointment": "(next appointment)",
    }
    masked = {
        "phone": mask_phone(patient.phone),
        "email": mask_email(patient.email),
        "national_id": mask_national_id(patient.national_id),
    }
    out = {}
    for field_name, value in raw.items():
        if field_name in visible_fields:
            out[field_name] = value
        elif field_name in masked:
            out[field_name] = masked[field_name]
        else:
            out[field_name] = "[restricted]"
    return out


def research_export(patients, k: int = 5) -> tuple[list, dict]:
    """Return (rows, stats). Consent-filtered, generalised, k-suppressed."""
    consented = [p for p in patients if p.consents.get("research", False)]
    rows = [{
        "age_band": age_band(p.birth_year),
        "zip_prefix": zip_prefix(p.zip_code),
        "condition_group": p.condition_group,
    } for p in consented]
    counts = Counter((r["age_band"], r["zip_prefix"], r["condition_group"])
                     for r in rows)
    kept = [r for r in rows
            if counts[(r["age_band"], r["zip_prefix"],
                       r["condition_group"])] >= k]
    stats = {
        "patients_total": len(patients),
        "consented": len(consented),
        "exported_rows": len(kept),
        "suppressed_rows": len(rows) - len(kept),
        "k": k,
    }
    return kept, stats
