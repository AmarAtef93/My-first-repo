"""Shared operational queries reused by Reports, Notifications, and Staff Workload."""

from __future__ import annotations

import datetime
import sqlite3
from typing import Any

import db_core


def staff_match(main_col: str, extra_col: str) -> str:
    """SQL condition (one ? placeholder used twice -> pass the staff ID twice): the staff member is the main clinician
    or one of the other staff on the record (`additional_staff_ids`, a JSON list), e.g. the second nurse of a
    combined day. Callers add `[staff_id, staff_id]` to their parameters."""
    return (f"({main_col} = ? OR EXISTS (SELECT 1 FROM json_each(CASE WHEN json_valid({extra_col}) THEN {extra_col} "
            f"ELSE '[]' END) WHERE CAST(json_each.value AS TEXT) = ?))")


def _visit_filters(date_from: str = "", date_to: str = "", service_type: str = "",
                   staff_id: str = "", alias: str = "v") -> tuple[str, list[Any]]:
    """SQL fragments (starting with ' AND ') restricting clinical_visits to a period, service and clinician."""
    sql, params = "", []
    if date_from:
        sql += f" AND {alias}.visit_date >= ?"
        params.append(date_from)
    if date_to:
        sql += f" AND {alias}.visit_date <= ?"
        params.append(date_to)
    if service_type:
        sql += f" AND {alias}.service_type = ?"
        params.append(service_type)
    if staff_id:
        sql += " AND " + staff_match(f"{alias}.doctor_id", f"{alias}.additional_staff_ids")
        params += [str(staff_id), str(staff_id)]
    return sql, params


def get_unpaid_balances(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                        service_type: str = "", staff_id: str = "") -> list[dict[str, Any]]:
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = _visit_filters(date_from, date_to, service_type, staff_id)
        rows = conn.execute(f"""
            SELECT v.id AS visit_id, v.patient_pin, COALESCE(p.name, '') AS patient_name,
                   COALESCE(p.name_ar, '') AS patient_name_ar, v.visit_date,
                   v.service_type, v.service_code, v.amount, v.amount_paid, v.remaining_amount,
                   v.payment_method, v.receipt_number, v.doctor_id AS staff_id
            FROM clinical_visits v
            LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
            WHERE COALESCE(v.remaining_amount, 0) > 0.01{extra}
            ORDER BY v.remaining_amount DESC, v.visit_date DESC
        """, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_overdue_visits(conn: sqlite3.Connection | None = None, today_str: str | None = None,
                       service_type: str = "", staff_id: str = "") -> list[dict[str, Any]]:
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    today = today_str or datetime.date.today().strftime("%Y-%m-%d")
    extra, xparams = "", []
    if service_type:
        extra += " AND r.service_type = ?"
        xparams.append(service_type)
    if staff_id:
        extra += " AND " + staff_match("r.assigned_staff_id", "r.additional_staff_ids")
        xparams += [str(staff_id), str(staff_id)]
    try:
        rows = conn.execute(f"""
            SELECT r.id AS request_id, r.patient_pin, COALESCE(p.name, '') AS patient_name,
                   r.service_type, r.status, r.scheduled_at, r.assigned_staff_id,
                   COALESCE(s.name, '') AS staff_name, COALESCE(r.additional_staff_ids, '[]') AS additional_staff_ids
            FROM hc_requests r
            LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
            LEFT JOIN clinical_staff s ON s.id = r.assigned_staff_id
            WHERE r.status IN ('new', 'received', 'arranging')
              AND TRIM(COALESCE(r.scheduled_at, '')) != ''
              AND substr(r.scheduled_at, 1, 10) < ?{extra}
            ORDER BY r.scheduled_at ASC
        """, [today, *xparams]).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_revenue_summary(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                        service_type: str = "", staff_id: str = "") -> dict[str, Any]:
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if date_from:
            clauses.append("visit_date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("visit_date <= ?")
            params.append(date_to)
        if service_type:
            clauses.append("service_type = ?")
            params.append(service_type)
        if staff_id:
            clauses.append(staff_match("doctor_id", "additional_staff_ids"))
            params += [str(staff_id), str(staff_id)]
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""

        by_service = [
            dict(r) for r in conn.execute(f"""
                SELECT service_type, COUNT(*) AS visits,
                       ROUND(SUM(COALESCE(amount, 0)), 2) AS total_amount,
                       ROUND(SUM(COALESCE(amount_paid, 0)), 2) AS total_paid,
                       ROUND(SUM(COALESCE(remaining_amount, 0)), 2) AS total_remaining
                FROM clinical_visits {where_sql}
                GROUP BY service_type
                ORDER BY total_amount DESC
            """, params).fetchall()
        ]
        by_payment = [
            dict(r) for r in conn.execute(f"""
                SELECT COALESCE(NULLIF(TRIM(payment_method), ''), 'Unspecified') AS payment_method,
                       COUNT(*) AS visits,
                       ROUND(SUM(COALESCE(amount_paid, 0)), 2) AS total_paid
                FROM clinical_visits {where_sql}
                GROUP BY payment_method
                ORDER BY total_paid DESC
            """, params).fetchall()
        ]
        totals = dict(conn.execute(f"""
            SELECT COUNT(*) AS total_visits,
                   ROUND(SUM(COALESCE(amount, 0)), 2) AS total_amount,
                   ROUND(SUM(COALESCE(amount_paid, 0)), 2) AS total_paid,
                   ROUND(SUM(COALESCE(remaining_amount, 0)), 2) AS total_remaining
            FROM clinical_visits {where_sql}
        """, params).fetchone())
        return {"totals": totals, "by_service": by_service, "by_payment_method": by_payment}
    finally:
        if owns:
            conn.close()


def get_daily_schedule(conn: sqlite3.Connection | None = None, date_str: str = "",
                       service_type: str = "", staff_id: str = "") -> list[dict[str, Any]]:
    """Printable view of Ongoing Arrangement requests."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        params: list[Any] = []
        date_filter = ""
        if date_str:
            date_filter = "AND substr(r.scheduled_at, 1, 10) = ?"
            params.append(date_str.strip())
        if service_type:
            date_filter += " AND r.service_type = ?"
            params.append(service_type)
        if staff_id:
            date_filter += " AND " + staff_match("r.assigned_staff_id", "r.additional_staff_ids")
            params += [str(staff_id), str(staff_id)]
        rows = conn.execute(f"""
            SELECT r.id AS request_id, r.patient_pin, COALESCE(p.name, '') AS patient_name,
                   COALESCE(p.name_ar, '') AS patient_name_ar, COALESCE(p.district, '') AS district,
                   r.service_type, r.priority, r.scheduled_at, r.scheduled_time, r.assigned_staff_id, r.status,
                   COALESCE(sm.name, s.name, '') AS staff_name, r.total_amount, r.payment_method, r.receipt_number,
                   COALESCE(r.additional_staff_ids, '[]') AS additional_staff_ids
            FROM hc_requests r
            LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
            LEFT JOIN hc_staff_master sm ON sm.id = r.assigned_staff_id
            LEFT JOIN clinical_staff s ON s.id = r.assigned_staff_id
            WHERE r.status = 'arranging' {date_filter}
            ORDER BY r.scheduled_at ASC, r.scheduled_time ASC, r.id ASC
        """, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_notifications_summary(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Reuses shared queries for Dashboard notifications and badge counts."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        overdue = get_overdue_visits(conn=conn)
        unpaid = get_unpaid_balances(conn=conn)
        nearing_target = [
            dict(r) for r in conn.execute("""
                SELECT v.patient_pin, COALESCE(p.name, '') AS patient_name,
                       v.service_type, MAX(v.package_seq) AS completed_sessions,
                       MAX(v.package_total_sessions) AS package_total
                FROM clinical_visits v
                LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
                WHERE COALESCE(v.package_total_sessions, 0) > 1
                GROUP BY v.patient_pin, v.package_id
                HAVING (MAX(v.package_total_sessions) - MAX(v.package_seq)) BETWEEN 1 AND 2
            """).fetchall()
        ]
        return {
            "overdue_count": len(overdue),
            "unpaid_count": len(unpaid),
            "nearing_target_count": len(nearing_target),
            "total_alerts": len(overdue) + len(nearing_target),
            "overdue_visits": overdue[:25],
            "nearing_target": nearing_target[:25],
            "unpaid_balances": unpaid[:25],
        }
    finally:
        if owns:
            conn.close()


def get_staff_workload(conn: sqlite3.Connection | None = None, group_by: str = "day") -> list[dict[str, Any]]:
    """Visits per clinician by day or week with visit IDs for click-through."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    period_expr = "strftime('%Y-W%W', v.visit_date)" if group_by == "week" else "v.visit_date"
    try:
        rows = conn.execute(f"""
            SELECT {period_expr} AS period,
                   v.doctor_id AS staff_id,
                   COALESCE(s.name, 'Clinician #' || v.doctor_id) AS staff_name,
                   v.service_type,
                   COUNT(*) AS visit_count,
                   GROUP_CONCAT(v.id) AS visit_ids
            FROM clinical_visits v
            LEFT JOIN clinical_staff s ON s.id = v.doctor_id
            WHERE TRIM(COALESCE(v.visit_date, '')) != ''
            GROUP BY period, v.doctor_id, v.service_type
            ORDER BY period DESC, visit_count DESC
            LIMIT 200
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_request_counts(conn: sqlite3.Connection | None = None, service_type: str = "", staff_id: str = "") -> dict[str, int]:
    """Current queue sizes (not period based): requests waiting, in arrangement."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = "", []
        if service_type:
            extra += " AND service_type = ?"
            params.append(service_type)
        if staff_id:
            extra += " AND " + staff_match("assigned_staff_id", "additional_staff_ids")
            params += [str(staff_id), str(staff_id)]
        out = {}
        for status in ("new", "arranging"):
            out[status] = conn.execute(
                f"SELECT COUNT(*) FROM hc_requests WHERE status = ?{extra}", [status, *params]).fetchone()[0]
        return out
    finally:
        if owns:
            conn.close()


def get_nearing_target(conn: sqlite3.Connection | None = None, service_type: str = "", staff_id: str = "") -> list[dict[str, Any]]:
    """Packages with 1-2 sessions left."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = _visit_filters("", "", service_type, staff_id)
        rows = conn.execute(f"""
            SELECT v.patient_pin, COALESCE(p.name, '') AS patient_name, v.service_type,
                   MAX(v.package_seq) AS completed_sessions, MAX(v.package_total_sessions) AS package_total
            FROM clinical_visits v
            LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
            WHERE COALESCE(v.package_total_sessions, 0) > 1{extra}
            GROUP BY v.patient_pin, v.package_id
            HAVING (MAX(v.package_total_sessions) - MAX(v.package_seq)) BETWEEN 1 AND 2
        """, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_visit_trend(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                    service_type: str = "", staff_id: str = "") -> dict[str, Any]:
    """Visits and billed amount per day / week / month, with empty buckets filled in.

    The bucket size follows the span: up to 31 days -> day, up to 180 days -> week (Monday), else month.
    """
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = _visit_filters(date_from, date_to, service_type, staff_id)
        base = conn.execute(
            f"SELECT MIN(visit_date), MAX(visit_date) FROM clinical_visits v "
            f"WHERE TRIM(COALESCE(v.visit_date,'')) <> ''{extra}", params).fetchone()
        lo = date_from or (base[0] or "")
        hi = date_to or (base[1] or "")
        if not lo or not hi:
            return {"bucket": "day", "points": []}
        d0, d1 = datetime.date.fromisoformat(lo[:10]), datetime.date.fromisoformat(hi[:10])
        span = (d1 - d0).days + 1
        bucket = "day" if span <= 31 else ("week" if span <= 180 else "month")
        if bucket == "day":
            key_sql = "v.visit_date"
        elif bucket == "week":
            key_sql = "date(v.visit_date, '-' || ((CAST(strftime('%w', v.visit_date) AS INTEGER) + 6) % 7) || ' days')"
        else:
            key_sql = "substr(v.visit_date, 1, 7)"
        rows = conn.execute(f"""
            SELECT {key_sql} AS k, COUNT(*) AS visits, ROUND(SUM(COALESCE(v.amount, 0)), 2) AS amount
            FROM clinical_visits v
            WHERE TRIM(COALESCE(v.visit_date,'')) <> ''{extra}
            GROUP BY k
        """, params).fetchall()
        got = {r["k"]: (int(r["visits"]), float(r["amount"] or 0)) for r in rows}

        keys: list[str] = []
        if bucket == "day":
            d = d0
            while d <= d1:
                keys.append(d.isoformat())
                d += datetime.timedelta(days=1)
        elif bucket == "week":
            d = d0 - datetime.timedelta(days=d0.weekday())
            while d <= d1:
                keys.append(d.isoformat())
                d += datetime.timedelta(days=7)
        else:
            y, m = d0.year, d0.month
            while (y, m) <= (d1.year, d1.month):
                keys.append(f"{y:04d}-{m:02d}")
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        points = [{"key": k, "visits": got.get(k, (0, 0.0))[0], "amount": got.get(k, (0, 0.0))[1]} for k in keys]
        return {"bucket": bucket, "points": points}
    finally:
        if owns:
            conn.close()


def get_clinician_summary(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                          service_type: str = "", staff_id: str = "", limit: int = 10) -> list[dict[str, Any]]:
    """Visits and billed amount per clinician in a period (busiest first)."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = _visit_filters(date_from, date_to, service_type, staff_id)
        rows = conn.execute(f"""
            SELECT v.doctor_id AS staff_id,
                   COALESCE(NULLIF(m.name, ''), NULLIF(s.name, ''), 'Unassigned') AS staff_name,
                   COUNT(*) AS visits, ROUND(SUM(COALESCE(v.amount, 0)), 2) AS amount
            FROM clinical_visits v
            LEFT JOIN hc_staff_master m ON m.id = v.doctor_id
            LEFT JOIN clinical_staff s ON s.id = v.doctor_id
            WHERE 1=1{extra}
            GROUP BY v.doctor_id
            ORDER BY visits DESC, amount DESC
            LIMIT ?
        """, [*params, int(limit)]).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def list_visit_clinicians(conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    """Clinicians who have at least one visit, for the dashboard filter."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        # main clinicians and the other staff on visits (e.g. the second nurse of a combined day)
        rows = conn.execute("""
            WITH worked(staff_id) AS (
                SELECT doctor_id FROM clinical_visits
                UNION ALL
                SELECT CAST(j.value AS TEXT) FROM clinical_visits v,
                       json_each(CASE WHEN json_valid(v.additional_staff_ids) THEN v.additional_staff_ids ELSE '[]' END) j)
            SELECT w.staff_id,
                   COALESCE(NULLIF(m.name, ''), NULLIF(s.name, ''), w.staff_id) AS staff_name, COUNT(*) AS visits
            FROM worked w
            LEFT JOIN hc_staff_master m ON m.id = w.staff_id
            LEFT JOIN clinical_staff s ON s.id = w.staff_id
            WHERE TRIM(COALESCE(w.staff_id, '')) <> ''
            GROUP BY w.staff_id ORDER BY staff_name COLLATE NOCASE
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_not_done_summary(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                         service_type: str = "", staff_id: str = "") -> dict[str, Any]:
    """Not-done requests in a period (by requested date): total, value, and a breakdown by reason and service."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        where, params = "WHERE r.status = 'not_done'", []
        if date_from:
            where += " AND substr(r.received_at, 1, 10) >= ?"
            params.append(date_from)
        if date_to:
            where += " AND substr(r.received_at, 1, 10) <= ?"
            params.append(date_to)
        if service_type:
            where += " AND r.service_type = ?"
            params.append(service_type)
        if staff_id:
            where += " AND " + staff_match("r.assigned_staff_id", "r.additional_staff_ids")
            params += [str(staff_id), str(staff_id)]
        total = conn.execute(
            f"SELECT COUNT(*), ROUND(COALESCE(SUM(r.total_amount), 0), 2) FROM hc_requests r {where}", params).fetchone()
        by_reason = [dict(x) for x in conn.execute(f"""
            SELECT COALESCE(NULLIF(TRIM(r.not_done_reason), ''), 'Not recorded') AS reason,
                   COALESCE(c.category, '') AS category, COUNT(*) AS count,
                   ROUND(COALESCE(SUM(r.total_amount), 0), 2) AS amount
            FROM hc_requests r LEFT JOIN hc_not_done_reasons c ON c.reason_text = r.not_done_reason
            {where} GROUP BY reason ORDER BY count DESC, reason""", params).fetchall()]
        by_service = [dict(x) for x in conn.execute(f"""
            SELECT r.service_type, COUNT(*) AS count FROM hc_requests r {where}
            GROUP BY r.service_type ORDER BY count DESC""", params).fetchall()]
        n = int(total[0] or 0)
        for g in by_reason:
            g["share"] = round(100.0 * g["count"] / n, 1) if n else 0.0
        return {"count": n, "amount": float(total[1] or 0), "by_reason": by_reason, "by_service": by_service}
    finally:
        if owns:
            conn.close()


def get_category_summary(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                         service_type: str = "", staff_id: str = "") -> list[dict[str, Any]]:
    """Visits per service and price-list sub-category (from the visit's service code) in a period."""
    import service_categories as sc
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = _visit_filters(date_from, date_to, service_type, staff_id)
        rows = conn.execute(f"""
            SELECT v.service_type, COALESCE(v.service_code, '') AS service_code, v.patient_pin,
                   COALESCE(v.amount, 0) AS amount, COALESCE(v.remaining_amount, 0) AS remaining
            FROM clinical_visits v WHERE 1=1{extra}""", params).fetchall()
    finally:
        if owns:
            conn.close()
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    order = {k: i for i, (k, *_r) in enumerate(sc.CATEGORIES)}
    for r in rows:
        key = sc.category_key(r["service_code"])
        g = groups.setdefault((r["service_type"], key), {
            "service_type": r["service_type"], "category_key": key,
            "category": sc.CATEGORY_NAMES.get(key, "Not in price list"), "visits": 0, "patients": set(),
            "total_amount": 0.0, "total_remaining": 0.0})
        g["visits"] += 1
        g["patients"].add(r["patient_pin"])
        g["total_amount"] += float(r["amount"] or 0)
        g["total_remaining"] += float(r["remaining"] or 0)
    out = []
    for g in groups.values():
        g["patients"] = len(g["patients"])
        g["total_amount"] = round(g["total_amount"], 2)
        g["total_remaining"] = round(g["total_remaining"], 2)
        out.append(g)
    out.sort(key=lambda g: (-g["total_amount"], order.get(g["category_key"], 99)))
    return out


def get_extended_summary(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                         staff_id: str = "") -> dict[str, Any]:
    """Extended Care in a period: shifts, care hours, patients, packages, and a line per item (role, hours, plan)."""
    import service_categories as sc
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = _visit_filters(date_from, date_to, sc.EXTENDED, staff_id)
        rows = conn.execute(f"""
            SELECT v.id, v.patient_pin, COALESCE(p.name, v.patient_pin) AS patient_name, v.visit_date,
                   COALESCE(v.service_code, '') AS service_code, COALESCE(v.amount, 0) AS amount,
                   COALESCE(v.amount_paid, 0) AS paid, COALESCE(v.remaining_amount, 0) AS remaining,
                   COALESCE(v.package_id, '') AS package_id, COALESCE(v.package_seq, 0) AS package_seq,
                   COALESCE(v.package_total_sessions, 0) AS package_total, MAX(1, COALESCE(v.units, 1)) AS units
            FROM clinical_visits v LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
            WHERE 1=1{extra} ORDER BY v.visit_date""", params).fetchall()
    finally:
        if owns:
            conn.close()
    items: dict[str, dict[str, Any]] = {}
    patients: dict[str, dict[str, Any]] = {}
    packages: dict[str, dict[str, Any]] = {}
    totals = {"shifts": 0, "hours": 0, "amount": 0.0, "paid": 0.0, "remaining": 0.0, "foreign": 0, "in_hospital": 0}
    for r in rows:
        info = sc.extended_info(r["service_code"]) or {"label": "Other", "plan": "", "hours": 0, "origin": "Local",
                                                       "setting": "Home", "role": "Other", "code": r["service_code"]}
        units = int(r["units"] or 1)
        hours = int(info["hours"] or 0) * units
        totals["shifts"] += units
        totals["hours"] += hours
        totals["amount"] += float(r["amount"])
        totals["paid"] += float(r["paid"])
        totals["remaining"] += float(r["remaining"])
        totals["foreign"] += info["origin"] == "Foreign"
        totals["in_hospital"] += info["setting"] == "In hospital"
        it = items.setdefault(info["code"], {"code": info["code"], "item": info["label"], "plan": info["plan"],
                                             "origin": info["origin"], "setting": info["setting"], "shifts": 0,
                                             "hours": 0, "patients": set(), "amount": 0.0})
        it["shifts"] += units
        it["hours"] += hours
        it["patients"].add(r["patient_pin"])
        it["amount"] += float(r["amount"])
        pt = patients.setdefault(r["patient_pin"], {"patient_pin": r["patient_pin"], "patient_name": r["patient_name"],
                                                    "shifts": 0, "hours": 0, "amount": 0.0, "remaining": 0.0,
                                                    "first": r["visit_date"], "last": r["visit_date"], "items": set()})
        pt["shifts"] += units
        pt["hours"] += hours
        pt["amount"] += float(r["amount"])
        pt["remaining"] += float(r["remaining"])
        pt["last"] = max(pt["last"] or "", r["visit_date"] or "")
        pt["items"].add(info["label"])
        if r["package_id"] and int(r["package_total"] or 0) > 1:
            pk = packages.setdefault(r["package_id"], {"total": int(r["package_total"]), "done": 0})
            pk["done"] = max(pk["done"], int(r["package_seq"] or 0))
    for it in items.values():
        it["patients"] = len(it["patients"])
        it["amount"] = round(it["amount"], 2)
    for pt in patients.values():
        pt["items"] = ", ".join(sorted(pt["items"]))
        pt["amount"] = round(pt["amount"], 2)
        pt["remaining"] = round(pt["remaining"], 2)
    for k in ("amount", "paid", "remaining"):
        totals[k] = round(totals[k], 2)
    totals["patients"] = len(patients)
    totals["packages"] = len(packages)
    totals["open_packages"] = sum(1 for p in packages.values() if p["done"] < p["total"])
    return {"totals": totals,
            "by_item": sorted(items.values(), key=lambda x: (-x["shifts"], x["item"])),
            "by_patient": sorted(patients.values(), key=lambda x: (-x["shifts"], str(x["patient_name"]).casefold()))}


def get_top_patients(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "",
                     service_type: str = "", staff_id: str = "", limit: int = 10) -> list[dict[str, Any]]:
    """Patients with the most billed amount in a period."""
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        extra, params = _visit_filters(date_from, date_to, service_type, staff_id)
        rows = conn.execute(f"""
            SELECT v.patient_pin, COALESCE(p.name, v.patient_pin) AS patient_name, COUNT(*) AS visits,
                   ROUND(SUM(COALESCE(v.amount, 0)), 2) AS amount,
                   ROUND(SUM(COALESCE(v.remaining_amount, 0)), 2) AS remaining
            FROM clinical_visits v LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
            WHERE 1=1{extra}
            GROUP BY v.patient_pin ORDER BY amount DESC, visits DESC LIMIT ?
        """, [*params, int(limit)]).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()
