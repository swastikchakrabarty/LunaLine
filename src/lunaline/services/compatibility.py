"""Shared appliance-category and technician-specialty compatibility helpers."""

from __future__ import annotations

from typing import Any

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "laundry": (
        "washing machine",
        "washer",
        "dryer",
        "spin cycle",
        "laundry",
        "वॉशिंग",
        "वाशिंग",
        "ड्राई",
    ),
    "cooling": (
        "refrigerator",
        "fridge",
        "freezer",
        "cooling",
        "compressor",
        "air conditioner",
        "ac ",
        " ac",
        "फ्रिज",
        "एसी",
    ),
    "kitchen": (
        "microwave",
        "dishwasher",
        "induction",
        "cooktop",
        "oven",
        "kitchen",
        "माइक्रोवेव",
        "डिशवॉशर",
    ),
}


def classify_appliance_category(text: str | None) -> str | None:
    """Classify an appliance issue, service name, or specialty into a coarse domain category."""
    if not text:
        return None
    lowered = f" {text.lower()} "
    for category, keywords in _CATEGORY_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return category
    return None


def check_service_mismatch(
    *,
    booking_service_type: str,
    technician_specialty: str | None,
    extracted_issue: str | None,
) -> dict[str, Any]:
    """Detect whether an extracted caller issue conflicts with booking service or technician specialty."""
    service_cat = classify_appliance_category(booking_service_type)
    tech_cat = classify_appliance_category(technician_specialty)
    issue_cat = classify_appliance_category(extracted_issue)

    mismatch_vs_service = bool(issue_cat and service_cat and issue_cat != service_cat)
    mismatch_vs_tech = bool(issue_cat and tech_cat and issue_cat != tech_cat)
    mismatch = mismatch_vs_service or mismatch_vs_tech

    detail: str | None = None
    if mismatch:
        detail = (
            f"Extracted caller issue ('{extracted_issue}', category={issue_cat}) "
            f"conflicts with original booking service ('{booking_service_type}', category={service_cat})"
        )
        if technician_specialty:
            detail += f" / assigned technician specialty ('{technician_specialty}', category={tech_cat})"
        detail += "; original service classification preserved for human review."

    return {
        "mismatch": mismatch,
        "original_service_category": service_cat,
        "technician_specialty_category": tech_cat,
        "extracted_issue_category": issue_cat,
        "detail": detail,
    }


def is_specialty_compatible(service_text: str, technician_specialty: str | None) -> bool:
    """Return True unless both service and specialty classify into distinct known categories."""
    service_cat = classify_appliance_category(service_text)
    tech_cat = classify_appliance_category(technician_specialty)
    if service_cat is None or tech_cat is None:
        return True
    return service_cat == tech_cat

