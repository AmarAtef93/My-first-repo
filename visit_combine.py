"""Combine a patient's visits of the same day and service into one visit (one request, every staff member on it).

Typical case: a nurse-aid package with a morning and an evening shift logged as two visits. After combining:
  * one visit stays (the one with a real clinician, else the oldest); the other clinicians become its additional staff;
  * ``units`` holds how many shifts / sessions it covers, so package counting and billing are unchanged
    (``reconcile_multi_visit_packages`` gives a 2-unit visit two slots and two shares of the package price);
  * amount, paid and remaining are added up; other receipt numbers and notes are kept in the notes;
  * the other visits and their requests are removed (their audit history stays); one request remains, synced;
  * an encrypted backup is taken first and the change is audited with the old rows.
Visits with different recorded times on the same day are separate visits and are never combined.
"""

from __future__ import annotations

import json
from typing import Any

import db_core

_NO_STAFF = {"", "0", "none", "null"}


def _real_staff(sid: Any) -> bool:
    s = str(sid or "").strip()
    return s.lower() not in _NO_STAFF and "UNASSIGNED" not in s.upper()


def _extra_ids(raw: Any) -> list[str]:
    try:
        val = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return [str(x).strip() for x in val if str(x).strip()] if isinstance(val, list) else []


def same_day_groups(pin: str, conn: Any = None) -> list[dict[str, Any]]:
    """Days on which one patient has two or more visits of the same service code (what can be combined)."""
    owns = conn is None
    conn = conn or db_core.get_connection()
    try:
        rows = conn.execute(
            "SELECT v.id, v.visit_date, v.service_type, COALESCE(v.service_code, '') AS service_code, v.doctor_id, "
            "COALESCE(m.name, s.name, '') AS staff_name, COALESCE(v.amount, 0) AS amount, "
            "MAX(1, COALESCE(v.units, 1)) AS units, "
            "COALESCE((SELECT NULLIF(TRIM(r.scheduled_time), '') FROM hc_requests r WHERE r.visit_id = v.id LIMIT 1), '') "
            "AS visit_time FROM clinical_visits v "
            "LEFT JOIN hc_staff_master m ON m.id = v.doctor_id LEFT JOIN clinical_staff s ON s.id = v.doctor_id "
            "WHERE v.patient_pin = ? ORDER BY v.visit_date, v.id", (str(pin),)).fetchall()
    finally:
        if owns:
            conn.close()
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((r["visit_date"], r["service_type"], r["service_code"].upper()), []).append(dict(r))
    out = []
    for (day, svc, code), vs in groups.items():
        if len({v["visit_time"] for v in vs if v["visit_time"]}) > 1:
            continue                               # visits at different times of the day stay separate visits
        if len(vs) > 1:
            out.append({"visit_date": day, "service_type": svc, "service_code": code, "visit_ids": [v["id"] for v in vs],
                        "staff": [v["staff_name"] or str(v["doctor_id"] or "—") for v in vs],
                        "amount": round(sum(float(v["amount"]) for v in vs), 2),
                        "units": sum(int(v["units"]) for v in vs)})
    return out


def combine_visits(visit_ids: list[int], backup: bool = True, backup_name: str = "") -> dict[str, Any]:
    """Combine visits of one patient, one day and one service code into one visit. Returns what was kept/removed."""
    ids = sorted({int(i) for i in visit_ids})
    if len(ids) < 2:
        raise ValueError("Choose at least two visits to combine.")
    conn = db_core.get_connection()
    try:
        marks = ",".join("?" * len(ids))
        rows = [dict(r) for r in conn.execute(f"SELECT * FROM clinical_visits WHERE id IN ({marks}) ORDER BY id", ids)]
    finally:
        conn.close()
    if len(rows) != len(ids):
        raise ValueError("Some of these visits no longer exist.")
    key = {(r["patient_pin"], r["visit_date"], str(r["service_code"] or "").strip().upper()) for r in rows}
    if len(key) != 1:
        raise ValueError("Only visits of the same patient, the same day and the same service can be combined.")
    conn = db_core.get_connection()
    try:
        times = {str(t[0]).strip() for t in conn.execute(
            f"SELECT scheduled_time FROM hc_requests WHERE visit_id IN ({marks})", ids) if str(t[0] or "").strip()}
    finally:
        conn.close()
    if len(times) > 1:
        raise ValueError("These visits were at different times of the day; they stay separate visits.")
    keep = next((r for r in rows if _real_staff(r["doctor_id"])), rows[0])
    others = [r for r in rows if r["id"] != keep["id"]]

    staff: list[str] = []
    for r in [keep, *others]:
        for sid in [r["doctor_id"], *_extra_ids(r.get("additional_staff_ids"))]:
            sid = str(sid or "").strip()
            if _real_staff(sid) and sid != str(keep["doctor_id"] or "").strip() and sid not in staff:
                staff.append(sid)
    units = sum(max(1, int(r.get("units") or 1)) for r in rows)
    amount = round(sum(float(r["amount"] or 0) for r in rows), 2)
    paid = round(sum(float(r["amount_paid"] or 0) for r in rows), 2)
    remaining = round(sum(float(r["remaining_amount"] or 0) for r in rows), 2)
    receipt = str(keep["receipt_number"] or "").strip()
    other_receipts = sorted({str(r["receipt_number"] or "").strip() for r in others} - {"", receipt})
    note = str(keep["notes"] or "").strip()
    extra_note = f"Combined {len(rows)} same-day visits (#{', #'.join(str(r['id']) for r in rows)})"
    if other_receipts:
        extra_note += f"; other receipt(s): {', '.join(other_receipts)}"
    note = f"{note} | {extra_note}" if note else extra_note

    if backup:
        backup_name = db_core.backup_database(reason="pre_combine_visits")["filename"]
    conn = db_core.get_connection()
    removed_requests: list[str] = []
    try:
        with conn:
            other_ids = [r["id"] for r in others]
            omarks = ",".join("?" * len(other_ids))
            reqs = [str(x[0]) for x in conn.execute(
                f"SELECT id FROM hc_requests WHERE visit_id IN ({omarks}) "
                f"OR id IN (SELECT request_id FROM clinical_visits WHERE id IN ({omarks}))", other_ids + other_ids)]
            keep_req = str(keep.get("request_id") or "")
            reqs = [q for q in dict.fromkeys(reqs) if q and q != keep_req]
            conn.execute(f"DELETE FROM clinical_visits WHERE id IN ({omarks})", other_ids)
            for q in reqs:
                conn.execute("DELETE FROM hc_request_items WHERE request_id = ?", (q,))
                conn.execute("DELETE FROM hc_requests WHERE id = ?", (q,))
                removed_requests.append(q)
            conn.execute(
                "UPDATE clinical_visits SET units = ?, amount = ?, amount_paid = ?, remaining_amount = ?, "
                "additional_staff_ids = ?, notes = ?, doctor_id = ? WHERE id = ?",
                (units, amount, paid, remaining, json.dumps(staff), note, str(keep["doctor_id"] or ""), keep["id"]))
            rid = db_core.sync_visit_to_request(conn, keep["id"]) or ""
            db_core.log_audit_event(
                conn, "visit", keep["id"], "combine", request_id=rid,
                old_value=rows, new_value={"visit": keep["id"], "request": rid, "units": units, "amount": amount,
                                           "additional_staff": staff, "removed_visits": other_ids,
                                           "removed_requests": removed_requests, "backup": backup_name},
                note=f"Combined {len(rows)} visits of {keep['visit_date']} into visit #{keep['id']} "
                     f"({units} shift(s), {amount:,.2f} EGP); backup {backup_name or 'not taken'}")
        db_core.reconcile_multi_visit_packages(conn)      # renumber package shifts (a combined visit counts its units)
        conn.commit()
    finally:
        conn.close()
    return {"visit_id": keep["id"], "request_id": rid, "units": units, "amount": amount, "staff": staff,
            "removed_visits": [r["id"] for r in others], "removed_requests": removed_requests, "backup": backup_name}


def combine_all_same_day(pin: str) -> dict[str, Any]:
    """Combine every same-day group of one patient (one backup for all)."""
    groups = same_day_groups(pin)
    if not groups:
        return {"days": 0, "removed": 0, "backup": ""}
    backup_name = db_core.backup_database(reason="pre_combine_visits")["filename"]
    removed = 0
    for g in groups:
        removed += len(combine_visits(g["visit_ids"], backup=False, backup_name=backup_name)["removed_visits"])
    return {"days": len(groups), "removed": removed, "backup": backup_name}
