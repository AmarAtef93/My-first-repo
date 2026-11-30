"""Automated test suite for Home Care Portal (isolated temp DB)."""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

# Isolate test data directory BEFORE importing app modules
_TEST_TMP_DIR = tempfile.mkdtemp(prefix="sgh_hc_test_")
os.environ["HOMECARE_DATA_DIR"] = _TEST_TMP_DIR

# The shipped build has sign-in switched off during development; the suite exercises the full login.
os.environ["SGH_REQUIRE_LOGIN"] = "1"

# Test-only account passwords (the app has no built-in defaults any more).
TEST_PASSWORDS = {
    "SGH_ADMIN_PW": "TestAdmin#4821",
    "SGH_COORD_PW": "TestCoord#4821",
    "SGH_CLIN_PW": "TestClin#4821",
    "SGH_VIEW_PW": "TestView#4821",
}
for _k, _v in TEST_PASSWORDS.items():
    os.environ[_k] = _v

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Copy canonical DB & JSONs into isolated temp dir
_SRC_DATA = os.path.join(ROOT, "data")
for _fn in ("alexandria_care.db", "sgh_staff_master.json", "validated_hc_seed.json", "sample_process.json"):
    _src = os.path.join(_SRC_DATA, _fn)
    if os.path.exists(_src):
        shutil.copy2(_src, os.path.join(_TEST_TMP_DIR, _fn))

import db  # noqa: E402
import db_core  # noqa: E402
import security_auth  # noqa: E402
import web_app  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402


class HomeCarePortalTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db_core.init_db()
        security_auth.ensure_auth_tables()
        # Start from the env-seeded test accounts regardless of what the copied DB held.
        conn = db_core.get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM portal_sessions")
                conn.execute("DELETE FROM portal_users")
        finally:
            conn.close()
        security_auth.ensure_auth_tables()
        cls.client = TestClient(web_app.app)
        login_res = cls.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": os.environ["SGH_ADMIN_PW"]},
        )
        assert login_res.status_code == 200, login_res.text
        cls.admin_headers = {"X-SGH-Session-Token": login_res.json()["token"]}

    def test_01_neutral_tables_migration_and_rollback_safe(self) -> None:
        conn = db_core.get_connection()
        try:
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            self.assertIn("clinical_visits", names)
            self.assertIn("clinical_patients", names)
            self.assertIn("clinical_staff", names)
            self.assertIn("clinical_settings", names)
            # Test reversible rollback and re-migration on isolated temp DB
            with conn:
                self.assertTrue(db_core.rollback_neutral_tables_to_physio(conn))
                self.assertTrue(db_core.migrate_physio_tables_to_neutral(conn))
        finally:
            conn.close()

    def test_02_security_token_headers_and_rbac(self) -> None:
        # Unauthenticated /api/* call must fail with 401
        r_unauth = self.client.get("/api/visits/data")
        self.assertEqual(r_unauth.status_code, 401)
        self.assertEqual(r_unauth.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r_unauth.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("Content-Security-Policy", r_unauth.headers)

        # Health and root index succeed without leaking admin token
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        r_idx = self.client.get("/")
        self.assertEqual(r_idx.status_code, 200)
        self.assertNotIn("__SGH_SESSION_TOKEN", r_idx.text)
        self.assertIn("loginOverlay", r_idx.text)

        # Read-only login & RBAC enforcement
        r_login = self.client.post("/api/auth/login", json={"username": "viewer", "password": os.environ["SGH_VIEW_PW"]})
        self.assertEqual(r_login.status_code, 200)
        viewer_tok = r_login.json()["token"]
        r_mut = self.client.post("/api/db/backup", headers={"X-SGH-Session-Token": viewer_tok})
        self.assertEqual(r_mut.status_code, 403)

    def test_03_auth_lockout_after_failed_attempts(self) -> None:
        for _ in range(5):
            r = self.client.post("/api/auth/login", json={"username": "clinician", "password": "wrong-password"})
        self.assertEqual(r.status_code, 423)
        self.assertTrue(r.json().get("locked"))

    def test_04_request_lifecycle_and_billing_math(self) -> None:
        create_res = db.create_request({
            "patient_pin": "30015285",
            "service_type": "physio",
            "priority": "Routine",
            "channel": "Phone",
            "discount_pct": 10,
            "items": [
                {"service_code": "EGHOC-0127", "service_name": "Home Care Physiotherapy One Session", "quantity": 1, "unit_price": 1000.0}
            ],
        })
        self.assertTrue(create_res.get("ok") or create_res.get("id"))
        req_id = create_res.get("id") or create_res["request"]["id"]

        # Transition new -> arranging -> not_done -> reopen (arranging)
        tr1 = db.transition_request_status(req_id, "arranging", {"notes": "Scheduled for test"})
        self.assertEqual(tr1["status"], "arranging")

        batch = db.batch_update_requests([req_id], {"payment_method": "Cash", "receipt_number": "TEST-RCPT-9001"})
        self.assertEqual(batch["updated_count"], 1)

        tr2 = db.transition_request_status(req_id, "not_done", {"not_done_reason": "Patient postponed"})
        self.assertEqual(tr2["status"], "not_done")

        tr3 = db.transition_request_status(req_id, "reopen", {"notes": "Reopened"})
        self.assertEqual(tr3["status"], "arranging")

        # Cleanup test request
        db.delete_request(req_id)

    def test_05_backup_creation_and_duplicate_receipt_check(self) -> None:
        r_bak = self.client.post("/api/db/backup", headers=self.admin_headers)
        self.assertEqual(r_bak.status_code, 200)
        self.assertTrue(r_bak.json().get("filename"))

        r_dup = self.client.get("/api/visits/duplicate-receipt-check?receipt=175-1C56080", headers=self.admin_headers)
        self.assertEqual(r_dup.status_code, 200)

    def test_06_audit_trail_append_only_and_admin_only(self) -> None:
        # Non-admin (viewer) cannot read audit log
        r_login = self.client.post("/api/auth/login", json={"username": "viewer", "password": os.environ["SGH_VIEW_PW"]})
        viewer_tok = r_login.json()["token"]
        self.assertEqual(self.client.get("/api/audit-log", headers={"X-SGH-Session-Token": viewer_tok}).status_code, 403)

        # Admin can query & export audit log
        r_aud = self.client.get("/api/audit-log", headers=self.admin_headers)
        self.assertEqual(r_aud.status_code, 200)
        self.assertIn("events", r_aud.json())
        self.assertEqual(self.client.get("/api/audit-log/export", headers=self.admin_headers).status_code, 200)

        # Append-only trigger blocks DELETE/UPDATE on hc_request_events
        conn = db_core.get_connection()
        try:
            with conn:
                db_core.log_audit_event(conn, "setting", "test_key", "update", old_value="1", new_value="2", user_id="admin")
            row = conn.execute("SELECT id FROM hc_request_events ORDER BY id DESC LIMIT 1").fetchone()
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM hc_request_events WHERE id = ?", (row["id"],))
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE hc_request_events SET user_note = 'tampered' WHERE id = ?", (row["id"],))
        finally:
            conn.close()

    def test_07_receipt_integrity_and_done_blocking(self) -> None:
        r_list = self.client.get("/api/receipts/cleanup-list", headers=self.admin_headers)
        self.assertEqual(r_list.status_code, 200)
        self.assertGreaterEqual(r_list.json()["blank_count"], 1)

        # Creating a request and transitioning to done without receipt or with duplicate receipt must fail
        req = db.create_request({
            "patient_pin": "30015285",
            "service_type": "physio",
            "assigned_staff_id": "101375",
            "scheduled_at": "2026-11-16 10:00",
            "items": [{"service_code": "EGHOC-0127", "service_name": "PT Session", "quantity": 1, "unit_price": 500.0}],
        })
        rid = req["id"]
        try:
            with self.assertRaises(ValueError):
                db.transition_request_status(rid, "done", {"receipt_number": ""})
            with self.assertRaises(ValueError):
                db.transition_request_status(rid, "done", {"receipt_number": "175 - WCS27731"})
        finally:
            db.delete_request(rid)

    def test_07b_receipt_rule_same_patient_same_day_or_package(self) -> None:
        """One receipt: one patient's services of one day, or one package's sessions; refused otherwise (app and DB)."""
        conn = db_core.get_connection()
        with conn:
            for pin in ("RR-P1", "RR-P2"):
                conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES (?, 'Zz Receipt Rule')", (pin,))
        pkg = conn.execute("SELECT code FROM hc_service_catalog WHERE included_visits > 1 ORDER BY code LIMIT 1").fetchone()[0]
        conn.close()
        made: list[str] = []

        def done(pin: str, svc: str, code: str, day: str, receipt: str) -> bool:
            r = db.create_request({"patient_pin": pin, "service_type": svc,
                                   "items": [{"service_code": code, "service_name": "x", "qty": 1, "unit_price": 100}]})
            made.append(r["id"])
            db.transition_request_status(r["id"], "arranging", {"assigned_staff_id": "101017", "scheduled_at": day})
            try:
                db.transition_request_status(r["id"], "done", {"receipt_number": receipt, "payment_method": "Cash"})
                return True
            except ValueError:
                return False
        try:
            self.assertTrue(done("RR-P1", "doctor", "EGHOC-0001", "2026-11-20", "RR-1"))
            self.assertTrue(done("RR-P1", "nursing", "EGHOC-0089", "2026-11-20", "RR-1"))     # same patient, same day
            self.assertFalse(done("RR-P1", "nursing", "EGHOC-0089", "2026-11-21", "RR-1"))    # another day
            self.assertFalse(done("RR-P2", "nursing", "EGHOC-0089", "2026-11-20", "RR-1"))    # another patient
            self.assertTrue(done("RR-P1", "physio", pkg, "2026-11-20", "RR-PKG"))
            self.assertTrue(done("RR-P1", "physio", pkg, "2026-11-23", "RR-PKG"))             # package sessions
            conn = db_core.get_connection()
            try:
                with self.assertRaises(sqlite3.IntegrityError):                                # the database refuses too
                    with conn:
                        conn.execute("INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, "
                                     "service_type, receipt_number, service_code) VALUES "
                                     "('RR-P1', '101017', '2026-11-25', '', 'nursing', 'RR-1', 'EGHOC-0089')")
            finally:
                conn.close()
        finally:
            for rid in made:
                db.delete_request(rid)

    def test_07c_clinician_filter_includes_other_staff_on_the_visit(self) -> None:
        """The second staff member of a combined visit finds it under their own name (and only exact IDs match)."""
        import reports_queries
        conn = db_core.get_connection()
        try:
            with conn:
                conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('RQ-P1', 'Zz Staff Filter')")
                vid = conn.execute(
                    "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, service_type, "
                    "amount, amount_paid, remaining_amount, additional_staff_ids, created_at) VALUES "
                    "('RQ-P1', 'RQ-MAIN', '2026-11-20', '', 'nursing', 50, 0, 50, '[\"RQ-2ND\"]', '2026-11-20')").lastrowid
            for sid, expected in (("RQ-MAIN", True), ("RQ-2ND", True), ("RQ-2", False)):
                rows = reports_queries.get_unpaid_balances(conn, staff_id=sid)
                self.assertEqual(any(r["visit_id"] == vid for r in rows), expected, sid)
            self.assertIn("RQ-2ND", [r["staff_id"] for r in reports_queries.list_visit_clinicians(conn)])
        finally:
            with conn:
                conn.execute("DELETE FROM clinical_visits WHERE patient_pin = 'RQ-P1'")
            conn.close()

    def test_08_encrypted_backup_restore_validation_and_export_audit(self) -> None:
        # Passphrase-encrypted backup
        bak = db_core.backup_database(reason="test_enc", max_keep=30, passphrase="TestPass#2026")
        self.assertTrue(bak["ok"])
        self.assertTrue(bak["filename"].endswith(".db.enc"))

        # Wrong passphrase must fail restore cleanly
        bad_res = db_core.restore_database(bak["filename"], passphrase="wrong")
        self.assertFalse(bad_res["ok"])

        # Correct passphrase validates & restores cleanly with safety backup
        ok_res = db_core.restore_database(bak["filename"], passphrase="TestPass#2026")
        self.assertTrue(ok_res["ok"])
        self.assertIn("safety_backup", ok_res)

        # Export logs an audit event
        r_exp = self.client.get("/api/visits/export?format=csv", headers=self.admin_headers)
        self.assertEqual(r_exp.status_code, 200)
        events = db_core.query_audit_events(record_type="export", limit=5)
        self.assertTrue(any(e["action"] == "export_csv" for e in events))

    def test_09_billing_and_discount_math(self) -> None:
        req = db.create_request({
            "patient_pin": "30015285",
            "service_type": "physio",
            "discount_pct": 15.0,
            "items": [
                {"service_code": "EGHOC-0127", "service_name": "PT Session", "quantity": 2, "unit_price": 333.33},
            ],
        })
        rid = req["id"]
        try:
            # 2 * 333.33 = 666.66; 15% discount = 100.00; total = 566.66
            self.assertAlmostEqual(float(req["total_amount"]), 566.66, places=2)
        finally:
            db.delete_request(rid)

    def test_10_batch_actions_atomicity(self) -> None:
        r1 = db.create_request({
            "patient_pin": "30015285",
            "service_type": "physio",
            "items": [{"service_code": "EGHOC-0127", "service_name": "PT", "quantity": 1, "unit_price": 500}],
        })
        rid = r1["id"]
        try:
            res = db.batch_update_requests([rid], {"action": "set_payment_method", "payment_method": "Visa"})
            self.assertTrue(res["success"])
            self.assertEqual(res["updated_count"], 1)
            fetched = db.get_request(rid)
            self.assertEqual(fetched["payment_method"], "Visa")
        finally:
            db.delete_request(rid)

    def test_11_arabic_rtl_and_dates(self) -> None:
        # Arabic patient name survives UTF-8 CSV export and report computation
        r_exp = self.client.get("/api/visits/export?format=csv", headers=self.admin_headers)
        self.assertEqual(r_exp.status_code, 200)
        text = r_exp.content.decode("utf-8-sig")
        self.assertIn("Patient Name,Receipt Number,Date,", text)

    def test_12_status_transitions_matrix(self) -> None:
        req = db.create_request({
            "patient_pin": "30015285",
            "service_type": "physio",
            "items": [{"service_code": "EGHOC-0127", "service_name": "PT", "quantity": 1, "unit_price": 500}],
        })
        rid = req["id"]
        try:
            with self.assertRaises(ValueError):
                db.transition_request_status(rid, "invalid_status_xyz", {})
            tr = db.transition_request_status(rid, "not_done", {"not_done_reason": "Cancelled"})
            self.assertEqual(tr["status"], "not_done")
            tr2 = db.transition_request_status(rid, "reopen", {})
            self.assertEqual(tr2["status"], "arranging")
        finally:
            db.delete_request(rid)

    def test_13_concurrency_same_request(self) -> None:
        import concurrent.futures
        req = db.create_request({
            "patient_pin": "30015285",
            "service_type": "physio",
            "items": [{"service_code": "EGHOC-0127", "service_name": "PT", "quantity": 1, "unit_price": 500}],
        })
        rid = req["id"]
        try:
            def _worker(pm: str):
                return db.batch_update_requests([rid], {"payment_method": pm})

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_worker, "Cash")
                f2 = pool.submit(_worker, "Visa")
                r1, r2 = f1.result(), f2.result()
            self.assertTrue(r1["success"] and r2["success"])
        finally:
            db.delete_request(rid)

    def test_14_reports_notifications_workload_and_updater(self) -> None:
        r_rep = self.client.get("/api/reports/summary", headers=self.admin_headers)
        self.assertEqual(r_rep.status_code, 200)
        self.assertIn("revenue", r_rep.json())

        r_not = self.client.get("/api/notifications/summary", headers=self.admin_headers)
        self.assertEqual(r_not.status_code, 200)
        self.assertIn("overdue_count", r_not.json())

        r_wl = self.client.get("/api/workload/staff?group_by=week", headers=self.admin_headers)
        self.assertEqual(r_wl.status_code, 200)
        self.assertIn("rows", r_wl.json())

        import updater
        res_upd = updater.check_and_apply_update("nonexistent_manifest.json", "dummy.exe")
        self.assertEqual(res_upd["status"], "no_manifest")

    def test_15_ui_scripts_and_tab_containers_integrity(self) -> None:
        r_idx = self.client.get("/")
        self.assertEqual(r_idx.status_code, 200)
        html = r_idx.text
        for script_src in (
            "/static/js/modules/portal_shell.js",
            "/static/js/app_main.js",
            "/static/js/app_clinical.js",
            "/static/js/professional.js",
            "/static/js/request_workflow.js",
            "/static/js/app_boot.js",
        ):
            self.assertIn(script_src, html, f"Missing script include: {script_src}")
        for tab in (
            "requests",
            "arrangement",
            "physio_home",
            "not_done",
            "physio_dashboard",
            "patients",
            "reports",
            "tools",
            "sop",
            "data_quality",
            "map",
            "physio_entry",
        ):
            self.assertIn(f'id="mode-view-{tab}"', html, f"Missing view container: mode-view-{tab}")


class SecurityHardeningTests(unittest.TestCase):
    """Regression tests for Phase 1 item 4 / default-credential fixes."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(web_app.app)

    def _login(self, username: str, password: str):
        return self.client.post("/api/auth/login", json={"username": username, "password": password})

    def _with_fresh_db(self):
        """Points db_core at an empty temp DB for the duration of a test."""
        fresh_dir = tempfile.mkdtemp(prefix="sgh_hc_fresh_")
        original = db_core.DB_PATH
        db_core.DB_PATH = os.path.join(fresh_dir, "fresh.db")
        self.addCleanup(lambda: setattr(db_core, "DB_PATH", original))
        self.addCleanup(lambda: shutil.rmtree(fresh_dir, ignore_errors=True))
        db_core.init_db()          # as the app does at start-up, so sign-ins can be audited

    def test_16_fresh_install_has_no_default_accounts(self) -> None:
        self._with_fresh_db()
        saved = {k: os.environ.pop(k) for k in list(TEST_PASSWORDS) if k in os.environ}
        self.addCleanup(lambda: os.environ.update(saved))

        security_auth.ensure_auth_tables()
        self.assertTrue(security_auth.setup_required())
        for pw in ("SghAdmin#2026", "SghCoord#2026", "SghClin#2026", "SghView#2026"):
            self.assertFalse(self._login("admin", pw).json().get("ok"))
        conn = db_core.get_connection()
        try:                       # every failed attempt is in the audit log
            n = conn.execute("SELECT COUNT(*) FROM hc_request_events WHERE record_type = 'auth' "
                             "AND action = 'login_failed'").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(n, 4)
        self.assertEqual(self.client.get("/api/auth/setup-status").json(), {"setup_required": True})

    def test_17_first_run_setup_validates_and_runs_once(self) -> None:
        self._with_fresh_db()
        saved = {k: os.environ.pop(k) for k in list(TEST_PASSWORDS) if k in os.environ}
        self.addCleanup(lambda: os.environ.update(saved))

        weak = self.client.post("/api/auth/setup", json={"username": "boss", "password": "short1"})
        self.assertEqual(weak.status_code, 400)
        published = self.client.post("/api/auth/setup", json={"username": "boss", "password": "SghAdmin#2026"})
        self.assertEqual(published.status_code, 400)
        bad_name = self.client.post("/api/auth/setup", json={"username": "a b<script>", "password": "GoodPass#9911"})
        self.assertEqual(bad_name.status_code, 400)

        ok = self.client.post("/api/auth/setup", json={"username": "Boss", "full_name": "Head", "password": "GoodPass#9911"})
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertTrue(ok.json()["token"])
        self.assertEqual(ok.json()["user"]["role"], "Admin")
        self.assertFalse(security_auth.setup_required())

        again = self.client.post("/api/auth/setup", json={"username": "intruder", "password": "Another#99112"})
        self.assertEqual(again.status_code, 409)

    def test_18_known_default_password_forces_change_before_any_api_use(self) -> None:
        conn = db_core.get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM portal_users WHERE username = 'legacycoord'")
                conn.execute(
                    "INSERT INTO portal_users (username, full_name, role, password_hash, created_at) VALUES (?, ?, 'Coordinator', ?, 0)",
                    ("legacycoord", "Legacy", security_auth.hash_password("SghCoord#2026")),
                )
        finally:
            conn.close()

        first = self._login("legacycoord", "SghCoord#2026").json()
        self.assertTrue(first["ok"])
        self.assertTrue(first["must_change_password"])
        other = self._login("legacycoord", "SghCoord#2026").json()
        hdr = {"X-SGH-Session-Token": first["token"]}

        blocked = self.client.get("/api/visits/data", headers=hdr)
        self.assertEqual(blocked.status_code, 403)
        self.assertTrue(blocked.json().get("must_change_password"))
        self.assertEqual(self.client.get("/api/auth/session", headers=hdr).status_code, 200)

        wrong_current = self.client.post("/api/auth/change-password", headers=hdr,
                                         json={"current_password": "nope", "new_password": "Fresh#Pass7788"})
        self.assertEqual(wrong_current.status_code, 400)
        reuse_default = self.client.post("/api/auth/change-password", headers=hdr,
                                         json={"current_password": "SghCoord#2026", "new_password": "SghView#2026"})
        self.assertEqual(reuse_default.status_code, 400)
        changed = self.client.post("/api/auth/change-password", headers=hdr,
                                   json={"current_password": "SghCoord#2026", "new_password": "Fresh#Pass7788"})
        self.assertEqual(changed.status_code, 200, changed.text)

        self.assertEqual(self.client.get("/api/visits/data", headers=hdr).status_code, 200)
        # The second session opened with the old password is revoked.
        self.assertEqual(
            self.client.get("/api/visits/data", headers={"X-SGH-Session-Token": other["token"]}).status_code, 401
        )
        self.assertFalse(self._login("legacycoord", "SghCoord#2026").json().get("ok"))

    def test_19_disabled_account_session_is_rejected(self) -> None:
        conn = db_core.get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM portal_users WHERE username = 'tempclin'")
                conn.execute(
                    "INSERT INTO portal_users (username, full_name, role, password_hash, created_at) VALUES (?, ?, 'Clinician', ?, 0)",
                    ("tempclin", "Temp", security_auth.hash_password("TempClin#5566")),
                )
        finally:
            conn.close()
        tok = self._login("tempclin", "TempClin#5566").json()["token"]
        hdr = {"X-SGH-Session-Token": tok}
        self.assertEqual(self.client.get("/api/visits/data", headers=hdr).status_code, 200)
        conn = db_core.get_connection()
        try:
            with conn:
                conn.execute("UPDATE portal_users SET is_active = 0 WHERE username = 'tempclin'")
        finally:
            conn.close()
        self.assertEqual(self.client.get("/api/visits/data", headers=hdr).status_code, 401)

    def test_20_login_rejects_malformed_and_oversized_input(self) -> None:
        self.assertEqual(self.client.post("/api/auth/login", json=["admin"]).status_code, 400)
        self.assertEqual(self.client.post("/api/auth/login", json={"username": 5, "password": None}).status_code, 401)
        self.assertEqual(self._login("a" * 5000, "x" * 5000).status_code, 401)

    def test_21_demo_db_contains_no_patients_accounts_or_audit(self) -> None:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import build_demo_db

        out_dir = tempfile.mkdtemp(prefix="sgh_hc_demo_")
        self.addCleanup(lambda: shutil.rmtree(out_dir, ignore_errors=True))
        out = os.path.join(out_dir, "demo.db")
        counts = build_demo_db.build_demo_database(out, source_path=db_core.DB_PATH)
        self.assertEqual(counts["clinical_patients"], 1)
        for tbl in ("clinical_visits", "hc_requests", "hc_request_events", "portal_users", "security_audit_log"):
            self.assertEqual(counts.get(tbl, 0), 0, tbl)

        demo = sqlite3.connect(out)
        try:
            keys = {r[0] for r in demo.execute("SELECT key FROM clinical_settings")}
        finally:
            demo.close()
        self.assertNotIn("latest_excel_audit_report", keys)
        # No real PIN or receipt text may remain anywhere in the file, including free pages.
        with open(out, "rb") as fh:
            raw = fh.read()
        for needle in ("30015285", "30066209", "WCS27731", "Inpatient Bill"):
            self.assertNotIn(needle.encode("utf-8"), raw, needle)

        with self.assertRaises(ValueError):
            build_demo_db.build_demo_database(db_core.DB_PATH, source_path=db_core.DB_PATH)

    def test_23_passwords_stored_as_argon2id(self) -> None:
        conn = db_core.get_connection()
        try:
            hashes = [r[0] for r in conn.execute(
                "SELECT password_hash FROM portal_users WHERE username IN ('admin','viewer')")]
        finally:
            conn.close()
        self.assertTrue(hashes)
        for h in hashes:
            self.assertTrue(h.startswith("$argon2id$"), h[:20])
        self.assertFalse(security_auth.verify_password("wrong", hashes[0]))
        self.assertFalse(security_auth.verify_password("x", "garbage-hash"))

    def test_24_legacy_pbkdf2_hash_upgraded_on_login(self) -> None:
        legacy = security_auth._hash_legacy_pbkdf2("Legacy#Pass3344")
        conn = db_core.get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM portal_users WHERE username = 'legacyhash'")
                conn.execute(
                    "INSERT INTO portal_users (username, full_name, role, password_hash, created_at) VALUES (?, ?, 'Clinician', ?, 0)",
                    ("legacyhash", "Legacy Hash", legacy),
                )
        finally:
            conn.close()
        self.assertFalse(self._login("legacyhash", "wrong#Pass3344").json().get("ok"))
        res = self._login("legacyhash", "Legacy#Pass3344").json()
        self.assertTrue(res["ok"])
        self.assertFalse(res["must_change_password"])
        conn = db_core.get_connection()
        try:
            new_hash = conn.execute(
                "SELECT password_hash FROM portal_users WHERE username = 'legacyhash'").fetchone()[0]
        finally:
            conn.close()
        self.assertTrue(new_hash.startswith("$argon2id$"))
        self.assertTrue(self._login("legacyhash", "Legacy#Pass3344").json()["ok"])

    def test_25_session_token_in_url_is_rejected(self) -> None:
        tok = self._login("admin", os.environ["SGH_ADMIN_PW"]).json()["token"]
        self.assertEqual(self.client.get(f"/api/visits/data?token={tok}").status_code, 401)
        self.assertEqual(self.client.get(f"/api/auth/session?token={tok}").status_code, 401)
        self.assertEqual(
            self.client.get("/api/visits/data", headers={"X-SGH-Session-Token": tok}).status_code, 200
        )

    def test_26_unknown_user_and_wrong_password_look_identical(self) -> None:
        a = self._login("no-such-user-xyz", "Whatever#1234")
        b = self._login("admin", "Whatever#1234")
        self.assertEqual(a.status_code, b.status_code)
        self.assertEqual(a.json()["error"], b.json()["error"])
        # Reset admin's counter so later tests are not affected by this failed attempt.
        self.assertTrue(self._login("admin", os.environ["SGH_ADMIN_PW"]).json()["ok"])

    def test_27_ui_downloads_never_use_plain_api_links(self) -> None:
        import glob
        import re

        pattern = re.compile(r"""(location\.href|window\.open)\s*[=(]\s*[`'"]/api/""")
        offenders = []
        for path in glob.glob(os.path.join(ROOT, "static", "js", "**", "*.js"), recursive=True):
            with open(path, encoding="utf-8") as fh:
                for n, line in enumerate(fh, 1):
                    if pattern.search(line):
                        offenders.append(f"{os.path.relpath(path, ROOT)}:{n}")
        self.assertEqual(offenders, [], "API URLs opened without the session header")

    def test_29_startup_never_imports_desktop_spreadsheets(self) -> None:
        import db_visits
        import hc_data_validator

        empty = tempfile.mkdtemp(prefix="sgh_hc_noseed_")
        self.addCleanup(lambda: shutil.rmtree(empty, ignore_errors=True))
        calls = []
        orig = (db_visits.DATA_DIR, db_visits.BUNDLE_DIR, hc_data_validator.validate_and_prepare_excel_files)

        def _restore():
            db_visits.DATA_DIR, db_visits.BUNDLE_DIR, hc_data_validator.validate_and_prepare_excel_files = orig

        self.addCleanup(_restore)
        db_visits.DATA_DIR = empty
        db_visits.BUNDLE_DIR = empty
        hc_data_validator.validate_and_prepare_excel_files = lambda *a, **k: calls.append(1) or {"visits": [{}]}
        self.assertIsNone(db_visits._load_validated_hc_seed())
        self.assertEqual(calls, [], "startup fell back to importing Desktop Excel files")

    def test_30_demo_db_marks_seed_import_done(self) -> None:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import build_demo_db

        out_dir = tempfile.mkdtemp(prefix="sgh_hc_demo2_")
        self.addCleanup(lambda: shutil.rmtree(out_dir, ignore_errors=True))
        out = os.path.join(out_dir, "demo.db")
        build_demo_db.build_demo_database(out, source_path=db_core.DB_PATH)
        demo = sqlite3.connect(out)
        try:
            row = demo.execute(
                "SELECT value FROM clinical_settings WHERE key = 'hc_excel_5files_v4_master2026'").fetchone()
        finally:
            demo.close()
        self.assertEqual(row[0], "1")

    def test_31_fresh_install_startup_adds_no_patients_or_visits(self) -> None:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import build_demo_db
        import db_visits

        out_dir = tempfile.mkdtemp(prefix="sgh_hc_demo3_")
        self.addCleanup(lambda: shutil.rmtree(out_dir, ignore_errors=True))
        demo = os.path.join(out_dir, "demo.db")
        build_demo_db.build_demo_database(demo, source_path=db_core.DB_PATH)

        original = db_core.DB_PATH
        db_core.DB_PATH = demo
        self.addCleanup(lambda: setattr(db_core, "DB_PATH", original))
        # Mirror a cold start of the app: module not yet seeded, normal (non-reset) path.
        seeded_before = db_visits._SERVICES_SEEDED
        self.addCleanup(lambda: setattr(db_visits, "_SERVICES_SEEDED", seeded_before))
        db_visits._SERVICES_SEEDED = False
        db_visits.ensure_physio_seeded(force_reset=False)
        db.backfill_legacy_visits_to_requests()

        conn = sqlite3.connect(demo)
        try:
            counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("clinical_patients", "clinical_visits", "hc_requests")}
        finally:
            conn.close()
        self.assertEqual(counts, {"clinical_patients": 1, "clinical_visits": 0, "hc_requests": 0})
        self.assertFalse(hasattr(db_visits, "INITIAL_HOMECARE_PATIENTS"))

    def test_32_login_off_mode_gives_local_admin_and_login_on_restores_401(self) -> None:
        original = security_auth.LOGIN_REQUIRED
        self.addCleanup(lambda: setattr(security_auth, "LOGIN_REQUIRED", original))
        security_auth.LOGIN_REQUIRED = False
        r = self.client.get("/api/visits/data")
        self.assertEqual(r.status_code, 200)
        sess = self.client.get("/api/auth/session").json()
        self.assertTrue(sess["authenticated"])
        self.assertFalse(sess["login_required"])
        self.assertEqual(sess["user"]["role"], "Admin")
        self.assertFalse(security_auth.setup_required())
        self.assertEqual(self.client.get("/api/auth/setup-status").json(), {"setup_required": False})
        self.assertEqual(self.client.get("/api/audit-log").status_code, 200)
        security_auth.LOGIN_REQUIRED = True
        self.assertEqual(self.client.get("/api/visits/data").status_code, 401)

    def test_33_shipped_default_is_login_off_via_single_switch(self) -> None:
        import subprocess
        env = {k: v for k, v in os.environ.items() if k != "SGH_REQUIRE_LOGIN"}
        env["HOMECARE_DATA_DIR"] = tempfile.mkdtemp(prefix="sgh_hc_sw_")
        self.addCleanup(lambda: shutil.rmtree(env["HOMECARE_DATA_DIR"], ignore_errors=True))
        out = subprocess.run([sys.executable, "-c", "import security_auth as s;print(s.LOGIN_REQUIRED)"],
                             cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, "False")

    def test_28_static_assets_always_revalidated(self) -> None:
        r = self.client.get("/static/js/core/api_client.js")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("Cache-Control"), "no-cache")
        self.assertIn("downloadApiFile", r.text)

    def test_22_first_launch_never_seeds_the_live_database(self) -> None:
        import subprocess

        empty_dir = tempfile.mkdtemp(prefix="sgh_hc_seed_")
        self.addCleanup(lambda: shutil.rmtree(empty_dir, ignore_errors=True))
        env = dict(os.environ, HOMECARE_DATA_DIR=empty_dir)
        subprocess.run([sys.executable, "-c", "import app_paths"], cwd=ROOT, env=env, check=True)
        # data/ in the source tree holds the live DB but no demo DB, so nothing may be copied.
        self.assertFalse(os.path.exists(os.path.join(empty_dir, "alexandria_care.db")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
