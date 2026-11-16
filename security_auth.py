"""Local authentication, RBAC, password hashing, lockout, and session token security."""

from __future__ import annotations

import contextvars
import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import time
from typing import Any, Optional

import db_core

logger = logging.getLogger("sgh.security")

CURRENT_ACTOR: contextvars.ContextVar[str] = contextvars.ContextVar("sgh_current_actor", default="system")


def get_current_actor() -> str:
    return CURRENT_ACTOR.get() or "system"

ROLES = ("Admin", "Coordinator", "Clinician", "Read-only")
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 300
PBKDF2_ITERATIONS = 120_000

# Random per-process desktop session token required on /api/* requests
PROCESS_SESSION_TOKEN = secrets.token_urlsafe(32)


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hashes a password using PBKDF2-HMAC-SHA256 with a random 16-byte hex salt."""
    if not salt:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifies a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, iters_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            int(iters_str),
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except (ValueError, TypeError):
        return False


def ensure_auth_tables(conn: Optional[sqlite3.Connection] = None) -> None:
    """Creates portal_users, portal_sessions, and security_audit_log tables and default users."""
    owns_conn = conn is None
    if owns_conn:
        conn = db_core.get_connection()
    try:
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS portal_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    full_name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('Admin', 'Coordinator', 'Clinician', 'Read-only')),
                    password_hash TEXT NOT NULL,
                    failed_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until REAL NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS portal_sessions (
                    token TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    role TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS security_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_username TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    method TEXT NOT NULL,
                    path TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)
            count = conn.execute("SELECT COUNT(*) FROM portal_users").fetchone()[0]
            if count == 0:
                now = time.time()
                defaults = [
                    ("admin", "System Administrator", "Admin", os.environ.get("SGH_ADMIN_PW", "SghAdmin#2026")),
                    ("coordinator", "Home Care Coordinator", "Coordinator", os.environ.get("SGH_COORD_PW", "SghCoord#2026")),
                    ("clinician", "Home Care Clinician", "Clinician", os.environ.get("SGH_CLIN_PW", "SghClin#2026")),
                    ("viewer", "Audit Read-Only", "Read-only", os.environ.get("SGH_VIEW_PW", "SghView#2026")),
                ]
                for uname, fname, role, pw in defaults:
                    conn.execute(
                        "INSERT INTO portal_users (username, full_name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                        (uname, fname, role, hash_password(pw), now),
                    )
    finally:
        if owns_conn:
            conn.close()


def authenticate_user(username: str, password: str) -> dict[str, Any]:
    """Authenticates a local user with lockout protection and issues a session token."""
    ensure_auth_tables()
    uname = (username or "").strip().lower()
    if not uname or not password:
        return {"ok": False, "error": "Username and password are required."}

    conn = db_core.get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, full_name, role, password_hash, failed_attempts, locked_until, is_active FROM portal_users WHERE username = ?",
            (uname,),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "Invalid username or password."}
        if not row["is_active"]:
            return {"ok": False, "error": "Account is disabled."}

        now = time.time()
        if row["locked_until"] and row["locked_until"] > now:
            remaining = int(row["locked_until"] - now) + 1
            return {"ok": False, "error": f"Account locked. Try again in {remaining}s.", "locked": True}

        if not verify_password(password, row["password_hash"]):
            attempts = int(row["failed_attempts"] or 0) + 1
            locked_until = (now + LOCKOUT_SECONDS) if attempts >= MAX_FAILED_ATTEMPTS else 0.0
            with conn:
                conn.execute(
                    "UPDATE portal_users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                    (attempts, locked_until, row["id"]),
                )
            if locked_until:
                return {"ok": False, "error": "Too many failed attempts. Account locked for 5 minutes.", "locked": True}
            return {"ok": False, "error": "Invalid username or password."}

        token = secrets.token_urlsafe(32)
        with conn:
            conn.execute(
                "UPDATE portal_users SET failed_attempts = 0, locked_until = 0 WHERE id = ?",
                (row["id"],),
            )
            conn.execute(
                "INSERT INTO portal_sessions (token, username, role, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                (token, row["username"], row["role"], now, now + 86400),
            )
        return {
            "ok": True,
            "token": token,
            "user": {
                "username": row["username"],
                "full_name": row["full_name"],
                "role": row["role"],
            },
        }
    finally:
        conn.close()


def resolve_session(token: str) -> Optional[dict[str, str]]:
    """Validates a logged-in user session token against portal_sessions."""
    if not token:
        return None

    ensure_auth_tables()
    conn = db_core.get_connection()
    try:
        now = time.time()
        row = conn.execute(
            "SELECT username, role, expires_at FROM portal_sessions WHERE token = ?",
            (token,),
        ).fetchone()
        if not row or float(row["expires_at"]) < now:
            return None
        return {"username": row["username"], "role": row["role"]}
    finally:
        conn.close()


def revoke_session(token: str) -> None:
    """Revokes a session token on logout."""
    if not token:
        return
    ensure_auth_tables()
    conn = db_core.get_connection()
    try:
        with conn:
            conn.execute("DELETE FROM portal_sessions WHERE token = ?", (token,))
    finally:
        conn.close()


def is_authorized(role: str, method: str, path: str) -> bool:
    """Checks RBAC permissions for a request."""
    m = method.upper()
    if role == "Admin":
        return True
    if path.startswith("/api/audit-log"):
        return False
    if role == "Read-only":
        return m in ("GET", "HEAD", "OPTIONS")
    if role == "Clinician":
        if m in ("GET", "HEAD", "OPTIONS"):
            return True
        if path.startswith("/api/db/") or path.startswith("/api/data-quality/auto-clean") or path.startswith("/api/visits/reset"):
            return False
        return True
    if role == "Coordinator":
        if path.startswith("/api/db/restore") or path.startswith("/api/visits/reset"):
            return False
        return True
    return False


def log_http_mutation(username: str, role: str, method: str, path: str, status_code: int) -> None:
    """Stamps authenticated user identity on every mutating API call."""
    if method.upper() in ("GET", "HEAD", "OPTIONS"):
        return
    try:
        conn = db_core.get_connection()
        try:
            with conn:
                conn.execute(
                    "INSERT INTO security_audit_log (actor_username, actor_role, method, path, status_code, created_at) VALUES (?, ?, ?, ?, ?, datetime('now'))",
                    (username or "anonymous", role or "unknown", method.upper(), path, int(status_code)),
                )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        logger.warning("Failed to record security audit log: %s", exc)
