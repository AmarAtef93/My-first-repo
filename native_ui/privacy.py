"""Data protection and leakage prevention.

What this layer does (all of it is local, no extra services):
  * Export guard    - every Excel / PDF / CSV export and every print asks for confirmation (patient data is leaving the
                      app), and is written to the audit log: who, what, how many rows, which file, when.
  * Watermark       - exported reports carry a "CONFIDENTIAL ... exported by <user> on <time>" notice, so a leaked file
                      can be traced back.
  * Masking         - optional: PIN, mobile and patient names are masked in exports (for files shared outside Home Care).
  * Privacy cover   - after N idle minutes the screen is covered (optionally needs a privacy PIN to continue), so a
                      patient list left open on a ward PC is not readable by a passer-by.
  * Capture block   - optional: the window is excluded from screenshots / screen recording / screen sharing (Windows).
  * Data folder ACL - the data folder (database, backups, exports, logs) is restricted to the signed-in Windows user,
                      SYSTEM and Administrators.
Settings are kept in `privacy_prefs.json` in the data folder and edited in Settings & Tools > Privacy (administrators).
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
from typing import Any

import app_paths
import security_auth
from . import i18n

DEFAULTS: dict[str, Any] = {
    "confirm_export": True,    # ask before any file leaves the app
    "watermark": True,         # confidentiality notice with user and time on every export
    "mask_exports": False,     # mask PIN / mobile / name in exports
    "cover_minutes": 5,        # privacy cover after this many idle minutes (0 = off)
    "block_capture": False,    # exclude the window from screen capture
    "harden_folder": True,     # restrict the data folder to the current user at start-up
    "pin_hash": "",            # optional privacy PIN needed to lift the cover
}

_cache: dict[str, Any] | None = None


def _path() -> str:
    return os.path.join(app_paths.DATA_DIR, "privacy_prefs.json")


def prefs() -> dict[str, Any]:
    global _cache
    if _cache is None:
        data: dict[str, Any] = {}
        try:
            with open(_path(), encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            pass
        _cache = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    return _cache


def reload() -> None:
    global _cache
    _cache = None


def save(**changes: Any) -> dict[str, Any]:
    p = {**prefs(), **{k: v for k, v in changes.items() if k in DEFAULTS}}
    p["cover_minutes"] = max(0, min(240, int(p["cover_minutes"] or 0)))
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(p, fh, indent=1)
    os.replace(tmp, _path())
    global _cache
    _cache = p
    _audit("settings", "privacy", "update", {k: ("***" if k == "pin_hash" else v) for k, v in changes.items()})
    return p


# ---- audit -------------------------------------------------------------------------------------------------
def _audit(record_type: str, record_id: str, action: str, detail: dict[str, Any], note: str = "") -> None:
    """Best effort: a failed log write must never block the user's work."""
    try:
        import db
        import db_core
        conn = db.get_connection()
        try:
            with conn:
                db_core.log_audit_event(conn, record_type, record_id, action, new_value=detail, note=note)
        finally:
            conn.close()
    except Exception:
        pass


def record_export(kind: str, path: str, rows: int, fmt: str) -> None:
    """Audit entry for a file or print job that carries patient data."""
    _audit("export", os.path.basename(path) if path else kind, "print" if fmt == "print" else "export",
           {"kind": kind, "format": fmt, "rows": rows, "folder": os.path.dirname(path) if path else "",
            "masked": bool(prefs()["mask_exports"])},
           note=f"{kind}: {rows} row(s) as {fmt}")


def confirm_export(parent, kind: str, rows: int) -> bool:
    """True when the export may go ahead (confirmation switched off, or the user agreed)."""
    if not prefs()["confirm_export"]:
        return True
    from .widgets import confirm
    return confirm(parent, "Patient data leaving the app",
                   "This will create a file or printout containing patient information. Save it only on approved "
                   "hospital devices, and do not send it through personal messaging or private e-mail. The export is "
                   "recorded in the audit log.", "Export")


# ---- masking -----------------------------------------------------------------------------------------------
PIN_KEYS = {"pin", "patient_pin", "PIN"}
PHONE_KEYS = {"phone", "patient_phone", "mobile", "caller_phone"}
NAME_KEYS = {"patient", "patient_name", "name_ar"}


def mask_pin(v: Any) -> Any:
    s = str(v or "")
    return v if len(s) <= 4 else "••••" + s[-4:]


def mask_phone(v: Any) -> Any:
    s = str(v or "")
    return v if len(s) <= 6 else s[:4] + "•••" + s[-3:]


def mask_name(v: Any) -> Any:
    parts = str(v or "").split()
    if len(parts) <= 1:
        return v
    return parts[0] + " " + " ".join(p[0] + "." for p in parts[1:])


def mask_cell(key: str, value: Any) -> Any:
    if not value:
        return value
    if key in PIN_KEYS:
        return mask_pin(value)
    if key in PHONE_KEYS:
        return mask_phone(value)
    if key in NAME_KEYS:
        return mask_name(value)
    return value


def mask_row_values(headers: list[str], values: list[Any]) -> list[Any]:
    """For plain tables written column by column (Completed / Not done / CSV exports): mask by the column title."""
    if not prefs()["mask_exports"]:
        return values
    out = []
    for h, v in zip(headers, values):
        key = {"PIN": "pin", "Patient": "patient_name", "Phone": "phone", "Mobile": "phone"}.get(h, "")
        out.append(mask_cell(key, v) if key else v)
    return out


def notice() -> str:
    return i18n.tr(f"CONFIDENTIAL — contains patient information. Exported by {security_auth.get_current_actor()} on "
                   f"{datetime.datetime.now():%Y-%m-%d %H:%M}. Do not share outside the hospital.")


def protect(report):
    """Return the report as it should leave the app: masked if asked, with the confidentiality notice."""
    import copy
    p = prefs()
    if not (p["mask_exports"] or p["watermark"]):
        return report
    rep = copy.deepcopy(report)
    if p["mask_exports"]:
        for sec in rep.sections:
            sec.rows = [{k: mask_cell(k, v) for k, v in row.items()} for row in sec.rows]
    if p["watermark"]:
        rep.footer = (rep.footer + "  " if rep.footer else "") + notice()
        rep.confidential = True
    return rep


# ---- privacy cover -----------------------------------------------------------------------------------------
def set_pin(pin: str) -> None:
    if pin:
        if len(pin) < 4:
            raise ValueError("The privacy PIN needs at least 4 characters.")
        save(pin_hash=security_auth.hash_password(pin))
    else:
        save(pin_hash="")


def check_pin(pin: str) -> bool:
    h = prefs()["pin_hash"]
    return (not h) or security_auth.verify_password(pin, h)


# ---- screen capture block ----------------------------------------------------------------------------------
def apply_capture_block(widget, on: bool) -> bool:
    """Windows 10 (2004+): keep this window out of screenshots, recordings and screen sharing."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        hwnd = int(widget.winId())
        WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if on else WDA_NONE))
    except Exception:
        return False


# ---- data folder permissions -------------------------------------------------------------------------------
def folder_status() -> str:
    """Human-readable summary of who can open the data folder."""
    if sys.platform != "win32":
        return "Not available on this system"
    try:
        out = subprocess.run(["icacls", app_paths.DATA_DIR], capture_output=True, text=True, timeout=15,
                             creationflags=0x08000000).stdout
    except Exception:
        return "Could not read the folder permissions"
    broad = [w for w in ("Everyone", "BUILTIN\\Users", "Authenticated Users") if w.lower() in out.lower()]
    return "Open to other users: " + ", ".join(broad) if broad else "Restricted to this user, SYSTEM and Administrators"


def harden_data_folder() -> tuple[bool, str]:
    """Remove inherited access and grant only the current user, SYSTEM and Administrators (Windows)."""
    if sys.platform != "win32":
        return False, "Not available on this system"
    if os.environ.get("SGH_SKIP_ACL") == "1":
        return False, "Skipped"
    user = os.environ.get("USERNAME") or ""
    if not user:
        return False, "Unknown Windows user"
    domain = os.environ.get("USERDOMAIN") or ""
    ident = f"{domain}\\{user}" if domain else user
    folder = app_paths.DATA_DIR
    try:
        # Directory only (no /T): existing files and sub-folders pick the change up through inheritance. Applying
        # (OI)(CI) grants to files one by one would leave them with an empty ACL and lock the user out.
        r = subprocess.run(
            ["icacls", folder, "/inheritance:r", "/grant:r", f"{ident}:(OI)(CI)F",
             "/grant:r", "SYSTEM:(OI)(CI)F", "/grant:r", "*S-1-5-32-544:(OI)(CI)F", "/C", "/Q"],
            capture_output=True, text=True, timeout=60, creationflags=0x08000000)
        ok = r.returncode == 0 and _can_still_use(folder)
        if not ok:   # never leave the user locked out of their own data
            subprocess.run(["icacls", folder, "/inheritance:e", "/C", "/Q"], capture_output=True, text=True,
                           timeout=60, creationflags=0x08000000)
        _audit("settings", "data_folder", "harden", {"ok": ok})
        return ok, "Data folder restricted" if ok else (r.stderr or r.stdout or "Access check failed, permissions kept as they were").strip()[:200]
    except Exception as exc:
        return False, str(exc)


def _can_still_use(folder: str) -> bool:
    """After changing permissions: create/read/delete a file, and open every existing file for reading."""
    try:
        probe = os.path.join(folder, ".access_check")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                with open(path, "rb"):
                    pass
        return True
    except OSError:
        return False
