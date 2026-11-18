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

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

import db_core

logger = logging.getLogger("sgh.security")

CURRENT_ACTOR: contextvars.ContextVar[str] = contextvars.ContextVar("sgh_current_actor", default="system")


# Role of whoever is acting. Default "none": nothing privileged happens unless a caller (the desktop app,
# the web middleware, a test) says who is acting.
CURRENT_ROLE: contextvars.ContextVar[str] = contextvars.ContextVar("sgh_current_role", default="none")


def get_current_actor() -> str:
    return CURRENT_ACTOR.get() or "system"


def is_admin() -> bool:
    return CURRENT_ROLE.get() == "Admin"


def require_admin() -> None:
    if not is_admin():
        raise PermissionError("Only an administrator can manage user accounts.")

ROLES = ("Admin", "Coordinator", "Clinician", "Read-only")
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 300
PBKDF2_ITERATIONS = 120_000
# ---------------------------------------------------------------------------
# DEVELOPMENT SWITCH — sign-in is OFF until the app is finished (owner's request,
# 2026-11-17). While off, every request is treated as the built-in local Admin
# "local-admin": no login screen, no first-run admin setup, no password rules.
# Set SGH_REQUIRE_LOGIN=1 (or change the default below to "1") to turn the full
# login, roles, lockout and audit attribution back on. ALL account code stays intact.
# ---------------------------------------------------------------------------
LOGIN_REQUIRED = os.environ.get("SGH_REQUIRE_LOGIN", "0").strip().lower() in ("1", "true", "yes", "on")
LOCAL_SESSION = {"username": "local-admin", "role": "Admin", "must_change_password": False}

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128
USERNAME_MAX_LENGTH = 40

# Passwords that shipped as hard-coded defaults in v2.0.0. Any account still
# using one of these is forced to choose a new password at its next sign-in.
KNOWN_DEFAULT_PASSWORDS = frozenset({
    "SghAdmin#2026", "SghCoord#2026", "SghClin#2026", "SghView#2026",
})

# Optional, deployment-provided initial accounts (e.g. CI or scripted installs).
# There are deliberately no fallback passwords: with none set, the first launch
# shows a "create administrator" screen instead.
_ENV_SEED_USERS = (
    ("admin", "System Administrator", "Admin", "SGH_ADMIN_PW"),
    ("coordinator", "Home Care Coordinator", "Coordinator", "SGH_COORD_PW"),
    ("clinician", "Home Care Clinician", "Clinician", "SGH_CLIN_PW"),
    ("viewer", "Audit Read-Only", "Read-only", "SGH_VIEW_PW"),
)

# API paths a signed-in user may still call while a password change is pending.
PASSWORD_CHANGE_ALLOWED_PATHS = frozenset({
    "/api/auth/session", "/api/auth/logout", "/api/auth/change-password",
})


def validate_password_strength(password: str, username: str = "") -> Optional[str]:
    """Returns an error message if the password is unacceptable, else None."""
    if not isinstance(password, str):
        return "Password is required."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Password must be at most {MAX_PASSWORD_LENGTH} characters."
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return "Password must contain both letters and numbers."
    if password in KNOWN_DEFAULT_PASSWORDS:
        return "This password was a published default and cannot be used."
    if username and username.strip().lower() in password.lower():
        return "Password must not contain the username."
    return None


def _normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def _validate_username(uname: str) -> Optional[str]:
    if not uname:
        return "Username is required."
    if len(uname) > USERNAME_MAX_LENGTH:
        return f"Username must be at most {USERNAME_MAX_LENGTH} characters."
    if not all(ch.isalnum() or ch in "._-" for ch in uname):
        return "Username may only contain letters, numbers, dot, dash and underscore."
    return None

# Random per-process desktop session token required on /api/* requests
PROCESS_SESSION_TOKEN = secrets.token_urlsafe(32)


# argon2id with the library's RFC 9106 "low memory" defaults (64 MiB, t=3, p=4).
_HASHER = PasswordHasher()


def hash_password(password: str) -> str:
    """Hashes a password with argon2id (salt and parameters are embedded in the result)."""
    return _HASHER.hash(password)


def _hash_legacy_pbkdf2(password: str, salt: Optional[str] = None) -> str:
    """Produces a v2.0.0-format PBKDF2 hash. Used only by tests of the upgrade path."""
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def _verify_legacy_pbkdf2(password: str, stored_hash: str) -> bool:
    try:
        scheme, iters_str, salt, expected_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_str))
        return hmac.compare_digest(dk.hex(), expected_hex)
    except (ValueError, TypeError):
        return False


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifies a password against an argon2id hash or a legacy PBKDF2 hash."""
    if not isinstance(password, str) or not isinstance(stored_hash, str):
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return _HASHER.verify(stored_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False
    return _verify_legacy_pbkdf2(password, stored_hash)


_DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(16))


def password_needs_rehash(stored_hash: str) -> bool:
    """True for legacy PBKDF2 hashes and for argon2 hashes with outdated parameters."""
    if not stored_hash.startswith("$argon2"):
        return True
    try:
        return _HASHER.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return True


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
            user_cols = {r[1] for r in conn.execute("PRAGMA table_info(portal_users)").fetchall()}
            if "must_change_password" not in user_cols:
                conn.execute(
                    "ALTER TABLE portal_users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0"
                )
            count = conn.execute("SELECT COUNT(*) FROM portal_users").fetchone()[0]
            if count == 0:
                now = time.time()
                for uname, fname, role, env_var in _ENV_SEED_USERS:
                    pw = os.environ.get(env_var, "")
                    if not pw:
                        continue
                    conn.execute(
                        "INSERT INTO portal_users (username, full_name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                        (uname, fname, role, hash_password(pw), now),
                    )
    finally:
        if owns_conn:
            conn.close()


def setup_required() -> bool:
    """True when no active Admin account exists, so first-run setup must run."""
    if not LOGIN_REQUIRED:
        return False
    ensure_auth_tables()
    conn = db_core.get_connection()
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM portal_users WHERE role = 'Admin' AND is_active = 1"
        ).fetchone()
        return int(row[0]) == 0
    finally:
        conn.close()


def create_initial_admin(username: str, full_name: str, password: str) -> dict[str, Any]:
    """Creates the first Admin account. Refused once any active Admin exists."""
    ensure_auth_tables()
    uname = _normalize_username(username)
    err = _validate_username(uname) or validate_password_strength(password, uname)
    fname = (full_name or "").strip()[:80] or "Administrator"
    if err:
        return {"ok": False, "error": err}
    conn = db_core.get_connection()
    try:
        with conn:
            # Re-check inside the write transaction so two setup calls cannot both win.
            conn.execute("BEGIN IMMEDIATE")
            admins = conn.execute(
                "SELECT COUNT(*) FROM portal_users WHERE role = 'Admin' AND is_active = 1"
            ).fetchone()[0]
            if admins:
                return {"ok": False, "error": "Setup has already been completed."}
            if conn.execute("SELECT 1 FROM portal_users WHERE username = ?", (uname,)).fetchone():
                return {"ok": False, "error": "That username is already taken."}
            conn.execute(
                "INSERT INTO portal_users (username, full_name, role, password_hash, created_at) VALUES (?, ?, 'Admin', ?, ?)",
                (uname, fname, hash_password(password), time.time()),
            )
        return {"ok": True, "username": uname}
    finally:
        conn.close()


def change_password(username: str, current_password: str, new_password: str, keep_token: str = "") -> dict[str, Any]:
    """Changes a user's password after verifying the current one; revokes their other sessions."""
    ensure_auth_tables()
    uname = _normalize_username(username)
    if new_password == current_password:
        return {"ok": False, "error": "The new password must be different from the current one."}
    err = validate_password_strength(new_password, uname)
    if err:
        return {"ok": False, "error": err}
    conn = db_core.get_connection()
    try:
        row = conn.execute(
            "SELECT id, password_hash FROM portal_users WHERE username = ? AND is_active = 1", (uname,)
        ).fetchone()
        if not row or not verify_password(current_password or "", row["password_hash"]):
            return {"ok": False, "error": "Current password is incorrect."}
        with conn:
            conn.execute(
                "UPDATE portal_users SET password_hash = ?, must_change_password = 0, failed_attempts = 0, locked_until = 0 WHERE id = ?",
                (hash_password(new_password), row["id"]),
            )
            conn.execute(
                "DELETE FROM portal_sessions WHERE username = ? AND token <> ?", (uname, keep_token or "")
            )
        return {"ok": True}
    finally:
        conn.close()


def _audit_sign_in(username: str, ok: bool, reason: str) -> None:
    """Every sign-in attempt goes to the audit log (record type "auth"). Never stores the password."""
    try:
        conn = db_core.get_connection()
        try:
            with conn:
                db_core.log_audit_event(conn, "auth", (username or "(blank)")[:USERNAME_MAX_LENGTH],
                                        "login_ok" if ok else "login_failed", new_value={"reason": reason},
                                        note=("Signed in" if ok else f"Sign-in failed: {reason}"), user_id=username or "anonymous")
        finally:
            conn.close()
    except Exception as exc:  # the sign-in must not fail because the log could not be written
        logger.warning("sign-in audit failed: %s", exc)


def authenticate_user(username: str, password: str) -> dict[str, Any]:
    """Authenticates a local user with lockout protection and issues a session token. Every attempt is audited."""
    res = _authenticate_user(username, password)
    uname = _normalize_username(username if isinstance(username, str) else "")
    _audit_sign_in(uname, bool(res.get("ok")), "" if res.get("ok") else str(res.get("error") or "failed"))
    return res


def _authenticate_user(username: str, password: str) -> dict[str, Any]:
    ensure_auth_tables()
    uname = _normalize_username(username if isinstance(username, str) else "")
    if not uname or not password or not isinstance(password, str):
        return {"ok": False, "error": "Username and password are required."}
    if len(uname) > USERNAME_MAX_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
        return {"ok": False, "error": "Invalid username or password."}

    conn = db_core.get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, full_name, role, password_hash, failed_attempts, locked_until, is_active, must_change_password FROM portal_users WHERE username = ?",
            (uname,),
        ).fetchone()
        if not row:
            # Spend the same time as a real check so response timing does not reveal valid usernames.
            verify_password(password, _DUMMY_HASH)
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

        must_change = bool(row["must_change_password"]) or password in KNOWN_DEFAULT_PASSWORDS
        token = secrets.token_urlsafe(32)
        with conn:
            conn.execute(
                "UPDATE portal_users SET failed_attempts = 0, locked_until = 0, must_change_password = ? WHERE id = ?",
                (1 if must_change else 0, row["id"]),
            )
            # Transparent upgrade of v2.0.0 PBKDF2 hashes to argon2id on successful sign-in.
            if password_needs_rehash(row["password_hash"]):
                conn.execute(
                    "UPDATE portal_users SET password_hash = ? WHERE id = ?",
                    (hash_password(password), row["id"]),
                )
            conn.execute(
                "INSERT INTO portal_sessions (token, username, role, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                (token, row["username"], row["role"], now, now + 86400),
            )
        return {
            "ok": True,
            "token": token,
            "must_change_password": must_change,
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
        # Join the user row so a disabled account or role change takes effect immediately.
        row = conn.execute(
            """
            SELECT s.username, u.role, s.expires_at, u.must_change_password
            FROM portal_sessions s
            JOIN portal_users u ON u.username = s.username AND u.is_active = 1
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if not row or float(row["expires_at"]) < now:
            return None
        return {
            "username": row["username"],
            "role": row["role"],
            "must_change_password": bool(row["must_change_password"]),
        }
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


# ---------------------------------------------------------------------------------------------
# User administration (Admin only)
# ---------------------------------------------------------------------------------------------
def _audit_user(conn: sqlite3.Connection, username: str, action: str, note: str, new: dict | None = None) -> None:
    try:
        db_core.log_audit_event(conn, "user", username, action, new_value=new or {}, note=note)
    except Exception as exc:  # the account change itself must not fail because the log did
        logger.warning("user audit failed: %s", exc)


def list_users() -> list[dict[str, Any]]:
    """All accounts (never the password hash)."""
    require_admin()
    ensure_auth_tables()
    conn = db_core.get_connection()
    try:
        rows = conn.execute(
            "SELECT id, username, full_name, role, is_active, must_change_password, locked_until, created_at "
            "FROM portal_users ORDER BY username COLLATE NOCASE").fetchall()
        now = time.time()
        return [{**dict(r), "is_active": bool(r["is_active"]), "must_change_password": bool(r["must_change_password"]),
                 "locked": float(r["locked_until"] or 0) > now} for r in rows]
    finally:
        conn.close()


def _active_admin_count(conn: sqlite3.Connection, excluding: str = "") -> int:
    return int(conn.execute(
        "SELECT COUNT(*) FROM portal_users WHERE role = 'Admin' AND is_active = 1 AND username <> ?",
        (excluding,)).fetchone()[0])


def create_user(username: str, full_name: str, role: str, password: str) -> dict[str, Any]:
    """Adds an account. The person must choose their own password at first sign-in."""
    require_admin()
    ensure_auth_tables()
    uname = _normalize_username(username)
    err = _validate_username(uname)
    if err:
        raise ValueError(err)
    if role not in ROLES:
        raise ValueError("Choose a valid role.")
    err = validate_password_strength(password, uname)
    if err:
        raise ValueError(err)
    fname = (full_name or "").strip()[:80] or uname
    conn = db_core.get_connection()
    try:
        with conn:
            if conn.execute("SELECT 1 FROM portal_users WHERE username = ?", (uname,)).fetchone():
                raise ValueError("That username is already taken.")
            conn.execute(
                "INSERT INTO portal_users (username, full_name, role, password_hash, must_change_password, created_at) "
                "VALUES (?, ?, ?, ?, 1, ?)", (uname, fname, role, hash_password(password), time.time()))
            _audit_user(conn, uname, "create", f"User {uname} created with role {role}", {"role": role})
        return {"username": uname, "full_name": fname, "role": role}
    finally:
        conn.close()


def update_user(username: str, full_name: str | None = None, role: str | None = None,
                is_active: bool | None = None, new_password: str | None = None) -> dict[str, Any]:
    """Changes an account. The last active Admin can be neither demoted nor deactivated."""
    require_admin()
    ensure_auth_tables()
    uname = _normalize_username(username)
    conn = db_core.get_connection()
    try:
        with conn:
            row = conn.execute("SELECT username, role, is_active FROM portal_users WHERE username = ?", (uname,)).fetchone()
            if not row:
                raise ValueError("User not found.")
            sets, params, changes = [], [], {}
            if full_name is not None:
                sets.append("full_name = ?")
                params.append(full_name.strip()[:80] or uname)
                changes["full_name"] = full_name.strip()[:80]
            will_be_admin = (role if role is not None else row["role"]) == "Admin"
            will_be_active = bool(is_active) if is_active is not None else bool(row["is_active"])
            if role is not None:
                if role not in ROLES:
                    raise ValueError("Choose a valid role.")
                sets.append("role = ?")
                params.append(role)
                changes["role"] = role
            if is_active is not None:
                sets.append("is_active = ?")
                params.append(1 if is_active else 0)
                changes["is_active"] = bool(is_active)
            if row["role"] == "Admin" and bool(row["is_active"]) and not (will_be_admin and will_be_active):
                if _active_admin_count(conn, excluding=uname) == 0:
                    raise ValueError("At least one active administrator must remain.")
            if new_password:
                err = validate_password_strength(new_password, uname)
                if err:
                    raise ValueError(err)
                sets += ["password_hash = ?", "must_change_password = 1", "failed_attempts = 0", "locked_until = 0"]
                params.append(hash_password(new_password))
                changes["password_reset"] = True
            if not sets:
                return {"username": uname, "changed": False}
            conn.execute(f"UPDATE portal_users SET {', '.join(sets)} WHERE username = ?", [*params, uname])
            if new_password or is_active is False or role is not None:
                conn.execute("DELETE FROM portal_sessions WHERE username = ?", (uname,))  # sign them out everywhere
            _audit_user(conn, uname, "update", f"User {uname} updated: {', '.join(changes)}",
                        {k: v for k, v in changes.items() if k != "password_reset"} | ({"password_reset": True} if new_password else {}))
        return {"username": uname, "changed": True}
    finally:
        conn.close()
