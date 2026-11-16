"""Alexandria, Egypt — Home Care Services Process Checking Tools.

Implements the 5 Process Checking modules:
1. Alexandria District Coordinates & Street Grid / Geodesic Distance Estimator
2. Steps Breakdown with ASME Classification & Setting (In-Hospital vs Outside)
3. Standard Procedure Time, Branching Pathways & Role-Based Critical Path
4. Alexandria Traffic Scenario Simulation (Congestion & Delay Model)
5. Lean Optimization Engine with Traceable Calculated Scenarios (Conservative / Base / Optimistic)

All benchmarks are traceable to Saudi German Health Clinical SOPs & JCI Standards.
Distances and traffic calculations are clearly labeled as grid / simulation models.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from google.antigravity import ToolContext
from procedure_catalog import (
    CATALOG_BY_CODE,
    CLINICAL_PROCEDURES_AFTER_DEPARTURE,
    DEFAULT_BENCHMARK_SOURCE,
    DEFAULT_CLINICAL_OWNER,
    DEFAULT_IDEAL_TRANSIT_SPEED_MPS,
    DEFAULT_REVIEW_DATE,
    DEFAULT_SAFETY_NOTE,
    PROCEDURE_CATALOG,
    evaluate_ideal_time,
    is_safety_critical_step,
    match_clinical_procedure_code,
)


def _get_locations(ctx: ToolContext) -> dict[str, dict[str, float]]:
    return ctx.get_state("locations", {})


def _is_gps_coord(p1: dict[str, float], p2: dict[str, float]) -> bool:
    x1 = float(p1.get("lat", p1.get("x", 0.0)))
    y1 = float(p1.get("lon", p1.get("y", 0.0)))
    x2 = float(p2.get("lat", p2.get("x", 0.0)))
    y2 = float(p2.get("lon", p2.get("y", 0.0)))
    return 20.0 <= x1 <= 35.0 and 25.0 <= y1 <= 36.0 and 20.0 <= x2 <= 35.0 and 25.0 <= y2 <= 36.0


def _compute_pair_distance(
    p1: dict[str, float], p2: dict[str, float], metric: str = "manhattan"
) -> float:
    """Computes distance in meters between two stations (supports GPS Lat/Lon or local meter grid)."""
    metric_lower = metric.lower().strip()
    if _is_gps_coord(p1, p2):
        lat1_deg = float(p1.get("lat", p1.get("x", 0.0)))
        lon1_deg = float(p1.get("lon", p1.get("y", 0.0)))
        lat2_deg = float(p2.get("lat", p2.get("x", 0.0)))
        lon2_deg = float(p2.get("lon", p2.get("y", 0.0)))

        # Geodesic Haversine distance in meters
        lat1 = math.radians(lat1_deg)
        lon1 = math.radians(lon1_deg)
        lat2 = math.radians(lat2_deg)
        lon2 = math.radians(lon2_deg)
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        )
        c = 2 * math.asin(math.sqrt(a))
        haversine_m = 6_371_000.0 * c

        if metric_lower in {"osrm", "driving", "road", "real_road"}:
            try:
                import alexandria_router
                res = alexandria_router.get_road_route_directions(lat1_deg, lon1_deg, lat2_deg, lon2_deg)
                return float(res.get("distance_m", haversine_m * 1.25))
            except Exception:
                pass

        if metric_lower in {"haversine", "euclidean", "straight_line"}:
            return haversine_m

        # Manhattan (Alexandria Urban Street Grid: Corniche / Abu Qir Rd + Cross Streets)
        # Using ~1.15 Alexandrian street curvature factor over orthogonal distance
        avg_lat_rad = math.radians((lat1_deg + lat2_deg) / 2.0)
        lat_m = abs(lat2_deg - lat1_deg) * 111_132.0
        lon_m = abs(lon2_deg - lon1_deg) * 111_320.0 * math.cos(avg_lat_rad)
        return (lat_m + lon_m) * 1.05

    dx = abs(float(p2.get("x", 0.0)) - float(p1.get("x", 0.0)))
    dy = abs(float(p2.get("y", 0.0)) - float(p1.get("y", 0.0)))
    if metric_lower in {"euclidean", "straight_line"}:
        return math.hypot(dx, dy)
    return dx + dy


def define_locations(locations_json: str, ctx: ToolContext) -> str:
    """Registers or updates Home Care service locations in Alexandria, Egypt.

    Args:
        locations_json: JSON object mapping location names to {"x": lat, "y": lon}
            GPS coordinates in Alexandria (or local meter coordinates).
        ctx: Injected tool context.
    """
    try:
        parsed = json.loads(locations_json)
    except json.JSONDecodeError as exc:
        return f"Error parsing locations_json: {exc}"

    if not isinstance(parsed, dict):
        return "Error: locations_json must be a JSON object mapping names to coordinate dicts."

    locs = _get_locations(ctx)
    for name, coords in parsed.items():
        if isinstance(coords, dict):
            locs[str(name)] = {k: float(v) for k, v in coords.items()}
    ctx.set_state("locations", locs)
    return (
        f"Registered {len(parsed)} Alexandria location(s). Total active locations ({len(locs)}): "
        + ", ".join(sorted(locs.keys()))
    )


def calculate_distance(
    route_locations_csv: str,
    metric: str,
    ctx: ToolContext,
) -> str:
    """Calculates segment-by-segment and total travel distance across Alexandria Home Care stops.

    Args:
        route_locations_csv: Comma-separated sequence of Alexandria location names in order of travel.
        metric: Distance formula: "manhattan" (Alexandria urban street grid estimate),
            "haversine" (straight-line geodesic estimate), or "euclidean".
        ctx: Injected tool context.
    """
    locs = _get_locations(ctx)
    stops = [s.strip() for s in route_locations_csv.split(",") if s.strip()]
    if len(stops) < 2:
        return "Error: Provide at least two comma-separated location names."

    missing = [s for s in stops if s not in locs]
    if missing:
        return (
            f"Error: Unknown location(s): {missing}. "
            f"Known locations are: {list(locs.keys())}. "
            "Use define_locations first if adding new locations."
        )

    segments: list[dict[str, Any]] = []
    total_dist = 0.0
    for i in range(len(stops) - 1):
        origin, dest = stops[i], stops[i + 1]
        d = _compute_pair_distance(locs[origin], locs[dest], metric=metric)
        total_dist += d
        segments.append(
            {
                "leg": i + 1,
                "from": origin,
                "to": dest,
                "distance_m": round(d, 1),
                "distance_km": round(d / 1000.0, 2),
            }
        )

    is_grid = metric.lower().strip() not in {"haversine", "euclidean", "straight_line"}
    result = {
        "city": "Alexandria, Egypt",
        "metric": metric.lower(),
        "metric_label": (
            "Alexandria Street Grid Estimate (Orthogonal Manhattan Model)"
            if is_grid
            else "Direct Geodesic Estimate (Haversine Straight-Line)"
        ),
        "estimation_method": (
            "Alexandria orthogonal street-grid approximation (Corniche & Abu Qir Rd axes)"
            if is_grid
            else "Straight-line spherical geodesic (Haversine formula)"
        ),
        "disclaimer": (
            "Distances are mathematical approximations based on Alexandria district coordinates; "
            "they are grid/geodesic estimates rather than live turn-by-turn road navigation."
        ),
        "stops_count": len(stops),
        "total_distance_m": round(total_dist, 1),
        "total_distance_km": round(total_dist / 1000.0, 2),
        "segments": segments,
    }
    return json.dumps(result, indent=2)


def _resolve_step_setting(step: dict[str, Any]) -> str:
    """Determines whether a step is performed 'in_hospital' or 'outside_hospital'."""
    raw = str(step.get("setting") or "").strip().lower().replace("-", "_").replace(" ", "_")
    if raw in {"in_hospital", "hospital", "inside", "inside_hospital", "hub", "internal"}:
        return "in_hospital"
    if raw in {"outside_hospital", "outside", "field", "home", "patient_home", "external", "transit"}:
        return "outside_hospital"

    cat = str(step.get("category", "operation")).strip().lower()
    if cat == "transport":
        return "outside_hospital"

    low = str(step.get("name", "")).strip().lower()
    if any(
        w in low
        for w in (
            "departure",
            "depart ",
            "drive",
            "transit",
            "en route",
            "travel to",
            "deliver sample",
            "deliver blood",
            "deliver specimen",
            "doctor perform",
            "perform the exam",
            "examination",
            "direct clinical care",
            "wound",
            "dressing",
            "physiotherapy",
            "iv ",
            "injection",
            "blood draw",
            "vital",
            "spo2",
            "glucose",
            "bedside",
            "used consumables",
            "amount of visit",
            "nurse aid",
            "sidi gaber",
            "sidi_gaber",
            "gleem",
            "louran",
            "miami",
            "stanley",
            "san stefano",
            "raml",
            "patient home",
        )
    ):
        return "outside_hospital"
    if "collection" in low and "data collection" not in low:
        return "outside_hospital"

    if any(
        w in low
        for w in (
            "call center",
            "telesales",
            "contact hc nursing supervisor",
            "triaging",
            "triage",
            "er department",
            "ambulance",
            "contact transportation",
            "check car",
            "opd",
            "criticality",
            "reschedule",
            "rescudle",
            "inform the patient",
            "ask the patient",
            "confirm with",
            "confirm wtih",
            "availability",
            "avilablity",
            "avilability",
            "aviliablity",
            "referral",
            "required devices",
            "er store",
            "icu store",
            "from store",
            "house supervisor",
            "request from home care",
            "accept the request",
            "borrowed",
            "borrowing",
            "gate pass",
            "permission",
            "home visit box",
            "prepare kit",
            "briefing",
            "restock",
            "submit charges",
            "medical sec",
            "whatsoever group",
            "reception",
            "finalize the bill",
            "data collection",
            "compensation",
            "bonus",
            "revision",
            "saudi german",
            "alex west",
        )
    ):
        return "in_hospital"

    from_loc = str(step.get("from_location", "")).strip().lower()
    to_loc = str(step.get("to_location", "")).strip().lower()
    hub_ids = {"", "saudi_german_hospital_alex_west_hub"}
    if (from_loc not in hub_ids and "hub" not in from_loc) or (
        to_loc not in hub_ids and "hub" not in to_loc
    ):
        return "outside_hospital"

    return "outside_hospital" if cat == "operation" else "in_hospital"


def _infer_step_role(step: dict[str, Any]) -> str:
    """Infers the responsible professional role for a step if not explicitly set."""
    if step.get("role"):
        return str(step["role"])
    name = (step.get("name") or "").lower()
    cat = (step.get("category") or "").lower()

    if "call center" in name or "call received" in name:
        return "Call Center Agent"
    if "telesales" in name:
        return "TeleSales Specialist"
    if "nursing supervisor" in name:
        return "HC Nursing Supervisor"
    if "triaging" in name or "triage" in name:
        return "Triage Physician"
    if "er department" in name or "emergency" in name:
        return "ER Triage Officer"
    if "ambulance" in name:
        return "Paramedic / Ambulance Dispatcher"
    if any(w in name for w in ("car avilability", "car availability", "contact transportation")):
        return "Transport Coordinator"
    if "opd manager" in name:
        return "OPD Manager"
    if any(w in name for w in ("inform the patient", "confirm with", "confirm wtih", "criticality")):
        return "Home Care Coordinator"
    if any(w in name for w in ("rescudle", "reschedule")):
        return "Home Care Scheduler"
    if "doctor availability" in name:
        return "Medical Staff Scheduler"
    if any(w in name for w in ("referral the patient to opd", "refer the patient", "nearest hospital")):
        return "Triage Officer"
    if "required devices" in name:
        return "Biomedical / Nurse"
    if any(w in name for w in ("er store", "icu store", "store", "borrowing form", "borrowed from")):
        return "Store Keeper (ER/ICU Depot)"
    if "house supervisor" in name:
        return "House Supervisor"
    if any(w in name for w in ("request from home care", "accept the request from home care")):
        return "Home Care Coordinator"
    if "gate pass" in name:
        return "Hospital Security Officer"
    if "permission" in name:
        return "Medical Administration Officer"
    if "prepare the home visit box" in name or "prepare kit" in name:
        return "Field Nurse"
    if cat == "transport" or any(w in name for w in ("departure", "drive", "transit")):
        return "Driver & Mobile Team"
    if any(w in name for w in ("doctor perform", "examination", "consultation")):
        return "Home Care Physician"
    if any(w in name for w in ("used consumables", "nurse aid", "amount of visit", "collection")):
        return "Field Nurse"
    if any(w in name for w in ("submit charges", "medical sec", "charges the consumables")):
        return "Medical Secretary"
    if any(w in name for w in ("whatsoever group", "reception charges", "reception")):
        return "Hospital Receptionist"
    if "finalize the bill" in name:
        return "Billing Officer"
    if "data collection" in name:
        return "Quality / MRD Registrar"
    if "compensation" in name:
        return "Payroll / HR Officer"
    if "bonus" in name or "revision" in name:
        return "Finance Controller"

    return "Field Nurse" if step.get("setting") == "outside_hospital" else "Home Care Coordinator"


def _infer_step_pathways(step: dict[str, Any]) -> list[str]:
    """Infers the decision branches/pathways a step belongs to."""
    if step.get("pathways") and isinstance(step["pathways"], list):
        return step["pathways"]
    name = (step.get("name") or "").lower()
    sid = int(step.get("step_id", 0))

    # Emergency Pathway (Alternative branch at Triage)
    if sid in (5, 6, 7) or any(w in name for w in ("er department", "ambulance", "emergency referral", "red-flag", "stabilization")):
        return ["emergency_transfer", "all_combined"]

    # Reschedule Pathway (Alternative branch when patient/doctor unavailable)
    if sid in (12, 13) or any(w in name for w in ("reschedule", "rescudle")):
        return ["reschedule", "all_combined"]

    # OPD Referral Pathway (Alternative branch for non-homecare eligible cases)
    if sid in (15, 16) or any(w in name for w in ("referral the patient to opd", "refer patient to sgh outpatient", "nearest hospital")):
        return ["opd_referral", "all_combined"]

    # Lab Sampling specific steps
    if any(w in name for w in ("phlebotom", "venipuncture", "vacutainer", "blood collection", "specimen", "approval desk", "diagnostic laboratory")):
        return ["lab_sampling", "all_combined"]

    # Physiotherapy specific steps
    if any(w in name for w in ("physiotherap", "rehabilitation", "electrotherapy", "mobility")):
        return ["physiotherapy", "all_combined"]

    # Doctor Visit specific steps
    if any(w in name for w in ("borrowing form", "biomedical", "fixed asset", "doctor perform", "doctor home examination", "physician")):
        return ["doctor_visit", "routine_visit", "all_combined"]

    # Common Intake Steps belong to all pathways
    if sid in (1, 2, 3, 4, 11) or any(w in name for w in ("call center", "telesales", "nursing supervisor", "triaging", "criticality")):
        return [
            "routine_visit",
            "doctor_visit",
            "lab_sampling",
            "physiotherapy",
            "emergency_transfer",
            "reschedule",
            "opd_referral",
            "all_combined",
        ]

    # Standard Home Care Visit Steps
    return ["routine_visit", "doctor_visit", "lab_sampling", "physiotherapy", "all_combined"]


# Pathway definitions for clear management distinction across all Home Visit Types
PATHWAY_DEFINITIONS: dict[str, dict[str, Any]] = {
    "routine_visit": {
        "id": "routine_visit",
        "name": "Routine Nursing Care & Wound Visit",
        "badge": "🩺 Nursing Flow",
        "description": "Standard patient journey: Intake → Logistics/Kitting → Field Travel → Embedded Clinical Care → Bedside Billing & Closure.",
        "is_default": True,
    },
    "doctor_visit": {
        "id": "doctor_visit",
        "name": "Doctor Home Visit & Clinical Exam",
        "badge": "👨‍⚕️ Doctor Visit",
        "description": "Physician home consultation: Intake → OPD clearance → Biomedical/Fixed Asset device loan → ER/ICU store consumables → Doctor clinical exam → Billing & bonus.",
        "is_default": False,
    },
    "lab_sampling": {
        "id": "lab_sampling",
        "name": "Diagnostic Lab Sampling & Phlebotomy",
        "badge": "🩸 Lab Sampling",
        "description": "Home phlebotomy & diagnostics: WhatsApp test request → Cash pricing or Insurance Approval Desk pre-authorization → Lab tube selection → Home specimen collection → Lab handover.",
        "is_default": False,
    },
    "physiotherapy": {
        "id": "physiotherapy",
        "name": "Home Physiotherapy & Rehabilitation",
        "badge": "🏃 Physiotherapy",
        "description": "Rehabilitation packages: Inpatient/External referral → Assessment visit → Physiotherapy Coordinator package quotation & scheduling → In-home therapy sessions → Bonus dispensing.",
        "is_default": False,
    },
    "emergency_transfer": {
        "id": "emergency_transfer",
        "name": "Emergency Hospital Transfer Pathway",
        "badge": "🚨 Emergency Branch",
        "description": "Red-flag triage alternative: Patient redirected to ER / Ambulance or car dispatch; immediate nearest hospital diversion if critical.",
        "is_default": False,
    },
    "reschedule": {
        "id": "reschedule",
        "name": "Patient Reschedule Pathway",
        "badge": "📅 Reschedule Branch",
        "description": "Scheduling conflict alternative: Patient slot rebooked for nearest availability after triage assessment.",
        "is_default": False,
    },
    "opd_referral": {
        "id": "opd_referral",
        "name": "OPD Clinic / Nearest Hospital Referral",
        "badge": "🏥 OPD Referral Branch",
        "description": "Clinic diversion alternative: Patient referred directly to outpatient hospital clinic when doctor or transportation is unavailable.",
        "is_default": False,
    },
    "all_combined": {
        "id": "all_combined",
        "name": "Master Home Care Process Chart (All 41 Steps)",
        "badge": "📑 Master Catalog",
        "description": "Administrative process-engineering view: Audits all decision branches, equipment loans, and alternative pathways together.",
        "is_default": False,
    },
}


def register_procedure_steps(
    procedure_name: str,
    steps_json: str,
    distance_metric: str,
    ctx: ToolContext,
) -> str:
    """Registers an Alexandria Home Care Process Chart and computes Steps Breakdown & distances.

    Args:
        procedure_name: Unique name of the home care procedure.
        steps_json: JSON array of step objects with step_id, name, setting
            ("in_hospital" or "outside_hospital"), category
            ("operation", "transport", "inspection", "delay", "storage"),
            from_location, to_location, work_duration_sec, parallelizable, role, depends_on, pathways.
        distance_metric: "manhattan" (Alexandria road grid) or "haversine" (direct GPS).
        ctx: Injected tool context.
    """
    try:
        raw_steps = json.loads(steps_json)
    except json.JSONDecodeError as exc:
        return f"Error parsing steps_json: {exc}"

    if not isinstance(raw_steps, list) or not raw_steps:
        return "Error: steps_json must be a non-empty JSON list of step objects."

    locs = _get_locations(ctx)
    enriched_steps: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {}
    category_work_sec: dict[str, float] = {}
    setting_counts: dict[str, int] = {"in_hospital": 0, "outside_hospital": 0}
    setting_work_sec: dict[str, float] = {"in_hospital": 0.0, "outside_hospital": 0.0}
    role_work_sec: dict[str, float] = {}
    total_distance_m = 0.0

    for idx, step in enumerate(raw_steps, start=1):
        cat = str(step.get("category", "operation")).lower().strip()
        setting = _resolve_step_setting(step)
        setting_label = "In Hospital" if setting == "in_hospital" else "Outside Hospital"
        from_loc = str(step.get("from_location", "")).strip()
        to_loc = str(step.get("to_location", from_loc)).strip()
        work_sec = float(step.get("work_duration_sec", 0.0))
        parallel = bool(step.get("parallelizable", False))
        role = _infer_step_role(step)
        pathways = _infer_step_pathways(step)
        depends_on = step.get("depends_on") or ([idx - 1] if idx > 1 and not parallel else [])
        overlap_with = str(step.get("overlap_with") or "").strip()

        dist_m = 0.0
        if step.get("route_distance_override_m") is not None:
            dist_m = float(step["route_distance_override_m"])
        elif from_loc and to_loc and from_loc != to_loc:
            if from_loc in locs and to_loc in locs:
                dist_m = _compute_pair_distance(
                    locs[from_loc], locs[to_loc], metric=distance_metric
                )
            elif "distance_m" in step:
                dist_m = float(step["distance_m"])
        elif "distance_m" in step:
            dist_m = float(step["distance_m"])

        visited_locs = list(
            step.get("visited_locations")
            or ([from_loc, to_loc] if (from_loc and to_loc and from_loc != to_loc) else ([from_loc] if from_loc else []))
        )

        total_distance_m += dist_m
        is_value_added = cat == "operation"

        category_counts[cat] = category_counts.get(cat, 0) + 1
        category_work_sec[cat] = category_work_sec.get(cat, 0.0) + work_sec
        setting_counts[setting] = setting_counts.get(setting, 0) + 1
        setting_work_sec[setting] = setting_work_sec.get(setting, 0.0) + work_sec
        role_work_sec[role] = role_work_sec.get(role, 0.0) + work_sec

        enriched_steps.append(
            {
                "step_id": step.get("step_id", idx),
                "name": step.get("name", f"Step {idx}"),
                "setting": setting,
                "setting_label": setting_label,
                "category": cat,
                "value_classification": "Value-Added (VA)"
                if is_value_added
                else "Non-Value-Added (NVA)",
                "role": role,
                "pathways": pathways,
                "depends_on": depends_on,
                "overlap_with": overlap_with,
                "from_location": from_loc,
                "to_location": to_loc,
                "visited_locations": visited_locs,
                "procedure_code": str(step.get("procedure_code") or "").strip(),
                "safety_critical": bool(
                    step.get("safety_critical")
                    or is_safety_critical_step(
                        name=str(step.get("name") or ""),
                        code=str(step.get("procedure_code") or "").strip(),
                        category=cat,
                        setting=setting,
                    )
                ),
                "do_not_compress": bool(
                    step.get("safety_critical")
                    or is_safety_critical_step(
                        name=str(step.get("name") or ""),
                        code=str(step.get("procedure_code") or "").strip(),
                        category=cat,
                        setting=setting,
                    )
                ),
                "distance_m": round(dist_m, 1),
                "distance_km": round(dist_m / 1000.0, 2),
                "work_duration_sec": round(work_sec, 1),
                "parallelizable": parallel,
            }
        )

    procedures = ctx.get_state("procedures", {})
    procedures[procedure_name] = {
        "procedure_name": procedure_name,
        "distance_metric": distance_metric,
        "steps": enriched_steps,
    }
    ctx.set_state("procedures", procedures)

    va_steps = sum(
        1 for s in enriched_steps if s["value_classification"] == "Value-Added (VA)"
    )
    nva_steps = len(enriched_steps) - va_steps

    breakdown_summary = {
        "procedure_name": procedure_name,
        "total_steps": len(enriched_steps),
        "value_added_steps": va_steps,
        "non_value_added_steps": nva_steps,
        "in_hospital_steps": setting_counts["in_hospital"],
        "outside_hospital_steps": setting_counts["outside_hospital"],
        "in_hospital_work_sec": round(setting_work_sec["in_hospital"], 1),
        "outside_hospital_work_sec": round(setting_work_sec["outside_hospital"], 1),
        "steps_by_setting": setting_counts,
        "work_duration_by_setting_sec": {
            k: round(v, 1) for k, v in setting_work_sec.items()
        },
        "steps_by_category": category_counts,
        "work_duration_by_category_sec": {
            k: round(v, 1) for k, v in category_work_sec.items()
        },
        "work_duration_by_role_sec": {
            k: round(v, 1) for k, v in role_work_sec.items()
        },
        "total_route_distance_m": round(total_distance_m, 1),
        "total_route_distance_km": round(total_distance_m / 1000.0, 2),
        "pathways_summary": {
            pid: {
                "id": pid,
                "name": pdata["name"],
                "badge": pdata["badge"],
                "steps_count": sum(1 for s in enriched_steps if pid in s.get("pathways", [])),
            }
            for pid, pdata in PATHWAY_DEFINITIONS.items()
        },
        "steps_breakdown": enriched_steps,
    }
    return json.dumps(breakdown_summary, indent=2)


def calculate_procedure_time(
    procedure_name: str,
    walking_speed_mps: float,
    setup_time_sec: float,
    buffer_allowance_pct: float,
    ctx: ToolContext,
    selected_pathway: str = "routine_visit",
) -> str:
    """Calculates total Alexandria Home Care procedure time, transit time, critical path, and Direct Care Ratio.

    Evaluates specific decision branches/pathways (Routine Visit vs Emergency Transfer vs Reschedule)
    so alternative branches are not summed into one patient journey.
    Separates staff labor effort (person-minutes) from patient waiting and elapsed journey time.
    Uses unified baseline across all modules.
    """
    procedures = ctx.get_state("procedures", {})
    if procedure_name not in procedures:
        return (
            f"Error: Procedure '{procedure_name}' not found. "
            f"Available procedures: {list(procedures.keys())}. "
            "Call register_procedure_steps first."
        )

    speed = max(0.1, float(walking_speed_mps))
    proc = procedures[procedure_name]
    all_steps = proc["steps"]

    # Filter steps for the active pathway
    if selected_pathway and selected_pathway in PATHWAY_DEFINITIONS:
        active_steps = [
            s for s in all_steps if selected_pathway in s.get("pathways", ["routine_visit", "all_combined"])
        ]
        if not active_steps:
            active_steps = all_steps
    else:
        selected_pathway = "routine_visit"
        active_steps = [
            s for s in all_steps if "routine_visit" in s.get("pathways", ["routine_visit", "all_combined"])
        ] or all_steps

    step_timings: list[dict[str, Any]] = []
    total_work_sec = 0.0
    total_travel_sec = 0.0
    total_ideal_work_sec = 0.0
    total_ideal_travel_sec = 0.0
    in_hosp_work_sec = 0.0
    out_hosp_work_sec = 0.0
    in_hosp_step_total_sec = 0.0
    out_hosp_step_total_sec = 0.0
    va_time_sec = 0.0
    patient_waiting_time_sec = 0.0
    parallel_savings_sec = 0.0
    role_effort_sec: dict[str, float] = {}
    status_counts = {"on_ideal": 0, "over_ideal": 0, "under_ideal": 0, "no_standard": 0}

    first_departure_idx = None
    for i, stp in enumerate(active_steps):
        stp_name = (stp.get("name") or "").lower()
        if stp.get("category") == "transport" or any(w in stp_name for w in ("departure", "drive", "transit", "سفر")):
            first_departure_idx = i
            break

    # Calculate step timings with role dependencies and staff effort
    prev_role = None
    for idx, s in enumerate(active_steps):
        setting = s.get("setting") or _resolve_step_setting(s)
        setting_label = s.get("setting_label") or (
            "In Hospital" if setting == "in_hospital" else "Outside Hospital"
        )
        work_sec = float(s["work_duration_sec"])
        dist_m = float(s["distance_m"])
        travel_sec = dist_m / speed if dist_m > 0 else 0.0
        step_total_sec = work_sec + travel_sec
        role = s.get("role") or _infer_step_role(s)
        role_effort_sec[role] = role_effort_sec.get(role, 0.0) + work_sec

        is_outside = (setting == "outside_hospital")
        name_lower = (s.get("name") or "").lower()
        is_transport = (
            s.get("category") == "transport"
            or any(w in name_lower for w in ("departure", "drive", "transit", "سفر"))
        )

        is_clinical_after_departure = (
            is_outside
            and not is_transport
            and s.get("category") not in ("storage", "delay", "transport")
            and (
                s.get("category") == "operation"
                or any(
                    w in name_lower
                    for w in (
                        "examination",
                        "doctor perform",
                        "clinical exam",
                        "wound dressing",
                        "infusion",
                        "catheter",
                        "physiotherapy",
                        "injection",
                        "blood draw",
                        "كشف",
                        "فحص طبي",
                        "غيار جروح",
                    )
                )
            )
        )

        if is_clinical_after_departure:
            step_phase = "clinical_procedure"
            step_phase_label = "🩺 Clinical Procedure (After Departure)"
        elif is_transport:
            step_phase = "transit"
            step_phase_label = "🚗 Road Transit (Alexandria Grid)"
        elif is_outside:
            step_phase = "outside_support"
            step_phase_label = "🏡 Field Support at Patient Home"
        elif first_departure_idx is None or idx < first_departure_idx:
            step_phase = "in_hospital_predeparture"
            step_phase_label = "🏥 In-Hospital Preparation & Release"
        else:
            step_phase = "in_hospital_postvisit"
            step_phase_label = "🏥 In-Hospital Billing & Closure"

        # Benchmark evaluation with safety-first clinical guidelines
        code = str(s.get("procedure_code") or "").strip()
        auto_matched = False

        if is_clinical_after_departure:
            if not code or not code.startswith("CLN-") or code not in CATALOG_BY_CODE:
                code = match_clinical_procedure_code(s.get("name", ""))
                auto_matched = True
            cat_item = CATALOG_BY_CODE.get(code)
            ideal_work_sec = float(cat_item["ideal_sec"]) if cat_item else work_sec
            ideal_tol = float(cat_item["tolerance_pct"]) if cat_item else 15.0
            ideal_travel_sec = dist_m / DEFAULT_IDEAL_TRANSIT_SPEED_MPS if dist_m > 0 else 0.0
            ideal_step_total_sec = ideal_work_sec + ideal_travel_sec
            eval_res = evaluate_ideal_time(work_sec, ideal_work_sec if cat_item else 0.0, ideal_tol)
            status_counts[eval_res["status"]] = status_counts.get(eval_res["status"], 0) + 1
            has_procedure_benchmark = True
            proc_display_name = cat_item["name"] if cat_item else "Embedded Clinical Procedure"
            proc_group = cat_item["group"] if cat_item else "Clinical Care"
            benchmark_source = cat_item.get("source", DEFAULT_BENCHMARK_SOURCE) if cat_item else DEFAULT_BENCHMARK_SOURCE
            benchmark_owner = cat_item.get("owner", DEFAULT_CLINICAL_OWNER) if cat_item else DEFAULT_CLINICAL_OWNER
            benchmark_review_date = cat_item.get("review_date", DEFAULT_REVIEW_DATE) if cat_item else DEFAULT_REVIEW_DATE
            benchmark_safety_note = eval_res.get("safety_note", DEFAULT_SAFETY_NOTE)
        else:
            cat_item = None
            code = ""
            auto_matched = False
            ideal_work_sec = work_sec
            ideal_tol = 0.0
            ideal_travel_sec = dist_m / DEFAULT_IDEAL_TRANSIT_SPEED_MPS if dist_m > 0 else 0.0
            ideal_step_total_sec = ideal_work_sec + ideal_travel_sec
            eval_res = {
                "status": "workflow",
                "status_label": "— Case Workflow —",
                "variance_sec": 0.0,
                "variance_min": 0.0,
                "variance_pct": 0.0,
                "tolerance_band_sec": 0.0,
                "efficiency_pct": 100.0,
                "safety_note": "Workflow step; non-clinical task.",
            }
            has_procedure_benchmark = False
            proc_display_name = "Case Logistics & Workflow"
            proc_group = "Logistics"
            benchmark_source = DEFAULT_BENCHMARK_SOURCE
            benchmark_owner = DEFAULT_CLINICAL_OWNER
            benchmark_review_date = DEFAULT_REVIEW_DATE
            benchmark_safety_note = "Standard hospital operational workflow."

        total_work_sec += work_sec
        total_travel_sec += travel_sec
        total_ideal_work_sec += ideal_work_sec
        total_ideal_travel_sec += ideal_travel_sec

        if setting == "in_hospital":
            in_hosp_work_sec += work_sec
            in_hosp_step_total_sec += step_total_sec
        else:
            out_hosp_work_sec += work_sec
            out_hosp_step_total_sec += step_total_sec

        if s.get("category") == "operation":
            va_time_sec += work_sec
        elif s.get("category") == "delay":
            patient_waiting_time_sec += work_sec

        # Calculate realistic parallel savings based on role differentiation & dependency
        is_parallelizable = s.get("parallelizable", False)
        can_overlap = False
        overlap_role_detail = ""
        if is_parallelizable:
            # Overlap is realistic if performed by a different role concurrently
            if prev_role and prev_role != role:
                can_overlap = True
                saved = work_sec * 0.40  # 40% realistic critical-path compression
                parallel_savings_sec += saved
                overlap_role_detail = f"Concurrent: {role} overlaps with {prev_role}"
            else:
                can_overlap = True
                saved = work_sec * 0.25
                parallel_savings_sec += saved
                overlap_role_detail = f"Internal prep overlap ({role})"
        prev_role = role

        step_timings.append(
            {
                "step_id": s["step_id"],
                "name": s["name"],
                "setting": setting,
                "setting_label": setting_label,
                "category": s["category"],
                "role": role,
                "pathways": s.get("pathways", []),
                "is_clinical_after_departure": is_clinical_after_departure,
                "has_procedure_benchmark": has_procedure_benchmark,
                "step_phase": step_phase,
                "step_phase_label": step_phase_label,
                "procedure_code": code,
                "procedure_name": proc_display_name,
                "procedure_group": proc_group,
                "benchmark_source": benchmark_source,
                "benchmark_owner": benchmark_owner,
                "benchmark_review_date": benchmark_review_date,
                "benchmark_safety_note": benchmark_safety_note,
                "auto_matched": auto_matched,
                "distance_m": dist_m,
                "distance_km": round(dist_m / 1000.0, 2),
                "work_duration_sec": round(work_sec, 1),
                "travel_duration_sec": round(travel_sec, 1),
                "total_step_time_sec": round(step_total_sec, 1),
                "ideal_work_sec": round(ideal_work_sec, 1),
                "ideal_work_min": round(ideal_work_sec / 60.0, 1),
                "ideal_travel_sec": round(ideal_travel_sec, 1),
                "ideal_total_sec": round(ideal_step_total_sec, 1),
                "ideal_total_min": round(ideal_step_total_sec / 60.0, 1),
                "ideal_status": eval_res["status"],
                "ideal_status_label": eval_res["status_label"],
                "ideal_variance_sec": eval_res["variance_sec"],
                "ideal_variance_min": round(eval_res["variance_sec"] / 60.0, 1),
                "ideal_variance_pct": eval_res["variance_pct"],
                "tolerance_pct": ideal_tol,
                "tolerance_band_sec": eval_res.get("tolerance_band_sec", [0, 0]),
                "efficiency_pct": eval_res["efficiency_pct"],
                "parallelizable": is_parallelizable,
                "can_overlap": can_overlap,
                "overlap_detail": overlap_role_detail,
            }
        )

    # UNIFIED BASELINE CALCULATION
    # Baseline Total = Setup Time + Active Work + Travel Time + Buffer Allowance
    in_hosp_total_sec = float(setup_time_sec) + in_hosp_step_total_sec
    out_hosp_total_sec = out_hosp_step_total_sec
    sequential_cycle_sec = float(setup_time_sec) + total_work_sec + total_travel_sec
    buffer_sec = sequential_cycle_sec * (float(buffer_allowance_pct) / 100.0)
    standard_procedure_time_sec = sequential_cycle_sec + buffer_sec

    # Patient elapsed journey time (critical path compression via real role concurrency)
    patient_elapsed_time_sec = max(
        0.0, standard_procedure_time_sec - parallel_savings_sec
    )

    # Staff Labor Effort (Total person-seconds worked across all personnel)
    staff_effort_person_sec = total_work_sec
    staff_effort_person_min = round(staff_effort_person_sec / 60.0, 1)

    va_ratio_pct = (
        (va_time_sec / standard_procedure_time_sec) * 100.0
        if standard_procedure_time_sec > 0
        else 0.0
    )

    # Ideal Benchmark Aggregates
    ideal_seq_cycle_sec = float(setup_time_sec) + total_ideal_work_sec + total_ideal_travel_sec
    ideal_buffer_sec = ideal_seq_cycle_sec * (float(buffer_allowance_pct) / 100.0)
    ideal_standard_time_sec = ideal_seq_cycle_sec + ideal_buffer_sec
    gap_to_ideal_sec = standard_procedure_time_sec - ideal_standard_time_sec

    clinical_after_dep_steps = [
        st for st in step_timings if st.get("is_clinical_after_departure")
    ]
    primary_clinical_proc = clinical_after_dep_steps[0] if clinical_after_dep_steps else None

    embedded_case_proc = None
    if primary_clinical_proc:
        embedded_case_proc = {
            "code": primary_clinical_proc.get("procedure_code"),
            "name": primary_clinical_proc.get("procedure_name"),
            "step_id": primary_clinical_proc.get("step_id"),
            "step_name": primary_clinical_proc.get("name"),
            "actual_sec": primary_clinical_proc.get("work_duration_sec"),
            "actual_min": round(primary_clinical_proc.get("work_duration_sec", 0.0) / 60.0, 1),
            "ideal_sec": primary_clinical_proc.get("ideal_work_sec"),
            "ideal_min": primary_clinical_proc.get("ideal_work_min"),
            "variance_sec": primary_clinical_proc.get("ideal_variance_sec"),
            "variance_min": primary_clinical_proc.get("ideal_variance_min"),
            "variance_pct": primary_clinical_proc.get("ideal_variance_pct"),
            "status": primary_clinical_proc.get("ideal_status"),
            "status_label": primary_clinical_proc.get("ideal_status_label"),
            "efficiency_pct": primary_clinical_proc.get("efficiency_pct"),
            "benchmark_source": primary_clinical_proc.get("benchmark_source"),
            "benchmark_owner": primary_clinical_proc.get("benchmark_owner"),
            "benchmark_review_date": primary_clinical_proc.get("benchmark_review_date"),
            "safety_note": primary_clinical_proc.get("benchmark_safety_note"),
        }

    pathway_meta = PATHWAY_DEFINITIONS.get(selected_pathway, PATHWAY_DEFINITIONS["routine_visit"])

    result = {
        "procedure_name": procedure_name,
        "selected_pathway": selected_pathway,
        "pathway_name": pathway_meta["name"],
        "pathway_badge": pathway_meta["badge"],
        "pathway_description": pathway_meta["description"],
        "pathway_step_count": len(step_timings),
        "total_catalog_steps": len(all_steps),
        "unified_baseline_components": {
            "setup_time_sec": round(float(setup_time_sec), 1),
            "active_work_sec": round(total_work_sec, 1),
            "travel_time_sec": round(total_travel_sec, 1),
            "contingency_buffer_pct": round(float(buffer_allowance_pct), 1),
            "contingency_buffer_sec": round(buffer_sec, 1),
            "baseline_standard_total_sec": round(standard_procedure_time_sec, 1),
            "baseline_standard_total_min": round(standard_procedure_time_sec / 60.0, 1),
        },
        "staff_labor_effort": {
            "total_effort_person_sec": round(staff_effort_person_sec, 1),
            "total_effort_person_min": staff_effort_person_min,
            "role_breakdown_min": {
                r: round(s / 60.0, 1) for r, s in role_effort_sec.items()
            },
        },
        "patient_journey_metrics": {
            "elapsed_cycle_time_sec": round(patient_elapsed_time_sec, 1),
            "elapsed_cycle_time_min": round(patient_elapsed_time_sec / 60.0, 1),
            "patient_waiting_time_sec": round(patient_waiting_time_sec, 1),
            "patient_waiting_time_min": round(patient_waiting_time_sec / 60.0, 1),
            "active_clinical_care_min": round(va_time_sec / 60.0, 1),
            "road_transit_min": round(total_travel_sec / 60.0, 1),
            "hospital_logistics_min": round(in_hosp_step_total_sec / 60.0, 1),
        },
        "walking_speed_mps": round(speed, 2),
        "transit_speed_kmh": round(speed * 3.6, 1),
        "setup_time_sec": round(float(setup_time_sec), 1),
        "total_active_work_sec": round(total_work_sec, 1),
        "total_travel_time_sec": round(total_travel_sec, 1),
        "total_travel_time_min": round(total_travel_sec / 60.0, 1),
        "in_hospital_work_sec": round(in_hosp_work_sec, 1),
        "outside_hospital_work_sec": round(out_hosp_work_sec, 1),
        "in_hospital_total_sec": round(in_hosp_total_sec, 1),
        "in_hospital_total_min": round(in_hosp_total_sec / 60.0, 1),
        "outside_hospital_total_sec": round(out_hosp_total_sec, 1),
        "outside_hospital_total_min": round(out_hosp_total_sec / 60.0, 1),
        "sequential_cycle_time_sec": round(sequential_cycle_sec, 1),
        "buffer_allowance_pct": round(float(buffer_allowance_pct), 1),
        "buffer_time_sec": round(buffer_sec, 1),
        "standard_procedure_time_sec": round(standard_procedure_time_sec, 1),
        "standard_procedure_time_min": round(standard_procedure_time_sec / 60.0, 1),
        "parallel_optimized_critical_path_sec": round(patient_elapsed_time_sec, 1),
        "value_added_time_sec": round(va_time_sec, 1),
        "value_added_ratio_pct": round(va_ratio_pct, 2),
        "theoretical_hourly_throughput_units": round(
            3600.0 / patient_elapsed_time_sec, 2
        )
        if patient_elapsed_time_sec > 0
        else 0.0,
        "embedded_case_procedure": embedded_case_proc,
        "ideal_summary": {
            "ideal_standard_time_sec": round(ideal_standard_time_sec, 1),
            "ideal_standard_time_min": round(ideal_standard_time_sec / 60.0, 1),
            "gap_to_ideal_min": round(gap_to_ideal_sec / 60.0, 1),
            "status_counts": status_counts,
            "governance": {
                "source": DEFAULT_BENCHMARK_SOURCE,
                "owner": DEFAULT_CLINICAL_OWNER,
                "review_date": DEFAULT_REVIEW_DATE,
                "safety_policy": DEFAULT_SAFETY_NOTE,
            },
        },
        "step_timings": step_timings,
    }
    return json.dumps(result, indent=2)


def simulate_realtime_scenario(
    procedure_name: str,
    scenario_name: str,
    walking_speed_mps: float,
    congestion_multiplier: float,
    blocked_locations_csv: str,
    step_delays_json: str,
    target_sla_sec: float,
    ctx: ToolContext,
    setup_time_sec: float = 300.0,
    buffer_allowance_pct: float = 10.0,
    selected_pathway: str = "routine_visit",
) -> str:
    """Simulates an Alexandria Traffic Scenario (Abu Qir Rd / Corniche rush hour, detours, and delays).

    Honest Labeling: Clearly identified as a mathematical congestion & delay simulation model,
    not a live GPS/traffic feed.
    Uses the exact same unified baseline as standard procedure time.
    """
    procedures = ctx.get_state("procedures", {})
    if procedure_name not in procedures:
        return f"Error: Procedure '{procedure_name}' not found."

    try:
        step_delays = json.loads(step_delays_json) if step_delays_json.strip() else {}
    except json.JSONDecodeError as exc:
        return f"Error parsing step_delays_json: {exc}"

    blocked = {
        b.strip() for b in blocked_locations_csv.split(",") if b.strip()
    }
    speed = max(0.1, float(walking_speed_mps))
    congestion = max(1.0, float(congestion_multiplier))

    all_steps = procedures[procedure_name]["steps"]
    steps = [
        s for s in all_steps if selected_pathway in s.get("pathways", ["routine_visit", "all_combined"])
    ] or all_steps

    baseline_work_sec = sum(float(s["work_duration_sec"]) for s in steps)
    baseline_travel_sec = sum(
        (float(s["distance_m"]) / speed) if float(s["distance_m"]) > 0 else 0.0 for s in steps
    )
    baseline_cycle_sec = float(setup_time_sec) + baseline_work_sec + baseline_travel_sec
    baseline_buffer_sec = baseline_cycle_sec * (float(buffer_allowance_pct) / 100.0)
    baseline_total_sec = baseline_cycle_sec + baseline_buffer_sec

    scenario_work_sec = baseline_work_sec
    scenario_travel_sec = 0.0
    injected_delays_total_sec = 0.0
    realtime_steps: list[dict[str, Any]] = []
    bottleneck_step = None
    max_step_time = -1.0

    for s in steps:
        sid = str(s["step_id"])
        work_sec = float(s["work_duration_sec"])
        dist_m = float(s["distance_m"])
        base_travel = (dist_m / speed) if dist_m > 0 else 0.0
        base_step_sec = work_sec + base_travel

        step_locs = set(s.get("visited_locations") or []) | {
            s["from_location"],
            s["to_location"],
        }
        detour_multiplier = 1.35 if (step_locs & blocked) else 1.0
        rt_dist_m = dist_m * detour_multiplier
        rt_travel = ((rt_dist_m / speed) * congestion) if rt_dist_m > 0 else 0.0
        extra_delay_sec = float(step_delays.get(sid, 0.0))
        rt_step_sec = work_sec + rt_travel + extra_delay_sec

        scenario_travel_sec += rt_travel
        injected_delays_total_sec += extra_delay_sec

        setting = s.get("setting") or _resolve_step_setting(s)
        setting_label = s.get("setting_label") or (
            "In Hospital" if setting == "in_hospital" else "Outside Hospital"
        )

        if rt_step_sec > max_step_time:
            max_step_time = rt_step_sec
            bottleneck_step = {
                "step_id": s["step_id"],
                "name": s["name"],
                "setting": setting,
                "setting_label": setting_label,
                "role": s.get("role", "Field Nurse"),
                "scenario_step_sec": round(rt_step_sec, 1),
                "scenario_step_min": round(rt_step_sec / 60.0, 1),
            }

        realtime_steps.append(
            {
                "step_id": s["step_id"],
                "name": s["name"],
                "setting": setting,
                "setting_label": setting_label,
                "role": s.get("role", "Staff"),
                "baseline_sec": round(base_step_sec, 1),
                "scenario_sec": round(rt_step_sec, 1),
                "variance_sec": round(rt_step_sec - base_step_sec, 1),
                "detour_applied": detour_multiplier > 1.0,
                "injected_delay_sec": round(extra_delay_sec, 1),
            }
        )

    scenario_cycle_sec = float(setup_time_sec) + scenario_work_sec + scenario_travel_sec + injected_delays_total_sec
    scenario_buffer_sec = scenario_cycle_sec * (float(buffer_allowance_pct) / 100.0)
    scenario_total_sec = scenario_cycle_sec + scenario_buffer_sec

    variance_total_sec = scenario_total_sec - baseline_total_sec
    sla_breached = (
        scenario_total_sec > float(target_sla_sec)
        if float(target_sla_sec) > 0
        else False
    )

    report = {
        "procedure_name": procedure_name,
        "scenario_name": scenario_name or "Abu Qir Rd & Corniche Peak Traffic Scenario",
        "simulation_disclaimer": (
            "Simulation Model: This calculation uses configured rush-hour speed, congestion multipliers (1.4x), "
            "and detour factors (1.35x). It is a mathematical simulation scenario, not a live road sensor feed."
        ),
        "selected_pathway": selected_pathway,
        "baseline_cycle_time_sec": round(baseline_total_sec, 1),
        "baseline_cycle_time_min": round(baseline_total_sec / 60.0, 1),
        "realtime_cycle_time_sec": round(scenario_total_sec, 1),
        "realtime_cycle_time_min": round(scenario_total_sec / 60.0, 1),
        "scenario_travel_time_min": round(scenario_travel_sec / 60.0, 1),
        "injected_delays_min": round(injected_delays_total_sec / 60.0, 1),
        "time_variance_sec": round(variance_total_sec, 1),
        "time_variance_min": round(variance_total_sec / 60.0, 1),
        "time_impact_pct": round(
            (variance_total_sec / baseline_total_sec) * 100.0, 2
        )
        if baseline_total_sec > 0
        else 0.0,
        "target_sla_sec": round(float(target_sla_sec), 1),
        "target_sla_min": round(float(target_sla_sec) / 60.0, 1),
        "sla_status": "BREACHED" if sla_breached else "COMPLIANT",
        "primary_bottleneck": bottleneck_step,
        "baseline_throughput_per_hr": round(3600.0 / baseline_total_sec, 2)
        if baseline_total_sec > 0
        else 0.0,
        "realtime_throughput_per_hr": round(3600.0 / scenario_total_sec, 2)
        if scenario_total_sec > 0
        else 0.0,
        "step_impacts": realtime_steps,
    }
    return json.dumps(report, indent=2)


def generate_optimization_proposal(
    procedure_name: str,
    walking_speed_mps: float,
    ctx: ToolContext,
    setup_time_sec: float = 300.0,
    buffer_allowance_pct: float = 10.0,
    selected_pathway: str = "routine_visit",
    custom_assumptions: dict[str, float] | None = None,
) -> str:
    """Analyzes an Alexandria Home Care procedure and computes Conservative, Base, and Optimistic optimization scenarios.

    Replaces fixed percentages with calculated editable scenarios:
    - Conservative Case: 25% delay reduction, 20% distance clustering, 25% overlap/digital parallel savings
    - Base Case (Realistic Target): 45% delay reduction, 35% distance clustering, 35% overlap/digital parallel savings
    - Optimistic Case: 70% delay reduction, 50% distance clustering, 50% overlap/digital parallel savings
    - Custom Case: Editable user assumptions

    Uses the exact same baseline (setup + work + travel + buffer) for 100% consistent Before/After metrics.
    Itemizes and clinically explains every claimed saving.
    """
    procedures = ctx.get_state("procedures", {})
    if procedure_name not in procedures:
        return f"Error: Procedure '{procedure_name}' not found."

    speed = max(0.1, float(walking_speed_mps))
    all_steps = procedures[procedure_name]["steps"]
    steps = [
        s for s in all_steps if selected_pathway in s.get("pathways", ["routine_visit", "all_combined"])
    ] or all_steps

    # Unified Baseline Calculation (Identical to calculate_procedure_time)
    before_distance_m = sum(float(s["distance_m"]) for s in steps)
    before_work_sec = sum(float(s["work_duration_sec"]) for s in steps)
    before_travel_sec = (before_distance_m / speed) if before_distance_m > 0 else 0.0
    before_seq_cycle_sec = float(setup_time_sec) + before_work_sec + before_travel_sec
    before_buffer_sec = before_seq_cycle_sec * (float(buffer_allowance_pct) / 100.0)
    before_total_sec = before_seq_cycle_sec + before_buffer_sec

    # Identify candidate categories for optimization (excluding JCI safety-critical locked steps)
    delay_steps = [
        s for s in steps
        if s["category"] in {"delay", "storage"} and not s.get("safety_critical")
    ]
    delay_time_sec = sum(float(s["work_duration_sec"]) for s in delay_steps)

    transport_legs = sorted(
        [s for s in steps if float(s["distance_m"]) > 500.0],
        key=lambda x: float(x["distance_m"]),
        reverse=True,
    )
    long_legs_distance_m = sum(float(s["distance_m"]) for s in transport_legs[:2])

    parallel_steps = [
        s for s in steps
        if (s.get("parallelizable") or s["category"] == "inspection") and not s.get("safety_critical")
    ]
    parallel_work_sec = sum(float(s["work_duration_sec"]) for s in parallel_steps)

    # Scenarios configurations (Conservative / Base / Optimistic)
    scenario_configs = {
        "conservative": {
            "name": "Conservative Case (Immediate 30-Day Lean Wins)",
            "description": "Minimal process change: Pre-staging basic kits & simple route clustering without major software rollout.",
            "delay_pct": 25.0,
            "dist_pct": 20.0,
            "parallel_pct": 25.0,
        },
        "base": {
            "name": "Base Case (Realistic 90-Day Target with Mobile Tablet)",
            "description": "Standard Lean implementation: Dedicated Home Care storage locker, 2-patient corridor clustering, and mobile EHR tablet.",
            "delay_pct": 45.0,
            "dist_pct": 35.0,
            "parallel_pct": 35.0,
        },
        "optimistic": {
            "name": "Optimistic Case (Full Digital Transformation)",
            "description": "Maximal Lean maturity: Fully automated gate-pass API, real-time corridor dispatch, and instant bedside InstaPay/POS billing.",
            "delay_pct": 70.0,
            "dist_pct": 50.0,
            "parallel_pct": 50.0,
        },
    }

    if custom_assumptions:
        scenario_configs["custom"] = {
            "name": "Custom User Scenario",
            "description": "Configured with user-defined reduction percentages.",
            "delay_pct": float(custom_assumptions.get("delay_reduction_pct", 45.0)),
            "dist_pct": float(custom_assumptions.get("distance_reduction_pct", 35.0)),
            "parallel_pct": float(custom_assumptions.get("parallel_savings_pct", 35.0)),
        }

    scenarios_evaluated: dict[str, Any] = {}

    for sc_key, cfg in scenario_configs.items():
        s_delay_pct = cfg["delay_pct"] / 100.0
        s_dist_pct = cfg["dist_pct"] / 100.0
        s_par_pct = cfg["parallel_pct"] / 100.0

        sc_saved_delay_sec = delay_time_sec * s_delay_pct
        sc_saved_dist_m = long_legs_distance_m * s_dist_pct
        sc_saved_travel_sec = (sc_saved_dist_m / speed) if sc_saved_dist_m > 0 else 0.0
        sc_saved_par_sec = parallel_work_sec * s_par_pct

        sc_total_saved_sec = sc_saved_delay_sec + sc_saved_travel_sec + sc_saved_par_sec
        sc_after_dist_m = max(0.0, before_distance_m - sc_saved_dist_m)

        # Recompute after cycle time with unified buffer
        sc_after_work_sec = max(0.0, before_work_sec - (sc_saved_delay_sec + sc_saved_par_sec))
        sc_after_travel_sec = max(0.0, before_travel_sec - sc_saved_travel_sec)
        sc_after_seq_sec = float(setup_time_sec) + sc_after_work_sec + sc_after_travel_sec
        sc_after_buffer_sec = sc_after_seq_sec * (float(buffer_allowance_pct) / 100.0)
        sc_after_total_sec = max(60.0, sc_after_seq_sec + sc_after_buffer_sec)

        time_saved_sec = max(0.0, before_total_sec - sc_after_total_sec)
        time_saved_pct = (time_saved_sec / before_total_sec * 100.0) if before_total_sec > 0 else 0.0

        throughput_before = 3600.0 / before_total_sec if before_total_sec > 0 else 0.0
        throughput_after = 3600.0 / sc_after_total_sec if sc_after_total_sec > 0 else 0.0
        throughput_gain_pct = (
            ((throughput_after - throughput_before) / throughput_before * 100.0)
            if throughput_before > 0
            else 0.0
        )

        scenarios_evaluated[sc_key] = {
            "key": sc_key,
            "name": cfg["name"],
            "description": cfg["description"],
            "assumptions": {
                "delay_reduction_pct": cfg["delay_pct"],
                "distance_clustering_reduction_pct": cfg["dist_pct"],
                "parallel_digital_overlap_pct": cfg["parallel_pct"],
            },
            "savings_breakdown": {
                "delay_elimination_sec": round(sc_saved_delay_sec, 1),
                "delay_elimination_min": round(sc_saved_delay_sec / 60.0, 1),
                "distance_clustering_saved_m": round(sc_saved_dist_m, 1),
                "distance_clustering_saved_km": round(sc_saved_dist_m / 1000.0, 2),
                "travel_time_saved_min": round(sc_saved_travel_sec / 60.0, 1),
                "digital_overlap_saved_min": round(sc_saved_par_sec / 60.0, 1),
                "total_time_saved_min": round(time_saved_sec / 60.0, 1),
                "total_time_reduction_pct": round(time_saved_pct, 1),
                "daily_visit_throughput_gain_pct": round(throughput_gain_pct, 1),
            },
            "metrics": {
                "before_total_min": round(before_total_sec / 60.0, 1),
                "after_total_min": round(sc_after_total_sec / 60.0, 1),
                "before_distance_km": round(before_distance_m / 1000.0, 2),
                "after_distance_km": round(sc_after_dist_m / 1000.0, 2),
                "hourly_throughput_before": round(throughput_before, 2),
                "hourly_throughput_after": round(throughput_after, 2),
            },
        }

    # Itemized Lean Proposals with Clinical Explanations
    proposals: list[dict[str, Any]] = []

    # OPT-1: Delay & Hospital Storage Requisition Elimination
    in_d = sum(1 for s in delay_steps if s.get("setting") == "in_hospital")
    out_d = len(delay_steps) - in_d
    base_opt = scenarios_evaluated["base"]["savings_breakdown"]
    proposals.append(
        {
            "proposal_id": "OPT-1",
            "title": f"Pre-Staged Hospital Home Care Consumable Depot & Digital Gate Pass ({in_d} Hosp / {out_d} Field Steps)",
            "target_steps": [
                f"Step #{s['step_id']} [{s.get('setting_label', 'Hosp')}]: {s['name']}"
                for s in delay_steps
            ],
            "lean_mechanism": "Elimination of Waiting (Muda) & Non-Value-Added Transport",
            "clinical_explanation": (
                "Currently, nursing staff spend up to 45 minutes walking between ER/ICU stores, filling paper borrowing forms, "
                "and waiting at security for equipment gate passes. Setting up a dedicated Home Care mini-depot with pre-approved "
                "daily replenishment and an automated electronic gate-pass barcode reduces waiting time by 45% (Base Case) to 70% (Optimistic)."
            ),
            "estimated_time_saved_min": base_opt["delay_elimination_min"],
            "editable_assumption_param": "delay_reduction_pct",
        }
    )

    # OPT-2: Alexandria Corridor Clustering
    if transport_legs:
        top_leg = transport_legs[0]
        proposals.append(
            {
                "proposal_id": "OPT-2",
                "title": "Alexandria Geographic Route Clustering (Alex West → Central/East Corridor)",
                "target_steps": [
                    f"Step #{s['step_id']} [Out]: {' → '.join(s.get('visited_locations') or [s['from_location'], s['to_location']])} ({round(s['distance_m']/1000, 2)} km)"
                    for s in transport_legs[:2]
                ],
                "lean_mechanism": "Transportation Reduction (Batching Multi-Visit Routes)",
                "clinical_explanation": (
                    "Rather than returning the mobile medical team back to Saudi German Hospital (Alex West) after a single visit "
                    "(incurring a 30-40 km return journey), cluster scheduled visits in contiguous Alexandria districts "
                    "(e.g., Sidi Gaber → Rushdy → Gleem). This reduces road travel by 35% (Base Case) and frees travel hours for direct clinical care."
                ),
                "estimated_distance_saved_km": base_opt["distance_clustering_saved_km"],
                "estimated_time_saved_min": base_opt["travel_time_saved_min"],
                "editable_assumption_param": "distance_reduction_pct",
            }
        )

    # OPT-3: Digital Bedside EHR, InstaPay & Automated Charge Posting
    in_p = sum(1 for s in parallel_steps if s.get("setting") == "in_hospital")
    out_p = len(parallel_steps) - in_p
    proposals.append(
        {
            "proposal_id": "OPT-3",
            "title": f"Bedside Tablet EHR, Instant InstaPay/POS & Automated HIS Posting ({in_p} Hosp / {out_p} Field Steps)",
            "target_steps": [
                f"Step #{s['step_id']} [{s.get('setting_label', 'Hosp')}]: {s['name']}"
                for s in parallel_steps[:6]
            ],
            "lean_mechanism": "Concurrent Processing & Overproduction Muda Elimination",
            "clinical_explanation": (
                "Replaces multi-step paper handoffs (handwritten charge sheets, WhatsApp photo sharing, manual reception entry, "
                "and secondary secretary consumables posting) with a mobile 5G tablet. The field nurse records consumables bedside, "
                "the patient pays via InstaPay or mobile POS, and the hospital HIS bill is finalized automatically in real time."
            ),
            "estimated_time_saved_min": base_opt["digital_overlap_saved_min"],
            "editable_assumption_param": "parallel_savings_pct",
        }
    )

    base_summary = scenarios_evaluated["base"]

    report = {
        "procedure_name": procedure_name,
        "selected_pathway": selected_pathway,
        "active_scenario_key": "base",
        "unified_baseline_min": round(before_total_sec / 60.0, 1),
        "unified_baseline_km": round(before_distance_m / 1000.0, 2),
        "baseline_components": {
            "setup_time_min": round(setup_time_sec / 60.0, 1),
            "work_duration_min": round(before_work_sec / 60.0, 1),
            "travel_duration_min": round(before_travel_sec / 60.0, 1),
            "contingency_buffer_pct": buffer_allowance_pct,
            "contingency_buffer_min": round(before_buffer_sec / 60.0, 1),
            "total_baseline_min": round(before_total_sec / 60.0, 1),
        },
        "before_metrics": {
            "total_distance_m": round(before_distance_m, 1),
            "total_distance_km": round(before_distance_m / 1000.0, 2),
            "total_procedure_time_sec": round(before_total_sec, 1),
            "total_procedure_time_min": round(before_total_sec / 60.0, 1),
            "hourly_throughput_units": round(3600.0 / before_total_sec, 2)
            if before_total_sec > 0
            else 0.0,
        },
        "after_metrics": {
            "total_distance_m": round(scenarios_evaluated["base"]["metrics"]["after_distance_km"] * 1000.0, 1),
            "total_distance_km": scenarios_evaluated["base"]["metrics"]["after_distance_km"],
            "total_procedure_time_sec": round(scenarios_evaluated["base"]["metrics"]["after_total_min"] * 60.0, 1),
            "total_procedure_time_min": scenarios_evaluated["base"]["metrics"]["after_total_min"],
            "hourly_throughput_units": scenarios_evaluated["base"]["metrics"]["hourly_throughput_after"],
        },
        "improvements": {
            "distance_reduction_km": base_summary["savings_breakdown"]["distance_clustering_saved_km"],
            "time_reduction_min": base_summary["savings_breakdown"]["total_time_saved_min"],
            "time_reduction_pct": base_summary["savings_breakdown"]["total_time_reduction_pct"],
            "throughput_gain_pct": base_summary["savings_breakdown"]["daily_visit_throughput_gain_pct"],
        },
        "calculated_scenarios": scenarios_evaluated,
        "optimization_proposals": proposals,
    }
    return json.dumps(report, indent=2)


PROCESS_CHECKING_TOOLS = [
    define_locations,
    calculate_distance,
    register_procedure_steps,
    calculate_procedure_time,
    simulate_realtime_scenario,
    generate_optimization_proposal,
]
