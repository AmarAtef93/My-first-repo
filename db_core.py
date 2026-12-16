"""Core SQLite connection, schema initialization, stats, and backup utilities."""

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
from typing import Any

try:
    from app_paths import (
        DATA_DIR,
        BUNDLE_DIR,
        DB_PATH,
        BACKUPS_DIR,
        VALIDATED_SEED_PATH,
    )
    BASE_DIR = DATA_DIR
except ImportError:
    if getattr(sys, "frozen", False):
        BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        DATA_DIR = os.path.join(os.path.dirname(sys.executable), "data")
    else:
        BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
        DATA_DIR = os.path.join(BUNDLE_DIR, "data")
    BASE_DIR = DATA_DIR
    DB_PATH = os.path.join(DATA_DIR, "alexandria_care.db")
    BACKUPS_DIR = os.path.join(DATA_DIR, "backups")
    VALIDATED_SEED_PATH = os.path.join(DATA_DIR, "validated_hc_seed.json")
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(BACKUPS_DIR, exist_ok=True)

if not os.path.exists(DB_PATH):
    for candidate in [
        os.path.join(BUNDLE_DIR, "data", "alexandria_care.db"),
        os.path.join(BUNDLE_DIR, "alexandria_care.db"),
        r"C:\Antigravity\HomeCarePortal\data\alexandria_care.db",
    ]:
        if os.path.exists(candidate) and candidate != DB_PATH:
            try:
                shutil.copy2(candidate, DB_PATH)
                break
            except Exception:
                pass


def get_connection() -> sqlite3.Connection:
    """Returns a thread-safe connection to the Alexandria Home Care SQLite database."""
    conn = sqlite3.connect(DB_PATH, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn



NEUTRAL_TABLE_MAP = (
    ("physio_visits", "clinical_visits"),
    ("physio_patients", "clinical_patients"),
    ("physio_doctors", "clinical_staff"),
    ("physio_settings", "clinical_settings"),
)


def migrate_physio_tables_to_neutral(conn) -> bool:
    """Safely and reversibly renames legacy physio_* tables to clinical_* names."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            id TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL,
            reversible INTEGER NOT NULL DEFAULT 1
        );
    """)
    existing = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    renamed = False
    for old_name, new_name in NEUTRAL_TABLE_MAP:
        if old_name in existing and new_name not in existing:
            conn.execute(f"ALTER TABLE [{old_name}] RENAME TO [{new_name}]")
            renamed = True
    if renamed:
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (id, applied_at, reversible) VALUES (?, datetime('now'), 1)",
            ("physio_to_clinical_v1",),
        )
    return renamed


def rollback_neutral_tables_to_physio(conn) -> bool:
    """Reverses the clinical_* table rename back to legacy physio_* names."""
    existing = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    reverted = False
    for old_name, new_name in NEUTRAL_TABLE_MAP:
        if new_name in existing and old_name not in existing:
            conn.execute(f"ALTER TABLE [{new_name}] RENAME TO [{old_name}]")
            reverted = True
    if reverted:
        conn.execute("DELETE FROM schema_migrations WHERE id = ?", ("physio_to_clinical_v1",))
    return reverted


def _ensure_audit_columns(conn: sqlite3.Connection) -> None:
    """Extends hc_request_events with user_id, record_type, record_id, action, old/new JSON and append-only triggers."""
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='hc_request_events'"
    ).fetchone()
    if not exists:
        return
    cols = {r[1] for r in conn.execute("PRAGMA table_info(hc_request_events)").fetchall()}
    additions = [
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
        ("record_type", "TEXT NOT NULL DEFAULT 'request'"),
        ("record_id", "TEXT NOT NULL DEFAULT ''"),
        ("action", "TEXT NOT NULL DEFAULT ''"),
        ("old_value_json", "TEXT NOT NULL DEFAULT ''"),
        ("new_value_json", "TEXT NOT NULL DEFAULT ''"),
    ]
    for col_name, col_def in additions:
        if col_name not in cols:
            conn.execute(f"ALTER TABLE hc_request_events ADD COLUMN {col_name} {col_def}")
    row_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='hc_request_events'"
    ).fetchone()
    if row_sql and "ON DELETE CASCADE" in (row_sql["sql"] or "").upper():
        conn.execute("DROP TRIGGER IF EXISTS hc_request_events_no_update")
        conn.execute("DROP TRIGGER IF EXISTS hc_request_events_no_delete")
        conn.execute("""
            CREATE TABLE hc_request_events_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                from_status TEXT DEFAULT '',
                to_status TEXT NOT NULL,
                user_note TEXT DEFAULT '',
                created_at REAL NOT NULL,
                created_str TEXT NOT NULL,
                user_id TEXT NOT NULL DEFAULT '',
                record_type TEXT NOT NULL DEFAULT 'request',
                record_id TEXT NOT NULL DEFAULT '',
                action TEXT NOT NULL DEFAULT '',
                old_value_json TEXT NOT NULL DEFAULT '',
                new_value_json TEXT NOT NULL DEFAULT ''
            );
        """)
        conn.execute("""
            INSERT INTO hc_request_events_new (
                id, request_id, event_type, from_status, to_status, user_note, created_at, created_str,
                user_id, record_type, record_id, action, old_value_json, new_value_json
            )
            SELECT id, request_id, event_type, from_status, to_status, user_note, created_at, created_str,
                   user_id, record_type, record_id, action, old_value_json, new_value_json
            FROM hc_request_events;
        """)
        conn.execute("DROP TABLE hc_request_events")
        conn.execute("ALTER TABLE hc_request_events_new RENAME TO hc_request_events")
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS hc_request_events_no_update
        BEFORE UPDATE ON hc_request_events
        BEGIN
            SELECT RAISE(ABORT, 'Audit trail is append-only');
        END;
    """)
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS hc_request_events_no_delete
        BEFORE DELETE ON hc_request_events
        BEGIN
            SELECT RAISE(ABORT, 'Audit trail is append-only');
        END;
    """)


def _resolve_actor() -> str:
    try:
        import security_auth
        return security_auth.get_current_actor()
    except Exception:
        return "system"


def log_audit_event(
    conn: sqlite3.Connection,
    record_type: str,
    record_id: Any,
    action: str,
    old_value: Any = None,
    new_value: Any = None,
    note: str = "",
    request_id: str = "",
    from_status: str = "",
    to_status: str = "",
    user_id: str | None = None,
) -> None:
    """Appends an immutable audit entry to hc_request_events."""
    now = time.time()
    created_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    actor = user_id or _resolve_actor()
    old_json = json.dumps(old_value, ensure_ascii=False, default=str) if old_value is not None else ""
    new_json = json.dumps(new_value, ensure_ascii=False, default=str) if new_value is not None else ""
    conn.execute(
        """
        INSERT INTO hc_request_events (
            request_id, event_type, from_status, to_status, user_note, created_at, created_str,
            user_id, record_type, record_id, action, old_value_json, new_value_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(request_id or record_id or ""),
            f"{record_type}:{action}",
            str(from_status or ""),
            str(to_status or ""),
            str(note or ""),
            now,
            created_str,
            str(actor),
            str(record_type),
            str(record_id or ""),
            str(action),
            old_json,
            new_json,
        ),
    )


def query_audit_events(
    user_id: str = "",
    date_from: str = "",
    date_to: str = "",
    record_type: str = "",
    action: str = "",
    q: str = "",
    limit: int = 300,
) -> list[dict[str, Any]]:
    """Queries append-only audit events with optional filters."""
    conn = get_connection()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if user_id:
            clauses.append("LOWER(user_id) LIKE ?")
            params.append(f"%{user_id.strip().lower()}%")
        if date_from:
            clauses.append("substr(created_str, 1, 10) >= ?")
            params.append(date_from.strip())
        if date_to:
            clauses.append("substr(created_str, 1, 10) <= ?")
            params.append(date_to.strip())
        if record_type:
            clauses.append("LOWER(record_type) = ?")
            params.append(record_type.strip().lower())
        if action:
            clauses.append("LOWER(action) = ?")
            params.append(action.strip().lower())
        if q:
            like = f"%{q.strip().lower()}%"
            clauses.append(
                "(LOWER(record_id) LIKE ? OR LOWER(user_note) LIKE ? OR LOWER(event_type) LIKE ? OR LOWER(old_value_json) LIKE ? OR LOWER(new_value_json) LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        lim = max(1, min(int(limit or 300), 2000))
        rows = conn.execute(
            f"""
            SELECT id, request_id, event_type, from_status, to_status, user_note, created_str,
                   user_id, record_type, record_id, action, old_value_json, new_value_json
            FROM hc_request_events
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            [*params, lim],
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def init_db() -> None:
    """Initializes tables, FTS5 virtual tables, and indexes."""
    conn = get_connection()
    with conn:
        migrate_physio_tables_to_neutral(conn)
        _ensure_audit_columns(conn)
        # 1. Main Processes Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS processes (
                id TEXT PRIMARY KEY,
                procedure_name TEXT NOT NULL,
                data_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
        """)

        # 2. Process Version Checkpoints Table (Server-side durable history)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS process_versions (
                id TEXT PRIMARY KEY,
                procedure_name TEXT NOT NULL,
                label TEXT,
                steps_count INTEGER NOT NULL,
                pathway TEXT,
                state_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                created_str TEXT NOT NULL
            );
        """)

        # 3. Normalized Steps Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                process_id TEXT NOT NULL,
                step_number INTEGER NOT NULL,
                name TEXT NOT NULL,
                setting TEXT NOT NULL,
                category TEXT NOT NULL,
                role TEXT,
                work_duration_sec REAL NOT NULL,
                from_location TEXT,
                to_location TEXT,
                parallelizable INTEGER NOT NULL DEFAULT 0,
                pathways_json TEXT,
                updated_at REAL NOT NULL
            );
        """)

        # 4. Clinical Policies Table (SGH Emergency Crash Cart & JCI Home Care Standards)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS policies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_doc TEXT NOT NULL,
                title TEXT NOT NULL,
                section TEXT,
                page_number INTEGER,
                content_text TEXT NOT NULL,
                category TEXT,
                created_at REAL NOT NULL
            );
        """)

        # 5. Embeddings Table (vector caching by content SHA-256)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS embeddings (
                hash TEXT PRIMARY KEY,
                item_type TEXT NOT NULL,
                item_id TEXT,
                model TEXT NOT NULL,
                dim INTEGER NOT NULL,
                vector_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
        """)

        # 6. Chat History Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                sources_json TEXT,
                created_at REAL NOT NULL
            );
        """)

        # 6b. SOP Governance & Clinical Approval Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sop_approvals (
                pathway_id TEXT PRIMARY KEY,
                procedure_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                reviewer_name TEXT,
                reviewer_role TEXT,
                notes TEXT,
                updated_at REAL NOT NULL,
                updated_str TEXT NOT NULL
            );
        """)

        # 6c. Home Care Multi-Service Tables (Staff, Patients, Visits, Targets, Settings)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clinical_staff (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                service_type TEXT NOT NULL DEFAULT 'physio',
                role_title TEXT DEFAULT 'Physiotherapist'
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clinical_patients (
                pin TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                name_ar TEXT DEFAULT '',
                target_sessions INTEGER DEFAULT 0,
                phone TEXT DEFAULT '',
                district TEXT DEFAULT ''
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clinical_visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_pin TEXT NOT NULL,
                doctor_id TEXT NOT NULL,
                visit_date TEXT NOT NULL,
                next_visit_date TEXT NOT NULL,
                notes TEXT,
                created_at REAL NOT NULL,
                service_type TEXT NOT NULL DEFAULT 'physio',
                receipt_number TEXT DEFAULT '',
                service_code TEXT DEFAULT '',
                service_name TEXT DEFAULT '',
                amount REAL DEFAULT 0,
                payment_method TEXT DEFAULT 'Cash',
                amount_paid REAL DEFAULT 0,
                remaining_amount REAL DEFAULT 0,
                duty_status TEXT DEFAULT 'On Duty'
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hc_service_catalog (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                cash_26 REAL NOT NULL DEFAULT 0,
                international_26 REAL NOT NULL DEFAULT 0,
                service_type TEXT NOT NULL DEFAULT 'nursing',
                smart_name TEXT DEFAULT '',
                included_visits INTEGER DEFAULT 1,
                is_package INTEGER DEFAULT 0,
                package_type TEXT DEFAULT 'Single Visit',
                unit_rate_egp REAL DEFAULT 0
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hc_staff_master (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                position TEXT NOT NULL DEFAULT 'Staff Member',
                section TEXT DEFAULT '',
                department TEXT DEFAULT '',
                service_type TEXT NOT NULL DEFAULT 'nursing'
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clinical_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        # "Not a duplicate": an alert the staff cleared for one patient (it returns if the name or phone changes)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS patient_duplicate_dismissals (
                pin TEXT PRIMARY KEY,
                signature TEXT NOT NULL DEFAULT '',
                dismissed_at REAL NOT NULL,
                dismissed_by TEXT NOT NULL DEFAULT ''
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS homecare_patient_targets (
                patient_pin TEXT NOT NULL,
                service_type TEXT NOT NULL,
                target_sessions INTEGER NOT NULL,
                PRIMARY KEY (patient_pin, service_type)
            );
        """)

        # Perform runtime column migrations if upgrading existing databases
        try:
            conn.execute("ALTER TABLE clinical_visits ADD COLUMN service_type TEXT NOT NULL DEFAULT 'physio';")
        except sqlite3.OperationalError:
            pass
        try:
            conn.execute("ALTER TABLE clinical_staff ADD COLUMN service_type TEXT NOT NULL DEFAULT 'physio';")
        except sqlite3.OperationalError:
            pass
        try:
            conn.execute("ALTER TABLE clinical_staff ADD COLUMN role_title TEXT DEFAULT 'Physiotherapist';")
        except sqlite3.OperationalError:
            pass
        try:
            conn.execute("ALTER TABLE clinical_visits ADD COLUMN receipt_number TEXT DEFAULT '';")
        except sqlite3.OperationalError:
            pass
        for col_ddl in (
            "ALTER TABLE clinical_visits ADD COLUMN service_code TEXT DEFAULT '';",
            "ALTER TABLE clinical_visits ADD COLUMN service_name TEXT DEFAULT '';",
            "ALTER TABLE clinical_visits ADD COLUMN amount REAL DEFAULT 0;",
            "ALTER TABLE clinical_visits ADD COLUMN payment_method TEXT DEFAULT 'Cash';",
            "ALTER TABLE clinical_visits ADD COLUMN amount_paid REAL DEFAULT 0;",
            "ALTER TABLE clinical_visits ADD COLUMN remaining_amount REAL DEFAULT 0;",
            "ALTER TABLE clinical_visits ADD COLUMN duty_status TEXT DEFAULT 'On Duty';",
            "ALTER TABLE clinical_patients ADD COLUMN phone TEXT DEFAULT '';",
            "ALTER TABLE clinical_patients ADD COLUMN district TEXT DEFAULT '';",
            "ALTER TABLE clinical_patients ADD COLUMN name_ar TEXT DEFAULT '';",
            "ALTER TABLE hc_staff_master ADD COLUMN arabic_name TEXT DEFAULT '';",
            "ALTER TABLE hc_service_catalog ADD COLUMN smart_name TEXT DEFAULT '';",
            "ALTER TABLE hc_service_catalog ADD COLUMN included_visits INTEGER DEFAULT 1;",
            "ALTER TABLE hc_service_catalog ADD COLUMN is_package INTEGER DEFAULT 0;",
            "ALTER TABLE hc_service_catalog ADD COLUMN package_type TEXT DEFAULT 'Single Visit';",
            "ALTER TABLE hc_service_catalog ADD COLUMN unit_rate_egp REAL DEFAULT 0;",
            # shifts / sessions one visit row covers (2 when two same-day shifts were combined into one visit)
            "ALTER TABLE clinical_visits ADD COLUMN units INTEGER DEFAULT 1;",
            "ALTER TABLE hc_service_catalog ADD COLUMN category TEXT DEFAULT '';",
            "ALTER TABLE hc_service_catalog ADD COLUMN arabic_name TEXT DEFAULT '';",
        ):
            try:
                conn.execute(col_ddl)
            except sqlite3.OperationalError:
                pass

        # 7. SQLite FTS5 Full-Text Search Virtual Table for Policies
        try:
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS fts_policies USING fts5(
                    title,
                    section,
                    content_text,
                    source_doc,
                    content='policies',
                    content_rowid='id'
                );
            """)
            # Triggers to keep FTS in sync with policies table
            conn.execute("""
                CREATE TRIGGER IF NOT EXISTS trg_policies_ai AFTER INSERT ON policies BEGIN
                    INSERT INTO fts_policies(rowid, title, section, content_text, source_doc)
                    VALUES (new.id, new.title, new.section, new.content_text, new.source_doc);
                END;
            """)
            conn.execute("""
                CREATE TRIGGER IF NOT EXISTS trg_policies_ad AFTER DELETE ON policies BEGIN
                    INSERT INTO fts_policies(fts_policies, rowid, title, section, content_text, source_doc)
                    VALUES('delete', old.id, old.title, old.section, old.content_text, old.source_doc);
                END;
            """)
        except sqlite3.OperationalError:
            pass

        # 8. Performance Indexes for Home Care Multi-Service Queries
        conn.execute("CREATE INDEX IF NOT EXISTS idx_physio_visits_patient_date ON clinical_visits(patient_pin, visit_date);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_physio_visits_doctor ON clinical_visits(doctor_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_physio_visits_service_date ON clinical_visits(service_type, visit_date);")

        # 9. Home Care Requests, Pre-lists, Events, and Not-Done Workflow
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hc_requests (
                id TEXT PRIMARY KEY,
                received_at TEXT NOT NULL,
                channel TEXT NOT NULL DEFAULT 'Call Center',
                caller_name TEXT DEFAULT '',
                caller_phone TEXT DEFAULT '',
                patient_pin TEXT NOT NULL,
                service_type TEXT NOT NULL DEFAULT 'physio',
                priority TEXT NOT NULL DEFAULT 'routine',
                requested_at TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'received',
                assigned_staff_id TEXT DEFAULT '',
                scheduled_at TEXT DEFAULT '',
                total_amount REAL DEFAULT 0,
                discount_pct REAL DEFAULT 0,
                discount_reason TEXT DEFAULT '',
                receipt_number TEXT DEFAULT '',
                payment_method TEXT DEFAULT 'Cash',
                not_done_reason TEXT DEFAULT '',
                not_done_stage TEXT DEFAULT '',
                not_done_note TEXT DEFAULT '',
                visit_id INTEGER DEFAULT NULL,
                is_legacy INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hc_request_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                service_code TEXT NOT NULL,
                service_name TEXT NOT NULL,
                qty INTEGER NOT NULL DEFAULT 1,
                unit_price REAL NOT NULL DEFAULT 0,
                line_total REAL NOT NULL DEFAULT 0,
                FOREIGN KEY(request_id) REFERENCES hc_requests(id) ON DELETE CASCADE
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hc_request_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                from_status TEXT DEFAULT '',
                to_status TEXT NOT NULL,
                user_note TEXT DEFAULT '',
                created_at REAL NOT NULL,
                created_str TEXT NOT NULL
            );
        """)
        # On a new install the table only exists from here on: add the audit columns and append-only triggers now,
        # or every audit entry (sign-ins included) fails until the app is started a second time.
        _ensure_audit_columns(conn)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hc_not_done_reasons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                reason_text TEXT NOT NULL UNIQUE,
                is_active INTEGER DEFAULT 1
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS hc_service_prelist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                service_type TEXT NOT NULL,
                service_code TEXT NOT NULL,
                is_starred INTEGER DEFAULT 1,
                bundle_name TEXT DEFAULT '',
                created_at REAL NOT NULL,
                UNIQUE(service_type, service_code, bundle_name)
            );
        """)

        try:
            conn.execute("ALTER TABLE clinical_visits ADD COLUMN request_id TEXT DEFAULT '';")
        except sqlite3.OperationalError:
            pass

        for tbl in ("clinical_visits", "hc_requests"):
            for col_def in (
                "package_id TEXT DEFAULT ''",
                "package_seq INTEGER DEFAULT 0",
                "package_total_sessions INTEGER DEFAULT 1",
                "package_total_amount REAL DEFAULT 0.0",
                "additional_staff_ids TEXT DEFAULT '[]'",
            ):
                try:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col_def};")
                except sqlite3.OperationalError:
                    pass

        # visit time and multi-visit schedules (independent of the catalogue "package" columns above)
        for col_def in (
            "scheduled_time TEXT DEFAULT ''",
            "schedule_id TEXT DEFAULT ''",
            "schedule_seq INTEGER DEFAULT 0",
            "schedule_total INTEGER DEFAULT 0",
        ):
            try:
                conn.execute(f"ALTER TABLE hc_requests ADD COLUMN {col_def};")
            except sqlite3.OperationalError:
                pass
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_requests_sched ON hc_requests(schedule_id);")
        # lookups used by the details panel, receipt checks and reports
        conn.execute("CREATE INDEX IF NOT EXISTS idx_visits_receipt ON clinical_visits(receipt_number);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_visits_request ON clinical_visits(request_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_visits_doctor_date ON clinical_visits(doctor_id, visit_date);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_receipt ON hc_requests(receipt_number);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_staff ON hc_requests(assigned_staff_id);")

        # The receipt rule, enforced by the database itself (not only by the app; same rule as is_receipt_conflict):
        # one receipt number may cover several services of the SAME patient on the SAME day, or the sessions of one
        # multi-visit package (same package code, different days); never another patient. Blank receipts and
        # "Inpatient Bill" labels are exempt. When a patient is merged or a day re-dated, all visits of the receipt
        # move one by one, so a visit sharing the receipt with the patient / day it is leaving (OLD) is not a conflict.
        conn.execute("CREATE INDEX IF NOT EXISTS idx_visits_receipt_norm ON clinical_visits(LOWER(TRIM(receipt_number)));")
        # Older receipt cleanup installed global uniqueness, conflicting with the sharing rules below.
        conn.execute("DROP INDEX IF EXISTS idx_clinical_visits_unique_receipt")
        conn.execute("DROP TRIGGER IF EXISTS trg_receipt_one_patient_insert")
        conn.execute("DROP TRIGGER IF EXISTS trg_receipt_one_patient_update")
        _pkg = ("(UPPER(TRIM(v.service_code)) = UPPER(TRIM(NEW.service_code)) AND EXISTS (SELECT 1 FROM hc_service_catalog c "
                "WHERE UPPER(TRIM(c.code)) = UPPER(TRIM(NEW.service_code)) AND c.included_visits > 1))")
        conn.execute(f"""
            CREATE TRIGGER IF NOT EXISTS trg_receipt_rule_insert
            BEFORE INSERT ON clinical_visits
            WHEN TRIM(COALESCE(NEW.receipt_number, '')) <> '' AND LOWER(NEW.receipt_number) NOT LIKE '%inpatient%'
             AND EXISTS (SELECT 1 FROM clinical_visits v
                         WHERE LOWER(TRIM(v.receipt_number)) = LOWER(TRIM(NEW.receipt_number))
                           AND (v.patient_pin <> NEW.patient_pin
                                OR (SUBSTR(v.visit_date, 1, 10) <> SUBSTR(NEW.visit_date, 1, 10) AND NOT {_pkg})))
            BEGIN
                SELECT RAISE(ABORT, 'Receipt conflict: this receipt number already belongs to another patient or another day.');
            END;
        """)
        conn.execute(f"""
            CREATE TRIGGER IF NOT EXISTS trg_receipt_rule_update
            BEFORE UPDATE OF receipt_number, patient_pin, visit_date, service_code ON clinical_visits
            WHEN TRIM(COALESCE(NEW.receipt_number, '')) <> '' AND LOWER(NEW.receipt_number) NOT LIKE '%inpatient%'
             AND EXISTS (SELECT 1 FROM clinical_visits v
                         WHERE v.id <> NEW.id
                           AND LOWER(TRIM(v.receipt_number)) = LOWER(TRIM(NEW.receipt_number))
                           AND ((v.patient_pin <> NEW.patient_pin AND v.patient_pin <> OLD.patient_pin)
                                OR (SUBSTR(v.visit_date, 1, 10) <> SUBSTR(NEW.visit_date, 1, 10)
                                    AND SUBSTR(v.visit_date, 1, 10) <> SUBSTR(OLD.visit_date, 1, 10) AND NOT {_pkg})))
            BEGIN
                SELECT RAISE(ABORT, 'Receipt conflict: this receipt number already belongs to another patient or another day.');
            END;
        """)

        conn.execute("CREATE INDEX IF NOT EXISTS idx_physio_visits_pkg ON clinical_visits(package_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_requests_pkg ON hc_requests(package_id);")

        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_requests_status ON hc_requests(status);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_requests_patient ON hc_requests(patient_pin);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_requests_service ON hc_requests(service_type);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_requests_visit ON hc_requests(visit_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_req_items_req ON hc_request_items(request_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_hc_req_events_req ON hc_request_events(request_id);")

    conn.close()


def hash_text(text: str) -> str:
    """Generates a SHA-256 hash for text deduplication and vector caching."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def get_db_stats() -> dict[str, Any]:
    """Returns database size, record counts, and clinical statistics."""
    conn = get_connection()
    def _safe_count(tbl: str) -> int:
        try:
            return conn.execute(f"SELECT COUNT(*) FROM [{tbl}]").fetchone()[0]
        except Exception:
            return 0

    proc_cnt = _safe_count("processes")
    ver_cnt = _safe_count("process_versions")
    pol_cnt = _safe_count("policies")
    emb_cnt = _safe_count("embeddings")
    chat_cnt = _safe_count("chat_history")
    vis_cnt = _safe_count("clinical_visits")
    pat_cnt = _safe_count("clinical_patients")
    cat_cnt = _safe_count("hc_service_catalog")
    stf_cnt = _safe_count("hc_staff_master")
    conn.close()

    db_size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0

    return {
        "db_path": DB_PATH,
        "db_size_bytes": db_size,
        "db_size_kb": round(db_size / 1024, 1),
        "processes_count": proc_cnt,
        "versions_count": ver_cnt,
        "policies_count": pol_cnt,
        "embeddings_count": emb_cnt,
        "chat_messages_count": chat_cnt,
        "visits_count": vis_cnt,
        "patients_count": pat_cnt,
        "catalog_count": cat_cnt,
        "staff_count": stf_cnt,
    }


def classify_visit_procedure_role(
    doctor_id: str,
    service_name: str,
    service_type: str = "",
) -> tuple[str, str]:
    """Differentiate whether a visit requires/is a Doctor, Nurse, Lab, or Physio procedure."""
    doc_upper = str(doctor_id or "").strip().upper()
    svc_upper = str(service_name or "").strip().upper()
    stype_lower = str(service_type or "").strip().lower()

    if "UNASSIGNED-MD" in doc_upper:
        return "doctor", "Doctor Procedure"
    if "UNASSIGNED-RN" in doc_upper:
        return "nurse", "Nurse Procedure"
    if "UNASSIGNED-LAB" in doc_upper:
        return "lab", "Lab / Sampling"
    if "UNASSIGNED-PT" in doc_upper:
        return "physio", "Physio Procedure"

    if any(k in svc_upper for k in ("NURSE", "NURSING", "CAREGIVER", "DRESSING", "CATHETER", "CANNULA", "IV SOLUTION", "INJECTION", "ENEMA", "SUCTION", "RYLE", "WOUND")):
        return "nurse", "Nurse Procedure"
    if any(k in svc_upper for k in ("BLOOD", "LAB", "SWAB", "CULTURE", "URINE", "STOOL", "ECG")):
        return "lab", "Lab / Sampling"
    if any(k in svc_upper for k in ("PHYSIO", "REHAB", "THERAPY", "EXERCISE")):
        return "physio", "Physio Procedure"
    if any(k in svc_upper for k in ("SPECIALIST", "CONSULTANT", "DOCTOR", "PHYSICIAN", "FOLLOW UP", "GP", "EXAMINATION", "EVALUATION")):
        return "doctor", "Doctor Procedure"

    if stype_lower == "doctor":
        return "doctor", "Doctor Procedure"
    if stype_lower in ("nursing", "nurse"):
        return "nurse", "Nurse Procedure"
    if stype_lower == "lab":
        return "lab", "Lab / Sampling"
    if stype_lower == "physio":
        return "physio", "Physio Procedure"

    return "clinician", "Clinical Procedure"


def is_receipt_conflict(
    visit_a: dict[str, Any],
    visit_b: dict[str, Any],
) -> bool:
    """Return True if two visits may NOT share one receipt number (the receipt rule, agreed 2026-11-16).

    One hospital receipt may cover several services of the SAME patient on the SAME day, or the sessions of one
    multi-visit package (same package service code, on different days). Anything else is a conflict: another
    patient, or the same patient on another day with a non-package service. The database triggers
    `trg_receipt_rule_*` enforce exactly this rule; keep the two in step.
    """
    pin_a = str(visit_a.get("patient_pin") or "").strip()
    pin_b = str(visit_b.get("patient_pin") or "").strip()
    if pin_a and pin_b and pin_a != pin_b:
        return True
    day_a = str(visit_a.get("visit_date") or "").strip()[:10]
    day_b = str(visit_b.get("visit_date") or "").strip()[:10]
    if not day_a or not day_b or day_a == day_b:
        return False
    code_a = str(visit_a.get("service_code") or "").strip().upper()
    code_b = str(visit_b.get("service_code") or "").strip().upper()
    return not (code_a and code_a == code_b and code_a in package_service_codes())


_PACKAGE_CODES: frozenset[str] | None = None


def package_service_codes(refresh: bool = False) -> frozenset[str]:
    """Price-list codes that include more than one visit (packages); their sessions share the package receipt."""
    global _PACKAGE_CODES
    if _PACKAGE_CODES is None or refresh:
        conn = get_connection()
        try:
            _PACKAGE_CODES = frozenset(str(r[0]).strip().upper() for r in conn.execute(
                "SELECT code FROM hc_service_catalog WHERE included_visits > 1"))
        except sqlite3.Error:
            return frozenset()
        finally:
            conn.close()
    return _PACKAGE_CODES


def sync_visit_to_request(conn: sqlite3.Connection, visit_id: int) -> str | None:
    """Ensures hc_requests stays in sync with any clinical_visits insert/update."""
    vid = int(visit_id)
    v = conn.execute("SELECT * FROM clinical_visits WHERE id = ?", (vid,)).fetchone()
    if not v:
        return None

    now = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    v_date = str(v["visit_date"] or "").strip()
    amt = float(v["amount"] or 0.0)
    st = str(v["service_type"] or "physio").strip()
    rcpt = str(v["receipt_number"] or "").strip()
    doc = str(v["doctor_id"] or "").strip()
    paym = str(v["payment_method"] or "Cash").strip()
    notes = str(v["notes"] or "").strip()
    pin = str(v["patient_pin"] or "").strip()
    scode = str(v["service_code"] or "").strip() or "EGHOC-0127"
    sname = str(v["service_name"] or "").strip() or "Clinical Visit"
    pkg_id = str(v["package_id"] or "").strip() if "package_id" in v.keys() else ""
    pkg_seq = int(v["package_seq"] or 0) if "package_seq" in v.keys() else 0
    pkg_tot = int(v["package_total_sessions"] or 1) if "package_total_sessions" in v.keys() else 1
    pkg_amt = float(v["package_total_amount"] or 0.0) if "package_total_amount" in v.keys() else 0.0
    add_staff = str(v["additional_staff_ids"] or "[]").strip() if "additional_staff_ids" in v.keys() else "[]"

    req_row = None
    if v["request_id"]:
        req_row = conn.execute("SELECT id FROM hc_requests WHERE id = ?", (v["request_id"],)).fetchone()
    if not req_row:
        req_row = conn.execute("SELECT id FROM hc_requests WHERE visit_id = ?", (vid,)).fetchone()

    if req_row:
        req_id = req_row["id"]
        conn.execute(
            """
            UPDATE hc_requests
            SET patient_pin = ?, service_type = ?, assigned_staff_id = ?, scheduled_at = ?,
                total_amount = ?, receipt_number = ?, payment_method = ?, notes = ?,
                package_id = ?, package_seq = ?, package_total_sessions = ?, package_total_amount = ?,
                additional_staff_ids = ?, updated_at = ?
            WHERE id = ?
            """,
            (pin, st, doc, v_date, amt, rcpt, paym, notes, pkg_id, pkg_seq, pkg_tot, pkg_amt, add_staff, now, req_id),
        )
        units = max(1, int(v["units"] or 1)) if "units" in v.keys() else 1
        conn.execute(
            "UPDATE hc_request_items SET qty = ?, unit_price = ?, line_total = ? WHERE request_id = ?",
            (units, round(amt / units, 2), amt, req_id),
        )
        if not v["request_id"]:
            conn.execute("UPDATE clinical_visits SET request_id = ? WHERE id = ?", (req_id, vid))
        return req_id

    req_id = f"REQ-VIS-{vid:04d}"
    # A logged visit in clinical_visits is already completed/done even if receipt or staff metadata is missing.
    status = "done"
    conn.execute(
        """
        INSERT OR REPLACE INTO hc_requests
        (id, received_at, channel, caller_name, caller_phone, patient_pin, service_type, priority,
         requested_at, notes, status, assigned_staff_id, scheduled_at, total_amount, discount_pct,
         discount_reason, receipt_number, payment_method, visit_id, is_legacy,
         package_id, package_seq, package_total_sessions, package_total_amount, additional_staff_ids, created_at, updated_at)
        VALUES (?, ?, 'Portal', '', '', ?, ?, 'routine', ?, ?, ?, ?, ?, ?, 0, '', ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            req_id,
            v_date or now_str[:10],
            pin,
            st,
            v_date or now_str[:10],
            notes,
            status,
            doc,
            v_date,
            amt,
            rcpt,
            paym,
            vid,
            pkg_id,
            pkg_seq,
            pkg_tot,
            pkg_amt,
            add_staff,
            float(v["created_at"] or now),
            now,
        ),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO hc_request_items (request_id, service_code, service_name, qty, unit_price, line_total)
        VALUES (?, ?, ?, 1, ?, ?)
        """,
        (req_id, scode, sname, amt, amt),
    )
    conn.execute("UPDATE clinical_visits SET request_id = ? WHERE id = ?", (req_id, vid))
    conn.execute(
        """
        INSERT INTO hc_request_events (request_id, event_type, from_status, to_status, user_note, created_at, created_str)
        VALUES (?, 'synced_from_visit', '', ?, ?, ?, ?)
        """,
        (req_id, status, f"Synced from Visit #{vid}", now, now_str),
    )
    return req_id


def reconcile_multi_visit_packages(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Links multi-visit package rows by (patient_pin, service_code) and computes per-visit amounts."""
    should_close = False
    if conn is None:
        conn = get_connection()
        should_close = True

    packages_created = 0
    visits_updated = 0
    try:
        cat_rows = conn.execute(
            "SELECT code, cash_26, included_visits FROM hc_service_catalog WHERE included_visits > 1"
        ).fetchall()
        pkg_catalog = {
            str(r["code"]).strip().upper(): (int(r["included_visits"]), float(r["cash_26"] or 0.0))
            for r in cat_rows
        }
        if not pkg_catalog:
            return {"packages": 0, "visits_updated": 0}

        placeholders = ",".join("?" for _ in pkg_catalog)
        rows = conn.execute(
            f"""
            SELECT id, patient_pin, service_code, visit_date, amount, amount_paid, remaining_amount, package_id, package_total_amount,
                   MAX(1, COALESCE(units, 1)) AS units
            FROM clinical_visits
            WHERE UPPER(TRIM(service_code)) IN ({placeholders})
            ORDER BY patient_pin ASC, UPPER(TRIM(service_code)) ASC, visit_date ASC, id ASC
            """,
            list(pkg_catalog.keys()),
        ).fetchall()

        from collections import defaultdict
        groups: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
        for r in rows:
            groups[(str(r["patient_pin"]).strip(), str(r["service_code"]).strip().upper())].append(r)

        with conn:
            for (pin, scode), vlist in groups.items():
                inc_visits, default_pkg_price = pkg_catalog[scode]
                if inc_visits <= 1 or default_pkg_price <= 0:
                    continue
                short_code = scode.replace("-", "")
                slot = 0                       # shifts counted so far; a combined visit (units = 2) takes 2 slots
                for v in vlist:
                    units = max(1, int(v["units"] or 1))
                    first, last = slot, slot + units - 1
                    slot += units
                    pkg_num = (first // inc_visits) + 1
                    seq = (last % inc_visits) + 1 if last // inc_visits == first // inc_visits else inc_visits
                    pkg_id = f"PKG-{pin}-{short_code}-{pkg_num:02d}"
                    existing_pkg_amt = float(v["package_total_amount"] or 0.0) if "package_total_amount" in v.keys() else 0.0
                    pkg_price = existing_pkg_amt if existing_pkg_amt > 0 else default_pkg_price
                    unit_amt = round(pkg_price / inc_visits, 2)
                    visit_amt = 0.0
                    for s in range(first, last + 1):
                        s_seq = (s % inc_visits) + 1
                        visit_amt += round(pkg_price - unit_amt * (inc_visits - 1), 2) if s_seq == inc_visits else unit_amt
                    visit_amt = round(visit_amt, 2)
                    if units > 1:              # a combined visit keeps the exact sum of the visits it replaced
                        visit_amt = round(float(v["amount"] or 0.0), 2) or visit_amt
                    paid = float(v["amount_paid"] or 0.0)
                    # A visit that was already settled stays settled: splitting a package price into per-visit amounts
                    # leaves a few piasters of rounding on the last visit, which must not show up as an unpaid balance.
                    if float(v["remaining_amount"] or 0.0) < 1.0:
                        paid = visit_amt
                    if paid > visit_amt:
                        paid = visit_amt
                    rem = max(0.0, round(visit_amt - paid, 2))
                    conn.execute(
                        """
                        UPDATE clinical_visits
                        SET package_id = ?, package_seq = ?, package_total_sessions = ?,
                            package_total_amount = ?, amount = ?, amount_paid = ?, remaining_amount = ?
                        WHERE id = ?
                        """,
                        (pkg_id, seq, inc_visits, pkg_price, visit_amt, paid, rem, v["id"]),
                    )
                    sync_visit_to_request(conn, v["id"])
                    visits_updated += 1
                    if seq == 1:
                        packages_created += 1
    finally:
        if should_close:
            conn.close()

    return {"packages": packages_created, "visits_updated": visits_updated}


def get_backups_dir() -> str:
    """Return the directory where SQLite backups are stored, creating it if needed."""
    bdir = os.path.join(os.path.dirname(DB_PATH), "backups")
    os.makedirs(bdir, exist_ok=True)
    return bdir


_BACKUP_MAGIC = b"SGHBKP1"


def _dpapi_protect(raw: bytes) -> bytes:
    if os.name != "nt":
        return raw
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(in_blob), "SGHBackupKey", None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("CryptProtectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(enc: bytes) -> bytes:
    if os.name != "nt":
        return enc
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    buf = ctypes.create_string_buffer(enc, len(enc))
    in_blob = DATA_BLOB(len(enc), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        raise OSError("CryptUnprotectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def _get_or_create_dpapi_key() -> bytes:
    key_path = os.path.join(os.path.dirname(DB_PATH), ".backup_key.dpapi")
    if os.path.exists(key_path):
        with open(key_path, "rb") as fh:
            return _dpapi_unprotect(fh.read())
    key = os.urandom(32)
    with open(key_path, "wb") as fh:
        fh.write(_dpapi_protect(key))
    return key


def _encrypt_backup_bytes(raw: bytes, passphrase: str | None = None) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = os.urandom(16)
    nonce = os.urandom(12)
    if passphrase:
        flags = b"\x01"
        key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, 120_000, dklen=32)
    else:
        flags = b"\x00"
        key = _get_or_create_dpapi_key()
    ct = AESGCM(key).encrypt(nonce, raw, _BACKUP_MAGIC + flags)
    return _BACKUP_MAGIC + flags + salt + nonce + ct


def _decrypt_backup_bytes(blob: bytes, passphrase: str | None = None) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not blob.startswith(_BACKUP_MAGIC) or len(blob) < len(_BACKUP_MAGIC) + 1 + 16 + 12 + 16:
        raise ValueError("Invalid encrypted backup header")
    pos = len(_BACKUP_MAGIC)
    flags = blob[pos : pos + 1]
    salt = blob[pos + 1 : pos + 17]
    nonce = blob[pos + 17 : pos + 29]
    ct = blob[pos + 29 :]
    if flags == b"\x01":
        if not passphrase:
            raise ValueError("Admin passphrase is required to decrypt this backup")
        key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, 120_000, dklen=32)
    else:
        key = _get_or_create_dpapi_key()
    return AESGCM(key).decrypt(nonce, ct, _BACKUP_MAGIC + flags)


def validate_sqlite_backup_file(db_file: str) -> tuple[bool, str]:
    """Validates SQLite integrity_check and required core schema tables."""
    conn = sqlite3.connect(db_file)
    try:
        chk = conn.execute("PRAGMA integrity_check").fetchone()
        if not chk or str(chk[0]).lower() != "ok":
            return False, f"SQLite integrity check failed: {chk}"
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        required = {"clinical_visits", "clinical_patients", "hc_requests"}
        missing = required - tables
        if missing:
            return False, f"Backup schema missing required tables: {', '.join(sorted(missing))}"
        return True, "ok"
    except sqlite3.Error as exc:
        return False, f"Invalid SQLite file: {exc}"
    finally:
        conn.close()


def backup_database(reason: str = "manual", max_keep: int = 30, passphrase: str | None = None) -> dict[str, Any]:
    """Create an AES-256-GCM encrypted SQLite backup using sqlite3.Connection.backup()."""
    import tempfile

    bdir = get_backups_dir()
    safe_reason = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in str(reason or "manual")).strip("_") or "manual"
    ts = time.strftime("%Y%m%d_%H%M%S")
    fname = f"alexandria_care_{ts}_{safe_reason}.db.enc"
    dest_path = os.path.join(bdir, fname)
    # Two backups with the same reason in the same second used to overwrite each other
    # (and could silently replace a passphrase-protected backup with a differently keyed one).
    n = 1
    while os.path.exists(dest_path):
        n += 1
        fname = f"alexandria_care_{ts}_{safe_reason}_{n}.db.enc"
        dest_path = os.path.join(bdir, fname)

    fd, tmp_db = tempfile.mkstemp(suffix=".db", dir=bdir)
    os.close(fd)
    try:
        src = sqlite3.connect(DB_PATH, timeout=30)
        dst = sqlite3.connect(tmp_db)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        with open(tmp_db, "rb") as fh:
            raw_bytes = fh.read()
    finally:
        if os.path.exists(tmp_db):
            os.remove(tmp_db)

    enc_bytes = _encrypt_backup_bytes(raw_bytes, passphrase=passphrase)
    with open(dest_path, "wb") as fh:
        fh.write(enc_bytes)

    # Prune oldest backups beyond max_keep
    try:
        files = sorted(
            [f for f in os.listdir(bdir) if f.endswith((".db.enc", ".db"))],
            key=lambda f: os.path.getmtime(os.path.join(bdir, f)),
            reverse=True,
        )
        for old_f in files[max_keep:]:
            try:
                os.remove(os.path.join(bdir, old_f))
            except OSError:
                pass
    except OSError:
        pass

    try:
        conn = get_connection()
        with conn:
            log_audit_event(conn, "backup", fname, "create", note=f"Encrypted backup ({safe_reason})")
        conn.close()
    except sqlite3.Error:
        pass

    return {
        "ok": True,
        "filename": fname,
        "path": dest_path,
        "encrypted": True,
        "size_bytes": os.path.getsize(dest_path) if os.path.exists(dest_path) else 0,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def list_database_backups() -> list[dict[str, Any]]:
    """List available SQLite backups newest-first."""
    bdir = get_backups_dir()
    out: list[dict[str, Any]] = []
    for f in os.listdir(bdir):
        if not f.endswith((".db.enc", ".db")):
            continue
        fp = os.path.join(bdir, f)
        try:
            st = os.stat(fp)
            out.append({
                "filename": f,
                "encrypted": f.endswith(".db.enc"),
                "size_bytes": st.st_size,
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
                "mtime": st.st_mtime,
            })
        except OSError:
            pass
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


def restore_database(filename: str, passphrase: str | None = None) -> dict[str, Any]:
    """Validates and restores an encrypted or legacy SQLite backup, keeping a pre-restore copy."""
    import tempfile

    bdir = get_backups_dir()
    safe_name = os.path.basename(str(filename or "").strip())
    src_path = os.path.join(bdir, safe_name)
    if not safe_name.endswith((".db.enc", ".db")) or not os.path.exists(src_path):
        return {"ok": False, "error": "Backup file not found"}

    tmp_restore: str | None = None
    try:
        if safe_name.endswith(".db.enc"):
            with open(src_path, "rb") as fh:
                raw_db = _decrypt_backup_bytes(fh.read(), passphrase=passphrase)
            fd, tmp_restore = tempfile.mkstemp(suffix=".db", dir=bdir)
            os.close(fd)
            with open(tmp_restore, "wb") as fh:
                fh.write(raw_db)
            candidate_db = tmp_restore
        else:
            candidate_db = src_path

        valid, msg = validate_sqlite_backup_file(candidate_db)
        if not valid:
            return {"ok": False, "error": msg}

        safety = backup_database(reason="pre_restore")
        src = sqlite3.connect(candidate_db)
        dst = sqlite3.connect(DB_PATH, timeout=30)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        conn = get_connection()
        with conn:
            log_audit_event(conn, "backup", safe_name, "restore", note=f"Restored from {safe_name}; safety={safety['filename']}")
        conn.close()
        return {"ok": True, "restored_from": safe_name, "safety_backup": safety["filename"]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        if tmp_restore and os.path.exists(tmp_restore):
            os.remove(tmp_restore)






# ---- Undo after delete / merge / combine -----------------------------------------------------------------------
# Those actions take an encrypted backup first. Undo puts that backup back, but only while nothing else has been
# saved since (otherwise the restore would silently erase that other work), and it keeps the audit trail whole:
# the action's own audit events are written again after the restore, followed by an "undo" event.
_UNDO_TABLES = ("hc_requests", "hc_request_items", "clinical_visits", "clinical_patients", "clinical_staff",
                "hc_staff_master", "hc_request_events", "mobile_reports", "mobile_staff", "clinical_settings")


def audit_mark() -> int:
    """The newest audit event id: take it just before an undoable action."""
    conn = get_connection()
    try:
        return int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM hc_request_events").fetchone()[0])
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def content_fingerprint() -> str:
    """A hash of everything Undo could overwrite; any save anywhere changes it."""
    import hashlib
    h = hashlib.sha256()
    conn = get_connection()
    try:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for t in _UNDO_TABLES:
            if t not in names:
                continue
            h.update(t.encode())
            for row in conn.execute(f"SELECT * FROM [{t}] ORDER BY rowid"):
                h.update(repr(tuple(row)).encode())
    finally:
        conn.close()
    return h.hexdigest()


def undo_with_backup(backup: str, before_audit_id: int, fingerprint: str, label: str) -> dict[str, Any]:
    """Undo one action: restore the backup it took, keep its audit events, add an "undo" event.
    ValueError when something else changed since (the backup can still be restored by hand)."""
    if not backup:
        raise ValueError("This action took no backup, so it cannot be undone here.")
    if content_fingerprint() != fingerprint:
        raise ValueError(f"Something else has been saved since, so Undo would erase it too. To go back anyway, restore "
                         f"the backup {backup} in Settings & Tools > Backup & restore.")
    conn = get_connection()
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(hc_request_events)") if r[1] != "id"]
        events = [tuple(r) for r in conn.execute(
            f"SELECT {', '.join(cols)} FROM hc_request_events WHERE id > ? ORDER BY id", (int(before_audit_id),))]
    finally:
        conn.close()
    res = restore_database(backup)
    if not res.get("ok"):
        raise ValueError(f"Undo failed: {res.get('error') or 'the backup could not be restored'}. Nothing was changed.")
    conn = get_connection()
    try:
        with conn:
            for ev in events:     # the action stays in the audit trail
                conn.execute(f"INSERT INTO hc_request_events ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", ev)
            log_audit_event(conn, "undo", backup, "undo", new_value={"backup": backup, "safety": res.get("safety_backup")},
                            note=f"Undone: {label}. Database put back from {backup} (taken just before); "
                                 f"safety backup {res.get('safety_backup')}")
    finally:
        conn.close()
    return res
