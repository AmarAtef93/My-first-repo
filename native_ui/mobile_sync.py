"""Desktop side of the clinician phone app (see mobile_server/ and docs/MOBILE_APP.md).

The desktop stays the system of record. A sync:
  1. sends who may sign in on a phone (staff ID, name, salted PBKDF2 hash of the PIN; the PIN itself never leaves
     this PC and is not stored here either);
  2. sends each enabled clinician's open visits (in Arrangement, from 3 days ago to 7 days ahead, or undated) with
     only what the clinician needs at the door: patient name, mobile, district, service, items, time, notes;
  3. fetches the visit reports written on the phones into the "Phone reports" inbox and acknowledges them (the
     server deletes acknowledged reports after a few days).
Nothing a phone sends changes a visit by itself: a coordinator applies (or rejects) each report.

Connection settings live in `mobile_sync.json` in the data folder; the desktop key is encrypted with Windows DPAPI
(tied to this Windows account), like the backups.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

import app_paths
import db
import db_core
import service_categories

PBKDF2_ROUNDS = 200_000          # must match mobile_server/app.py
DAYS_BACK, DAYS_AHEAD = 3, 7
_Transport = Callable[[str, str, dict | None], dict]
transport: _Transport | None = None    # tests plug the server in here instead of the network


# ---- settings ---------------------------------------------------------------------------------------------------
def _cfg_path() -> str:
    return os.path.join(app_paths.DATA_DIR, "mobile_sync.json")


def load_config() -> dict[str, Any]:
    try:
        with open(_cfg_path(), encoding="utf-8") as fh:
            cfg = json.load(fh)
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict[str, Any]) -> None:
    tmp = _cfg_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=1)
    os.replace(tmp, _cfg_path())


def _protect(text: str) -> str:
    try:
        return "dpapi:" + db_core._dpapi_protect(text.encode()).hex()
    except Exception:                     # not on Windows (tests): keep it obfuscated only
        return "plain:" + text.encode().hex()


def _unprotect(blob: str) -> str:
    kind, _, hexdata = (blob or "").partition(":")
    raw = bytes.fromhex(hexdata or "")
    return (db_core._dpapi_unprotect(raw) if kind == "dpapi" else raw).decode() if raw else ""


def server_url() -> str:
    return str(load_config().get("url") or "").rstrip("/")


def configured() -> bool:
    cfg = load_config()
    return bool(cfg.get("url") and cfg.get("key"))


def set_server(url: str) -> None:
    url = url.strip().rstrip("/")
    p = urllib.parse.urlparse(url)
    local = p.hostname in ("localhost", "127.0.0.1")
    if p.scheme not in ("https", "http") or not p.hostname or (p.scheme == "http" and not local):
        raise ValueError("Enter the server address starting with https:// (patient data must travel encrypted).")
    cfg = load_config()
    cfg["url"] = url
    save_config(cfg)


def new_desk_key() -> str:
    """Create the desktop key and return the SHA-256 the server needs (DESK_KEY_SHA256). The key stays here."""
    key = secrets.token_urlsafe(32)
    cfg = load_config()
    cfg["key"] = _protect(key)
    save_config(cfg)
    return hashlib.sha256(key.encode()).hexdigest()


def desk_key_hash() -> str:
    key = _unprotect(load_config().get("key") or "")
    return hashlib.sha256(key.encode()).hexdigest() if key else ""


# ---- HTTP -------------------------------------------------------------------------------------------------------
def _call(method: str, path: str, body: dict | None = None) -> dict:
    if transport is not None:
        return transport(method, path, body)
    url = server_url()
    key = _unprotect(load_config().get("key") or "")
    if not url or not key:
        raise RuntimeError("The phone app is not set up yet (server address and desktop key).")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-Desk-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:   # certificate checked by default
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            msg = json.loads(exc.read() or b"{}").get("error") or str(exc)
        except ValueError:
            msg = str(exc)
        raise RuntimeError(f"Server refused ({exc.code}): {msg}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not reach the server: {getattr(exc, 'reason', exc)}") from None


# ---- local tables -----------------------------------------------------------------------------------------------
def _conn():
    conn = db.get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS mobile_staff (staff_id TEXT PRIMARY KEY, pin_hash TEXT NOT NULL, pin_salt TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1, updated_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS mobile_reports (report_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, staff_id TEXT NOT NULL,
            payload TEXT NOT NULL, received_at REAL NOT NULL, state TEXT NOT NULL DEFAULT 'new',
            state_note TEXT NOT NULL DEFAULT '', handled_at REAL);
    """)
    return conn


def set_pin(staff_id: str, pin: str) -> None:
    pin = str(pin or "").strip()
    if not (pin.isdigit() and 6 <= len(pin) <= 8):          # 6+ digits: a guessed PIN must take months, not days
        raise ValueError("The PIN must be 6 to 8 digits.")
    salt = secrets.token_bytes(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()
    conn = _conn()
    try:
        with conn:
            conn.execute("INSERT INTO mobile_staff (staff_id, pin_hash, pin_salt, active, updated_at) VALUES (?, ?, ?, 1, ?) "
                         "ON CONFLICT(staff_id) DO UPDATE SET pin_hash = excluded.pin_hash, pin_salt = excluded.pin_salt, "
                         "active = 1, updated_at = excluded.updated_at", (str(staff_id), h, salt, time.time()))
            db_core.log_audit_event(conn, "mobile", str(staff_id), "pin", note="Phone app PIN set (the PIN is not stored)")
    finally:
        conn.close()


def set_active(staff_id: str, active: bool) -> None:
    conn = _conn()
    try:
        with conn:
            conn.execute("UPDATE mobile_staff SET active = ?, updated_at = ? WHERE staff_id = ?",
                         (1 if active else 0, time.time(), str(staff_id)))
            db_core.log_audit_event(conn, "mobile", str(staff_id), "enable" if active else "disable",
                                    note=f"Phone app access {'enabled' if active else 'disabled'}")
    finally:
        conn.close()


def staff_access() -> list[dict[str, Any]]:
    """Clinicians with phone access, plus everyone who has a visit in Arrangement (so a PIN can be given)."""
    conn = _conn()
    try:
        rows = [dict(r) for r in conn.execute("""
            SELECT m.staff_id, m.active, m.updated_at,
                   COALESCE(s.name, c.name, m.staff_id) AS name
            FROM mobile_staff m LEFT JOIN hc_staff_master s ON s.id = m.staff_id LEFT JOIN clinical_staff c ON c.id = m.staff_id""")]
        known = {r["staff_id"] for r in rows}
        for r in conn.execute("""
            SELECT r.assigned_staff_id AS staff_id, COALESCE(s.name, c.name, r.assigned_staff_id) AS name, COUNT(*) AS n
            FROM hc_requests r LEFT JOIN hc_staff_master s ON s.id = r.assigned_staff_id
            LEFT JOIN clinical_staff c ON c.id = r.assigned_staff_id
            WHERE r.status = 'arranging' AND TRIM(COALESCE(r.assigned_staff_id, '')) NOT IN ('', '0')
            GROUP BY r.assigned_staff_id"""):
            if r["staff_id"] not in known and "UNASSIGNED" not in str(r["staff_id"]).upper():
                rows.append({"staff_id": r["staff_id"], "active": None, "updated_at": None, "name": r["name"]})
        open_n = {r[0]: r[1] for r in conn.execute(
            "SELECT assigned_staff_id, COUNT(*) FROM hc_requests WHERE status = 'arranging' GROUP BY assigned_staff_id")}
    finally:
        conn.close()
    for r in rows:
        r["open_visits"] = open_n.get(r["staff_id"], 0)
        r["access"] = "On" if r["active"] == 1 else ("Off" if r["active"] == 0 else "No PIN yet")
    rows.sort(key=lambda r: (r["active"] != 1, str(r["name"]).casefold()))
    return rows


# ---- what goes to the phones ------------------------------------------------------------------------------------
def build_assignments(today: datetime.date | None = None) -> list[dict[str, Any]]:
    from . import data as ui_data, i18n
    d0 = (today or datetime.date.today()) - datetime.timedelta(days=DAYS_BACK)
    d1 = (today or datetime.date.today()) + datetime.timedelta(days=DAYS_AHEAD)
    conn = _conn()
    try:
        enabled = {r[0] for r in conn.execute("SELECT staff_id FROM mobile_staff WHERE active = 1")}
        reqs = [dict(r) for r in conn.execute("""
            SELECT r.id, r.assigned_staff_id, r.scheduled_at, COALESCE(r.scheduled_time, '') AS scheduled_time,
                   r.service_type, r.total_amount, COALESCE(r.notes, '') AS notes, r.receipt_number, r.payment_method,
                   r.schedule_seq, r.schedule_total, p.name AS patient_name, COALESCE(p.name_ar, '') AS patient_name_ar,
                   r.patient_pin, COALESCE(p.phone, '') AS phone, COALESCE(p.district, '') AS district
            FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
            WHERE r.status = 'arranging'""")]
        items: dict[str, list[dict[str, Any]]] = {}
        for it in conn.execute("SELECT request_id, service_code, service_name, qty FROM hc_request_items"):
            items.setdefault(it["request_id"], []).append(
                {"code": it["service_code"], "name": it["service_name"], "qty": int(it["qty"] or 1),
                 "name_ar": " + ".join(service_categories.CODE_ARABIC.get(c, "") for c in
                                       service_categories.split_codes(it["service_code"]) if service_categories.CODE_ARABIC.get(c))})
    finally:
        conn.close()
    out = []
    for r in reqs:
        sid = str(r["assigned_staff_id"] or "")
        day = str(r["scheduled_at"] or "")[:10]
        if sid not in enabled or (day and not (d0.isoformat() <= day <= d1.isoformat())):
            continue
        out.append({
            "request_id": r["id"], "staff_id": sid, "date": day,
            "time": r["scheduled_time"] or (str(r["scheduled_at"])[11:16] if len(str(r["scheduled_at"] or "")) > 10 else ""),
            "patient_name": r["patient_name"] or "", "patient_name_ar": r["patient_name_ar"], "patient_pin": r["patient_pin"],
            "phone": r["phone"], "district": r["district"], "service_type": r["service_type"],
            "service": ui_data.service_name(r["service_type"]),
            "service_ar": i18n.translate(ui_data.service_name(r["service_type"]), "ar"),
            "items": items.get(r["id"], []),
            "amount": float(r["total_amount"] or 0), "notes": r["notes"], "receipt_number": r["receipt_number"] or "",
            "payment_method": r["payment_method"] or "Cash",
            "schedule": f"{r['schedule_seq']}/{r['schedule_total']}" if r["schedule_total"] else "",
        })
    return out


def staff_payload() -> list[dict[str, Any]]:
    conn = _conn()
    try:
        return [{"staff_id": r["staff_id"], "name": r["name"], "pin_hash": r["pin_hash"], "pin_salt": r["pin_salt"],
                 "active": bool(r["active"])} for r in conn.execute("""
            SELECT m.*, COALESCE(s.name, c.name, m.staff_id) AS name FROM mobile_staff m
            LEFT JOIN hc_staff_master s ON s.id = m.staff_id LEFT JOIN clinical_staff c ON c.id = m.staff_id""")]
    finally:
        conn.close()


# ---- sync -------------------------------------------------------------------------------------------------------
def sync() -> dict[str, Any]:
    """Send access and visits, fetch new reports. Returns counts; raises RuntimeError when the server is unreachable."""
    staff = staff_payload()
    _call("PUT", "/api/desk/staff", {"staff": staff, "replace": True})
    assignments = build_assignments()
    _call("PUT", "/api/desk/assignments", {"assignments": assignments})
    got = _call("GET", "/api/desk/reports").get("reports") or []
    new = 0
    conn = _conn()
    try:
        with conn:
            for rep in got:
                rid = str(rep.get("report_id") or "")
                if not rid:
                    continue
                cur = conn.execute("INSERT OR IGNORE INTO mobile_reports (report_id, request_id, staff_id, payload, received_at) "
                                   "VALUES (?, ?, ?, ?, ?)", (rid, str(rep.get("request_id") or ""), str(rep.get("staff_id") or ""),
                                                             json.dumps(rep, ensure_ascii=False), time.time()))
                new += cur.rowcount
            if new:
                db_core.log_audit_event(conn, "mobile", "sync", "receive", note=f"{new} phone report(s) received")
    finally:
        conn.close()
    if got:
        _call("POST", "/api/desk/reports/ack", {"ids": [r.get("report_id") for r in got]})
    cfg = load_config()
    cfg["last_sync"] = time.strftime("%Y-%m-%d %H:%M")
    save_config(cfg)
    return {"staff": len(staff), "visits": len(assignments), "new_reports": new}


def reports(state: str = "new") -> list[dict[str, Any]]:
    conn = _conn()
    try:
        rows = [dict(r) for r in conn.execute("""
            SELECT m.*, r.patient_pin, COALESCE(p.name, r.patient_pin) AS patient_name, r.service_type, r.status AS request_status,
                   COALESCE(s.name, c.name, m.staff_id) AS staff_name, r.scheduled_at
            FROM mobile_reports m LEFT JOIN hc_requests r ON r.id = m.request_id
            LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
            LEFT JOIN hc_staff_master s ON s.id = m.staff_id LEFT JOIN clinical_staff c ON c.id = m.staff_id
            WHERE (? = 'all' OR m.state = ?) ORDER BY m.received_at DESC""", (state, state))]
    finally:
        conn.close()
    for r in rows:
        p = json.loads(r["payload"] or "{}")
        r.update({k: p.get(k) for k in ("status", "arrived_at", "finished_at", "receipt_number", "payment_method",
                                         "amount_collected", "not_done_reason", "notes", "vitals", "procedures_done")})
        r["summary"] = summary(p)
    return rows


def pending_count() -> int:
    conn = _conn()
    try:
        return int(conn.execute("SELECT COUNT(*) FROM mobile_reports WHERE state = 'new'").fetchone()[0])
    finally:
        conn.close()


def summary(p: dict[str, Any]) -> str:
    """One line for the inbox and for the visit notes: times, procedures, vitals, notes."""
    bits = []
    if p.get("arrived_at") or p.get("finished_at"):
        bits.append(f"{p.get('arrived_at') or '?'}-{p.get('finished_at') or '?'}")
    procs = p.get("procedures_done")
    if procs:                                         # a malformed report must not break the whole inbox
        bits.append("procedures: " + (", ".join(map(str, procs)) if isinstance(procs, list) else str(procs)))
    vitals = p.get("vitals")
    v = {k: x for k, x in vitals.items() if x} if isinstance(vitals, dict) else {}
    if v:
        names = {"bp": "BP", "pulse": "pulse", "temp": "temp", "spo2": "SpO2", "sugar": "sugar"}
        bits.append(" ".join(f"{names.get(k, k)} {x}" for k, x in v.items()))
    if p.get("notes"):
        bits.append(str(p["notes"]))
    return "  ·  ".join(bits)


def _mark(report_id: str, state: str, note: str = "") -> None:
    conn = _conn()
    try:
        with conn:
            conn.execute("UPDATE mobile_reports SET state = ?, state_note = ?, handled_at = ? WHERE report_id = ?",
                         (state, note, time.time(), report_id))
    finally:
        conn.close()


def apply_report(report_id: str) -> str:
    """Make the visit Done / Not done from a phone report. Returns the request id; ValueError says what is missing."""
    conn = _conn()
    try:
        row = conn.execute("SELECT * FROM mobile_reports WHERE report_id = ?", (report_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        raise ValueError("This report no longer exists.")
    if row["state"] != "new":
        raise ValueError("This report was already handled.")
    p = json.loads(row["payload"] or "{}")
    rid = row["request_id"]
    req = db.get_request(rid)
    if not req:
        raise ValueError(f"Request {rid} no longer exists.")
    if req["status"] not in ("arranging", "new", "received"):
        raise ValueError(f"Request {rid} is already {str(req['status']).replace('_', ' ')}.")
    line = summary(p)
    note = (str(req.get("notes") or "").strip() + f"\n[Phone report] {line}").strip() if line else (req.get("notes") or "")
    if p.get("status") == "done":
        # The notes travel inside the Done step, so a refused report (e.g. a duplicate receipt) changes nothing and
        # applying it again after a correction does not add the "[Phone report]" line twice.
        payload: dict[str, Any] = {"assigned_staff_id": row["staff_id"], "notes": note}
        if p.get("payment_method"):
            payload["payment_method"] = str(p["payment_method"])
        receipt = str(p.get("receipt_number") or "").strip()
        if receipt:                                   # a blank phone receipt never wipes one typed on the desktop
            payload["receipt_number"] = receipt
        try:
            if str(p.get("amount_collected") or "").strip():
                amount = float(str(p["amount_collected"]).replace(",", ""))
                if math.isfinite(amount) and amount >= 0:
                    payload["total_amount"] = amount
        except ValueError:
            pass
        if not str(req.get("scheduled_at") or "").strip():
            payload["scheduled_at"] = datetime.date.fromtimestamp(row["received_at"]).isoformat()
        db.transition_request_status(rid, "done", payload)
        if p.get("arrived_at"):
            db.update_request(rid, {"scheduled_time": str(p["arrived_at"])})
    else:
        db.transition_request_status(rid, "not_done", {"not_done_reason": p.get("not_done_reason") or "Other (note required)",
                                                       "not_done_note": line})
    _mark(report_id, "applied")
    conn = _conn()
    try:
        with conn:
            db_core.log_audit_event(conn, "mobile", report_id, "apply", request_id=rid, new_value=p,
                                    note=f"Phone report applied to {rid} ({p.get('status')}) from staff {row['staff_id']}")
    finally:
        conn.close()
    return rid


def reject_report(report_id: str, reason: str = "") -> None:
    _mark(report_id, "rejected", reason)
    conn = _conn()
    try:
        with conn:
            db_core.log_audit_event(conn, "mobile", report_id, "reject", note=f"Phone report rejected: {reason or 'no reason given'}")
    finally:
        conn.close()
