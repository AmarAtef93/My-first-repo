"""Local Web Interface for Home Care Services Process Checking — Alexandria, Egypt.

Uses Starlette + Uvicorn (already installed with google-antigravity) to provide:
- Interactive Web Dashboard at http://localhost:8000
- Step 1: Add / Import / Parse Process Chart (/api/parse-chart)
- Instant 5-part Process Check API (/api/analyze) with Alexandria GPS & Road Grid distances
- Process state persistence (/api/process, /api/save)
- AI Agent Chat endpoint (/api/chat) powered by Google Antigravity SDK
"""

import asyncio
import csv
import io
import json
import math
import tempfile
import os
import shutil
import sys
import webbrowser
from threading import Timer
from typing import Any

from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
import uvicorn

import ai_service
import alexandria_router
import db
import embeddings_service
import hc_report_exporter
import reports_queries
import security_auth
import re
import subprocess
import time
from google.antigravity import Agent, types
from agent_cli import (
    _LocalMockContext,
    PLACEHOLDER_KEYS,
    create_agent_config,
    sanitize_api_key,
)
from multi_agent_service import (
    create_inspector_config,
    create_optimizer_config,
    run_deterministic_two_agent_pipeline,
)
from multi_agent_types import CollaborationState
from chart_importer import (
    build_sample_xlsx_bytes,
    import_uploaded_chart_file,
    normalize_setting,
    parse_rows_to_process_chart,
    parse_text_to_rows,
)
from process_tools import (
    PATHWAY_DEFINITIONS,
    calculate_distance,
    calculate_procedure_time,
    define_locations,
    generate_optimization_proposal,
    register_procedure_steps,
    simulate_realtime_scenario,
)
from procedure_catalog import catalog_for_client

load_dotenv(override=True)

try:
    from app_paths import (
        DATA_DIR,
        BUNDLE_DIR,
        STATIC_DIR,
        SAMPLE_PROCESS_PATH,
        BACKUPS_DIR,
        LOGS_DIR,
        EXPORTS_DIR,
    )
    BASE_DIR = DATA_DIR
    SAMPLE_FILE = SAMPLE_PROCESS_PATH
except ImportError:
    if getattr(sys, "frozen", False):
        BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        DATA_DIR = os.path.join(os.path.dirname(sys.executable), "data")
    else:
        BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
        DATA_DIR = os.path.join(BUNDLE_DIR, "data")
    BASE_DIR = DATA_DIR
    STATIC_DIR = os.path.join(BUNDLE_DIR, "static")
    SAMPLE_FILE = os.path.join(DATA_DIR, "sample_process.json")
    BACKUPS_DIR = os.path.join(DATA_DIR, "backups")
    LOGS_DIR = os.path.join(DATA_DIR, "logs")
    EXPORTS_DIR = os.path.join(DATA_DIR, "exports")
    for _d in (DATA_DIR, BACKUPS_DIR, LOGS_DIR, EXPORTS_DIR):
        os.makedirs(_d, exist_ok=True)

if not os.path.exists(SAMPLE_FILE):
    for candidate in [
        os.path.join(BUNDLE_DIR, "data", "sample_process.json"),
        os.path.join(BUNDLE_DIR, "sample_process.json"),
        r"C:\Antigravity\HomeCarePortal\data\sample_process.json",
    ]:
        if os.path.exists(candidate) and candidate != SAMPLE_FILE:
            try:
                shutil.copy2(candidate, SAMPLE_FILE)
                break
            except Exception:
                pass

# Ensure baseline checkpoint exists in SQLite
try:
    db.init_db()
    if len(db.list_version_checkpoints(limit=1)) == 0 and os.path.exists(SAMPLE_FILE):
        with open(SAMPLE_FILE, "r", encoding="utf-8") as _f_init:
            _base_p = json.load(_f_init)
        db.save_version_checkpoint(
            procedure_name=_base_p.get("procedure_name", "Alexandria Home Care SOP"),
            state_dict=_base_p,
            label="Master Baseline SOP (34 Routine Steps, 41 Total)",
            pathway="routine_visit",
            version_id="v-baseline",
        )
except Exception:
    pass

# Built-in Alexandria, Egypt neighborhood GPS coordinates (x = Lat N, y = Lon E)
ALEXANDRIA_DISTRICTS: dict[str, dict[str, float]] = {
    # Default dispatch hospital: Saudi German Hospital, Alex West (approx. GPS, draggable on map)
    "saudi_german": {"x": 31.0985, "y": 29.7690},
    "alex_west": {"x": 31.0985, "y": 29.7690},
    "smouha": {"x": 31.2156, "y": 29.9420},
    "sidi_gaber": {"x": 31.2227, "y": 29.9432},
    "kafr_abdo": {"x": 31.2255, "y": 29.9540},
    "rushdy": {"x": 31.2295, "y": 29.9535},
    "stanley": {"x": 31.2342, "y": 29.9585},
    "saba_pasha": {"x": 31.2382, "y": 29.9612},
    "gleem": {"x": 31.2415, "y": 29.9648},
    "san_stefano": {"x": 31.2458, "y": 29.9669},
    "louran": {"x": 31.2481, "y": 29.9735},
    "victoria": {"x": 31.2465, "y": 29.9830},
    "sidi_bishr": {"x": 31.2580, "y": 29.9860},
    "miami": {"x": 31.2645, "y": 29.9945},
    "mandara": {"x": 31.2735, "y": 30.0075},
    "montaza": {"x": 31.2810, "y": 30.0155},
    "abu_qir": {"x": 31.3210, "y": 30.0615},
    "sporting": {"x": 31.2185, "y": 29.9325},
    "cleopatra": {"x": 31.2212, "y": 29.9380},
    "ibrahimia": {"x": 31.2155, "y": 29.9265},
    "camp_caesar": {"x": 31.2122, "y": 29.9195},
    "shatby": {"x": 31.2092, "y": 29.9118},
    "azarita": {"x": 31.2045, "y": 29.9065},
    "raml": {"x": 31.2001, "y": 29.9007},
    "mansheya": {"x": 31.1975, "y": 29.8925},
    "bahary": {"x": 31.2095, "y": 29.8810},
    "anfoushi": {"x": 31.2095, "y": 29.8810},
    "moharam_bek": {"x": 31.1925, "y": 29.9210},
    "karmouz": {"x": 31.1860, "y": 29.8990},
    "wardian": {"x": 31.1695, "y": 29.8580},
    "mex": {"x": 31.1605, "y": 29.8430},
    "agami": {"x": 31.1160, "y": 29.7720},
    "borg_el_arab": {"x": 30.9165, "y": 29.5665},
}


def _infer_alexandria_coords(loc_name: str, idx: int) -> dict[str, float]:
    lower = loc_name.lower()
    for key, coords in ALEXANDRIA_DISTRICTS.items():
        if key in lower or key.replace("_", " ") in lower:
            return dict(coords)
    # Default along Alexandria central corridor around Sidi Gaber (patient districts)
    return {
        "x": round(31.2050 + (idx % 6) * 0.0085, 4),
        "y": round(29.9150 + (idx % 6) * 0.0120, 4),
    }


def run_full_analysis(payload: dict[str, Any]) -> dict[str, Any]:
    """Runs all 5 Process Checking modules on the given Alexandria Home Care payload."""
    ctx = _LocalMockContext()
    proc_name = payload.get("procedure_name", "Alexandria_Home_Care_Services_SOP")
    metric = payload.get("distance_metric", "manhattan")
    speed = float(payload.get("walking_speed_mps", 8.5))
    setup_sec = float(payload.get("setup_time_sec", 300.0))
    buffer_pct = float(payload.get("buffer_allowance_pct", 10.0))
    target_sla = float(payload.get("target_sla_sec", 5400.0))
    locations = payload.get("locations", {})
    steps = payload.get("steps", [])
    include_return_trip = bool(payload.get("include_return_trip", False))
    explicit_route_stops = [
        str(st).strip()
        for st in (payload.get("route_stops") or [])
        if str(st).strip()
    ]

    for idx, loc_name in enumerate(explicit_route_stops):
        if loc_name not in locations:
            locations[loc_name] = _infer_alexandria_coords(loc_name, idx)

    for idx, s in enumerate(steps):
        s["setting"] = normalize_setting(
            str(s.get("setting") or ""),
            str(s.get("name") or ""),
            str(s.get("category") or ""),
            str(s.get("from_location") or ""),
            str(s.get("to_location") or ""),
        )
        for loc_key in ("from_location", "to_location"):
            loc_name = (s.get(loc_key) or "").strip()
            if loc_name and loc_name not in locations:
                locations[loc_name] = _infer_alexandria_coords(loc_name, idx)

    define_locations(json.dumps(locations), ctx)

    # Build working step list for analysis so multi-stop / round-trip map pins sync cleanly
    analysis_steps: list[dict[str, Any]] = [dict(s) for s in steps]

    if len(explicit_route_stops) >= 2:
        # Normalize explicit_route_stops to base stops (strip trailing return hub)
        while len(explicit_route_stops) > 2 and explicit_route_stops[-1] == explicit_route_stops[0]:
            explicit_route_stops.pop()
        if len(explicit_route_stops) == 2 and explicit_route_stops[1] == explicit_route_stops[0]:
            explicit_route_stops.pop()

        hub_pin = explicit_route_stops[0]
        last_visit_pin = explicit_route_stops[-1]

        effective_stops = list(explicit_route_stops)
        if include_return_trip and len(effective_stops) >= 2:
            if effective_stops[-1] != effective_stops[0]:
                effective_stops.append(effective_stops[0])

        distance_result = json.loads(
            calculate_distance(", ".join(effective_stops), metric, ctx)
        )
        distance_result["route_stops"] = effective_stops
        distance_result["include_return_trip"] = include_return_trip

        # Identify the primary outbound transit step in the flowchart to carry the pinned route distance
        primary_transit_idx: int | None = None
        for i, s in enumerate(analysis_steps):
            fl = (s.get("from_location") or "").strip()
            tl = (s.get("to_location") or "").strip()
            if fl and tl and fl != tl:
                primary_transit_idx = i
                break
        if primary_transit_idx is None:
            for i, s in enumerate(analysis_steps):
                if s.get("setting") == "outside_hospital" and s.get("category") == "transport":
                    primary_transit_idx = i
        if primary_transit_idx is None:
            for i, s in enumerate(analysis_steps):
                if s.get("setting") == "outside_hospital":
                    primary_transit_idx = i
                    break

        for i, s in enumerate(analysis_steps):
            if i == primary_transit_idx:
                s["from_location"] = effective_stops[0]
                s["to_location"] = effective_stops[1]
                s["visited_locations"] = effective_stops
                s["route_distance_override_m"] = float(
                    distance_result.get("total_distance_m", 0.0)
                )
            elif s.get("setting") == "in_hospital":
                s["from_location"] = hub_pin
                s["to_location"] = hub_pin
                s.pop("route_distance_override_m", None)
            else:
                # Stationary outside-hospital step (or emergency branch transport step #07)
                if primary_transit_idx is not None and i < primary_transit_idx:
                    s["from_location"] = hub_pin
                    s["to_location"] = hub_pin
                else:
                    s["from_location"] = last_visit_pin
                    s["to_location"] = last_visit_pin
                s.pop("route_distance_override_m", None)
    else:
        moving_steps = [
            s
            for s in analysis_steps
            if (s.get("from_location") or "").strip()
            and (s.get("to_location") or "").strip()
            and (s.get("from_location") or "").strip() != (s.get("to_location") or "").strip()
        ]
        if moving_steps:
            is_connected_chain = all(
                moving_steps[i]["from_location"] == moving_steps[i - 1]["to_location"]
                for i in range(1, len(moving_steps))
            )
            if is_connected_chain:
                route_stops = [moving_steps[0]["from_location"]] + [
                    s["to_location"] for s in moving_steps
                ]
                if not include_return_trip:
                    while len(route_stops) > 2 and route_stops[-1] == route_stops[0]:
                        route_stops.pop()
                    if len(route_stops) == 2 and route_stops[1] == route_stops[0]:
                        route_stops.pop()
                else:
                    if route_stops[-1] != route_stops[0]:
                        route_stops.append(route_stops[0])
                distance_result = json.loads(
                    calculate_distance(", ".join(route_stops), metric, ctx)
                )
                distance_result["route_stops"] = route_stops
                distance_result["include_return_trip"] = include_return_trip
                if include_return_trip and len(moving_steps) == 1:
                    moving_steps[0]["visited_locations"] = route_stops
                    moving_steps[0]["route_distance_override_m"] = float(
                        distance_result.get("total_distance_m", 0.0)
                    )
            else:
                segments: list[dict[str, Any]] = []
                total_dist_m = 0.0
                visited_stops: list[str] = []
                for leg_i, s in enumerate(moving_steps, start=1):
                    # If one-way only, skip trailing return leg back to starting hub
                    if not include_return_trip and leg_i > 1 and s.get("to_location") == moving_steps[0].get("from_location"):
                        continue
                    leg_res = json.loads(
                        calculate_distance(
                            f"{s['from_location']}, {s['to_location']}", metric, ctx
                        )
                    )
                    for seg in leg_res.get("segments", []):
                        seg["leg"] = len(segments) + 1
                        segments.append(seg)
                        total_dist_m += float(seg.get("distance_m", 0.0))
                    if not visited_stops or visited_stops[-1] != s["from_location"]:
                        visited_stops.append(s["from_location"])
                    visited_stops.append(s["to_location"])
                if not include_return_trip:
                    while len(visited_stops) > 2 and visited_stops[-1] == visited_stops[0]:
                        visited_stops.pop()
                    if len(visited_stops) == 2 and visited_stops[1] == visited_stops[0]:
                        visited_stops.pop()
                distance_result = {
                    "city": "Alexandria, Egypt",
                    "metric": metric.lower(),
                    "stops_count": len(visited_stops),
                    "total_distance_m": round(total_dist_m, 1),
                    "total_distance_km": round(total_dist_m / 1000.0, 2),
                    "segments": segments,
                    "route_stops": visited_stops,
                    "include_return_trip": include_return_trip,
                }
        else:
            default_hub = next(iter(locations.keys()), "Saudi_German_Hospital_Alex_West_Hub")
            distance_result = {
                "city": "Alexandria, Egypt",
                "metric": metric,
                "stops_count": 1 if analysis_steps else 0,
                "total_distance_m": 0.0,
                "total_distance_km": 0.0,
                "segments": [],
                "route_stops": [default_hub] if analysis_steps else [],
                "include_return_trip": include_return_trip,
            }

    selected_pathway = str(payload.get("selected_pathway") or "routine_visit").strip()
    if analysis_steps:
        breakdown_result = json.loads(
            register_procedure_steps(proc_name, json.dumps(analysis_steps), metric, ctx)
        )
        time_result = json.loads(
            calculate_procedure_time(
                proc_name,
                speed,
                setup_sec,
                buffer_pct,
                ctx,
                selected_pathway=selected_pathway,
            )
        )
        rt_cfg = payload.get("realtime_scenario_example", {})
        realtime_result = json.loads(
            simulate_realtime_scenario(
                procedure_name=proc_name,
                scenario_name=rt_cfg.get(
                    "scenario_name",
                    "Abu Qir Rd & Corniche Peak Traffic Scenario",
                ),
                walking_speed_mps=float(rt_cfg.get("walking_speed_mps", speed)),
                congestion_multiplier=float(
                    rt_cfg.get("congestion_multiplier", 1.4)
                ),
                blocked_locations_csv=str(rt_cfg.get("blocked_locations_csv", "")),
                step_delays_json=str(rt_cfg.get("step_delays_json", "{}")),
                target_sla_sec=float(rt_cfg.get("target_sla_sec", target_sla)),
                ctx=ctx,
                setup_time_sec=setup_sec,
                buffer_allowance_pct=buffer_pct,
                selected_pathway=selected_pathway,
            )
        )
        custom_opt_assumptions = payload.get("optimization_assumptions")
        optimization_result = json.loads(
            generate_optimization_proposal(
                proc_name,
                speed,
                ctx,
                setup_time_sec=setup_sec,
                buffer_allowance_pct=buffer_pct,
                selected_pathway=selected_pathway,
                custom_assumptions=custom_opt_assumptions,
            )
        )
    else:
        breakdown_result = {
            "procedure_name": proc_name,
            "total_steps": 0,
            "value_added_steps": 0,
            "non_value_added_steps": 0,
            "in_hospital_steps": 0,
            "outside_hospital_steps": 0,
            "in_hospital_work_sec": 0.0,
            "outside_hospital_work_sec": 0.0,
            "steps_by_setting": {"in_hospital": 0, "outside_hospital": 0},
            "work_duration_by_setting_sec": {"in_hospital": 0.0, "outside_hospital": 0.0},
            "steps_by_category": {},
            "work_duration_by_category_sec": {},
            "total_route_distance_m": 0.0,
            "total_route_distance_km": 0.0,
            "steps_breakdown": [],
        }
        time_result = {
            "procedure_name": proc_name,
            "walking_speed_mps": speed,
            "transit_speed_kmh": round(speed * 3.6, 1),
            "setup_time_sec": setup_sec,
            "total_active_work_sec": 0.0,
            "total_travel_time_sec": 0.0,
            "total_travel_time_min": 0.0,
            "in_hospital_work_sec": 0.0,
            "outside_hospital_work_sec": 0.0,
            "in_hospital_total_sec": 0.0,
            "in_hospital_total_min": 0.0,
            "outside_hospital_total_sec": 0.0,
            "outside_hospital_total_min": 0.0,
            "in_hospital_time_pct": 0.0,
            "outside_hospital_time_pct": 0.0,
            "sequential_cycle_time_sec": 0.0,
            "buffer_allowance_pct": buffer_pct,
            "buffer_time_sec": 0.0,
            "standard_procedure_time_sec": 0.0,
            "standard_procedure_time_min": 0.0,
            "parallel_optimized_critical_path_sec": 0.0,
            "value_added_time_sec": 0.0,
            "value_added_ratio_pct": 0.0,
            "theoretical_hourly_throughput_units": 0.0,
            "step_timings": [],
        }
        realtime_result = {
            "procedure_name": proc_name,
            "scenario_name": "Alexandria Real-Time Scenario",
            "baseline_cycle_time_sec": 0.0,
            "realtime_cycle_time_sec": 0.0,
            "realtime_cycle_time_min": 0.0,
            "time_variance_sec": 0.0,
            "time_impact_pct": 0.0,
            "target_sla_sec": target_sla,
            "sla_status": "COMPLIANT",
            "primary_bottleneck": None,
            "baseline_throughput_per_hr": 0.0,
            "realtime_throughput_per_hr": 0.0,
            "step_impacts": [],
        }
        optimization_result = {
            "procedure_name": proc_name,
            "before_metrics": {
                "total_distance_m": 0.0,
                "total_distance_km": 0.0,
                "total_procedure_time_sec": 0.0,
                "total_procedure_time_min": 0.0,
                "hourly_throughput_units": 0.0,
            },
            "after_metrics": {
                "total_distance_m": 0.0,
                "total_distance_km": 0.0,
                "total_procedure_time_sec": 0.0,
                "total_procedure_time_min": 0.0,
                "hourly_throughput_units": 0.0,
            },
            "improvements": {
                "distance_reduction_m": 0.0,
                "distance_reduction_km": 0.0,
                "distance_reduction_pct": 0.0,
                "time_reduction_sec": 0.0,
                "time_reduction_min": 0.0,
                "time_reduction_pct": 0.0,
                "throughput_gain_pct": 0.0,
            },
            "optimization_proposals": [],
        }

    return {
        "distance": distance_result,
        "breakdown": breakdown_result,
        "procedure_time": time_result,
        "realtime_scenario": realtime_result,
        "optimization": optimization_result,
        "pathways": PATHWAY_DEFINITIONS,
        "selected_pathway": selected_pathway,
    }


def parse_raw_process_chart(
    raw_text: str, procedure_name: str, existing_locations: dict[str, Any]
) -> dict[str, Any]:
    """Parses CSV, TSV, Markdown table, or plain-text lines into a structured Alexandria Home Care Process Chart."""
    rows = parse_text_to_rows(raw_text)
    return parse_rows_to_process_chart(
        rows=rows,
        procedure_name=procedure_name,
        existing_locations=existing_locations,
        infer_coords_fn=_infer_alexandria_coords,
    )


async def index_page(request: Request) -> FileResponse:
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


async def health_endpoint(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


async def auth_login_endpoint(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"ok": False, "error": "Invalid JSON body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "error": "Invalid JSON body"}, status_code=400)
    res = security_auth.authenticate_user(body.get("username", ""), body.get("password", ""))
    if not res.get("ok"):
        status = 423 if res.get("locked") else 401
        return JSONResponse(res, status_code=status)
    return JSONResponse(res)


async def auth_logout_endpoint(request: Request) -> JSONResponse:
    token = request.headers.get("X-SGH-Session-Token", "")
    security_auth.revoke_session(token)
    return JSONResponse({"ok": True})


async def auth_setup_status_endpoint(request: Request) -> JSONResponse:
    return JSONResponse({"setup_required": security_auth.setup_required()})


async def auth_setup_endpoint(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"ok": False, "error": "Invalid JSON body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "error": "Invalid JSON body"}, status_code=400)
    if not security_auth.setup_required():
        return JSONResponse({"ok": False, "error": "Setup has already been completed."}, status_code=409)
    res = security_auth.create_initial_admin(
        str(body.get("username", "")), str(body.get("full_name", "")), str(body.get("password", ""))
    )
    if not res.get("ok"):
        return JSONResponse(res, status_code=400)
    login = security_auth.authenticate_user(res["username"], str(body.get("password", "")))
    return JSONResponse(login, status_code=200 if login.get("ok") else 500)


async def auth_change_password_endpoint(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"ok": False, "error": "Invalid JSON body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "error": "Invalid JSON body"}, status_code=400)
    token = request.headers.get("X-SGH-Session-Token", "")
    session = security_auth.resolve_session(token)
    if not session:
        return JSONResponse({"ok": False, "error": "Not signed in."}, status_code=401)
    res = security_auth.change_password(
        session["username"],
        str(body.get("current_password", "")),
        str(body.get("new_password", "")),
        keep_token=token,
    )
    return JSONResponse(res, status_code=200 if res.get("ok") else 400)


async def auth_session_endpoint(request: Request) -> JSONResponse:
    # Tokens are accepted only in the header, never in the URL (URLs end up in logs/history).
    token = request.headers.get("X-SGH-Session-Token", "")
    session = security_auth.resolve_session(token)
    if not session and not security_auth.LOGIN_REQUIRED:
        session = dict(security_auth.LOCAL_SESSION)
    if not session:
        return JSONResponse({"authenticated": False}, status_code=401)
    return JSONResponse({"authenticated": True, "login_required": security_auth.LOGIN_REQUIRED, "user": session})


async def receipts_cleanup_list_endpoint(request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, **db.get_receipt_cleanup_items()})


async def receipts_cleanup_fix_endpoint(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        res = db.fix_visit_receipt(int(body.get("visit_id")), str(body.get("receipt_number", "")))
        return JSONResponse(res)
    except (ValueError, TypeError) as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


async def reports_summary_endpoint(request: Request) -> JSONResponse:
    qp = request.query_params
    rev = reports_queries.get_revenue_summary(date_from=qp.get("date_from", ""), date_to=qp.get("date_to", ""))
    unpaid = reports_queries.get_unpaid_balances()
    sched = reports_queries.get_daily_schedule(date_str=qp.get("date", ""))
    return JSONResponse({"ok": True, "revenue": rev, "unpaid_balances": unpaid, "daily_schedule": sched})


async def notifications_summary_endpoint(request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, **reports_queries.get_notifications_summary()})


async def staff_workload_endpoint(request: Request) -> JSONResponse:
    group_by = (request.query_params.get("group_by") or "day").strip().lower()
    return JSONResponse({"ok": True, "group_by": group_by, "rows": reports_queries.get_staff_workload(group_by=group_by)})


async def audit_log_endpoint(request: Request) -> JSONResponse:
    qp = request.query_params
    rows = db.query_audit_events(
        user_id=qp.get("user_id", ""),
        date_from=qp.get("date_from", ""),
        date_to=qp.get("date_to", ""),
        record_type=qp.get("record_type", ""),
        action=qp.get("action", ""),
        q=qp.get("q", ""),
        limit=int(qp.get("limit", "300") or 300),
    )
    return JSONResponse({"ok": True, "events": rows})


async def audit_log_export_endpoint(request: Request) -> Response:
    qp = request.query_params
    rows = db.query_audit_events(
        user_id=qp.get("user_id", ""),
        date_from=qp.get("date_from", ""),
        date_to=qp.get("date_to", ""),
        record_type=qp.get("record_type", ""),
        action=qp.get("action", ""),
        q=qp.get("q", ""),
        limit=2000,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Timestamp", "User", "Record Type", "Record ID", "Action", "From", "To", "Note", "Old Value", "New Value"])
    for r in rows:
        writer.writerow([
            r.get("id", ""),
            r.get("created_str", ""),
            r.get("user_id", ""),
            r.get("record_type", ""),
            r.get("record_id", ""),
            r.get("action", ""),
            r.get("from_status", ""),
            r.get("to_status", ""),
            r.get("user_note", ""),
            r.get("old_value_json", ""),
            r.get("new_value_json", ""),
        ])
    return Response(
        content=("\ufeff" + buf.getvalue()).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="sgh_audit_log.csv"'},
    )


async def get_procedure_catalog(request: Request) -> JSONResponse:
    """Returns the comprehensive standard procedure catalog for Alexandria Home Care."""
    return JSONResponse(catalog_for_client())


async def get_process(request: Request) -> JSONResponse:
    with open(SAMPLE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    analysis = run_full_analysis(data)
    return JSONResponse(
        {"process": data, "analysis": analysis, "catalog": catalog_for_client()}
    )


def validate_process_payload(payload: Any) -> None:
    """Reject malformed or non-finite analysis inputs before calculations or saving."""
    if not isinstance(payload, dict):
        raise ValueError("Process must be a JSON object.")
    if not isinstance(payload.get("steps"), list):
        raise ValueError("Process steps must be a list.")

    def number(value: Any, label: str, positive: bool = False) -> None:
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{label} must be a finite number.") from None
        if isinstance(value, bool) or not math.isfinite(numeric):
            raise ValueError(f"{label} must be a finite number.")
        if numeric < 0 or (positive and numeric == 0):
            raise ValueError(f"{label} must be {'greater than zero' if positive else 'zero or greater'}.")

    for key, default, positive in (
        ("walking_speed_mps", 8.5, True), ("setup_time_sec", 300, False),
        ("buffer_allowance_pct", 10, False), ("target_sla_sec", 5400, True),
    ):
        number(payload.get(key, default), key, positive)
    locations = payload.get("locations", {})
    if not isinstance(locations, dict):
        raise ValueError("Locations must be a JSON object.")
    for index, step in enumerate(payload["steps"], 1):
        if not isinstance(step, dict):
            raise ValueError(f"Step {index} must be a JSON object.")
        if not isinstance(step.get("name", ""), str):
            raise ValueError(f"Step {index} name must be text.")
        number(step.get("work_duration_sec", 0), f"Step {index} work duration")
        for key in ("from_location", "to_location"):
            if step.get(key) is not None and not isinstance(step[key], str):
                raise ValueError(f"Step {index} {key} must be text.")
    scenario = payload.get("realtime_scenario_example", {})
    if not isinstance(scenario, dict):
        raise ValueError("Real-time scenario must be a JSON object.")
    for key in ("walking_speed_mps", "congestion_multiplier", "target_sla_sec"):
        if key in scenario:
            number(scenario[key], f"Scenario {key}", True)


async def analyze_process(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
        validate_process_payload(payload)
        analysis = run_full_analysis(payload)
        return JSONResponse(
            {"process": payload, "analysis": analysis, "catalog": catalog_for_client()}
        )
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def parse_chart_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    raw_text = body.get("raw_text", "")
    proc_name = body.get("procedure_name", "Alexandria_Home_Care_SOP")
    current_process = body.get("process") or {}

    parsed = parse_raw_process_chart(
        raw_text=raw_text,
        procedure_name=proc_name,
        existing_locations=current_process.get("locations", {}),
    )
    updated_process = {
        **current_process,
        "procedure_name": parsed["procedure_name"],
        "locations": parsed["locations"],
        "steps": parsed["steps"],
    }
    analysis = run_full_analysis(updated_process)
    return JSONResponse(
        {
            "process": updated_process,
            "analysis": analysis,
            "catalog": catalog_for_client(),
        }
    )


async def upload_chart_endpoint(request: Request) -> JSONResponse:
    """Handles multipart file uploads for Process Charts (.xlsx, .csv, .tsv, .json, .docx, .txt, .md, .svg, .pdf, .png, .jpg, .webp)."""
    try:
        form = await request.form()
        upload_file = form.get("file")
        if upload_file is None or isinstance(upload_file, str):
            return JSONResponse(
                {"error": "No chart file received in upload request."},
                status_code=400,
            )

        file_bytes = await upload_file.read()
        filename = (
            str(form.get("filename") or getattr(upload_file, "filename", "") or "uploaded_chart.csv")
        )
        content_type = str(getattr(upload_file, "content_type", "") or "")
        proc_name = str(form.get("procedure_name") or "").strip()
        requested_model = str(form.get("model") or "gemini-3.5-flash-lite").strip()

        raw_process_json = str(form.get("process_json") or "{}")
        try:
            current_process = json.loads(raw_process_json)
        except json.JSONDecodeError:
            current_process = {}

        updated_process, upload_meta = await import_uploaded_chart_file(
            file_bytes=file_bytes,
            filename=filename,
            content_type=content_type,
            procedure_name=proc_name,
            current_process=current_process,
            workspace_dir=BASE_DIR,
            requested_model=requested_model,
            infer_coords_fn=_infer_alexandria_coords,
        )
        analysis = run_full_analysis(updated_process)
        try:
            db.save_version_checkpoint(
                procedure_name=updated_process.get("procedure_name") or filename,
                state_dict=updated_process,
                label=f"Imported: {filename} ({len(updated_process.get('steps', []))} steps)",
                pathway="routine_visit",
            )
        except Exception:
            pass
        return JSONResponse(
            {
                "process": updated_process,
                "analysis": analysis,
                "upload_meta": upload_meta,
                "catalog": catalog_for_client(),
            }
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


async def download_xlsx_template(request: Request) -> Response:
    """Serves a downloadable Excel (.xlsx) Process Chart template for Alexandria Home Care."""
    xlsx_bytes = build_sample_xlsx_bytes()
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="Alexandria_Home_Care_Process_Chart_Template.xlsx"'
        },
    )


async def save_process(request: Request) -> JSONResponse:
    temp_path = None
    try:
        payload = await request.json()
        if isinstance(payload, dict) and 'process' in payload and isinstance(payload.get('process'), dict):
            payload = payload['process']
        validate_process_payload(payload)
        # Complete analysis and JSON serialization BEFORE touching the saved file.
        analysis = run_full_analysis(payload)
        response = JSONResponse(
            {"status": "saved", "analysis": analysis, "catalog": catalog_for_client()}
        )
        serialized = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False)
        # Replace atomically: a failed or interrupted write leaves the previous SOP intact.
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=os.path.dirname(SAMPLE_FILE),
            prefix=".process-", suffix=".tmp", delete=False,
        ) as handle:
            temp_path = handle.name
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, SAMPLE_FILE)
        temp_path = None
        try:
            db.save_version_checkpoint(
                procedure_name=payload.get("procedure_name") or "Alexandria Home Care SOP",
                state_dict=payload,
                label=f"Saved SOP Checkpoint ({len(payload.get('steps', []))} steps)",
                pathway=payload.get("active_pathway", "routine_visit"),
            )
        except Exception:
            pass
        return response
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except OSError:
        return JSONResponse(
            {"error": "Could not save the process. The previous saved file has been preserved."},
            status_code=500,
        )
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def build_smart_agent_reply(
    user_message: str, process_data: dict[str, Any], analysis: dict[str, Any]
) -> tuple[str, list[str]]:
    """Generates an intelligent, context-aware Alexandria Home Care assistant response."""
    msg = user_message.lower().strip()
    dist = analysis.get("distance", {})
    brk = analysis.get("breakdown", {})
    pt = analysis.get("procedure_time", {})
    rt = analysis.get("realtime_scenario", {})
    opt = analysis.get("optimization", {})
    isum = pt.get("ideal_summary", {})
    emb = isum.get("embedded_case_procedure") or {}
    bn = rt.get("primary_bottleneck") or {"step_id": "-", "name": "None"}

    # 1. Greetings & Introductory Help
    if any(
        w in msg
        for w in [
            "hi",
            "hello",
            "hey",
            "start",
            "help",
            "who are you",
            "مرحبا",
            "اهلا",
            "السلام",
            "صباح الخير",
            "مساء الخير",
            "ابدأ",
            "ازيك",
        ]
    ) and len(msg.split()) <= 4:
        reply = (
            "👋 **Hello! Welcome to the Alexandria Home Care Operations AI Assistant**\n"
            "*(Saudi German Hospital – Alex West Hub)*\n\n"
            "I am ready to help you analyze, check, and optimize your Alexandria Home Care Process Chart. How can I assist you?\n\n"
            "- 🩺 **Embedded Procedure & Ideals**: Inquire about clinical home procedures (Doctor Exam, Wound Dressing, IV Cannula) and benchmark ideal durations.\n"
            "- 🚗 **Alexandria Routing & Distances**: Check road routes and transit times starting from Alex West Hub to patient homes across Alexandria.\n"
            "- 🏥 **Hospital vs. Outside Split**: View the distribution of internal hospital prep vs. outside field care.\n"
            "- ⏱️ **Turnaround Time (TAT) & Critical Path**: Calculate total visit duration, buffer allowances, and bottlenecks.\n"
            "- ⚡ **Lean ECRS Optimization**: Discover recommendations to reduce non-value-added travel and waiting times.\n\n"
            "*Ask any question or click one of the quick prompts below!*"
        )
        return reply, ["calculate_procedure_time", "calculate_distance"]

    # 2. Embedded Procedure / Ideal Times / Case Clinical Service
    if any(
        w in msg
        for w in [
            "procedure",
            "ideal",
            "benchmark",
            "clinical",
            "case",
            "embed",
            "doctor",
            "nurse",
            "wound",
            "cannula",
            "tat",
            "إجراء",
            "كشف",
            "مثالي",
            "حالة",
        ]
    ):
        emb_name = emb.get("name") or "Doctor Home Examination & Comprehensive Assessment"
        actual_min = emb.get("actual_min", 30.0)
        ideal_min = emb.get("ideal_min", 20.0)
        var_min = emb.get("variance_min", 10.0)
        status_label = emb.get("status_label", "Over Ideal Time")
        var_sign = "+" if var_min >= 0 else ""
        direct_care_ratio = isum.get("direct_care_ratio_pct", 12.7)

        reply = (
            "🩺 **Home Visit Case & Embedded Clinical Procedure Summary**:\n\n"
            f"- **Overall Case Turnaround Time (TAT)**: `{pt.get('standard_procedure_time_min', 235.7)} min` (entire visit lifecycle from intake to billing)\n"
            f"- **Embedded Case Procedure**: **{emb_name}** (Step #{emb.get('step_id', 30)})\n"
            f"- **Actual Bedside Duration**: `{actual_min} min`\n"
            f"- **Official Benchmark Ideal**: `{ideal_min} min`\n"
            f"- **Variance vs. Benchmark**: `{var_sign}{var_min} min` ({status_label})\n"
            f"- **Direct Clinical Care Ratio**: `{direct_care_ratio}%` of total case time is direct patient bedside care.\n"
            f"- **Hospital Logistics vs. Travel**: `{pt.get('in_hospital_total_min', 170.5)} min` hospital backbone vs. `{pt.get('total_travel_time_min', 35.2)} min` road transit.\n\n"
            "💡 *Tip: In Step 4 of the dashboard, you can switch the embedded procedure dropdown to any of the 18 home care services or click '⚡ Apply Benchmark' to auto-align.*"
        )
        return reply, ["calculate_procedure_time", "register_procedure_steps"]

    # 3. Distance / Route / Map / Locations
    if any(
        w in msg
        for w in [
            "distance",
            "route",
            "km",
            "meter",
            "map",
            "pin",
            "location",
            "alex west",
            "saudi german",
            "miami",
            "smouha",
            "sidi gaber",
            "gleem",
            "travel",
            "مسافة",
            "طريق",
            "خريطة",
            "موقع",
        ]
    ):
        stops = dist.get("route_stops") or list(process_data.get("locations", {}).keys())
        stops_str = " → ".join(stops) if stops else "Alex West Hub → Patient Visits"
        reply = (
            "🚗 **Alexandria Road Grid & Distance Calculation**:\n\n"
            f"- **Operational Hub**: Saudi German Hospital – Alex West (`31.0985° N, 29.7690° E`)\n"
            f"- **Total Route Distance**: `{dist.get('total_distance_km', 32.4)} km` (`{dist.get('total_distance_m', 32400)} meters`)\n"
            f"- **Stops Count**: `{dist.get('stops_count', len(stops))} stops`\n"
            f"- **Route Stops**: `{stops_str}`\n"
            f"- **Estimated Transit Time**: `{pt.get('total_travel_time_min', 35.2)} min` @ `{pt.get('transit_speed_kmh', 30.6)} km/h` urban road speed\n"
            f"- **Metric Used**: `{dist.get('distance_metric', 'Manhattan Urban Aisle Grid').title()}`\n\n"
            "📍 *Tip: You can drop pins or pick Alexandria districts from the dropdown in Step 2 to recalculate instantly.*"
        )
        return reply, ["calculate_distance"]

    # 4. Hospital vs Outside Split
    if any(
        w in msg
        for w in [
            "hospital",
            "outside",
            "inside",
            "setting",
            "split",
            "diffreniate",
            "differentiate",
            "مستشفى",
            "خارج",
            "داخل",
            "تقسيم",
        ]
    ):
        reply = (
            "🏥 **Hospital vs. Outside-Hospital Workflow Analysis**:\n\n"
            f"- 🏥 **In-Hospital Steps**: `{brk.get('in_hospital_steps', 35)} steps` (`{pt.get('in_hospital_total_min', 170.5)} min`, `{pt.get('in_hospital_time_pct', 72.3)}%` of cycle time)\n"
            f"  * Activities: Call intake, medical triage, car request, ER store consumable checkout, and gate pass release.\n"
            f"- 🏡 **Outside-Hospital Steps**: `{brk.get('outside_hospital_steps', 6)} steps` (`{pt.get('outside_hospital_total_min', 65.2)} min`, `{pt.get('outside_hospital_time_pct', 27.7)}%`)\n"
            f"  * Activities: Road transit across Alexandria and direct clinical bedside care at the patient's home.\n"
            f"- **Direct Clinical Care Ratio**: Only `{isum.get('direct_care_ratio_pct', 12.7)}%` is spent at the bedside — meaning **hospital logistics and coordination take ~72%** of total turnaround time!\n\n"
            "💡 *Recommendation: Automate gate pass approval and pre-kit standard home visit boxes to cut in-hospital preparation by ~40 minutes.*"
        )
        return reply, ["register_procedure_steps", "calculate_procedure_time"]

    # 5. Optimization & Lean ECRS
    if any(
        w in msg
        for w in [
            "optimize",
            "optimization",
            "lean",
            "ecrs",
            "improve",
            "reduce",
            "waste",
            "proposal",
            "تحسين",
            "تطوير",
        ]
    ):
        imp = opt.get("improvements", {})
        after = opt.get("after_metrics", {})
        reply = (
            "⚡ **Lean Optimization & ECRS Recommendations (Alexandria Home Care)**:\n\n"
            f"- **Distance Savings**: `-{imp.get('distance_reduction_pct', 24.5)}%` reduction (from `{dist.get('total_distance_km', 32.4)} km` down to `{after.get('total_distance_km', 24.5)} km`)\n"
            f"- **Case Turnaround Time Reduction**: `-{imp.get('time_reduction_pct', 28.2)}%` (saving ~`{round(pt.get('standard_procedure_time_min', 235.7) - after.get('total_procedure_time_min', 169.0), 1)} min` per home visit)\n"
            f"- **8-Hour Shift Capacity**: Increases from `{round(pt.get('theoretical_hourly_throughput_units', 2.0)*8, 1)} visits` to `{round(after.get('theoretical_hourly_throughput_units', 2.8)*8, 1)} visits` (`+{imp.get('throughput_gain_pct', 39.4)}%` capacity gain)\n\n"
            "**Key Lean Actions (ECRS)**:\n"
            "1. **Eliminate**: Manual paper borrowing forms for medical devices (switch to electronic barcode checkout).\n"
            "2. **Combine**: Clinical consumable requisition with pharmacy dispatch to remove redundant ER Store approval delays.\n"
            "3. **Rearrange**: Cluster patient visits geographically along the Alexandria coastal and tram corridors.\n"
            "4. **Simplify**: Digital gate pass release with pre-authorized security clearance."
        )
        return reply, ["generate_optimization_proposal"]

    # 6. Real-Time Scenario & Traffic
    if any(
        w in msg
        for w in [
            "traffic",
            "scenario",
            "realtime",
            "real-time",
            "delay",
            "bottleneck",
            "sla",
            "congestion",
            "زحمة",
            "مرور",
            "تأخير",
        ]
    ):
        reply = (
            f"🚦 **Real-Time Operational Simulation ({rt.get('scenario_name', 'Alexandria Peak Traffic')})**:\n\n"
            f"- **Real-Time Turnaround Time**: `{rt.get('realtime_cycle_time_min', 290.4)} min` (`+{rt.get('time_impact_pct', 23.2)}%` over standard cycle)\n"
            f"- **Target SLA Status**: **{rt.get('sla_status', 'COMPLIANT')}** (Target SLA: `{round(rt.get('target_sla_sec', 5400)/60)} min`)\n"
            f"- **Primary Bottleneck**: Step #{bn.get('step_id', '-')} **{bn.get('name', 'N/A')}**\n"
            f"- **Traffic Factor**: 1.4x road congestion delay on Abu Qir & Corniche routes."
        )
        return reply, ["simulate_realtime_scenario"]

    # 7. Default Comprehensive Audit
    reply = (
        "📋 **Alexandria Home Care Process Audit Report** (Saudi German Alex West Hub):\n\n"
        f"1. **Case Turnaround Time (TAT)**: `{pt.get('standard_procedure_time_min', 235.7)} min` across `{brk.get('total_steps', 41)} steps`.\n"
        f"2. **Hospital vs. Outside Split**: 🏥 `{brk.get('in_hospital_steps', 35)}` In-Hospital steps (`{pt.get('in_hospital_total_min', 170.5)} min`, `{pt.get('in_hospital_time_pct', 72.3)}%`) vs. 🏡 `{brk.get('outside_hospital_steps', 6)}` Outside steps (`{pt.get('outside_hospital_total_min', 65.2)} min`, `{pt.get('outside_hospital_time_pct', 27.7)}%`).\n"
        f"3. **Embedded Clinical Procedure**: **{emb.get('name', 'Doctor Home Examination')}** — Actual: `{emb.get('actual_min', 30.0)} min` vs. Ideal: `{emb.get('ideal_min', 20.0)} min` (`{emb.get('status_label', 'Over Ideal')}`). Direct Care Ratio: `{isum.get('direct_care_ratio_pct', 12.7)}%`.\n"
        f"4. **Alexandria Route Distance**: `{dist.get('total_distance_km', 32.4)} km` across `{dist.get('stops_count', 4)} stops`, transit time `{pt.get('total_travel_time_min', 35.2)} min`.\n"
        f"5. **Real-Time Traffic Check**: `{rt.get('realtime_cycle_time_min', 290.4)} min`, SLA: **{rt.get('sla_status', 'COMPLIANT')}**, Bottleneck: **Step #{bn.get('step_id', '-')} ({bn.get('name', 'N/A')})**.\n"
        f"6. **Optimization Opportunity**: `-{opt.get('improvements', {}).get('distance_reduction_pct', 24.5)}%` distance and `-{opt.get('improvements', {}).get('time_reduction_pct', 28.2)}%` cycle time, boosting visit capacity by `+{opt.get('improvements', {}).get('throughput_gain_pct', 39.4)}%`."
    )
    return reply, [
        "calculate_distance",
        "register_procedure_steps",
        "calculate_procedure_time",
        "simulate_realtime_scenario",
        "generate_optimization_proposal",
    ]


async def ai_status_endpoint(request: Request) -> JSONResponse:
    """Returns status of connected Google Gemini AI engine."""
    return JSONResponse(ai_service.get_ai_status())


async def ai_generate_steps_endpoint(request: Request) -> JSONResponse:
    """Generates structured clinical ASME process steps using Gemini."""
    topic = "Routine Home Care Clinical Visit"
    try:
        body = await request.json()
        topic = body.get("topic") or body.get("procedure_name") or topic
        prompt = body.get("prompt")
        setting_focus = body.get("setting_focus", "all")
        model = body.get("model") or "gemini-3.5-flash-lite"
        res = await ai_service.generate_process_steps(topic, prompt=prompt, setting_focus=setting_focus, requested_model=model)
        return JSONResponse(res)
    except Exception as exc:
        fallback = ai_service._fallback_generate_steps(topic)
        fallback["note"] = f"Generated via Alexandria Clinical Protocol Engine (Offline Fallback: {exc})"
        return JSONResponse(fallback)


async def ai_audit_process_endpoint(request: Request) -> JSONResponse:
    """Audits active process chart against JCI standards and Lean waste (Muda) using Gemini."""
    try:
        body = await request.json()
        process_data = body.get("process") or {}
        analysis_data = body.get("analysis")
        model = body.get("model") or "gemini-3.5-flash-lite"
        res = await ai_service.audit_process_chart(process_data, analysis_data=analysis_data, requested_model=model)
        return JSONResponse(res)
    except Exception as exc:
        fallback = ai_service._fallback_audit_process(process_data if "process_data" in locals() else {})
        fallback["note"] = f"Offline fallback audit: {exc}"
        return JSONResponse(fallback)


async def ai_smart_optimize_endpoint(request: Request) -> JSONResponse:
    """Generates tailored Lean ECRS optimization proposals using Gemini."""
    try:
        body = await request.json()
        process_data = body.get("process") or {}
        analysis_data = body.get("analysis")
        model = body.get("model") or "gemini-3.5-flash-lite"
        res = await ai_service.generate_smart_optimization(process_data, analysis_data=analysis_data, requested_model=model)
        return JSONResponse(res)
    except Exception as exc:
        fallback = ai_service._fallback_smart_optimize(process_data if "process_data" in locals() else {})
        fallback["note"] = f"Offline fallback optimization: {exc}"
        return JSONResponse(fallback)


async def ai_analyze_step_endpoint(request: Request) -> JSONResponse:
    """Analyzes a written step description to auto-assign person/role, location/setting,
    ASME category, estimated duration, overlap check, and position suggestion.
    """
    body: dict[str, Any] = {}
    try:
        body = await request.json()
        step_text = (
            body.get("step_text")
            or body.get("name")
            or body.get("description")
            or body.get("text")
            or ""
        )
        current_index = int(body.get("current_index", 0))
        total_steps = int(body.get("total_steps", 1))
        procedure_name = body.get("procedure_name") or ""
        model = body.get("model") or "gemini-3.5-flash-lite"
        analysis = await ai_service.analyze_step_with_ai(
            step_text=step_text,
            current_index=current_index,
            total_steps=total_steps,
            procedure_name=procedure_name,
            requested_model=model,
        )
        return JSONResponse(analysis)
    except Exception as exc:
        fallback_text = (
            body.get("step_text")
            or body.get("name")
            or body.get("description")
            or body.get("text")
            or ""
        )
        fallback = ai_service.infer_step_intelligence(
            step_text=fallback_text,
            current_index=int(body.get("current_index", 0)),
            total_steps=int(body.get("total_steps", 1)),
        )
        fallback["error"] = str(exc)
        return JSONResponse(fallback)


async def ai_auto_enrich_steps_endpoint(request: Request) -> JSONResponse:
    """Batch enriches an entire process chart with AI-deduced roles, settings, categories, durations, overlaps, and sequence recommendations."""
    try:
        body = await request.json()
        steps = body.get("steps") or []
        procedure_name = body.get("procedure_name") or ""
        model = body.get("model") or "gemini-3.5-flash-lite"
        enriched = await ai_service.auto_enrich_chart_steps(
            steps=steps,
            procedure_name=procedure_name,
            requested_model=model,
        )
        return JSONResponse({"steps": enriched, "procedure_name": procedure_name})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)



async def db_status_endpoint(request: Request) -> JSONResponse:
    """Returns database size, record counts, and vector index health."""
    stats = db.get_db_stats()
    return JSONResponse(stats)


async def db_list_versions_endpoint(request: Request) -> JSONResponse:
    """Returns stored process version checkpoints from SQLite."""
    limit = int(request.query_params.get("limit", 30))
    versions = db.list_version_checkpoints(limit=limit)
    return JSONResponse({"versions": versions})


async def db_save_version_endpoint(request: Request) -> JSONResponse:
    """Saves a process version checkpoint to SQLite."""
    body = await request.json()
    proc = body.get("process") or {}
    label = body.get("label") or "Saved Checkpoint"
    pathway = body.get("pathway") or "routine_visit"
    proc_name = proc.get("procedure_name") or "Alexandria Home Care SOP"
    v_id = db.save_version_checkpoint(
        procedure_name=proc_name,
        state_dict=proc,
        label=label,
        pathway=pathway,
        version_id=body.get("id"),
    )
    return JSONResponse({"status": "saved", "id": v_id, "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")})


async def db_clear_versions_endpoint(request: Request) -> JSONResponse:
    """Clears all stored version checkpoints from SQLite."""
    count = db.delete_all_versions()
    return JSONResponse({"deleted": count, "status": "ok"})


async def route_directions_endpoint(request: Request) -> JSONResponse:
    """Returns real driving road geometry along Alexandria street corridors."""
    try:
        qp = request.query_params
        from_lat = float(qp.get("from_lat", 31.0985))
        from_lon = float(qp.get("from_lon", 29.7690))
        to_lat = float(qp.get("to_lat", 31.2810))
        to_lon = float(qp.get("to_lon", 30.0155))
        route_info = alexandria_router.get_road_route_directions(from_lat, from_lon, to_lat, to_lon)
        return JSONResponse(route_info)
    except Exception as exc:
        return JSONResponse({"status": "error", "error": str(exc)}, status_code=400)


async def db_search_policies_endpoint(request: Request) -> JSONResponse:
    """Searches clinical policies using semantic vector embeddings with FTS5 fallback."""
    body = await request.json()
    query = (body.get("query") or "").strip()
    top_k = int(body.get("limit", 4))
    results = embeddings_service.search_policies(query, top_k=top_k)
    return JSONResponse({"query": query, "policies": results})


async def db_search_steps_endpoint(request: Request) -> JSONResponse:
    """Finds steps semantically related to a query (e.g. 'blood draw' matches 'venipuncture')."""
    body = await request.json()
    query = (body.get("query") or "").strip()
    steps = body.get("steps") or []
    top_k = int(body.get("limit", 5))
    results = embeddings_service.search_steps(query, steps, top_k=top_k)
    return JSONResponse({"query": query, "steps": results})


async def db_find_duplicates_endpoint(request: Request) -> JSONResponse:
    """Identifies near-duplicate steps across a process chart for Lean ECRS combination."""
    body = await request.json()
    steps = body.get("steps") or []
    threshold = float(body.get("threshold", 0.85))
    dups = embeddings_service.find_near_duplicate_steps(steps, threshold=threshold)
    return JSONResponse({"duplicates": dups, "count": len(dups)})


async def chat_with_agent(request: Request) -> JSONResponse:
    body = await request.json()
    user_message = (body.get("message") or "").strip()
    model_name = body.get("model") or "gemini-3.5-flash-lite"
    process_data = body.get("process") or {}

    if not user_message:
        return JSONResponse({"error": "Empty message"}, status_code=400)

    lower_msg = user_message.lower()
    if any(k in lower_msg for k in ("/collaborate", "two agents", "two agent", "multi agent", "agent a and agent b")):
        active_proc = process_data
        if not active_proc or not isinstance(active_proc, dict) or not active_proc.get("steps"):
            if os.path.exists(SAMPLE_FILE):
                try:
                    with open(SAMPLE_FILE, "r", encoding="utf-8") as fh:
                        active_proc = json.load(fh)
                except Exception:
                    active_proc = {}
            else:
                active_proc = {}
        collab_state = run_deterministic_two_agent_pipeline(active_proc)
        dialogue_text = "\n\n".join([f"**{t['sender']}**:\n> {t['message']}" for t in collab_state.turn_log])
        reply = (
            f"### 🤝 Two-Agent Collaboration Dossier\n\n"
            f"**Baseline Audit (Agent A - Process Inspector):**\n"
            f"* Total Route: {collab_state.diagnostics.total_distance_m:.1f}m across {collab_state.diagnostics.locations_count} stations\n"
            f"* Steps: {collab_state.diagnostics.total_steps} ({collab_state.diagnostics.va_steps} VA, {collab_state.diagnostics.nva_steps} NVA)\n"
            f"* Cycle Time: {collab_state.diagnostics.baseline_cycle_time_sec:.1f}s | SLA: {collab_state.diagnostics.sla_status}\n\n"
            f"**Lean Countermeasures (Agent B - Optimizer):**\n"
            f"* Projected Cycle Time: {collab_state.proposal.projected_cycle_time_sec:.1f}s (-{collab_state.proposal.cycle_time_reduction_pct:.1f}%)\n"
            f"* Route Distance: {collab_state.proposal.projected_distance_m:.1f}m | Throughput Gain: +{collab_state.proposal.throughput_gain_pct:.1f}%\n\n"
            f"**Final Audit Verdict (Agent A):**\n"
            f"* Status: **{'APPROVED [PASS]' if collab_state.verdict.approved else 'REVISIONS REQUIRED [FAIL]'}** (Feasibility: {int(collab_state.verdict.feasibility_score * 100)}%)\n"
            f"* Notes: {collab_state.verdict.evaluator_notes}\n\n"
            f"---\n**Turn-by-Turn Dialogue:**\n\n{dialogue_text}"
        )
        return JSONResponse({
            "reply": reply,
            "mode": "two_agent_collaborative",
            "diagnostics": collab_state.diagnostics.to_dict(),
            "verdict": collab_state.verdict.to_dict(),
        })

    # Policy RAG search using embedded vector database
    retrieved_policies = embeddings_service.search_policies(user_message, top_k=2)

    # Chat is read-only: do not overwrite SAMPLE_FILE without explicit user save
    force_local = bool(body.get("force_local", False))
    analysis = run_full_analysis(process_data)
    result = await ai_service.chat_with_clinical_ai(
        message=user_message,
        process_data=process_data,
        analysis_data=analysis,
        model_name=model_name,
        force_local=force_local,
        workspace_dir=BASE_DIR,
        retrieved_policies=retrieved_policies,
    )
    # Log to chat_history table
    try:
        conn = db.get_connection()
        with conn:
            conn.execute(
                "INSERT INTO chat_history (role, message, sources_json, created_at) VALUES (?, ?, ?, ?)",
                ("user", user_message, None, time.time())
            )
            conn.execute(
                "INSERT INTO chat_history (role, message, sources_json, created_at) VALUES (?, ?, ?, ?)",
                ("assistant", result.get("reply", ""), json.dumps(result.get("sources", [])), time.time())
            )
        conn.close()
    except Exception:
        pass
    return JSONResponse(result)


async def db_get_approval_endpoint(request: Request) -> JSONResponse:
    """Returns the SOP governance approval status for the selected pathway."""
    pathway_id = request.query_params.get("pathway_id", "routine_visit")
    return JSONResponse(db.get_sop_approval(pathway_id))


async def db_set_approval_endpoint(request: Request) -> JSONResponse:
    """Updates the SOP governance approval status (draft, under_review, approved)."""
    body = await request.json()
    pathway_id = str(body.get("pathway_id") or "routine_visit").strip()
    procedure_name = str(body.get("procedure_name") or pathway_id).strip()
    status = str(body.get("status") or "draft").strip()
    reviewer_name = str(body.get("reviewer_name") or "").strip()
    reviewer_role = str(body.get("reviewer_role") or "").strip()
    notes = str(body.get("notes") or "").strip()
    return JSONResponse(
        db.set_sop_approval(
            pathway_id=pathway_id,
            procedure_name=procedure_name,
            status=status,
            reviewer_name=reviewer_name,
            reviewer_role=reviewer_role,
            notes=notes,
        )
    )


async def chat_with_agent_stream(request: Request) -> StreamingResponse:
    """Streams AI Assistant responses via Server-Sent Events (SSE) for instant first-token latency."""
    body = await request.json()
    user_message = (body.get("message") or "").strip()
    model_name = body.get("model") or "gemini-3.5-flash-lite"
    process_data = body.get("process") or {}
    force_local = bool(body.get("force_local", False))

    async def event_generator():
        if not user_message:
            yield f"data: {json.dumps({'type': 'error', 'error': 'Empty message'})}\n\n"
            return

        # 1. Immediate status token (<50ms)
        retrieved_policies = embeddings_service.search_policies(user_message, top_k=2)
        analysis = run_full_analysis(process_data)
        yield f"data: {json.dumps({'type': 'meta', 'sources': retrieved_policies, 'tool_calls': ['analyze_process', 'search_policies']})}\n\n"

        result = await ai_service.chat_with_clinical_ai(
            message=user_message,
            process_data=process_data,
            analysis_data=analysis,
            model_name=model_name,
            force_local=force_local,
            workspace_dir=BASE_DIR,
            retrieved_policies=retrieved_policies,
        )
        full_reply = str(result.get("reply") or "Completed check.")
        mode = result.get("mode", "local")
        sources = result.get("sources") or retrieved_policies
        tool_calls = result.get("tool_calls") or []

        # Stream chunks smoothly for responsive progressive rendering
        words = full_reply.split(" ")
        chunk_size = 5
        for i in range(0, len(words), chunk_size):
            piece = " ".join(words[i : i + chunk_size])
            if i + chunk_size < len(words):
                piece += " "
            yield f"data: {json.dumps({'type': 'token', 'text': piece})}\n\n"
            await asyncio.sleep(0.018)

        try:
            conn = db.get_connection()
            with conn:
                conn.execute(
                    "INSERT INTO chat_history (role, message, sources_json, created_at) VALUES (?, ?, ?, ?)",
                    ("user", user_message, None, time.time()),
                )
                conn.execute(
                    "INSERT INTO chat_history (role, message, sources_json, created_at) VALUES (?, ?, ?, ?)",
                    ("assistant", full_reply, json.dumps(sources), time.time()),
                )
            conn.close()
        except Exception:
            pass

        yield f"data: {json.dumps({'type': 'done', 'mode': mode, 'sources': sources, 'tool_calls': tool_calls})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# ---------------- PHYSIOTHERAPY SESSION ENDPOINTS ----------------

async def physio_get_data_endpoint(request: Request) -> JSONResponse:
    """Returns all clinicians, patients, visits, targets, and summary metrics for a service (or all)."""
    try:
        service_type = request.query_params.get("service_type") or "physio"
        return JSONResponse(db.get_physio_data(service_type=service_type))
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_add_visit_endpoint(request: Request) -> JSONResponse:
    """Adds a new clinical visit session to SQLite for any of the 8 Home Care services."""
    try:
        body = await request.json()
        patient_pin = str(body.get("patient_pin") or "").strip()
        doctor_id = str(body.get("doctor_id") or "").strip()
        visit_date = str(body.get("visit_date") or "").strip()
        next_visit_date = str(body.get("next_visit_date") or "").strip()
        receipt_number = str(body.get("receipt_number") or "").strip()
        service_code = str(body.get("service_code") or "").strip()
        service_name = str(body.get("service_name") or "").strip()
        duty_status = str(body.get("duty_status") or "On Duty").strip()
        payment_method = str(body.get("payment_method") or "Cash").strip() or "Cash"
        raw_amt = body.get("amount")
        try:
            amount_val = float(raw_amt) if (raw_amt is not None and str(raw_amt).strip() != "") else 0.0
        except (TypeError, ValueError):
            amount_val = 0.0
        raw_paid = body.get("amount_paid")
        amount_paid_val = None
        if raw_paid is not None and str(raw_paid).strip() != "":
            try:
                amount_paid_val = float(raw_paid)
            except (TypeError, ValueError):
                amount_paid_val = None
        service_type = str(body.get("service_type") or request.query_params.get("service_type") or "physio").strip()
        notes = str(body.get("notes") or "").strip()
        auto_generate_multi = bool(body.get("auto_generate_multi_visits", False))
        start_date = str(body.get("start_date") or "").strip()
        end_date = str(body.get("end_date") or "").strip()
        try:
            date_interval_days = int(body.get("date_interval_days") or 2)
        except (TypeError, ValueError):
            date_interval_days = 2
        multi_visit_dates = body.get("multi_visit_dates")
        tariff_allocation = str(body.get("tariff_allocation") or "unit_rate").strip()

        if not patient_pin or not doctor_id or not visit_date or not next_visit_date:
            return JSONResponse(
                {"status": "error", "message": "Patient, Clinician, Session Date, and Next Session Date are required."},
                status_code=400,
            )
        return JSONResponse(
            db.add_physio_visit(
                patient_pin=patient_pin,
                doctor_id=doctor_id,
                visit_date=visit_date,
                next_visit_date=next_visit_date,
                notes=notes,
                service_type=service_type,
                receipt_number=receipt_number,
                service_code=service_code,
                service_name=service_name,
                amount=amount_val,
                duty_status=duty_status,
                payment_method=payment_method,
                amount_paid=amount_paid_val,
                auto_generate_multi_visits=auto_generate_multi,
                start_date=start_date,
                end_date=end_date,
                date_interval_days=date_interval_days,
                multi_visit_dates=multi_visit_dates,
                tariff_allocation=tariff_allocation,
                additional_staff_ids=body.get("additional_staff_ids"),
            )
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_edit_visit_endpoint(request: Request) -> JSONResponse:
    """Edits an existing clinical visit session in SQLite."""
    try:
        body = await request.json()
        visit_id = body.get("id")
        patient_pin = str(body.get("patient_pin") or "").strip()
        doctor_id = str(body.get("doctor_id") or "").strip()
        visit_date = str(body.get("visit_date") or "").strip()
        next_visit_date = str(body.get("next_visit_date") or "").strip()
        receipt_number = str(body.get("receipt_number") or "").strip()
        service_code = str(body["service_code"]).strip() if "service_code" in body and body["service_code"] is not None else None
        service_name = str(body["service_name"]).strip() if "service_name" in body and body["service_name"] is not None else None
        duty_status = str(body["duty_status"]).strip() if "duty_status" in body and body["duty_status"] is not None else None
        payment_method = str(body["payment_method"]).strip() if "payment_method" in body and body["payment_method"] is not None else None
        amount_val = None
        if "amount" in body and body["amount"] is not None:
            s_amt = str(body["amount"]).strip()
            try:
                amount_val = float(s_amt) if s_amt != "" else 0.0
            except (TypeError, ValueError):
                amount_val = None
        amount_paid_val = None
        if "amount_paid" in body and body["amount_paid"] is not None:
            s_paid = str(body["amount_paid"]).strip()
            try:
                amount_paid_val = float(s_paid) if s_paid != "" else None
            except (TypeError, ValueError):
                amount_paid_val = None
        service_type = str(body.get("service_type") or request.query_params.get("service_type") or "physio").strip()
        notes = str(body.get("notes") or "").strip()
        if not visit_id or not patient_pin or not doctor_id or not visit_date or not next_visit_date:
            return JSONResponse(
                {"status": "error", "message": "Session ID, Patient, Clinician, Session Date, and Next Session Date are required."},
                status_code=400,
            )
        return JSONResponse(
            db.edit_physio_visit(
                visit_id=visit_id,
                patient_pin=patient_pin,
                doctor_id=doctor_id,
                visit_date=visit_date,
                next_visit_date=next_visit_date,
                notes=notes,
                service_type=service_type,
                receipt_number=receipt_number,
                service_code=service_code,
                service_name=service_name,
                amount=amount_val,
                duty_status=duty_status,
                payment_method=payment_method,
                amount_paid=amount_paid_val,
                additional_staff_ids=body.get("additional_staff_ids") if "additional_staff_ids" in body else None,
            )
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_delete_visit_endpoint(request: Request) -> JSONResponse:
    """Deletes a clinical visit session by ID from SQLite."""
    try:
        body = await request.json()
        visit_id = body.get("id")
        service_type = str(body.get("service_type") or request.query_params.get("service_type") or "physio").strip()
        if not visit_id:
            return JSONResponse({"status": "error", "message": "Session ID is required."}, status_code=400)
        return JSONResponse(db.delete_physio_visit(visit_id=visit_id, service_type=service_type))
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_set_target_endpoint(request: Request) -> JSONResponse:
    """Updates global default session target or per-patient session target for a specific service."""
    try:
        body = await request.json()
        default_target = body.get("default_target")
        patient_pin = body.get("patient_pin")
        patient_target = body.get("patient_target") if body.get("patient_target") is not None else body.get("target_sessions")
        service_type = str(body.get("service_type") or "physio").strip()
        return JSONResponse(
            db.set_physio_target(
                default_target=int(default_target) if default_target is not None else None,
                patient_pin=str(patient_pin).strip() if patient_pin else None,
                patient_target=int(patient_target) if patient_target is not None else None,
                service_type=service_type,
            )
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_add_patient_endpoint(request: Request) -> JSONResponse:
    """Adds a new patient to SQLite with optional phone and district."""
    try:
        body = await request.json()
        pin = str(body.get("pin") or "").strip()
        name = str(body.get("name") or "").strip()
        service_type = str(body.get("service_type") or "physio").strip()
        target_sessions = int(body.get("target_sessions") or 0)
        phone = str(body.get("phone") or "").strip()
        district = str(body.get("district") or "").strip()
        name_ar = str(body.get("name_ar") or "").strip()
        if not pin or not name:
            return JSONResponse({"status": "error", "message": "PIN and Patient Full Name are required."}, status_code=400)
        return JSONResponse(db.add_physio_patient(
            pin=pin,
            name=name,
            target_sessions=target_sessions,
            service_type=service_type,
            phone=phone,
            district=district,
            name_ar=name_ar,
        ))
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_update_patient_endpoint(request: Request) -> JSONResponse:
    """Updates an existing patient's demographics, target sessions, and PIN."""
    try:
        body = await request.json()
        original_pin = str(body.get("original_pin") or body.get("pin") or "").strip()
        pin = str(body.get("pin") or original_pin).strip()
        name = str(body.get("name") or "").strip()
        service_type = str(body.get("service_type") or "physio").strip()
        target_sessions = int(body.get("target_sessions") or 0)
        phone = str(body.get("phone") or "").strip()
        district = str(body.get("district") or "").strip()
        name_ar = body.get("name_ar")
        if not original_pin or not pin or not name:
            return JSONResponse({"status": "error", "message": "PIN and Patient Full Name are required."}, status_code=400)
        return JSONResponse(db.update_physio_patient(
            original_pin=original_pin,
            pin=pin,
            name=name,
            target_sessions=target_sessions,
            service_type=service_type,
            phone=phone,
            district=district,
            name_ar=str(name_ar).strip() if name_ar is not None else None,
        ))
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def patients_data_log_endpoint(request: Request) -> JSONResponse:
    """Returns enriched patient registry log with visit/request totals and duplicate hints."""
    try:
        return JSONResponse(db.get_patient_data_log())
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)


async def patients_merge_endpoint(request: Request) -> JSONResponse:
    """Merges one or more duplicate patient records into a target patient PIN."""
    try:
        body = await request.json()
        source_pins = body.get("source_pins") or []
        target_pin = str(body.get("target_pin") or "").strip()
        service_type = str(body.get("service_type") or "physio").strip()
        return JSONResponse(db.merge_physio_patients(
            source_pins=source_pins,
            target_pin=target_pin,
            service_type=service_type,
        ))
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def duplicate_receipt_check_endpoint(request: Request) -> JSONResponse:
    """Checks if a receipt number has already been recorded on another visit."""
    try:
        rcpt = request.query_params.get("receipt_number", "")
        exclude_id = request.query_params.get("exclude_id")
        exc_int = int(exclude_id) if exclude_id and exclude_id.isdigit() else None
        matches = db.check_duplicate_receipt(receipt_number=rcpt, exclude_id=exc_int)
        return JSONResponse({"status": "success", "is_duplicate": len(matches) > 0, "matches": matches})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def settle_balance_endpoint(request: Request) -> JSONResponse:
    """Quickly settles or records payment on a visit with outstanding balance."""
    try:
        body = await request.json()
        visit_id = body.get("id")
        amount_paid = float(body.get("amount_paid") or 0)
        receipt_number = str(body.get("receipt_number") or "").strip()
        payment_method = str(body.get("payment_method") or "Cash").strip()
        notes = str(body.get("notes") or "").strip()
        service_type = str(body.get("service_type") or "all").strip()
        if not visit_id:
            return JSONResponse({"status": "error", "message": "Session ID is required."}, status_code=400)
        res = db.settle_physio_visit_balance(
            visit_id=int(visit_id),
            amount_paid=amount_paid,
            receipt_number=receipt_number,
            payment_method=payment_method,
            notes_append=notes,
            service_type=service_type
        )
        return JSONResponse({"status": "success", "data": res, "visits": res.get("visits", [])})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def db_backup_endpoint(request: Request) -> JSONResponse:
    """Creates an instant timestamped encrypted backup of alexandria_care.db."""
    try:
        passphrase = None
        if request.method == "POST":
            try:
                body = await request.json()
                passphrase = str(body.get("passphrase") or "").strip() or None
            except ValueError:
                pass
        res = db.backup_database(reason="manual", max_keep=30, passphrase=passphrase)
        return JSONResponse(res)
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def db_backups_list_endpoint(request: Request) -> JSONResponse:
    """Lists available SQLite backups."""
    try:
        return JSONResponse({"status": "success", "backups": db.list_database_backups()})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def db_restore_endpoint(request: Request) -> JSONResponse:
    """Validates and restores alexandria_care.db from a named backup file."""
    try:
        body = await request.json()
        filename = str(body.get("filename") or "").strip()
        passphrase = str(body.get("passphrase") or "").strip() or None
        res = db.restore_database(filename, passphrase=passphrase)
        if not res.get("ok"):
            return JSONResponse({"status": "error", "message": res.get("error", "Restore failed")}, status_code=400)
        return JSONResponse({"status": "success", **res})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def patient_statement_endpoint(request: Request) -> JSONResponse:
    """Generates an individual patient billing statement and session history."""
    try:
        pin = str(request.query_params.get("pin") or "").strip()
        if not pin:
            return JSONResponse({"status": "error", "message": "Patient PIN is required."}, status_code=400)
        res = hc_report_exporter.compute_patient_statement(pin)
        return JSONResponse(res)
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_add_doctor_endpoint(request: Request) -> JSONResponse:
    """Adds a new clinician / healthcare staff member to SQLite."""
    try:
        body = await request.json()
        doc_id = str(body.get("id") or "").strip()
        name = str(body.get("name") or "").strip()
        service_type = str(body.get("service_type") or "physio").strip()
        role_title = str(body.get("role_title") or "").strip()
        if not doc_id or not name:
            return JSONResponse({"status": "error", "message": "ID and Clinician Full Name are required."}, status_code=400)
        return JSONResponse(db.add_physio_doctor(doc_id=doc_id, name=name, service_type=service_type, role_title=role_title))
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_reset_endpoint(request: Request) -> JSONResponse:
    """Resets visits and staff for a specific service or all services."""
    try:
        body = {}
        try:
            body = await request.json()
        except Exception:
            pass
        service_type = body.get("service_type") or request.query_params.get("service_type") or "all"
        db.ensure_physio_seeded(force_reset=True, service_type=service_type if service_type != "all" else None)
        ret_svc = service_type if (service_type in db.HOMECARE_SERVICES or service_type == "all") else "physio"
        return JSONResponse(db.get_physio_data(service_type=ret_svc))
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_audit_endpoint(request: Request) -> JSONResponse:
    """Returns the pre-ingestion data validation & error audit report for the Home Care database."""
    try:
        return JSONResponse(db.get_excel_audit_report())
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def physio_validate_excel_endpoint(request: Request) -> JSONResponse:
    """Checks an uploaded Home Care Excel (.xlsx) file for errors before adding (or commits when commit=true)."""
    temp_dir = None
    try:
        form = await request.form()
        upload = form.get("file")
        commit_raw = str(form.get("commit") or request.query_params.get("commit") or "false").strip().lower()
        commit = commit_raw in ("1", "true", "yes")
        service_type = str(form.get("service_type") or request.query_params.get("service_type") or "physio").strip()

        if upload is None or not hasattr(upload, "read"):
            return JSONResponse({"status": "error", "message": "Please select an Excel (.xlsx) file to validate."}, status_code=400)

        filename = os.path.basename(str(getattr(upload, "filename", "") or "uploaded_homecare.xlsx"))
        if not filename.lower().endswith(".xlsx"):
            return JSONResponse({"status": "error", "message": "Only .xlsx Excel workbooks are supported by the clinical validator."}, status_code=400)

        content = await upload.read()
        if not content:
            return JSONResponse({"status": "error", "message": "Uploaded file is empty."}, status_code=400)

        temp_dir = tempfile.mkdtemp(prefix="hc_audit_")
        temp_path = os.path.join(temp_dir, filename)
        with open(temp_path, "wb") as fh:
            fh.write(content)

        result = db.validate_or_import_excel_file(
            file_path=temp_path,
            original_filename=filename,
            commit=commit,
            service_type=service_type,
        )
        return JSONResponse(result)
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)
    finally:
        if temp_dir and os.path.exists(temp_dir):
            shutil.rmtree(temp_dir, ignore_errors=True)




async def visits_report_preview_endpoint(request: Request) -> JSONResponse:
    """Returns enriched SGH Home Care report data (matching HC 1-10 to 15-10.xlsx) + KPIs for preview/printing."""
    try:
        qp = request.query_params
        report = hc_report_exporter.compute_enriched_visits_report(
            service_type=qp.get("service_type") or "all",
            date_from=qp.get("date_from") or "",
            date_to=qp.get("date_to") or "",
            patient_pin=qp.get("patient_pin") or "",
            doctor_id=qp.get("doctor_id") or "",
            search_query=qp.get("search") or qp.get("q") or "",
        )
        report["xlsx_filename"] = hc_report_exporter.make_export_filename(report, "xlsx")
        return JSONResponse({"status": "success", "report": report, **report})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def visits_export_endpoint(request: Request) -> Response:
    """Streams an official SGH Home Care report in .xlsx (4-sheet TableStyleMedium9), .csv, or .tsv format."""
    try:
        qp = request.query_params
        fmt = (qp.get("format") or "xlsx").strip().lower()
        report = hc_report_exporter.compute_enriched_visits_report(
            service_type=qp.get("service_type") or "all",
            date_from=qp.get("date_from") or "",
            date_to=qp.get("date_to") or "",
            patient_pin=qp.get("patient_pin") or "",
            doctor_id=qp.get("doctor_id") or "",
            search_query=qp.get("search") or qp.get("q") or "",
        )
        if fmt == "csv":
            payload = hc_report_exporter.build_visits_delimited_bytes(report, delimiter=",")
            media_type = "text/csv; charset=utf-8"
            filename = hc_report_exporter.make_export_filename(report, "csv")
        elif fmt == "tsv":
            payload = hc_report_exporter.build_visits_delimited_bytes(report, delimiter="\t")
            media_type = "text/tab-separated-values; charset=utf-8"
            filename = hc_report_exporter.make_export_filename(report, "tsv")
        else:
            payload = hc_report_exporter.build_visits_xlsx_bytes(report)
            media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            filename = hc_report_exporter.make_export_filename(report, "xlsx")

        try:
            conn = db.get_connection()
            with conn:
                db.log_audit_event(conn, "export", filename, f"export_{fmt}", note=f"Exported {fmt} ({len(report.get('visits', []))} visits)")
            conn.close()
        except Exception:
            pass

        return Response(
            content=payload,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def visits_export_local_endpoint(request: Request) -> JSONResponse:
    """Saves the exported SGH report directly into ~/Downloads and optionally opens it in Excel on Windows."""
    try:
        body = await request.json()
        fmt = str(body.get("format") or "xlsx").strip().lower()
        report = hc_report_exporter.compute_enriched_visits_report(
            service_type=str(body.get("service_type") or "all"),
            date_from=str(body.get("date_from") or ""),
            date_to=str(body.get("date_to") or ""),
            patient_pin=str(body.get("patient_pin") or ""),
            doctor_id=str(body.get("doctor_id") or ""),
            search_query=str(body.get("search") or body.get("q") or ""),
        )
        if fmt == "csv":
            payload = hc_report_exporter.build_visits_delimited_bytes(report, delimiter=",")
            filename = hc_report_exporter.make_export_filename(report, "csv")
        elif fmt == "tsv":
            payload = hc_report_exporter.build_visits_delimited_bytes(report, delimiter="\t")
            filename = hc_report_exporter.make_export_filename(report, "tsv")
        else:
            payload = hc_report_exporter.build_visits_xlsx_bytes(report)
            filename = hc_report_exporter.make_export_filename(report, "xlsx")

        saved_path = hc_report_exporter.save_export_to_user_downloads(filename, payload)
        if os.name == "nt":
            if body.get("open_file"):
                try:
                    os.startfile(saved_path)
                except Exception:
                    pass
            elif body.get("reveal"):
                try:
                    subprocess.Popen(["explorer.exe", f"/select,{saved_path}"])
                except Exception:
                    pass

        return JSONResponse(
            {
                "status": "success",
                "filename": os.path.basename(saved_path),
                "saved_path": saved_path,
                "total_visits": report["kpis"]["total_visits"],
            }
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def sop_export_endpoint(request: Request) -> Response:
    """Exports the active SOP Process Chart & Analysis in .xlsx or UTF-8 BOM .csv format."""
    try:
        fmt = (request.query_params.get("format") or "xlsx").strip().lower()
        proc_data: dict[str, Any] = {}
        if request.method == "POST":
            try:
                body = await request.json()
                if isinstance(body, dict) and isinstance(body.get("process"), dict):
                    proc_data = body["process"]
            except Exception:
                pass
        if not proc_data and os.path.exists(SAMPLE_FILE):
            with open(SAMPLE_FILE, "r", encoding="utf-8") as fh:
                proc_data = json.load(fh)
        analysis = run_full_analysis(proc_data) if proc_data else {}
        gov = db.get_sop_approval(str(proc_data.get("selected_pathway") or "routine_visit"))
        raw_title = re.sub(r"[^A-Za-z0-9_-]+", "_", str(proc_data.get("procedure_name") or "Alexandria_Home_Care_SOP")).strip("_")
        if fmt == "csv":
            content = hc_report_exporter.build_sop_csv_bytes(proc_data)
            media = "text/csv; charset=utf-8"
            fname = f"{raw_title}.csv"
        else:
            content = hc_report_exporter.build_sop_xlsx_bytes(proc_data, analysis, gov)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            fname = f"{raw_title}_Audit_Report.xlsx"
        try:
            conn = db.get_connection()
            with conn:
                db.log_audit_event(conn, "export", filename, f"export_{fmt}", note=f"Exported {fmt} ({len(report.get('visits', []))} visits)")
            conn.close()
        except Exception:
            pass

        return Response(
            content=content,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"},
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


# ==============================================================================
# DATA QUALITY & MISSING DATA API ENDPOINTS
# ==============================================================================

async def data_quality_audit_endpoint(request: Request) -> JSONResponse:
    """Returns comprehensive SGH data quality audit metrics and categorized issues."""
    try:
        res = db.audit_data_quality()
        return JSONResponse({"status": "success", "audit": res})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)


async def data_quality_check_candidate_endpoint(request: Request) -> JSONResponse:
    """Checks whether a proposed visit is a duplicate before logging."""
    try:
        body = await request.json()
        pin = str(body.get("patient_pin") or "").strip()
        vd = str(body.get("visit_date") or "").strip()
        sc = str(body.get("service_code") or "").strip()
        ex_id = body.get("exclude_id")
        matches = db.check_duplicate_visit_candidate(pin, vd, sc, exclude_id=ex_id)
        return JSONResponse({
            "status": "success",
            "is_duplicate": len(matches) > 0,
            "count": len(matches),
            "matches": matches,
        })
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def data_quality_delete_duplicate_endpoint(request: Request) -> JSONResponse:
    """Deletes a duplicate visit record by ID."""
    try:
        body = await request.json()
        visit_id = body.get("visit_id")
        if not visit_id:
            return JSONResponse({"status": "error", "message": "Missing visit_id"}, status_code=400)
        db.delete_physio_visit(int(visit_id), service_type="all")
        audit = db.audit_data_quality()
        return JSONResponse({"status": "success", "deleted_id": visit_id, "audit": audit})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def data_quality_quick_update_endpoint(request: Request) -> JSONResponse:
    """Updates a single field on a visit or patient."""
    try:
        body = await request.json()
        entity = str(body.get("entity") or "").strip()
        entity_id = body.get("entity_id")
        field = str(body.get("field") or "").strip()
        value = body.get("value")
        if not entity or not entity_id or not field:
            return JSONResponse({"status": "error", "message": "Missing entity, entity_id, or field"}, status_code=400)
        res = db.quick_update_record(entity, entity_id, field, value)
        audit = db.audit_data_quality()
        return JSONResponse({"status": "success", "result": res, "audit": audit})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def data_quality_bulk_action_endpoint(request: Request) -> JSONResponse:
    """Applies a bulk update (e.g. receipt_number, doctor_id) or bulk duplicate deletion."""
    try:
        body = await request.json()
        action = str(body.get("action") or "").strip().lower()
        entity_ids = body.get("entity_ids") or []
        if not isinstance(entity_ids, list) or not entity_ids:
            return JSONResponse({"status": "error", "message": "No records selected"}, status_code=400)

        try:
            db.backup_database(reason=f"pre_bulk_{action}")
        except Exception:
            pass

        affected_count = 0
        if action == "delete_duplicate":
            for vid in entity_ids:
                db.delete_physio_visit(int(vid), service_type="all")
                affected_count += 1
        elif action == "quick_update":
            entity = str(body.get("entity") or "visit").strip()
            field = str(body.get("field") or "").strip()
            value = body.get("value")
            if not field:
                return JSONResponse({"status": "error", "message": "Missing field for bulk update"}, status_code=400)
            for eid in entity_ids:
                db.quick_update_record(entity, eid, field, value)
                affected_count += 1
        else:
            return JSONResponse({"status": "error", "message": f"Unsupported bulk action: {action}"}, status_code=400)

        audit = db.audit_data_quality()
        return JSONResponse({"status": "success", "affected_count": affected_count, "audit": audit})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def data_quality_auto_clean_endpoint(request: Request) -> JSONResponse:
    """Applies safe automatic inferences and fixes to SQLite records."""
    try:
        clean_res = db.auto_fix_data_quality()
        audit = db.audit_data_quality()
        return JSONResponse({"status": "success", "clean_result": clean_res, "audit": audit})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)


async def data_quality_export_endpoint(request: Request) -> Response:
    """Generates official SGH Data Quality Audit report in .xlsx or .csv format."""
    try:
        fmt = (request.query_params.get("format") or "xlsx").strip().lower()
        audit = db.audit_data_quality()
        date_str = time.strftime("%Y-%m-%d")
        if fmt == "csv":
            content = hc_report_exporter.build_data_quality_csv_bytes(audit)
            media = "text/csv; charset=utf-8"
            fname = f"SGH_Data_Quality_Audit_{date_str}.csv"
        else:
            content = hc_report_exporter.build_data_quality_xlsx_bytes(audit)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            fname = f"SGH_Data_Quality_Audit_{date_str}.xlsx"
        try:
            conn = db.get_connection()
            with conn:
                db.log_audit_event(conn, "export", filename, f"export_{fmt}", note=f"Exported {fmt} ({len(report.get('visits', []))} visits)")
            conn.close()
        except Exception:
            pass

        return Response(
            content=content,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"},
        )
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)


async def data_quality_open_excel_endpoint(request: Request) -> JSONResponse:
    """Exports data quality workbook to Downloads and launches Microsoft Excel directly."""
    try:
        audit = db.audit_data_quality()
        date_str = time.strftime("%Y-%m-%d")
        payload = hc_report_exporter.build_data_quality_xlsx_bytes(audit)
        filename = f"SGH_Data_Quality_Audit_{date_str}.xlsx"
        saved_path = hc_report_exporter.save_export_to_user_downloads(filename, payload)
        if os.name == "nt":
            try:
                os.startfile(saved_path)
            except Exception:
                pass
        return JSONResponse({
            "status": "success",
            "filename": os.path.basename(saved_path),
            "saved_path": saved_path,
            "total_issues": audit["summary"]["total_issues"],
        })
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)


async def multi_agent_run_endpoint(request: Request) -> JSONResponse:
    """Runs collaborative optimization between Agent A (Inspector) and Agent B (Optimizer)."""
    try:
        body = await request.json()
    except Exception:
        body = {}

    process_data = body.get("process")
    if not process_data or not isinstance(process_data, dict):
        if os.path.exists(SAMPLE_FILE):
            with open(SAMPLE_FILE, "r", encoding="utf-8") as fh:
                process_data = json.load(fh)
        else:
            process_data = {}

    try:
        state = run_deterministic_two_agent_pipeline(process_data)
        return JSONResponse({
            "status": "success",
            "diagnostics": state.diagnostics.to_dict(),
            "proposal": state.proposal.to_dict(),
            "verdict": state.verdict.to_dict(),
            "turns": state.turn_log,
        })
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)


async def multi_agent_stream_endpoint(request: Request) -> StreamingResponse:
    """Streams turn-by-turn multi-agent collaboration via SSE."""
    try:
        body = await request.json()
    except Exception:
        body = {}

    process_data = body.get("process")
    if not process_data or not isinstance(process_data, dict):
        if os.path.exists(SAMPLE_FILE):
            with open(SAMPLE_FILE, "r", encoding="utf-8") as fh:
                process_data = json.load(fh)
        else:
            process_data = {}

    async def event_generator():
        try:
            state = run_deterministic_two_agent_pipeline(process_data)
            for idx, turn in enumerate(state.turn_log):
                yield f"data: {json.dumps({'type': 'turn', 'turn_index': idx + 1, 'sender': turn['sender'], 'recipient': turn['recipient'], 'message': turn['message']})}\n\n"
                await asyncio.sleep(0.35)

            yield f"data: {json.dumps({'type': 'complete', 'status': 'success', 'diagnostics': state.diagnostics.to_dict(), 'proposal': state.proposal.to_dict(), 'verdict': state.verdict.to_dict(), 'turns': state.turn_log})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------- REQUEST WORKFLOW & UNIVERSAL ENTITY ENDPOINTS ----------------

async def requests_list_endpoint(request: Request) -> JSONResponse:
    """Lists requests with optional status, service_type, is_legacy, and search filters."""
    qp = request.query_params
    status = qp.get("status")
    service_type = qp.get("service_type")
    is_legacy = qp.get("is_legacy")
    is_leg_val = int(is_legacy) if is_legacy is not None and str(is_legacy).strip() != "" else None
    search = qp.get("search")
    limit = int(qp.get("limit") or 1000)
    data = db.list_requests(status=status, service_type=service_type, is_legacy=is_leg_val, search=search, limit=limit)
    return JSONResponse({"status": "success", "requests": data, "count": len(data)})


async def requests_create_endpoint(request: Request) -> JSONResponse:
    """Creates a new home care request with interactive pre-list pricing."""
    try:
        body = await request.json()
        req = db.create_request(body)
        return JSONResponse({"status": "success", "request": req})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def requests_get_endpoint(request: Request) -> JSONResponse:
    """Fetches a single request with items, timeline history, patient, and staff."""
    req_id = request.path_params.get("id", "")
    req = db.get_request(req_id)
    if not req:
        return JSONResponse({"status": "error", "message": f"Request '{req_id}' not found"}, status_code=404)
    return JSONResponse({"status": "success", "request": req})


async def requests_update_endpoint(request: Request) -> JSONResponse:
    """Updates editable fields on a single request and syncs linked visit."""
    req_id = request.path_params.get("id", "")
    try:
        body = await request.json()
        res = db.update_request(req_id, body or {})
        if not res.get("success"):
            return JSONResponse({"status": "error", "message": res.get("error", "Update failed")}, status_code=404)
        return JSONResponse({"status": "success", "request": res.get("request")})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def requests_transition_endpoint(request: Request) -> JSONResponse:
    """Transitions a request to arranging, done, not_done, or reopen."""
    req_id = request.path_params.get("id", "")
    try:
        body = await request.json()
        to_status = body.get("to_status", "")
        updated = db.transition_request_status(req_id, to_status, body)
        return JSONResponse({"status": "success", "request": updated})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def requests_confirm_legacy_endpoint(request: Request) -> JSONResponse:
    """One-click confirmation for all legacy requests that already have complete data."""
    try:
        res = db.confirm_all_complete_legacy_requests()
        return JSONResponse(res)
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=500)


async def requests_not_done_reasons_endpoint(request: Request) -> JSONResponse:
    """Gets or adds categorized reasons for Not-Done visits."""
    if request.method == "POST":
        try:
            body = await request.json()
            r = db.add_not_done_reason(body.get("category", "Administrative"), body.get("reason_text", ""))
            return JSONResponse({"status": "success", "reason": r})
        except Exception as exc:
            return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)
    reasons = db.get_not_done_reasons()
    return JSONResponse({"status": "success", "reasons": reasons})


async def requests_prelist_endpoint(request: Request) -> JSONResponse:
    """Returns curated starred services, full catalog services, and bundles for request pre-listing."""
    st = request.query_params.get("service_type", "")
    res = db.get_service_prelist(st)
    return JSONResponse({"status": "success", **res})


async def requests_save_starred_endpoint(request: Request) -> JSONResponse:
    """Saves starred pre-list services for a service type."""
    try:
        body = await request.json()
        st = body.get("service_type", "physio")
        codes = body.get("service_codes", [])
        db.save_service_prelist_starred(st, codes)
        return JSONResponse({"status": "success", "message": "Starred pre-list services updated"})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def requests_save_bundle_endpoint(request: Request) -> JSONResponse:
    """Saves a bundled package of services."""
    try:
        body = await request.json()
        st = body.get("service_type", "physio")
        bname = body.get("bundle_name", "")
        items = body.get("items", [])
        db.save_service_bundle(st, bname, items)
        return JSONResponse({"status": "success", "message": f"Bundle '{bname}' saved"})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def requests_delete_bundle_endpoint(request: Request) -> JSONResponse:
    """Deletes a bundle by name."""
    try:
        body = await request.json()
        st = body.get("service_type", "physio")
        bname = body.get("bundle_name", "")
        db.delete_service_bundle(st, bname)
        return JSONResponse({"status": "success", "message": f"Bundle '{bname}' deleted"})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def requests_analytics_endpoint(request: Request) -> JSONResponse:
    """Returns request funnel, conversion rate, not-done Pareto, turnaround times, and revenue."""
    qp = request.query_params
    res = db.get_request_analytics(
        date_from=qp.get("date_from", ""),
        date_to=qp.get("date_to", ""),
        service_type=qp.get("service_type", "")
    )
    return JSONResponse({"status": "success", **res})


async def requests_delete_endpoint(request: Request) -> JSONResponse:
    """Permanently deletes a request and optionally its associated legacy or created visit."""
    req_id = request.path_params.get("id", "")
    try:
        body = await request.json()
    except Exception:
        body = {}
    del_visit = body.get("delete_linked_visit", True) if isinstance(body, dict) else True
    res = db.delete_request(req_id, delete_linked_visit=del_visit)
    if not res.get("success"):
        return JSONResponse({"status": "error", "message": res.get("error", "Failed to delete request")}, status_code=404)
    return JSONResponse({"status": "success", **res})


async def requests_batch_update_endpoint(request: Request) -> JSONResponse:
    """Applies batch updates or deletion across multiple requests."""
    try:
        body = await request.json()
        ids = body.get("request_ids", [])
        updates = body.get("updates", {})
        res = db.batch_update_requests(ids, updates)
        return JSONResponse({"status": "success", **res})
    except Exception as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, status_code=400)


async def entity_detail_endpoint(request: Request) -> JSONResponse:
    """Universal slide-over detail resolver for Patient, Staff, Service, Receipt, Request, or Visit."""
    etype = request.path_params.get("type", "")
    eid = request.path_params.get("id", "")
    res = db.resolve_entity_detail(etype, eid)
    if not res.get("found"):
        return JSONResponse({"status": "error", "message": f"{etype.capitalize()} '{eid}' not found"}, status_code=404)
    return JSONResponse({"status": "success", "data": res})


os.makedirs(STATIC_DIR, exist_ok=True)

class SecurityAndSessionMiddleware(BaseHTTPMiddleware):
    EXEMPT_API_PATHS = {
        "/api/health", "/api/auth/login", "/api/auth/session",
        "/api/auth/setup-status", "/api/auth/setup",
    }

    @staticmethod
    def _apply_security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        # Always revalidate UI assets (ETag/Last-Modified keep this cheap) so an
        # updated build never runs against stale cached JavaScript.
        response.headers.setdefault("Cache-Control", "no-cache")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; connect-src 'self'; font-src 'self' data:;",
        )
        return response

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        actor_username = "anonymous"
        actor_role = "none"

        if path.startswith("/api/") and path not in self.EXEMPT_API_PATHS:
            # Header only: a token in the query string would leak via logs and history.
            token = request.headers.get("X-SGH-Session-Token", "")
            session = security_auth.resolve_session(token)
            if not session and not security_auth.LOGIN_REQUIRED:
                session = dict(security_auth.LOCAL_SESSION)
            if not session:
                return self._apply_security_headers(JSONResponse(
                    {"status": "error", "message": "Missing or invalid session token"},
                    status_code=401,
                ))
            actor_username = session["username"]
            actor_role = session["role"]
            if session.get("must_change_password") and path not in security_auth.PASSWORD_CHANGE_ALLOWED_PATHS:
                return self._apply_security_headers(JSONResponse(
                    {"status": "error", "message": "Password change required", "must_change_password": True},
                    status_code=403,
                ))
            if not security_auth.is_authorized(actor_role, request.method, path):
                return self._apply_security_headers(JSONResponse(
                    {"status": "error", "message": f"Role '{actor_role}' is not permitted for this action"},
                    status_code=403,
                ))

        tok_ctx = security_auth.CURRENT_ACTOR.set(actor_username)
        role_ctx = security_auth.CURRENT_ROLE.set(actor_role)
        try:
            response = await call_next(request)
        finally:
            security_auth.CURRENT_ROLE.reset(role_ctx)
            security_auth.CURRENT_ACTOR.reset(tok_ctx)
        if path.startswith("/api/") and request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
            security_auth.log_http_mutation(actor_username, actor_role, request.method, path, response.status_code)

        return self._apply_security_headers(response)


app = Starlette(
    middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=["http://127.0.0.1", "http://localhost"],
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "X-SGH-Session-Token"],
        ),
        Middleware(SecurityAndSessionMiddleware),
        Middleware(GZipMiddleware, minimum_size=1000),
    ],
    routes=[
        Route("/", index_page),
        Route("/api/health", health_endpoint, methods=["GET"]),
        Route("/api/auth/login", auth_login_endpoint, methods=["POST"]),
        Route("/api/auth/logout", auth_logout_endpoint, methods=["POST"]),
        Route("/api/auth/session", auth_session_endpoint, methods=["GET"]),
        Route("/api/auth/setup-status", auth_setup_status_endpoint, methods=["GET"]),
        Route("/api/auth/setup", auth_setup_endpoint, methods=["POST"]),
        Route("/api/auth/change-password", auth_change_password_endpoint, methods=["POST"]),
        Route("/api/audit-log", audit_log_endpoint, methods=["GET"]),
        Route("/api/audit-log/export", audit_log_export_endpoint, methods=["GET"]),
        Route("/api/receipts/cleanup-list", receipts_cleanup_list_endpoint, methods=["GET"]),
        Route("/api/receipts/cleanup-fix", receipts_cleanup_fix_endpoint, methods=["POST"]),
        Route("/api/reports/summary", reports_summary_endpoint, methods=["GET"]),
        Route("/api/notifications/summary", notifications_summary_endpoint, methods=["GET"]),
        Route("/api/workload/staff", staff_workload_endpoint, methods=["GET"]),
        Route("/api/multi-agent/run", multi_agent_run_endpoint, methods=["POST"]),
        Route("/api/multi-agent/stream", multi_agent_stream_endpoint, methods=["POST"]),
        Route("/api/visits/data", physio_get_data_endpoint, methods=["GET"]),
        Route("/api/visits/add", physio_add_visit_endpoint, methods=["POST"]),
        Route("/api/visits/edit", physio_edit_visit_endpoint, methods=["POST"]),
        Route("/api/visits/delete", physio_delete_visit_endpoint, methods=["POST"]),
        Route("/api/visits/target", physio_set_target_endpoint, methods=["POST"]),
        Route("/api/visits/add-patient", physio_add_patient_endpoint, methods=["POST"]),
        Route("/api/visits/update-patient", physio_update_patient_endpoint, methods=["POST"]),
        Route("/api/patients/log", patients_data_log_endpoint, methods=["GET"]),
        Route("/api/patients/merge", patients_merge_endpoint, methods=["POST"]),
        Route("/api/visits/add-staff", physio_add_doctor_endpoint, methods=["POST"]),
        Route("/api/visits/reset", physio_reset_endpoint, methods=["POST"]),
        Route("/api/visits/audit", physio_audit_endpoint, methods=["GET"]),
        Route("/api/visits/validate-excel", physio_validate_excel_endpoint, methods=["POST"]),
        Route("/api/visits/report-preview", visits_report_preview_endpoint, methods=["GET"]),
        Route("/api/visits/export", visits_export_endpoint, methods=["GET"]),
        Route("/api/visits/export-local", visits_export_local_endpoint, methods=["POST"]),
        Route("/api/visits/duplicate-receipt-check", duplicate_receipt_check_endpoint, methods=["GET"]),
        Route("/api/visits/settle-balance", settle_balance_endpoint, methods=["POST"]),
        Route("/api/db/backup", db_backup_endpoint, methods=["GET", "POST"]),
        Route("/api/db/backups", db_backups_list_endpoint, methods=["GET"]),
        Route("/api/db/restore", db_restore_endpoint, methods=["POST"]),
        Route("/api/patient/statement", patient_statement_endpoint, methods=["GET"]),
        Route("/api/sop/export", sop_export_endpoint, methods=["GET", "POST"]),
        Route("/api/data-quality/audit", data_quality_audit_endpoint, methods=["GET"]),
        Route("/api/data-quality/check-candidate", data_quality_check_candidate_endpoint, methods=["POST"]),
        Route("/api/data-quality/delete-duplicate", data_quality_delete_duplicate_endpoint, methods=["POST"]),
        Route("/api/data-quality/quick-update", data_quality_quick_update_endpoint, methods=["POST"]),
        Route("/api/data-quality/bulk-action", data_quality_bulk_action_endpoint, methods=["POST"]),
        Route("/api/data-quality/auto-clean", data_quality_auto_clean_endpoint, methods=["POST"]),
        Route("/api/data-quality/export", data_quality_export_endpoint, methods=["GET"]),
        Route("/api/data-quality/open-excel", data_quality_open_excel_endpoint, methods=["POST"]),
        Route("/api/process", get_process, methods=["GET"]),
        Route("/api/procedure-catalog", get_procedure_catalog, methods=["GET"]),
        Route("/api/analyze", analyze_process, methods=["POST"]),
        Route("/api/parse-chart", parse_chart_endpoint, methods=["POST"]),
        Route("/api/upload-chart", upload_chart_endpoint, methods=["POST"]),
        Route("/api/template.xlsx", download_xlsx_template, methods=["GET"]),
        Route("/api/save", save_process, methods=["POST"]),
        Route("/api/chat", chat_with_agent, methods=["POST"]),
        Route("/api/chat/stream", chat_with_agent_stream, methods=["POST"]),
        Route("/api/ai/status", ai_status_endpoint, methods=["GET"]),
        Route("/api/ai/generate-steps", ai_generate_steps_endpoint, methods=["POST"]),
        Route("/api/ai/analyze-step", ai_analyze_step_endpoint, methods=["POST"]),
        Route("/api/ai/auto-enrich-steps", ai_auto_enrich_steps_endpoint, methods=["POST"]),
        Route("/api/ai/audit-process", ai_audit_process_endpoint, methods=["POST"]),
        Route("/api/ai/smart-optimize", ai_smart_optimize_endpoint, methods=["POST"]),
        Route("/api/db/status", db_status_endpoint, methods=["GET"]),
        Route("/api/db/versions", db_list_versions_endpoint, methods=["GET"]),
        Route("/api/db/save-version", db_save_version_endpoint, methods=["POST"]),
        Route("/api/db/clear-versions", db_clear_versions_endpoint, methods=["POST"]),
        Route("/api/db/approval", db_get_approval_endpoint, methods=["GET"]),
        Route("/api/db/approval", db_set_approval_endpoint, methods=["POST"]),
        Route("/api/route-directions", route_directions_endpoint, methods=["GET"]),
        Route("/api/db/search-policies", db_search_policies_endpoint, methods=["POST"]),
        Route("/api/db/search-steps", db_search_steps_endpoint, methods=["POST"]),
        Route("/api/db/find-duplicates", db_find_duplicates_endpoint, methods=["POST"]),
        # Request Workflow Routes
        Route("/api/requests", requests_list_endpoint, methods=["GET"]),
        Route("/api/requests", requests_create_endpoint, methods=["POST"]),
        Route("/api/requests/batch-update", requests_batch_update_endpoint, methods=["POST"]),
        Route("/api/requests/confirm-complete-legacy", requests_confirm_legacy_endpoint, methods=["POST"]),
        Route("/api/requests/not-done-reasons", requests_not_done_reasons_endpoint, methods=["GET", "POST"]),
        Route("/api/requests/prelist", requests_prelist_endpoint, methods=["GET"]),
        Route("/api/requests/prelist/starred", requests_save_starred_endpoint, methods=["POST"]),
        Route("/api/requests/prelist/bundle", requests_save_bundle_endpoint, methods=["POST"]),
        Route("/api/requests/prelist/bundle", requests_delete_bundle_endpoint, methods=["DELETE"]),
        Route("/api/requests/analytics", requests_analytics_endpoint, methods=["GET"]),
        Route("/api/requests/{id}", requests_get_endpoint, methods=["GET"]),
        Route("/api/requests/{id}", requests_update_endpoint, methods=["PUT"]),
        Route("/api/requests/{id}/update", requests_update_endpoint, methods=["POST"]),
        Route("/api/requests/{id}", requests_delete_endpoint, methods=["DELETE"]),
        Route("/api/requests/{id}/delete", requests_delete_endpoint, methods=["POST"]),
        Route("/api/requests/{id}/transition", requests_transition_endpoint, methods=["POST"]),
        Route("/api/entity/{type}/{id}", entity_detail_endpoint, methods=["GET"]),
        Mount("/static", StaticFiles(directory=STATIC_DIR), name="static"),
    ]
)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    url = f"http://localhost:{port}"
    print("=" * 72)
    print(f" Home Care Portal — Saudi German Hospital running at: {url}")
    print(" Press Ctrl+C to stop the server.")
    print("=" * 72)
    Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
