"""Generates an anonymized demo SQLite database for distributable packaging.

Never modifies the live workspace database; reads it through SQLite's online
backup API (so un-checkpointed WAL pages are included consistently) and writes
a scrubbed copy to the output path. The build fails if any patient, request,
account or audit row survives the scrub.
"""

from __future__ import annotations

import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Tables holding patient, billing, account, audit or derived free-text data.
CLEARED_TABLES = (
    "clinical_visits",
    "clinical_patients",
    "hc_request_items",
    "hc_request_events",
    "hc_requests",
    "homecare_patient_targets",
    "chat_history",
    "embeddings",
    "security_audit_log",
    "portal_sessions",
    "portal_users",
)

# Settings that embed import reports (patient names, PINs, file names).
CLEARED_SETTINGS = ("latest_excel_audit_report",)

# Marks the one-time Excel seed import as done so a fresh install never tries
# to (re)import spreadsheets into the demo database.
IMPORT_DONE_MARKER = ("hc_excel_5files_v4_master2026", "1")

DEMO_PATIENT = ("90000001", "Demo Patient (Sample)", 10, "01000000000", "Smouha", "مريض تجريبي")


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def build_demo_database(output_path: str, source_path: str | None = None) -> dict[str, int]:
    src_db = os.path.abspath(source_path or os.path.join(ROOT, "data", "alexandria_care.db"))
    out_db = os.path.abspath(output_path)
    if os.path.normcase(src_db) == os.path.normcase(out_db):
        raise ValueError("Refusing to overwrite the live database with a demo build.")
    os.makedirs(os.path.dirname(out_db), exist_ok=True)
    for suffix in ("", "-wal", "-shm", "-journal"):
        if os.path.exists(out_db + suffix):
            os.remove(out_db + suffix)

    src = sqlite3.connect(f"file:{src_db}?mode=ro", uri=True)
    conn = sqlite3.connect(out_db)
    try:
        src.backup(conn)
    finally:
        src.close()

    try:
        conn.execute("PRAGMA journal_mode=DELETE")
        # Drop append-only triggers so the audit table can be emptied in this copy only.
        for (trig,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='hc_request_events'"
        ).fetchall():
            conn.execute(f'DROP TRIGGER IF EXISTS "{trig}"')
        with conn:
            for tbl in CLEARED_TABLES:
                if _table_exists(conn, tbl):
                    conn.execute(f'DELETE FROM "{tbl}"')
            if _table_exists(conn, "clinical_settings"):
                conn.executemany(
                    "DELETE FROM clinical_settings WHERE key = ?", [(k,) for k in CLEARED_SETTINGS]
                )
                conn.execute(
                    "INSERT OR REPLACE INTO clinical_settings (key, value) VALUES (?, ?)", IMPORT_DONE_MARKER
                )
            if _table_exists(conn, "sqlite_sequence"):
                conn.execute("DELETE FROM sqlite_sequence")
            conn.execute(
                "INSERT INTO clinical_patients (pin, name, target_sessions, phone, district, name_ar) VALUES (?, ?, ?, ?, ?, ?)",
                DEMO_PATIENT,
            )
        # Rebuild the file so deleted rows do not linger in free pages.
        conn.execute("VACUUM")

        counts = {
            tbl: conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
            for tbl in CLEARED_TABLES
            if _table_exists(conn, tbl)
        }
    finally:
        conn.close()

    leaked = {t: n for t, n in counts.items() if n and not (t == "clinical_patients" and n == 1)}
    if leaked:
        os.remove(out_db)
        raise RuntimeError(f"Demo build aborted, rows survived the scrub: {leaked}")
    return counts


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist", "demo_alexandria_care.db")
    result = build_demo_database(out)
    print("Demo database created at:", out)
    print("Remaining rows in scrubbed tables:", result)
