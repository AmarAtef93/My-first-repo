"""Generates an anonymized demo SQLite database for distributable packaging.

Never modifies the live workspace database; writes to the specified output path.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def build_demo_database(output_path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    src_db = os.path.join(ROOT, "data", "alexandria_care.db")
    shutil.copy2(src_db, output_path)

    conn = sqlite3.connect(output_path)
    try:
        with conn:
            # Clear real patient visits, requests, events, and chat/AI tables
            for tbl in (
                "clinical_visits",
                "clinical_patients",
                "hc_request_items",
                "hc_request_events",
                "hc_requests",
                "homecare_patient_targets",
                "chat_history",
                "security_audit_log",
                "portal_sessions",
            ):
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
                ).fetchone()
                if exists:
                    conn.execute(f"DELETE FROM [{tbl}]")

            # Insert 1 anonymized demo patient
            conn.execute(
                """
                INSERT INTO clinical_patients (pin, name, target_sessions, phone, district, name_ar)
                VALUES ('90000001', 'Demo Patient (Sample)', 10, '01000000000', 'Smouha', 'مريض تجريبي')
                """
            )
        conn.execute("VACUUM")
    finally:
        conn.close()


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist", "demo_alexandria_care.db")
    build_demo_database(out)
    print("Demo database created at:", out)
