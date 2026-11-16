"""High-Efficiency SGH Home Care Report Exporter (Matching Official 'HC 1-10 to 15-10.xlsx' Schema).

Pure Python standard-library exporter (zero external dependencies) supporting:
- Official SGH Alexandria Home Care Excel Workbook (.xlsx):
    * Sheet 1 (e.g. '1-10 To 15-10'): Exact 11-column Hospital TableStyleMedium9 layout:
      [PIN | Patient Name | Receipt Number | Date | Service Code | Service Name | Amount | ID | Performer | Position | Status]
      with real Excel serial dates (numFmtId=14), SGH 'EG01.00...' PIN formatting, autoFilter, and striped Excel Table.
    * Sheet 2 ('Executive Summary'): KPIs, Total Billed Amount (EGP), Adherence %, Monthly & Service Code Breakdown.
    * Sheet 3 ('Patient Progress'): Individual Target Goals, Completion %, Billed EGP, Schedule Adherence.
    * Sheet 4 ('Clinician Caseload'): Performer ID, Position, Supervised Visits, Unique Patients, Compliance %.
- Excel-compatible UTF-8-with-BOM CSV (.csv) and TSV (.tsv) streams
- SOP Process Engineering 2-sheet Excel (.xlsx) & UTF-8 BOM CSV (.csv) exports
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
import re
import time
import zipfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import db
from sgh_master_catalog import resolve_2026_service

UTF8_BOM = b"\xef\xbb\xbf"
EXCEL_EPOCH = dt.date(1899, 12, 30)

MONTH_NAMES = {
    "01": "January",
    "02": "February",
    "03": "March",
    "04": "April",
    "05": "May",
    "06": "June",
    "07": "July",
    "08": "August",
    "09": "September",
    "10": "October",
    "11": "November",
    "12": "December",
}

# OpenXML Style Indices (matches _build_styles_xml below):
STYLE_DEFAULT = 0          # White body cell, left-aligned
STYLE_HEADER = 1           # TableStyleMedium9 Blue (#4472C4) header, bold white, centered
STYLE_BANNER = 2           # Banner title (#0C4A6E bold 13.5pt on #EBF6FC)
STYLE_SECTION = 3          # Section / KPI label (bold on #F1F5F9)
STYLE_GOOD = 4             # Compliant / On-Time (#15803D bold on #ECFDF5, centered)
STYLE_ALERT = 5            # Delayed / Alert (#B91C1C bold on #FEF2F2, centered)
STYLE_INFO = 6             # Info / Early (#0369A1 bold on #F0F9FF, centered)
STYLE_CENTER = 7           # White body cell, centered
STYLE_METRIC = 8           # Bold right-aligned numeric/metric cell
STYLE_DATE_WHITE = 9       # Real Excel Date (numFmtId=14), centered, white fill
STYLE_DATE_STRIPE = 10     # Real Excel Date (numFmtId=14), centered, stripe fill (#E9EDF4)
STYLE_STRIPE_LEFT = 11     # Striped body cell (#E9EDF4), left-aligned
STYLE_STRIPE_CENTER = 12   # Striped body cell (#E9EDF4), centered
STYLE_AMT_WHITE = 13       # Currency/Integer (#,##0), centered, white fill
STYLE_AMT_STRIPE = 14      # Currency/Integer (#,##0), centered, stripe fill (#E9EDF4)


def _clean_xml_text(value: Any) -> str:
    """Strips illegal XML 1.0 control characters and escapes entities."""
    if value is None:
        return ""
    s = str(value)
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    return xml_escape(s)


def _col_letter(col_idx_1based: int) -> str:
    """Converts 1-based column index to Excel column letters (1 -> A, 27 -> AA)."""
    result = []
    n = col_idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result.append(chr(65 + rem))
    return "".join(reversed(result))


def _sanitize_sheet_name(name: str, fallback: str = "HC Report") -> str:
    cleaned = re.sub(r"[\[\]\:\*\?\/\\]", "-", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return (cleaned or fallback)[:31]


def _parse_iso_date(d_str: str) -> dt.date | None:
    if not d_str or len(d_str) < 10:
        return None
    try:
        return dt.date.fromisoformat(d_str[:10])
    except ValueError:
        return None


def _iso_to_excel_serial(d_str: str) -> int | None:
    d_obj = _parse_iso_date(d_str)
    if d_obj is None:
        return None
    return (d_obj - EXCEL_EPOCH).days


def format_hospital_pin(pin: str) -> str:
    """Formats numeric SGH PINs into official 'EG01.0030050808' HIS format matching 'HC 1-10 to 15-10.xlsx'."""
    p = str(pin or "").strip()
    if not p:
        return ""
    if p.upper().startswith("EG"):
        return p
    if p.isdigit():
        return f"EG01.{p.zfill(10)}"
    return p


def _format_hc_period_tag(d_from: str, d_to: str) -> tuple[str, str]:
    """Builds ('1-10 To 15-10', 'HC 1-10 to 15-10') style sheet & file tags from ISO dates."""
    dt1 = _parse_iso_date(d_from)
    dt2 = _parse_iso_date(d_to)
    if dt1 and dt2:
        if dt1 == dt2:
            tag = f"{dt1.day}-{dt1.month}-{dt1.year}"
            return f"HC {tag}", f"HC {tag}"
        if dt1.year == dt2.year:
            sheet_tag = f"{dt1.day}-{dt1.month} To {dt2.day}-{dt2.month}"
            file_tag = f"HC {dt1.day}-{dt1.month} to {dt2.day}-{dt2.month}"
            return sheet_tag, file_tag
        sheet_tag = f"{dt1.day}-{dt1.month}-{str(dt1.year)[-2:]} To {dt2.day}-{dt2.month}-{str(dt2.year)[-2:]}"
        file_tag = f"HC {dt1.day}-{dt1.month}-{dt1.year} to {dt2.day}-{dt2.month}-{dt2.year}"
        return sheet_tag, file_tag
    return "HC Visits Report", f"HC Report {time.strftime('%d-%m-%Y')}"


def _format_month_label(ym: str) -> str:
    parts = ym.split("-")
    if len(parts) == 2 and parts[1] in MONTH_NAMES:
        return f"{MONTH_NAMES[parts[1]]} {parts[0]}"
    return ym


def compute_enriched_visits_report(
    service_type: str = "physio",
    date_from: str = "",
    date_to: str = "",
    patient_pin: str = "",
    doctor_id: str = "",
    search_query: str = "",
) -> dict[str, Any]:
    """Loads SQLite clinical visits, computes longitudinal session # & adherence, and aggregates SGH HC report metrics."""
    svc_key = (service_type or "physio").strip().lower()
    if svc_key not in db.HOMECARE_SERVICES and svc_key != "all":
        svc_key = "physio"

    d_from = (date_from or "").strip()[:10]
    d_to = (date_to or "").strip()[:10]
    if d_from and d_to and d_from > d_to:
        d_from, d_to = d_to, d_from

    p_filter = (patient_pin or "").strip()
    # Normalize if caller passed EG01.00...
    m_pin = re.match(r"^EG\d+\.0*(\d+)$", p_filter, re.I)
    if m_pin:
        p_filter = m_pin.group(1)

    doc_filter = (doctor_id or "").strip()
    q_filter = (search_query or "").strip().lower()

    payload = db.get_physio_data(service_type=svc_key)
    patients_list = payload.get("patients", [])
    doctors_list = payload.get("doctors", [])
    raw_visits = payload.get("visits", [])
    default_target = int(payload.get("default_target") or 10)
    patient_targets: dict[str, int] = {
        str(k): int(v) for k, v in (payload.get("patient_targets") or {}).items()
    }

    p_map: dict[str, str] = {str(p["pin"]): str(p["name"]) for p in patients_list}
    d_map: dict[str, dict[str, str]] = {
        str(d["id"]): {
            "name": str(d["name"]),
            "role": str(d.get("role_title") or "Clinician"),
            "service_type": str(d.get("service_type") or svc_key),
        }
        for d in doctors_list
    }
    if raw_visits:
        missing_docs = {str(v["doctor_id"]) for v in raw_visits if str(v["doctor_id"]) not in d_map}
        if missing_docs:
            conn = db.get_connection()
            placeholders = ",".join("?" for _ in missing_docs)
            rows = conn.execute(
                f"SELECT id, name, role_title, service_type FROM clinical_staff WHERE id IN ({placeholders})",
                tuple(missing_docs),
            ).fetchall()
            conn.close()
            for r in rows:
                d_map[str(r["id"])] = {
                    "name": str(r["name"]),
                    "role": str(r["role_title"] or "Clinician"),
                    "service_type": str(r["service_type"] or svc_key),
                }

    svc_labels = {
        k: str(v.get("short_name") or v.get("name") or k.title())
        for k, v in db.HOMECARE_SERVICES.items()
    }
    default_code_by_svc = getattr(db, "DEFAULT_SGH_CODE_BY_SERVICE", {})

    active_svc_info = (
        {
            "id": "all",
            "name": "All Home Care Services Combined",
            "short_name": "All Services",
            "doctor_label": "Performer",
            "doctor_plural": "Performers",
        }
        if svc_key == "all"
        else db.HOMECARE_SERVICES.get(svc_key, db.HOMECARE_SERVICES["physio"])
    )

    sorted_visits = sorted(
        raw_visits,
        key=lambda v: (str(v.get("visit_date") or ""), int(v.get("id") or 0)),
    )

    pat_history: dict[str, list[dict[str, Any]]] = {}
    all_enriched: list[dict[str, Any]] = []

    for v in sorted_visits:
        pin = str(v.get("patient_pin") or "")
        hosp_pin = format_hospital_pin(pin)
        v_svc = str(v.get("service_type") or (svc_key if svc_key != "all" else "physio"))
        hist_key = f"{pin}::{v_svc}"
        prev_list = pat_history.setdefault(hist_key, [])
        session_num = len(prev_list) + 1

        status = "First Session"
        diff_days = 0
        v_date_str = str(v.get("visit_date") or "")
        next_date_str = str(v.get("next_visit_date") or "")

        if prev_list:
            prev_rec = prev_list[-1]
            cur_pkg_id = str(v.get("package_id") or "").strip()
            prev_pkg_id = str(prev_rec.get("package_id") or "").strip()
            is_new_pkg_start = (bool(cur_pkg_id) and cur_pkg_id != prev_pkg_id) or (
                bool(cur_pkg_id) and int(v.get("package_seq") or 0) == 1
            )
            prev_next_str = str(prev_rec.get("next_visit_date") or "")
            cur_dt = _parse_iso_date(v_date_str)
            exp_dt = _parse_iso_date(prev_next_str)
            if not is_new_pkg_start and cur_dt and exp_dt:
                diff_days = (cur_dt - exp_dt).days
                s_name_l = str(v.get("service_name") or "").lower()
                is_daily = bool(v.get("is_package") or "8 hour" in s_name_l or "12 hour" in s_name_l or "8h" in s_name_l or "12h" in s_name_l)
                if diff_days == 0:
                    status = "On Time"
                elif diff_days == 1 and is_daily and prev_next_str == str(prev_rec.get("visit_date") or ""):
                    status = "On Time"
                    diff_days = 0
                elif diff_days > 0:
                    status = "Delayed"
                else:
                    status = "Early"

        doc_id_str = str(v.get("doctor_id") or "")
        is_unassigned = doc_id_str.startswith("UNASSIGNED-")
        doc_meta = d_map.get(doc_id_str, {})
        doc_name = "" if is_unassigned else (doc_meta.get("name") or f"Clinician #{doc_id_str}")
        doc_role = "" if is_unassigned else (doc_meta.get("role") or active_svc_info.get("doctor_label", "Clinician"))
        display_doc_name = doc_meta.get("name") or f"Clinician #{doc_id_str}"

        def_code, def_sname = default_code_by_svc.get(v_svc, ("", svc_labels.get(v_svc, "Home Care Visit")))
        raw_notes = str(v.get("notes") or "").strip()
        s_code = str(v.get("service_code") or "").strip() or def_code
        s_name = str(v.get("service_name") or "").strip() or (
            raw_notes.split("•")[0].strip() if raw_notes else def_sname
        )
        amt_val = float(v.get("amount") or 0.0)
        paid_val = float(v.get("amount_paid") if v.get("amount_paid") is not None else amt_val)
        rem_val = max(0.0, round(amt_val - paid_val, 2))
        pay_method = str(v.get("payment_method") or "Cash").strip() or "Cash"
        duty_st = str(v.get("duty_status") or "").strip()
        if not duty_st:
            duty_st = "" if is_unassigned else "On Duty"

        smart_meta = resolve_2026_service(s_code, s_name)
        smart_sname = smart_meta.get("smart_name") or s_name
        inc_visits = int(smart_meta.get("included_visits") or 1)
        is_pkg = bool(smart_meta.get("is_package", False))
        pkg_type = str(smart_meta.get("package_type") or "Single Visit")
        unit_rate = float(smart_meta.get("unit_rate_egp") or amt_val)

        add_staff_list = v.get("additional_staff") or []
        add_names = [str(s.get("name") or "").strip() for s in add_staff_list if str(s.get("name") or "").strip()]
        add_ids = [str(s.get("id") or "").strip() for s in add_staff_list if str(s.get("id") or "").strip()]
        export_performer_str = f"{doc_name} + {' + '.join(add_names)}" if add_names else doc_name
        export_staff_id_str = "" if is_unassigned else (f"{doc_id_str} + {' + '.join(add_ids)}" if add_ids else doc_id_str)

        item = {
            "id": int(v.get("id") or 0),
            "patient_pin": pin,
            "hospital_pin": hosp_pin,
            "patient_name": p_map.get(pin, "Unknown Patient"),
            "receipt_number": str(v.get("receipt_number") or "").strip(),
            "service_code": s_code,
            "service_name": s_name,
            "smart_name": smart_sname,
            "package_id": str(v.get("package_id") or ""),
            "package_seq": int(v.get("package_seq") or 0),
            "package_total_sessions": int(v.get("package_total_sessions") or inc_visits or 1),
            "included_visits": inc_visits,
            "is_package": is_pkg,
            "package_type": pkg_type,
            "unit_rate_egp": unit_rate,
            "amount": int(amt_val) if amt_val.is_integer() else round(amt_val, 2),
            "payment_method": pay_method,
            "amount_paid": int(paid_val) if paid_val.is_integer() else round(paid_val, 2),
            "remaining_amount": int(rem_val) if rem_val.is_integer() else round(rem_val, 2),
            "duty_status": "" if (is_unassigned and duty_st == "Pending Roster") else duty_st,
            "duty_status_display": duty_st or ("Pending Roster" if is_unassigned else "On Duty"),
            "session_num": session_num,
            "visit_date": v_date_str,
            "next_visit_date": next_date_str,
            "doctor_id": doc_id_str,
            "export_staff_id": export_staff_id_str,
            "doctor_name": display_doc_name,
            "additional_staff": add_staff_list,
            "additional_staff_names": ", ".join(add_names),
            "export_performer": export_performer_str,
            "doctor_role": doc_meta.get("role") or "Clinician",
            "export_position": doc_role,
            "status": status,
            "diff_days": diff_days,
            "notes": raw_notes,
            "service_type": v_svc,
            "service_label": svc_labels.get(v_svc, v_svc.title()),
        }
        prev_list.append(item)
        all_enriched.append(item)

    filtered: list[dict[str, Any]] = []
    for v in all_enriched:
        if d_from and v["visit_date"] < d_from:
            continue
        if d_to and v["visit_date"] > d_to:
            continue
        if p_filter and v["patient_pin"] != p_filter:
            continue
        if doc_filter and v["doctor_id"] != doc_filter:
            continue
        if q_filter:
            haystack = (
                f"{v['patient_name']} {v['patient_pin']} {v['hospital_pin']} {v['receipt_number']} "
                f"{v['service_code']} {v['service_name']} {v['doctor_name']} {v['doctor_id']} "
                f"{v['visit_date']} {v['notes']} {v['service_label']}"
            ).lower()
            if q_filter not in haystack:
                continue
        filtered.append(v)

    total = len(filtered)
    on_time = 0
    delayed = 0
    early = 0
    first_cnt = 0
    receipts_cnt = 0
    total_amount_egp = 0.0
    total_paid_egp = 0.0
    total_remaining_egp = 0.0

    pat_agg: dict[str, dict[str, Any]] = {}
    doc_agg: dict[str, dict[str, Any]] = {}
    month_agg: dict[str, dict[str, float]] = {}
    code_agg: dict[str, dict[str, Any]] = {}

    for v in filtered:
        st = v["status"]
        if st == "On Time":
            on_time += 1
        elif st == "Delayed":
            delayed += 1
        elif st == "Early":
            early += 1
        else:
            first_cnt += 1

        if v["receipt_number"]:
            receipts_cnt += 1
        amt_num = float(v["amount"] or 0.0)
        paid_num = float(v.get("amount_paid") if v.get("amount_paid") is not None else amt_num)
        rem_num = max(0.0, round(amt_num - paid_num, 2))
        total_amount_egp += amt_num
        total_paid_egp += paid_num
        total_remaining_egp += rem_num

        ym = v["visit_date"][:7] if len(v["visit_date"]) >= 7 else "Unknown"
        m_entry = month_agg.setdefault(ym, {"visits": 0, "amount": 0.0})
        m_entry["visits"] += 1
        m_entry["amount"] += amt_num

        ckey = v["service_code"] or "UNSPECIFIED"
        c_entry = code_agg.setdefault(
            ckey,
            {
                "code": ckey,
                "service_name": v.get("smart_name") or v["service_name"],
                "package_type": v.get("package_type", "Single Visit"),
                "included_visits": v.get("included_visits", 1),
                "visits": 0,
                "amount": 0.0,
            },
        )
        c_entry["visits"] += 1
        c_entry["amount"] += amt_num

        pin = v["patient_pin"]
        pa = pat_agg.get(pin)
        if pa is None:
            tgt = patient_targets.get(pin, default_target)
            if tgt <= 0:
                tgt = default_target
            pa = {
                "patient_pin": pin,
                "hospital_pin": v["hospital_pin"],
                "patient_name": v["patient_name"],
                "services": set(),
                "completed": 0,
                "target": tgt,
                "amount": 0.0,
                "on_time": 0,
                "delayed": 0,
                "early": 0,
                "first": 0,
                "first_visit_date": v["visit_date"],
                "last_visit_date": v["visit_date"],
                "next_visit_date": v["next_visit_date"],
            }
            pat_agg[pin] = pa
        pa["services"].add(v["service_label"])
        pa["completed"] += 1
        pa["amount"] += amt_num
        if st == "On Time":
            pa["on_time"] += 1
        elif st == "Delayed":
            pa["delayed"] += 1
        elif st == "Early":
            pa["early"] += 1
        else:
            pa["first"] += 1
        if v["visit_date"] < pa["first_visit_date"]:
            pa["first_visit_date"] = v["visit_date"]
        if v["visit_date"] >= pa["last_visit_date"]:
            pa["last_visit_date"] = v["visit_date"]
            pa["next_visit_date"] = v["next_visit_date"]

        performers_to_credit = [
            (v["doctor_id"], v["doctor_name"], v["doctor_role"])
        ] + [
            (str(s.get("id") or "").strip(), str(s.get("name") or "").strip(), str(s.get("position") or "Clinician"))
            for s in (v.get("additional_staff") or [])
            if str(s.get("id") or "").strip() and str(s.get("id") or "").strip() != v["doctor_id"]
        ]
        for did, dname, drole in performers_to_credit:
            da = doc_agg.get(did)
            if da is None:
                da = {
                    "doctor_id": did,
                    "doctor_name": dname,
                    "doctor_role": drole,
                    "visits": 0,
                    "patients": set(),
                    "on_time": 0,
                    "delayed": 0,
                    "early": 0,
                    "first": 0,
                    "first_date": v["visit_date"],
                    "last_date": v["visit_date"],
                }
                doc_agg[did] = da
            da["visits"] += 1
            da["patients"].add(pin)
            if st == "On Time":
                da["on_time"] += 1
            elif st == "Delayed":
                da["delayed"] += 1
            elif st == "Early":
                da["early"] += 1
            else:
                da["first"] += 1
            if v["visit_date"] < da["first_date"]:
                da["first_date"] = v["visit_date"]
            if v["visit_date"] > da["last_date"]:
                da["last_date"] = v["visit_date"]

    follow_ups = total - first_cnt
    adherence_pct = (
        round((on_time / follow_ups) * 100.0, 1)
        if follow_ups > 0
        else (100.0 if total > 0 else 0.0)
    )
    receipt_pct = round((receipts_cnt / total) * 100.0, 1) if total > 0 else 0.0

    patient_rows: list[dict[str, Any]] = []
    for pa in sorted(pat_agg.values(), key=lambda x: (-x["completed"], x["patient_name"])):
        fup = pa["completed"] - pa["first"]
        adh = round((pa["on_time"] / fup) * 100.0, 1) if fup > 0 else 100.0
        comp_pct = min(round((pa["completed"] / max(pa["target"], 1)) * 100.0, 1), 100.0)
        amt_i = int(pa["amount"]) if pa["amount"].is_integer() else round(pa["amount"], 2)
        patient_rows.append(
            {
                "patient_name": pa["patient_name"],
                "patient_pin": pa["patient_pin"],
                "hospital_pin": pa["hospital_pin"],
                "services": ", ".join(sorted(pa["services"])),
                "completed": pa["completed"],
                "target": pa["target"],
                "remaining": max(pa["target"] - pa["completed"], 0),
                "completion_pct": comp_pct,
                "amount": amt_i,
                "on_time": pa["on_time"],
                "delayed": pa["delayed"],
                "early": pa["early"],
                "adherence_pct": adh,
                "first_visit_date": pa["first_visit_date"],
                "last_visit_date": pa["last_visit_date"],
                "next_visit_date": pa["next_visit_date"] or "—",
            }
        )

    clinician_rows: list[dict[str, Any]] = []
    for da in sorted(doc_agg.values(), key=lambda x: (-x["visits"], x["doctor_name"])):
        fup = da["visits"] - da["first"]
        adh = round((da["on_time"] / fup) * 100.0, 1) if fup > 0 else 100.0
        share_pct = round((da["visits"] / total) * 100.0, 1) if total > 0 else 0.0
        clinician_rows.append(
            {
                "doctor_name": da["doctor_name"],
                "doctor_id": da["doctor_id"],
                "doctor_role": da["doctor_role"],
                "visits": da["visits"],
                "unique_patients": len(da["patients"]),
                "share_pct": share_pct,
                "on_time": da["on_time"],
                "delayed": da["delayed"],
                "adherence_pct": adh,
                "first_date": da["first_date"],
                "last_date": da["last_date"],
            }
        )

    monthly_rows = [
        {
            "month_key": ym,
            "month_label": _format_month_label(ym),
            "visits": int(m["visits"]),
            "amount": int(m["amount"]) if m["amount"].is_integer() else round(m["amount"], 2),
            "share_pct": round((m["visits"] / total) * 100.0, 1) if total > 0 else 0.0,
        }
        for ym, m in sorted(month_agg.items())
    ]

    code_rows = [
        {
            "code": c["code"],
            "service_name": c["service_name"],
            "visits": int(c["visits"]),
            "amount": int(c["amount"]) if c["amount"].is_integer() else round(c["amount"], 2),
            "share_pct": round((c["visits"] / total) * 100.0, 1) if total > 0 else 0.0,
        }
        for c in sorted(code_agg.values(), key=lambda x: (-x["visits"], x["code"]))
    ]

    min_date = filtered[0]["visit_date"] if filtered else (d_from or "")
    max_date = filtered[-1]["visit_date"] if filtered else (d_to or "")
    eff_from = d_from or min_date
    eff_to = d_to or max_date
    hc_sheet_title, hc_file_stem = _format_hc_period_tag(eff_from, eff_to)

    if d_from and d_to and d_from == d_to:
        date_scope_label = f"Single Date: {d_from}"
    elif d_from or d_to:
        date_scope_label = f"Date Range: {d_from or min_date or 'Start'} to {d_to or max_date or 'Latest'}"
    elif filtered:
        date_scope_label = f"All Recorded Dates ({min_date} to {max_date})"
    else:
        date_scope_label = "All Recorded Dates"

    filter_tags: list[str] = []
    if p_filter:
        filter_tags.append(f"PIN: {format_hospital_pin(p_filter)} ({p_map.get(p_filter, '')})")
    if doc_filter:
        filter_tags.append(f"Performer ID: {doc_filter} ({d_map.get(doc_filter, {}).get('name', '')})")
    if q_filter:
        filter_tags.append(f'Search: "{search_query.strip()}"')

    total_amt_clean = int(total_amount_egp) if total_amount_egp.is_integer() else round(total_amount_egp, 2)
    total_paid_clean = int(total_paid_egp) if total_paid_egp.is_integer() else round(total_paid_egp, 2)
    total_rem_clean = int(total_remaining_egp) if total_remaining_egp.is_integer() else round(total_remaining_egp, 2)

    return {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "service_type": svc_key,
        "service_name": str(active_svc_info.get("name") or "Physical Therapy & Rehab"),
        "service_short_name": str(active_svc_info.get("short_name") or "Physical Therapy"),
        "doctor_label": str(active_svc_info.get("doctor_label") or "Performer"),
        "doctor_plural": str(active_svc_info.get("doctor_plural") or "Performers"),
        "date_from": d_from,
        "date_to": d_to,
        "hc_sheet_title": hc_sheet_title,
        "hc_file_stem": hc_file_stem,
        "date_scope_label": date_scope_label,
        "applied_filters_label": " | ".join(filter_tags) if filter_tags else "None (Full Scope)",
        "kpis": {
            "total_visits": total,
            "all_service_visits_unfiltered": len(all_enriched),
            "active_patients": len(pat_agg),
            "active_clinicians": len(doc_agg),
            "on_time_visits": on_time,
            "delayed_visits": delayed,
            "early_visits": early,
            "first_visits": first_cnt,
            "follow_up_visits": follow_ups,
            "adherence_rate_pct": adherence_pct,
            "receipts_recorded": receipts_cnt,
            "receipt_coverage_pct": receipt_pct,
            "total_amount_egp": total_amt_clean,
            "total_paid_egp": total_paid_clean,
            "total_remaining_egp": total_rem_clean,
            "min_date": min_date,
            "max_date": max_date,
        },
        "visits": filtered,
        "patients_summary": patient_rows,
        "clinicians_summary": clinician_rows,
        "monthly_summary": monthly_rows,
        "service_codes_summary": code_rows,
    }


def make_export_filename(report: dict[str, Any], ext: str) -> str:
    """Builds SGH-style filename like 'HC 1-10 to 15-10.xlsx' or 'HC 1-10 to 15-10 (Physical Therapy).xlsx'."""
    base = report.get("hc_file_stem") or f"HC {time.strftime('%d-%m-%Y')}"
    svc_key = report.get("service_type") or "all"
    svc_tag = ""
    if svc_key != "all":
        short = re.sub(r"[^A-Za-z0-9 ]+", "", report.get("service_short_name") or "").strip()
        if short:
            svc_tag = f" - {short}"
    clean_ext = ext.lstrip(".")
    return f"{base}{svc_tag}.{clean_ext}"


# ---------------- OPENXML (.XLSX) WORKBOOK GENERATOR ----------------


def _build_styles_xml() -> str:
    """Returns ECMA-376 compliant xl/styles.xml matching Excel TableStyleMedium9 & SGH clinical formatting."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="7">'
        '<font><sz val="11"/><color rgb="FF000000"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="13.5"/><color rgb="FF0C4A6E"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF0F172A"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF15803D"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFB91C1C"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF0369A1"/><name val="Calibri"/><family val="2"/></font>'
        "</fonts>"
        '<fills count="9">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        # 2: TableStyleMedium9 Blue Header (#4472C4)
        '<fill><patternFill patternType="solid"><fgColor rgb="FF4472C4"/><bgColor indexed="64"/></patternFill></fill>'
        # 3: Banner ice blue (#EBF6FC)
        '<fill><patternFill patternType="solid"><fgColor rgb="FFEBF6FC"/><bgColor indexed="64"/></patternFill></fill>'
        # 4: Section slate (#F1F5F9)
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF1F5F9"/><bgColor indexed="64"/></patternFill></fill>'
        # 5: Good green (#ECFDF5)
        '<fill><patternFill patternType="solid"><fgColor rgb="FFECFDF5"/><bgColor indexed="64"/></patternFill></fill>'
        # 6: Alert red (#FEF2F2)
        '<fill><patternFill patternType="solid"><fgColor rgb="FFFEF2F2"/><bgColor indexed="64"/></patternFill></fill>'
        # 7: Info blue (#F0F9FF)
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF0F9FF"/><bgColor indexed="64"/></patternFill></fill>'
        # 8: TableStyleMedium9 alternating row stripe (#E9EDF4)
        '<fill><patternFill patternType="solid"><fgColor rgb="FFE9EDF4"/><bgColor indexed="64"/></patternFill></fill>'
        "</fills>"
        '<borders count="2">'
        "<border><left/><right/><top/><bottom/><diagonal/></border>"
        '<border>'
        '<left style="thin"><color rgb="FFD9D9D9"/></left>'
        '<right style="thin"><color rgb="FFD9D9D9"/></right>'
        '<top style="thin"><color rgb="FFD9D9D9"/></top>'
        '<bottom style="thin"><color rgb="FFD9D9D9"/></bottom>'
        "<diagonal/>"
        "</border>"
        "</borders>"
        '<cellStyleXfs count="1">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        "</cellStyleXfs>"
        '<cellXfs count="15">'
        # 0: Default white left
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="center"/>'
        "</xf>"
        # 1: Table Header (#4472C4 blue, bold white, centered)
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 2: Banner Title
        '<xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="center"/>'
        "</xf>"
        # 3: Section Header / Bold Label
        '<xf numFmtId="0" fontId="3" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="center"/>'
        "</xf>"
        # 4: Good / On-Time KPI
        '<xf numFmtId="0" fontId="4" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 5: Delayed / Alert
        '<xf numFmtId="0" fontId="5" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 6: Early / Info
        '<xf numFmtId="0" fontId="6" fillId="7" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 7: Centered white cell
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 8: Bold metric value (right-aligned)
        '<xf numFmtId="3" fontId="6" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="right" vertical="center"/>'
        "</xf>"
        # 9: Date cell white (numFmtId=14 -> m/d/yyyy)
        '<xf numFmtId="14" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 10: Date cell stripe (numFmtId=14 -> m/d/yyyy)
        '<xf numFmtId="14" fontId="0" fillId="8" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 11: Striped left cell
        '<xf numFmtId="0" fontId="0" fillId="8" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="center"/>'
        "</xf>"
        # 12: Striped centered cell
        '<xf numFmtId="0" fontId="0" fillId="8" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 13: Amount integer white
        '<xf numFmtId="3" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        # 14: Amount integer stripe
        '<xf numFmtId="3" fontId="0" fillId="8" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="center" vertical="center"/>'
        "</xf>"
        "</cellXfs>"
        '<cellStyles count="1">'
        '<cellStyle name="Normal" xfId="0" builtinId="0"/>'
        "</cellStyles>"
        '<tableStyles count="0" defaultTableStyle="TableStyleMedium9" defaultPivotStyle="PivotStyleLight16"/>'
        "</styleSheet>"
    )


CellSpec = tuple[Any, int] | Any


def _render_worksheet_xml(
    rows: list[list[CellSpec]],
    col_widths: list[float],
    freeze_row: int = 0,
    autofilter_ref: str = "",
    table_part_rid: str = "",
    is_selected: bool = False,
) -> str:
    """Serializes rows into an ECMA-376 worksheet XML, supporting structured Excel Table parts."""
    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">',
    ]

    tab_sel = ' tabSelected="1"' if is_selected else ""
    if freeze_row > 0:
        top_left = f"A{freeze_row + 1}"
        parts.append(
            f'<sheetViews><sheetView{tab_sel} workbookViewId="0">'
            f'<pane ySplit="{freeze_row}" topLeftCell="{top_left}" activePane="bottomLeft" state="frozen"/>'
            "</sheetView></sheetViews>"
        )
    else:
        parts.append(f'<sheetViews><sheetView{tab_sel} workbookViewId="0"/></sheetViews>')

    parts.append('<sheetFormatPr defaultRowHeight="19"/>')

    if col_widths:
        parts.append("<cols>")
        for idx, width in enumerate(col_widths, start=1):
            parts.append(
                f'<col min="{idx}" max="{idx}" width="{width:.2f}" bestFit="1" customWidth="1"/>'
            )
        parts.append("</cols>")

    parts.append("<sheetData>")
    for r_idx, row in enumerate(rows, start=1):
        if not row:
            parts.append(f'<row r="{r_idx}" ht="12"/>')
            continue
        row_ht = 23 if r_idx == 1 else 19.5
        parts.append(f'<row r="{r_idx}" ht="{row_ht}" customHeight="1">')
        for c_idx, spec in enumerate(row, start=1):
            if isinstance(spec, tuple) and len(spec) == 2:
                val, style_id = spec
            else:
                val, style_id = spec, STYLE_DEFAULT
            cell_ref = f"{_col_letter(c_idx)}{r_idx}"
            if val is None or val == "":
                parts.append(f'<c r="{cell_ref}" s="{style_id}"/>')
            elif isinstance(val, bool):
                parts.append(
                    f'<c r="{cell_ref}" s="{style_id}" t="inlineStr"><is><t>{"Yes" if val else "No"}</t></is></c>'
                )
            elif isinstance(val, (int, float)) and not isinstance(val, bool):
                parts.append(f'<c r="{cell_ref}" s="{style_id}"><v>{val}</v></c>')
            else:
                txt = _clean_xml_text(val)
                preserve = (
                    ' xml:space="preserve"'
                    if (txt.startswith(" ") or txt.endswith(" ") or "\n" in txt)
                    else ""
                )
                parts.append(
                    f'<c r="{cell_ref}" s="{style_id}" t="inlineStr"><is><t{preserve}>{txt}</t></is></c>'
                )
        parts.append("</row>")
    parts.append("</sheetData>")

    # Note: When an Excel <table> part is attached, autoFilter lives inside table1.xml per ECMA-376!
    if autofilter_ref and not table_part_rid:
        parts.append(f'<autoFilter ref="{autofilter_ref}"/>')

    parts.append(
        '<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.25" footer="0.25"/>'
    )
    if table_part_rid:
        parts.append(f'<tableParts count="1"><tablePart r:id="{table_part_rid}"/></tableParts>')

    parts.append("</worksheet>")
    return "".join(parts)


def _build_excel_table_xml(table_id: int, name: str, ref: str, columns: list[str]) -> str:
    """Builds xl/tables/table{id}.xml matching TableStyleMedium9 in 'HC 1-10 to 15-10.xlsx'."""
    cols_xml = "".join(
        f'<tableColumn id="{idx}" name="{_clean_xml_text(col_name)}"/>'
        for idx, col_name in enumerate(columns, start=1)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<table xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'id="{table_id}" name="{name}" displayName="{name}" ref="{ref}" totalsRowShown="0">'
        f'<autoFilter ref="{ref}"/>'
        f'<tableColumns count="{len(columns)}">{cols_xml}</tableColumns>'
        '<tableStyleInfo name="TableStyleMedium9" showFirstColumn="0" showLastColumn="0" '
        'showRowStripes="1" showColumnStripes="0"/>'
        "</table>"
    )


def _assemble_xlsx_package(sheets: list[dict[str, Any]]) -> bytes:
    """Packages multiple worksheet dicts ({name, xml, table?: {name, ref, columns}}) into a valid .xlsx binary."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        sheet_overrides = []
        table_overrides = []
        table_counter = 0

        for i, sh in enumerate(sheets, start=1):
            sheet_overrides.append(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            )
            if sh.get("table"):
                table_counter += 1
                sh["_table_id"] = table_counter
                table_overrides.append(
                    f'<Override PartName="/xl/tables/table{table_counter}.xml" '
                    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml"/>'
                )

        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f"{''.join(sheet_overrides)}"
            f"{''.join(table_overrides)}"
            "</Types>"
        )
        zf.writestr("[Content_Types].xml", content_types)

        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            "</Relationships>"
        )
        zf.writestr("_rels/.rels", root_rels)

        sheet_tags = "".join(
            f'<sheet name="{_clean_xml_text(_sanitize_sheet_name(sh["name"], f"Sheet{i}"))}" '
            f'sheetId="{i}" r:id="rId{i}"/>'
            for i, sh in enumerate(sheets, start=1)
        )
        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{sheet_tags}</sheets>"
            "</workbook>"
        )
        zf.writestr("xl/workbook.xml", workbook_xml)

        wb_rel_items = [
            f'<Relationship Id="rId{i}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{i}.xml"/>'
            for i, sh in enumerate(sheets, start=1)
        ]
        styles_rid = len(sheets) + 1
        wb_rel_items.append(
            f'<Relationship Id="rId{styles_rid}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>'
        )
        wb_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{''.join(wb_rel_items)}"
            "</Relationships>"
        )
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/styles.xml", _build_styles_xml())

        for i, sh in enumerate(sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", sh["xml"])
            if sh.get("table"):
                tid = sh["_table_id"]
                t_info = sh["table"]
                sheet_rels = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/table" '
                    f'Target="../tables/table{tid}.xml"/>'
                    "</Relationships>"
                )
                zf.writestr(f"xl/worksheets/_rels/sheet{i}.xml.rels", sheet_rels)
                zf.writestr(
                    f"xl/tables/table{tid}.xml",
                    _build_excel_table_xml(tid, t_info["name"], t_info["ref"], t_info["columns"]),
                )

    return buf.getvalue()


def build_visits_xlsx_bytes(report: dict[str, Any]) -> bytes:
    """Generates SGH Home Care .xlsx workbook with Sheet 1 matching 'HC 1-10 to 15-10.xlsx' + Summary Sheets."""
    kpis = report["kpis"]
    visits = report["visits"]
    pat_rows = report["patients_summary"]
    doc_rows = report["clinicians_summary"]
    month_rows = report["monthly_summary"]
    code_rows = report["service_codes_summary"]

    # ---------------- SHEET 1: EXACT 'HC 1-10 to 15-10.xlsx' FORMAT + PAYMENT TRACKING ----------------
    hc_headers = [
        "PIN",
        "Patient Name",
        "Receipt Number",
        "Date",
        "Service Code",
        "Service Name",
        "Amount",
        "Payment Method",
        "Amount Paid",
        "Remaining",
        "ID",
        "Performer",
        "Position",
        "Status",
    ]
    s1: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in hc_headers]]

    if visits:
        for idx, v in enumerate(visits):
            stripe = (idx % 2) == 1
            st_left = STYLE_STRIPE_LEFT if stripe else STYLE_DEFAULT
            st_ctr = STYLE_STRIPE_CENTER if stripe else STYLE_CENTER
            st_dt = STYLE_DATE_STRIPE if stripe else STYLE_DATE_WHITE
            st_amt = STYLE_AMT_STRIPE if stripe else STYLE_AMT_WHITE

            excel_serial = _iso_to_excel_serial(v["visit_date"])
            date_val: Any = excel_serial if excel_serial is not None else v["visit_date"]

            amt_raw = v["amount"]
            amt_cell: Any = amt_raw if (amt_raw and float(amt_raw) > 0) else 0
            paid_raw = v.get("amount_paid", amt_raw)
            paid_cell: Any = paid_raw if (paid_raw is not None and float(paid_raw) >= 0) else 0
            rem_raw = v.get("remaining_amount", 0)
            rem_cell: Any = rem_raw if (rem_raw is not None and float(rem_raw) >= 0) else 0

            staff_raw = v["export_staff_id"]
            staff_cell: Any = int(staff_raw) if (staff_raw and staff_raw.isdigit()) else staff_raw

            s1.append(
                [
                    (v["hospital_pin"], st_ctr),
                    (v["patient_name"], st_left),
                    (v["receipt_number"] or "", st_ctr),
                    (date_val, st_dt if excel_serial is not None else st_ctr),
                    (v["service_code"] or "", st_ctr),
                    (v.get("smart_name") or v["service_name"] or "", st_left),
                    (amt_cell, st_amt),
                    (v.get("payment_method") or "Cash", st_ctr),
                    (paid_cell, st_amt),
                    (rem_cell, STYLE_ALERT if float(rem_cell or 0) > 0 else st_amt),
                    (staff_cell, st_ctr),
                    (v["export_performer"], st_left),
                    (v["export_position"], st_ctr),
                    (v["duty_status"], st_ctr),
                ]
            )
    else:
        # Excel Table requires at least 1 data row under the header (A1:N2)
        s1.append([("", STYLE_CENTER) for _ in hc_headers])

    s1_ref = f"A1:N{len(s1)}"
    sheet1_xml = _render_worksheet_xml(
        rows=s1,
        # Exact column widths modeled on 'HC 1-10 to 15-10.xlsx' + Payment fields
        col_widths=[17.5, 35.0, 19.5, 12.5, 22.0, 68.0, 13.0, 16.0, 14.0, 13.0, 11.0, 37.0, 22.0, 13.0],
        freeze_row=1,
        table_part_rid="rId1",
        is_selected=True,
    )

    # ---------------- SHEET 2: EXECUTIVE SUMMARY & BILLING KPIs ----------------
    s2: list[list[CellSpec]] = [
        [
            ("SAUDI GERMAN HOSPITAL - ALEXANDRIA HOME CARE EXECUTIVE SUMMARY", STYLE_BANNER),
            ("", STYLE_BANNER),
            ("", STYLE_BANNER),
            ("", STYLE_BANNER),
        ],
        [
            ("Service Scope", STYLE_SECTION),
            (report["service_name"], STYLE_DEFAULT),
            ("Generated At", STYLE_SECTION),
            (report["generated_at"], STYLE_DEFAULT),
        ],
        [
            ("Date Window", STYLE_SECTION),
            (report["date_scope_label"], STYLE_DEFAULT),
            ("Applied Filters", STYLE_SECTION),
            (report["applied_filters_label"], STYLE_DEFAULT),
        ],
        [],
        [
            ("KEY PERFORMANCE INDICATOR (KPI)", STYLE_HEADER),
            ("VALUE", STYLE_HEADER),
            ("BENCHMARK / COVERAGE", STYLE_HEADER),
            ("NOTES", STYLE_HEADER),
        ],
        [
            ("Total Home Care Visits", STYLE_SECTION),
            (kpis["total_visits"], STYLE_METRIC),
            (f"{kpis['all_service_visits_unfiltered']} total in service DB", STYLE_DEFAULT),
            ("Verified clinical visits in active report window", STYLE_DEFAULT),
        ],
        [
            ("Total Tariff Amount - Cash 26 (EGP)", STYLE_SECTION),
            (kpis["total_amount_egp"], STYLE_METRIC),
            (f"{kpis['receipts_recorded']} receipts ({kpis['receipt_coverage_pct']}%)", STYLE_DEFAULT),
            ("Authoritative SGH 2026 Price List Cash 26 total", STYLE_DEFAULT),
        ],
        [
            ("Total Amount Paid (EGP)", STYLE_SECTION),
            (kpis.get("total_paid_egp", kpis["total_amount_egp"]), STYLE_GOOD),
            (f"Remaining Balance: {kpis.get('total_remaining_egp', 0)} EGP", STYLE_ALERT if kpis.get("total_remaining_egp", 0) > 0 else STYLE_GOOD),
            ("Collected payments across Cash, Visa/Card, Transfer & Packages", STYLE_DEFAULT),
        ],
        [
            ("Active Patients (Unique PINs)", STYLE_SECTION),
            (kpis["active_patients"], STYLE_METRIC),
            (
                f"{round(kpis['total_visits'] / max(kpis['active_patients'], 1), 1)} avg visits / patient"
                if kpis["active_patients"]
                else "0 avg",
                STYLE_DEFAULT,
            ),
            ("Canonical SGH Alexandria Patient PINs", STYLE_DEFAULT),
        ],
        [
            ("Active Performers (Staff IDs)", STYLE_SECTION),
            (kpis["active_clinicians"], STYLE_METRIC),
            (
                f"{round(kpis['total_visits'] / max(kpis['active_clinicians'], 1), 1)} avg visits / performer"
                if kpis["active_clinicians"]
                else "0 avg",
                STYLE_DEFAULT,
            ),
            ("Nurses, Physiotherapists, Physicians & Specialists", STYLE_DEFAULT),
        ],
        [
            ("Protocol Schedule Adherence (%)", STYLE_SECTION),
            (f"{kpis['adherence_rate_pct']}%", STYLE_GOOD if kpis["adherence_rate_pct"] >= 75 else STYLE_INFO),
            (f"{kpis['on_time_visits']} On-Time / {kpis['delayed_visits']} Delayed / {kpis['early_visits']} Early", STYLE_DEFAULT),
            ("Follow-up visits completed on scheduled target date", STYLE_DEFAULT),
        ],
        [],
        [
            ("SERVICE CODE", STYLE_HEADER),
            ("SERVICE NAME", STYLE_HEADER),
            ("VISITS", STYLE_HEADER),
            ("BILLED AMOUNT (EGP)", STYLE_HEADER),
        ],
    ]
    for c in code_rows:
        s2.append(
            [
                (c["code"], STYLE_CENTER),
                (c["service_name"], STYLE_DEFAULT),
                (c["visits"], STYLE_CENTER),
                (c["amount"], STYLE_METRIC),
            ]
        )

    s2.append([])
    s2.append(
        [
            ("MONTH", STYLE_HEADER),
            ("PERIOD KEY", STYLE_HEADER),
            ("VISITS COUNT", STYLE_HEADER),
            ("BILLED AMOUNT (EGP)", STYLE_HEADER),
        ]
    )
    for m in month_rows:
        s2.append(
            [
                (m["month_label"], STYLE_DEFAULT),
                (m["month_key"], STYLE_CENTER),
                (m["visits"], STYLE_CENTER),
                (m["amount"], STYLE_METRIC),
            ]
        )

    sheet2_xml = _render_worksheet_xml(
        rows=s2,
        col_widths=[30.0, 56.0, 24.0, 38.0],
        freeze_row=0,
    )

    # ---------------- SHEET 3: PATIENT PROGRESS ----------------
    s3_headers = [
        "PIN",
        "Patient Name",
        "Service(s)",
        "Completed Visits",
        "Target Goal",
        "Remaining",
        "Goal Completion (%)",
        "Billed Amount (EGP)",
        "Adherence (%)",
        "First Visit",
        "Latest Visit",
        "Next Scheduled",
    ]
    s3: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s3_headers]]
    for p in pat_rows:
        adh_style = STYLE_GOOD if p["adherence_pct"] >= 75.0 else (STYLE_INFO if p["adherence_pct"] >= 50.0 else STYLE_ALERT)
        s3.append(
            [
                (p["hospital_pin"], STYLE_CENTER),
                (p["patient_name"], STYLE_DEFAULT),
                (p["services"], STYLE_DEFAULT),
                (p["completed"], STYLE_CENTER),
                (p["target"], STYLE_CENTER),
                (p["remaining"], STYLE_CENTER),
                (f"{p['completion_pct']}%", STYLE_GOOD if p["remaining"] == 0 else STYLE_CENTER),
                (p["amount"] if p["amount"] > 0 else "", STYLE_METRIC if p["amount"] > 0 else STYLE_CENTER),
                (f"{p['adherence_pct']}%", adh_style),
                (p["first_visit_date"], STYLE_CENTER),
                (p["last_visit_date"], STYLE_CENTER),
                (p["next_visit_date"], STYLE_CENTER),
            ]
        )
    sheet3_xml = _render_worksheet_xml(
        rows=s3,
        col_widths=[18.0, 34.0, 24.0, 16.0, 13.0, 12.0, 18.0, 18.0, 15.0, 14.0, 14.0, 15.0],
        freeze_row=1,
        autofilter_ref=f"A1:L{max(len(s3), 1)}",
    )

    # ---------------- SHEET 4: CLINICIAN / PERFORMER CASELOAD ----------------
    s4_headers = [
        "ID",
        "Performer",
        "Position",
        "Supervised Visits",
        "Unique Patients",
        "Caseload Share (%)",
        "On-Time",
        "Delayed",
        "Adherence (%)",
        "First Date",
        "Last Date",
    ]
    s4: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s4_headers]]
    for d in doc_rows:
        adh_style = STYLE_GOOD if d["adherence_pct"] >= 75.0 else (STYLE_INFO if d["adherence_pct"] >= 50.0 else STYLE_ALERT)
        did_val: Any = int(d["doctor_id"]) if d["doctor_id"].isdigit() else d["doctor_id"]
        s4.append(
            [
                (did_val, STYLE_CENTER),
                (d["doctor_name"], STYLE_DEFAULT),
                (d["doctor_role"], STYLE_CENTER),
                (d["visits"], STYLE_CENTER),
                (d["unique_patients"], STYLE_CENTER),
                (f"{d['share_pct']}%", STYLE_CENTER),
                (d["on_time"], STYLE_CENTER),
                (d["delayed"], STYLE_CENTER),
                (f"{d['adherence_pct']}%", adh_style),
                (d["first_date"], STYLE_CENTER),
                (d["last_date"], STYLE_CENTER),
            ]
        )
    sheet4_xml = _render_worksheet_xml(
        rows=s4,
        col_widths=[12.0, 36.0, 22.0, 17.0, 16.0, 17.0, 12.0, 12.0, 16.0, 14.0, 14.0],
        freeze_row=1,
        autofilter_ref=f"A1:K{max(len(s4), 1)}",
    )

    return _assemble_xlsx_package(
        [
            {
                "name": report["hc_sheet_title"],
                "xml": sheet1_xml,
                "table": {"name": "Table1", "ref": s1_ref, "columns": hc_headers},
            },
            {"name": "Summary & KPIs", "xml": sheet2_xml},
            {"name": "Patient Progress", "xml": sheet3_xml},
            {"name": "Performer Caseload", "xml": sheet4_xml},
        ]
    )


def build_visits_delimited_bytes(report: dict[str, Any], delimiter: str = ",") -> bytes:
    """Builds UTF-8-with-BOM CSV or TSV bytes matching the exact SGH Home Care columns + payment tracking."""
    sio = io.StringIO(newline="")
    writer = csv.writer(sio, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow(
        [
            "PIN",
            "Patient Name",
            "Receipt Number",
            "Date",
            "Service Code",
            "Service Name",
            "Amount",
            "Payment Method",
            "Amount Paid",
            "Remaining",
            "ID",
            "Performer",
            "Position",
            "Status",
            "Next Visit Date",
            "Adherence",
        ]
    )
    for v in report["visits"]:
        amt_cell = v["amount"] if (v["amount"] and float(v["amount"]) > 0) else 0
        paid_cell = v.get("amount_paid", amt_cell)
        rem_cell = v.get("remaining_amount", 0)
        writer.writerow(
            [
                v["hospital_pin"],
                v["patient_name"],
                v["receipt_number"] or "",
                v["visit_date"],
                v["service_code"] or "",
                v.get("smart_name") or v["service_name"] or "",
                amt_cell,
                v.get("payment_method") or "Cash",
                paid_cell,
                rem_cell,
                v["export_staff_id"],
                v["export_performer"],
                v["export_position"],
                v["duty_status"],
                v["next_visit_date"] or "",
                v["status"],
            ]
        )
    return UTF8_BOM + sio.getvalue().encode("utf-8")


# ---------------- SOP PROCESS ENGINEERING EXPORT (.XLSX & .CSV) ----------------


def build_sop_xlsx_bytes(
    process_data: dict[str, Any],
    analysis: dict[str, Any],
    governance: dict[str, Any] | None = None,
) -> bytes:
    """Generates a 2-sheet styled Excel (.xlsx) workbook for the SOP Process Engineering workflow."""
    proc_name = str(process_data.get("procedure_name") or "Alexandria_Home_Care_SOP")
    steps = process_data.get("steps") or []
    dist = analysis.get("distance") or {}
    pt = analysis.get("procedure_time") or {}
    opt = (analysis.get("optimization") or {}).get("improvements") or {}
    gov_cur = (governance or {}).get("current") or {}

    s1: list[list[CellSpec]] = [
        [
            ("SAUDI GERMAN HOSPITAL - ALEXANDRIA SOP ENGINEERING REPORT", STYLE_BANNER),
            ("", STYLE_BANNER),
            ("", STYLE_BANNER),
        ],
        [
            ("Procedure / SOP Title", STYLE_SECTION),
            (proc_name, STYLE_DEFAULT),
            (f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}", STYLE_DEFAULT),
        ],
        [
            ("JCI Governance Status", STYLE_SECTION),
            (str(gov_cur.get("status") or "draft").upper(), STYLE_INFO),
            (f"Reviewer: {gov_cur.get('reviewer_name') or 'Pending'}", STYLE_DEFAULT),
        ],
        [],
        [
            ("SOP METRIC", STYLE_HEADER),
            ("VALUE", STYLE_HEADER),
            ("OPERATIONAL DETAIL", STYLE_HEADER),
        ],
        [
            ("Total SOP Steps", STYLE_SECTION),
            (len(steps), STYLE_CENTER),
            ("End-to-end hospital dispatch & bedside clinical workflow", STYLE_DEFAULT),
        ],
        [
            ("Standard Turnaround Time (min)", STYLE_SECTION),
            (pt.get("standard_procedure_time_min", 0.0), STYLE_CENTER),
            (f"Value-Added Ratio: {pt.get('value_added_ratio_pct', 0.0)}%", STYLE_DEFAULT),
        ],
        [
            ("Alexandria Route Distance (km)", STYLE_SECTION),
            (dist.get("total_distance_km", 0.0), STYLE_CENTER),
            (f"{dist.get('stops_count', 0)} route stops from SGH Alex West Hub", STYLE_DEFAULT),
        ],
        [
            ("Lean ECRS Cycle Reduction (%)", STYLE_SECTION),
            (f"-{opt.get('time_reduction_pct', 0.0)}%", STYLE_GOOD),
            (f"+{opt.get('throughput_gain_pct', 0.0)}% shift capacity gain", STYLE_DEFAULT),
        ],
    ]
    sheet1_xml = _render_worksheet_xml(s1, [34.0, 24.0, 48.0], freeze_row=0, is_selected=True)

    s2_headers = [
        "Step #",
        "Activity Description",
        "Assigned Role",
        "Setting",
        "ASME Category",
        "Duration (sec)",
        "Duration (min)",
        "Parallelizable",
        "From Location",
        "To Location",
    ]
    s2: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s2_headers]]
    for idx, st in enumerate(steps, start=1):
        dur_sec = float(st.get("work_duration_sec") or 0.0)
        setting_lbl = "Outside Hospital" if st.get("setting") == "outside_hospital" else "In Hospital"
        s2.append(
            [
                (idx, STYLE_CENTER),
                (str(st.get("name") or ""), STYLE_DEFAULT),
                (str(st.get("role") or "Clinical Staff"), STYLE_DEFAULT),
                (setting_lbl, STYLE_CENTER),
                (str(st.get("category") or "operation").upper(), STYLE_CENTER),
                (round(dur_sec, 1), STYLE_CENTER),
                (round(dur_sec / 60.0, 2), STYLE_CENTER),
                ("Yes" if st.get("parallelizable") else "No", STYLE_CENTER),
                (str(st.get("from_location") or ""), STYLE_DEFAULT),
                (str(st.get("to_location") or ""), STYLE_DEFAULT),
            ]
        )
    sheet2_xml = _render_worksheet_xml(
        s2,
        [8.0, 48.0, 22.0, 18.0, 15.0, 14.0, 14.0, 14.0, 28.0, 28.0],
        freeze_row=1,
        autofilter_ref=f"A1:J{max(len(s2), 1)}",
    )
    return _assemble_xlsx_package(
        [
            {"name": "SOP Summary", "xml": sheet1_xml},
            {"name": "ASME Process Steps", "xml": sheet2_xml},
        ]
    )


def build_sop_csv_bytes(process_data: dict[str, Any]) -> bytes:
    """Generates UTF-8-with-BOM CSV for SOP Process Chart steps."""
    sio = io.StringIO(newline="")
    writer = csv.writer(sio, delimiter=",", lineterminator="\r\n")
    writer.writerow(
        [
            "step_id",
            "name",
            "role",
            "setting",
            "category",
            "work_duration_sec",
            "work_duration_min",
            "parallelizable",
            "from_location",
            "to_location",
        ]
    )
    for idx, s in enumerate(process_data.get("steps") or [], start=1):
        dur_sec = float(s.get("work_duration_sec") or 0.0)
        setting_lbl = "Outside Hospital" if s.get("setting") == "outside_hospital" else "In Hospital"
        writer.writerow(
            [
                idx,
                s.get("name") or "",
                s.get("role") or "",
                setting_lbl,
                s.get("category") or "operation",
                round(dur_sec, 1),
                round(dur_sec / 60.0, 2),
                bool(s.get("parallelizable")),
                s.get("from_location") or "",
                s.get("to_location") or "",
            ]
        )
    return UTF8_BOM + sio.getvalue().encode("utf-8")


def save_export_to_user_downloads(filename: str, content: bytes) -> str:
    """Writes exported report bytes into the configured user-profile EXPORTS_DIR."""
    import app_paths

    exports_dir = app_paths.EXPORTS_DIR
    os.makedirs(exports_dir, exist_ok=True)

    safe_name = re.sub(r'[<>:"/\\|?*]', "_", os.path.basename(filename))
    stem, ext = os.path.splitext(safe_name)
    candidate = os.path.join(exports_dir, safe_name)
    counter = 1
    while os.path.exists(candidate):
        try:
            with open(candidate, "wb") as fh:
                fh.write(content)
            return candidate
        except OSError:
            candidate = os.path.join(downloads_dir, f"{stem}_{counter}{ext}")
            counter += 1

    with open(candidate, "wb") as fh:
        fh.write(content)
    return candidate


def compute_patient_statement(patient_pin: str) -> dict[str, Any]:
    """Generates an individual SGH Home Care patient statement / invoice."""
    pin_str = str(patient_pin).strip()
    data = db.get_physio_data(service_type="all")
    pat = next((p for p in data.get("patients", []) if str(p["pin"]) == pin_str), None)
    pat_name = pat["name"] if pat else f"Patient PIN {pin_str}"
    pat_phone = pat.get("phone", "") if pat else ""
    pat_district = pat.get("district", "") if pat else ""

    # Get enriched visits for this patient
    enriched_report = compute_enriched_visits_report(service_type="all", patient_pin=pin_str)
    visits = enriched_report.get("visits", [])

    tot_tariff = sum(float(v.get("amount") or 0) for v in visits)
    tot_paid = sum(float(v.get("amount_paid") if v.get("amount_paid") is not None else (v.get("amount") or 0)) for v in visits)
    tot_rem = max(0.0, round(tot_tariff - tot_paid, 2))

    # Package intelligence: check if patient has multi-visit packages
    pkg_visits = [v for v in visits if v.get("is_package")]
    active_pkg = pkg_visits[-1] if pkg_visits else None

    packages_breakdown: list[dict[str, Any]] = []
    try:
        conn = db.get_connection()
        pkg_rows = conn.execute(
            """
            SELECT package_id, COUNT(*) AS done_cnt, MAX(package_total_sessions) AS tot_cnt, MAX(service_name) AS svc_name
            FROM clinical_visits
            WHERE patient_pin = ? AND package_id IS NOT NULL AND TRIM(package_id) != ''
            GROUP BY package_id
            ORDER BY package_id ASC
            """,
            (pin_str,),
        ).fetchall()
        conn.close()
        for pr in pkg_rows:
            d_cnt = int(pr["done_cnt"] or 0)
            t_cnt = max(d_cnt, int(pr["tot_cnt"] or 1))
            rem_cnt = max(0, t_cnt - d_cnt)
            packages_breakdown.append({
                "package_id": str(pr["package_id"]).strip(),
                "service_name": str(pr["svc_name"] or ""),
                "done": d_cnt,
                "total": t_cnt,
                "remaining": rem_cnt,
                "is_complete": rem_cnt == 0,
            })
    except Exception:
        pass

    packages_done_count = sum(1 for p in packages_breakdown if p["is_complete"])
    total_packages_count = len(packages_breakdown)

    if packages_breakdown:
        contracted_sessions = sum(p["total"] for p in packages_breakdown)
        completed_pkg_sessions = sum(p["done"] for p in packages_breakdown)
        remaining_pkg_sessions = sum(p["remaining"] for p in packages_breakdown)
    else:
        # Fallback if package_id was not assigned yet
        pat_tgt = pat.get("target_sessions", 0) if pat else 0
        if not pat_tgt:
            try:
                conn = db.get_connection()
                t_row = conn.execute(
                    "SELECT target_sessions FROM homecare_patient_targets WHERE patient_pin = ? ORDER BY rowid DESC LIMIT 1",
                    (pin_str,),
                ).fetchone()
                conn.close()
                if t_row and t_row["target_sessions"]:
                    pat_tgt = int(t_row["target_sessions"])
            except Exception:
                pass

        if pat_tgt and pat_tgt > 0:
            contracted_sessions = pat_tgt
        elif pkg_visits:
            receipt_pkgs: dict[str, int] = {}
            no_rcpt_max = 1
            for pv in pkg_visits:
                rcpt = str(pv.get("receipt_number") or "").strip()
                inc = int(pv.get("included_visits") or 1)
                if rcpt:
                    receipt_pkgs[rcpt] = max(receipt_pkgs.get(rcpt, 0), inc)
                else:
                    no_rcpt_max = max(no_rcpt_max, inc)
            if receipt_pkgs:
                contracted_sessions = sum(receipt_pkgs.values())
            else:
                contracted_sessions = max(no_rcpt_max, ((len(visits) - 1) // no_rcpt_max + 1) * no_rcpt_max)
        else:
            contracted_sessions = len(visits)

        completed_pkg_sessions = len(visits)
        remaining_pkg_sessions = max(0, contracted_sessions - completed_pkg_sessions)

    package_info = {
        "has_package": bool(pkg_visits or packages_breakdown),
        "package_name": active_pkg.get("smart_name", "") if active_pkg else "",
        "package_type": active_pkg.get("package_type", "Single Visit") if active_pkg else "Single Visit",
        "contracted_sessions": contracted_sessions,
        "completed_sessions": completed_pkg_sessions,
        "remaining_sessions": remaining_pkg_sessions,
        "packages_done_count": packages_done_count,
        "total_packages_count": total_packages_count,
        "packages_breakdown": packages_breakdown,
        "unit_rate_egp": float(active_pkg.get("unit_rate_egp", 0.0) if active_pkg else 0.0),
    }

    return {
        "status": "success",
        "patient": {
            "pin": pin_str,
            "name": pat_name,
            "phone": pat_phone,
            "district": pat_district,
        },
        "summary": {
            "total_visits": len(visits),
            "total_tariff": tot_tariff,
            "total_paid": tot_paid,
            "total_remaining": tot_rem,
            "total_tariff_egp": tot_tariff,
            "total_paid_egp": tot_paid,
            "total_remaining_egp": tot_rem,
            "payment_status": "Settled (Paid in Full)" if tot_rem <= 0.005 else f"Balance Due: {tot_rem:,.2f} EGP",
            "package_info": package_info,
        },
        "visits": visits,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def build_data_quality_xlsx_bytes(audit: dict[str, Any]) -> bytes:
    """Generates official SGH Alexandria Data Quality & Audit Report (.xlsx)
    with 6 itemized sheets: Overview, Duplicate Visits, Missing Clinicians, Missing Receipts, Contact Gaps, All Issues.
    """
    summary = audit.get("summary", {})
    dup_groups = audit.get("duplicate_visits", [])
    missing_docs = audit.get("missing_doctors", [])
    missing_rcpts = audit.get("missing_receipts", [])
    missing_pats = audit.get("missing_patient_info", [])
    flat_issues = audit.get("all_issues_flat", [])

    sheets: list[dict[str, Any]] = []

    # Sheet 1: Overview
    s1: list[list[CellSpec]] = [
        [("SAUDI GERMAN HOSPITAL - ALEXANDRIA HOME CARE DATA QUALITY & INTEGRITY AUDIT", STYLE_BANNER), ("", STYLE_BANNER), ("", STYLE_BANNER), ("", STYLE_BANNER)],
        [("Official JCI & Hospital Administration Audit • Generated: " + time.strftime("%Y-%m-%d %H:%M:%S"), STYLE_INFO), ("", STYLE_INFO), ("", STYLE_INFO), ("", STYLE_INFO)],
        [],
        [("AUDIT METRIC KPI", STYLE_HEADER), ("VALUE", STYLE_HEADER), ("STATUS / SEVERITY", STYLE_HEADER), ("ACTION REQUIRED", STYLE_HEADER)],
        [("Overall Data Health Score", STYLE_SECTION), (f"{summary.get('data_health_score', 0):.1f}% / 100%", STYLE_GOOD if summary.get("data_health_score", 0) >= 80 else STYLE_ALERT), ("Overall Quality Index", STYLE_CENTER), ("Review and resolve critical duplicate sessions", STYLE_DEFAULT)],
        [("Total Data Issues Flagged", STYLE_SECTION), (summary.get("total_issues", 0), STYLE_METRIC), ("Needs Action", STYLE_ALERT if summary.get("total_issues", 0) > 0 else STYLE_GOOD), ("Itemized in sheets below", STYLE_DEFAULT)],
        [("Duplicate Visit Groups", STYLE_SECTION), (summary.get("duplicate_groups_count", 0), STYLE_METRIC), ("Critical Risk", STYLE_ALERT if summary.get("duplicate_groups_count", 0) > 0 else STYLE_GOOD), ("Review duplicate rows in Sheet 2", STYLE_DEFAULT)],
        [("Duplicate Rows to Clean", STYLE_SECTION), (summary.get("duplicate_rows_count", 0), STYLE_METRIC), ("Critical Risk", STYLE_ALERT if summary.get("duplicate_rows_count", 0) > 0 else STYLE_GOOD), ("Deduplicate redundant records", STYLE_DEFAULT)],
        [("Visits with Missing Clinicians", STYLE_SECTION), (summary.get("missing_doctors_count", 0), STYLE_METRIC), ("Clinical Governance Gap", STYLE_ALERT if summary.get("missing_doctors_count", 0) > 0 else STYLE_GOOD), ("Assign attending staff in Sheet 3", STYLE_DEFAULT)],
        [("Visits with Missing Receipts", STYLE_SECTION), (summary.get("missing_receipts_count", 0), STYLE_METRIC), ("Revenue Tracking Gap", STYLE_INFO if summary.get("missing_receipts_count", 0) > 0 else STYLE_GOOD), ("Update WCS receipts in Sheet 4", STYLE_DEFAULT)],
        [("Patients with Missing Phone/District", STYLE_SECTION), (summary.get("missing_patient_info_count", 0), STYLE_METRIC), ("Logistics Gap", STYLE_INFO if summary.get("missing_patient_info_count", 0) > 0 else STYLE_GOOD), ("Complete patient profile in Sheet 5", STYLE_DEFAULT)],
        [("Total Visits Audited", STYLE_SECTION), (summary.get("total_visits_audited", 0), STYLE_METRIC), ("Verified in SQLite", STYLE_GOOD), ("100% of clinical_visits scanned", STYLE_DEFAULT)],
        [("Total Registered Patients Audited", STYLE_SECTION), (summary.get("total_patients_audited", 0), STYLE_METRIC), ("Verified in SQLite", STYLE_GOOD), ("100% of clinical_patients scanned", STYLE_DEFAULT)],
    ]
    s1_xml = _render_worksheet_xml(s1, [38.0, 22.0, 26.0, 42.0], freeze_row=4, is_selected=True)
    sheets.append({"name": "Audit Overview", "xml": s1_xml})

    # Sheet 2: Duplicate Visits
    s2_headers = ["Group Key", "Visit ID", "Patient PIN", "Patient Name", "Visit Date", "Service Code", "Service Name", "Doctor / Staff", "Receipt #", "Amount (EGP)", "Paid (EGP)", "Method"]
    s2: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s2_headers]]
    for dg in dup_groups:
        for v in dg.get("visits", []):
            s2.append([
                (dg.get("group_key", ""), STYLE_DEFAULT),
                (v.get("id", ""), STYLE_CENTER),
                (dg.get("patient_pin", ""), STYLE_CENTER),
                (dg.get("patient_name", ""), STYLE_DEFAULT),
                (dg.get("visit_date", ""), STYLE_DATE_WHITE),
                (dg.get("service_code", ""), STYLE_CENTER),
                (dg.get("service_name", ""), STYLE_DEFAULT),
                (f"{v.get('doctor_name', '')} ({v.get('doctor_id', '')})", STYLE_DEFAULT),
                (v.get("receipt_number", "") or "—", STYLE_CENTER),
                (v.get("amount", 0.0), STYLE_AMT_WHITE),
                (v.get("amount_paid", 0.0), STYLE_AMT_WHITE),
                (v.get("payment_method", "Cash"), STYLE_CENTER),
            ])
    s2_xml = _render_worksheet_xml(s2, [26.0, 10.0, 14.0, 28.0, 14.0, 16.0, 36.0, 28.0, 16.0, 14.0, 14.0, 12.0], freeze_row=1)
    sheets.append({"name": "Duplicate Visits", "xml": s2_xml})

    # Sheet 3: Missing Clinicians
    s3_headers = ["Visit ID", "Visit Date", "Patient PIN", "Patient Name", "Service Code", "Service Name", "Current Staff ID", "Receipt #", "Amount (EGP)", "Suggested Staff"]
    s3: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s3_headers]]
    for md in missing_docs:
        s3.append([
            (md.get("visit_id", ""), STYLE_CENTER),
            (md.get("visit_date", ""), STYLE_DATE_WHITE),
            (md.get("patient_pin", ""), STYLE_CENTER),
            (md.get("patient_name", ""), STYLE_DEFAULT),
            (md.get("service_code", ""), STYLE_CENTER),
            (md.get("service_name", ""), STYLE_DEFAULT),
            (md.get("current_doctor_id", "Unassigned"), STYLE_ALERT),
            (md.get("receipt_number", "") or "—", STYLE_CENTER),
            (md.get("amount", 0.0), STYLE_AMT_WHITE),
            (f"{md.get('suggested_doctor_name', '')} ({md.get('suggested_doctor_id', '')})" if md.get("suggested_doctor_id") else "Pending Assignment", STYLE_GOOD if md.get("suggested_doctor_id") else STYLE_INFO),
        ])
    s3_xml = _render_worksheet_xml(s3, [10.0, 14.0, 14.0, 28.0, 16.0, 36.0, 18.0, 16.0, 14.0, 30.0], freeze_row=1)
    sheets.append({"name": "Missing Clinicians", "xml": s3_xml})

    # Sheet 4: Missing Receipts
    s4_headers = ["Visit ID", "Visit Date", "Patient PIN", "Patient Name", "Service Code", "Service Name", "Amount (EGP)", "Paid (EGP)", "Payment Method"]
    s4: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s4_headers]]
    for mr in missing_rcpts:
        s4.append([
            (mr.get("visit_id", ""), STYLE_CENTER),
            (mr.get("visit_date", ""), STYLE_DATE_WHITE),
            (mr.get("patient_pin", ""), STYLE_CENTER),
            (mr.get("patient_name", ""), STYLE_DEFAULT),
            (mr.get("service_code", ""), STYLE_CENTER),
            (mr.get("service_name", ""), STYLE_DEFAULT),
            (mr.get("amount", 0.0), STYLE_AMT_WHITE),
            (mr.get("amount_paid", 0.0), STYLE_AMT_WHITE),
            (mr.get("payment_method", "Cash"), STYLE_CENTER),
        ])
    s4_xml = _render_worksheet_xml(s4, [10.0, 14.0, 14.0, 28.0, 16.0, 36.0, 14.0, 14.0, 16.0], freeze_row=1)
    sheets.append({"name": "Missing Receipts", "xml": s4_xml})

    # Sheet 5: Missing Contact Info
    s5_headers = ["Patient PIN", "Patient Name", "Missing Fields", "Contact Phone", "Alexandria District", "Visits on File"]
    s5: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s5_headers]]
    for mp in missing_pats:
        s5.append([
            (mp.get("patient_pin", ""), STYLE_CENTER),
            (mp.get("patient_name", ""), STYLE_DEFAULT),
            (", ".join(mp.get("missing_fields", [])).title(), STYLE_ALERT),
            (mp.get("phone", "") or "MISSING", STYLE_ALERT if not mp.get("phone") else STYLE_DEFAULT),
            (mp.get("district", "") or "MISSING", STYLE_ALERT if not mp.get("district") else STYLE_DEFAULT),
            (mp.get("visits_count", 0), STYLE_CENTER),
        ])
    s5_xml = _render_worksheet_xml(s5, [14.0, 30.0, 20.0, 18.0, 22.0, 14.0], freeze_row=1)
    sheets.append({"name": "Missing Contact Info", "xml": s5_xml})

    # Sheet 6: All Issues Flat Log
    s6_headers = ["Issue ID", "Severity", "Category", "Entity", "Entity ID", "Patient PIN", "Patient Name", "Date", "Service / Context", "Field", "Current Value", "Details"]
    s6: list[list[CellSpec]] = [[(h, STYLE_HEADER) for h in s6_headers]]
    for fi in flat_issues:
        sev = str(fi.get("severity", "info")).lower()
        sev_style = STYLE_ALERT if sev == "critical" else (STYLE_INFO if sev == "warning" else STYLE_DEFAULT)
        s6.append([
            (fi.get("issue_id", ""), STYLE_CENTER),
            (fi.get("severity", "").upper(), sev_style),
            (fi.get("category_label", fi.get("category", "")), STYLE_DEFAULT),
            (fi.get("entity", "").title(), STYLE_CENTER),
            (fi.get("entity_id", ""), STYLE_CENTER),
            (fi.get("patient_pin", ""), STYLE_CENTER),
            (fi.get("patient_name", ""), STYLE_DEFAULT),
            (fi.get("date", ""), STYLE_CENTER),
            (fi.get("service_name", ""), STYLE_DEFAULT),
            (fi.get("field_name", ""), STYLE_DEFAULT),
            (fi.get("current_value", ""), STYLE_DEFAULT),
            (fi.get("details", ""), STYLE_DEFAULT),
        ])
    s6_xml = _render_worksheet_xml(s6, [14.0, 12.0, 18.0, 10.0, 10.0, 14.0, 26.0, 14.0, 32.0, 22.0, 22.0, 36.0], freeze_row=1)
    sheets.append({"name": "All Issues Log", "xml": s6_xml})

    return _assemble_xlsx_package(sheets)


def build_data_quality_csv_bytes(audit: dict[str, Any]) -> bytes:
    """Generates UTF-8-with-BOM CSV for flat data quality audit issues."""
    sio = io.StringIO(newline="")
    writer = csv.writer(sio)
    writer.writerow([
        "Issue ID", "Severity", "Category", "Entity", "Entity ID",
        "Patient PIN", "Patient Name", "Date", "Service / Context",
        "Field", "Current Value", "Suggested Action", "Details"
    ])
    for fi in audit.get("all_issues_flat", []):
        writer.writerow([
            fi.get("issue_id", ""),
            fi.get("severity", "").upper(),
            fi.get("category_label", fi.get("category", "")),
            fi.get("entity", "").title(),
            fi.get("entity_id", ""),
            fi.get("patient_pin", ""),
            fi.get("patient_name", ""),
            fi.get("date", ""),
            fi.get("service_name", ""),
            fi.get("field_name", ""),
            fi.get("current_value", ""),
            fi.get("suggested_action", ""),
            fi.get("details", ""),
        ])
    return UTF8_BOM + sio.getvalue().encode("utf-8")
