"""Safe offline/network update verifier with SHA-256 verification, DB backup, and rollback."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from typing import Any

import db_core

CURRENT_APP_VERSION = "2.0.0"


def compute_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_and_apply_update(manifest_path: str, target_exe_path: str) -> dict[str, Any]:
    """Checks a local/UNC update manifest JSON, verifies SHA-256, backs up DB, and applies atomically."""
    if not manifest_path or not os.path.exists(manifest_path):
        return {"ok": False, "status": "no_manifest", "message": "Update manifest not found."}

    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    new_ver = str(manifest.get("version") or "").strip()
    pkg_path = str(manifest.get("package_path") or "").strip()
    expected_sha = str(manifest.get("sha256") or "").strip().lower()

    if not new_ver or new_ver == CURRENT_APP_VERSION:
        return {"ok": True, "status": "up_to_date", "version": CURRENT_APP_VERSION}

    if not pkg_path or not os.path.exists(pkg_path):
        return {"ok": False, "status": "missing_package", "message": "Update package file not found."}

    actual_sha = compute_sha256(pkg_path).lower()
    if not expected_sha or actual_sha != expected_sha:
        return {"ok": False, "status": "checksum_mismatch", "message": "SHA-256 checksum verification failed."}

    # Back up DB before touching executable
    bak = db_core.backup_database(reason="pre_update", max_keep=30)
    if not bak.get("ok"):
        return {"ok": False, "status": "backup_failed", "message": "Pre-update DB backup failed."}

    rollback_copy = target_exe_path + ".rollback"
    try:
        if os.path.exists(target_exe_path):
            shutil.copy2(target_exe_path, rollback_copy)
        fd, tmp_dst = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(target_exe_path)), suffix=".tmp")
        os.close(fd)
        shutil.copy2(pkg_path, tmp_dst)
        os.replace(tmp_dst, target_exe_path)
        if os.path.exists(rollback_copy):
            os.remove(rollback_copy)
        return {"ok": True, "status": "updated", "version": new_ver, "backup": bak["filename"]}
    except OSError as exc:
        if os.path.exists(rollback_copy):
            try:
                shutil.copy2(rollback_copy, target_exe_path)
            except OSError:
                pass
        return {"ok": False, "status": "rollback_restored", "message": str(exc)}
