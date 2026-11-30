"""Home Care 4-stage Request Workflow, pre-list/bundles, analytics, and entity resolver."""

import datetime
import json
import sqlite3
import time
from typing import Any

import db_core
from db_core import get_connection, is_receipt_conflict
from db_visits import DEFAULT_SGH_CODE_BY_SERVICE, HOMECARE_SERVICES, check_duplicate_receipt

# ==============================================================================================
# HOME CARE REQUEST WORKFLOW ENGINE (TAB 1: REQUESTS RECEIVED, TAB 2: ONGOING ARRANGEMENT)
# ==============================================================================================

DEFAULT_NOT_DONE_REASONS = [
    ("Patient-side", "Patient cancelled"),
    ("Patient-side", "Patient unreachable (no answer)"),
    ("Patient-side", "Patient not at home"),
    ("Patient-side", "Patient refused service"),
    ("Patient-side", "Family postponed"),
    ("Clinical", "Patient admitted to hospital"),
    ("Clinical", "Patient condition changed (needs ER)"),
    ("Clinical", "Patient deceased"),
    ("Clinical", "Not clinically indicated / doctor declined"),
    ("Financial", "Price not accepted"),
    ("Financial", "Insurance / approval rejected"),
    ("Financial", "Outstanding unpaid balance"),
    ("Operational", "No staff available"),
    ("Operational", "Out of coverage area"),
    ("Operational", "Transport unavailable"),
    ("Operational", "Consumables / equipment unavailable"),
    ("Operational", "Weather or traffic delay"),
    ("Administrative", "Duplicate request"),
    ("Administrative", "Wrong / incomplete data"),
    ("Administrative", "Requested service not offered"),
    ("Administrative", "Other (note required)"),
]

DEFAULT_STARRED_SERVICES = {
    "physio": ["EGHOC-0127", "EGHOC-0128", "EGHOC-0129"],
    "nursing": ["EGHOC-0089", "EGHOC-0008", "EGHOC-0028", "EGHOC-0009"],
    "extended": ["EGHOC-0093", "EGHOC-0083", "EGHOC-0085", "EGHOC-0051", "EGHOC-0059"],
    "doctor": ["EGHOC-0017", "EGHOC-0024", "EGHOC-0026", "EGHOC-0164"],
    "lab": ["EGHOC-0046", "EGHOC-0001", "EGHOC-0045", "EGHOC-0003"],
    "radiology": ["EGHOC-0155", "EGHOC-0154", "EGHOC-0133", "EGHOC-0136", "EGHOC-0002"],
}

DEFAULT_BUNDLES = {
    "nursing": [
        ("Wound Care Visit", [("EGHOC-0089", 1), ("EGHOC-0009", 1)])
    ],
    "physio": [
        ("Standard PT Session", [("EGHOC-0127", 1)])
    ],
    "doctor": [
        ("Consultant Home Visit", [("EGHOC-0017", 1)])
    ],
    "lab": [
        ("Standard Sampling & ECG", [("EGHOC-0046", 1), ("EGHOC-0001", 1)])
    ],
    "radiology": [
        ("Chest Portable X-Ray (2 Views)", [("EGHOC-0155", 1), ("EGHOC-0154", 1)])
    ],
}


def seed_default_request_tables(conn: sqlite3.Connection | None = None) -> None:
    """Seeds default Not-Done reasons, starred services, and bundles if empty."""
    should_close = False
    if conn is None:
        conn = get_connection()
        should_close = True

    try:
        cnt_reasons = conn.execute("SELECT count(*) FROM hc_not_done_reasons").fetchone()[0]
        if cnt_reasons == 0:
            for cat, rtext in DEFAULT_NOT_DONE_REASONS:
                conn.execute(
                    "INSERT OR IGNORE INTO hc_not_done_reasons (category, reason_text, is_active) VALUES (?, ?, 1)",
                    (cat, rtext)
                )

        cnt_prelist = conn.execute("SELECT count(*) FROM hc_service_prelist").fetchone()[0]
        now = time.time()
        if cnt_prelist == 0:
            for st, codes in DEFAULT_STARRED_SERVICES.items():
                for c in codes:
                    conn.execute(
                        "INSERT OR IGNORE INTO hc_service_prelist (service_type, service_code, is_starred, bundle_name, created_at) VALUES (?, ?, 1, '', ?)",
                        (st, c, now)
                    )
            for st, b_list in DEFAULT_BUNDLES.items():
                for b_name, items in b_list:
                    for c, q in items:
                        conn.execute(
                            "INSERT OR IGNORE INTO hc_service_prelist (service_type, service_code, is_starred, bundle_name, created_at) VALUES (?, ?, 0, ?, ?)",
                            (st, c, b_name, now)
                        )
        conn.commit()
    finally:
        if should_close:
            conn.close()


def backfill_legacy_visits_to_requests(force: bool = False, conn: sqlite3.Connection | None = None) -> int:
    """Backfills existing visits from clinical_visits into hc_requests as 'done' legacy requests."""
    should_close = False
    if conn is None:
        conn = get_connection()
        should_close = True

    backfilled_count = 0
    try:
        # Ensure logged visits (legacy or REQ-VIS-*) are not stuck in 'arranging' due to missing metadata.
        cur_fix = conn.execute("""
            UPDATE hc_requests
            SET status = 'done'
            WHERE status = 'arranging'
              AND visit_id IS NOT NULL
              AND (is_legacy = 1 OR id LIKE 'REQ-VIS-%')
        """)
        if cur_fix.rowcount:
            conn.commit()

        existing_legacy = conn.execute("SELECT count(*) FROM hc_requests WHERE is_legacy = 1").fetchone()[0]
        if existing_legacy > 0 and not force:
            return 0

        visits = conn.execute("SELECT * FROM clinical_visits ORDER BY id ASC").fetchall()
        now = time.time()
        now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))

        for v in visits:
            req_id = f"REQ-LEG-{v['id']:04d}"
            v_date = str(v["visit_date"] or "2026-09-01").strip()
            amt = float(v["amount"] or 0.0)
            st = str(v["service_type"] or "physio").strip()
            rcpt = str(v["receipt_number"] or "").strip()
            doc = str(v["doctor_id"] or "").strip()
            paym = str(v["payment_method"] or "Cash").strip()
            notes = str(v["notes"] or "").strip()

            conn.execute("""
                INSERT OR REPLACE INTO hc_requests
                (id, received_at, channel, caller_name, caller_phone, patient_pin, service_type, priority, requested_at, notes, status, assigned_staff_id, scheduled_at, total_amount, discount_pct, discount_reason, receipt_number, payment_method, visit_id, is_legacy, created_at, updated_at)
                VALUES (?, ?, 'Walk-in', '', '', ?, ?, 'routine', ?, ?, 'done', ?, ?, ?, 0, '', ?, ?, ?, 1, ?, ?)
            """, (
                req_id,
                v_date,
                str(v["patient_pin"]).strip(),
                st,
                v_date,
                notes,
                doc,
                v_date,
                amt,
                rcpt,
                paym,
                v["id"],
                float(v["created_at"] or now),
                now
            ))

            scode = str(v["service_code"] or "").strip() or "EGHOC-0127"
            sname = str(v["service_name"] or "").strip() or "Clinical Visit"
            conn.execute("""
                INSERT OR REPLACE INTO hc_request_items (request_id, service_code, service_name, qty, unit_price, line_total)
                VALUES (?, ?, ?, 1, ?, ?)
            """, (req_id, scode, sname, amt, amt))

            conn.execute("UPDATE clinical_visits SET request_id = ? WHERE id = ?", (req_id, v["id"]))

            conn.execute("""
                INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
                VALUES (?, 'backfilled', '', 'done', 'Historical completed visit synced from clinical register', ?, ?, ?, 'request', 'backfilled')
            """, (req_id, now, now_str, db_core._resolve_actor()))
            backfilled_count += 1

        conn.commit()
    finally:
        if should_close:
            conn.close()

    return backfilled_count


def generate_request_id(service_type: str = "physio") -> str:
    """Generates unique sequential request ID in format REQ-YYYYMMDD-####."""
    today_str = datetime.date.today().strftime("%Y%m%d")
    conn = get_connection()
    row = conn.execute(
        "SELECT count(*) FROM hc_requests WHERE id LIKE ?",
        (f"REQ-{today_str}-%",)
    ).fetchone()
    conn.close()
    seq = (row[0] if row else 0) + 1
    conn = get_connection()
    try:
        # A number is never given twice: not one in use, and not one of a deleted request either (the audit log keeps
        # every number ever used), or two different requests would share one history.
        def taken(rid: str) -> bool:
            return bool(conn.execute("SELECT 1 FROM hc_requests WHERE id = ?", (rid,)).fetchone()
                        or conn.execute("SELECT 1 FROM hc_request_events WHERE request_id = ? LIMIT 1", (rid,)).fetchone())
        while taken(f"REQ-{today_str}-{seq:04d}"):
            seq += 1
    finally:
        conn.close()
    return f"REQ-{today_str}-{seq:04d}"


def create_request(data: dict[str, Any]) -> dict[str, Any]:
    """Creates a new request with pre-list items, live pricing, and audit log."""
    patient_pin = str(data.get("patient_pin") or "").strip()
    if not patient_pin:
        raise ValueError("Patient PIN is required to create a request.")

    service_type = str(data.get("service_type") or "physio").strip().lower()
    if service_type not in HOMECARE_SERVICES:
        service_type = "physio"

    channel = str(data.get("channel") or "Call Center").strip()
    caller_name = str(data.get("caller_name") or "").strip()
    caller_phone = str(data.get("caller_phone") or "").strip()
    priority = str(data.get("priority") or "routine").strip().lower()
    if priority not in ("routine", "urgent"):
        priority = "routine"

    now = time.time()
    now_iso = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    today_date = datetime.date.today().isoformat()
    requested_at = str(data.get("requested_at") or today_date).strip()
    notes = str(data.get("notes") or "").strip()

    req_id = str(data.get("id") or "").strip() or generate_request_id(service_type)

    raw_items = data.get("items") or []
    subtotal = 0.0
    parsed_items: list[dict[str, Any]] = []

    for item in raw_items:
        code = str(item.get("service_code") or "").strip()
        name = str(item.get("service_name") or "").strip()
        try:
            raw_qty = item.get("qty") if item.get("qty") is not None else item.get("quantity")
            qty = max(1, int(raw_qty if raw_qty is not None else 1))
        except (ValueError, TypeError):
            qty = 1
        try:
            unit_price = max(0.0, float(item.get("unit_price") or 0.0))
        except (ValueError, TypeError):
            unit_price = 0.0

        line_total = round(qty * unit_price, 2)
        subtotal += line_total
        parsed_items.append({
            "service_code": code,
            "service_name": name,
            "qty": qty,
            "unit_price": unit_price,
            "line_total": line_total
        })

    # Discount
    try:
        discount_pct = max(0.0, min(100.0, float(data.get("discount_pct") or 0.0)))
    except (ValueError, TypeError):
        discount_pct = 0.0
    discount_reason = str(data.get("discount_reason") or "").strip()
    if discount_pct > 0 and not discount_reason:
        discount_reason = "Approved discount"

    if parsed_items:
        total_amount = round(subtotal * (1.0 - (discount_pct / 100.0)), 2)
    else:
        try:
            total_amount = max(0.0, float(data.get("total_amount") or 0.0))
        except (ValueError, TypeError):
            total_amount = 0.0

    # Initial status
    initial_status = str(data.get("status") or "received").strip().lower()
    if initial_status not in ("received", "arranging", "not_done"):
        initial_status = "received"

    not_done_reason = str(data.get("not_done_reason") or "").strip()
    not_done_stage = str(data.get("not_done_stage") or ("intake" if initial_status == "not_done" else "")).strip()
    not_done_note = str(data.get("not_done_note") or "").strip()

    assigned_staff_id = str(data.get("assigned_staff_id") or "").strip()
    scheduled_at = str(data.get("scheduled_at") or "").strip()
    receipt_number = str(data.get("receipt_number") or "").strip()
    payment_method = str(data.get("payment_method") or "Cash").strip()

    conn = get_connection()
    with conn:
        conn.execute("""
            INSERT INTO hc_requests
            (id, received_at, channel, caller_name, caller_phone, patient_pin, service_type, priority, requested_at, notes, status, assigned_staff_id, scheduled_at, total_amount, discount_pct, discount_reason, receipt_number, payment_method, not_done_reason, not_done_stage, not_done_note, is_legacy, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
        """, (
            req_id,
            now_iso,
            channel,
            caller_name,
            caller_phone,
            patient_pin,
            service_type,
            priority,
            requested_at,
            notes,
            initial_status,
            assigned_staff_id,
            scheduled_at,
            total_amount,
            discount_pct,
            discount_reason,
            receipt_number,
            payment_method,
            not_done_reason,
            not_done_stage,
            not_done_note,
            now,
            now
        ))

        for it in parsed_items:
            conn.execute("""
                INSERT INTO hc_request_items (request_id, service_code, service_name, qty, unit_price, line_total)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (req_id, it["service_code"], it["service_name"], it["qty"], it["unit_price"], it["line_total"]))

        # Event log
        event_note = f"Request received via {channel} (Total: {total_amount:,.2f} EGP)"
        if initial_status == "arranging":
            event_note = f"Request received and immediately transferred to Ongoing Arrangement (Total: {total_amount:,.2f} EGP)"
        elif initial_status == "not_done":
            event_note = f"Request marked Not Done at intake: {not_done_reason}"

        conn.execute("""
            INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
            VALUES (?, 'created', '', ?, ?, ?, ?, ?, 'request', 'create')
        """, (req_id, initial_status, event_note, now, now_iso, db_core._resolve_actor()))

    conn.close()
    return get_request(req_id) or {"id": req_id, "status": initial_status}


def get_request(request_id: str) -> dict[str, Any] | None:
    """Retrieves full request record with items, patient, staff, timeline, and linked visit."""
    clean_id = str(request_id or "").strip()
    if not clean_id:
        return None

    conn = get_connection()
    row = conn.execute("SELECT * FROM hc_requests WHERE id = ?", (clean_id,)).fetchone()
    if not row:
        conn.close()
        return None

    req = dict(row)

    # Items
    item_rows = conn.execute(
        "SELECT * FROM hc_request_items WHERE request_id = ? ORDER BY id ASC",
        (clean_id,)
    ).fetchall()
    req["items"] = [dict(r) for r in item_rows]

    # Events
    event_rows = conn.execute(
        "SELECT * FROM hc_request_events WHERE request_id = ? ORDER BY id ASC",
        (clean_id,)
    ).fetchall()
    req["events"] = [dict(r) for r in event_rows]

    # Patient info
    pat_row = conn.execute(
        "SELECT pin, name, COALESCE(name_ar, '') AS name_ar, phone, district, target_sessions FROM clinical_patients WHERE pin = ?",
        (req["patient_pin"],)
    ).fetchone()
    req["patient"] = dict(pat_row) if pat_row else {"pin": req["patient_pin"], "name": "Unknown Patient"}

    # Staff info
    if req["assigned_staff_id"]:
        stf_row = conn.execute(
            "SELECT id, name, position, section, department, service_type FROM hc_staff_master WHERE id = ?",
            (req["assigned_staff_id"],)
        ).fetchone()
        req["staff"] = dict(stf_row) if stf_row else {"id": req["assigned_staff_id"], "name": req["assigned_staff_id"]}
    else:
        req["staff"] = None

    # Linked visit
    if req["visit_id"]:
        vis_row = conn.execute(
            "SELECT * FROM clinical_visits WHERE id = ?",
            (req["visit_id"],)
        ).fetchone()
        req["visit"] = dict(vis_row) if vis_row else None
    else:
        req["visit"] = None

    # Duplicate receipt warning flag
    if req.get("receipt_number"):
        exclude_id = req.get("visit_id")
        items = req.get("items") or []
        dups = check_duplicate_receipt(
            req["receipt_number"], exclude_id=exclude_id, patient_pin=req.get("patient_pin") or "",
            visit_date="" if exclude_id else str(req.get("scheduled_at") or ""),
            service_code="" if exclude_id or not items else str(items[0].get("service_code") or ""))
        req["is_duplicate_receipt"] = bool(dups)
        req["duplicate_receipt_matches"] = dups
    else:
        req["is_duplicate_receipt"] = False
        req["duplicate_receipt_matches"] = []

    # Linked package siblings (if part of a multi-visit package)
    pkg_id = str(req.get("package_id") or "").strip()
    if pkg_id:
        sibs = conn.execute(
            """
            SELECT id, visit_id, scheduled_at, status, total_amount, package_seq, package_total_sessions, receipt_number
            FROM hc_requests
            WHERE package_id = ?
            ORDER BY package_seq ASC, scheduled_at ASC
            """,
            (pkg_id,),
        ).fetchall()
        req["package_siblings"] = [dict(s) for s in sibs]
    else:
        req["package_siblings"] = []

    # Resolve additional staff IDs (multi-staff support)
    try:
        extra_ids = json.loads(req.get("additional_staff_ids") or "[]")
        if not isinstance(extra_ids, list):
            extra_ids = []
    except Exception:
        extra_ids = []
    extra_ids = [str(x).strip() for x in extra_ids if str(x).strip()]
    req["additional_staff_ids_list"] = extra_ids
    extra_staff = []
    for sid in extra_ids:
        sr = conn.execute("SELECT id, name, position FROM hc_staff_master WHERE id = ?", (sid,)).fetchone()
        extra_staff.append(dict(sr) if sr else {"id": sid, "name": sid, "position": ""})
    req["additional_staff_list"] = extra_staff

    conn.close()
    return req


def list_requests(
    status: str | None = None,
    service_type: str | None = None,
    is_legacy: int | None = None,
    search: str | None = None,
    limit: int = 1000
) -> list[dict[str, Any]]:
    """Lists requests filtered by status, service type, legacy flag, or keyword search."""
    conn = get_connection()
    q = """
        SELECT r.*,
               p.name AS patient_name,
               COALESCE(p.name_ar, '') AS patient_name_ar,
               p.phone AS patient_phone,
               p.district AS patient_district,
               s.name AS staff_name,
               s.position AS staff_position,
               (SELECT count(*) FROM hc_request_items WHERE request_id = r.id) AS items_count,
               COALESCE(NULLIF((SELECT cv.service_code FROM clinical_visits cv WHERE cv.id = r.visit_id), ''),
                        (SELECT i.service_code FROM hc_request_items i WHERE i.request_id = r.id ORDER BY i.id LIMIT 1),
                        '') AS main_service_code,
               COALESCE((SELECT MAX(1, COALESCE(cv.units, 1)) FROM clinical_visits cv WHERE cv.id = r.visit_id), 1) AS visit_units
        FROM hc_requests r
        LEFT JOIN clinical_patients p ON r.patient_pin = p.pin
        LEFT JOIN hc_staff_master s ON r.assigned_staff_id = s.id
        WHERE 1=1
    """
    params: list[Any] = []

    if status and status.strip():
        q += " AND r.status = ?"
        params.append(status.strip().lower())

    if service_type and service_type.strip() and service_type.strip().lower() != "all":
        q += " AND r.service_type = ?"
        params.append(service_type.strip().lower())

    if is_legacy is not None:
        q += " AND r.is_legacy = ?"
        params.append(int(is_legacy))

    if search and search.strip():
        kw = f"%{search.strip().lower()}%"
        q += """ AND (
            LOWER(r.id) LIKE ? OR
            LOWER(r.patient_pin) LIKE ? OR
            LOWER(COALESCE(p.name, '')) LIKE ? OR
            LOWER(COALESCE(p.name_ar, '')) LIKE ? OR
            REPLACE(REPLACE(COALESCE(p.phone, ''), ' ', ''), '-', '') LIKE REPLACE(REPLACE(?, ' ', ''), '-', '') OR
            LOWER(COALESCE(s.name, '')) LIKE ? OR
            LOWER(COALESCE(r.receipt_number, '')) LIKE ? OR
            LOWER(COALESCE(r.notes, '')) LIKE ? OR
            LOWER(COALESCE(r.not_done_reason, '')) LIKE ?
        )"""
        params.extend([kw, kw, kw, kw, kw, kw, kw, kw, kw])

    q += " ORDER BY r.created_at DESC LIMIT ?"
    params.append(max(1, int(limit)))

    rows = conn.execute(q, params).fetchall()
    res = [dict(r) for r in rows]

    # Pre-check duplicate receipts and resolve additional staff for quick badges
    staff_lookup: dict[str, dict[str, str]] = {}
    # One scan of the visits instead of one query per listed request (was O(rows x visits)).
    visits_by_receipt: dict[str, list[dict[str, Any]]] = {}
    visit_by_id: dict[int, dict[str, Any]] = {}
    if res:
        for row in conn.execute(
            "SELECT id, patient_pin, doctor_id, service_type, service_name, visit_date, service_code, "
            "LOWER(TRIM(receipt_number)) AS rn "
            "FROM clinical_visits WHERE TRIM(COALESCE(receipt_number, '')) <> ''"
        ):
            d = dict(row)
            visit_by_id[d["id"]] = d
            visits_by_receipt.setdefault(d.pop("rn"), []).append(d)
    for r in res:
        rcpt = str(r.get("receipt_number") or "").strip()
        if rcpt and "inpatient" not in rcpt.lower():
            vid = r.get("visit_id") or 0
            dups = [d for d in visits_by_receipt.get(rcpt.lower(), []) if d["id"] != vid]
            if vid and dups:
                tv_dict = visit_by_id.get(vid)
                if tv_dict is None:
                    tv = conn.execute(
                        "SELECT id, patient_pin, doctor_id, service_type, service_name, visit_date, service_code "
                        "FROM clinical_visits WHERE id = ?",
                        (vid,),
                    ).fetchone()
                    tv_dict = dict(tv) if tv else None
                if tv_dict:
                    dups = [d for d in dups if is_receipt_conflict(tv_dict, d)]
            r["is_duplicate_receipt"] = bool(dups)
        else:
            r["is_duplicate_receipt"] = False

        try:
            extra_ids = json.loads(r.get("additional_staff_ids") or "[]")
            if not isinstance(extra_ids, list):
                extra_ids = []
        except Exception:
            extra_ids = []
        extra_ids = [str(x).strip() for x in extra_ids if str(x).strip()]
        r["additional_staff_ids_list"] = extra_ids
        extra_list = []
        for sid in extra_ids:
            if sid not in staff_lookup:
                sr = conn.execute("SELECT id, name, position FROM hc_staff_master WHERE id = ?", (sid,)).fetchone()
                staff_lookup[sid] = dict(sr) if sr else {"id": sid, "name": sid, "position": ""}
            extra_list.append(staff_lookup[sid])
        r["additional_staff_list"] = extra_list

    conn.close()
    return res


def transition_request_status(
    request_id: str,
    to_status: str,
    payload: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Transitions a request through its lifecycle: arranging, done, not_done, or reopen.

    Enforces:
    - Done requires: assigned staff, scheduled date/time, receipt #, payment method.
    - Duplicate receipts show a warning mark/badge, but do NOT block saving.
    - Legacy requests update existing clinical_visits row (no duplicates).
    - New requests insert a new visit into clinical_visits and link back to request_id.
    """
    clean_id = str(request_id or "").strip()
    target_status = str(to_status or "").strip().lower()
    data = payload or {}

    req = get_request(clean_id)
    if not req:
        raise ValueError(f"Request '{clean_id}' not found.")

    from_status = req["status"]
    now = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    conn = get_connection()

    warning_msg = ""
    is_duplicate = False

    with conn:
        if target_status == "arranging":
            assigned_staff = str(data.get("assigned_staff_id") or req["assigned_staff_id"]).strip()
            scheduled_at = str(data.get("scheduled_at") or req["scheduled_at"]).strip()
            notes = str(data.get("notes") or req["notes"]).strip()
            user_note = str(data.get("user_note") or "Transferred to Ongoing Arrangement").strip()

            conn.execute("""
                UPDATE hc_requests
                SET status = 'arranging',
                    assigned_staff_id = ?,
                    scheduled_at = ?,
                    notes = ?,
                    updated_at = ?
                WHERE id = ?
            """, (assigned_staff, scheduled_at, notes, now, clean_id))

            conn.execute("""
                INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
                VALUES (?, 'transition', ?, 'arranging', ?, ?, ?, ?, 'request', 'transition')
            """, (clean_id, from_status, user_note, now, now_str, db_core._resolve_actor()))

        elif target_status == "done":
            # A patient registered without a hospital PIN carries a temporary "WA-" PIN: it must be replaced
            # by the real PIN before any visit can be completed.
            if str(req.get("patient_pin") or "").strip().upper().startswith("WA-"):
                raise ValueError(
                    f"Patient {req.get('patient_pin')} has only a temporary PIN. Assign the hospital PIN "
                    "(Patients > Edit) before marking the visit as Done.")
            # Mandatory checks for Done
            assigned_staff = str(data["assigned_staff_id"] if "assigned_staff_id" in data else req["assigned_staff_id"]).strip()
            scheduled_at = str(data["scheduled_at"] if "scheduled_at" in data else req["scheduled_at"]).strip()
            receipt_number = str(data["receipt_number"] if "receipt_number" in data else req["receipt_number"]).strip()
            payment_method = str(data["payment_method"] if "payment_method" in data else (req["payment_method"] or "Cash")).strip()

            # Staff validation
            if not assigned_staff or assigned_staff == "0" or "UNASSIGNED" in assigned_staff.upper() or "PENDING" in assigned_staff.upper():
                raise ValueError("Staff member assignment is mandatory before marking a visit as Done.")

            if not scheduled_at:
                raise ValueError("Scheduled visit date/time is mandatory before marking a visit as Done.")

            if not receipt_number:
                raise ValueError("Receipt number is mandatory before completing a visit.")

            # Total amount
            if "total_amount" in data and data["total_amount"] is not None:
                try:
                    total_amount = max(0.0, float(data["total_amount"]))
                except (ValueError, TypeError):
                    total_amount = req["total_amount"]
            else:
                total_amount = req["total_amount"]

            notes = str(data.get("notes") or req["notes"]).strip()
            service_code = str(data.get("service_code") or "").strip()
            service_name = str(data.get("service_name") or "").strip()

            if not service_code and req["items"]:
                service_code = req["items"][0]["service_code"]
                service_name = req["items"][0]["service_name"]
            if not service_code:
                def_code, def_name = DEFAULT_SGH_CODE_BY_SERVICE.get(req["service_type"], ("EGHOC-0127", "Home Care Visit"))
                service_code = def_code
                service_name = def_name

            # The receipt rule: one receipt covers one patient's services of one day (or one package's sessions).
            dups = check_duplicate_receipt(receipt_number, exclude_id=req.get("visit_id"), patient_pin=req["patient_pin"],
                                           visit_date=scheduled_at, service_code=service_code)
            if dups:
                dup_ids = ", ".join(f"#{d['id']} ({d.get('visit_date') or '?'})" for d in dups)
                raise ValueError(f"Receipt '{receipt_number}' is already used on visit {dup_ids} of another patient or "
                                 "another day. One receipt covers one patient's services of one day (or one package).")

            linked_visit_id = req.get("visit_id")

            if req["is_legacy"] and linked_visit_id:
                # Update existing visit row — NO DUPLICATE CREATION
                conn.execute("""
                    UPDATE clinical_visits
                    SET doctor_id = ?,
                        visit_date = ?,
                        receipt_number = ?,
                        service_code = ?,
                        service_name = ?,
                        amount = ?,
                        payment_method = ?,
                        amount_paid = ?,
                        remaining_amount = 0,
                        notes = ?,
                        duty_status = 'Completed'
                    WHERE id = ?
                """, (
                    assigned_staff,
                    scheduled_at,
                    receipt_number,
                    service_code,
                    service_name,
                    total_amount,
                    payment_method,
                    total_amount,
                    notes,
                    linked_visit_id
                ))
            else:
                # Insert new clinical visit into clinical_visits
                cur = conn.execute("""
                    INSERT INTO clinical_visits
                    (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status, request_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'Completed', ?)
                """, (
                    req["patient_pin"],
                    assigned_staff,
                    scheduled_at,
                    scheduled_at,
                    notes,
                    now,
                    req["service_type"],
                    receipt_number,
                    service_code,
                    service_name,
                    total_amount,
                    payment_method,
                    total_amount,
                    clean_id
                ))
                linked_visit_id = cur.lastrowid

            # Update request status to done
            conn.execute("""
                UPDATE hc_requests
                SET status = 'done',
                    assigned_staff_id = ?,
                    scheduled_at = ?,
                    receipt_number = ?,
                    payment_method = ?,
                    total_amount = ?,
                    notes = ?,
                    visit_id = ?,
                    updated_at = ?
                WHERE id = ?
            """, (
                assigned_staff,
                scheduled_at,
                receipt_number,
                payment_method,
                total_amount,
                notes,
                linked_visit_id,
                now,
                clean_id
            ))

            event_msg = f"Completed & marked Done. Linked to Visit #{linked_visit_id} (Receipt #{receipt_number})."
            if is_duplicate:
                event_msg += " [Warning: Duplicate receipt used on other records]"

            conn.execute("""
                INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
                VALUES (?, 'transition', ?, 'done', ?, ?, ?, ?, 'request', 'transition')
            """, (clean_id, from_status, event_msg, now, now_str, db_core._resolve_actor()))

        elif target_status == "not_done":
            not_done_reason = str(data.get("not_done_reason") or "").strip()
            if not not_done_reason:
                raise ValueError("Not-Done reason is mandatory when marking a request as Not Done.")

            not_done_stage = str(data.get("not_done_stage") or ("arrangement" if from_status == "arranging" else "intake")).strip()
            not_done_note = str(data.get("not_done_note") or "").strip()

            conn.execute("""
                UPDATE hc_requests
                SET status = 'not_done',
                    not_done_reason = ?,
                    not_done_stage = ?,
                    not_done_note = ?,
                    updated_at = ?
                WHERE id = ?
            """, (not_done_reason, not_done_stage, not_done_note, now, clean_id))

            conn.execute("""
                INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
                VALUES (?, 'not_done', ?, 'not_done', ?, ?, ?, ?, 'request', 'not_done')
            """, (clean_id, from_status, f"Marked Not Done at {not_done_stage}: {not_done_reason}. {not_done_note}".strip(), now, now_str, db_core._resolve_actor()))

        elif target_status in ("reopen", "received"):
            conn.execute("""
                UPDATE hc_requests
                SET status = 'arranging',
                    not_done_reason = '',
                    not_done_stage = '',
                    not_done_note = '',
                    updated_at = ?
                WHERE id = ?
            """, (now, clean_id))

            conn.execute("""
                INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
                VALUES (?, 'reopen', ?, 'arranging', 'Request reopened and returned to Ongoing Arrangement', ?, ?, ?, 'request', 'reopen')
            """, (clean_id, from_status, now, now_str, db_core._resolve_actor()))

        else:
            raise ValueError(f"Unknown target status: '{target_status}'")

    conn.close()
    res = get_request(clean_id) or {"id": clean_id, "status": target_status}
    if is_duplicate:
        res["duplicate_receipt_warning"] = warning_msg
    return res


def confirm_all_complete_legacy_requests() -> dict[str, Any]:
    """One-click bulk confirmation for all legacy requests in Ongoing Arrangement that already have every field complete."""
    conn = get_connection()
    rows = conn.execute("""
        SELECT r.id, r.visit_id, r.assigned_staff_id, r.scheduled_at, r.receipt_number, r.payment_method
        FROM hc_requests r
        WHERE r.is_legacy = 1 AND r.status = 'arranging'
          AND r.receipt_number IS NOT NULL AND TRIM(r.receipt_number) != ''
          AND r.assigned_staff_id IS NOT NULL AND TRIM(r.assigned_staff_id) != ''
          AND r.assigned_staff_id != '0' AND r.assigned_staff_id NOT LIKE '%UNASSIGNED%' AND r.assigned_staff_id NOT LIKE '%PENDING%'
          AND r.scheduled_at IS NOT NULL AND TRIM(r.scheduled_at) != ''
    """).fetchall()

    confirmed_ids = []
    now = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))

    with conn:
        for r in rows:
            req_id = r["id"]
            vis_id = r["visit_id"]

            conn.execute("""
                UPDATE hc_requests
                SET status = 'done', updated_at = ?
                WHERE id = ?
            """, (now, req_id))

            if vis_id:
                conn.execute("""
                    UPDATE clinical_visits
                    SET duty_status = 'Completed'
                    WHERE id = ?
                """, (vis_id,))

            conn.execute("""
                INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
                VALUES (?, 'transition', 'arranging', 'done', 'Confirmed via Bulk Action: all fields complete', ?, ?, ?, 'request', 'transition')
            """, (req_id, now, now_str, db_core._resolve_actor()))
            confirmed_ids.append(req_id)

    conn.close()
    return {
        "status": "success",
        "confirmed_count": len(confirmed_ids),
        "confirmed_ids": confirmed_ids
    }


def get_not_done_reasons() -> list[dict[str, Any]]:
    """Returns all active Not-Done reasons grouped by category."""
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, category, reason_text, is_active FROM hc_not_done_reasons WHERE is_active = 1 ORDER BY category ASC, id ASC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_not_done_reason(category: str, reason_text: str) -> dict[str, Any]:
    """Adds a custom Not-Done reason to the database."""
    clean_cat = str(category or "Administrative").strip()
    clean_txt = str(reason_text or "").strip()
    if not clean_txt:
        raise ValueError("Reason text cannot be empty.")

    conn = get_connection()
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO hc_not_done_reasons (category, reason_text, is_active) VALUES (?, ?, 1)",
            (clean_cat, clean_txt)
        )
    conn.close()
    return {"category": clean_cat, "reason_text": clean_txt, "is_active": 1}


def get_service_prelist(service_type: str = "") -> dict[str, Any]:
    """Returns starred services, full catalog services, and bundles for a given service type."""
    st = str(service_type or "").strip().lower()
    conn = get_connection()

    # 1. Starred codes
    q_starred = "SELECT service_code FROM hc_service_prelist WHERE is_starred = 1"
    p_starred: list[Any] = []
    if st and st != "all":
        q_starred += " AND service_type = ?"
        p_starred.append(st)
    starred_codes = {r[0] for r in conn.execute(q_starred, p_starred).fetchall()}

    # 2. Catalog services
    q_cat = ("SELECT code, name, cash_26, international_26, service_type, smart_name, included_visits, is_package, "
             "package_type, unit_rate_egp, COALESCE(category, '') AS category, COALESCE(arabic_name, '') AS arabic_name "
             "FROM hc_service_catalog WHERE 1=1")
    p_cat: list[Any] = []
    if st and st != "all":
        q_cat += " AND service_type = ?"
        p_cat.append(st)
    q_cat += " ORDER BY name ASC"

    cat_rows = conn.execute(q_cat, p_cat).fetchall()
    all_services = []
    starred_services = []

    for r in cat_rows:
        item = dict(r)
        item["is_starred"] = item["code"] in starred_codes
        all_services.append(item)
        if item["is_starred"]:
            starred_services.append(item)

    # 3. Bundles
    q_bundles = "SELECT service_type, service_code, bundle_name FROM hc_service_prelist WHERE bundle_name != ''"
    p_bundles: list[Any] = []
    if st and st != "all":
        q_bundles += " AND service_type = ?"
        p_bundles.append(st)

    b_rows = conn.execute(q_bundles, p_bundles).fetchall()
    bundle_map: dict[str, list[dict[str, Any]]] = {}

    for r in b_rows:
        b_name = r["bundle_name"]
        scode = r["service_code"]
        c_item = next((s for s in all_services if s["code"] == scode), None)
        if not c_item:
            # check entire catalog
            cr = conn.execute("SELECT code, name, cash_26 FROM hc_service_catalog WHERE code = ?", (scode,)).fetchone()
            c_item = dict(cr) if cr else {"code": scode, "name": scode, "cash_26": 0.0}

        bundle_map.setdefault(b_name, []).append({
            "service_code": scode,
            "service_name": c_item.get("smart_name") or c_item.get("name"),
            "unit_price": c_item.get("cash_26", 0.0),
            "qty": 1
        })

    bundles = [
        {
            "bundle_name": b_name,
            "service_type": st or "general",
            "items": b_items,
            "total_egp": sum(it["qty"] * it["unit_price"] for it in b_items)
        }
        for b_name, b_items in bundle_map.items()
    ]

    conn.close()
    return {
        "service_type": st or "all",
        "starred": starred_services,
        "all_services": all_services,
        "bundles": bundles
    }


def save_service_prelist_starred(service_type: str, service_codes: list[str]) -> bool:
    """Updates starred pre-list services for a service type."""
    st = str(service_type or "physio").strip().lower()
    conn = get_connection()
    now = time.time()
    with conn:
        conn.execute("DELETE FROM hc_service_prelist WHERE service_type = ? AND bundle_name = ''", (st,))
        for c in service_codes:
            clean_c = str(c).strip().upper()
            if clean_c:
                conn.execute(
                    "INSERT OR REPLACE INTO hc_service_prelist (service_type, service_code, is_starred, bundle_name, created_at) VALUES (?, ?, 1, '', ?)",
                    (st, clean_c, now)
                )
    conn.close()
    return True


def save_service_bundle(service_type: str, bundle_name: str, items: list[dict[str, Any]]) -> bool:
    """Creates or updates a service pre-list bundle."""
    st = str(service_type or "physio").strip().lower()
    bname = str(bundle_name or "").strip()
    if not bname:
        raise ValueError("Bundle name is required.")

    conn = get_connection()
    now = time.time()
    with conn:
        conn.execute("DELETE FROM hc_service_prelist WHERE bundle_name = ?", (bname,))
        for it in items:
            scode = str(it.get("service_code") or "").strip().upper()
            if scode:
                conn.execute(
                    "INSERT INTO hc_service_prelist (service_type, service_code, is_starred, bundle_name, created_at) VALUES (?, ?, 0, ?, ?)",
                    (st, scode, bname, now)
                )
    conn.close()
    return True


def delete_service_bundle(service_type: str, bundle_name: str) -> bool:
    """Deletes a bundle by name."""
    bname = str(bundle_name or "").strip()
    conn = get_connection()
    with conn:
        conn.execute("DELETE FROM hc_service_prelist WHERE bundle_name = ?", (bname,))
    conn.close()
    return True


def delete_request(request_id: str, delete_linked_visit: bool = True) -> dict[str, Any]:
    """Permanently deletes a request and optionally its associated legacy/created visit."""
    rid = str(request_id or "").strip()
    if not rid:
        return {"success": False, "error": "Request ID is required"}
    
    conn = get_connection()
    with conn:
        req = conn.execute("SELECT * FROM hc_requests WHERE id = ?", (rid,)).fetchone()
        if not req:
            conn.close()
            return {"success": False, "error": f"Request {rid} not found"}
        
        visit_id = req["visit_id"]
        if delete_linked_visit and visit_id:
            try:
                conn.execute("DELETE FROM clinical_visits WHERE id = ?", (int(visit_id),))
            except Exception:
                pass
        
        conn.execute("DELETE FROM hc_request_items WHERE request_id = ?", (rid,))
        db_core.log_audit_event(conn, "request", rid, "delete", note="Request deleted", request_id=rid)
        conn.execute("DELETE FROM hc_requests WHERE id = ?", (rid,))
        
    conn.close()
    return {"success": True, "deleted_id": rid, "deleted_visit_id": visit_id}


def set_request_amount(request_id: str, items: list[dict[str, Any]] | None = None, amount: float | None = None) -> dict[str, Any]:
    """Give a request (typically a not-done one) its services and amount: price-list items, or one plain amount."""
    rid = str(request_id or "").strip()
    conn = get_connection()
    try:
        req = conn.execute("SELECT * FROM hc_requests WHERE id = ?", (rid,)).fetchone()
        if not req:
            return {"success": False, "error": f"Request {rid} not found"}
        old_items = [dict(r) for r in conn.execute("SELECT * FROM hc_request_items WHERE request_id = ?", (rid,))]
        with conn:
            total = 0.0
            if items:
                conn.execute("DELETE FROM hc_request_items WHERE request_id = ?", (rid,))
                for it in items:
                    qty = max(1, int(it.get("qty") or 1))
                    price = max(0.0, float(it.get("unit_price") or 0))
                    line = round(qty * price, 2)
                    total += line
                    conn.execute("INSERT INTO hc_request_items (request_id, service_code, service_name, qty, unit_price, "
                                 "line_total) VALUES (?, ?, ?, ?, ?, ?)",
                                 (rid, str(it.get("service_code") or ""), str(it.get("service_name") or ""), qty, price, line))
            else:
                total = max(0.0, float(amount or 0))
            total = round(total * (1 - float(req["discount_pct"] or 0) / 100.0), 2)
            conn.execute("UPDATE hc_requests SET total_amount = ?, updated_at = ? WHERE id = ?", (total, time.time(), rid))
            db_core.log_audit_event(conn, "request", rid, "amount", request_id=rid,
                                    old_value={"total_amount": req["total_amount"], "items": old_items},
                                    new_value={"total_amount": total, "items": items or []},
                                    note=f"Amount set to {total:,.2f} EGP")
    finally:
        conn.close()
    return {"success": True, "total_amount": total}


def delete_done_request(request_id: str) -> dict[str, Any]:
    """Delete a completed request and its visit, after an encrypted backup; the audit event keeps both old rows."""
    rid = str(request_id or "").strip()
    conn = get_connection()
    try:
        req = conn.execute("SELECT * FROM hc_requests WHERE id = ?", (rid,)).fetchone()
        if not req:
            return {"success": False, "error": f"Request {rid} not found"}
        req_d = dict(req)
        visit = conn.execute("SELECT * FROM clinical_visits WHERE id = ?", (req_d.get("visit_id") or 0,)).fetchone()
        visit_d = dict(visit) if visit else None
        items = [dict(r) for r in conn.execute("SELECT * FROM hc_request_items WHERE request_id = ?", (rid,))]
    finally:
        conn.close()
    backup = db_core.backup_database(reason="pre_delete_visit")["filename"]   # no backup, no delete
    conn = get_connection()
    try:
        with conn:
            if visit_d:
                conn.execute("DELETE FROM clinical_visits WHERE id = ?", (visit_d["id"],))
            conn.execute("DELETE FROM hc_request_items WHERE request_id = ?", (rid,))
            conn.execute("DELETE FROM hc_requests WHERE id = ?", (rid,))
            db_core.log_audit_event(
                conn, "request", rid, "delete", request_id=rid, from_status=str(req_d.get("status") or ""),
                old_value={"request": req_d, "items": items, "visit": visit_d}, new_value={"backup": backup},
                note=f"Completed visit deleted ({req_d.get('patient_pin')}, {str(req_d.get('scheduled_at') or '')[:10]}, "
                     f"{float(req_d.get('total_amount') or 0):,.2f} EGP); backup {backup}")
    finally:
        conn.close()
    return {"success": True, "deleted_id": rid, "deleted_visit_id": visit_d["id"] if visit_d else None, "backup": backup}


def batch_update_requests(request_ids: list[str], updates: dict[str, Any]) -> dict[str, Any]:
    """Applies bulk updates or deletion across multiple requests atomically."""
    if not request_ids:
        return {"success": False, "error": "No request IDs provided"}

    action = updates.get("action", "update")
    # deleting takes a backup first (as deleting a completed visit does), so it can be undone
    backup = db_core.backup_database(reason="pre_delete_requests")["filename"] if action == "delete" else ""
    conn = get_connection()
    updated_count = 0

    with conn:
        if action == "delete":
            for rid in request_ids:
                rid_clean = str(rid).strip()
                req = conn.execute("SELECT * FROM hc_requests WHERE id = ?", (rid_clean,)).fetchone()
                if req and req["visit_id"]:
                    try:
                        conn.execute("DELETE FROM clinical_visits WHERE id = ?", (int(req["visit_id"]),))
                    except Exception:
                        pass
                conn.execute("DELETE FROM hc_request_items WHERE request_id = ?", (rid_clean,))
                db_core.log_audit_event(conn, "request", rid_clean, "delete", request_id=rid_clean,
                                        old_value=dict(req) if req else None, new_value={"backup": backup},
                                        note=f"Bulk deleted request; backup {backup}")
                cur = conn.execute("DELETE FROM hc_requests WHERE id = ?", (rid_clean,))
                updated_count += cur.rowcount
        else:
            set_clauses = ["updated_at = ?"]
            params: list[Any] = [time.time()]

            if "assigned_staff_id" in updates:
                set_clauses.append("assigned_staff_id = ?")
                params.append(str(updates["assigned_staff_id"]).strip())

            if "scheduled_at" in updates:
                set_clauses.append("scheduled_at = ?")
                params.append(str(updates["scheduled_at"]).strip())

            if "scheduled_time" in updates:
                set_clauses.append("scheduled_time = ?")
                params.append(str(updates["scheduled_time"]).strip())

            if "payment_method" in updates:
                set_clauses.append("payment_method = ?")
                params.append(str(updates["payment_method"]).strip())

            if "receipt_number" in updates:
                set_clauses.append("receipt_number = ?")
                params.append(str(updates["receipt_number"]).strip())

            if len(set_clauses) > 1:
                set_sql = ", ".join(set_clauses)
                for rid in request_ids:
                    rid_clean = str(rid).strip()
                    cur = conn.execute(f"UPDATE hc_requests SET {set_sql} WHERE id = ?", params + [rid_clean])
                    if cur.rowcount > 0:
                        updated_count += cur.rowcount
                        req = conn.execute("SELECT visit_id FROM hc_requests WHERE id = ?", (rid_clean,)).fetchone()
                        if req and req["visit_id"]:
                            v_sets = []
                            v_params = []
                            if "assigned_staff_id" in updates:
                                v_sets.append("doctor_id = ?")
                                v_params.append(str(updates["assigned_staff_id"]).strip())
                            if "scheduled_at" in updates:
                                v_sets.append("visit_date = ?")
                                v_params.append(str(updates["scheduled_at"]).strip())
                            if "payment_method" in updates:
                                v_sets.append("payment_method = ?")
                                v_params.append(str(updates["payment_method"]).strip())
                            if "receipt_number" in updates:
                                v_sets.append("receipt_number = ?")
                                v_params.append(str(updates["receipt_number"]).strip())
                            if v_sets:
                                conn.execute(f"UPDATE clinical_visits SET {', '.join(v_sets)} WHERE id = ?", v_params + [int(req["visit_id"])])

    conn.close()
    return {"success": True, "updated_count": updated_count, "action": action, "backup": backup}


def update_request(request_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    """Updates editable fields on a single request and syncs linked clinical_visits."""
    rid_clean = str(request_id).strip()
    conn = get_connection()
    req = conn.execute("SELECT * FROM hc_requests WHERE id = ?", (rid_clean,)).fetchone()
    if not req:
        conn.close()
        return {"success": False, "error": f"Request '{rid_clean}' not found"}

    now = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))

    allowed_str_fields = {
        "channel", "priority", "service_type", "requested_at", "scheduled_at",
        "assigned_staff_id", "receipt_number", "payment_method", "discount_reason", "notes", "scheduled_time",
    }
    set_clauses = ["updated_at = ?"]
    params: list[Any] = [now]

    for f in allowed_str_fields:
        if f in updates and updates[f] is not None:
            set_clauses.append(f"{f} = ?")
            params.append(str(updates[f]).strip())

    if "total_amount" in updates and updates["total_amount"] is not None and str(updates["total_amount"]).strip() != "":
        try:
            amt = max(0.0, float(updates["total_amount"]))
            set_clauses.append("total_amount = ?")
            params.append(amt)
        except (TypeError, ValueError):
            pass

    if "discount_pct" in updates and updates["discount_pct"] is not None and str(updates["discount_pct"]).strip() != "":
        try:
            dpct = max(0.0, min(100.0, float(updates["discount_pct"])))
            set_clauses.append("discount_pct = ?")
            params.append(dpct)
        except (TypeError, ValueError):
            pass

    add_staff_json = None
    if "additional_staff_ids" in updates and updates["additional_staff_ids"] is not None:
        raw_add = updates["additional_staff_ids"]
        if isinstance(raw_add, list):
            cleaned = [str(x).strip() for x in raw_add if str(x).strip()]
        elif isinstance(raw_add, str):
            try:
                parsed = json.loads(raw_add)
                cleaned = [str(x).strip() for x in parsed if str(x).strip()] if isinstance(parsed, list) else []
            except Exception:
                cleaned = [x.strip() for x in raw_add.split(",") if x.strip()]
        else:
            cleaned = []
        add_staff_json = json.dumps(cleaned)
        set_clauses.append("additional_staff_ids = ?")
        params.append(add_staff_json)

    with conn:
        if len(set_clauses) > 1:
            conn.execute(f"UPDATE hc_requests SET {', '.join(set_clauses)} WHERE id = ?", params + [rid_clean])

        if req["visit_id"]:
            v_sets = []
            v_params: list[Any] = []
            visit_map = {
                "assigned_staff_id": "doctor_id",
                "scheduled_at": "visit_date",
                "payment_method": "payment_method",
                "receipt_number": "receipt_number",
                "service_type": "service_type",
                "notes": "notes",
            }
            for rk, vk in visit_map.items():
                if rk in updates and updates[rk] is not None:
                    v_sets.append(f"{vk} = ?")
                    v_params.append(str(updates[rk]).strip())
            if "total_amount" in updates and updates["total_amount"] is not None and str(updates["total_amount"]).strip() != "":
                try:
                    new_amt = max(0.0, float(updates["total_amount"]))
                    old = conn.execute("SELECT amount, amount_paid, remaining_amount FROM clinical_visits WHERE id = ?",
                                       (int(req["visit_id"]),)).fetchone()
                    v_sets.append("amount = ?")
                    v_params.append(new_amt)
                    if old is not None and abs(float(old["amount"] or 0) - new_amt) > 0.005:
                        # a settled visit stays settled; an open balance follows the new amount
                        paid = new_amt if float(old["remaining_amount"] or 0) < 0.01 else min(new_amt, float(old["amount_paid"] or 0))
                        v_sets += ["amount_paid = ?", "remaining_amount = ?"]
                        v_params += [round(paid, 2), round(max(0.0, new_amt - paid), 2)]
                except (TypeError, ValueError):
                    pass
            if add_staff_json is not None:
                v_sets.append("additional_staff_ids = ?")
                v_params.append(add_staff_json)
            if v_sets:
                conn.execute(
                    f"UPDATE clinical_visits SET {', '.join(v_sets)} WHERE id = ?",
                    v_params + [int(req["visit_id"])],
                )

        conn.execute(
            """
            INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str, user_id, record_type, action)
            VALUES (?, 'edited', ?, ?, 'Request details updated from detail drawer', ?, ?, ?, 'request', 'update')
            """,
            (rid_clean, req["status"], req["status"], now, now_str, db_core._resolve_actor()),
        )

    conn.close()
    return {"success": True, "request": get_request(rid_clean)}


def get_request_analytics(
    date_from: str = "",
    date_to: str = "",
    service_type: str = ""
) -> dict[str, Any]:
    """Generates comprehensive analytics: funnel, conversion %, not-done Pareto, turnaround times, backlog aging, and financials."""
    conn = get_connection()
    st = str(service_type or "").strip().lower()

    where_clauses = ["1=1"]
    params: list[Any] = []

    if st and st != "all":
        where_clauses.append("service_type = ?")
        params.append(st)

    if date_from:
        where_clauses.append("DATE(received_at) >= DATE(?)")
        params.append(date_from)
    if date_to:
        where_clauses.append("DATE(received_at) <= DATE(?)")
        params.append(date_to)

    where_sql = " AND ".join(where_clauses)

    # 1. Funnel counts
    status_counts = dict(conn.execute(f"""
        SELECT status, count(*) FROM hc_requests WHERE {where_sql} GROUP BY status
    """, params).fetchall())

    received_cnt = status_counts.get("received", 0)
    arranging_cnt = status_counts.get("arranging", 0)
    done_cnt = status_counts.get("done", 0)
    not_done_cnt = status_counts.get("not_done", 0)
    total_cnt = sum(status_counts.values())

    conversion_rate = round((done_cnt / total_cnt * 100), 1) if total_cnt > 0 else 0.0

    # 2. Conversion by service type
    svc_breakdown = []
    svc_rows = conn.execute("""
        SELECT service_type,
               count(*) AS total,
               sum(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_c,
               sum(CASE WHEN status = 'not_done' THEN 1 ELSE 0 END) AS not_done_c,
               sum(CASE WHEN status = 'arranging' THEN 1 ELSE 0 END) AS arranging_c,
               sum(CASE WHEN status = 'received' THEN 1 ELSE 0 END) AS received_c,
               sum(total_amount) AS booked_rev,
               sum(CASE WHEN status = 'done' THEN total_amount ELSE 0 END) AS collected_rev
        FROM hc_requests
        GROUP BY service_type
        ORDER BY total DESC
    """).fetchall()

    for r in svc_rows:
        tot = r["total"]
        dn = r["done_c"] or 0
        c_rate = round((dn / tot * 100), 1) if tot > 0 else 0.0
        svc_breakdown.append({
            "service_type": r["service_type"],
            "service_name": HOMECARE_SERVICES.get(r["service_type"], {}).get("name", r["service_type"]),
            "icon": HOMECARE_SERVICES.get(r["service_type"], {}).get("icon", "🩺"),
            "total": tot,
            "done": dn,
            "arranging": r["arranging_c"] or 0,
            "received": r["received_c"] or 0,
            "not_done": r["not_done_c"] or 0,
            "conversion_rate": c_rate,
            "booked_revenue": float(r["booked_rev"] or 0.0),
            "collected_revenue": float(r["collected_rev"] or 0.0)
        })

    # 3. Not-Done Pareto
    pareto_rows = conn.execute(f"""
        SELECT not_done_reason,
               not_done_stage,
               count(*) AS count,
               sum(total_amount) AS lost_amount
        FROM hc_requests
        WHERE status = 'not_done' AND not_done_reason != '' AND {where_sql}
        GROUP BY not_done_reason, not_done_stage
        ORDER BY count DESC
    """, params).fetchall()

    total_lost_cnt = sum(r["count"] for r in pareto_rows) or 1
    not_done_pareto = []
    cum_pct = 0.0
    for r in pareto_rows:
        pct = round((r["count"] / total_lost_cnt * 100), 1)
        cum_pct = round(cum_pct + pct, 1)
        # find category
        cat_r = conn.execute("SELECT category FROM hc_not_done_reasons WHERE reason_text = ?", (r["not_done_reason"],)).fetchone()
        cat_name = cat_r[0] if cat_r else "General"
        not_done_pareto.append({
            "reason": r["not_done_reason"],
            "category": cat_name,
            "stage": r["not_done_stage"] or "intake",
            "count": r["count"],
            "lost_amount": float(r["lost_amount"] or 0.0),
            "percentage": pct,
            "cumulative_pct": min(100.0, cum_pct)
        })

    # 4. Financial totals
    rev_row = conn.execute(f"""
        SELECT sum(total_amount) AS booked,
               sum(CASE WHEN status = 'done' THEN total_amount ELSE 0 END) AS collected,
               sum(CASE WHEN status = 'not_done' THEN total_amount ELSE 0 END) AS lost
        FROM hc_requests
        WHERE {where_sql}
    """, params).fetchone()

    financials = {
        "booked_egp": float(rev_row["booked"] or 0.0) if rev_row else 0.0,
        "collected_egp": float(rev_row["collected"] or 0.0) if rev_row else 0.0,
        "lost_egp": float(rev_row["lost"] or 0.0) if rev_row else 0.0
    }

    # 5. Backlog Aging for active requests (received + arranging)
    now_ts = time.time()
    active_rows = conn.execute(f"""
        SELECT id, created_at, is_legacy, status FROM hc_requests WHERE status IN ('received', 'arranging') AND {where_sql}
    """, params).fetchall()

    aging = {
        "under_4h": {"count": 0, "legacy": 0, "new": 0, "ids": []},
        "4_to_24h": {"count": 0, "legacy": 0, "new": 0, "ids": []},
        "1_to_3d": {"count": 0, "legacy": 0, "new": 0, "ids": []},
        "over_3d": {"count": 0, "legacy": 0, "new": 0, "ids": []},
    }

    for r in active_rows:
        age_hours = max(0.0, (now_ts - float(r["created_at"] or now_ts)) / 3600.0)
        is_leg = bool(r["is_legacy"])
        tag = "legacy" if is_leg else "new"
        rid = str(r["id"])

        if age_hours < 4:
            aging["under_4h"]["count"] += 1
            aging["under_4h"][tag] += 1
            aging["under_4h"]["ids"].append(rid)
        elif age_hours < 24:
            aging["4_to_24h"]["count"] += 1
            aging["4_to_24h"][tag] += 1
            aging["4_to_24h"]["ids"].append(rid)
        elif age_hours < 72:
            aging["1_to_3d"]["count"] += 1
            aging["1_to_3d"][tag] += 1
            aging["1_to_3d"]["ids"].append(rid)
        else:
            aging["over_3d"]["count"] += 1
            aging["over_3d"][tag] += 1
            aging["over_3d"]["ids"].append(rid)

    # 6. Legacy incomplete analysis
    legacy_incomplete = conn.execute("""
        SELECT count(*) AS total_legacy,
               sum(CASE WHEN receipt_number IS NULL OR TRIM(receipt_number) = '' THEN 1 ELSE 0 END) AS missing_receipt,
               sum(CASE WHEN assigned_staff_id IS NULL OR TRIM(assigned_staff_id) = '' OR assigned_staff_id = '0' OR assigned_staff_id LIKE '%UNASSIGNED%' OR assigned_staff_id LIKE '%PENDING%' THEN 1 ELSE 0 END) AS unassigned_staff
        FROM hc_requests
        WHERE is_legacy = 1 AND status = 'arranging'
    """).fetchone()

    conn.close()
    return {
        "funnel": {
            "received": received_cnt,
            "arranging": arranging_cnt,
            "done": done_cnt,
            "not_done": not_done_cnt,
            "total": total_cnt,
            "conversion_rate": conversion_rate
        },
        "financials": financials,
        "services_breakdown": svc_breakdown,
        "not_done_pareto": not_done_pareto,
        "backlog_aging": aging,
        "legacy_data_status": {
            "total_legacy_arranging": legacy_incomplete["total_legacy"] or 0,
            "missing_receipt": legacy_incomplete["missing_receipt"] or 0,
            "unassigned_staff": legacy_incomplete["unassigned_staff"] or 0,
        }
    }


def resolve_entity_detail(entity_type: str, entity_id: str) -> dict[str, Any]:
    """Universal Entity Resolver for Slide-over Drawer.

    Supports:
    - 'patient': profile, all requests, all visits, target progress, paid/remaining amounts, not-done history.
    - 'staff': staff details, position, total visits completed, open arranging requests, unique patients, revenue generated.
    - 'service': service catalog info, smart name, cash & international tariffs, visit counts, request counts, performing staff.
    - 'receipt': receipt number, list of linked visits, patients, amounts, duplicate alert status.
    - 'request': complete request object, pre-list items, timeline history, linked visit details.
    - 'visit': clinical session visit record, patient details, staff details, linked request details.
    """
    etype = str(entity_type or "").strip().lower()
    eid = str(entity_id or "").strip()

    conn = get_connection()
    res: dict[str, Any] = {"entity_type": etype, "entity_id": eid, "found": False}

    if etype == "patient":
        p_row = conn.execute("SELECT * FROM clinical_patients WHERE pin = ?", (eid,)).fetchone()
        if not p_row:
            # check if patient exists by name or partial match
            p_row = conn.execute("SELECT * FROM clinical_patients WHERE LOWER(name) LIKE ?", (f"%{eid.lower()}%",)).fetchone()

        if p_row:
            p_data = dict(p_row)
            pin = p_data["pin"]
            res["found"] = True
            res["patient"] = p_data

            # Requests
            req_rows = conn.execute(
                "SELECT id, service_type, status, requested_at, total_amount, receipt_number, created_at, is_legacy FROM hc_requests WHERE patient_pin = ? ORDER BY created_at DESC",
                (pin,)
            ).fetchall()
            res["requests"] = [dict(r) for r in req_rows]

            # Visits
            vis_rows = conn.execute(
                "SELECT id, visit_date, service_type, service_name, doctor_id, amount, payment_method, amount_paid, remaining_amount, receipt_number FROM clinical_visits WHERE patient_pin = ? ORDER BY visit_date DESC",
                (pin,)
            ).fetchall()
            res["visits"] = [dict(r) for r in vis_rows]

            # Financial summary
            fin = conn.execute("""
                SELECT sum(amount) AS total_amount, sum(amount_paid) AS total_paid, sum(remaining_amount) AS total_remaining
                FROM clinical_visits WHERE patient_pin = ?
            """, (pin,)).fetchone()
            res["financial_summary"] = {
                "total_billed": float(fin["total_amount"] or 0.0),
                "total_paid": float(fin["total_paid"] or 0.0),
                "total_remaining": float(fin["total_remaining"] or 0.0),
            }

            # Not done count
            res["not_done_count"] = conn.execute(
                "SELECT count(*) FROM hc_requests WHERE patient_pin = ? AND status = 'not_done'",
                (pin,)
            ).fetchone()[0]

    elif etype == "staff":
        s_row = conn.execute("SELECT * FROM hc_staff_master WHERE id = ?", (eid,)).fetchone()
        if not s_row:
            s_row = conn.execute("SELECT * FROM hc_staff_master WHERE LOWER(name) LIKE ?", (f"%{eid.lower()}%",)).fetchone()

        if s_row:
            s_data = dict(s_row)
            staff_id = s_data["id"]
            res["found"] = True
            res["staff"] = s_data

            # Completed visits
            v_rows = conn.execute("""
                SELECT v.id, v.patient_pin, p.name AS patient_name, v.visit_date, v.service_type, v.service_name, v.amount, v.receipt_number
                FROM clinical_visits v
                LEFT JOIN clinical_patients p ON v.patient_pin = p.pin
                WHERE v.doctor_id = ?
                ORDER BY v.visit_date DESC
            """, (staff_id,)).fetchall()
            res["completed_visits"] = [dict(r) for r in v_rows]
            res["total_visits_count"] = len(res["completed_visits"])
            res["total_revenue"] = sum(float(r["amount"] or 0.0) for r in res["completed_visits"])

            # Open arranging requests
            open_reqs = conn.execute("""
                SELECT r.id, r.patient_pin, p.name AS patient_name, r.service_type, r.requested_at, r.total_amount
                FROM hc_requests r
                LEFT JOIN clinical_patients p ON r.patient_pin = p.pin
                WHERE r.assigned_staff_id = ? AND r.status = 'arranging'
                ORDER BY r.created_at DESC
            """, (staff_id,)).fetchall()
            res["open_assignments"] = [dict(r) for r in open_reqs]

            # Unique patients
            res["unique_patients_count"] = conn.execute(
                "SELECT count(DISTINCT patient_pin) FROM clinical_visits WHERE doctor_id = ?",
                (staff_id,)
            ).fetchone()[0]

    elif etype == "service":
        c_row = conn.execute("SELECT * FROM hc_service_catalog WHERE code = ?", (eid.upper(),)).fetchone()
        if not c_row:
            c_row = conn.execute("SELECT * FROM hc_service_catalog WHERE LOWER(name) LIKE ?", (f"%{eid.lower()}%",)).fetchone()

        if c_row:
            c_data = dict(c_row)
            code = c_data["code"]
            res["found"] = True
            res["service"] = c_data

            # Total visits using this service
            v_count = conn.execute("SELECT count(*) FROM clinical_visits WHERE service_code = ?", (code,)).fetchone()[0]
            req_count = conn.execute("SELECT count(DISTINCT request_id) FROM hc_request_items WHERE service_code = ?", (code,)).fetchone()[0]
            res["total_visits"] = v_count
            res["total_requests"] = req_count

            # Performing staff
            staff_list = conn.execute("""
                SELECT DISTINCT s.id, s.name, s.position
                FROM clinical_visits v
                JOIN hc_staff_master s ON v.doctor_id = s.id
                WHERE v.service_code = ?
            """, (code,)).fetchall()
            res["performing_staff"] = [dict(s) for s in staff_list]

            # Patients who received or requested this service
            patient_list = conn.execute("""
                SELECT 
                    p.pin, 
                    p.name, 
                    COALESCE(p.district, 'Alexandria') AS district,
                    COALESCE(p.phone, '') AS phone,
                    COUNT(v.id) AS visits_count,
                    MAX(v.visit_date) AS last_visit_date,
                    COALESCE(SUM(v.amount), 0.0) AS total_spent
                FROM clinical_visits v
                JOIN clinical_patients p ON v.patient_pin = p.pin
                WHERE v.service_code = ?
                GROUP BY p.pin, p.name, p.district, p.phone
                ORDER BY visits_count DESC, last_visit_date DESC
            """, (code,)).fetchall()
            res["patients"] = [dict(p) for p in patient_list]

    elif etype == "receipt":
        clean_rcpt = eid.strip()
        v_rows = conn.execute("""
            SELECT v.id, v.patient_pin, p.name AS patient_name, v.doctor_id, s.name AS doctor_name, v.visit_date, v.service_type, v.service_code, v.service_name, v.amount, v.payment_method, v.receipt_number
            FROM clinical_visits v
            LEFT JOIN clinical_patients p ON v.patient_pin = p.pin
            LEFT JOIN hc_staff_master s ON v.doctor_id = s.id
            WHERE LOWER(TRIM(v.receipt_number)) = LOWER(TRIM(?))
        """, (clean_rcpt,)).fetchall()

        if v_rows:
            v_list = [dict(r) for r in v_rows]
            has_conflict = any(
                is_receipt_conflict(v_list[i], v_list[j])
                for i in range(len(v_list))
                for j in range(i + 1, len(v_list))
            )
            res["found"] = True
            res["receipt_number"] = clean_rcpt
            res["visits"] = v_list
            res["is_duplicate"] = has_conflict and ("inpatient" not in clean_rcpt.lower())
            res["total_amount"] = sum(float(r["amount"] or 0.0) for r in res["visits"])

    elif etype == "request":
        req = get_request(eid)
        if req:
            res["found"] = True
            res["request"] = req

    elif etype == "visit":
        try:
            vid = int(eid)
            v_row = conn.execute("SELECT * FROM clinical_visits WHERE id = ?", (vid,)).fetchone()
            if v_row:
                res["found"] = True
                res["visit"] = dict(v_row)
                # patient
                p_row = conn.execute("SELECT pin, name, phone, district FROM clinical_patients WHERE pin = ?", (v_row["patient_pin"],)).fetchone()
                res["patient"] = dict(p_row) if p_row else None
                # staff
                s_row = conn.execute("SELECT id, name, position FROM hc_staff_master WHERE id = ?", (v_row["doctor_id"],)).fetchone()
                res["staff"] = dict(s_row) if s_row else None
                # additional staff (second performer(s) stored in additional_staff_ids JSON)
                add_staff_list: list[dict[str, Any]] = []
                raw_add = v_row["additional_staff_ids"] if "additional_staff_ids" in v_row.keys() else None
                if raw_add:
                    import json as _json
                    try:
                        parsed_ids = _json.loads(raw_add) if isinstance(raw_add, str) else list(raw_add)
                    except Exception:
                        parsed_ids = []
                    for aid in parsed_ids:
                        aid_str = str(aid).strip()
                        if not aid_str:
                            continue
                        as_row = conn.execute(
                            "SELECT id, name, position FROM hc_staff_master WHERE id = ?",
                            (aid_str,),
                        ).fetchone()
                        if as_row:
                            add_staff_list.append(dict(as_row))
                        else:
                            pd_row = conn.execute(
                                "SELECT id, name, role_title AS position FROM clinical_staff WHERE id = ?",
                                (aid_str,),
                            ).fetchone()
                            add_staff_list.append(
                                dict(pd_row) if pd_row else {"id": aid_str, "name": aid_str, "position": ""}
                            )
                res["additional_staff"] = add_staff_list
                # linked request
                if v_row["request_id"]:
                    res["request"] = get_request(v_row["request_id"])
                # same-day co-performers / shifts for the same patient & date
                co_rows = conn.execute(
                    """
                    SELECT v.id, v.doctor_id, COALESCE(s.name, d.name, v.doctor_id) AS doctor_name, v.service_name
                    FROM clinical_visits v
                    LEFT JOIN hc_staff_master s ON v.doctor_id = s.id
                    LEFT JOIN clinical_staff d ON v.doctor_id = d.id
                    WHERE v.patient_pin = ? AND v.visit_date = ? AND v.id != ?
                    ORDER BY v.id ASC
                    """,
                    (v_row["patient_pin"], v_row["visit_date"], vid),
                ).fetchall()
                res["same_day_visits"] = [dict(r) for r in co_rows]
        except ValueError:
            pass

    conn.close()
    return res



# ---------------------------------------------------------------------------------------------
# Multi-visit schedules: one patient, several dated visits that are completed one by one
# ---------------------------------------------------------------------------------------------
def create_visit_schedule(
    patient_pin: str,
    service_type: str,
    visits: list[dict[str, Any]],
    assigned_staff_id: str = "",
    amount_each: float = 0.0,
    payment_method: str = "Cash",
    receipt_number: str = "",
    notes: str = "",
    channel: str = "Call Center",
    priority: str = "routine",
    items: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Creates one request per planned visit, all in Arrangement and linked by a schedule id.

    `visits` is a list of {"scheduled_at": "YYYY-MM-DD", "scheduled_time": "HH:MM"} (time optional). Each visit is later
    marked Done on its own (so each gets its own date, clinician and receipt if needed).
    """
    pin = str(patient_pin or "").strip()
    if not pin:
        raise ValueError("Patient PIN is required to schedule visits.")
    planned = []
    for v in visits or []:
        day = str((v or {}).get("scheduled_at") or "").strip()[:10]
        if day:
            datetime.date.fromisoformat(day)   # raises ValueError for a bad date
            planned.append((day, str((v or {}).get("scheduled_time") or "").strip()[:5]))
    if not planned:
        raise ValueError("Add at least one visit date.")
    if len(planned) > 120:
        raise ValueError("A schedule can have at most 120 visits.")
    stamp = time.strftime("%Y%m%d%H%M%S")
    schedule_id = f"SCH-{pin}-{stamp}"
    created: list[str] = []
    for seq, (day, hhmm) in enumerate(sorted(planned), start=1):
        req = create_request({
            "patient_pin": pin, "service_type": service_type, "channel": channel, "priority": priority,
            "notes": notes, "status": "arranging", "assigned_staff_id": assigned_staff_id,
            "scheduled_at": day, "payment_method": payment_method, "receipt_number": receipt_number,
            "total_amount": amount_each, "items": items or [],
        })
        conn = get_connection()
        try:
            with conn:
                conn.execute(
                    "UPDATE hc_requests SET scheduled_time = ?, schedule_id = ?, schedule_seq = ?, schedule_total = ? WHERE id = ?",
                    (hhmm, schedule_id, seq, len(planned), req["id"]))
                db_core.log_audit_event(conn, "request", req["id"], "schedule",
                                        new_value={"schedule_id": schedule_id, "visit": f"{seq}/{len(planned)}", "date": day, "time": hhmm},
                                        note=f"Visit {seq} of {len(planned)} scheduled for {day} {hhmm}".strip(), request_id=req["id"])
        finally:
            conn.close()
        created.append(req["id"])
    return {"schedule_id": schedule_id, "request_ids": created, "count": len(created)}


def list_schedule(schedule_id: str) -> list[dict[str, Any]]:
    """The visits of one schedule, in order, with their status."""
    conn = get_connection()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT id, status, scheduled_at, scheduled_time, schedule_seq, schedule_total, assigned_staff_id, receipt_number "
            "FROM hc_requests WHERE schedule_id = ? ORDER BY schedule_seq, scheduled_at", (schedule_id,)).fetchall()]
    finally:
        conn.close()



def link_request_to_visit(request_id: str, visit_id: int) -> dict[str, Any]:
    """Merge a request with a visit that already exists (for example one imported from Excel).

    The request becomes Done and takes the visit's clinician, date, receipt, payment and amount. The visit now points
    back to this request. A placeholder request that was created for that visit (an imported "legacy" row, or an
    earlier done request) is removed so the visit is not counted twice. A backup is taken first.
    """
    rid = str(request_id or "").strip()
    conn = get_connection()
    try:
        req = conn.execute("SELECT * FROM hc_requests WHERE id = ?", (rid,)).fetchone()
        if not req:
            raise ValueError(f"Request '{rid}' not found.")
        if req["status"] == "done" and req["visit_id"]:
            raise ValueError("This request is already completed and linked to a visit.")
        if str(req["patient_pin"] or "").upper().startswith("WA-"):
            raise ValueError("This request still has a temporary PIN. Give the patient the hospital PIN first (or merge the "
                             "patient into the registered one), then merge the visit.")
        v = conn.execute("SELECT * FROM clinical_visits WHERE id = ?", (int(visit_id),)).fetchone()
        if not v:
            raise ValueError("That visit no longer exists.")
        if str(v["patient_pin"]) != str(req["patient_pin"]):
            raise ValueError("The visit belongs to another patient. Merge the two patients first.")
        others = conn.execute("SELECT * FROM hc_requests WHERE visit_id = ? AND id <> ?", (int(visit_id), rid)).fetchall()
        for o in others:
            if not (o["is_legacy"] or o["status"] == "done"):
                raise ValueError(f"The visit is linked to the open request {o['id']}.")
        backup = db_core.backup_database(reason="pre_link_visit")["filename"]
        now = time.time()
        now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        with conn:
            conn.execute(
                "UPDATE hc_requests SET status = 'done', visit_id = ?, assigned_staff_id = ?, scheduled_at = ?, "
                "receipt_number = ?, payment_method = ?, total_amount = ?, updated_at = ? WHERE id = ?",
                (int(visit_id), str(v["doctor_id"] or ""), str(v["visit_date"] or "")[:10], str(v["receipt_number"] or ""),
                 str(v["payment_method"] or "Cash"), float(v["amount"] or 0), now, rid))
            conn.execute("UPDATE clinical_visits SET request_id = ? WHERE id = ?", (rid, int(visit_id)))
            removed = []
            for o in others:
                conn.execute("DELETE FROM hc_request_items WHERE request_id = ?", (o["id"],))
                conn.execute("DELETE FROM hc_requests WHERE id = ?", (o["id"],))
                removed.append(o["id"])
                db_core.log_audit_event(conn, "request", o["id"], "delete", request_id=o["id"],
                                        note=f"Merged into {rid}: the visit #{visit_id} now belongs to that request")
            conn.execute(
                "INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, "
                "created_str, user_id, record_type, action) VALUES (?, 'merged', ?, 'done', ?, ?, ?, ?, 'request', 'merge')",
                (rid, req["status"], f"Merged with visit #{visit_id} (receipt {v['receipt_number'] or '-'}); replaced {', '.join(removed) or 'nothing'}",
                 now, now_str, db_core._resolve_actor()))
        return {"request_id": rid, "visit_id": int(visit_id), "removed": removed, "backup": backup}
    finally:
        conn.close()
