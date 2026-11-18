"""Clinical SOP pathways: data, metrics and the safety-flag rule (ported from the web build).

The six pathways and their steps live in `assets/sop_pathways.json` (extracted from the web
build's JavaScript, where they were hard-coded). Nothing here touches the database.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any

from app_paths import BUNDLE_DIR

# (key, short name, service type used by "Log a session from this SOP")
PATHWAYS: list[tuple[str, str, str]] = [
    ("routine_visit", "Routine Nursing & Wound", "nursing"),
    ("physiotherapy", "Physiotherapy & Rehab", "physio"),
    ("doctor_visit", "Physician Home Visit", "doctor"),
    ("lab_sampling", "Diagnostic Lab Sampling", "lab"),
    ("emergency_transfer", "Emergency & Mobile ICU", "emergency"),
    ("reschedule", "Reschedule Pathway", "nursing"),
    ("opd_referral", "OPD / Hospital Referral", "nursing"),
    ("all_combined", "Master Blueprint", "nursing"),
]

SAFETY_CODES = {"INT-03", "INT-04", "INT-05", "INT-06", "SUP-03", "CLN-03", "CLN-04", "CLN-05", "CLN-06",
                "CLN-11", "CLN-21"}
SAFETY_WORDS = ("ipsg", "identifier", "sterile", "red-flag", "cold-chain")

SETTING_LABEL = {"in_hospital": "Hospital hub", "outside_hospital": "Patient home / field"}


def _asset(name: str) -> str:
    for base in (os.path.join(BUNDLE_DIR, "native_ui", "assets"), os.path.join(os.path.dirname(__file__), "assets")):
        p = os.path.join(base, name)
        if os.path.exists(p):
            return p
    raise FileNotFoundError(name)


@lru_cache(maxsize=1)
def load() -> dict[str, dict[str, Any]]:
    with open(_asset("sop_pathways.json"), "r", encoding="utf-8") as fh:
        return json.load(fh)


def pathway(key: str) -> dict[str, Any]:
    data = load()
    return data.get(key) or data["routine_visit"]


def service_for(key: str) -> str:
    return next((svc for k, _n, svc in PATHWAYS if k == key), "nursing")


def is_safety_critical(step: dict[str, Any]) -> bool:
    name = str(step.get("name") or "").lower()
    return str(step.get("procedure_code") or "") in SAFETY_CODES or any(w in name for w in SAFETY_WORDS)


def metrics(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Step count, minutes spent outside / inside the hospital, safety-critical count, most frequent role."""
    outside = sum(float(s.get("work_duration_sec") or 0) for s in steps if s.get("setting") == "outside_hospital")
    inside = sum(float(s.get("work_duration_sec") or 0) for s in steps if s.get("setting") != "outside_hospital")
    roles: dict[str, int] = {}
    for s in steps:
        r = s.get("role") or "Field Nurse"
        roles[r] = roles.get(r, 0) + 1
    primary = max(roles.items(), key=lambda kv: kv[1])[0] if roles else "—"
    return {
        "steps": len(steps),
        "outside_min": round(outside / 60.0, 1),
        "inside_min": round(inside / 60.0, 1),
        "total_min": round((outside + inside) / 60.0, 1),
        "safety_critical": sum(1 for s in steps if is_safety_critical(s)),
        "primary_role": primary,
    }


def home_minutes(key: str) -> float:
    """Minutes of care at the patient's home for a pathway: the on-site steps, without the driving."""
    steps = pathway(key).get("steps", [])
    sec = sum(float(s.get("work_duration_sec") or 0) for s in steps
              if s.get("setting") == "outside_hospital" and s.get("category") != "transport")
    return round(sec / 60.0, 1)


def hospital_minutes(key: str) -> float:
    """Minutes of preparation and documentation at the hospital hub (once per trip, not per patient)."""
    steps = pathway(key).get("steps", [])
    return round(sum(float(s.get("work_duration_sec") or 0) for s in steps if s.get("setting") != "outside_hospital") / 60.0, 1)


def all_steps(exclude: tuple[str, ...] = ("all_combined",)) -> list[dict[str, Any]]:
    """Every step of every pathway (each tagged with its pathway), for searching across all procedures.
    The master blueprint repeats the other pathways, so it is left out by default."""
    out = []
    for key, name, _svc in PATHWAYS:
        if key in exclude:
            continue
        for st in pathway(key).get("steps", []):
            out.append({**st, "pathway_key": key, "pathway_name": name})
    return out


def filter_steps(steps: list[dict[str, Any]], text: str = "", setting: str = "all") -> list[dict[str, Any]]:
    q = (text or "").strip().lower()
    out = steps
    if setting != "all":
        out = [s for s in out if s.get("setting") == setting]
    if q:
        out = [s for s in out if q in str(s.get("name") or "").lower() or q in str(s.get("role") or "").lower()
               or q in str(s.get("procedure_code") or "").lower()]
    return out
