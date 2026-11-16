"""Shared operational queries reused by Reports, Notifications, and Staff Workload."""

from __future__ import annotations

import datetime
import sqlite3
from typing import Any

import db_core


def get_unpaid_balances(conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    try:
        rows = conn.execute("""
            SELECT v.id AS visit_id, v.patient_pin, COALESCE(p.name, '') AS patient_name,
                   COALESCE(p.name_ar, '') AS patient_name_ar, v.visit_date,
                   v.service_type, v.service_code, v.amount, v.amount_paid, v.remaining_amount,
                   v.payment_method, v.receipt_number
            FROM clinical_visits v
            LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
            WHERE COALESCE(v.remaining_amount, 0) > 0.01
            ORDER BY v.remaining_amount DESC, v.visit_date DESC
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_overdue_visits(conn: sqlite3.Connection | None = None, today_str: str | None = None) -> list[dict[str, Any]]:
    owns = conn is None
    if owns:
        conn = db_core.get_connection()
    today = today_str or datetime.date.today().strftime("%Y-%m-%d")
    try:
        rows = conn.execute("""
            SELECT r.id AS request_id, r.patient_pin, COALESCE(p.name, '') AS patient_name,
                   r.service_type, r.status, r.scheduled_at, r.assigned_staff_id,
                   COALESCE(s.name, '') AS staff_name
            FROM hc_requests r
            LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
            LEFT JOIN clinical_staff s ON s.id = r.assigned_staff_id
            WHERE r.status IN ('received', 'arranging')
              AND TRIM(COALESCE(r.scheduled_at, '')) != ''
              AND substr(r.scheduled_at, 1, 10) < ?
            ORDER BY r.scheduled_at ASC
        """, (today,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        if owns:
            conn.close()


def get_revenue_summary(conn: sqlite3.Connection | None = None, date_from: str = "", date_to: str = "") -> dict[str, Any]:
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


def get_daily_schedule(conn: sqlite3.Connection | None = None, date_str: str = "") -> list[dict[str, Any]]:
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
        rows = conn.execute(f"""
            SELECT r.id AS request_id, r.patient_pin, COALESCE(p.name, '') AS patient_name,
                   COALESCE(p.name_ar, '') AS patient_name_ar, COALESCE(p.district, '') AS district,
                   r.service_type, r.priority, r.scheduled_at, r.assigned_staff_id,
                   COALESCE(s.name, '') AS staff_name, r.total_amount, r.payment_method, r.receipt_number
            FROM hc_requests r
            LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
            LEFT JOIN clinical_staff s ON s.id = r.assigned_staff_id
            WHERE r.status = 'arranging' {date_filter}
            ORDER BY r.scheduled_at ASC, r.id ASC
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
