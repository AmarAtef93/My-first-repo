# -*- coding: utf-8 -*-
"""Centralized Application Paths and Single Data Directory Resolver
for Home Care Portal — Saudi German Hospital.

Ensures that all application data (SQLite database, automated backups,
master catalogs, WebView2 cache, runtime logs, and generated exports)
are strictly stored in ONE unified, persistent location.
"""

import os
import sys
import shutil


def get_bundle_dir() -> str:
    """Returns the read-only application code and bundled assets directory."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.dirname(os.path.abspath(__file__))


def get_app_data_dir() -> str:
    """Returns the single canonical data directory for all persistent app data.

    Resolution order:
    1. Explicit HOMECARE_DATA_DIR or SGH_DATA_DIR environment variable.
    2. When packaged/frozen (.exe): %APPDATA%\\SaudiGermanHospital\\HomeCarePortal\\data
       (never beside the executable in Program Files).
    3. When running from source: <project_root>\\data.
    """
    env_dir = os.environ.get("HOMECARE_DATA_DIR") or os.environ.get("SGH_DATA_DIR")
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return os.path.abspath(env_dir)

    if getattr(sys, "frozen", False):
        app_data = (
            os.environ.get("APPDATA")
            or os.environ.get("LOCALAPPDATA")
            or os.path.expanduser("~")
        )
        user_data_dir = os.path.join(app_data, "SaudiGermanHospital", "HomeCarePortal", "data")
        os.makedirs(user_data_dir, exist_ok=True)
        return os.path.abspath(user_data_dir)

    source_data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(source_data_dir, exist_ok=True)
    return os.path.abspath(source_data_dir)


# Canonical Root Directories
DATA_DIR = get_app_data_dir()
BUNDLE_DIR = get_bundle_dir()

# Structured Subdirectories
BACKUPS_DIR = os.path.join(DATA_DIR, "backups")
STORAGE_DIR = os.path.join(DATA_DIR, "app_storage")
LOGS_DIR = os.path.join(DATA_DIR, "logs")
EXPORTS_DIR = os.path.join(DATA_DIR, "exports")

for _d in (DATA_DIR, BACKUPS_DIR, STORAGE_DIR, LOGS_DIR, EXPORTS_DIR):
    os.makedirs(_d, exist_ok=True)

# Standard Primary Data Files
DB_PATH = os.path.join(DATA_DIR, "alexandria_care.db")
WINDOW_STATE_PATH = os.path.join(DATA_DIR, "window_state.json")
SAMPLE_PROCESS_PATH = os.path.join(DATA_DIR, "sample_process.json")
STAFF_MASTER_PATH = os.path.join(DATA_DIR, "sgh_staff_master.json")
VALIDATED_SEED_PATH = os.path.join(DATA_DIR, "validated_hc_seed.json")
LOG_FILE_PATH = os.path.join(LOGS_DIR, "home_care_portal.log")
STATIC_DIR = os.path.join(BUNDLE_DIR, "static")

# Seed the anonymized demo DB into the user data dir on first launch if missing.
# Only the scrubbed demo database is ever copied; a bundled live
# alexandria_care.db (real patient data) is never used as a seed.
if not os.path.exists(DB_PATH):
    _bundled_db = os.path.join(BUNDLE_DIR, "data", "demo_alexandria_care.db")
    if os.path.exists(_bundled_db) and os.path.abspath(_bundled_db) != os.path.abspath(DB_PATH):
        try:
            shutil.copy2(_bundled_db, DB_PATH)
        except OSError:
            pass

# Ensure essential bundled JSON assets exist in DATA_DIR
for _filename in ("sample_process.json", "sgh_staff_master.json", "validated_hc_seed.json"):
    _target = os.path.join(DATA_DIR, _filename)
    if not os.path.exists(_target):
        for _cand in (
            os.path.join(BUNDLE_DIR, "data", _filename),
            os.path.join(BUNDLE_DIR, _filename),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), _filename),
        ):
            if os.path.exists(_cand) and os.path.abspath(_cand) != os.path.abspath(_target):
                try:
                    shutil.copy2(_cand, _target)
                    break
                except OSError:
                    pass
