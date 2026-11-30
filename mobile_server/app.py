"""SGH Home Care — mobile sync server (runs on a cloud host).

The desktop app stays the system of record. This server only relays:
  desktop -> phones : each clinician's upcoming visits ("assignments") and who may sign in (staff ID + PIN hash)
  phones -> desktop : visit reports written at the patient's home ("reports"), deleted once the desktop has them

It never sees a PIN in storage (the desktop sends a salted PBKDF2 hash) and keeps only what a clinician needs for
the next days. Everything is served over HTTPS by the host. Run:  uvicorn app:app --host 0.0.0.0 --port 8080

Environment
  MOBILE_DB        path of the SQLite file (default ./mobile.db; put it on the host's persistent disk)
  DESK_KEY_SHA256  SHA-256 hex of the desktop key (the desktop shows the key once; the server keeps only its hash)
  REPORT_KEEP_DAYS days an acknowledged report is kept before deletion (default 7)
  FORWARDED_ALLOW_IPS  (uvicorn) set to "*" when the host's HTTPS proxy is the only way in, so the limit on wrong PINs
                   per network address sees each phone's own address instead of the proxy's

Slow work (PIN hashing, SQLite) runs in a worker thread, so one sign-in never holds up the other phones.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
SESSION_HOURS = 14                 # one working day; the phone asks for the PIN again after that
MAX_FAILS, FAIL_WINDOW = 5, 15 * 60  # five wrong PINs lock that staff ID for 15 minutes
MAX_IP_FAILS = 20                    # ... and twenty from one network address (guessing across many staff IDs)
PBKDF2_ROUNDS = 200_000
MAX_BODY = 512 * 1024


def db_path() -> str:
    return os.environ.get("MOBILE_DB") or os.path.join(HERE, "mobile.db")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS staff (staff_id TEXT PRIMARY KEY, name TEXT NOT NULL, pin_hash TEXT NOT NULL,
            pin_salt TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, updated_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, staff_id TEXT NOT NULL, expires_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS assignments (request_id TEXT PRIMARY KEY, staff_id TEXT NOT NULL,
            payload TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, updated_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS reports (report_id TEXT PRIMARY KEY, request_id TEXT NOT NULL, staff_id TEXT NOT NULL,
            payload TEXT NOT NULL, received_at REAL NOT NULL, acked_at REAL);
        CREATE TABLE IF NOT EXISTS fails (staff_id TEXT NOT NULL, ts REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS ip_fails (ip TEXT NOT NULL, ts REAL NOT NULL);
    """)
    return conn


def pin_hash(pin: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt_hex), PBKDF2_ROUNDS).hex()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def err(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


async def body_json(request: Request) -> dict[str, Any]:
    """The JSON object sent, read in pieces and refused as soon as it is larger than MAX_BODY (never held whole)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY:
        raise ValueError("Request too large")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY:
            raise ValueError("Request too large")
        chunks.append(chunk)
    raw = b"".join(chunks)
    val = json.loads(raw or b"{}")
    if not isinstance(val, dict):
        raise ValueError("Expected a JSON object")
    return val


# ---- phone side -------------------------------------------------------------------------------------------------
def _bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def _staff_of(token: str, conn: sqlite3.Connection) -> str | None:
    if not token:
        return None
    row = conn.execute("SELECT s.staff_id FROM sessions s JOIN staff t ON t.staff_id = s.staff_id "
                       "WHERE s.token_hash = ? AND s.expires_at > ? AND t.active = 1",
                       (_sha(token), time.time())).fetchone()
    return row["staff_id"] if row else None


_DUMMY_SALT = secrets.token_bytes(16).hex()
_DUMMY_HASH = pin_hash(secrets.token_urlsafe(8), _DUMMY_SALT)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _login(sid: str, pin: str, ip: str) -> Response:
    now = time.time()
    # 1. Count this attempt as a failure up front, in one locked step: parallel guesses cannot all slip under the limit.
    with closing(connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DELETE FROM fails WHERE ts < ?", (now - FAIL_WINDOW,))
            conn.execute("DELETE FROM ip_fails WHERE ts < ?", (now - FAIL_WINDOW,))
            if (conn.execute("SELECT COUNT(*) FROM fails WHERE staff_id = ?", (sid,)).fetchone()[0] >= MAX_FAILS
                    or conn.execute("SELECT COUNT(*) FROM ip_fails WHERE ip = ?", (ip,)).fetchone()[0] >= MAX_IP_FAILS):
                conn.execute("COMMIT")
                return err(429, "Too many wrong PINs. Try again in 15 minutes.")
            conn.execute("INSERT INTO fails (staff_id, ts) VALUES (?, ?)", (sid, now))
            ip_row = conn.execute("INSERT INTO ip_fails (ip, ts) VALUES (?, ?)", (ip, now)).lastrowid
            st = conn.execute("SELECT * FROM staff WHERE staff_id = ? AND active = 1", (sid,)).fetchone()
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    # 2. Check the PIN outside the lock. An unknown staff ID costs the same time as a wrong PIN.
    if st:
        ok = hmac.compare_digest(pin_hash(pin, st["pin_salt"]), st["pin_hash"])
    else:
        hmac.compare_digest(pin_hash(pin, _DUMMY_SALT), _DUMMY_HASH)
        ok = False
    if not ok:
        return err(401, "Staff ID or PIN is not correct.")
    # 3. Right PIN: this attempt was not a failure after all; clear the staff ID's count and open a session.
    with closing(connect()) as conn, conn:
        conn.execute("DELETE FROM fails WHERE staff_id = ?", (sid,))
        conn.execute("DELETE FROM ip_fails WHERE rowid = ?", (ip_row,))
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
        token = secrets.token_urlsafe(32)
        expires = now + SESSION_HOURS * 3600
        conn.execute("INSERT INTO sessions (token_hash, staff_id, expires_at) VALUES (?, ?, ?)", (_sha(token), sid, expires))
    return JSONResponse({"token": token, "staff_id": sid, "name": st["name"], "expires_at": expires})


async def login(request: Request) -> Response:
    try:
        data = await body_json(request)
    except ValueError as exc:
        return err(400, str(exc))
    sid, pin = str(data.get("staff_id") or "").strip()[:64], str(data.get("pin") or "").strip()[:64]
    if not sid or not pin:
        return err(400, "Enter your staff ID and PIN.")
    return await run_in_threadpool(_login, sid, pin, client_ip(request))


def _logout(token: str) -> None:
    with closing(connect()) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_sha(token),))


async def logout(request: Request) -> Response:
    token = _bearer(request)
    if token:
        await run_in_threadpool(_logout, token)
    return JSONResponse({"ok": True})


def _my_visits(token: str) -> Response:
    with closing(connect()) as conn:
        sid = _staff_of(token, conn)
        if not sid:
            return err(401, "Please sign in again.")
        rows = conn.execute("SELECT payload FROM assignments WHERE staff_id = ? AND active = 1", (sid,)).fetchall()
        sent = {r["request_id"] for r in conn.execute(
            "SELECT request_id FROM reports WHERE staff_id = ?", (sid,))}
    visits = [json.loads(r["payload"]) for r in rows]
    for v in visits:
        v["reported"] = v.get("request_id") in sent
    visits.sort(key=lambda v: (str(v.get("date") or ""), str(v.get("time") or "99:99")))
    return JSONResponse({"visits": visits, "server_time": time.time()})


async def my_visits(request: Request) -> Response:
    return await run_in_threadpool(_my_visits, _bearer(request))


REPORT_FIELDS = ("status", "arrived_at", "finished_at", "procedures_done", "notes", "not_done_reason",
                 "payment_method", "amount_collected", "receipt_number", "vitals", "written_at")
MAX_TEXT = 2000


def _text(val: Any, limit: int = MAX_TEXT) -> str:
    return "" if val is None or isinstance(val, (dict, list)) else str(val).strip()[:limit]


def clean_report(rep: dict[str, Any]) -> dict[str, Any]:
    """Keep only the known fields, in the shapes the desktop expects: text, a list of procedure codes, a vitals map."""
    out: dict[str, Any] = {k: _text(rep.get(k)) for k in REPORT_FIELDS if k not in ("procedures_done", "vitals")}
    procs = rep.get("procedures_done")
    out["procedures_done"] = [_text(p, 100) for p in procs[:50] if _text(p, 100)] if isinstance(procs, list) else []
    vitals = rep.get("vitals")
    out["vitals"] = ({_text(k, 20): _text(v, 40) for k, v in list(vitals.items())[:20] if _text(k, 20)}
                     if isinstance(vitals, dict) else {})
    return out


def _my_reports(token: str, data: dict[str, Any]) -> Response:
    accepted, refused = [], []
    with closing(connect()) as conn, conn:
        sid = _staff_of(token, conn)
        if not sid:
            return err(401, "Please sign in again.")
        reports = data.get("reports")
        for rep in (reports if isinstance(reports, list) else [])[:100]:
            if not isinstance(rep, dict):
                continue
            rid, req_id = str(rep.get("report_id") or ""), str(rep.get("request_id") or "")
            if not (8 <= len(rid) <= 64) or not req_id:
                refused.append(rid)
                continue
            owner = conn.execute("SELECT staff_id FROM assignments WHERE request_id = ?", (req_id,)).fetchone()
            if not owner or owner["staff_id"] != sid:       # only your own visits
                refused.append(rid)
                continue
            if rep.get("status") not in ("done", "not_done"):
                refused.append(rid)
                continue
            clean = clean_report(rep)
            conn.execute("INSERT OR IGNORE INTO reports (report_id, request_id, staff_id, payload, received_at) "
                         "VALUES (?, ?, ?, ?, ?)", (rid, req_id, sid, json.dumps(clean, ensure_ascii=False), time.time()))
            accepted.append(rid)                             # a resend of the same report is accepted once
    return JSONResponse({"accepted": accepted, "refused": refused})


async def my_reports(request: Request) -> Response:
    try:
        data = await body_json(request)
    except ValueError as exc:
        return err(400, str(exc))
    return await run_in_threadpool(_my_reports, _bearer(request), data)


# ---- desktop side -----------------------------------------------------------------------------------------------
def _desk_ok(request: Request) -> bool:
    expected = os.environ.get("DESK_KEY_SHA256", "").strip().lower()
    key = request.headers.get("x-desk-key", "")
    return bool(expected) and bool(key) and hmac.compare_digest(_sha(key), expected)


async def desk_staff(request: Request) -> Response:
    if not _desk_ok(request):
        return err(403, "Not allowed.")
    try:
        data = await body_json(request)
    except ValueError as exc:
        return err(400, str(exc))
    return await run_in_threadpool(_desk_staff, data)


def _desk_staff(data: dict[str, Any]) -> Response:
    now = time.time()
    with closing(connect()) as conn, conn:
        listed = set()
        for s in data.get("staff") or []:
            sid = str(s.get("staff_id") or "").strip()
            if not sid or not s.get("pin_hash") or not s.get("pin_salt"):
                continue
            listed.add(sid)
            conn.execute("INSERT INTO staff (staff_id, name, pin_hash, pin_salt, active, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                         "ON CONFLICT(staff_id) DO UPDATE SET name = excluded.name, pin_hash = excluded.pin_hash, "
                         "pin_salt = excluded.pin_salt, active = excluded.active, updated_at = excluded.updated_at",
                         (sid, str(s.get("name") or sid), s["pin_hash"], s["pin_salt"], 1 if s.get("active", True) else 0, now))
            if not s.get("active", True):
                conn.execute("DELETE FROM sessions WHERE staff_id = ?", (sid,))
        if data.get("replace"):                               # anyone not listed loses phone access
            for r in conn.execute("SELECT staff_id FROM staff").fetchall():
                if r["staff_id"] not in listed:
                    conn.execute("UPDATE staff SET active = 0 WHERE staff_id = ?", (r["staff_id"],))
                    conn.execute("DELETE FROM sessions WHERE staff_id = ?", (r["staff_id"],))
    return JSONResponse({"ok": True, "staff": len(listed)})


async def desk_assignments(request: Request) -> Response:
    if not _desk_ok(request):
        return err(403, "Not allowed.")
    try:
        data = await body_json(request)
    except ValueError as exc:
        return err(400, str(exc))
    return await run_in_threadpool(_desk_assignments, data)


def _desk_assignments(data: dict[str, Any]) -> Response:
    now = time.time()
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE assignments SET active = 0")           # the desktop sends the whole current set
        for a in data.get("assignments") or []:
            rid, sid = str(a.get("request_id") or ""), str(a.get("staff_id") or "")
            if rid and sid:
                conn.execute("INSERT INTO assignments (request_id, staff_id, payload, active, updated_at) VALUES (?, ?, ?, 1, ?) "
                             "ON CONFLICT(request_id) DO UPDATE SET staff_id = excluded.staff_id, payload = excluded.payload, "
                             "active = 1, updated_at = excluded.updated_at",
                             (rid, sid, json.dumps(a, ensure_ascii=False), now))
        # inactive visits keep their row a while so a late report from the phone is still accepted, then go
        conn.execute("DELETE FROM assignments WHERE active = 0 AND updated_at < ?", (now - 14 * 86400,))
    return JSONResponse({"ok": True})


async def desk_reports(request: Request) -> Response:
    if not _desk_ok(request):
        return err(403, "Not allowed.")
    return await run_in_threadpool(_desk_reports)


def _desk_reports() -> Response:
    with closing(connect()) as conn:
        rows = conn.execute("SELECT * FROM reports WHERE acked_at IS NULL ORDER BY received_at").fetchall()
    return JSONResponse({"reports": [{"report_id": r["report_id"], "request_id": r["request_id"], "staff_id": r["staff_id"],
                                      "received_at": r["received_at"], **json.loads(r["payload"])} for r in rows]})


async def desk_ack(request: Request) -> Response:
    if not _desk_ok(request):
        return err(403, "Not allowed.")
    try:
        data = await body_json(request)
    except ValueError as exc:
        return err(400, str(exc))
    return await run_in_threadpool(_desk_ack, data)


def _desk_ack(data: dict[str, Any]) -> Response:
    now = time.time()
    keep_days = float(os.environ.get("REPORT_KEEP_DAYS", "7") or 7)
    with closing(connect()) as conn, conn:
        for rid in data.get("ids") or []:
            conn.execute("UPDATE reports SET acked_at = ? WHERE report_id = ? AND acked_at IS NULL", (now, str(rid)))
        conn.execute("DELETE FROM reports WHERE acked_at IS NOT NULL AND acked_at < ?", (now - keep_days * 86400,))
    return JSONResponse({"ok": True})


async def health(_request: Request) -> Response:
    return JSONResponse({"ok": True, "service": "sgh-homecare-mobile"})


async def index(_request: Request) -> Response:
    return FileResponse(os.path.join(STATIC, "index.html"))


async def service_worker(_request: Request) -> Response:
    # served from the root so it controls the whole app
    return FileResponse(os.path.join(STATIC, "sw.js"), media_type="application/javascript",
                        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                                   "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        if request.url.scheme == "https":           # browsers then refuse plain http for this site for a year
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp


routes = [
    Route("/", index),
    Route("/sw.js", service_worker),
    Route("/api/health", health),
    Route("/api/login", login, methods=["POST"]),
    Route("/api/logout", logout, methods=["POST"]),
    Route("/api/visits", my_visits),
    Route("/api/reports", my_reports, methods=["POST"]),
    Route("/api/desk/staff", desk_staff, methods=["PUT"]),
    Route("/api/desk/assignments", desk_assignments, methods=["PUT"]),
    Route("/api/desk/reports", desk_reports),
    Route("/api/desk/reports/ack", desk_ack, methods=["POST"]),
    Mount("/static", StaticFiles(directory=STATIC), name="static"),
]
app = Starlette(routes=routes, middleware=[Middleware(SecurityHeaders)])
