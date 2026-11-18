"""Data access for the native UI. Thin wrappers over the existing db_* modules.

The UI never touches SQL directly except for the small read-only list queries
below; all writes go through the same functions the web build used, so business
rules (Done requires staff/date/receipt, duplicate checks, audit log) are shared.
"""

from __future__ import annotations

from typing import Any

import db
from db_visits import HOMECARE_SERVICES

SERVICE_ORDER = ["physio", "nursing", "doctor", "lab", "radiology", "emergency"]
PAYMENT_METHODS = ["Cash", "Visa", "Insurance", "Company", "Transfer", "OFFLINE-VERIFIED"]
CHANNELS = ["Call Center", "Phone", "Walk-in", "WhatsApp", "Doctor Referral", "Email"]


def service_name(service_type: str) -> str:
    info = HOMECARE_SERVICES.get(service_type or "")
    return (info or {}).get("short_name") or (service_type or "").title()


def services() -> list[tuple[str, str]]:
    return [(k, service_name(k)) for k in SERVICE_ORDER if k in HOMECARE_SERVICES]


def patients() -> list[dict[str, Any]]:
    conn = db.get_connection()
    try:
        rows = conn.execute(
            """
            SELECT p.pin, p.name, COALESCE(p.name_ar, '') AS name_ar, COALESCE(p.phone, '') AS phone,
                   COALESCE(p.district, '') AS district, COALESCE(p.target_sessions, 0) AS target_sessions,
                   (SELECT COUNT(*) FROM clinical_visits v WHERE v.patient_pin = p.pin) AS visits,
                   (SELECT COALESCE(SUM(v.amount), 0) FROM clinical_visits v WHERE v.patient_pin = p.pin) AS billed
            FROM clinical_patients p ORDER BY p.name COLLATE NOCASE
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def staff(service_type: str = "") -> list[dict[str, Any]]:
    """Staff of one service (or everyone). Includes people who exist only in the clinical staff table, so nobody who
    can be assigned to a visit is missing from the lists."""
    conn = db.get_connection()
    try:
        q = ("SELECT id, name, COALESCE(position, '') AS position, "
             "COALESCE(service_type, '') AS service_type FROM hc_staff_master")
        params: list[Any] = []
        if service_type:
            q += " WHERE service_type = ?"
            params.append(service_type)
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
        q2 = ("SELECT s.id, s.name, COALESCE(s.role_title, '') AS position, COALESCE(s.service_type, '') AS service_type "
              "FROM clinical_staff s WHERE NOT EXISTS (SELECT 1 FROM hc_staff_master m WHERE m.id = s.id)")
        params2: list[Any] = []
        if service_type:
            q2 += " AND s.service_type = ?"
            params2.append(service_type)
        rows += [dict(r) for r in conn.execute(q2, params2).fetchall()]
        rows = [r for r in rows if "UNASSIGNED" not in str(r["id"]).upper() and str(r["id"]) not in ("", "0")]
        rows.sort(key=lambda r: str(r["name"]).casefold())
        return rows
    finally:
        conn.close()


def staff_for_picker(service_type: str = "") -> list[dict[str, Any]]:
    """Every staff member for a clinician drop-down: the people of the visit's own service first, then everyone else
    (each marked with their service), so nobody is missing when the roster does not match the service."""
    everyone = staff("")
    mine = [r for r in everyone if r["service_type"] == service_type] if service_type else everyone
    others = [r for r in everyone if r not in mine]
    for r in others:
        r["other_service"] = True
    return mine + others


def requests(status: str, service_type: str = "", search: str = "", limit: int = 2000) -> list[dict[str, Any]]:
    return db.list_requests(status=status, service_type=service_type or None, search=search or None, limit=limit)


def prelist(service_type: str) -> list[dict[str, Any]]:
    data = db.get_service_prelist(service_type)
    starred = {s["code"] for s in data.get("starred", [])}
    items = data.get("all_services", [])
    # Starred services first, then alphabetical.
    return sorted(items, key=lambda s: (s["code"] not in starred, str(s.get("name", "")).lower()))


def not_done_reasons() -> list[str]:
    return [r["reason_text"] for r in db.get_not_done_reasons()]


def counts() -> dict[str, int]:
    conn = db.get_connection()
    try:
        out = {}
        for status in ("new", "arranging", "done", "not_done"):
            out[status] = conn.execute("SELECT COUNT(*) FROM hc_requests WHERE status = ?", (status,)).fetchone()[0]
        out["patients"] = conn.execute("SELECT COUNT(*) FROM clinical_patients").fetchone()[0]
        return out
    finally:
        conn.close()


def money(value: Any) -> str:
    try:
        return f"{float(value or 0):,.2f}"
    except (TypeError, ValueError):
        return "0.00"
