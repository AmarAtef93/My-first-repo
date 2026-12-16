"""Read-only queries behind the details side panel (patient, clinician, service, receipt, request).

Kept out of the UI code so the data rules live next to the other queries (reports_queries.py, db_*).
Every function returns plain dicts and lists; the panel only formats them.
"""

from __future__ import annotations

from typing import Any

import db_core
import reports_queries

VISIT_SQL = """
    SELECT v.visit_date, v.patient_pin, p.name AS patient_name, v.service_type, v.doctor_id,
           COALESCE(sm.name, cs.name, v.doctor_id) AS staff_name, v.receipt_number, v.amount, v.amount_paid,
           v.remaining_amount, v.payment_method, v.request_id, COALESCE(v.additional_staff_ids, '[]') AS additional_staff_ids
    FROM clinical_visits v
    LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
    LEFT JOIN hc_staff_master sm ON sm.id = v.doctor_id
    LEFT JOIN clinical_staff cs ON cs.id = v.doctor_id
"""

REQ_SQL = """
    SELECT r.id, r.status, r.patient_pin, p.name AS patient_name, r.service_type, r.scheduled_at, r.total_amount,
           r.assigned_staff_id, r.receipt_number
    FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
"""


def _q(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    conn = db_core.get_connection()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _one(sql: str, params: tuple = ()) -> dict[str, Any]:
    rows = _q(sql, params)
    return rows[0] if rows else {}


# ---- patient ---------------------------------------------------------------------------------------------
def find_patient_pin(name: str) -> str:
    if not name.strip():
        return ""
    matches = _q("SELECT pin FROM clinical_patients WHERE name = ? COLLATE NOCASE OR name_ar = ? LIMIT 2",
                 (name, name))
    return str(matches[0]["pin"]) if len(matches) == 1 else ""


def patient(pin: str) -> dict[str, Any] | None:
    p = _one("SELECT * FROM clinical_patients WHERE pin = ?", (pin,))
    if not p:
        return None
    return {
        "patient": p,
        "totals": _one("SELECT COUNT(*) n, COALESCE(SUM(amount),0) billed, COALESCE(SUM(amount_paid),0) paid, "
                       "COALESCE(SUM(remaining_amount),0) rem, MIN(visit_date) first, MAX(visit_date) last "
                       "FROM clinical_visits WHERE patient_pin = ?", (pin,)),
        "by_status": _q("SELECT status, COUNT(*) n FROM hc_requests WHERE patient_pin = ? GROUP BY status", (pin,)),
        "visits": _q(VISIT_SQL + " WHERE v.patient_pin = ? ORDER BY v.visit_date DESC, v.id DESC LIMIT 25", (pin,)),
        "requests": _q(REQ_SQL + " WHERE r.patient_pin = ? ORDER BY r.created_at DESC LIMIT 25", (pin,)),
    }


# ---- clinician -------------------------------------------------------------------------------------------
def find_staff_id(name: str) -> str:
    return str(_one("SELECT id FROM hc_staff_master WHERE name = ? COLLATE NOCASE OR arabic_name = ?", (name, name)).get("id", ""))


def clinician(sid: str) -> dict[str, Any] | None:
    s = _one("SELECT * FROM hc_staff_master WHERE id = ?", (sid,)) or _one(
        "SELECT id, name, service_type, role_title AS position FROM clinical_staff WHERE id = ?", (sid,))
    if not s:
        return None
    # every visit this person worked on: as main clinician or as other staff (e.g. the second nurse of a combined day)
    on_visit = reports_queries.staff_match("doctor_id", "additional_staff_ids")
    return {
        "staff": s,
        "totals": _one("SELECT COUNT(*) n, COUNT(DISTINCT patient_pin) pts, COALESCE(SUM(amount),0) billed, MAX(visit_date) last "
                       f"FROM clinical_visits WHERE {on_visit}", (sid, sid)),
        "visits": _q(VISIT_SQL + " WHERE " + reports_queries.staff_match("v.doctor_id", "v.additional_staff_ids")
                     + " ORDER BY v.visit_date DESC, v.id DESC LIMIT 25", (sid, sid)),
        "open_requests": _q(REQ_SQL + " WHERE " + reports_queries.staff_match("r.assigned_staff_id", "r.additional_staff_ids")
                            + " AND r.status NOT IN ('done') ORDER BY r.created_at DESC LIMIT 25", (sid, sid)),
    }


# ---- service ---------------------------------------------------------------------------------------------
def service(key: str) -> dict[str, Any]:
    return {
        "totals": _one("SELECT COUNT(*) n, COUNT(DISTINCT patient_pin) pts, COUNT(DISTINCT doctor_id) docs, "
                       "COALESCE(SUM(amount),0) billed, COALESCE(SUM(amount_paid),0) paid, COALESCE(SUM(remaining_amount),0) rem, "
                       "MAX(visit_date) last FROM clinical_visits WHERE service_type = ?", (key,)),
        "by_status": _q("SELECT status, COUNT(*) n FROM hc_requests WHERE service_type = ? GROUP BY status", (key,)),
        "top_staff": _q("SELECT v.doctor_id, COALESCE(sm.name, cs.name, v.doctor_id) AS staff_name, COUNT(*) AS visits, "
                        "COALESCE(SUM(v.amount),0) AS amount FROM clinical_visits v "
                        "LEFT JOIN hc_staff_master sm ON sm.id = v.doctor_id LEFT JOIN clinical_staff cs ON cs.id = v.doctor_id "
                        "WHERE v.service_type = ? GROUP BY v.doctor_id ORDER BY visits DESC LIMIT 8", (key,)),
        "top_patients": _q("SELECT v.patient_pin, p.name AS patient_name, COUNT(*) AS visits, COALESCE(SUM(v.amount),0) AS amount "
                           "FROM clinical_visits v LEFT JOIN clinical_patients p ON p.pin = v.patient_pin WHERE v.service_type = ? "
                           "GROUP BY v.patient_pin ORDER BY visits DESC LIMIT 8", (key,)),
        "recent": _q(REQ_SQL + " WHERE r.service_type = ? ORDER BY r.created_at DESC LIMIT 15", (key,)),
    }


# ---- receipt ---------------------------------------------------------------------------------------------
def receipt(rn: str) -> dict[str, Any]:
    return {"visits": _q(VISIT_SQL + " WHERE v.receipt_number = ? ORDER BY v.visit_date, v.id", (rn,)),
            "requests": _q(REQ_SQL + " WHERE r.receipt_number = ? ORDER BY r.created_at", (rn,))}


# ---- request ---------------------------------------------------------------------------------------------
def request(rid: str) -> dict[str, Any] | None:
    r = _one("SELECT r.*, p.name AS patient_name, p.phone AS patient_phone, s.name AS staff_name, s.position AS staff_position "
             "FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin "
             "LEFT JOIN hc_staff_master s ON s.id = r.assigned_staff_id WHERE r.id = ?", (rid,))
    if not r:
        return None
    schedule = []
    if r.get("schedule_id"):
        schedule = _q("SELECT id, status, scheduled_at, scheduled_time, schedule_seq, schedule_total FROM hc_requests "
                      "WHERE schedule_id = ? ORDER BY schedule_seq, scheduled_at", (r["schedule_id"],))
    return {
        "request": r,
        "items": _q("SELECT service_code, service_name, qty, unit_price, line_total FROM hc_request_items WHERE request_id = ?", (rid,)),
        "events": _q("SELECT created_str, event_type, from_status, to_status, user_note, user_id FROM hc_request_events "
                     "WHERE request_id = ? ORDER BY created_at DESC, id DESC LIMIT 30", (rid,)),
        "schedule": schedule,
    }
