"""Data access for the native UI. Thin wrappers over the existing db_* modules.

The UI never touches SQL directly except for the small read-only list queries
below; all writes go through the same functions the web build used, so business
rules (Done requires staff/date/receipt, duplicate checks, audit log) are shared.
"""

from __future__ import annotations

from typing import Any

import db
import reports_queries
import service_categories
from db_visits import HOMECARE_SERVICES

SERVICE_ORDER = ["physio", "nursing", "extended", "doctor", "lab", "radiology", "emergency"]
# Staff whose own service also covers another one (shift nurses and nurse aids come from Nursing)
STAFF_POOL = {"extended": ("extended", "nursing")}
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
    pool = STAFF_POOL.get(service_type, (service_type,))
    mine = [r for r in everyone if r["service_type"] in pool] if service_type else everyone
    others = [r for r in everyone if r not in mine]
    for r in others:
        r["other_service"] = True
    return mine + others


def _staff_name_map() -> dict[str, str]:
    names = {str(r["id"]): str(r["name"]) for r in _rows("SELECT id, name FROM clinical_staff")}
    names.update({str(r["id"]): str(r["name"]) for r in _rows("SELECT id, name FROM hc_staff_master")})
    return names


def _extra_ids(raw: Any) -> list[str]:
    import json
    if isinstance(raw, list):
        return [str(x.get("id") if isinstance(x, dict) else x).strip() for x in raw if x]
    try:
        val = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [str(x).strip() for x in val if str(x).strip()] if isinstance(val, list) else []


def with_all_staff(rows: list[dict[str, Any]], name_key: str = "staff_name", extra_key: str = "additional_staff_ids",
                   out_key: str = "all_staff") -> list[dict[str, Any]]:
    """Add out_key = the clinician plus everyone else on the visit ('Hanan Aly + Sherine Abdelrahman')."""
    names: dict[str, str] | None = None
    for r in rows:
        extra = _extra_ids(r.get(extra_key))
        if extra and names is None:
            names = _staff_name_map()
        first = str(r.get(name_key) or "").strip()
        everyone = ([first] if first else []) + [(names or {}).get(i, i) for i in extra]
        r[out_key] = " + ".join(dict.fromkeys(everyone))
    return rows


def all_staff(name: Any, row: dict[str, Any]) -> str:
    """Clinician plus additional staff of one row (uses 'additional_staff_list' when the row has it)."""
    if row.get("additional_staff_list"):
        names = ([str(name)] if name else []) + [str(s.get("name") or s.get("id")) for s in row["additional_staff_list"] if s]
        return " + ".join(dict.fromkeys(names)) or "—"
    return with_all_staff([{"staff_name": name, "additional_staff_ids": row.get("additional_staff_ids")}])[0]["all_staff"] or "—"


def visit_amount(row: dict[str, Any]) -> tuple[float, bool]:
    """The amount a request stands for: its own total, else the standard price of one visit of its service
    (the second value is True when it is that estimate)."""
    total = float(row.get("total_amount") or 0)
    if total > 0:
        return total, False
    from db_visits import DEFAULT_SGH_CODE_BY_SERVICE
    from sgh_master_catalog import SGH_2026_PRICE_LIST_BY_CODE
    code = (DEFAULT_SGH_CODE_BY_SERVICE.get(str(row.get("service_type") or "")) or ("", ""))[0]
    return float((SGH_2026_PRICE_LIST_BY_CODE.get(code) or {}).get("cash_26") or 0), True


def category_of(code: str) -> str:
    """The price-list sub-category of a service code ('' when unknown)."""
    return service_categories.category_name(code)


def visit_type(code: str) -> str:
    """Short name of what was done ('Short Nursing Visit (2 Hours) + IV Fluid Infusion Bottle')."""
    from sgh_master_catalog import SGH_2026_PRICE_LIST_BY_CODE as cat
    import re
    names = []
    for c in service_categories.split_codes(code):
        item = cat.get(c)
        n = str((item or {}).get("smart_name") or (item or {}).get("name") or c)
        n = re.sub(r"^\s*home\s*care\s+", "", n, flags=re.I)
        n = re.sub(r"\s*•\s*\d+\s+(Visits|Shifts|Days) Included", "", n)
        names.append(n.strip())
    return " + ".join(names)


def _ar_count(n: int, one: str, two: str, few: str, many: str) -> str:
    """Arabic number agreement: 1 'ساعة', 2 'ساعتان', 3-10 '3 ساعات', 11+ '12 ساعة'."""
    return one if n == 1 else two if n == 2 else f"{n} {few}" if 3 <= n <= 10 else f"{n} {many}"


def _service_detail_ar(code: str, units: int) -> str:
    """The Arabic sub-category: price-list category and item names in Arabic, Extended Care in words."""
    from . import i18n
    sc = service_categories
    cat = sc.CATEGORY_NAMES_AR.get(sc.category_key(code), "")
    ext = sc.extended_info(code)
    bits: tuple[str, ...]
    if ext:
        role = sc.ROLE_AR.get(ext["role"], ext["role"])
        hours = int(ext["hours"] or 0)
        label = (f"{role} {_ar_count(hours, 'ساعة', 'ساعتان', 'ساعات', 'ساعة')}"
                 if hours and ext["role"] not in ("Short nursing care", "Extra hour") else role)
        weeks = int(ext["weeks"] or 0)
        plan = ("باقة " + _ar_count(weeks, "أسبوع", "أسبوعين", "أسابيع", "أسبوعاً")) if weeks else i18n.translate(ext["plan"], "ar")
        many = _ar_count(units, "", "ورديتان", "ورديات", "وردية") if units > 1 else ""
        bits = (cat, label, plan, i18n.translate("Foreign", "ar") if ext["origin"] == "Foreign" else "",
                i18n.translate(ext["setting"], "ar") if ext["setting"] != "Home" else "", many)
    else:
        names = [sc.CODE_ARABIC.get(c) or visit_type(c) for c in sc.split_codes(code)]
        bits = (cat, " + ".join(n for n in names if n), f"x{units}" if units > 1 else "")
    return "  ·  ".join(b for b in bits if b)


def service_detail(code: str, units: int = 1) -> str:
    """Sub-category and the type of visit, in the interface language: 'Nursing Procedures · Short Nursing Visit
    (2 Hours)', 'Extended Care · Nurse aid 8h · 4-week package · 2 shifts' (Arabic: from the price list's Arabic)."""
    from . import i18n
    if i18n.is_rtl():
        return _service_detail_ar(code, units)
    cat = service_categories.category_name(code)
    ext = service_categories.extended_info(code)
    many = f"{units} shifts" if ext and units > 1 else (f"x{units}" if units > 1 else "")
    bits: tuple[str, ...]
    if ext:
        bits = (cat, ext["label"], ext["plan"], ext["origin"] if ext["origin"] == "Foreign" else "",
                ext["setting"] if ext["setting"] != "Home" else "", many)
    else:
        bits = (cat, visit_type(code), many)
    return "  ·  ".join(b for b in bits if b)


def detail_for_list(code: str, service_type: str, units: int = 1) -> str:
    """service_detail without a leading category that only repeats the service ("Extended Care · ...")."""
    from . import i18n
    text = service_detail(code, units)
    head, sep, rest = text.partition("  ·  ")
    names = (service_name(service_type), str((HOMECARE_SERVICES.get(service_type) or {}).get("name", "")))
    if sep and head.strip().casefold() in {n.casefold() for n in names} | {i18n.tr(n).casefold() for n in names if n}:
        return rest
    return text


def categories_for(service_type: str) -> list[tuple[str, str]]:
    """(key, name) of the price-list sub-categories that have codes in one service, in price-list order."""
    keys = {r["category"] for r in _rows("SELECT DISTINCT COALESCE(category, '') AS category FROM hc_service_catalog "
                                         "WHERE service_type = ?", (service_type,)) if r["category"]}
    return [(k, n) for k, n, _a, _d in service_categories.CATEGORIES if k in keys]


def requests(status: str, service_type: str = "", search: str = "", limit: int = 2000) -> list[dict[str, Any]]:
    rows = db.list_requests(status=status, service_type=service_type or None, search=search or None, limit=limit)
    for r in rows:
        code = r.get("main_service_code") or ""
        r["category"] = service_categories.category_name(code)
        r["service_detail"] = detail_for_list(code, str(r.get("service_type") or ""), int(r.get("visit_units") or 1))
    # Newest first by the date people look for (imported records share one entry time, so that order looked random);
    # the sort is stable, so records of the same day keep the newest-entered first.
    if status == "done":
        rows.sort(key=lambda r: (str(r.get("scheduled_at") or "")[:10], str(r.get("scheduled_time") or "")), reverse=True)
    elif status == "not_done":
        rows.sort(key=lambda r: str(r.get("received_at") or "")[:10], reverse=True)
    return rows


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


# ---- small read-only lookups used by screens and dialogs -----------------------------------------------------
def _rows(sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
    conn = db.get_connection()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def patient_row(pin: str) -> dict[str, Any]:
    rows = _rows("SELECT pin, name, COALESCE(name_ar,'') AS name_ar, COALESCE(phone,'') AS phone, "
                 "COALESCE(district,'') AS district, COALESCE(target_sessions,0) AS target_sessions "
                 "FROM clinical_patients WHERE pin = ?", (str(pin or "").strip(),))
    return rows[0] if rows else {}


def pins_starting_with(prefix: str) -> set[str]:
    return {r["pin"] for r in _rows("SELECT pin FROM clinical_patients WHERE pin LIKE ?", (prefix + "%",))}


def patient_summary(pin: str) -> dict[str, Any]:
    """Record plus a short history (visits, last visit, unpaid, open requests) for the new-request card."""
    p = patient_row(pin)
    if not p:
        return {}
    v = _rows("SELECT COUNT(*) n, MAX(visit_date) last, COALESCE(SUM(remaining_amount),0) rem "
              "FROM clinical_visits WHERE patient_pin = ?", (pin,))[0]
    r = _rows("SELECT COUNT(*) n FROM hc_requests WHERE patient_pin = ? AND status IN ('received','arranging')", (pin,))[0]
    return {**p, "visits": v["n"], "last": v["last"] or "", "unpaid": v["rem"], "open_requests": r["n"]}


def patient_visits(pin: str, limit: int = 500) -> list[dict[str, Any]]:
    """One patient's visits, newest first, with every staff member and the type of visit."""
    rows = _rows(
        "SELECT v.id, v.visit_date, v.service_type, COALESCE(v.service_code, '') AS service_code, v.doctor_id, "
        "COALESCE(sm.name, cs.name, v.doctor_id) AS staff_name, COALESCE(v.additional_staff_ids, '[]') AS additional_staff_ids, "
        "v.receipt_number, v.amount, v.amount_paid, v.remaining_amount, v.request_id, v.patient_pin, "
        "MAX(1, COALESCE(v.units, 1)) AS units FROM clinical_visits v "
        "LEFT JOIN hc_staff_master sm ON sm.id = v.doctor_id LEFT JOIN clinical_staff cs ON cs.id = v.doctor_id "
        "WHERE v.patient_pin = ? ORDER BY v.visit_date DESC, v.id DESC LIMIT ?", (str(pin), int(limit)))
    for r in rows:
        r["service_detail"] = detail_for_list(r["service_code"], str(r["service_type"] or ""), int(r["units"] or 1))
    return rows


def patient_open_requests(pin: str) -> list[dict[str, Any]]:
    """One patient's requests that are still open (queue or in arrangement), soonest first."""
    rows = _rows(
        "SELECT r.id, r.status, r.service_type, r.scheduled_at, r.scheduled_time, r.total_amount, r.patient_pin, "
        "COALESCE(sm.name, cs.name, '') AS staff_name, COALESCE(r.additional_staff_ids, '[]') AS additional_staff_ids "
        "FROM hc_requests r LEFT JOIN hc_staff_master sm ON sm.id = r.assigned_staff_id "
        "LEFT JOIN clinical_staff cs ON cs.id = r.assigned_staff_id "
        "WHERE r.patient_pin = ? AND r.status IN ('new', 'received', 'arranging') "
        "ORDER BY COALESCE(NULLIF(r.scheduled_at, ''), '9999'), COALESCE(r.scheduled_time, ''), r.id", (str(pin),))
    return rows


def scheduled_visits(day: str, staff_id: str = "") -> list[dict[str, Any]]:
    """Requests in Arrangement on one day (optionally one clinician), in visit-time order."""
    q = ("SELECT r.id, r.patient_pin, p.name AS patient_name, COALESCE(p.district, '') AS district, r.service_type, "
         "r.scheduled_time, r.assigned_staff_id FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin "
         "WHERE r.status = 'arranging' AND substr(r.scheduled_at, 1, 10) = ?")
    params: list[Any] = [day]
    if staff_id:                                     # main clinician or one of the other staff on the visit
        q += " AND " + reports_queries.staff_match("r.assigned_staff_id", "r.additional_staff_ids")
        params += [str(staff_id), str(staff_id)]
    q += " ORDER BY COALESCE(NULLIF(r.scheduled_time, ''), '99:99'), r.id"
    return _rows(q, params)


def visits_for_merge(pin: str | None, text: str = "") -> list[dict[str, Any]]:
    """Visits a request could be merged with: one patient's (pin) or everyone's, optionally filtered by text."""
    q = ("SELECT v.id, v.visit_date, v.patient_pin, p.name AS patient_name, v.service_type, "
         "COALESCE(sm.name, cs.name, v.doctor_id) AS staff_name, v.receipt_number, v.amount, "
         "COALESCE(v.additional_staff_ids, '[]') AS additional_staff_ids, "
         "COALESCE((SELECT GROUP_CONCAT(r.id) FROM hc_requests r WHERE r.visit_id = v.id), '') AS linked "
         "FROM clinical_visits v LEFT JOIN clinical_patients p ON p.pin = v.patient_pin "
         "LEFT JOIN hc_staff_master sm ON sm.id = v.doctor_id LEFT JOIN clinical_staff cs ON cs.id = v.doctor_id WHERE 1=1")
    params: list[Any] = []
    if pin:
        q += " AND v.patient_pin = ?"
        params.append(pin)
    if text.strip():
        like = f"%{text.strip().lower()}%"
        q += (" AND (LOWER(v.receipt_number) LIKE ? OR v.visit_date LIKE ? OR LOWER(COALESCE(p.name,'')) LIKE ? "
              "OR LOWER(COALESCE(sm.name, cs.name, '')) LIKE ?)")
        params += [like] * 4
    q += " ORDER BY v.visit_date DESC, v.id DESC LIMIT 300"
    return _rows(q, params)


def staff_directory() -> list[dict[str, Any]]:
    """The Staff directory: the master list plus people known only from the clinical staff table."""
    rows = _rows("SELECT id, name, COALESCE(arabic_name,'') AS arabic_name, COALESCE(position,'') AS position, "
                 "COALESCE(department,'') AS department, COALESCE(service_type,'') AS service_type FROM hc_staff_master")
    known = {r["id"] for r in rows}
    rows += [{**r, "arabic_name": "", "department": ""} for r in staff("") if r["id"] not in known]
    rows.sort(key=lambda r: str(r["name"]).casefold())
    return rows


def request_total() -> int:
    return int(_rows("SELECT COUNT(*) AS n FROM hc_requests")[0]["n"])


def audit_actions() -> list[str]:
    """The action codes present in the audit log (for the Audit tab filter)."""
    return [r["action"] for r in _rows("SELECT DISTINCT action FROM hc_request_events WHERE COALESCE(action, '') <> '' "
                                       "ORDER BY action")]
