"""Headless tests for the native Qt UI (offscreen platform, isolated temp data)."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SGH_NO_MAP_TILES", "1")          # the route map never calls the tile server in tests
_TMP = tempfile.mkdtemp(prefix="sgh_hc_native_")
os.environ["HOMECARE_DATA_DIR"] = _TMP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import db  # noqa: E402
import security_auth  # noqa: E402
from native_ui import data, theme  # noqa: E402
from native_ui.main_window import MainWindow  # noqa: E402

_APP = QApplication.instance() or QApplication([])
_APP.setStyleSheet(theme.QSS)


class _Quiet:
    """Replaces modal message boxes so tests never block, and records what was shown."""

    def __init__(self):
        self.shown: list[str] = []

    def __enter__(self):
        self._orig = (QMessageBox.warning, QMessageBox.information)
        QMessageBox.warning = staticmethod(lambda p, t, m, *a, **k: self.shown.append(f"{t}: {m}") or 0)
        QMessageBox.information = staticmethod(lambda p, t, m, *a, **k: self.shown.append(f"{t}: {m}") or 0)
        return self

    def __exit__(self, *exc):
        QMessageBox.warning, QMessageBox.information = self._orig


class NativeUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        security_auth.CURRENT_ACTOR.set("local-admin")
        security_auth.CURRENT_ROLE.set("Admin")
        from native_ui import privacy as _privacy
        _privacy.save(confirm_export=False, cover_minutes=0, harden_folder=False)   # no modal prompts / covers in tests
        cls.state = os.path.join(_TMP, "native_state.json")
        cls.win = MainWindow(state_path=cls.state)
        cls.win.show()
        cls.pin = "NATIVE-T1"
        db.add_physio_patient(cls.pin, "Native Test Patient", 10, "physio", "0100000000", "Test", "مريض اختبار")

        import datetime
        import db_core
        for pin in ("FIX-A", "FIX-B"):
            db.add_physio_patient(pin, "Fixture " + pin, 5)

        # Use a synthetic roster even when no local staff file has been imported.
        conn = db.get_connection()
        try:
            with conn:
                conn.executemany("INSERT OR IGNORE INTO hc_staff_master (id, name, service_type) VALUES (?, ?, 'nursing')",
                                 [("101017", "Test Primary"), ("101038", "Test Assistant")])
                # Shared history for charts, receipt cleanup, search and clinician drill-down.
                today = datetime.date.today()
                for pin, days, receipt in (("FIX-A", 90, "FIX-10001"), ("FIX-B", 0, "")):
                    day = (today - datetime.timedelta(days=days)).isoformat()
                    visit = conn.execute(
                        "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, created_at, "
                        "service_type, service_code, service_name, amount, amount_paid, remaining_amount, receipt_number) "
                        "VALUES (?, '101017', ?, '', 0, 'nursing', 'EGHOC-0089', 'Short', 100, 100, 0, ?)",
                        (pin, day, receipt))
                    db_core.sync_visit_to_request(conn, visit.lastrowid)
        finally:
            conn.close()
        req = db.create_request({"patient_pin": "FIX-A", "service_type": "nursing"})
        db.transition_request_status(req["id"], "arranging", {"assigned_staff_id": "101038"})

    def _screen(self, key: str):
        return next(s for k, _l, s in self.win.screens if k == key)

    def test_01_every_screen_loads_without_error(self) -> None:
        for i, (key, label, _screen) in enumerate(self.win.screens):
            self.win.show_screen(i)
            self.assertTrue(self.win.nav[key].isChecked(), label)
        self.assertEqual([k for k, _l, _s in self.win.screens],
                         ["dashboard", "requests", "arrangement", "completed", "notdone", "patients", "reports", "tools"])

    def test_02_request_lifecycle_through_the_ui(self) -> None:
        req_screen = self._screen("requests")
        arr_screen = self._screen("arrangement")
        with _Quiet() as q:
            # Saving without a patient or services is refused with a message, not a crash.
            req_screen._submit(to_arrangement=False)
            self.assertTrue(any("Patient required" in m for m in q.shown))

            req_screen._reload_patients()
            idx = req_screen.patient.findData(self.pin)
            self.assertGreaterEqual(idx, 0)
            req_screen.patient.setCurrentIndex(idx)
            req_screen.tariff.item(0, 0).setCheckState(Qt.Checked)
            req_screen.tariff.cellWidget(0, 4).setValue(2)
            req_screen.discount.setValue(10)
            req_screen._submit(to_arrangement=False)
            self.assertTrue(any("Discount reason" in m for m in q.shown))
            req_screen.discount_reason.setText("Staff family")
            req_screen._submit(to_arrangement=True)

        rows = [r for r in data.requests("arranging") if r["patient_pin"] == self.pin]
        self.assertEqual(len(rows), 1)
        r = rows[0]
        price = float(req_screen._tariff[0]["cash_26"])
        self.assertAlmostEqual(float(r["total_amount"]), round(2 * price * 0.9, 2), places=2)

        # Done without clinician/receipt must be blocked by the shared business rule.
        arr_screen.refresh()
        arr_screen.search.setText(self.pin)
        self.assertEqual(len(arr_screen.table.rows), 1)
        arr_screen.table.table.selectAll()
        with _Quiet() as q:
            arr_screen._done()
            self.assertTrue(any("mandatory" in m.lower() for m in q.shown), q.shown)
        self.assertEqual(db.get_request(r["id"])["status"], "arranging")

        # Fill the required fields in bulk, then complete.
        staff = data.staff()[0]
        arr_screen._bulk({"assigned_staff_id": staff["id"], "scheduled_at": "2026-11-17",
                          "receipt_number": "NATIVE-RCPT-1"}, [r])
        arr_screen.refresh()
        arr_screen.table.table.selectAll()
        with _Quiet():
            arr_screen._done()
        self.assertEqual(db.get_request(r["id"])["status"], "done")

        completed = self._screen("completed")
        completed.search.setText(self.pin)
        completed.refresh()
        self.assertEqual(len(completed.table.rows), 1)
        db.delete_request(r["id"])

    def test_03_patients_screen_lists_and_filters_arabic(self) -> None:
        pat = self._screen("patients")
        pat.refresh()
        pat.search.setText("اختبار")
        self.assertEqual([p["pin"] for p in pat.table.rows], [self.pin])
        pat.search.setText("")

    def test_03b_dashboard_numbers_match_shared_queries_and_click_through(self) -> None:
        import reports_queries
        dash = self._screen("dashboard")
        dash.period.setCurrentIndex(dash.period.findData("all"))
        dash.refresh()
        conn = db.get_connection()
        try:
            pending = conn.execute("SELECT COUNT(*) FROM hc_requests WHERE status='new'").fetchone()[0]
            arranging = conn.execute("SELECT COUNT(*) FROM hc_requests WHERE status='arranging'").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(dash.k_pending.value_label.text(), str(pending))
        self.assertEqual(dash.k_arr.value_label.text(), str(arranging))
        overdue = reports_queries.get_overdue_visits()
        self.assertEqual(dash.k_overdue.value_label.text(), str(len(overdue)))
        self.assertTrue(dash.tabs.tabText(0).startswith(f"Overdue ({len(overdue)})"))
        unpaid = sum(float(u["remaining_amount"] or 0) for u in reports_queries.get_unpaid_balances())
        self.assertEqual(dash.k_unpaid.value_label.text(), data.money(unpaid))
        # Click-through pre-fills the target screen's search and shows it.
        self.win.open_screen("patients", self.pin)
        self.assertEqual(self.win.stack.currentWidget(), self._screen("patients"))
        self.assertEqual([p["pin"] for p in self._screen("patients").table.rows], [self.pin])
        self._screen("patients").search.setText("")

    def _seed_nursing_visit(self):
        import datetime
        # A fresh checkout has no visit history. Keep the fixture in the reporting period.
        today = datetime.date.today().isoformat()
        conn = db.get_connection()
        try:
            with conn:
                visit_id = conn.execute(
                    "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, "
                    "created_at, service_type, amount, amount_paid, remaining_amount) "
                    "VALUES (?, '101017', ?, ?, 0, 'nursing', 100, 75, 25)",
                    (self.pin, today, today),
                ).lastrowid
        finally:
            conn.close()

        def remove_visit():
            connection = db.get_connection()
            try:
                with connection:
                    connection.execute("DELETE FROM clinical_visits WHERE id = ?", (visit_id,))
            finally:
                connection.close()

        self.addCleanup(remove_visit)

    def test_03c_reports_build_export_and_match_shared_queries(self) -> None:
        import datetime
        import reports_queries
        from native_ui import reporting
        from openpyxl import load_workbook

        self._seed_nursing_visit()
        # Revenue numbers equal the shared query; totals row equals the sum of the rows.
        first = datetime.date.today().replace(day=1).isoformat()
        rev = reporting.revenue(first, datetime.date.today().isoformat())
        shared = reports_queries.get_revenue_summary(date_from=first, date_to=datetime.date.today().isoformat())
        titles = [sec.heading for sec in rev.sections]
        for needed in ("Summary", "By service", "By payment method", "By clinician (top 15)",
                       "Top patients by billed amount"):
            self.assertIn(needed, titles)
        self.assertTrue(any(t.startswith("By ") and t in ("By day", "By week", "By month") for t in titles))
        summ = next(sec for sec in rev.sections if sec.heading == "Summary")
        if summ.rows:
            row = summ.rows[0]
            self.assertEqual(row["visits"], shared["totals"]["total_visits"])
            self.assertAlmostEqual(row["billed"], float(shared["totals"]["total_amount"]), places=2)
            self.assertAlmostEqual(row["avg"], round(row["billed"] / row["visits"], 2), places=2)
            clin = next(sec for sec in rev.sections if sec.heading.startswith("By clinician"))
            self.assertLessEqual(sum(r["visits"] for r in clin.rows), row["visits"])
            top = next(sec for sec in rev.sections if sec.heading.startswith("Top patients"))
            self.assertLessEqual(len(top.rows), 10)
            self.assertEqual(top.rows, sorted(top.rows, key=lambda r: -r["billed"]))
        self.assertTrue(rev.chart is not None)
        # a service filter narrows every section to that service
        nursing = reporting.revenue(first, datetime.date.today().isoformat(), "nursing")
        self.assertEqual({r["service"] for r in next(sec for sec in nursing.sections if sec.heading == "By service").rows} - {"Nursing Services"}, set())
        svc = next(sec for sec in rev.sections if sec.heading == "By service")
        self.assertEqual(svc.totals["visits"], shared["totals"]["total_visits"] or 0)
        self.assertAlmostEqual(sum(float(r["billed"] or 0) for r in svc.rows), float(shared["totals"]["total_amount"] or 0), places=2)

        # Statement for a patient with visits: PDF + Excel are written, names stay out of the file name.
        conn = db.get_connection()
        try:
            pin = conn.execute("SELECT patient_pin FROM clinical_visits GROUP BY patient_pin "
                               "ORDER BY COUNT(*) DESC LIMIT 1").fetchone()[0]
        finally:
            conn.close()
        stmt = reporting.patient_statement(pin)
        self.assertFalse(stmt.is_empty())
        out = tempfile.mkdtemp(prefix="sgh_hc_rep_")
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        pdf, xlsx = os.path.join(out, "s.pdf"), os.path.join(out, "s.xlsx")
        reporting.write_pdf(stmt, pdf)
        reporting.write_xlsx(stmt, xlsx)
        with open(pdf, "rb") as fh:
            self.assertEqual(fh.read(5), b"%PDF-")
        self.assertGreater(os.path.getsize(pdf), 2000)
        ws = load_workbook(xlsx).active
        flat = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
        self.assertIn("Patient statement", flat)
        visits_total = sum(float(r["amount"] or 0) for r in stmt.sections[0].rows)
        self.assertAlmostEqual(visits_total, float(stmt.sections[0].totals["amount"]), places=1)
        self.assertIn("sgh_logo", reporting.to_html(stmt))

        # The screen renders every tab without errors and disables export when there is nothing to export.
        scr = self._screen("reports")
        for i in range(scr.tabs.count()):
            scr.tabs.setCurrentIndex(i)
            scr.refresh()
        empty = scr.t_stmt
        scr.pat.setCurrentIndex(-1)
        scr.pat.setEditText("")
        empty.refresh()
        self.assertFalse(empty.pdf.isEnabled())

    def test_03d_dashboard_filters_period_service_clinician_and_trend(self) -> None:
        import datetime
        import reports_queries
        from native_ui.screens.dashboard import DEFAULT_PERIOD, period_range

        # period maths (a Wednesday)
        t = datetime.date(2026, 11, 18)
        self.assertEqual(period_range("today", t), ("2026-11-18", "2026-11-18"))
        self.assertEqual(period_range("week", t), ("2026-11-16", "2026-11-18"))
        self.assertEqual(period_range("month", t), ("2026-11-01", "2026-11-18"))
        self.assertEqual(period_range("30", t), ("2026-10-20", "2026-11-18"))
        self.assertEqual(period_range("90", t), ("2026-08-21", "2026-11-18"))
        self.assertEqual(period_range("year", t), ("2026-01-01", "2026-11-18"))
        self.assertEqual(period_range("all", t), ("", ""))
        self.assertEqual(period_range("custom", t, ("2026-10-31", "2026-10-01")), ("2026-10-01", "2026-10-31"))  # swapped

        self._seed_nursing_visit()
        dash = self._screen("dashboard")
        dash.invalidate_cache()
        dash.reset_filters()  # earlier tests may have left a filter set
        self.assertEqual(dash.period.currentData(), DEFAULT_PERIOD)

        def visits_sql(extra="", args=()):
            conn = db.get_connection()
            try:
                return conn.execute(f"SELECT COUNT(*), ROUND(COALESCE(SUM(amount),0),2) FROM clinical_visits WHERE 1=1{extra}",
                                    args).fetchone()
            finally:
                conn.close()

        # all time, no filters: equals the database and the shared queries
        dash.period.setCurrentIndex(dash.period.findData("all"))
        total_visits, total_amount = visits_sql()
        self.assertEqual(dash.k_done.value_label.text(), str(total_visits))
        self.assertEqual(dash.k_rev.value_label.text(), data.money(total_amount))
        self.assertEqual(dash.k_overdue.value_label.text(), str(len(reports_queries.get_overdue_visits())))
        trend_total = sum(p["visits"] for p in reports_queries.get_visit_trend()["points"])
        self.assertEqual(trend_total, total_visits)

        # service filter: period numbers, queue numbers and the breakdown all narrow to that service
        dash.service.setCurrentIndex(dash.service.findData("nursing"))
        nv, na = visits_sql(" AND service_type = ?", ("nursing",))
        self.assertEqual(dash.k_done.value_label.text(), str(nv))
        self.assertEqual(dash.k_rev.value_label.text(), data.money(na))
        self.assertEqual({r["service_type"] for r in dash.revenue.rows}, {"nursing"})
        self.assertEqual(dash.k_arr.value_label.text(), str(reports_queries.get_request_counts(service_type="nursing")["arranging"]))
        self.assertTrue(all(r["service_type"] == "nursing" for r in dash.overdue.rows))
        self.assertTrue(all(r["service_type"] == "nursing" for r in dash.unpaid.rows))
        self.assertIn("Nursing", dash.scope.text())

        # clinician filter on top of the service filter
        dash.service.setCurrentIndex(0)
        self.assertGreater(dash.clinician.count(), 1)
        dash.clinician.setCurrentIndex(1)
        dash._filters_changed()
        staff_id = dash.clinician_id()
        self.assertTrue(staff_id)
        cv, ca = visits_sql(" AND doctor_id = ?", (staff_id,))
        self.assertEqual(dash.k_done.value_label.text(), str(cv))
        self.assertEqual(dash.k_rev.value_label.text(), data.money(ca))
        self.assertEqual({r["staff_id"] for r in dash.by_clinician.rows}, {staff_id})
        self.assertEqual(sum(p[1] for p in dash.chart.points), cv)  # chart bars add up to the KPI

        # custom range
        dash.clinician.setCurrentIndex(0)
        dash.period.setCurrentIndex(dash.period.findData("custom"))
        self.assertFalse(dash.d_from.isHidden())
        from PySide6.QtCore import QDate
        dash.d_from.setDate(QDate(2026, 9, 1))
        dash.d_to.setDate(QDate(2026, 9, 30))
        dash.refresh()
        sv, sa = visits_sql(" AND visit_date >= ? AND visit_date <= ?", ("2026-09-01", "2026-09-30"))
        self.assertEqual(dash.k_done.value_label.text(), str(sv))
        self.assertEqual(dash.k_rev.value_label.text(), data.money(sa))
        self.assertEqual(dash.trend_title.text(), "Visits per day")  # 30-day span -> daily bars
        self.assertEqual(len(dash.chart.points), 30)               # empty days are kept so the axis is continuous
        self.assertIn("2026-09-01", dash.scope.text())
        dash.chart.grab()                                          # paints without error

        # bucket rules
        self.assertEqual(reports_queries.get_visit_trend(date_from="2026-09-01", date_to="2026-09-10")["bucket"], "day")
        wk = reports_queries.get_visit_trend(date_from="2026-08-01", date_to="2026-10-31")
        self.assertEqual(wk["bucket"], "week")
        self.assertTrue(all(datetime.date.fromisoformat(p["key"]).weekday() == 0 for p in wk["points"]))  # Mondays
        mo = reports_queries.get_visit_trend(date_from="2026-01-01", date_to="2026-11-30")
        self.assertEqual((mo["bucket"], len(mo["points"])), ("month", 11))
        self.assertEqual(reports_queries.get_visit_trend(date_from="2030-01-01", date_to="2030-01-05")["points"][0]["visits"], 0)

        # nothing in range: zeros and the empty state, no crash
        dash.d_from.setDate(QDate(2030, 1, 1))
        dash.d_to.setDate(QDate(2030, 1, 31))
        dash.refresh()
        self.assertEqual(dash.k_done.value_label.text(), "0")
        self.assertEqual(dash.k_rev.value_label.text(), "0.00")
        self.assertEqual(dash.revenue.rows, [])

        # reset restores the defaults and the full data
        dash.reset_filters()
        self.assertEqual(dash.period.currentData(), DEFAULT_PERIOD)
        self.assertEqual((dash.service.currentIndex(), dash.clinician.currentIndex()), (0, 0))
        self.assertTrue(dash.d_from.isHidden())
        d0, d1 = period_range(DEFAULT_PERIOD)
        v90, _a = visits_sql(" AND visit_date >= ? AND visit_date <= ?", (d0, d1))
        self.assertEqual(dash.k_done.value_label.text(), str(v90))
        dash.period.setCurrentIndex(dash.period.findData("all"))

    def test_03e_interactive_chart_cards_hover_drilldown_and_live_refresh(self) -> None:
        from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
        from PySide6.QtGui import QEnterEvent
        from PySide6.QtTest import QTest
        from native_ui.nav import NavButton

        dash = self._screen("dashboard")
        self.win.show_screen(self.win.screens.index(next(x for x in self.win.screens if x[0] == "dashboard")))
        dash.reset_filters()
        dash.period.setCurrentIndex(dash.period.findData("all"))
        _APP.processEvents()

        def sql_visits(d0, d1):
            conn = db.get_connection()
            try:
                return conn.execute("SELECT COUNT(*) FROM clinical_visits WHERE visit_date >= ? AND visit_date <= ?",
                                    (d0, d1)).fetchone()[0]
            finally:
                conn.close()

        # ---- chart animates toward its values, then holds them
        dash.chart.grab()
        QTest.qWait(500)
        self.assertEqual([round(v, 4) for v in dash.chart._shown], [round(p[1], 4) for p in dash.chart.points])

        # ---- hover highlights a bar and shows its value / tooltip
        self.win.resize(1500, 1300)   # the page scrolls in small windows; make sure the chart is on screen
        QTest.qWait(50)
        dash.chart.resize(900, 260)
        dash.chart.grab()
        idx = next(i for i, p in enumerate(dash.chart.points) if p[1] > 0)
        bx, bw = dash.chart._geom[idx]
        QTest.mouseMove(dash.chart, QPoint(int(bx + bw / 2), 100))
        self.assertEqual(dash.chart._hover, idx)
        self.assertIn("visit(s)", dash.chart.toolTip())
        dash.chart.grab()
        dash.chart.leaveEvent(None)
        self.assertIsNone(dash.chart._hover)

        # ---- click a bar: the whole dashboard zooms into that period; Back returns
        bucket = dash._trend["bucket"]
        key = dash._trend["points"][idx]["key"]
        d0, d1 = dash._bucket_range(key, bucket)
        QTest.mouseClick(dash.chart, Qt.LeftButton, Qt.NoModifier, QPoint(int(bx + bw / 2), 100))
        self.assertEqual(dash.period.currentData(), "custom")
        self.assertEqual((dash.d_from.date().toString("yyyy-MM-dd"), dash.d_to.date().toString("yyyy-MM-dd")), (d0, d1))
        self.assertEqual(dash.k_done.value_label.text(), str(sql_visits(d0, d1)))
        self.assertFalse(dash.back_btn.isHidden())
        self.assertEqual(dash._trend["bucket"], "day")  # a week/month bar opens its days
        dash.go_back()
        self.assertEqual(dash.period.currentData(), "all")
        self.assertTrue(dash.back_btn.isHidden())
        # bucket ranges
        self.assertEqual(dash._bucket_range("2026-09-07", "week"), ("2026-09-07", "2026-09-13"))
        self.assertEqual(dash._bucket_range("2026-02", "month"), ("2026-02-01", "2026-02-28"))
        self.assertEqual(dash._bucket_range("2026-12", "month"), ("2026-12-01", "2026-12-31"))
        # a manual filter change ends the trail
        dash.drill_into(idx)
        self.assertFalse(dash.back_btn.isHidden())
        dash.service.setCurrentIndex(1)
        self.assertTrue(dash.back_btn.isHidden())
        dash.reset_filters()
        dash.period.setCurrentIndex(dash.period.findData("all"))

        # ---- metric toggle: same bars, billed amounts
        before = [p[1] for p in dash.chart.points]
        dash.chip_amount.click()
        amounts = [p[1] for p in dash.chart.points]
        self.assertNotEqual(before, amounts)
        self.assertAlmostEqual(sum(amounts), sum(p["amount"] for p in dash._trend["points"]), places=2)
        self.assertIn("Billed", dash.trend_title.text())
        dash.chip_visits.click()
        self.assertEqual([p[1] for p in dash.chart.points], before)

        # ---- cards: each opens what it counts
        sent = []
        dash.navigate.connect(lambda k, t: sent.append((k, t)))
        for card_, expect in ((dash.k_pending, ("requests", "")), (dash.k_arr, ("arrangement", "")),
                              (dash.k_done, ("completed", "")), (dash.k_unpaid, ("reports", "unpaid"))):
            self.assertTrue(card_._action_set)
            self.assertEqual(card_.cursor().shape(), Qt.PointingHandCursor)
            self.assertTrue(card_.toolTip())
            QTest.mouseClick(card_, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
            self.assertEqual(sent[-1], expect)
        QTest.mouseClick(dash.k_rev, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
        self.assertEqual(sent[-1][0], "reports")
        self.assertTrue(sent[-1][1].startswith("revenue|"))
        dash.tabs.setCurrentIndex(2)
        QTest.mouseClick(dash.k_overdue, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
        self.assertEqual(dash.tabs.currentIndex(), 0)
        # the window routes them: revenue report opens on the card's period
        self.win.open_screen("reports", "revenue|2026-09-01|2026-09-30")
        rep = self._screen("reports")
        self.assertEqual(self.win.stack.currentWidget(), rep)
        self.assertIs(rep.tabs.currentWidget(), rep.t_rev)
        self.assertEqual((rep.rev_from.date().toString("yyyy-MM-dd"), rep.rev_to.date().toString("yyyy-MM-dd")),
                         ("2026-09-01", "2026-09-30"))
        self.win.open_screen("reports", "unpaid")
        self.assertIs(rep.tabs.currentWidget(), rep.t_unpaid)

        # requests cards
        req = self._screen("requests")
        got = []
        req.navigate.connect(lambda k, t: got.append((k, t)))
        QTest.mouseClick(req.k_arr, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
        self.assertEqual(got[-1], ("arrangement", ""))
        QTest.mouseClick(req.k_urgent, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
        self.assertTrue(req.urgent_only)
        self.assertTrue(all(r.get("priority") == "urgent" for r in req.queue.rows))
        QTest.mouseClick(req.k_urgent, Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
        self.assertFalse(req.urgent_only)

        # sidebar icons react to the pointer
        nav = self.win.nav["patients"]
        self.assertIsInstance(nav, NavButton)
        nav.setChecked(False)
        enter = QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5))
        nav.enterEvent(enter)
        self.assertFalse(nav.icon_label.pixmap().isNull())
        nav.leaveEvent(QEvent(QEvent.Leave))
        self.win.show_screen(self.win.screens.index(next(x for x in self.win.screens if x[0] == "dashboard")))

        # ---- live: timers exist and a tick refreshes the visible dashboard
        self.assertTrue(dash.timer.isActive())
        self.assertEqual(dash.timer.interval(), 60_000)
        self.assertTrue(self.win._badge_timer.isActive())
        dash.k_done.value_label.setText("stale")
        dash._auto_refresh()
        self.assertNotEqual(dash.k_done.value_label.text(), "stale")
        dash.reset_filters()

    def test_03f_patient_dialog_optional_pin_required_phone_district_list_and_done_guard(self) -> None:
        from native_ui import dialogs, geo
        from native_ui.dialogs import PatientDialog

        # No target-sessions field any more; the district is a drop-down with every district plus the extra areas
        dlg = PatientDialog(self.win)
        self.assertFalse(hasattr(dlg, "target"))
        items = [dlg.district.itemData(i) for i in range(dlg.district.count())]
        for label in (l.split(" (")[0] for _k, l, _a, _b in geo.DISTRICTS):
            self.assertIn(label, items)
        self.assertIn("East Coast", items)
        self.assertIn("Other Alexandria", items)
        self.assertEqual(items[0], "")  # "Not specified" comes first

        def fill(d, name="", phone="", pin="", district=None):
            d.name.setText(name)
            d.phone.setText(phone)
            d.pin.setText(pin)
            if district is not None:
                d.district.setCurrentIndex(d.district.findData(district))

        def pin_row(pin):
            conn = db.get_connection()
            try:
                return conn.execute("SELECT pin, name, phone, district, target_sessions FROM clinical_patients WHERE pin=?",
                                    (pin,)).fetchone()
            finally:
                conn.close()

        # name and phone are mandatory; the PIN is not
        with _Quiet() as q:
            d = PatientDialog(self.win)
            fill(d, name="No Phone Patient", phone="")
            d.accept()
            self.assertTrue(any("Name and phone are required" in m for m in q.shown))
            d2 = PatientDialog(self.win)
            fill(d2, name="", phone="01099887766")
            d2.accept()
            d3 = PatientDialog(self.win)
            fill(d3, name="Short Phone", phone="12345")
            d3.accept()
            self.assertTrue(any("valid phone number" in m for m in q.shown))
        self.assertEqual(d.saved_pin, "")
        self.assertIsNone(pin_row("WA-"))

        # without a PIN: a temporary WA-<phone digits> PIN is issued, district saved in English, default target kept
        d = PatientDialog(self.win)
        fill(d, name="Temp Pin Patient", phone="0100 777 8899", district="East Coast")
        d.accept()
        self.assertEqual(d.saved_pin, "WA-01007778899")
        row = pin_row("WA-01007778899")
        self.assertEqual((row["name"], row["district"], row["target_sessions"]), ("Temp Pin Patient", "East Coast", 10))
        d = PatientDialog(self.win)  # same phone again -> unique temporary PIN
        fill(d, name="Twin Phone Patient", phone="01007778899", district="Smouha")
        d.accept()
        self.assertEqual(d.saved_pin, "WA-01007778899-2")
        # an official PIN can still be typed in straight away
        d = PatientDialog(self.win)
        fill(d, name="Has Pin Patient", phone="01000000555", pin="30099555")
        d.accept()
        self.assertEqual(d.saved_pin, "30099555")

        # editing: legacy free-text district is kept, the target is untouched, an empty PIN keeps the current one
        db.add_physio_patient("EDIT-T1", "Edit Target Patient", 12, "physio", "01012300000", "Some Old Place", "")
        patient = {"pin": "EDIT-T1", "name": "Edit Target Patient", "name_ar": "", "phone": "01012300000",
                   "district": "Some Old Place", "target_sessions": 12}
        e = PatientDialog(self.win, patient)
        self.assertEqual(e.district.currentData(), "Some Old Place")
        e.pin.setText("")
        e.name.setText("Edit Target Patient Renamed")
        e.accept()
        row = pin_row("EDIT-T1")
        self.assertEqual((row["name"], row["district"], row["target_sessions"]), ("Edit Target Patient Renamed", "Some Old Place", 12))

        # ---- a visit cannot be marked Done while the patient only has a temporary PIN
        staff = data.staff()[0]
        req = db.create_request({"patient_pin": "WA-01007778899", "service_type": "nursing", "scheduled_at": "2026-11-17",
                                 "assigned_staff_id": staff["id"],
                                 "items": [{"service_code": "EGHOC-0089", "service_name": "Visit", "quantity": 1, "unit_price": 100}]})
        db.transition_request_status(req["id"], "arranging", {})
        payload = {"assigned_staff_id": staff["id"], "scheduled_at": "2026-11-17", "receipt_number": "TEMP-PIN-RCPT-1",
                   "payment_method": "Cash"}
        with self.assertRaises(ValueError) as ctx:
            db.transition_request_status(req["id"], "done", payload)
        self.assertIn("temporary PIN", str(ctx.exception))
        self.assertEqual(db.get_request(req["id"])["status"], "arranging")
        arr = self._screen("arrangement")
        arr.refresh()
        arr.search.setText(req["id"])
        self.assertEqual(len(arr.table.rows), 1)
        arr.preset.setCurrentIndex(arr.preset.findData("ready"))
        self.assertEqual(arr.table.rows, [])  # never listed as "Ready for Done" until it has a real PIN
        arr.preset.setCurrentIndex(0)
        arr.search.setText("")

        # give the patient the hospital PIN through the dialog; the request follows and can now be completed
        temp = {"pin": "WA-01007778899", "name": "Temp Pin Patient", "name_ar": "", "phone": "01007778899",
                "district": "East Coast", "target_sessions": 10}
        e = PatientDialog(self.win, temp)
        e.pin.setText("30077788")
        e.accept()
        self.assertEqual(e.saved_pin, "30077788")
        self.assertEqual(db.get_request(req["id"])["patient_pin"], "30077788")
        done = db.transition_request_status(req["id"], "done", payload)
        self.assertEqual(done["status"], "done")
        db.delete_request(req["id"])

    def test_03g_not_done_screen_filters_reasons_reopen_and_dashboard_data(self) -> None:
        import reports_queries
        from native_ui.screens.notdone import NotDoneScreen

        self.assertFalse(hasattr(self._screen("completed"), "kind"))  # not-done moved out of Completed Visits
        db.add_physio_patient("ND-T1", "Not Done Patient", 5, "physio", "01055500011", "Smouha", "")
        reqs = []
        for reason in ("Price not accepted", "Patient cancelled", "Price not accepted"):
            r = db.create_request({"patient_pin": "ND-T1", "service_type": "nursing",
                                   "items": [{"service_code": "EGHOC-0089", "service_name": "Visit", "quantity": 1, "unit_price": 200}]})
            db.transition_request_status(r["id"], "not_done", {"not_done_reason": reason})
            reqs.append(r["id"])

        scr = self._screen("notdone")
        self.assertIsInstance(scr, NotDoneScreen)
        scr.show_search("")
        scr.refresh()
        mine = [r for r in scr.table.rows if r["patient_pin"] == "ND-T1"]
        self.assertEqual(len(mine), 3)
        self.assertEqual({r["category"] for r in mine}, {"Financial", "Patient-side"})
        # search by PIN, mobile and reason text
        for needle in ("ND-T1", "0105550001", "Patient cancelled"):
            scr.search.setText(needle)
            self.assertTrue(any(r["patient_pin"] == "ND-T1" for r in scr.table.rows), needle)
        scr.search.setText("ND-T1")
        # reason summary: counts, shares and value add up
        by = {g["reason"]: g for g in scr.reasons.rows}
        self.assertEqual(by["Price not accepted"]["count"], 2)
        self.assertAlmostEqual(by["Price not accepted"]["amount"], 400.0, places=2)
        self.assertAlmostEqual(sum(g["share"] for g in scr.reasons.rows), 100.0, places=3)
        self.assertEqual(scr.k_total.value_label.text(), "3")
        self.assertEqual(scr.k_value.value_label.text(), data.money(600))
        # filters
        scr.category.setCurrentIndex(scr.category.findData("Financial"))
        self.assertEqual({r["not_done_reason"] for r in scr.table.rows}, {"Price not accepted"})
        scr.category.setCurrentIndex(0)
        scr.tabs.setCurrentIndex(scr._tab_keys.index("physio"))
        self.assertEqual(scr.table.rows, [])
        scr.tabs.setCurrentIndex(scr._tab_keys.index("nursing"))
        self.assertEqual(len(scr.table.rows), 3)
        scr.tabs.setCurrentIndex(0)
        scr.period.setCurrentIndex(scr.period.findData("30"))
        self.assertEqual(len(scr.table.rows), 3)  # requested today
        scr.period.setCurrentIndex(0)

        # Dashboard shows the same data
        dash = self._screen("dashboard")
        dash.reset_filters()
        dash.period.setCurrentIndex(dash.period.findData("all"))
        shared = reports_queries.get_not_done_summary()
        self.assertEqual(dash.k_notdone.value_label.text(), str(shared["count"]))
        self.assertGreaterEqual(shared["count"], 3)
        self.assertEqual({r["reason"] for r in dash.not_done.rows}, {g["reason"] for g in shared["by_reason"]})
        dash.service.setCurrentIndex(dash.service.findData("physio"))
        self.assertEqual(dash.k_notdone.value_label.text(), str(reports_queries.get_not_done_summary(service_type="physio")["count"]))
        dash.reset_filters()

        # palette / search routes a not-done request to its own screen
        self.win.go_to(__import__("native_ui.search", fromlist=["x"]).Hit(
            "request", reqs[0], "", {"request": reqs[0], "status": "not_done"}))
        self.assertEqual(self.win.stack.currentWidget(), scr)
        self.assertEqual([r["id"] for r in scr.table.rows], [reqs[0]])

        # reopen sends it back to arrangement
        scr.table.table.selectRow(0)
        scr._reopen()
        self.assertEqual(db.get_request(reqs[0])["status"], "arranging")
        scr.show_search("")
        for rid in reqs:
            db.delete_request(rid)

    def test_04k_user_administration_admin_only_rules_and_ui(self) -> None:
        import db_core
        from native_ui.screens import tools as tools_mod
        from native_ui.screens.tools import ToolsScreen, UserDialog

        # ---- only an administrator may manage accounts, both in the backend and in the UI
        token = security_auth.CURRENT_ROLE.set("Clinician")
        try:
            with self.assertRaises(PermissionError):
                security_auth.list_users()
            with self.assertRaises(PermissionError):
                security_auth.create_user("sneaky", "Sneaky", "Admin", "Sneaky#Pass1234")
            self.assertFalse(security_auth.is_admin())
            self.assertNotIn("Users", [ToolsScreen().tabs.tabText(i) for i in range(ToolsScreen().tabs.count())])
        finally:
            security_auth.CURRENT_ROLE.reset(token)
        self.assertTrue(security_auth.is_admin())
        t = self._screen("tools")
        self.assertIn("Users", [t.tabs.tabText(i) for i in range(t.tabs.count())])

        # start from exactly one active administrator
        security_auth.ensure_auth_tables()
        conn = db.get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM portal_sessions")
                conn.execute("DELETE FROM portal_users WHERE username LIKE 'um-%'")
                conn.execute("UPDATE portal_users SET is_active = 0")
        finally:
            conn.close()
        security_auth.create_user("um-boss", "Um Boss", "Admin", "Boss#Pass12345")
        self.assertEqual(sum(1 for u in security_auth.list_users() if u["role"] == "Admin" and u["is_active"]), 1)

        # ---- creating users: validation and uniqueness
        for bad in (("", "No Name", "Clinician", "Valid#Pass1234"), ("um bad name", "X", "Clinician", "Valid#Pass1234"),
                    ("um-weak", "Weak", "Clinician", "short1"), ("um-role", "Role", "Emperor", "Valid#Pass1234"),
                    ("um-boss", "Dup", "Clinician", "Valid#Pass1234"), ("um-default", "D", "Clinician", "SghAdmin#2026")):
            with self.assertRaises(ValueError, msg=str(bad)):
                security_auth.create_user(*bad)
        security_auth.create_user("Um-Nurse", "Um Nurse", "Clinician", "Nurse#Pass12345")
        users = {u["username"]: u for u in security_auth.list_users()}
        self.assertEqual((users["um-nurse"]["role"], users["um-nurse"]["must_change_password"]), ("Clinician", True))
        self.assertNotIn("password_hash", users["um-nurse"])
        res = security_auth.authenticate_user("um-nurse", "Nurse#Pass12345")
        self.assertTrue(res["ok"] and res["must_change_password"])

        # ---- modify: name, role, password reset, deactivate / activate (sessions are cut)
        security_auth.update_user("um-nurse", full_name="Um Nurse Renamed", role="Coordinator")
        u = next(x for x in security_auth.list_users() if x["username"] == "um-nurse")
        self.assertEqual((u["full_name"], u["role"]), ("Um Nurse Renamed", "Coordinator"))
        with self.assertRaises(ValueError):
            security_auth.update_user("um-nurse", new_password="weak")
        security_auth.update_user("um-nurse", new_password="Fresh#Pass77889")
        self.assertFalse(security_auth.authenticate_user("um-nurse", "Nurse#Pass12345")["ok"])
        tok = security_auth.authenticate_user("um-nurse", "Fresh#Pass77889")["token"]
        self.assertIsNotNone(security_auth.resolve_session(tok))
        security_auth.update_user("um-nurse", is_active=False)
        self.assertIsNone(security_auth.resolve_session(tok))  # signed out everywhere
        self.assertFalse(security_auth.authenticate_user("um-nurse", "Fresh#Pass77889")["ok"])
        security_auth.update_user("um-nurse", is_active=True)
        self.assertTrue(security_auth.authenticate_user("um-nurse", "Fresh#Pass77889")["ok"])
        with self.assertRaises(ValueError):
            security_auth.update_user("no-such-user", full_name="x")

        # ---- the last active administrator can be neither demoted nor deactivated
        with self.assertRaises(ValueError):
            security_auth.update_user("um-boss", role="Clinician")
        with self.assertRaises(ValueError):
            security_auth.update_user("um-boss", is_active=False)
        security_auth.update_user("um-nurse", role="Admin")           # a second admin makes it possible
        security_auth.update_user("um-boss", is_active=False)
        with self.assertRaises(ValueError):
            security_auth.update_user("um-nurse", role="Read-only")   # now um-nurse is the last one
        security_auth.update_user("um-boss", is_active=True)

        # ---- everything was audited
        events = db_core.query_audit_events(record_type="user", limit=60)
        actions = {(e["record_id"], e["action"]) for e in events}
        self.assertIn(("um-boss", "create"), actions)
        self.assertIn(("um-nurse", "update"), actions)
        self.assertFalse(any("Nurse#Pass" in (e.get("new_value_json") or "") + (e.get("user_note") or "") for e in events))

        # ---- the Users tab
        tab = t.users
        t.tabs.setCurrentWidget(tab)
        tab.refresh()
        self.assertIn("um-boss", [r["username"] for r in tab.table.rows])
        self.assertTrue(all(r["status"] in ("Active", "Disabled", "Locked") for r in tab.table.rows))
        orig_exec = UserDialog.exec
        self.addCleanup(lambda: setattr(UserDialog, "exec", orig_exec))
        dlg = UserDialog(tab)
        dlg.username.setText("um-ui")
        dlg.full_name.setText("Um Ui")
        dlg.role.setCurrentIndex(dlg.role.findData("Read-only"))
        dlg.password.setText("Mismatch#12345")
        dlg.password2.setText("Different#12345")
        with _Quiet() as q:
            dlg.accept()
            self.assertTrue(any("do not match" in m for m in q.shown))
        dlg.password2.setText("Mismatch#12345")
        dlg.accept()
        tab.refresh()
        self.assertEqual(next(r for r in tab.table.rows if r["username"] == "um-ui")["role"], "Read-only")
        row = next(i for i, r in enumerate(tab.table.rows) if r["username"] == "um-ui")
        tab.table.table.selectRow(row)
        tab._toggle()
        self.assertEqual(next(r for r in tab.table.rows if r["username"] == "um-ui")["status"], "Disabled")
        edit = UserDialog(tab, next(r for r in tab.table.rows if r["username"] == "um-ui"))
        self.assertFalse(edit.username.isEnabled())
        edit.role.setCurrentIndex(edit.role.findData("Clinician"))
        edit.active.setChecked(True)
        edit.accept()
        tab.refresh()
        mine = next(r for r in tab.table.rows if r["username"] == "um-ui")
        self.assertEqual((mine["role"], mine["status"]), ("Clinician", "Active"))

        # clean up and leave the shared test database with working accounts for the other suites
        conn = db.get_connection()
        try:
            with conn:
                conn.execute("DELETE FROM portal_users WHERE username LIKE 'um-%'")
                conn.execute("DELETE FROM portal_sessions")
                conn.execute("UPDATE portal_users SET is_active = 1")
        finally:
            conn.close()

    @staticmethod
    def _wait_sidebar(win) -> None:
        from PySide6.QtTest import QTest
        for _ in range(60):
            target = win.COLLAPSED_WIDTH if win.sidebar_collapsed else win.EXPANDED_WIDTH
            anim = getattr(win, "_side_anim", None)
            if win.side.width() == target and (anim is None or anim.state() == anim.State.Stopped):
                break
            QTest.qWait(50)
        QTest.qWait(30)

    def test_04l_side_panel_collapses_and_expands_and_is_remembered(self) -> None:
        import json
        from PySide6.QtTest import QTest

        win = self.win
        win.set_sidebar_collapsed(False, animate=False)
        self.assertEqual(win.side.width(), win.EXPANDED_WIDTH)
        self.assertTrue(win.nav["requests"].text_label.isVisibleTo(win))
        # the Ctrl+B action and the top-bar button both toggle it
        self.assertTrue(any(a.shortcut().toString() == "Ctrl+B" for a in win.actions()))
        win.menu_btn.click()
        self._wait_sidebar(win)
        self.assertTrue(win.sidebar_collapsed)
        self.assertEqual(win.side.width(), win.COLLAPSED_WIDTH)
        for b in win.nav.values():
            self.assertFalse(b.text_label.isVisibleTo(win))
            self.assertEqual(b.toolTip(), b.text())          # the label is still reachable as a tooltip
            self.assertFalse(b.badge.isVisibleTo(win))
        self.assertFalse(win.brand_text.isVisibleTo(win))
        # navigation still works while collapsed
        win.nav["patients"].click()
        self.assertEqual(win.stack.currentWidget(), self._screen("patients"))
        # remembered in the window-state file
        with open(self.state, encoding="utf-8") as fh:
            self.assertTrue(json.load(fh)["sidebar_collapsed"])
        win2 = MainWindow(state_path=self.state)
        self.assertTrue(win2.sidebar_collapsed)
        self.assertEqual(win2.side.width(), win2.COLLAPSED_WIDTH)
        win2.close()
        # expand again: labels and count pills come back
        win.toggle_sidebar()
        self._wait_sidebar(win)
        self.assertFalse(win.sidebar_collapsed)
        self.assertEqual(win.side.width(), win.EXPANDED_WIDTH)
        self.assertTrue(win.nav["patients"].text_label.isVisibleTo(win))
        self.assertTrue(win.nav["patients"].badge.isVisibleTo(win))
        self.assertEqual(win.nav["patients"].toolTip(), "")
        with open(self.state, encoding="utf-8") as fh:
            self.assertFalse(json.load(fh)["sidebar_collapsed"])
        win.show_screen(0)

    def test_04_window_state_saved_and_restored(self) -> None:
        self.win.resize(1111, 777)
        self.win.save_state()
        win2 = MainWindow(state_path=self.state)
        avail = QApplication.primaryScreen().availableGeometry()
        # Restored size is the saved size, clamped to the usable screen so it never hides under the taskbar.
        expect_w = max(820, min(1111, avail.width()))  # 820x520 is the window's minimum size
        expect_h = max(520, min(777, avail.height()))
        self.assertEqual((win2.width(), win2.height()), (expect_w, expect_h))
        win2.close()

    def test_04b_tools_staff_audit_quality_about_and_receipt_cleanup(self) -> None:
        from native_ui.screens import tools as tools_mod
        t = self._screen("tools")
        for i in range(t.tabs.count()):
            t.tabs.setCurrentIndex(i)
            t.refresh()
        # Staff directory search
        t.staff.refresh()
        total = len(t.staff._all)
        self.assertGreater(total, 0)
        first = t.staff._all[0]["name"].split()[0]
        t.staff.search.setText(first)
        self.assertTrue(0 < len(t.staff.table.rows) <= total)
        t.staff.search.setText("zzzz-no-such-person")
        self.assertEqual(len(t.staff.table.rows), 0)
        t.staff.search.setText("")

        # Audit log: actions done through the UI are attributed to local-admin and filterable
        db.add_physio_patient("AUD-T1", "Audit Test", 5)
        t.audit.user.setText("local-admin")
        t.audit.refresh()
        self.assertTrue(all("local-admin" in (r["user_id"] or "") for r in t.audit.table.rows))
        t.audit.d_from.setText("not-a-date")
        with _Quiet() as q:
            t.audit.refresh()
            self.assertTrue(any("Date format" in m for m in q.shown))
        t.audit.d_from.setText("")
        t.audit.user.setText("")

        # Receipt cleanup: blank list matches the shared query; fixing uses the shared duplicate rule
        t.receipts.refresh()
        items = db.get_receipt_cleanup_items()
        self.assertEqual(len(t.receipts.blank.rows), items["blank_count"])
        conn = db.get_connection()
        try:
            a = conn.execute("SELECT id, patient_pin, receipt_number FROM clinical_visits "
                             "WHERE TRIM(COALESCE(receipt_number,'')) <> '' AND LOWER(receipt_number) NOT LIKE '%inpatient%' "
                             "LIMIT 1").fetchone()
            blank = conn.execute("SELECT id, patient_pin FROM clinical_visits WHERE TRIM(COALESCE(receipt_number,''))='' "
                                 "AND patient_pin <> ? LIMIT 1", (a["patient_pin"],)).fetchone()
        finally:
            conn.close()
        with self.assertRaises(ValueError):  # different patient reusing someone else's receipt
            db.fix_visit_receipt(blank["id"], a["receipt_number"])
        with self.assertRaises(ValueError):  # never blank
            db.fix_visit_receipt(blank["id"], "  ")
        db.fix_visit_receipt(blank["id"], "TOOLS-RCPT-77")
        self.assertEqual(db.get_request(db.get_connection().execute(
            "SELECT request_id FROM clinical_visits WHERE id=?", (blank["id"],)).fetchone()[0])["receipt_number"],
            "TOOLS-RCPT-77")

        # Data quality and About render
        t.quality.refresh()
        self.assertIn("Data health", t.quality.score.text())
        original = security_auth.LOGIN_REQUIRED  # other suites in the same process turn sign-in on
        self.addCleanup(lambda: setattr(security_auth, "LOGIN_REQUIRED", original))
        security_auth.LOGIN_REQUIRED = False
        t.about.refresh()
        self.assertIn("native", t.about.labels["version"].text())
        self.assertIn("local-admin", t.about.labels["login"].text())
        security_auth.LOGIN_REQUIRED = True
        t.about.refresh()
        self.assertEqual(t.about.labels["login"].text(), "Required")

    def test_04c_backup_then_restore_round_trip_with_and_without_passphrase(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        from native_ui.screens import backups_tab as tools_mod   # the Backup tab lives in its own module
        t = self._screen("tools")
        orig_confirm, orig_input = tools_mod.confirm, QInputDialog.getText
        self.addCleanup(lambda: setattr(tools_mod, "confirm", orig_confirm))
        self.addCleanup(lambda: setattr(QInputDialog, "getText", orig_input))
        tools_mod.confirm = lambda *a, **k: True
        QInputDialog.getText = staticmethod(lambda *a, **k: ("Secret#Phrase9", True))

        for passphrase_flow in (False, True):
            marker = "RESTORE-T%d" % int(passphrase_flow)
            before = len(db.list_database_backups())
            t.backups._backup_now(ask_passphrase=passphrase_flow)
            t.backups.refresh()
            self.assertEqual(len(db.list_database_backups()), before + 1)
            self.assertIn("Last backup", t.backups.status.text())
            db.add_physio_patient(marker, "Restore Marker", 1)
            self.assertTrue(any(p["pin"] == marker for p in data.patients()))
            newest = max((r for r in t.backups.table.rows if r["reason"] == "manual"), key=lambda r: r["mtime"])
            t.backups.table.table.selectRow(next(i for i, r in enumerate(t.backups.table.rows) if r is newest))
            with _Quiet() as q:
                t.backups._restore()
                self.assertTrue(any("Restore complete" in m for m in q.shown), q.shown)
            self.assertFalse(any(p["pin"] == marker for p in data.patients()))
        # a safety copy of the pre-restore data exists
        self.assertTrue(any("pre restore" == b_r for b_r in
                            (tools_mod.backup_reason(b["filename"]) for b in db.list_database_backups())))

    def test_04d_same_second_backups_never_overwrite_each_other(self) -> None:
        from native_ui.screens import tools as tools_mod
        first = db.backup_database(reason="collide", max_keep=500)
        second = db.backup_database(reason="collide", max_keep=500, passphrase="Other#Phrase1")
        self.assertNotEqual(first["filename"], second["filename"])
        names = {b["filename"] for b in db.list_database_backups()}
        self.assertTrue({first["filename"], second["filename"]} <= names)
        self.assertEqual(tools_mod.backup_reason(second["filename"]), "collide")

    def test_04e_excel_import_dry_run_then_commit_with_backup_and_conflict_guard(self) -> None:
        from openpyxl import Workbook
        from PySide6.QtWidgets import QFileDialog
        from native_ui.screens import tools as tools_mod

        t = self._screen("tools")
        conn = db.get_connection()
        try:
            staff = conn.execute("SELECT id, name, position FROM hc_staff_master WHERE service_type='nursing' LIMIT 1").fetchone()
            taken = conn.execute("SELECT receipt_number, patient_pin FROM clinical_visits WHERE "
                                 "TRIM(COALESCE(receipt_number,''))<>'' AND LOWER(receipt_number) NOT LIKE '%inpatient%' "
                                 "LIMIT 1").fetchone()
        finally:
            conn.close()
        wb = Workbook()
        ws = wb.active
        ws.title = "Nursing"
        ws.append(["Pin", "Ptatient Name", "Date", "Receipt Number", "Service Code", "Service Name", "Amount",
                   "Nurse Name", "ID", "Postion", "Working Hours"])
        def row(pin, name, date, rcpt):
            return [pin, name, date, rcpt, "EGHOC-0089", "HOME CARE SHORT NURSE CARE (2HRS)", "1090",
                    staff["name"], staff["id"], staff["position"], "2"]
        ws.append(row("30099101", "Import Ui One", "2026-11-10", "UI-IMP-1"))
        ws.append(row("30099101", "Import Ui One", "2026-11-11", "UI-IMP-2"))
        ws.append(row("30099102", "Import Ui Two", "not-a-date", "UI-IMP-3"))
        ws.append(row("30099103", "Import Ui Three", "2026-11-12", taken["receipt_number"]))  # belongs to someone else
        out = tempfile.mkdtemp(prefix="sgh_hc_imp_")
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        xlsx = os.path.join(out, "visits.xlsx")
        wb.save(xlsx)

        from native_ui.screens import import_tab
        orig_confirm, orig_open = import_tab.confirm, QFileDialog.getOpenFileName
        self.addCleanup(lambda: setattr(import_tab, "confirm", orig_confirm))
        self.addCleanup(lambda: setattr(QFileDialog, "getOpenFileName", orig_open))
        import_tab.confirm = lambda *a, **k: True
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (xlsx, "xlsx"))

        visits_before = len(db.get_connection().execute("SELECT id FROM clinical_visits").fetchall())
        backups_before = len(db.list_database_backups())
        imp = t.importer
        with _Quiet() as q:
            imp._choose()  # dry run: nothing may be written
            self.assertEqual(len(db.get_connection().execute("SELECT id FROM clinical_visits").fetchall()), visits_before)
            cats = {i["category"] for i in imp.issues.rows}
            self.assertIn("Invalid Date", cats)
            self.assertIn("Receipt Used By Another Patient", cats)
            self.assertEqual({v["receipt_number"] for v in imp.preview.rows}, {"UI-IMP-1", "UI-IMP-2"})
            self.assertTrue(imp.add_btn.isEnabled())
            self.assertIn("2 new visit(s)", imp.summary.text())

            imp._commit()
            self.assertTrue(any("Import complete" in m for m in q.shown), q.shown)
        self.assertEqual(len(db.get_connection().execute("SELECT id FROM clinical_visits").fetchall()), visits_before + 2)
        self.assertEqual(len(db.list_database_backups()), backups_before + 1)
        self.assertTrue(any("pre import" == tools_mod.backup_reason(b["filename"]) for b in db.list_database_backups()))
        # Imported visits are linked into the request workflow, so Completed Visits and Reports see them.
        completed = self._screen("completed")
        completed.search.setText("UI-IMP-1")
        completed.refresh()
        self.assertEqual(len(completed.table.rows), 1)
        self.assertEqual(completed.table.rows[0]["status"], "done")
        completed.search.setText("")
        import db_core as _core
        events = _core.query_audit_events(record_type="import", limit=5)
        self.assertTrue(any(e["action"] == "excel_import" for e in events))
        # Re-checking the same file adds nothing (no duplicates) and the button is disabled.
        self.assertIn("Nothing new", imp.summary.text())
        self.assertFalse(imp.add_btn.isEnabled())

    def test_04f_language_toggle_arabic_english_rtl_lossless_and_complete(self) -> None:
        import re
        from PySide6.QtCore import Qt
        from native_ui import i18n
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import i18n_audit

        original_login = security_auth.LOGIN_REQUIRED  # other suites in this process may turn sign-in on
        self.addCleanup(lambda: setattr(security_auth, "LOGIN_REQUIRED", original_login))
        security_auth.LOGIN_REQUIRED = False
        self.addCleanup(lambda: self.win.set_language("en", persist=False))
        self.win.set_language("en", persist=False)
        i18n_audit.walk_everything(self.win, _APP)  # warm-up: tab titles/counts settle after their first refresh
        norm = lambda texts: {re.sub(r"\d", "#", t) for t in texts}  # clock times and counts differ run to run
        english_before = norm(i18n_audit.walk_everything(self.win, _APP))

        # translation rules
        self.assertEqual(i18n.translate("Overdue (3)", "ar"), "متأخرة (3)")
        self.assertEqual(i18n.translate("Physician Visits", "ar"), "زيارات الأطباء")
        self.assertEqual(i18n.translate("Mona Abdelsatar Mohamed", "ar"), "Mona Abdelsatar Mohamed")  # data is never touched
        self.assertEqual(i18n.translate("REQ-WA-030", "ar"), "REQ-WA-030")
        self.assertEqual(i18n.translate("Dashboard", "en"), "Dashboard")

        self.win.set_language("ar", persist=False)
        self.assertEqual(_APP.layoutDirection(), Qt.RightToLeft)
        self.assertEqual(self.win.nav["dashboard"].text(), "لوحة المعلومات")
        self.assertEqual(self.win.lang_btn.text(), "English")
        arabic_seen = i18n_audit.walk_everything(self.win, _APP)
        self.assertEqual(i18n_audit.untranslated(arabic_seen), [], "English text left on screen in Arabic mode")

        # Dialog messages and combo items follow the language too
        with _Quiet() as q:
            self._screen("requests")._submit(to_arrangement=False)
            self.assertTrue(any("المريض مطلوب" in m for m in q.shown), q.shown)

        self.win.set_language("en", persist=False)
        self.assertEqual(_APP.layoutDirection(), Qt.LeftToRight)
        self.assertEqual(self.win.lang_btn.text(), "العربية")
        english_after = norm(i18n_audit.walk_everything(self.win, _APP))
        self.assertEqual(english_after, english_before, "switching Arabic -> English did not restore the original text")

        # persisted preference
        pref = os.path.join(_TMP, "ui_prefs_test.json")
        i18n.save_pref(pref, "ar")
        self.assertEqual(i18n.load_pref(pref), "ar")
        with open(pref, "w", encoding="utf-8") as fh:
            fh.write("not json")
        self.assertEqual(i18n.load_pref(pref), "en")

    def test_04g_ctrl_k_palette_finds_records_and_routes_to_the_right_screen(self) -> None:
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from native_ui import search as srch
        from native_ui.palette import Palette

        # Normalisation: case, Arabic diacritics and letter variants
        self.assertEqual(srch.normalize("  Mona  ABDELSATAR "), "mona abdelsatar")
        self.assertEqual(srch.normalize("أَحْمَد إبراهيم"), srch.normalize("احمد ابراهيم"))
        self.assertEqual(srch.normalize("فاطمة"), srch.normalize("فاطمه"))

        # Ctrl+K is registered
        self.assertTrue(any(a.shortcut().toString() == "Ctrl+K" for a in self.win.actions()))

        db.add_physio_patient("PAL-T1", "Palette Tester", 5, "physio", "01099990000", "Smouha", "منى أحمد")
        db.add_physio_patient("PAL-T2", "Palette Two", 5)
        index = srch.Index()
        # Arabic name matches regardless of diacritics/alef variant
        hits = srch.search(index, "مُنى احمد")
        self.assertEqual([h.target["pin"] for h in hits if h.kind == "patient"], ["PAL-T1"])
        # every word must match; exact PIN ranks first
        self.assertEqual([h.target["pin"] for h in srch.search(index, "PAL-T1") if h.kind == "patient"][:1], ["PAL-T1"])
        self.assertEqual([h for h in srch.search(index, "palette zzz")], [])
        self.assertEqual(srch.search(index, "   "), [])

        # Request and receipt hits (use real rows)
        conn = db.get_connection()
        try:
            arr = conn.execute("SELECT id FROM hc_requests WHERE status='arranging' LIMIT 1").fetchone()[0]
            done = conn.execute("SELECT id, receipt_number FROM hc_requests WHERE status='done' AND "
                                "TRIM(COALESCE(receipt_number,''))<>'' AND LOWER(receipt_number) NOT LIKE '%inpatient%' LIMIT 1").fetchone()
        finally:
            conn.close()
        rh = [h for h in srch.search(index, arr) if h.kind == "request"]
        self.assertEqual(rh[0].target["request"], arr)
        ch = [h for h in srch.search(index, done["receipt_number"]) if h.kind == "receipt"]
        self.assertTrue(any(h.target["request"] == done["id"] for h in ch))

        screens = [(k, l) for k, l, _s in self.win.screens]
        def run(text, press_enter=True):
            pal = Palette(self.win, screens)
            pal.chosen.connect(self.win.go_to)
            pal.box.setText(text)
            if press_enter:
                pal.eventFilter(pal.box, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
            return pal

        run("PAL-T1")   # patient -> Patients screen, filtered to that patient
        self.assertEqual(self.win.stack.currentWidget(), self._screen("patients"))
        self.assertEqual([p["pin"] for p in self._screen("patients").table.rows], ["PAL-T1"])
        self._screen("patients").search.setText("")

        run(arr)        # arranging request -> Arrangement with all filters cleared
        self.assertEqual(self.win.stack.currentWidget(), self._screen("arrangement"))
        self.assertEqual([r["id"] for r in self._screen("arrangement").table.rows], [arr])
        self._screen("arrangement").search.setText("")

        run(done["receipt_number"])  # receipt of a finished visit -> Completed Visits
        self.assertEqual(self.win.stack.currentWidget(), self._screen("completed"))
        self.assertIn(done["id"], [r["id"] for r in self._screen("completed").table.rows])
        self._screen("completed").search.setText("")

        run("reports")  # a screen name
        self.assertEqual(self.win.stack.currentWidget(), self._screen("reports"))

        pal = run("dash", press_enter=False)  # arrow keys move, Esc is handled by the dialog
        pal.eventFilter(pal.box, QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier))
        self.assertGreaterEqual(pal.list.currentRow(), 0)
        run("")  # empty box lists the screens to go to
        empty = Palette(self.win, screens)
        self.assertEqual(len(empty.hits), len(screens))

        # Typing nothing useful shows an empty state instead of a crash
        none = Palette(self.win, screens)
        none.box.setText("zzzz-no-match-9")
        self.assertEqual(none.hits, [])

        staff = data.staff()[0]
        run(staff["name"].split()[0] + " " + staff["name"].split()[-1])
        self.assertEqual(self.win.stack.currentWidget(), self._screen("tools"))
        self.assertTrue(self._screen("tools").tabs.currentWidget() is self._screen("tools").staff)
        self._screen("tools").staff.search.setText("")

    def test_04h_sop_pathways_metrics_filters_export_and_log_session(self) -> None:
        from native_ui import reporting, sop
        pathways = sop.load()
        for key, _name, _svc in sop.PATHWAYS:
            self.assertGreater(len(pathways[key]["steps"]), 0, key)
        self.assertEqual(len(pathways["all_combined"]["steps"]), 41)
        routine = pathways["routine_visit"]["steps"]
        m = sop.metrics(routine)
        self.assertEqual(m["steps"], 11)
        self.assertAlmostEqual(m["outside_min"] + m["inside_min"], sum(s["work_duration_sec"] for s in routine) / 60.0, places=1)
        # safety rule ported from the web build
        self.assertTrue(sop.is_safety_critical({"procedure_code": "INT-03", "name": "Triage"}))
        self.assertTrue(sop.is_safety_critical({"procedure_code": "X-1", "name": "Verify 2 patient identifiers (IPSG.1)"}))
        self.assertFalse(sop.is_safety_critical({"procedure_code": "BIL-06", "name": "Document completed visit"}))
        self.assertEqual(sop.service_for("physiotherapy"), "physio")
        # filters
        self.assertEqual(len(sop.filter_steps(routine, "", "all")), 11)
        self.assertTrue(all(s["setting"] == "outside_hospital" for s in sop.filter_steps(routine, "", "outside_hospital")))
        self.assertEqual({s["procedure_code"] for s in sop.filter_steps(routine, "int-01")}, {"INT-01"})
        self.assertEqual(sop.filter_steps(routine, "no-such-step-zzz"), [])

        tools = self._screen("tools")
        tab = tools.sop
        tools.tabs.setCurrentWidget(tab)
        for key, _n, _s in sop.PATHWAYS:
            tab.select(key)
            self.assertEqual(len(tab.table.rows), len(pathways[key]["steps"]))
            self.assertEqual(tab.k_steps.value_label.text(), str(len(pathways[key]["steps"])))
        tab.select("routine_visit")
        tab.search.setText("sterile")
        self.assertTrue(0 < len(tab.table.rows) < 11)
        tab.search.setText("")
        tab.setting.setCurrentIndex(tab.setting.findData("in_hospital"))
        self.assertTrue(all(r["setting"] == "in_hospital" for r in tab.table.rows))
        tab.setting.setCurrentIndex(0)

        # export uses the filtered view
        out = tempfile.mkdtemp(prefix="sgh_hc_sop_")
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        rep = tab._report()
        pdf = os.path.join(out, "sop.pdf")
        reporting.write_pdf(rep, pdf)
        with open(pdf, "rb") as fh:
            self.assertEqual(fh.read(5), b"%PDF-")
        from openpyxl import load_workbook
        xlsx = os.path.join(out, "sop.xlsx")
        reporting.write_xlsx(rep, xlsx)
        flat = [str(c.value) for row in load_workbook(xlsx).active.iter_rows() for c in row if c.value is not None]
        self.assertIn("Clinical SOP", flat)
        self.assertIn("INT-01", flat)

        # "Log a session from this SOP" opens Requests with that service chosen
        tab.select("physiotherapy")
        tab.log_session.emit(sop.service_for("physiotherapy"))
        self.assertEqual(self.win.stack.currentWidget(), self._screen("requests"))
        self.assertEqual(self._screen("requests").service.currentData(), "physio")

    def test_04i_route_planner_distances_ordering_osrm_fallback_and_map(self) -> None:
        import alexandria_router
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from native_ui import geo, reporting

        hub = geo.hub_points()[0]
        d = {p.key: p for p in geo.district_points()}
        smouha, gaber, miami = d["Smouha"], d["Sidi_Gaber"], d["Miami"]
        # known geometry: Smouha -> Sidi Gaber is roughly 1 km apart
        self.assertTrue(500 < geo.haversine_m(smouha, gaber) < 2500)
        self.assertGreaterEqual(geo.manhattan_m(smouha, miami), geo.haversine_m(smouha, miami) * 0.99)
        # plans: leg counts, totals, time from speed
        plan = geo.build_plan(hub, [smouha, miami, gaber], "haversine", True, 30.0)
        self.assertEqual(len(plan.legs), 4)  # base -> 3 stops -> base
        self.assertAlmostEqual(plan.total_m, sum(l.distance_m for l in plan.legs))
        self.assertAlmostEqual(plan.minutes, plan.total_m / 1000 / 30.0 * 60.0, places=6)
        self.assertEqual(len(geo.build_plan(hub, [smouha], "euclidean", False).legs), 1)
        self.assertEqual(geo.build_plan(hub, [], "corridor", True).legs, [])
        # offline corridor model works and returns a drawable path
        c = geo.leg("corridor", hub, miami)
        self.assertGreater(c.distance_m, geo.haversine_m(hub, miami) * 0.9)
        self.assertGreater(len(c.coords), 2)
        # nearest-neighbour order is a permutation starting with the stop closest to the base
        order = geo.shortest_order(hub, [miami, smouha, gaber], "haversine")
        self.assertEqual({p.key for p in order}, {"Miami", "Smouha", "Sidi_Gaber"})
        near, dist = geo.nearest_district(31.2156, 29.9420)
        self.assertEqual(near.key, "Smouha")
        self.assertLess(dist, 50)

        # OSRM: success is reported as such, failure falls back to the corridor model
        orig = alexandria_router.get_road_route_directions
        self.addCleanup(lambda: setattr(alexandria_router, "get_road_route_directions", orig))
        alexandria_router.get_road_route_directions = lambda a, b, c, d, timeout_sec=3.0: {
            "source": "osrm_driving_network", "distance_m": 4321.0, "coordinates": [[a, b], [c, d]]}
        self.assertEqual(geo.leg("osrm", hub, miami).source, "OSRM road network")
        alexandria_router.get_road_route_directions = (
            lambda a, b, c, d, timeout_sec=3.0: alexandria_router.get_offline_alexandria_route(a, b, c, d))
        self.assertEqual(geo.leg("osrm", hub, miami).source, "OSRM road network")     # remembered for the session
        geo._LEG_CACHE.clear()
        self.assertIn("fallback", geo.leg("osrm", hub, miami).source)
        self.assertTrue(geo.plan_needs_network(hub, [miami], "osrm", False))          # a fallback is not remembered

        # the tab: stops, ordering, round trip, models, OSRM worker, export
        tools = self._screen("tools")
        tab = tools.route
        tools.tabs.setCurrentWidget(tab)
        tab.clear_stops()
        tab.model_box.setCurrentIndex(tab.model_box.findData("haversine"))
        for name in ("Miami", "Smouha", "Sidi_Gaber"):
            tab.add_stop(d[name])
        self.assertEqual([s.key for s in tab.stops], ["Miami", "Smouha", "Sidi_Gaber"])
        self.assertEqual(tab.k_stops.value_label.text(), "3")
        self.assertEqual(len(tab.legs.rows), 3)
        tab.stop_table.table.selectRow(0)
        tab.move_selected(1)
        self.assertEqual([s.key for s in tab.stops][:2], ["Smouha", "Miami"])
        tab.sort_shortest()
        self.assertEqual({s.key for s in tab.stops}, {"Miami", "Smouha", "Sidi_Gaber"})
        tab.round_trip.setChecked(True)
        self.assertEqual(len(tab.legs.rows), 4)
        km_round = float(tab.k_km.value_label.text())
        tab.round_trip.setChecked(False)
        self.assertLess(float(tab.k_km.value_label.text()), km_round)
        tab.stop_table.table.selectRow(2)
        tab.remove_selected()
        self.assertEqual(len(tab.stops), 2)

        # OSRM through the worker thread: offline fallback is announced to the user
        tab.model_box.setCurrentIndex(tab.model_box.findData("osrm"))
        for _ in range(100):
            if tab._worker is None:
                break
            tab._worker.wait(100)
            _APP.processEvents()
        self.assertIn("offline Alexandria corridor", tab.note.text())
        self.assertTrue(all("fallback" in r["source"] for r in tab.legs.rows))
        tab.model_box.setCurrentIndex(tab.model_box.findData("corridor"))
        self.assertEqual(tab.note.text(), "")

        # map drawing, and clicking a district dot adds a stop
        pix = tab.canvas.grab()
        self.assertFalse(pix.isNull())
        before = len(tab.stops)
        dot = next(pt for pt, p, kind in tab.canvas._hits if kind == "district")
        QTest.mouseClick(tab.canvas, Qt.LeftButton, Qt.NoModifier, QPoint(int(dot.x()), int(dot.y())))
        self.assertEqual(len(tab.stops), before + 1)

        out = tempfile.mkdtemp(prefix="sgh_hc_route_")
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        rep = reporting.route_report(tab.plan, tab.current_hub().label)
        reporting.write_pdf(rep, os.path.join(out, "r.pdf"))
        reporting.write_xlsx(rep, os.path.join(out, "r.xlsx"))
        self.assertGreater(os.path.getsize(os.path.join(out, "r.pdf")), 1500)
        tab.clear_stops()
        self.assertEqual(tab.legs.rows, [])

    def test_04m_route_map_is_interactive_zoom_pan_select_remove(self) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtTest import QTest
        from native_ui import geo

        d = {p.key: p for p in geo.district_points()}
        tools = self._screen("tools")
        tab = tools.route
        tools.tabs.setCurrentWidget(tab)
        tab.model_box.setCurrentIndex(tab.model_box.findData("haversine"))
        tab.clear_stops()
        for name in ("Miami", "Smouha", "Miami"):          # the same district may be visited twice
            tab.add_stop(d[name])
        cv = tab.canvas
        cv.resize(700, 420)
        cv.grab()

        def stop_pos(i):
            return next(pt for pt, _p, kind in cv._hits if kind == f"stop:{i}")

        # clicking a numbered stop selects it in the list, and the list selection highlights it on the map
        pt = stop_pos(2)
        QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(pt.x()), int(pt.y())))
        self.assertEqual(tab._selected_index(), 2)
        self.assertEqual(cv.selected, 2)
        tab.stop_table.table.selectRow(0)
        self.assertEqual(cv.selected, 0)

        # wheel zooms around the cursor; the point under the cursor stays put
        center = QPointF(cv.width() / 2, cv.height() / 2)
        before = cv._projector()[0](d["Smouha"].lat, d["Smouha"].lon)
        cv.zoom_by(2.0, before)
        after = cv._projector()[0](d["Smouha"].lat, d["Smouha"].lon)
        self.assertAlmostEqual(before.x(), after.x(), delta=0.5)
        self.assertAlmostEqual(before.y(), after.y(), delta=0.5)
        self.assertEqual(cv.zoom, 2.0)
        ev = QWheelEvent(center, cv.mapToGlobal(center), QPoint(0, 0), QPoint(0, 120), Qt.NoButton, Qt.NoModifier,
                         Qt.NoScrollPhase, False)
        cv.wheelEvent(ev)
        self.assertGreater(cv.zoom, 2.0)
        cv.zoom_by(0.0001)
        self.assertEqual(cv.zoom, 1.0)                      # never zooms out past "fit"
        cv.zoom_by(1000)
        self.assertEqual(cv.zoom, cv.MAX_ZOOM)
        self.assertFalse(cv.grab().isNull())

        # dragging pans without adding a stop; a plain click still works
        cv.reset_view()
        cv.zoom_by(3.0)
        n = len(tab.stops)
        start = cv.pan
        QTest.mousePress(cv, Qt.LeftButton, Qt.NoModifier, QPoint(300, 200))
        QTest.mouseMove(cv, QPoint(340, 230))
        QTest.mouseRelease(cv, Qt.LeftButton, Qt.NoModifier, QPoint(340, 230))
        self.assertNotEqual(cv.pan, start)
        self.assertEqual(len(tab.stops), n)

        # "Fit map" restores the whole route; adding a stop also re-fits
        tab.fit_btn.click()
        self.assertEqual((cv.zoom, cv.pan), (1.0, QPointF(0, 0)))
        tab.zoom_in_btn.click()
        self.assertGreater(cv.zoom, 1.0)
        tab.add_stop(d["Sidi_Gaber"])
        self.assertEqual(cv.zoom, 1.0)

        # double-click on the second of the repeated stops removes that one only
        cv.grab()
        pt = stop_pos(2)
        QTest.mouseDClick(cv, Qt.LeftButton, Qt.NoModifier, QPoint(int(pt.x()), int(pt.y())))
        self.assertEqual([s.key for s in tab.stops], ["Miami", "Smouha", "Sidi_Gaber"])

        # Arabic: the new texts are translated
        from native_ui import i18n
        for text in ("Fit map", "Click to select, double-click to remove", "Scroll to zoom, drag to move the map"):
            self.assertNotEqual(i18n.AR.get(text, ""), "")
        tab.clear_stops()

    def test_04n_collapsed_side_panel_opens_on_hover_over_the_page(self) -> None:
        from PySide6.QtCore import QEvent
        win = self.win
        win.set_sidebar_collapsed(True, animate=False)
        win.show()
        _APP.processEvents()
        content_x = win.stack.mapTo(win.centralWidget(), win.stack.rect().topLeft()).x()
        QApplication.sendEvent(win.side, QEvent(QEvent.Enter))
        self._wait_hover(win, win.EXPANDED_WIDTH)
        self.assertTrue(win._hovering)
        self.assertTrue(win.nav["requests"].text_label.isVisibleTo(win))
        self.assertTrue(win.sidebar_collapsed)                      # still "collapsed": it is only a peek
        self.assertEqual(win.side_holder.width(), win.COLLAPSED_WIDTH)   # the page does not move
        self.assertEqual(win.stack.mapTo(win.centralWidget(), win.stack.rect().topLeft()).x(), content_x)
        win._hover_open(False)
        self._wait_hover(win, win.COLLAPSED_WIDTH)
        self.assertFalse(win.nav["requests"].text_label.isVisibleTo(win))
        win.set_sidebar_collapsed(False, animate=False)

    @staticmethod
    def _wait_hover(win, width) -> None:
        from PySide6.QtTest import QTest
        for _ in range(40):
            if win.side.width() == width:
                break
            QTest.qWait(50)
        QTest.qWait(30)

    def test_04o_clicking_names_receipts_requests_opens_the_details_panel(self) -> None:
        from PySide6.QtWidgets import QLabel
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        win = self.win
        panel = win.details
        panel.close_panel()
        # a request visible in the Arrangement list
        arr = self._screen("arrangement")
        req = db.create_request({"patient_pin": self.pin, "service_type": "nursing"})
        self.addCleanup(db.delete_request, req["id"])
        db.transition_request_status(req["id"], "arranging", {"assigned_staff_id": "101017"})
        win.open_screen("arrangement")
        arr.search.setText(self.pin)
        self.addCleanup(arr.search.clear)
        arr.refresh()
        self.assertTrue(arr.table.rows)
        row = arr.table.rows[0]
        cols = [c.key for c in arr.table.columns]

        def click(key):
            r = 0
            c = cols.index(key)
            arr.table.table.cellClicked.emit(r, c)
            QTest.qWait(30)    # the panel updates right after the click finishes

        arr.table.table.sortByColumn(-1, Qt.AscendingOrder)
        click("id")
        self.assertTrue(panel.isVisible())
        self.assertEqual(panel._current[0], "request")
        self.assertEqual(panel._current[1], row["id"])
        texts = " ".join(l.text() for l in panel.body.findChildren(QLabel))
        self.assertIn(row["id"], texts)
        click("patient_name")
        self.assertEqual(panel._current[0], "patient")
        self.assertTrue(panel.back_btn.isVisible())
        texts = " ".join(l.text() for l in panel.body.findChildren(QLabel))
        self.assertIn(row["patient_name"], texts)
        self.assertIn(str(row["patient_pin"]), texts)
        click("service_type")
        self.assertEqual(panel._current[0], "service")
        panel.back()
        self.assertEqual(panel._current[0], "patient")
        # the panel's own tables navigate too
        from native_ui.widgets import DataTable
        tables = panel.body.findChildren(DataTable)
        self.assertTrue(tables)
        # regression: clicking a clinician inside the panel's own table used to crash the app
        panel.show_entity("service", "nursing", {})
        tbl = next(t for t in panel.body.findChildren(DataTable) if any(c.key == "staff_name" for c in t.columns))
        # Other services can have unassigned rows. Click the fixture clinician explicitly.
        staff_row = next(i for i, row in enumerate(tbl.rows) if str(row["doctor_id"]) == "101017")
        tbl.table.cellClicked.emit(staff_row, [c.key for c in tbl.columns].index("staff_name"))
        for _ in range(100):
            QTest.qWait(20)
            if panel._current[0] == "clinician":
                break
        self.assertEqual(panel._current[0], "clinician")
        self.assertTrue(panel.back_btn.isVisible())
        # every kind builds without errors, including unknown values
        from native_ui import details
        pin = row["patient_pin"]
        for kind, value, r in (("patient", "", {"patient_pin": pin}), ("clinician", "Nobody", {}), ("service", "physio", {}),
                               ("service", "Physical Therapy", {}), ("receipt", "NO-SUCH-RECEIPT", {}),
                               ("request", "REQ-NOPE", {}), ("patient", "No Such Person", {})):
            m = details.build(kind, value, r)
            self.assertIn("facts", m)
        # a visit receipt shows its visits and flags nothing for a single patient
        import db as _db
        conn = _db.get_connection()
        rc = conn.execute("SELECT receipt_number FROM clinical_visits WHERE receipt_number <> '' LIMIT 1").fetchone()
        conn.close()
        if rc:
            m = details.build("receipt", rc[0], {})
            self.assertTrue(m["tables"][0][2])
        # unassigned clinician cell does nothing; Esc / close hide the panel; Arabic still renders
        panel.close_panel()
        self.assertFalse(panel.isVisible())
        panel.show_entity("request", row["id"], row)
        win.set_language("ar")
        try:
            self.assertTrue(panel.isVisible())
            self.assertFalse(panel.back_btn.isVisible())
        finally:
            win.set_language("en")
        panel.close_panel()

    def test_04p_small_window_scrolls_and_side_panel_collapses_by_itself(self) -> None:
        from PySide6.QtTest import QTest
        win = self.win
        win.set_sidebar_collapsed(False, animate=False)
        win._auto_collapsed = False
        win.resize(1500, 800)
        QTest.qWait(50)
        self.assertLessEqual(win.minimumSize().width(), 900)    # no screen forces a big window any more
        self.assertLessEqual(win.minimumSize().height(), 600)
        self.assertLessEqual(win.stack.minimumSizeHint().width(), 300)
        win.resize(900, 600)
        QTest.qWait(50)
        self.assertTrue(win.sidebar_collapsed)                      # narrow: icon rail
        self.assertTrue(win._auto_collapsed)
        win.show_screen(0)
        self.assertIs(win.stack.currentWidget(), self._screen("dashboard"))
        area = win.stack.widget(0)
        self.assertGreater(area.widget().minimumSizeHint().width(), area.viewport().width())  # so it scrolls
        win.resize(1500, 800)
        QTest.qWait(50)
        self.assertFalse(win.sidebar_collapsed)                     # wide again: opens by itself
        # a manual choice is respected and remembered
        win.toggle_sidebar()
        self._wait_sidebar(win)
        win.resize(900, 600)
        win.resize(1500, 800)
        QTest.qWait(50)
        self.assertTrue(win.sidebar_collapsed)
        win.toggle_sidebar()
        self._wait_sidebar(win)

    def test_04q_data_protection_export_guard_masking_notice_audit_cover_and_settings(self) -> None:
        import tempfile
        import db_core
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from native_ui import privacy, reporting
        from native_ui import widgets as W
        from native_ui.screens import reports as reports_mod

        self.addCleanup(lambda: (privacy.save(confirm_export=False, watermark=True, mask_exports=False,
                                              cover_minutes=5, block_capture=False), privacy.set_pin("")))
        # ---- masking helpers
        self.assertEqual(privacy.mask_pin("30014992"), "••••4992")
        self.assertEqual(privacy.mask_phone("01222522770"), "0122•••770")
        self.assertEqual(privacy.mask_name("Farida Hassan Haroun"), "Farida H. H.")
        self.assertEqual(privacy.mask_pin("123"), "123")

        # ---- a report leaves with the notice, and masked when asked
        rep = reporting.Report("t", "Test", sections=[reporting.Section(
            "S", [("pin", "PIN", "text"), ("patient_name", "Patient", "text"), ("phone", "Mobile", "text")],
            [{"pin": "30014992", "patient_name": "Farida Hassan Haroun", "phone": "01222522770"}])])
        privacy.save(watermark=True, mask_exports=False)
        html = reporting.to_html(rep)
        self.assertIn("CONFIDENTIAL", html)
        self.assertIn("30014992", html)
        privacy.save(mask_exports=True)
        html = reporting.to_html(rep)
        self.assertNotIn("30014992", html)
        self.assertIn("••••4992", html)
        self.assertNotIn("Farida Hassan Haroun", html)
        self.assertIn("Farida H. H.", html)
        privacy.save(watermark=False, mask_exports=False)
        self.assertNotIn("CONFIDENTIAL", reporting.to_html(rep))
        privacy.save(watermark=True)

        # ---- Excel carries the notice
        out = tempfile.mkdtemp(prefix="sgh_priv_")
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        reporting.write_xlsx(rep, os.path.join(out, "a.xlsx"))
        from openpyxl import load_workbook
        ws = load_workbook(os.path.join(out, "a.xlsx")).active
        self.assertTrue(any("CONFIDENTIAL" in str(c.value or "") for row in ws.iter_rows() for c in row))

        # ---- the export guard: asks, can refuse, and every export is audited
        asked = []
        orig_confirm, orig_dialog = W.confirm, reports_mod.QFileDialog.getSaveFileName
        self.addCleanup(lambda: (setattr(privacy_confirm_target, "confirm", orig_confirm),
                                 setattr(reports_mod.QFileDialog, "getSaveFileName", orig_dialog)))
        import native_ui.widgets as privacy_confirm_target
        privacy_confirm_target.confirm = lambda *a, **k: asked.append(a[1]) or False
        privacy.save(confirm_export=True)
        target = os.path.join(out, "b.xlsx")
        reports_mod.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (target, ""))
        self.assertIsNone(reports_mod.export_report(self.win, rep, "xlsx", "guard_test"))   # refused
        self.assertEqual(len(asked), 1)
        self.assertFalse(os.path.exists(target))
        privacy_confirm_target.confirm = lambda *a, **k: True
        self.assertEqual(reports_mod.export_report(self.win, rep, "xlsx", "guard_test"), target)
        self.assertTrue(os.path.exists(target))
        events = db_core.query_audit_events(record_type="export", limit=20)
        self.assertTrue(any(e["record_id"] == "b.xlsx" and "guard_test" in (e.get("user_note") or "") for e in events))
        privacy.save(confirm_export=False)
        privacy.record_export("unit", "", 3, "print")
        self.assertTrue(any(e["action"] == "print" for e in db_core.query_audit_events(record_type="export", limit=20)))

        # ---- the privacy cover: appears when idle, lifts on click, needs the PIN when one is set
        win = self.win
        privacy.save(cover_minutes=1)
        win._last_activity = 0.0
        win.check_idle(now=30.0)
        self.assertFalse(win.cover.isVisible())          # not idle long enough
        win.check_idle(now=61.0)
        self.assertTrue(win.cover.isVisible())
        QTest.mouseClick(win.cover, Qt.LeftButton)
        self.assertFalse(win.cover.isVisible())          # no PIN: click continues
        privacy.set_pin("2468")
        self.assertTrue(privacy.check_pin("2468"))
        self.assertFalse(privacy.check_pin("1111"))
        with self.assertRaises(ValueError):
            privacy.set_pin("12")
        win.show_privacy_cover()
        self.assertTrue(win.cover.pin.isVisibleTo(win.cover))
        QTest.mouseClick(win.cover, Qt.LeftButton)
        self.assertTrue(win.cover.isVisible())           # click alone does nothing now
        win.cover.pin.setText("1111")
        win.cover._try()
        self.assertTrue(win.cover.isVisible())
        self.assertNotEqual(win.cover.error.text(), "")
        win.cover.pin.setText("2468")
        win.cover._try()
        self.assertFalse(win.cover.isVisible())
        privacy.set_pin("")
        privacy.save(cover_minutes=0)
        win._last_activity = 0.0
        win.check_idle(now=10_000.0)
        self.assertFalse(win.cover.isVisible())          # 0 = never

        # ---- the Privacy tab (administrators) saves what is toggled and lists exports
        tools = self._screen("tools")
        self.assertIn("Privacy", [tools.tabs.tabText(i) for i in range(tools.tabs.count())])
        tab = tools.privacy
        tools.tabs.setCurrentWidget(tab)
        tab.refresh()
        tab.mask_box.setChecked(True)
        self.assertTrue(privacy.prefs()["mask_exports"])
        tab.mask_box.setChecked(False)
        tab.cover.setValue(7)
        self.assertEqual(privacy.prefs()["cover_minutes"], 7)
        self.assertTrue(any("guard_test" in (r.get("user_note") or "") for r in tab.table.rows))
        self.assertIsInstance(privacy.folder_status(), str)

    def test_04r_names_translate_edit_request_merge_time_schedule_and_lookup(self) -> None:
        import datetime
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit
        from native_ui import dialogs, translit
        from native_ui.dialogs import EditRequestDialog, VisitScheduleDialog, generate_dates, link_names

        # ---- automatic English <-> Arabic names
        self.assertEqual(translit.to_arabic("Farida Hassan Haroun"), "فريدة حسن هارون")
        self.assertEqual(translit.to_english("محمد عبد الغني علي"), "Mohamed Abdelghany Aly")
        self.assertEqual(translit.to_arabic("Abdel Rahman El Sayed"), "عبد الرحمن السيد")
        self.assertEqual(translit.counterpart("Sara Ahmed")[0], "en")
        self.assertTrue(translit.has_arabic(translit.to_arabic("Zorbas Pelman")))      # unknown names still get a suggestion
        en, ar = QLineEdit(), QLineEdit()
        link_names(en, ar)
        en.textEdited.emit("Sara Ahmed")                  # a user edit in the English box
        en.setText("Sara Ahmed")
        en.textEdited.emit("Sara Ahmed")
        self.assertEqual(ar.text(), "سارة أحمد")
        ar.setText("يوسف علي"); ar.textEdited.emit("يوسف علي")                         # hand-typed Arabic is kept...
        en.setText("Sara Ahmed"); en.textEdited.emit("Sara Ahmed")
        self.assertEqual(ar.text(), "يوسف علي")                                         # ...and never overwritten
        en2, ar2 = QLineEdit(), QLineEdit()
        link_names(en2, ar2)
        ar2.setText("فريدة حسن"); ar2.textEdited.emit("فريدة حسن")                      # Arabic first
        self.assertEqual(en2.text(), "Farida Hassan")
        en3, ar3 = QLineEdit(), QLineEdit()
        link_names(en3, ar3)
        en3.setText("محمود علي"); en3.textEdited.emit("محمود علي")                      # Arabic typed into the English box
        self.assertEqual(ar3.text(), "محمود علي")
        self.assertEqual(en3.text(), "Mahmoud Aly")

        # ---- a patient without a hospital PIN, and a registered one
        db.add_physio_patient("WA-01099887766", "Edit Test Person", 10, "nursing", "01099887766", "Smouha", "")
        db.add_physio_patient("EDT-REAL-1", "Edit Registered Person", 10, "nursing", "01011112222", "Miami", "")
        req = db.create_request({"patient_pin": "WA-01099887766", "service_type": "nursing", "status": "arranging",
                                 "total_amount": 800, "scheduled_at": "2026-12-05"})
        full = {**req, **(db.get_request(req["id"]) or {})}

        # ---- visit time: stored on the request, shown in the list and the details
        dlg = EditRequestDialog(None, full)
        self.assertFalse(dlg.use_time.isChecked())
        dlg.use_time.setChecked(True)
        dlg.time.setTime(dlg.time.time().fromString("14:30", "HH:mm"))
        # ---- hospital PIN + corrected name (the temporary PIN is replaced everywhere)
        dlg.pin.setText("EDT-HOSP-9")
        dlg.name.setText("Edit Test Corrected"); dlg.name.textEdited.emit("Edit Test Corrected")
        self.assertNotEqual(dlg.name_ar.text(), "")                                     # Arabic suggested automatically
        dlg.accept()
        got = db.get_request(req["id"])
        self.assertEqual((got["patient_pin"], got["scheduled_time"]), ("EDT-HOSP-9", "14:30"))
        conn = db.get_connection()
        row = conn.execute("SELECT name, name_ar FROM clinical_patients WHERE pin = 'EDT-HOSP-9'").fetchone()
        gone = conn.execute("SELECT COUNT(*) FROM clinical_patients WHERE pin = 'WA-01099887766'").fetchone()[0]
        conn.close()
        self.assertEqual((row["name"], gone), ("Edit Test Corrected", 0))
        self.assertTrue(row["name_ar"])
        arr = self._screen("arrangement")
        arr.refresh()
        shown = next(r for r in arr.table.rows if r["id"] == req["id"])
        col = next(c for c in arr.table.columns if c.key == "scheduled_at")
        self.assertEqual(col.fmt(shown["scheduled_at"], shown), "2026-12-05 14:30")

        # ---- typing a PIN that already belongs to a registered patient merges into that patient
        orig_confirm = dialogs.confirm
        self.addCleanup(lambda: setattr(dialogs, "confirm", orig_confirm))
        dialogs.confirm = lambda *a, **k: True
        orig_info = dialogs.info
        self.addCleanup(lambda: setattr(dialogs, "info", orig_info))
        dialogs.info = lambda *a, **k: None
        full = {**db.get_request(req["id"])}
        dlg2 = EditRequestDialog(None, full)
        dlg2.pin.setText("EDT-REAL-1")
        self.assertIn("registered patient", dlg2.pin_hint.text())
        dlg2.accept()
        self.assertEqual(db.get_request(req["id"])["patient_pin"], "EDT-REAL-1")
        self.assertEqual(dlg2.merged_into, "EDT-REAL-1")
        # ---- explicit merge button: pick a registered patient
        db.add_physio_patient("WA-0100000555", "Temp Merge Person", 10, "nursing", "0100000555", "", "")
        req2 = db.create_request({"patient_pin": "WA-0100000555", "service_type": "nursing", "status": "arranging"})
        dlg3 = EditRequestDialog(None, {**db.get_request(req2["id"])})
        orig_choice = dialogs.ask_choice
        self.addCleanup(lambda: setattr(dialogs, "ask_choice", orig_choice))
        dialogs.ask_choice = lambda *a, **k: "EDT-REAL-1"
        dlg3._merge()
        self.assertEqual(db.get_request(req2["id"])["patient_pin"], "EDT-REAL-1")
        self.assertFalse(dlg3.merge_btn.isEnabled())

        # ---- schedule dates
        d0 = datetime.date(2026, 12, 7)                                                 # a Monday
        self.assertEqual(generate_dates(d0, 3, "every", 2), [d0, d0 + datetime.timedelta(days=2), d0 + datetime.timedelta(days=4)])
        mwf = generate_dates(d0, 5, "weekdays", 1, (0, 2, 4))
        self.assertEqual([d.weekday() for d in mwf], [0, 2, 4, 0, 2])
        self.assertEqual(len(generate_dates(d0, 500)), 120)

        # ---- a multi-visit schedule: one request per visit, done one by one
        db.add_physio_patient("EDT-SCH-1", "Schedule Test Person", 10, "nursing", "01055556666", "", "")
        base = db.create_request({"patient_pin": "EDT-SCH-1", "service_type": "nursing", "status": "arranging",
                                  "assigned_staff_id": next(s["id"] for s in data.staff("nursing")), "total_amount": 900})
        sd = VisitScheduleDialog(None, {**db.get_request(base["id"])})
        sd.start.setDate(sd.start.date().fromString("2026-12-07", "yyyy-MM-dd"))
        sd.count.setValue(4)
        sd.use_time.setChecked(True)
        sd.time.setTime(sd.time.time().fromString("10:15", "HH:mm"))
        self.assertEqual(len(sd.dates()), 4)
        sd.list.setCurrentRow(0)
        sd.list.item(0).setSelected(True)
        sd._remove()
        self.assertEqual(len(sd.dates()), 3)
        sd.accept()
        self.assertEqual(sd.created["count"], 3)
        sched = db.list_schedule(sd.created["schedule_id"])
        self.assertEqual([x["schedule_seq"] for x in sched], [1, 2, 3])
        self.assertTrue(all(x["status"] == "arranging" and x["scheduled_time"] == "10:15" for x in sched))
        self.assertIsNone(db.get_request(base["id"]))                                   # the original was replaced
        arr.refresh()
        labels = {r["id"]: r["schedule_label"] for r in arr.table.rows if r["id"] in sd.created["request_ids"]}
        self.assertEqual(sorted(labels.values()), ["1/3", "2/3", "3/3"])
        # visit by visit: finish the first one only
        first = sched[0]["id"]
        db.transition_request_status(first, "done", {"assigned_staff_id": sched[0]["assigned_staff_id"] or next(s["id"] for s in data.staff("nursing")),
                                                    "scheduled_at": sched[0]["scheduled_at"], "receipt_number": "EDT-SCH-R1", "payment_method": "Cash"})
        states = [x["status"] for x in db.list_schedule(sd.created["schedule_id"])]
        self.assertEqual(states, ["done", "arranging", "arranging"])
        # the details panel shows the whole schedule
        from native_ui import details
        m = details.build("request", sd.created["request_ids"][1], {})
        self.assertTrue(any(t[0] == "Visit schedule" and len(t[2]) == 3 for t in m["tables"]))
        self.assertTrue(any(k == "Visit date" and "10:15" in v for k, v in m["facts"]))

        # ---- New request: the PIN or mobile fetches the patient
        req_screen = self._screen("requests")
        req_screen.refresh()
        req_screen.patient.setEditText("01055556666")
        req_screen._lookup()
        self.assertTrue(req_screen.patient_card.isVisibleTo(req_screen))
        self.assertIn("Schedule Test Person", req_screen.patient_card.text())
        self.assertEqual(req_screen.phone.text(), "01055556666")
        self.assertEqual(req_screen._patient_pin(), "EDT-SCH-1")
        req_screen.patient.setEditText("EDT-SCH-1")
        req_screen._lookup()
        self.assertIn("EDT-SCH-1", req_screen.patient_card.text())
        req_screen.patient.setEditText("01234567890")
        req_screen._lookup()
        self.assertIn("No registered patient", req_screen.patient_card.text())
        self.assertEqual(req_screen._looks_like("01234567890"), "phone")
        self.assertEqual(req_screen._looks_like("WA-0123"), "pin")
        self.assertEqual(req_screen._looks_like("Sara"), "name")
        pd = dialogs.PatientDialog(None, prefill={"phone": "01234567890"})
        self.assertEqual(pd.phone.text(), "01234567890")
        pd2 = dialogs.PatientDialog(None)
        pd2.name.setText("Nada Ali"); pd2.name.textEdited.emit("Nada Ali")
        self.assertEqual(pd2.name_ar.text(), "ندى علي")
        req_screen._clear()

    def test_04s_route_time_per_visit_procedure_timetable_and_report(self) -> None:
        from native_ui import geo, reporting, sop

        hub = geo.hub_points()[0]
        d = {p.key: p for p in geo.district_points()}
        plan = geo.build_plan(hub, [d["Smouha"], d["Miami"]], "haversine", True, 30.0)
        tt = geo.timetable(plan, [30, 45], start_minute=8 * 60, prep_min=10, closing_min=5)
        self.assertEqual(len(tt["rows"]), 2)
        self.assertEqual(tt["visit_min"], 75)
        self.assertAlmostEqual(tt["travel_min"], plan.minutes, delta=0.2)
        self.assertEqual(tt["left_base"], "08:10")
        self.assertAlmostEqual(tt["total_min"], plan.minutes + 75 + 15, delta=0.3)
        r1, r2 = tt["rows"]
        self.assertEqual(r1["leave_min"] - r1["arrive_min"], 30)
        self.assertGreater(r2["arrive_min"], r1["leave_min"])          # the second stop comes after the first visit
        one_way = geo.timetable(geo.build_plan(hub, [d["Smouha"]], "haversine", False, 30.0), [20])
        self.assertEqual(len(one_way["rows"]), 1)
        self.assertEqual(geo.timetable(geo.build_plan(hub, [], "haversine", True, 30.0), [])["rows"], [])

        # procedure minutes come from the SOP: care at the patient's home, without the driving
        self.assertEqual(sop.home_minutes("routine_visit"), 30.0)
        self.assertEqual(sop.hospital_minutes("routine_visit"), 30.0)
        self.assertGreater(sop.home_minutes("physiotherapy"), sop.home_minutes("lab_sampling"))

        # the tab
        tools = self._screen("tools")
        tab = tools.route
        tools.tabs.setCurrentWidget(tab)
        tab.model_box.setCurrentIndex(tab.model_box.findData("haversine"))
        tab.round_trip.setChecked(True)
        tab.clear_stops()
        tab.start_time.setTime(tab.start_time.time().fromString("09:00", "HH:mm"))
        tab.add_stop(d["Smouha"])
        tab.add_stop(d["Miami"])
        self.assertEqual(tab.k_visit.value_label.text(), "60")           # 2 x 30 custom minutes
        tab.proc.setCurrentIndex(tab.proc.findData("physiotherapy"))     # choose a procedure for every visit
        expected = sop.home_minutes("physiotherapy")
        self.assertEqual(float(tab.k_visit.value_label.text()), expected * 2)
        self.assertFalse(tab.minutes.isEnabled() and bool(tab.proc.currentData()))
        tab.stop_table.table.selectRow(1)                                  # one stop gets another procedure
        tab.stop_proc.setCurrentIndex(tab.stop_proc.findData("lab_sampling"))
        tab._apply_stop_proc()
        self.assertEqual(float(tab.k_visit.value_label.text()), expected + sop.home_minutes("lab_sampling"))
        self.assertEqual(tab.stop_table.rows[1]["proc"], "Diagnostic Lab Sampling")
        tab.prep.setChecked(True)                                          # hospital preparation and documentation
        self.assertGreater(tab.timetable["prep_min"] + tab.timetable["closing_min"], 0)
        self.assertEqual(tab.timetable["start"], "09:00")
        self.assertEqual(len(tab.canvas.stop_notes), 2)
        self.assertIn("min", tab.canvas.stop_notes[0])
        self.assertTrue(tab.legs.rows[0]["arrive"] and tab.legs.rows[-1]["arrive"] == tab.timetable["finish"])
        self.assertEqual(tab.k_end.value_label.text(), tab.timetable["finish"])
        # reordering keeps each stop's own procedure
        tab.stop_table.table.selectRow(1)
        tab.move_selected(-1)
        self.assertEqual(tab.stop_procs, ["lab_sampling", ""])
        tab.remove_selected()
        self.assertEqual(len(tab.stop_procs), len(tab.stops))
        tab.canvas.grab()
        # the printed plan has the clock times and the totals
        rep = reporting.route_report(tab.plan, tab.current_hub().label, tab.timetable, ["A", "B"])
        keys = [c[0] for c in rep.sections[0].columns]
        for k in ("procedure", "arrive", "stay", "leave"):
            self.assertIn(k, keys)
        self.assertTrue(any(l == "Whole trip" for l, _v in rep.meta))
        out = tempfile.mkdtemp(prefix="sgh_hc_route2_")
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        reporting.write_pdf(rep, os.path.join(out, "r.pdf"))
        reporting.write_xlsx(rep, os.path.join(out, "r.xlsx"))
        self.assertGreater(os.path.getsize(os.path.join(out, "r.pdf")), 1500)
        tab.prep.setChecked(False)
        tab.proc.setCurrentIndex(0)
        tab.clear_stops()

    def test_04t_merge_request_with_visit_or_patient_settled_balances_and_statement_list(self) -> None:
        import db_core
        from native_ui import details, merge_flows
        from native_ui import widgets as W

        # ---- merge a request with an existing visit (imported / earlier record)
        db.add_physio_patient("MRG-V-1", "Merge Visit Person", 10, "nursing", "01077778888", "", "")
        staff_id = next(s["id"] for s in data.staff("nursing"))
        conn = db.get_connection()
        with conn:
            cur = conn.execute(
                "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, service_type, "
                "receipt_number, amount, payment_method, amount_paid, remaining_amount, duty_status) "
                "VALUES ('MRG-V-1', ?, '2026-11-02', '2026-11-02', '', 0, 'nursing', 'MRG-R-1', 700, 'Cash', 700, 0, 'Completed')",
                (staff_id,))
            visit_id = cur.lastrowid
        conn.close()
        placeholder = db.create_request({"patient_pin": "MRG-V-1", "service_type": "nursing", "status": "arranging"})
        conn = db.get_connection()
        with conn:
            conn.execute("UPDATE hc_requests SET status = 'done', visit_id = ?, is_legacy = 1 WHERE id = ?", (visit_id, placeholder["id"]))
        conn.close()
        req = db.create_request({"patient_pin": "MRG-V-1", "service_type": "nursing", "status": "arranging"})
        res = db.link_request_to_visit(req["id"], visit_id)
        got = db.get_request(req["id"])
        self.assertEqual((got["status"], got["visit_id"], got["receipt_number"], got["assigned_staff_id"]), ("done", visit_id, "MRG-R-1", staff_id))
        self.assertEqual(float(got["total_amount"]), 700.0)
        self.assertEqual(res["removed"], [placeholder["id"]])
        self.assertIsNone(db.get_request(placeholder["id"]))           # no double counting
        conn = db.get_connection()
        linked = conn.execute("SELECT request_id FROM clinical_visits WHERE id = ?", (visit_id,)).fetchone()[0]
        n_visits = conn.execute("SELECT COUNT(*) FROM clinical_visits WHERE patient_pin = 'MRG-V-1'").fetchone()[0]
        conn.close()
        self.assertEqual((linked, n_visits), (req["id"], 1))
        # guards
        with self.assertRaises(ValueError):
            db.link_request_to_visit(req["id"], visit_id)              # already completed
        db.add_physio_patient("WA-0100123456", "Temp Person", 10, "nursing", "0100123456", "", "")
        tmp_req = db.create_request({"patient_pin": "WA-0100123456", "service_type": "nursing", "status": "arranging"})
        with self.assertRaises(ValueError):
            db.link_request_to_visit(tmp_req["id"], visit_id)          # temporary PIN first
        db.add_physio_patient("MRG-V-2", "Other Person", 10, "nursing", "01099990000", "", "")
        other = db.create_request({"patient_pin": "MRG-V-2", "service_type": "nursing", "status": "arranging"})
        with self.assertRaises(ValueError):
            db.link_request_to_visit(other["id"], visit_id)            # a different patient's visit
        with self.assertRaises(ValueError):
            db.link_request_to_visit(other["id"], 99999999)
        self.assertTrue(any(e["action"] == "merge" for e in db_core.query_audit_events(record_type="request", limit=40)))

        # ---- the picker lists this patient's visits (and others on request)
        req2 = db.create_request({"patient_pin": "MRG-V-1", "service_type": "nursing", "status": "arranging"})
        dlg = merge_flows.VisitPickerDialog(None, {**db.get_request(req2["id"])})
        self.assertEqual([r["id"] for r in dlg.table.rows], [visit_id])
        dlg.same.setChecked(False)
        self.assertGreater(len(dlg.table.rows), 1)
        dlg.search.setText("MRG-R-1")
        self.assertEqual([r["id"] for r in dlg.table.rows], [visit_id])

        # ---- the panel offers both merges; the patient merge goes through the same flow
        panel = self.win.details
        panel.show_entity("request", req2["id"], {})
        from PySide6.QtWidgets import QPushButton
        labels = [b.text() for b in panel.body.findChildren(QPushButton)]
        self.assertIn("Merge with registered patient…", labels)
        self.assertIn("Merge with a visit…", labels)
        panel.show_entity("request", req["id"], {})                    # done and linked: no visit merge any more
        labels = [b.text() for b in panel.body.findChildren(QPushButton)]
        self.assertNotIn("Merge with a visit…", labels)
        panel.show_entity("patient", "", {"patient_pin": "MRG-V-1"})
        self.assertIn("Merge into another patient…", [b.text() for b in panel.body.findChildren(QPushButton)])
        # merge a temporary patient into a registered one through the shared flow
        orig_choice, orig_confirm = merge_flows.ask_choice, merge_flows.confirm
        self.addCleanup(lambda: (setattr(merge_flows, "ask_choice", orig_choice), setattr(merge_flows, "confirm", orig_confirm)))
        merge_flows.ask_choice = lambda *a, **k: "MRG-V-1"
        merge_flows.confirm = lambda *a, **k: True
        self.assertEqual(merge_flows.merge_patient_into_registered(None, "WA-0100123456"), "MRG-V-1")
        self.assertEqual(db.get_request(tmp_req["id"])["patient_pin"], "MRG-V-1")
        panel.close_panel()

        # ---- the patient statement list has only patients with a hospital PIN
        rep = self._screen("reports")
        rep.refresh()
        pins = [rep.pat.itemData(i) for i in range(rep.pat.count())]
        self.assertTrue(pins)
        self.assertFalse(any(str(p).upper().startswith("WA-") for p in pins))
        self.assertIn("MRG-V-1", pins)

        # ---- Daily schedule: edit the visit behind a row
        import datetime
        from native_ui.screens import reports as reports_mod
        today = datetime.date.today().isoformat()
        sch = db.create_request({"patient_pin": "MRG-V-1", "service_type": "nursing", "status": "arranging",
                                 "assigned_staff_id": staff_id, "scheduled_at": today})
        conn = db.get_connection()
        with conn:
            conn.execute("UPDATE hc_requests SET scheduled_time = '11:45' WHERE id = ?", (sch["id"],))
        conn.close()
        rep.tabs.setCurrentWidget(rep.t_sched) if hasattr(rep, "t_sched") else None
        tab = next(t for t in (rep.tabs.widget(i) for i in range(rep.tabs.count())) if getattr(t, "file_stem", "") == "daily_schedule")
        rep.tabs.setCurrentWidget(tab)
        tab.refresh()
        self.assertTrue(tab.edit_btn.isVisibleTo(tab))
        row = next(r for r in tab._tables[0].rows if r["request"] == sch["id"])
        self.assertEqual(row["time"], "11:45")
        self.assertNotEqual(row["clinician"], "Unassigned")               # the clinician name now comes through
        tab._tables[0].table.selectRow(tab._tables[0].rows.index(row))
        self.assertEqual(tab.selected_request_id(), sch["id"])
        opened = []

        class _Stub:
            def __init__(self, parent, req):
                opened.append(req["id"])

            def exec(self):
                return True
        orig = reports_mod.EditRequestDialog
        reports_mod.EditRequestDialog = _Stub
        self.addCleanup(lambda: setattr(reports_mod, "EditRequestDialog", orig))
        tab.edit_selected()
        self.assertEqual(opened, [sch["id"]])
        self.assertFalse(rep.tabs.widget(0).edit_btn.isVisibleTo(rep.tabs.widget(0)) and rep.tabs.widget(0).file_stem != "daily_schedule")
        # request ids stay unique after a delete
        a1 = db.create_request({"patient_pin": "MRG-V-1", "service_type": "nursing"})
        db.batch_update_requests([sch["id"]], {"action": "delete"})
        a2 = db.create_request({"patient_pin": "MRG-V-1", "service_type": "nursing"})
        self.assertNotEqual(a1["id"], a2["id"])

    def test_04u_staff_excel_import_duplicate_alert_sop_search_route_from_schedule_and_table_fit(self) -> None:
        import datetime
        from openpyxl import Workbook
        from native_ui import geo, sop, staff_import
        from native_ui.screens import route_view
        from native_ui.widgets import Column, DataTable
        from PySide6.QtTest import QTest

        # ---- staff directory: Excel import (dry run, then apply)
        out = tempfile.mkdtemp(prefix="sgh_staff_")
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        path = os.path.join(out, "staff.xlsx")
        wb = Workbook()
        ws = wb.active
        ws.append(["Staff list October"])
        ws.append(["Employee ID", "English Name", "Arabic Name", "Job Title", "Department", "Section", "Service"])
        existing = db.get_connection().execute("SELECT id, name, position FROM hc_staff_master LIMIT 1").fetchone()
        ws.append([float(existing["id"]) if str(existing["id"]).isdigit() else existing["id"], "", "اسم عربي للاختبار", "Senior Test Nurse", "", "", ""])
        ws.append(["ZZ-IMP-1", "Imported Test Nurse", "ممرض الاختبار", "Nurse", "Nursing", "OPD", "Nursing"])
        ws.append(["ZZ-IMP-2", "", "", "", "", "", ""])                   # no name: skipped
        ws.append(["ZZ-IMP-3", "Bad Service", "", "", "", "", "Plumbing"])  # unknown service: skipped
        ws.append(["ZZ-IMP-1", "Same Id Twice", "", "", "", "", ""])      # duplicate id in the file: skipped
        wb.save(path)
        rows, problems = staff_import.read_rows(path)
        self.assertEqual(problems, [])
        before = db.get_connection().execute("SELECT COUNT(*) FROM hc_staff_master").fetchone()[0]
        result = staff_import.plan(rows)
        self.assertEqual(len(result["new"]), 1)
        self.assertEqual(len(result["updated"]), 1)
        self.assertEqual(len(result["invalid"]), 3)
        self.assertEqual(db.get_connection().execute("SELECT COUNT(*) FROM hc_staff_master").fetchone()[0], before)   # dry run
        upd = result["updated"][0]
        self.assertEqual(set(upd["changes"]), {"arabic_name", "position"})   # blank cells change nothing
        summary = staff_import.apply(result, "staff.xlsx")
        self.assertEqual((summary["added"], summary["updated"]), (1, 1))
        self.assertTrue(summary["backup"])
        conn = db.get_connection()
        new = conn.execute("SELECT * FROM hc_staff_master WHERE id = 'ZZ-IMP-1'").fetchone()
        old = conn.execute("SELECT * FROM hc_staff_master WHERE id = ?", (existing["id"],)).fetchone()
        conn.close()
        self.assertEqual((new["name"], new["service_type"], new["arabic_name"]), ("Imported Test Nurse", "nursing", "ممرض الاختبار"))
        self.assertEqual((old["name"], old["position"]), (existing["name"], "Senior Test Nurse"))   # name was blank: kept
        again = staff_import.plan(staff_import.read_rows(path)[0])
        self.assertEqual((len(again["new"]), len(again["updated"])), (0, 0))                       # idempotent
        self.assertEqual(staff_import.export_xlsx(os.path.join(out, "export.xlsx")), before + 1)
        self.assertEqual(staff_import.read_rows(os.path.join(out, "export.xlsx"))[1], [])
        nohdr = os.path.join(out, "nohdr.xlsx")
        w2 = Workbook()
        w2.active.append(["foo", "bar"])
        w2.save(nohdr)
        self.assertTrue(staff_import.read_rows(nohdr)[1])
        tools = self._screen("tools")
        tools.tabs.setCurrentWidget(tools.staff)
        tools.staff.refresh()
        self.assertTrue(tools.staff.import_btn.isEnabled())
        self.assertIn("ZZ-IMP-1", [r["id"] for r in tools.staff.table.rows])
        self.assertTrue(any(r["arabic_name"] for r in tools.staff.table.rows))

        # ---- possible duplicates: clear the alert per patient (it comes back if the name or phone changes)
        db.add_physio_patient("DUP-A-1", "Duplicate Alert Person", 5, "nursing", "01234500011", "", "")
        db.add_physio_patient("DUP-A-2", "Duplicate Alert Person", 5, "nursing", "01234500012", "", "")
        log = {p["pin"]: p for p in db.get_patient_data_log()["patients"]}
        self.assertTrue(log["DUP-A-1"]["is_potential_duplicate"] and log["DUP-A-2"]["is_potential_duplicate"])
        db.clear_duplicate_alert(["DUP-A-1"])
        log = {p["pin"]: p for p in db.get_patient_data_log()["patients"]}
        self.assertFalse(log["DUP-A-1"]["is_potential_duplicate"])
        self.assertTrue(log["DUP-A-1"]["duplicate_alert_cleared"])
        self.assertTrue(log["DUP-A-2"]["is_potential_duplicate"])                                   # per patient
        pats = self._screen("patients")
        pats.refresh()
        self.assertTrue(any(r["pin"] == "DUP-A-1" and r["duplicate_alert_cleared"] for r in pats._all))
        pats.filter.setCurrentIndex(pats.filter.findData("duplicates"))
        pats._filter()
        pats.table.table.selectRow(next(i for i, r in enumerate(pats.table.rows) if r["pin"] == "DUP-A-2"))
        self.assertTrue(pats.clear_btn.isEnabled())
        pats._clear_alert()
        log = {p["pin"]: p for p in db.get_patient_data_log()["patients"]}
        self.assertFalse(log["DUP-A-2"]["is_potential_duplicate"])
        db.update_physio_patient("DUP-A-2", "DUP-A-2", "Duplicate Alert Person", 5, phone="01234500012", name_ar="")
        self.assertFalse({p["pin"]: p for p in db.get_patient_data_log()["patients"]}["DUP-A-2"]["is_potential_duplicate"])
        db.update_physio_patient("DUP-A-2", "DUP-A-2", "Duplicate  Alert Person ", 5, phone="01234500012", name_ar="")   # same signature
        db.add_physio_patient("DUP-A-3", "Duplicate Alert Person", 5, "nursing", "01234500013", "", "")                # a new look-alike
        log = {p["pin"]: p for p in db.get_patient_data_log()["patients"]}
        self.assertTrue(log["DUP-A-3"]["is_potential_duplicate"])
        db.restore_duplicate_alert(["DUP-A-1"])
        self.assertTrue({p["pin"]: p for p in db.get_patient_data_log()["patients"]}["DUP-A-1"]["is_potential_duplicate"])
        self.assertTrue(any(e["action"] == "clear_duplicate_alert" for e in __import__("db_core").query_audit_events(record_type="patient", limit=60)))

        # ---- Clinical SOP: every pathway is listed, and the search looks through all of them
        soptab = tools.sop
        self.assertEqual(set(soptab.chip_btns), {k for k, _n, _s in sop.PATHWAYS})
        self.assertGreaterEqual(len(soptab.chip_btns), 8)
        self.assertIn("reschedule", soptab.chip_btns)
        soptab.select("routine_visit")
        soptab.search.setText("")
        self.assertEqual(len(soptab.table.rows), len(sop.pathway("routine_visit")["steps"]))
        soptab.search.setText("sterile")
        hits = soptab.table.rows
        self.assertGreater(len({r["pathway_key"] for r in hits}), 1)                                 # found in several pathways
        soptab.all_box.setChecked(False)
        self.assertTrue(all(r["pathway_key"] == "routine_visit" for r in soptab.table.rows))
        soptab.all_box.setChecked(True)
        soptab.search.setText("")
        self.assertTrue(soptab.table.table.wordWrap())

        # ---- route map: load the day's visits, with distance labels on the legs
        d = {p.key: p for p in geo.district_points()}
        db.add_physio_patient("RT-SCH-1", "Route Schedule One", 5, "nursing", "01311111111", "Smouha", "")
        db.add_physio_patient("RT-SCH-2", "Route Schedule Two", 5, "physio", "01322222222", "Miami", "")
        db.add_physio_patient("RT-SCH-3", "Route Schedule Three", 5, "nursing", "01333333333", "East Coast", "")
        day = (datetime.date.today() + datetime.timedelta(days=40)).isoformat()
        staff_id = next(s["id"] for s in data.staff("nursing"))
        made = []
        for pin, svc, tm in (("RT-SCH-2", "physio", "13:00"), ("RT-SCH-1", "nursing", "09:30"), ("RT-SCH-3", "nursing", "10:00")):
            r = db.create_request({"patient_pin": pin, "service_type": svc, "status": "arranging", "assigned_staff_id": staff_id, "scheduled_at": day})
            conn = db.get_connection()
            with conn:
                conn.execute("UPDATE hc_requests SET scheduled_time = ? WHERE id = ?", (tm, r["id"]))
            conn.close()
            made.append(r["id"])
        found, missing = route_view.schedule_stops(day)
        self.assertEqual([p.key for _r, p, _pw in found], ["Smouha", "Miami"])                      # in visit-time order
        self.assertEqual([m["patient_pin"] for m in missing], ["RT-SCH-3"])                          # East Coast is not on the map
        self.assertEqual([pw for _r, _p, pw in found], ["routine_visit", "physiotherapy"])
        self.assertEqual(route_view.schedule_stops(day, "no-such-staff")[0], [])
        tab = tools.route
        tools.tabs.setCurrentWidget(tab)
        tab.model_box.setCurrentIndex(tab.model_box.findData("haversine"))
        tab.clear_stops()
        orig = route_view.ScheduleLoadDialog
        self.addCleanup(lambda: setattr(route_view, "ScheduleLoadDialog", orig))

        class _Stub:
            def __init__(self, parent):
                from PySide6.QtWidgets import QCheckBox, QComboBox
                from PySide6.QtCore import QDate
                from PySide6.QtWidgets import QDateEdit
                self.date = QDateEdit(QDate.fromString(day, "yyyy-MM-dd"))
                self.staff = QComboBox()
                self.staff.addItem("All", "")
                self.replace = QCheckBox()
                self.replace.setChecked(True)
                self.sort = QCheckBox()
                self.sort.setChecked(False)

            def exec(self):
                return True
        route_view.ScheduleLoadDialog = _Stub
        warns = []
        orig_warn = route_view.warn
        route_view.warn = lambda *a, **k: warns.append(a)
        self.addCleanup(lambda: setattr(route_view, "warn", orig_warn))
        tab.load_from_schedule()
        self.assertEqual([s.key for s in tab.stops], ["Smouha", "Miami"])
        self.assertEqual(tab.stop_procs, ["routine_visit", "physiotherapy"])
        self.assertEqual(len(tab.canvas.leg_notes), len(tab.plan.legs))
        self.assertIn("km", tab.canvas.leg_notes[0])
        self.assertIn("without a mapped district", tab.note.text())
        tab.canvas.grab()
        tab.clear_stops()

        # ---- tables: the columns share the width (the name column no longer swallows it all)
        table = DataTable([Column("a", "A", 100), Column("name", "Name", stretch=True), Column("b", "B", 100),
                           Column("c", "C", 100)], "x")
        table.resize(1400, 200)
        table.show()
        QTest.qWait(30)
        table._autofit()
        widths = [table.table.columnWidth(i) for i in range(4)]
        self.assertLess(max(widths) / min(widths), 2.2)                                              # proportional, no huge gap
        self.assertLessEqual(sum(widths), table.table.viewport().width())
        self.assertFalse(table.table.horizontalScrollBar().isVisible())
        table.table.setColumnWidth(0, 300)                                                           # a manual resize is kept
        table.resize(1300, 200)
        QTest.qWait(30)
        self.assertEqual(table.table.columnWidth(0), 300)
        table.close()

    def test_04v_street_map_tiles_math_cache_backoff_and_offline_fallback(self) -> None:
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtTest import QTest
        from native_ui import geo, tiles
        from native_ui.screens import route_view

        # tile maths (Web Mercator)
        self.assertEqual(tiles.tile_xy(0.0, 0.0, 1), (1.0, 1.0))
        lat, lon = tiles.tile_corner(0, 0, 1)
        self.assertAlmostEqual(lat, 85.0511, places=3)
        self.assertEqual(lon, -180.0)
        x, y = tiles.tile_xy(31.2, 29.92, 11)
        la, lo = tiles.tile_corner(int(x), int(y), 11)
        self.assertGreaterEqual(la, 31.2)
        self.assertLessEqual(lo, 29.92)
        self.assertLess(tiles.zoom_for(500), tiles.zoom_for(5000))
        self.assertEqual((tiles.zoom_for(0), tiles.zoom_for(1e9)), (tiles.MIN_ZOOM, tiles.MAX_ZOOM))

        # the tile layer: fetch in the background, cache on disk, back off after a failure (no network used here)
        png = QBuffer()
        png.open(QIODevice.WriteOnly)
        img = QImage(256, 256, QImage.Format_RGB32)
        img.fill(QColor("#aad3df"))
        img.save(png, "PNG")
        calls = []
        real_fetch = tiles.fetch
        self.addCleanup(lambda: setattr(tiles, "fetch", real_fetch))

        def fake_fetch(z, xx, yy, timeout=6.0):
            calls.append((z, xx, yy))
            if (xx, yy) == (999, 999):
                raise OSError("offline")
            return bytes(png.data())
        tiles.fetch = fake_fetch
        layer = tiles.TileLayer()
        layer.enabled = True
        self.addCleanup(layer.shutdown)
        self.assertIsNone(layer.get(9, 400, 400))
        for _ in range(40):
            QTest.qWait(50)
            if layer.get(9, 400, 400) is not None:
                break
        self.assertIsNotNone(layer.get(9, 400, 400))
        self.assertTrue(os.path.exists(tiles.cache_path(9, 400, 400)))
        n = len(calls)
        layer.get(9, 400, 400)
        self.assertEqual(len(calls), n)                                   # served from the cache, not fetched again
        self.assertIsNone(layer.get(9, 999, 999))                         # a failing tile: tried once, then left alone
        QTest.qWait(300)
        layer.get(9, 999, 999)
        QTest.qWait(300)
        self.assertEqual(calls.count((9, 999, 999)), 1)
        self.assertIn((9, 999, 999), layer._failed)
        layer.enabled = False                                             # switched off: nothing new is requested
        before = len(calls)
        layer.get(9, 401, 401)
        QTest.qWait(200)
        self.assertEqual(len(calls), before)

        # the map canvas: the street map only appears when tiles exist; the plain grid is the fallback; the switch works
        tools = self._screen("tools")
        tab = tools.route
        tools.tabs.setCurrentWidget(tab)
        cv = tab.canvas
        cv.resize(800, 400)
        cv.tiles.enabled = False
        cv.grab()
        self.assertFalse(cv._tiles_shown)                                 # nothing cached and fetching off: grid only
        cv.tiles = layer
        layer.enabled = False
        cv.grab()
        tab.street.setChecked(False)
        self.assertFalse(cv.use_tiles)
        tab.street.setChecked(True)
        self.assertTrue(cv.use_tiles)
        d = {p.key: p for p in geo.district_points()}
        tab.clear_stops()
        for name in ("Smouha", "Miami"):
            tab.add_stop(d[name])
        cv.grab()
        tab.clear_stops()
        # whole-city view around the base: far outliers do not shrink the map
        lat0, lat1, lon0, lon1 = cv._bounds()
        self.assertLess(lat1 - lat0, 0.5)
        self.assertLess(lon1 - lon0, 0.7)

    def test_04w_clinician_lists_include_every_staff_member(self) -> None:
        from native_ui.dialogs import staff_combo
        conn = db.get_connection()
        with conn:
            conn.execute("INSERT OR REPLACE INTO hc_staff_master (id, name, position, service_type) VALUES ('ZZ-ER-1', 'Zzmoawad Emergency Nurse', 'ER Nurse', 'emergency')")
            conn.execute("INSERT OR REPLACE INTO clinical_staff (id, name, service_type, role_title) VALUES ('ZZ-CS-1', 'Zzmoawad Only In Clinical', 'nursing', 'Charge Nurse')")
        conn.close()
        combo = staff_combo("nursing")
        ids = [combo.itemData(i) for i in range(combo.count())]
        self.assertIn("ZZ-ER-1", ids)                                  # another service's staff are still selectable
        self.assertIn("ZZ-CS-1", ids)                                  # not in the master list, but in the clinical staff table
        labels = [combo.itemText(i) for i in range(combo.count())]
        self.assertTrue(any("Zzmoawad Emergency Nurse" in t and "(" in t for t in labels))
        self.assertLess(ids.index("ZZ-CS-1"), ids.index("ZZ-ER-1"))   # the visit's own service comes first
        self.assertFalse(any("UNASSIGNED" in str(i).upper() for i in ids))
        tools = self._screen("tools")
        tools.tabs.setCurrentWidget(tools.staff)
        tools.staff.refresh()
        shown = [r["id"] for r in tools.staff.table.rows]
        self.assertIn("ZZ-CS-1", shown)
        self.assertIn("ZZ-ER-1", shown)
        # searching for a clinician (Ctrl+K) finds them, also those only in the clinical staff table, and shows them
        from native_ui import search
        idx = search.Index()
        hits = search.search(idx, "zzmoawad")
        self.assertEqual({h.target["id"] for h in hits if h.kind == "staff"}, {"ZZ-ER-1", "ZZ-CS-1"})
        hit = next(h for h in hits if h.target.get("id") == "ZZ-CS-1")
        self.win.go_to(hit)
        self.assertIs(self.win.stack.currentWidget(), tools)
        self.assertEqual(tools.tabs.currentWidget(), tools.staff)
        self.assertEqual([r["id"] for r in tools.staff.table.rows], ["ZZ-CS-1"])
        self.assertTrue(self.win.details.isVisible())
        self.assertEqual(self.win.details._current[0], "clinician")
        from PySide6.QtWidgets import QLabel
        self.assertIn("Zzmoawad Only In Clinical", " ".join(l.text() for l in self.win.details.body.findChildren(QLabel)))
        self.win.details.close_panel()

    def test_04x_route_map_deep_fixes_ordering_cache_same_place_lateness_and_labels(self) -> None:
        import random
        import alexandria_router
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLabel
        from native_ui import geo

        hub = geo.hub_points()[0]
        pts = geo.district_points()
        d = {p.key: p for p in pts}
        # ---- ordering: 2-opt never makes the route longer than nearest-neighbour, and knows about the trip home
        random.seed(7)
        for _ in range(15):
            sample = random.sample(pts, 7)
            nn_len = geo.route_length(hub, self._nn(hub, sample), "haversine", True)
            best = geo.shortest_order(hub, sample, "haversine", True)
            self.assertEqual({p.key for p in best}, {p.key for p in sample})
            self.assertLessEqual(geo.route_length(hub, best, "haversine", True), nn_len + 1e-6)
        # ---- patient districts that are written differently still land on the map
        self.assertEqual(geo.match_district("Agami").key, "Agami")
        self.assertEqual(geo.match_district("sidi  gaber").key, "Sidi_Gaber")
        self.assertEqual(geo.match_district("Bitash").key, "Agami")
        self.assertIsNone(geo.match_district("East Coast"))
        self.assertIsNone(geo.match_district(""))
        # ---- two visits in the same district: no driving between them
        same = geo.leg("corridor", d["Smouha"], d["Smouha"])
        self.assertEqual((same.distance_m, same.source), (0.0, "Same place"))

        # ---- OSRM is asked once per leg; changing visit times does not ask again
        calls = []
        orig = alexandria_router.get_road_route_directions
        self.addCleanup(lambda: setattr(alexandria_router, "get_road_route_directions", orig))

        def fake(a, b, c, dd, timeout_sec=3.0):
            calls.append((a, b, c, dd))
            return {"source": "osrm_driving_network", "distance_m": 5000.0, "coordinates": [[a, b], [c, dd]]}
        alexandria_router.get_road_route_directions = fake
        geo._LEG_CACHE.clear()
        tools = self._screen("tools")
        tab = tools.route
        tools.tabs.setCurrentWidget(tab)
        tab.clear_stops()
        tab.round_trip.setChecked(False)
        tab.model_box.setCurrentIndex(tab.model_box.findData("osrm"))
        tab.add_stop(d["Smouha"], {"patient": "Patient A", "appt": "08:00"})
        tab.add_stop(d["Smouha"], {"patient": "Patient B", "appt": "23:00"})
        for _ in range(100):
            if tab._worker is None:
                break
            tab._worker.wait(100)
            _APP.processEvents()
        first = len(calls)
        self.assertGreaterEqual(first, 1)
        tab.minutes.setValue(45)
        tab.start_time.setTime(tab.start_time.time().fromString("07:00", "HH:mm"))
        tab.prep.setChecked(True)
        tab.prep.setChecked(False)
        self.assertEqual(len(calls), first)                       # cached legs: no new network calls
        self.assertIsNone(tab._worker)
        self.assertFalse(geo.plan_needs_network(tab.current_hub(), tab.stops, "osrm", False))

        # ---- lateness against the appointment time, patient names, finish label
        tab.start_time.setTime(tab.start_time.time().fromString("09:00", "HH:mm"))
        self.assertIn(0, tab.canvas.late)                         # appointment 08:00, arriving after 09:00
        self.assertNotIn(1, tab.canvas.late)
        self.assertTrue(tab.legs.rows[0]["late"])
        self.assertEqual(tab.legs.rows[0]["appt"], "08:00")
        self.assertIn("after the appointment", tab.note.text())
        self.assertEqual(tab.stop_table.rows[0]["label"], "Patient A · Smouha")
        self.assertEqual(tab.canvas.stop_names, ["Patient A", "Patient B"])
        cap = tab.k_end.findChild(QLabel, "kpiLabel")
        self.assertEqual(cap.text(), "Last visit ends")
        tab.round_trip.setChecked(True)
        self.assertEqual(cap.text(), "Back at base")
        tab.round_trip.setChecked(False)

        # ---- the two markers in one district are spread apart, so both can be clicked
        tab.model_box.setCurrentIndex(tab.model_box.findData("haversine"))
        tab.canvas.resize(800, 400)
        tab.canvas.grab()
        p0 = next(pt for pt, _p, k in tab.canvas._hits if k == "stop:0")
        p1 = next(pt for pt, _p, k in tab.canvas._hits if k == "stop:1")
        self.assertGreater(abs(p0.x() - p1.x()) + abs(p0.y() - p1.y()), 10)

        # ---- order by appointment time, and leave the base just in time for the first one
        tab.add_stop(d["Miami"], {"patient": "Patient C", "appt": "07:30"})
        tab.order_by_appointment()
        self.assertEqual([i.get("patient") for i in tab.stop_info], ["Patient C", "Patient A", "Patient B"])
        tab.fit_start_to_first_appointment()
        first = tab.timetable["rows"][0]
        self.assertLessEqual(abs(first["arrive_min"] - (7 * 60 + 30)), 1.0)     # arrives at 07:30 (or as close as 06:00 allows)
        tab.remove_stop(0)
        # ---- Delete removes the selected stop, and the patient goes with it
        tab.stop_table.table.selectRow(0)
        tab.stop_table.table.setFocus()
        QTest.keyClick(tab.stop_table.table, Qt.Key_Delete)
        self.assertEqual([i.get("patient") for i in tab.stop_info], ["Patient B"])
        tab.clear_stops()
        self.assertEqual(tab.stop_info, [])
        geo._LEG_CACHE.clear()

    @staticmethod
    def _nn(hub, stops):
        from native_ui import geo
        order, rest, cur = [], list(stops), hub
        while rest:
            b = min(rest, key=lambda p: geo.haversine_m(cur, p))
            rest.remove(b)
            order.append(b)
            cur = b
        return order

    def test_04x_click_through_request_to_done_with_real_mouse_and_keyboard(self) -> None:
        """A request goes from intake to Done driven only by clicks and key presses on the real widgets."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtWidgets import QLabel
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPushButton

        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        win = self.win
        win.resize(1500, 950)
        db.add_physio_patient("CLK-1", "Click Through Patient", 5, "nursing", "01088887777", "Smouha", "")
        popped = []

        def close_modal():                       # an unexpected dialog must fail the test, never hang it
            m = QApplication.activeModalWidget()
            if m is not None:
                popped.append(m.windowTitle() + ": " + " ".join(l.text() for l in m.findChildren(QLabel)))
                m.reject() if hasattr(m, "reject") else m.close()
        guard = QTimer()
        guard.timeout.connect(close_modal)
        guard.start(500)
        self.addCleanup(guard.stop)

        def button(screen, text):
            found = [b for b in screen.findChildren(QPushButton) if b.text() == text and b.isVisibleTo(screen)]
            return next((b for b in found if b.objectName() == "primary"), found[0])   # the main action when two share a name

        def click_row(table, row):
            table.table.scrollToItem(table.table.item(row, 0))
            rect = table.table.visualItemRect(table.table.item(row, 0))
            QTest.mouseClick(table.table.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())

        # 1. Requests: pick the patient by typing the mobile, tick a service with the keyboard, send to arrangement
        QTest.mouseClick(win.nav["requests"], Qt.LeftButton)
        req = self._screen("requests")
        self.assertIs(win.stack.currentWidget(), req)
        req.refresh()
        req.patient.lineEdit().clear()
        QTest.keyClicks(req.patient.lineEdit(), "01088887777")
        QTest.keyClick(req.patient.lineEdit(), Qt.Key_Return)
        QTest.qWait(300)
        self.assertEqual(req._patient_pin(), "CLK-1")
        self.assertTrue(req.patient_card.isVisibleTo(req))
        req.tariff.setFocus()
        req.tariff.setCurrentCell(0, 0)
        QTest.keyClick(req.tariff, Qt.Key_Space)
        if req.tariff.item(0, 0).checkState() != Qt.Checked:          # some styles toggle on click instead
            rect = req.tariff.visualItemRect(req.tariff.item(0, 0))
            QTest.mouseClick(req.tariff.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(rect.left() + 10, rect.center().y()))
        self.assertEqual(req.tariff.item(0, 0).checkState(), Qt.Checked)
        before = {r["id"] for r in data.requests("arranging")}
        self.assertEqual(req.form_send_btn.text(), "Send to arrangement")
        QTest.mouseClick(req.form_send_btn, Qt.LeftButton)
        new_ids = {r["id"] for r in data.requests("arranging")} - before
        self.assertEqual(popped, [])
        self.assertEqual(len(new_ids), 1)
        rid = new_ids.pop()
        self.assertEqual(db.get_request(rid)["patient_pin"], "CLK-1")

        # 2. Arrangement: the request is listed; give it what Done needs, select it with the mouse, click Mark done
        db.update_request(rid, {"assigned_staff_id": next(s["id"] for s in data.staff("nursing")),
                                "scheduled_at": "2026-11-10", "receipt_number": "CLK-R-1"})
        QTest.mouseClick(win.nav["arrangement"], Qt.LeftButton)
        arr = self._screen("arrangement")
        self.assertIs(win.stack.currentWidget(), arr)
        arr.search.setText("CLK-1")
        arr.refresh()
        row = next(i for i, r in enumerate(arr.table.rows) if r["id"] == rid)
        click_row(arr.table, row)
        self.assertEqual(arr.table.selected_row()["id"], rid)
        QTest.mouseClick(button(arr, "Mark done"), Qt.LeftButton)
        self.assertEqual(popped, [])
        self.assertEqual(db.get_request(rid)["status"], "done")
        arr.search.setText("")

        # 3. Completed Visits shows it; clicking the patient name opens the details panel
        QTest.mouseClick(win.nav["completed"], Qt.LeftButton)
        comp = self._screen("completed")
        comp.show_search("CLK-1")
        comp.refresh()
        row = next(i for i, r in enumerate(comp.table.rows) if r["id"] == rid)
        col = [c.key for c in comp.table.columns].index("patient_name")
        comp.table.table.scrollToItem(comp.table.table.item(row, col))
        rect = comp.table.table.visualItemRect(comp.table.table.item(row, col))
        QTest.mouseClick(comp.table.table.viewport(), Qt.LeftButton, Qt.NoModifier, rect.center())
        QTest.qWait(80)
        self.assertTrue(win.details.isVisible())
        self.assertEqual(win.details._current[0], "patient")
        win.activateWindow()
        QTest.qWait(30)
        esc = next(act for act in win.actions() if act.shortcut().toString() == "Esc")
        esc.trigger()                                                 # the Esc shortcut closes the panel
        QTest.qWait(30)
        self.assertFalse(win.details.isVisible())
        comp.show_search("")
        win.show_screen(0)

    def test_04y_catalogue_receipt_triggers_bell_and_arabic_staff_names(self) -> None:
        import datetime
        import sqlite3
        import db_core
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        import check_translations
        from native_ui import alerts, i18n, staff_import, translit

        # one translation catalogue, valid and loaded
        self.assertEqual(check_translations.problems(), [])
        self.assertEqual(i18n.AR.get("Dashboard"), "لوحة المعلومات")
        self.assertTrue(i18n.TEMPLATES)

        # the receipt rule is enforced by the database itself
        db.add_physio_patient("TRG-1", "Trigger One", 5, "nursing", "01011110001", "", "")
        db.add_physio_patient("TRG-2", "Trigger Two", 5, "nursing", "01011110002", "", "")
        ins = ("INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, created_at, service_type, "
               "receipt_number) VALUES (?, 'x', '2026-11-01', '2026-11-01', 0, 'nursing', ?)")
        conn = db.get_connection()
        try:
            with conn:
                conn.execute(ins, ("TRG-1", "TRG-R-1"))
                conn.execute(ins, ("TRG-1", "TRG-R-1"))  # exact repeat after the cleanup test
                conn.execute(ins, ("TRG-1", " trg-r-1"))            # same patient: allowed (several services, one receipt)
                conn.execute(ins, ("TRG-2", "Inpatient Bill"))
                conn.execute(ins, ("TRG-1", "Inpatient Bill"))      # the label is exempt
            with self.assertRaises(sqlite3.IntegrityError):
                with conn:
                    conn.execute(ins, ("TRG-2", "TRG-R-1"))
            with self.assertRaises(sqlite3.IntegrityError):
                with conn:
                    conn.execute("UPDATE clinical_visits SET receipt_number = 'TRG-R-1' WHERE patient_pin = 'TRG-2'")
        finally:
            conn.close()
        db.merge_physio_patients(["TRG-1"], "TRG-2")                 # moving a patient's visits together is fine

        # notification bell: overdue request, near-target package, backup age
        old = db.create_request({"patient_pin": "TRG-2", "service_type": "nursing", "status": "arranging",
                                 "scheduled_at": (datetime.date.today() - datetime.timedelta(days=3)).isoformat()})
        found = alerts.collect()
        self.assertTrue(any(a.kind == "overdue" and a.target.get("request") == old["id"] for a in found))
        age = alerts.backup_age_hours()
        self.assertTrue(age is None or age >= 0)
        later = alerts.collect(now=datetime.datetime.now() + datetime.timedelta(days=10))
        self.assertTrue(any(a.kind == "backup" for a in later))
        win = self.win
        win.refresh_alerts()
        self.assertNotEqual(win.bell_btn.text(), "")
        win.open_alert(next(a for a in win._alerts if a.kind == "overdue" and a.target.get("request") == old["id"]))
        self.assertIs(win.stack.currentWidget(), self._screen("arrangement"))
        self.assertEqual(win.details._current[1], old["id"])
        win.details.close_panel()
        win.open_alert(alerts.Alert("backup", "x"))
        tools = self._screen("tools")
        self.assertEqual(tools.tabs.currentWidget(), tools.backups)
        n_backups = len(db.list_database_backups())
        orig = alerts.backup_age_hours
        alerts.backup_age_hours = lambda now=None: 30.0
        self.addCleanup(lambda: setattr(alerts, "backup_age_hours", orig))
        win._auto_backup()                                            # open for more than a day: a backup is made
        self.assertGreater(len(db.list_database_backups()), n_backups)
        alerts.backup_age_hours = orig
        win.show_screen(0)

        # Arabic staff names: filled where missing, never where typed by hand
        conn = db.get_connection()
        with conn:
            conn.execute("INSERT OR REPLACE INTO hc_staff_master (id, name, position, service_type, arabic_name) "
                         "VALUES ('AR-1', 'Sara Ahmed Abdel Rahman', 'Nurse', 'nursing', '')")
            conn.execute("INSERT OR REPLACE INTO hc_staff_master (id, name, position, service_type, arabic_name) "
                         "VALUES ('AR-2', 'Mona Ali', 'Nurse', 'nursing', 'منى (يدوي)')")
        conn.close()
        res = staff_import.fill_missing_arabic_names()
        self.assertGreaterEqual(res["filled"], 1)
        conn = db.get_connection()
        a1 = conn.execute("SELECT arabic_name FROM hc_staff_master WHERE id = 'AR-1'").fetchone()[0]
        a2 = conn.execute("SELECT arabic_name FROM hc_staff_master WHERE id = 'AR-2'").fetchone()[0]
        conn.close()
        self.assertEqual(a1, "سارة أحمد عبد الرحمن")
        self.assertEqual(a2, "منى (يدوي)")
        self.assertEqual(staff_import.fill_missing_arabic_names()["filled"], 0)
        self.assertEqual(translit.to_arabic("Rania Moussad"), "رانيا موسد")       # doubled letters written once
        self.assertEqual(translit.to_arabic("Esraa El Naqeb"), "إسراء النقب")     # "El" + unknown word

    def test_04z_long_lists_page_and_sort_whole_list_dashboard_cache(self) -> None:
        import time
        from native_ui.widgets import Column, DataTable
        t = DataTable([Column("n", "N", 60, "right"), Column("name", "Name", stretch=True)], "x")
        rows = [{"n": i, "name": f"row {i:04d}"} for i in range(1234)]
        t.set_rows(rows)
        self.assertEqual(len(t.rows), 1234)                       # all data is kept
        self.assertEqual(t.table.rowCount(), DataTable.PAGE_SIZE)  # but only one page of cells is created
        self.assertTrue(t.more_btn.isVisibleTo(t))
        self.assertIn("1234", t.more_btn.text())
        t.show_more()
        self.assertEqual(t.table.rowCount(), 1000)
        t.show_more()
        self.assertEqual(t.table.rowCount(), 1234)
        self.assertFalse(t.more_btn.isVisibleTo(t))
        t._header_clicked(0)                                       # sorting a paged list sorts the whole list
        t._header_clicked(0)
        self.assertEqual(t.rows[0]["n"], 1233)
        self.assertEqual(t.table.item(0, 0).text(), "1233")
        t.table.selectRow(0)
        self.assertEqual(t.selected_row()["n"], 1233)
        short = DataTable([Column("n", "N", 60)], "x")
        short.set_rows([{"n": 1}, {"n": 2}])
        self.assertTrue(short.table.isSortingEnabled())
        self.assertFalse(short.more_btn.isVisibleTo(short))

        dash = self._screen("dashboard")
        dash.invalidate_cache()
        t0 = time.perf_counter()
        dash.refresh()
        first = time.perf_counter() - t0
        t0 = time.perf_counter()
        dash.refresh()
        second = time.perf_counter() - t0
        self.assertEqual(len(dash._cache), 1)
        self.assertLessEqual(second, first + 0.05)                 # the second refresh reuses the queries
        self.win.refresh_all()                                     # any change elsewhere empties the cache
        self.assertEqual(getattr(dash, "_cache", {}) and len(dash._cache) <= 1, True)

    def test_05a_security_failed_sign_ins_audited_action_filter_backup_banner_no_web_server_in_exe(self) -> None:
        import db_core
        from native_ui import alerts
        # every sign-in attempt is audited, never with the password
        security_auth.authenticate_user("nobody-here", "Wrong#Pass12345")
        ev = db_core.query_audit_events(record_type="auth", action="login_failed", limit=20)
        self.assertTrue(any(e["record_id"] == "nobody-here" for e in ev))
        self.assertFalse(any("Wrong#Pass" in str(e) for e in ev))
        # the audit tab filters by action
        tools = self._screen("tools")
        tools.tabs.setCurrentWidget(tools.audit)
        tools.audit.refresh()
        i = tools.audit.action.findData("login_failed")
        self.assertGreaterEqual(i, 0)
        tools.audit.action.setCurrentIndex(i)
        tools.audit.refresh()
        self.assertTrue(tools.audit.table.rows)
        self.assertTrue(all(r["action"] == "login_failed" for r in tools.audit.table.rows))
        tools.audit.action.setCurrentIndex(0)
        # the Dashboard warns when the newest backup is too old (or missing)
        dash = self._screen("dashboard")
        orig = alerts.backup_age_hours
        self.addCleanup(lambda: setattr(alerts, "backup_age_hours", orig))
        alerts.backup_age_hours = lambda now=None: 100.0
        dash._backup_banner()
        self.assertTrue(dash.backup_banner.isVisibleTo(dash))
        self.assertIn("4 day(s)", dash.backup_banner.text())
        alerts.backup_age_hours = lambda now=None: 1.0
        dash._backup_banner()
        self.assertFalse(dash.backup_banner.isVisibleTo(dash))
        # the packaged app leaves the old web server and AI modules out
        spec = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "HomeCarePortal.spec"), encoding="utf-8").read()
        for mod in ("'web_app'", "'ai_service'", "'uvicorn'", "'starlette'"):
            self.assertIn(mod, spec)

    def test_04j_patient_merge_hub_filters_preview_backup_audit_and_atomic_merge(self) -> None:
        import db_core
        from native_ui.screens import patients as pat_mod
        from native_ui.screens.patients import MergeDialog, suggest_target

        # Three records: a real PIN, a WhatsApp temp PIN for the same person, and an unrelated patient.
        db.add_physio_patient("MRG-A", "Merge Person Test", 5, "physio", "01012345678", "", "")
        db.add_physio_patient("WA-MRG-B", "Merge Person Test", 0, "physio", "", "Smouha", "شخص للدمج")
        db.add_physio_patient("MRG-C", "Someone Else Entirely", 5)
        conn = db.get_connection()
        try:
            with conn:
                for pin, n in (("MRG-A", 2), ("WA-MRG-B", 3)):
                    for i in range(n):
                        cur = conn.execute(
                            "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, "
                            "service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, "
                            "remaining_amount, duty_status) VALUES (?, '', ?, ?, '', 0, 'nursing', ?, 'EGHOC-0089', 'Visit', 100, "
                            "'Cash', 100, 0, 'On Duty')",
                            (pin, f"2026-10-0{i + 1}", f"2026-10-0{i + 1}", f"MRG-RCPT-{pin}-{i}"))
                        db_core.sync_visit_to_request(conn, cur.lastrowid)
        finally:
            conn.close()

        screen = self._screen("patients")
        screen.refresh()
        # registry hints: same normalised name flags both records, the third is not flagged
        by_pin = {p["pin"]: p for p in screen._all}
        self.assertTrue(by_pin["MRG-A"]["is_potential_duplicate"] and by_pin["WA-MRG-B"]["is_potential_duplicate"])
        self.assertFalse(by_pin["MRG-C"]["is_potential_duplicate"])
        self.assertTrue(by_pin["WA-MRG-B"]["is_temp_pin"] and not by_pin["MRG-A"]["is_temp_pin"])
        self.assertEqual((by_pin["MRG-A"]["visits_count"], by_pin["WA-MRG-B"]["visits_count"]), (2, 3))

        # filters
        screen.filter.setCurrentIndex(screen.filter.findData("duplicates"))
        self.assertTrue({"MRG-A", "WA-MRG-B"} <= {r["pin"] for r in screen.table.rows})
        self.assertNotIn("MRG-C", {r["pin"] for r in screen.table.rows})
        screen.filter.setCurrentIndex(screen.filter.findData("temp"))
        self.assertTrue(all(r["is_temp_pin"] for r in screen.table.rows))
        screen.filter.setCurrentIndex(screen.filter.findData("requests"))
        self.assertTrue(all(r["requests_count"] > 0 for r in screen.table.rows))
        screen.filter.setCurrentIndex(0)
        screen.search.setText("Merge Person")
        self.assertEqual({r["pin"] for r in screen.table.rows}, {"MRG-A", "WA-MRG-B"})

        # the merge button needs two or more selected rows
        self.assertFalse(screen.merge_btn.isEnabled())
        screen.table.table.selectRow(0)
        self.assertFalse(screen.merge_btn.isEnabled())
        screen.table.table.selectAll()
        self.assertTrue(screen.merge_btn.isEnabled())

        # the dialog proposes keeping the real PIN even though the temp PIN has more visits
        rows = [by_pin["MRG-A"], by_pin["WA-MRG-B"]]
        self.assertEqual(suggest_target(rows)["pin"], "MRG-A")
        dlg = MergeDialog(self.win, rows)
        self.assertEqual((dlg.target_pin(), dlg.source_pins()), ("MRG-A", ["WA-MRG-B"]))
        self.assertIn("3 visit(s)", dlg.result_label.text())
        dlg.keep.setCurrentIndex(dlg.keep.findData("WA-MRG-B"))
        self.assertEqual(dlg.source_pins(), ["MRG-A"])
        dlg.keep.setCurrentIndex(dlg.keep.findData("MRG-A"))

        # guarded failures change nothing and make no backup
        backups_before = len(db.list_database_backups())
        with self.assertRaises(ValueError):
            db.merge_physio_patients(["WA-MRG-B"], "NO-SUCH-TARGET")
        with self.assertRaises(ValueError):
            db.merge_physio_patients([], "MRG-A")
        with self.assertRaises(ValueError):
            db.merge_physio_patients(["MRG-A"], "MRG-A")
        self.assertEqual(len(db.list_database_backups()), backups_before)
        self.assertEqual(len(db.get_connection().execute(
            "SELECT 1 FROM clinical_patients WHERE pin IN ('MRG-A','WA-MRG-B')").fetchall()), 2)

        # merge through the screen
        orig_dialog_exec, orig_confirm = MergeDialog.exec, pat_mod.confirm
        self.addCleanup(lambda: setattr(MergeDialog, "exec", orig_dialog_exec))
        self.addCleanup(lambda: setattr(pat_mod, "confirm", orig_confirm))
        MergeDialog.exec = lambda self_: 1  # accept with the suggested target
        pat_mod.confirm = lambda *a, **k: True
        with _Quiet() as q:
            screen._merge()
            self.assertTrue(any("Merge complete" in m for m in q.shown), q.shown)

        conn = db.get_connection()
        try:
            self.assertIsNone(conn.execute("SELECT 1 FROM clinical_patients WHERE pin='WA-MRG-B'").fetchone())
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clinical_visits WHERE patient_pin='MRG-A'").fetchone()[0], 5)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clinical_visits WHERE patient_pin='WA-MRG-B'").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM hc_requests WHERE patient_pin='MRG-A'").fetchone()[0], 5)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM hc_requests WHERE patient_pin='WA-MRG-B'").fetchone()[0], 0)
            kept = dict(conn.execute("SELECT name, name_ar, phone, district, target_sessions FROM clinical_patients "
                                     "WHERE pin='MRG-A'").fetchone())
            # kept record's own data wins; blanks are filled from the merged record
            self.assertEqual(kept["phone"], "01012345678")
            self.assertEqual(kept["district"], "Smouha")
            self.assertEqual(kept["name_ar"], "شخص للدمج")
            self.assertEqual(kept["target_sessions"], 5)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM hc_request_events WHERE event_type='PATIENT_MERGED'").fetchone()[0] >= 3, True)
        finally:
            conn.close()
        self.assertEqual(len(db.list_database_backups()), backups_before + 1)
        from native_ui.screens.tools import backup_reason
        self.assertTrue(any(backup_reason(b["filename"]) == "pre merge" for b in db.list_database_backups()))
        events = db_core.query_audit_events(record_type="patient", limit=10)
        self.assertTrue(any(e["action"] == "merge" and e["record_id"] == "MRG-A" for e in events))
        screen.refresh()
        self.assertNotIn("WA-MRG-B", {p["pin"] for p in screen._all})
        screen.search.setText("")

    def test_04z_combine_same_day_visits(self) -> None:
        """Two same-day shifts become one visit + one request with both staff; money and shift count unchanged."""
        import db_core
        import visit_combine
        conn = db_core.get_connection()
        with conn:
            conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('CMB-1', 'Zz Combine Patient')")
            for day, staff in (("2026-11-01", "101017"), ("2026-11-01", "101038"), ("2026-11-02", "101017")):
                cur = conn.execute(
                    "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, "
                    "service_type, service_code, service_name, amount, amount_paid, remaining_amount, receipt_number) "
                    "VALUES ('CMB-1', ?, ?, '', '', 0, 'extended', 'EGHOC-0062', 'Nurse aid', 855.71, 855.71, 0, "
                    "'Inpatient Bill')", (staff, day))
                db_core.sync_visit_to_request(conn, cur.lastrowid)
            before = conn.execute("SELECT COUNT(*), SUM(amount) FROM clinical_visits WHERE patient_pin = 'CMB-1'").fetchone()
        conn.close()
        groups = visit_combine.same_day_groups("CMB-1")
        self.assertEqual([g["visit_date"] for g in groups], ["2026-11-01"])
        res = visit_combine.combine_visits(groups[0]["visit_ids"])
        self.assertEqual(res["units"], 2)
        self.assertEqual(res["staff"], ["101038"])
        self.assertTrue(res["backup"])
        db_core.reconcile_multi_visit_packages()
        conn = db_core.get_connection()
        try:
            after = conn.execute("SELECT COUNT(*), ROUND(SUM(amount), 2), SUM(units) FROM clinical_visits "
                                 "WHERE patient_pin = 'CMB-1'").fetchone()
            self.assertEqual(after[0], 2)
            self.assertAlmostEqual(after[1], round(before[1], 2), places=2)
            self.assertEqual(after[2], 3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM hc_requests WHERE patient_pin = 'CMB-1'").fetchone()[0], 2)
            qty = conn.execute("SELECT qty FROM hc_request_items WHERE request_id = ?", (res["request_id"],)).fetchone()[0]
            self.assertEqual(qty, 2)
        finally:
            conn.close()
        with self.assertRaises(ValueError):
            visit_combine.combine_visits([res["visit_id"]])
        rows = [r for r in data.requests("done", "extended", "CMB-1") if r["id"] == res["request_id"]]
        self.assertEqual([s["id"] for s in rows[0]["additional_staff_list"]], ["101038"])
        self.assertIn("2 shifts", rows[0]["service_detail"])
        self.assertIn("Nurse aid 8h", rows[0]["service_detail"])
        self.assertEqual(data.service_detail("EGHOC-0089 + EGHOC-0103"),
                         "Nursing Procedures  ·  Short Nursing Visit (2 Hours) + IV Fluid Infusion Bottle")
        self.assertEqual(visit_combine.same_day_groups("CMB-1"), [])
        # every staff member is shown wherever the visit is listed
        import details_queries
        names = data.with_all_staff([{"staff_name": "A", "additional_staff_ids": '["101038"]'}])[0]["all_staff"]
        self.assertTrue(names.startswith("A + ") and "101038" not in names)
        vrow = [v for v in details_queries._q(details_queries.VISIT_SQL + " WHERE v.id = ?", (res["visit_id"],))][0]
        self.assertIn(" + ", data.all_staff(vrow["staff_name"], vrow))
        # visits at different times of the same day are separate visits: never offered, refused when asked
        conn = db_core.get_connection()
        with conn:
            ids = []
            for t in ("08:00", "20:00"):
                cur = conn.execute(
                    "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, "
                    "service_type, service_code, service_name, amount, amount_paid, remaining_amount) "
                    "VALUES ('CMB-1', '101017', '2026-11-05', '', '', 0, 'nursing', 'EGHOC-0097', 'BP', 145, 145, 0)")
                rid = db_core.sync_visit_to_request(conn, cur.lastrowid)
                conn.execute("UPDATE hc_requests SET scheduled_time = ? WHERE id = ?", (t, rid))
                ids.append(cur.lastrowid)
        conn.close()
        self.assertEqual(visit_combine.same_day_groups("CMB-1"), [])
        with self.assertRaises(ValueError):
            visit_combine.combine_visits(ids, backup=False)

    def test_04zb_completed_visits_edit_and_delete(self) -> None:
        """Completed Visits: Edit (other staff, amount keeps a settled visit settled) and Delete (backup + audit)."""
        import db_core
        from native_ui.dialogs import EditRequestDialog
        conn = db_core.get_connection()
        with conn:
            conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('CED-1', 'Zz Edit Delete Patient')")
            vids = []
            for day in ("2026-11-03", "2026-11-04"):
                cur = conn.execute(
                    "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, "
                    "service_type, service_code, service_name, amount, amount_paid, remaining_amount) "
                    "VALUES ('CED-1', '101017', ?, '', '', 0, 'nursing', 'EGHOC-0089', 'Short', 1090, 1090, 0)", (day,))
                vids.append(cur.lastrowid)
                db_core.sync_visit_to_request(conn, cur.lastrowid)
        conn.close()
        win = MainWindow()
        scr = next(s for k, _l, s in win.screens if k == "completed")
        scr.tabs.setCurrentIndex(0)
        scr.search.setText("CED-1")
        scr.refresh()
        self.assertEqual(len(scr._rows), 2)
        # edit: other staff + a new amount on a settled visit
        rid = next(r["id"] for r in scr._rows if r["visit_id"] == vids[0])
        full = {**next(r for r in scr._rows if r["id"] == rid), **(db.get_request(rid) or {})}
        dlg = EditRequestDialog(None, full)
        dlg.extra_ids.append("101038")
        dlg.amount.setValue(1200)
        self.assertIn("101038", dlg.values()["additional_staff_ids"])
        dlg.accept()
        conn = db_core.get_connection()
        try:
            v = conn.execute("SELECT amount, amount_paid, remaining_amount, additional_staff_ids FROM clinical_visits "
                             "WHERE id = ?", (vids[0],)).fetchone()
        finally:
            conn.close()
        self.assertEqual((v[0], v[1], v[2]), (1200, 1200, 0))
        self.assertIn("101038", v[3])
        scr.refresh()
        row = next(r for r in scr._rows if r["id"] == rid)
        self.assertIn(" + ", data.all_staff(row.get("staff_name"), row))
        # delete: the selected visit and its request go, after a backup, with an audit event
        backups = len(db.list_database_backups())
        idx = next(i for i, r in enumerate(scr.table.rows) if r["visit_id"] == vids[1])
        scr.table.table.selectRow(idx)
        doomed = scr.table.selected_row()["id"]
        self.assertTrue(scr.delete_selected(confirmed=True))
        self.assertEqual(len(db.list_database_backups()), backups + 1)
        self.assertEqual([r["visit_id"] for r in scr._rows], [vids[0]])
        conn = db_core.get_connection()
        try:
            self.assertIsNone(conn.execute("SELECT 1 FROM clinical_visits WHERE id = ?", (vids[1],)).fetchone())
            self.assertIsNone(conn.execute("SELECT 1 FROM hc_requests WHERE id = ?", (doomed,)).fetchone())
        finally:
            conn.close()
        events = db_core.query_audit_events(record_type="request", limit=20)
        self.assertTrue(any(e["action"] == "delete" and e["record_id"] == doomed for e in events))
        self.assertTrue(scr.edit_btn.isVisible() or not scr.isVisible())
        win.close()

    def test_04zc_requests_split_details_fullscreen_notdone_amount(self) -> None:
        """Requests: patient past visits + arrangement; details panel full screen with Close and Edit; not-done amounts."""
        import db_core
        conn = db_core.get_connection()
        with conn:
            conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('SPL-1', 'Zz Split Patient')")
            cur = conn.execute(
                "INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, "
                "service_type, service_code, service_name, amount, amount_paid, remaining_amount) "
                "VALUES ('SPL-1', '101017', '2026-11-01', '', '', 0, 'nursing', 'EGHOC-0089', 'Short', 1090, 1090, 0)")
            db_core.sync_visit_to_request(conn, cur.lastrowid)
        conn.close()
        arr = db.create_request({"patient_pin": "SPL-1", "service_type": "nursing", "items": []})
        db.transition_request_status(arr["id"], "arranging", {})
        nd = db.create_request({"patient_pin": "SPL-1", "service_type": "doctor", "items": []})
        db.transition_request_status(nd["id"], "not_done", {"not_done_reason": "Price not accepted"})

        win = MainWindow()
        win.show()
        req = next(s for k, _l, s in win.screens if k == "requests")
        req.patient.setEditText("SPL-1")
        req._lookup()
        self.assertEqual(req.side.currentIndex(), 0)
        self.assertEqual(len(req.past.rows), 1)
        self.assertEqual([r["id"] for r in req.open_reqs.rows], [arr["id"]])
        self.assertIn("Short Nursing Visit", req.past.rows[0]["service_detail"])
        req.show_side(1)
        self.assertEqual(req.side.currentIndex(), 1)
        req._clear()
        self.assertEqual(req.past.rows, [])

        # details: full screen over the page, Close brings the page back; Edit opens the request editor
        win.details.show_entity("request", arr["id"], {})
        QApplication.processEvents()
        self.assertTrue(win.details.isVisible())
        self.assertFalse(win.stack.isVisible())
        self.assertEqual(win.details.close_btn.text(), "Close")
        seen = {}

        class _FakeDlg:
            def __init__(self, parent, req_row):
                seen["id"] = req_row["id"]

            def exec(self):
                return False

        self.assertFalse(win.details.edit_request(arr["id"], dialog_cls=_FakeDlg))
        self.assertEqual(seen["id"], arr["id"])
        win.details.close_panel()
        QApplication.processEvents()
        self.assertTrue(win.stack.isVisible())
        win.details.show_entity("request", arr["id"], {})
        win.show_screen(0)
        self.assertFalse(win.details.isVisible())
        self.assertTrue(win.stack.isVisible())

        # not done: estimated amount, then a recorded one
        amount, est = data.visit_amount({"service_type": "doctor", "total_amount": 0})
        self.assertTrue(est and amount == 2905)
        scr = next(s for k, _l, s in win.screens if k == "notdone")
        scr.search.setText(nd["id"])
        scr.refresh()
        self.assertTrue(scr._rows and scr._rows[0]["amount_estimated"])
        scr.table.table.selectRow(0)
        self.assertTrue(scr.set_amount(choice="custom", amount=3630))
        scr.refresh()
        self.assertEqual((scr._rows[0]["visit_amount"], scr._rows[0]["amount_estimated"]), (3630, False))
        scr.table.table.selectRow(0)
        item = next(s for s in data.prelist("doctor") if s["code"] == "EGHOC-0017")
        self.assertTrue(scr.set_amount(choice=item))
        self.assertEqual(float((db.get_request(nd["id"]) or {})["total_amount"]), 5810)
        win.close()

    def test_04zd_startup_keeps_staff_edits_and_amp_tabs(self) -> None:
        """Start-up must not wipe Arabic names / corrected fields or delete imported staff; '&' shows in service tabs."""
        import db_core
        import db_visits
        conn = db_core.get_connection()
        with conn:
            sid = conn.execute("SELECT id FROM hc_staff_master ORDER BY id LIMIT 1").fetchone()
            sid = sid[0] if sid else "ZZ-AR-1"
            conn.execute("INSERT OR IGNORE INTO hc_staff_master (id, name, position, department, service_type) "
                         "VALUES (?, 'Zz Staff', 'Nurse', 'Nursing', 'nursing')", (sid,))
            conn.execute("UPDATE hc_staff_master SET arabic_name = 'اسم عربي', position = 'Corrected Position' WHERE id = ?", (sid,))
            conn.execute("INSERT OR REPLACE INTO hc_staff_master (id, name, position, department, service_type) "
                         "VALUES ('ZZ-RAD-1', 'Zz Radiographer', 'Technologist', 'Radiology', 'radiology')")
        conn.close()
        db_visits._SERVICES_SEEDED = False
        db_visits.ensure_physio_seeded(force_reset=False)
        conn = db_core.get_connection()
        try:
            row = conn.execute("SELECT arabic_name, position FROM hc_staff_master WHERE id = ?", (sid,)).fetchone()
            self.assertEqual(tuple(row), ("اسم عربي", "Corrected Position"))
            self.assertIsNotNone(conn.execute("SELECT 1 FROM hc_staff_master WHERE id = 'ZZ-RAD-1'").fetchone())
        finally:
            conn.close()
        win = MainWindow()
        scr = next(s for k, _l, s in win.screens if k == "completed")
        texts = [scr.tabs.tabText(i) for i in range(scr.tabs.count())]
        self.assertTrue(any("&&" in t for t in texts), texts)     # shown as a single "&"
        self.assertFalse(any("_" in t for t in texts), texts)
        from PySide6.QtWidgets import QFrame
        self.assertIn("detailHead", [c.objectName() for c in win.details.findChildren(QFrame)])
        win.close()

    def test_04ze_patient_names_both_languages(self) -> None:
        """A patient name entered in either language gets the other: forms, saves and stored records."""
        import db_core
        import patient_names
        from native_ui.dialogs import PatientDialog
        self.assertEqual(patient_names.complete("فريدة حسن هارون", ""), ("Farida Hassan Haroun", "فريدة حسن هارون"))
        self.assertEqual(patient_names.complete("Mona Abdelsatar", "")[1], "منى عبد الستار")
        self.assertEqual(patient_names.complete("Ahmed محمد", ""), ("Ahmed Mohamed", "أحمد محمد"))
        self.assertEqual(patient_names.complete("Mona", "منى مختلفة"), ("Mona", "منى مختلفة"))   # typed names stay
        # new patient from the Requests screen with an Arabic name typed: both boxes filled
        dlg = PatientDialog(None, prefill={"name": "فريدة حسن هارون", "phone": "01000000001"})
        self.assertEqual((dlg.name.text(), dlg.name_ar.text()), ("Farida Hassan Haroun", "فريدة حسن هارون"))
        # an existing patient with only an English name: the Arabic box is filled on opening
        dlg = PatientDialog(None, patient={"pin": "X", "name": "Mona Abdelsatar", "name_ar": "", "phone": "", "district": ""})
        self.assertEqual(dlg.name_ar.text(), "منى عبد الستار")
        # saving through the database layer stores both, and stored records missing one are filled (backup first)
        db.add_physio_patient("NM-1", "يوسف موسى", phone="01000000002")
        conn = db_core.get_connection()
        try:
            self.assertEqual(tuple(conn.execute("SELECT name, name_ar FROM clinical_patients WHERE pin = 'NM-1'").fetchone()),
                             ("Youssef Mousa", "يوسف موسى"))
            with conn:
                conn.execute("INSERT OR REPLACE INTO clinical_patients (pin, name, name_ar) VALUES ('NM-2', 'Mona Abdelsatar', '')")
        finally:
            conn.close()
        res = patient_names.fill_missing_patient_names()
        self.assertGreaterEqual(res["filled"], 1)
        self.assertTrue(res["backup"])
        self.assertEqual(data.patient_row("NM-2")["name_ar"], "منى عبد الستار")
        self.assertEqual(patient_names.fill_missing_patient_names()["filled"], 0)

    def test_04zf_review_medium_items(self) -> None:
        """Service dots, status colours, remembered table layout, text size, empty-state action, shortcuts."""
        from PySide6.QtGui import QColor
        from native_ui import theme, ui_prefs
        from native_ui.widgets import Column, DataTable
        cols = [Column("id", "Request", 150), Column("service_type", "Service", 120), Column("status", "Status", 90),
                Column("total_amount", "Amount", 90, "right")]
        rows = [{"id": "R1", "service_type": "nursing", "status": "done", "total_amount": 5},
                {"id": "R2", "service_type": "physio", "status": "not_done", "total_amount": 9}]
        t = DataTable(cols, "Zz layout test")
        t.set_rows(rows)
        self.assertFalse(t.table.item(0, 1).icon().isNull())                       # service dot
        self.assertEqual(t.table.item(0, 2).background().color(), QColor(theme.STATUS_COLORS["done"][0]))
        # sort and widths are remembered for the next table with the same columns
        t._remember_sort(3, Qt.DescendingOrder)
        t._fitting = False
        t.table.setColumnWidth(1, 222)
        t._flush_save()
        t2 = DataTable(cols, "Zz layout test")
        t2.set_rows(rows)
        self.assertEqual(t2.rows[0]["id"], "R2")                                    # amount, highest first
        self.assertEqual(t2.table.columnWidth(1), 222)
        t2.reset_layout()
        self.assertEqual(ui_prefs.table_state(t2.state_key), {})
        # empty state with an action
        hit = []
        t3 = DataTable(cols, "Nothing here")
        t3.set_empty_action("Do it", lambda: hit.append(1))
        t3.set_rows([])
        t3.empty_btn.click()
        self.assertEqual(hit, [1])
        # text size scales every point size
        self.assertIn("13.0pt", theme.qss(False, 130))
        self.assertEqual(theme.qss(False, 100), theme.QSS)
        # Ctrl+N opens Requests, Ctrl+E reaches the screen's edit
        win = MainWindow()
        win.new_request()
        self.assertEqual(win.screens[win.stack.currentIndex()][0], "requests")
        self.assertIn("Ctrl+1", win.nav["dashboard"].toolTip())
        win.close()

    def test_04zg_mobile_app_server_sync_and_inbox(self) -> None:
        """Phone app end to end: desktop sends PIN hashes and visits, the phone signs in and reports, the desktop applies."""
        try:
            from starlette.testclient import TestClient
        except ImportError:
            self.skipTest("starlette is not installed")
        import datetime
        import hashlib
        import importlib
        import db_core
        from native_ui import mobile_sync
        tmp = tempfile.mkdtemp(prefix="sgh_hc_mobile_")
        desk_key = "test-desk-key-123456"
        os.environ["MOBILE_DB"] = os.path.join(tmp, "mobile.db")
        os.environ["DESK_KEY_SHA256"] = hashlib.sha256(desk_key.encode()).hexdigest()
        sys.path.insert(0, os.path.join(ROOT, "mobile_server"))
        try:
            server = importlib.import_module("app")
        finally:
            sys.path.pop(0)
        client = TestClient(server.app)

        def transport(method, path, body):
            r = client.request(method, path, json=body, headers={"X-Desk-Key": desk_key})
            if r.status_code >= 400:
                raise RuntimeError(r.json().get("error"))
            return r.json()
        mobile_sync.transport = transport
        try:
            # a visit in Arrangement for staff 101017, today
            conn = db_core.get_connection()
            with conn:
                conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name, phone, district) "
                             "VALUES ('MOB-P1', 'Zz Mobile Patient', '01000000009', 'Smouha')")
            conn.close()
            req = db.create_request({"patient_pin": "MOB-P1", "service_type": "nursing",
                                     "items": [{"service_code": "EGHOC-0089", "service_name": "Short", "qty": 1, "unit_price": 1090}]})
            db.transition_request_status(req["id"], "arranging",
                                         {"assigned_staff_id": "101017", "scheduled_at": datetime.date.today().isoformat()})
            other = db.create_request({"patient_pin": "MOB-P1", "service_type": "nursing", "items": []})
            db.transition_request_status(other["id"], "arranging", {"assigned_staff_id": "101038"})
            with self.assertRaises(ValueError):
                mobile_sync.set_pin("101017", "12")
            mobile_sync.set_pin("101017", "432100")
            res = mobile_sync.sync()
            self.assertEqual(res["staff"], 1)
            self.assertIn(req["id"], [a["request_id"] for a in mobile_sync.build_assignments()])
            self.assertNotIn(other["id"], [a["request_id"] for a in mobile_sync.build_assignments()])   # no PIN: not sent

            # the phone
            self.assertEqual(client.post("/api/login", json={"staff_id": "101017", "pin": "0000"}).status_code, 401)
            tok = client.post("/api/login", json={"staff_id": "101017", "pin": "432100"}).json()["token"]
            hdr = {"Authorization": "Bearer " + tok}
            visits = client.get("/api/visits", headers=hdr).json()["visits"]
            self.assertEqual([v["request_id"] for v in visits], [req["id"]])
            self.assertEqual(visits[0]["district"], "Smouha")
            rep = {"report_id": "rep-0000-0001", "request_id": req["id"], "status": "done", "arrived_at": "10:05",
                   "finished_at": "11:00", "procedures_done": ["EGHOC-0089"], "vitals": {"bp": "120/80"},
                   "payment_method": "Cash", "amount_collected": "1090", "receipt_number": "MOB-RCPT-1", "notes": "Stable"}
            r1 = client.post("/api/reports", headers=hdr, json={"reports": [rep, rep]}).json()
            self.assertIn("rep-0000-0001", r1["accepted"])
            bad = dict(rep, report_id="rep-0000-0002", request_id=other["id"])        # not this clinician's visit
            self.assertIn("rep-0000-0002", client.post("/api/reports", headers=hdr, json={"reports": [bad]}).json()["refused"])
            self.assertEqual(client.get("/api/visits").status_code, 401)
            self.assertEqual(client.get("/api/desk/reports").status_code, 403)          # desk calls need the key
            for _ in range(5):
                client.post("/api/login", json={"staff_id": "101017", "pin": "9999"})
            self.assertEqual(client.post("/api/login", json={"staff_id": "101017", "pin": "432100"}).status_code, 429)
            self.assertIn("default-src 'self'", client.get("/").headers.get("content-security-policy", ""))

            # back on the desktop: the report waits in the inbox until applied
            self.assertEqual(mobile_sync.sync()["new_reports"], 1)
            self.assertEqual(mobile_sync.sync()["new_reports"], 0)                       # acknowledged, not fetched twice
            waiting = mobile_sync.reports("new")
            self.assertEqual([w["request_id"] for w in waiting], [req["id"]])
            self.assertIn("BP 120/80", waiting[0]["summary"])
            self.assertEqual((db.get_request(req["id"]) or {})["status"], "arranging")    # nothing changed by itself
            self.assertEqual(mobile_sync.apply_report(waiting[0]["report_id"]), req["id"])
            done = db.get_request(req["id"]) or {}
            self.assertEqual((done["status"], done["receipt_number"], done.get("scheduled_time")), ("done", "MOB-RCPT-1", "10:05"))
            self.assertIn("[Phone report]", done["notes"])
            with self.assertRaises(ValueError):
                mobile_sync.apply_report(waiting[0]["report_id"])
            # the Settings tab shows access and the inbox
            win = MainWindow()
            tools = next(s for k, _l, s in win.screens if k == "tools")
            tools.tabs.setCurrentWidget(tools.mobile)
            tools.mobile.filter.setCurrentIndex(tools.mobile.filter.findData("applied"))
            tools.mobile.refresh()
            self.assertEqual(len(tools.mobile.reports.rows), 1)
            self.assertIn("101017", [r["staff_id"] for r in tools.mobile.staff.rows])
            win.close()
        finally:
            mobile_sync.transport = None
            client.close()

    def test_04zf3_requests_save_buttons_visible_on_a_laptop_screen(self) -> None:
        """At 1366 x 728 the total and the save buttons are on screen without scrolling, and nothing is cut at the side."""
        from PySide6.QtCore import QPoint, QRect
        from PySide6.QtTest import QTest
        win = MainWindow()
        win.resize(1366, 728)
        win.show()
        i = [k for k, _l, _s in win.screens].index("requests")
        win.show_screen(i)
        QTest.qWait(200)
        scr = win.screens[i][2]
        visible = QRect(QPoint(0, 0), win.size())
        for w in (scr.form_send_btn, scr.total_label):
            top_left = w.mapTo(win, QPoint(0, 0))
            self.assertTrue(visible.contains(QRect(top_left, w.size())), w.objectName() or w.text())
        body = scr.form_scroll.widget()
        self.assertLessEqual(body.width(), scr.form_scroll.viewport().width())          # no clipping at the side
        scr.filter.setText("home care")                                                   # full names still searchable
        self.assertTrue(any(not scr.tariff.isRowHidden(r) for r in range(scr.tariff.rowCount())))
        scr.filter.clear()
        win.close()

    def test_04zf4_friendly_dates_today_and_overdue(self) -> None:
        """Lists show 'Wed 19 Nov' / Today; sorting uses the real date; open visits past due are red, today's bold."""
        import datetime
        from native_ui import i18n
        from native_ui.widgets import Column, DataTable, friendly_day
        ref = datetime.date(2026, 11, 30)
        self.assertEqual([friendly_day(d, ref) for d in ("2026-11-30", "2026-12-01", "2026-11-29", "2026-11-19",
                                                         "2025-12-31", "—")],
                         ["Today", "Tomorrow", "Yesterday", "Thu 19 Nov", "Wed 31 Dec 2025", "—"])
        i18n.set_language("ar")
        try:
            self.assertEqual(friendly_day("2026-11-30", ref), "اليوم")
            self.assertIn("نوفمبر", friendly_day("2026-11-19", ref))
        finally:
            i18n.set_language("en")
        today = datetime.date.today()
        past, later = today - datetime.timedelta(days=40), today + datetime.timedelta(days=40)
        t = DataTable([Column("id", "Request", 80), Column("scheduled_at", "Visit date", 100, due=True,
                                                          fmt=lambda v, r: (str(v)[:10] + " " + r["t"]).strip())], "Zz dates")
        t.set_rows([{"id": "A", "scheduled_at": later.isoformat(), "t": ""},
                    {"id": "B", "scheduled_at": past.isoformat(), "t": "09:30"},
                    {"id": "C", "scheduled_at": today.isoformat(), "t": ""}])
        cells = {t.table.item(r, 0).text(): t.table.item(r, 1) for r in range(3)}
        self.assertEqual(cells["C"].text(), "Today")
        self.assertTrue(cells["C"].font().bold())
        self.assertTrue(cells["B"].text().endswith(" 09:30"))
        self.assertEqual(cells["B"].foreground().color().name().upper(), theme.DANGER.upper())    # overdue
        self.assertNotEqual(cells["A"].foreground().color().name().upper(), theme.DANGER.upper())
        self.assertEqual(cells["B"].toolTip().split("  ")[0], past.isoformat() + " 09:30")       # real date on hover
        t.table.sortItems(1)
        self.assertEqual([t.table.item(r, 0).text() for r in range(3)], ["B", "C", "A"])         # by the real date
        t.close()

    def test_04zf5_sub_categories_and_price_list_in_arabic(self) -> None:
        """Arabic screens show the sub-category and price-list names from the price list's Arabic, with Arabic numbers
        agreeing ('ورديتان', 'باقة أسبوعين'); English is unchanged; switching language renames the price list."""
        import service_categories as sc
        from native_ui import data, i18n
        ext = next(c for c in sorted(sc.EXTENDED_CODES) if sc.extended_info(c).get("weeks") == 2)
        en_short = data.detail_for_list("EGHOC-0089", "nursing")
        self.assertTrue(en_short.startswith("Nursing Procedures"))
        win = MainWindow()
        i = [k for k, _l, _s in win.screens].index("requests")
        req = win.screens[i][2]
        req.service.setCurrentIndex(req.service.findData("physio"))
        en_name = req.tariff.item(0, 2).text()
        i18n.set_language("ar")
        try:
            self.assertEqual(data.detail_for_list("EGHOC-0089", "nursing"),
                             sc.CATEGORY_NAMES_AR["nursing_procedures"] + "  ·  " + sc.CODE_ARABIC["EGHOC-0089"])
            ar_ext = data.detail_for_list(ext, "extended", 2)
            self.assertIn("باقة أسبوعين", ar_ext)
            self.assertIn("ورديتان", ar_ext)
            self.assertNotIn("Nurse", ar_ext)
            req.refresh()                                                      # language switched: names follow
            self.assertEqual(req.tariff.item(0, 2).text(), req._tariff[0]["arabic_name"])
        finally:
            i18n.set_language("en")
        req.refresh()
        self.assertEqual(req.tariff.item(0, 2).text(), en_name)
        self.assertEqual(data.detail_for_list("EGHOC-0089", "nursing"), en_short)
        win.close()

    def test_04zf6_undo_after_delete_keeps_history_and_refuses_when_stale(self) -> None:
        """Undo on the bar brings a deleted visit back and keeps the delete in the audit log; when anything else was
        saved in between, Undo refuses and changes nothing; a bulk delete takes a backup first."""
        import datetime
        import db_core
        conn = db_core.get_connection()
        with conn:
            conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('UNDO-P1', 'Zz Undo Patient')")
        conn.close()

        def done_visit(receipt: str) -> str:
            r = db.create_request({"patient_pin": "UNDO-P1", "service_type": "nursing",
                                   "items": [{"service_code": "EGHOC-0089", "service_name": "Short", "qty": 1, "unit_price": 100}]})
            db.transition_request_status(r["id"], "arranging", {"assigned_staff_id": "101017",
                                                                "scheduled_at": datetime.date.today().isoformat()})
            db.transition_request_status(r["id"], "done", {"receipt_number": receipt, "payment_method": "Cash"})
            return r["id"]

        win = MainWindow()
        win.resize(1366, 728)
        win.show()
        i = [k for k, _l, _s in win.screens].index("completed")
        win.show_screen(i)
        comp = win.screens[i][2]
        rid = done_visit("UNDO-RCPT-1")
        comp.search.setText(rid)
        comp.refresh()
        comp.table.table.selectRow(0)
        self.assertTrue(comp.delete_selected(confirmed=True))
        QApplication.processEvents()
        self.assertIsNone(db.get_request(rid))
        self.assertTrue(win.undo_bar.isVisible())
        self.assertIn(rid, win.undo_bar.label.text())
        with _Quiet() as q:
            win.undo_bar.button.click()
        self.assertEqual(q.shown, [])
        self.assertEqual((db.get_request(rid) or {}).get("status"), "done")                # the visit is back
        self.assertFalse(win.undo_bar.isVisible())
        conn = db_core.get_connection()
        try:
            actions = [r[0] for r in conn.execute(
                "SELECT action FROM hc_request_events WHERE (record_id = ? AND action = 'delete') OR record_type = 'undo' "
                "ORDER BY id", (rid,))]
        finally:
            conn.close()
        self.assertEqual(actions[-2:], ["delete", "undo"])                                  # history kept

        # something else saved in between: Undo refuses and changes nothing
        comp.refresh()
        comp.table.table.selectRow(0)
        self.assertTrue(comp.delete_selected(confirmed=True))
        QApplication.processEvents()
        other = db.create_request({"patient_pin": "UNDO-P1", "service_type": "nursing", "items": []})
        with _Quiet() as q:
            win.undo_bar.button.click()
        self.assertTrue(any("Something else has been saved" in m for m in q.shown), q.shown)
        self.assertNotEqual(other["id"], rid)                                                # numbers never reused
        self.assertIsNone(db.get_request(rid))
        self.assertIsNotNone(db.get_request(other["id"]))

        res = db.batch_update_requests([other["id"]], {"action": "delete"})                # bulk delete: backup first
        self.assertTrue(res.get("backup"))
        comp.search.clear()
        win.close()

    def test_04zf7_back_navigation_settings_sections_and_badges(self) -> None:
        """Back returns to the previous screen and out of details pages; Settings & Tools lists every section in
        groups (no hidden tabs); sidebar counts are small pills."""
        from PySide6.QtTest import QTest
        win = MainWindow()
        win.resize(1366, 728)
        win.show()
        keys = [k for k, _l, _s in win.screens]
        win.show_screen(keys.index("dashboard"))
        win._screen_history.clear()
        win._update_back()
        self.assertFalse(win.back_btn.isVisible())                        # nothing to go back to
        win.open_screen("arrangement")
        win.open_screen("patients")
        self.assertTrue(win.back_btn.isVisible())
        win.go_back()
        self.assertEqual(keys[win.stack.currentIndex()], "arrangement")
        win.go_back()
        self.assertEqual(keys[win.stack.currentIndex()], "dashboard")
        self.assertFalse(win.back_btn.isVisible())
        # Settings & Tools: one button per section, grouped; choosing either way keeps both in step
        tools = win.screens[keys.index("tools")][2]
        win.open_screen("tools")
        self.assertFalse(tools.tabs.tabBar().isVisible())
        self.assertEqual(sorted(tools.section_buttons), list(range(tools.tabs.count())))
        tools.section_buttons[tools.tabs.indexOf(tools.route)].click()
        self.assertIs(tools.tabs.currentWidget(), tools.route)
        tools.tabs.setCurrentWidget(tools.staff)
        self.assertTrue(tools.section_buttons[tools.tabs.indexOf(tools.staff)].isChecked())
        # sidebar counts: a pill, not a box the height of the menu row
        win.refresh_badges()
        QTest.qWait(30)
        badge = win.nav["patients"].badge
        self.assertTrue(badge.isVisible())
        self.assertLessEqual(badge.height(), 20)
        win.close()

    def test_04zf2_tables_fit_content_and_keep_names(self) -> None:
        """Numbers, dates and IDs are never cut; headings fit; names are not translated; cut text has a tooltip."""
        from native_ui import i18n
        from PySide6.QtTest import QTest
        from native_ui.widgets import Column, DataTable
        cols = [Column("id", "Request", 80), Column("patient_name", "Patient", stretch=True),
                Column("note", "Note", 200), Column("flags", "Flags", 200),
                Column("total_amount", "Amount", 60, "right")]
        rows = [{"id": "REQ-20261130-0021", "patient_name": "Father of Rania", "note": "x" * 60, "flags": "",
                 "total_amount": 1234567.5}]
        i18n.set_language("ar")
        try:
            t = DataTable(cols, "Zz fit test")
            t.resize(700, 200)
            t.show()
            t.set_rows(rows)
            QTest.qWait(30)
            t._autofit()
            self.assertEqual(t.table.item(0, 1).text(), "Father of Rania")          # a name, not "Father من Rania"
        finally:
            i18n.set_language("en")
        fm = t.table.fontMetrics()
        for c in (0, 4):                                                          # whole, even in a narrow window
            self.assertGreater(t.table.columnWidth(c), fm.horizontalAdvance(t.table.item(0, c).text()) + 20)
        self.assertLess(t.table.columnWidth(3), t.table.columnWidth(2))           # an empty column stays narrow
        self.assertEqual(t.table.item(0, 2).toolTip(), "x" * 60)                  # hover shows the whole note
        t.close()

    def test_04zgz_phone_report_refused_or_malformed_changes_nothing(self) -> None:
        """A refused report leaves the request untouched (no doubled note); a malformed one never breaks the inbox."""
        import datetime
        import json
        import time
        import db_core
        from native_ui import mobile_sync
        conn = db_core.get_connection()
        with conn:
            conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('MOB-P2', 'Zz Mobile Two')")
            conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('MOB-P3', 'Zz Mobile Three')")
        conn.close()
        day = datetime.date.today().isoformat()

        def arranged(pin: str) -> str:
            r = db.create_request({"patient_pin": pin, "service_type": "nursing",
                                   "items": [{"service_code": "EGHOC-0089", "service_name": "Short", "qty": 1, "unit_price": 100}]})
            db.transition_request_status(r["id"], "arranging", {"assigned_staff_id": "101017", "scheduled_at": day})
            return r["id"]
        first, second = arranged("MOB-P3"), arranged("MOB-P2")
        db.transition_request_status(first, "done", {"receipt_number": "MOB-RCPT-TAKEN", "payment_method": "Cash"})
        before = db.get_request(second) or {}
        conn = mobile_sync._conn()
        with conn:
            for rid, payload in (("rep-dup-receipt-01", {"status": "done", "receipt_number": "MOB-RCPT-TAKEN",
                                                         "arrived_at": "09:00", "amount_collected": "inf", "notes": "n1"}),
                                 ("rep-bad-shape-002", {"status": "done", "vitals": ["x"], "procedures_done": "EGHOC-0089"})):
                conn.execute("INSERT INTO mobile_reports (report_id, request_id, staff_id, payload, received_at) "
                             "VALUES (?, ?, '101017', ?, ?)", (rid, second, json.dumps(payload), time.time()))
        conn.close()
        self.assertIn("procedures: EGHOC-0089", " ".join(r["summary"] for r in mobile_sync.reports("new")))
        for _ in range(2):
            with self.assertRaises(ValueError):          # another patient's receipt: refused by the Done step
                mobile_sync.apply_report("rep-dup-receipt-01")
        after = db.get_request(second) or {}
        self.assertEqual((after["status"], after.get("notes"), after.get("scheduled_time")),
                         (before["status"], before.get("notes"), before.get("scheduled_time")))
        for rep_id in ("rep-dup-receipt-01", "rep-bad-shape-002"):
            mobile_sync.reject_report(rep_id, "test")
        db.transition_request_status(second, "not_done", {"not_done_reason": "Other (note required)", "not_done_note": "test"})
        # the sync server stores reports only in the expected shapes
        import importlib
        sys.path.insert(0, os.path.join(ROOT, "mobile_server"))
        try:
            server = importlib.import_module("app")
        finally:
            sys.path.pop(0)
        clean = server.clean_report({"status": "done", "notes": "x" * 5000, "vitals": ["bad"], "procedures_done": "A",
                                     "receipt_number": {"nested": 1}, "extra": "dropped"})
        self.assertEqual((len(clean["notes"]), clean["vitals"], clean["procedures_done"], clean["receipt_number"]),
                         (server.MAX_TEXT, {}, [], ""))
        self.assertNotIn("extra", clean)

    def test_04zgz2_mobile_server_limits_wrong_pins_per_address(self) -> None:
        """Guessing across many staff IDs from one address is stopped; right PINs never count against it."""
        try:
            from starlette.testclient import TestClient
        except ImportError:
            self.skipTest("starlette is not installed")
        import hashlib
        import importlib
        import time
        tmp = tempfile.mkdtemp(prefix="sgh_hc_mobile_ip_")
        old_env = {k: os.environ.get(k) for k in ("MOBILE_DB", "DESK_KEY_SHA256")}
        os.environ["MOBILE_DB"] = os.path.join(tmp, "mobile.db")
        os.environ["DESK_KEY_SHA256"] = hashlib.sha256(b"k").hexdigest()
        sys.path.insert(0, os.path.join(ROOT, "mobile_server"))
        try:
            server = importlib.import_module("app")
        finally:
            sys.path.pop(0)
        try:
            salt = "00" * 16
            conn = server.connect()
            with conn:
                conn.execute("INSERT INTO staff (staff_id, name, pin_hash, pin_salt, active, updated_at) VALUES "
                             "('S1', 'Zz', ?, ?, 1, ?)", (server.pin_hash("135790", salt), salt, time.time()))
            conn.close()
            client = TestClient(server.app)
            for _ in range(server.MAX_IP_FAILS + 2):           # right PINs do not use up the address's allowance
                self.assertEqual(client.post("/api/login", json={"staff_id": "S1", "pin": "135790"}).status_code, 200)
            for i in range(server.MAX_IP_FAILS):               # one wrong PIN each on many staff IDs
                self.assertEqual(client.post("/api/login", json={"staff_id": f"X{i}", "pin": "000000"}).status_code, 401)
            self.assertEqual(client.post("/api/login", json={"staff_id": "S1", "pin": "135790"}).status_code, 429)
            self.assertEqual(client.put("/api/desk/staff", content=b"{not json",
                                        headers={"X-Desk-Key": "k", "Content-Type": "application/json"}).status_code, 400)
            big = b'{"x": "' + b"a" * (server.MAX_BODY + 10) + b'"}'                          # refused, not parsed
            self.assertEqual(client.put("/api/desk/staff", content=big, headers={"X-Desk-Key": "k"}).status_code, 400)
            client.close()
            secure = TestClient(server.app, base_url="https://testserver")                   # HTTPS-only announced
            self.assertIn("max-age=", secure.get("/api/health").headers.get("strict-transport-security", ""))
            secure.close()
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_04zh_excel_exports_layout(self) -> None:
        """Every export: header block, real dates and numbers, totals, frozen header, filter, sheets, print setup."""
        import datetime
        from openpyxl import load_workbook
        from native_ui import reporting
        out = tempfile.mkdtemp(prefix="sgh_hc_xlsx_")
        win = MainWindow()
        comp = next(s for k, _l, s in win.screens if k == "completed")
        comp.tabs.setCurrentIndex(0)
        comp.search.setText("")
        comp.refresh()
        rep = comp.export_report_data()
        self.assertEqual(rep.sections[0].columns[1], ("date", "Visit date", "date"))
        path = os.path.join(out, "completed.xlsx")
        reporting.write_xlsx(rep, path)
        wb = load_workbook(path)
        ws = wb.active
        self.assertEqual(ws.title, "Completed visits")
        texts = [c.value for row in ws.iter_rows(max_row=12) for c in row if c.value]
        self.assertIn("Completed visits", texts)
        head = next(r for r in range(1, 20) if ws.cell(row=r, column=1).value == "Request")
        self.assertEqual(ws.freeze_panes, f"A{head + 1}")
        self.assertTrue(ws.auto_filter.ref.startswith(f"A{head}:"))
        if comp._rows:
            self.assertIsInstance(ws.cell(row=head + 1, column=2).value, datetime.datetime)   # a real date
            amt_col = [c.value for c in ws[head]].index("Amount (EGP)") + 1
            self.assertEqual(ws.cell(row=head + 1, column=amt_col).number_format, "#,##0.00")
            last = ws.max_row
            while ws.cell(row=last, column=1).value != "Total":
                last -= 1
            self.assertAlmostEqual(ws.cell(row=last, column=amt_col).value,
                                   round(sum(float(r.get("total_amount") or 0) for r in comp._rows), 2), places=2)
        self.assertEqual(ws.page_setup.orientation, "landscape")
        self.assertEqual(ws.print_title_rows, f"${head}:${head}")
        # a report with several sections: one sheet each
        nd = next(s for k, _l, s in win.screens if k == "notdone")
        nd.refresh()
        path2 = os.path.join(out, "notdone.xlsx")
        reporting.write_xlsx(nd.export_report_data(), path2)
        self.assertEqual(load_workbook(path2).sheetnames, ["Requests", "Reasons summary"])
        # Arabic: right-to-left sheets
        win.set_language("ar", persist=False)
        path3 = os.path.join(out, "ar.xlsx")
        reporting.write_xlsx(reporting.Report("t", "Daily schedule", sections=[
            reporting.Section("", [("a", "Patient", "text"), ("b", "Amount (EGP)", "money")], [{"a": "X", "b": 5}])]), path3)
        self.assertTrue(load_workbook(path3).active.sheet_view.rightToLeft)
        win.set_language("en", persist=False)
        win.close()

    def test_05_no_web_stack_in_native_entry(self) -> None:
        # The native entry point must not import the web server or webview.
        import ast
        with open(os.path.join(ROOT, "app_native.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(imported.isdisjoint({"webview", "uvicorn", "starlette", "web_app"}), imported)

    def test_04y_extended_care_service_and_sub_categories(self) -> None:
        """Shift / package nursing moves to Extended Care (backup + audit, money unchanged); sub-categories everywhere."""
        import db_core
        import reports_queries
        import service_categories as sc
        self.assertEqual(len(sc.PRICE_LIST_2026), 162)
        self.assertEqual(len(sc.EXTENDED_CODES), 45)
        self.assertEqual(sc.category_name("EGHOC-0089 + EGHOC-0103"), "Nursing Procedures")
        self.assertTrue(sc.is_extended_code("EGHOC-0062"))
        self.assertFalse(sc.is_extended_code("EGHOC-0062 + EGHOC-0097"))
        info = sc.extended_info("EGHOC-0062")
        self.assertEqual((info["role"], info["hours"], info["weeks"], info["shifts"]), ("Nurse aid", 8, 4, 28))
        self.assertEqual(sc.extended_info("EGHOC-0094")["origin"], "Foreign")
        self.assertEqual(sc.extended_info("EGHOC-0109")["setting"], "In hospital")
        conn = db_core.get_connection()
        with conn:
            conn.execute("INSERT OR IGNORE INTO clinical_patients (pin, name) VALUES ('EXT-1', 'Zz Extended Patient')")
            for code, amount in (("EGHOC-0093", 2320), ("EGHOC-0093", 2320), ("EGHOC-0089", 1090), ("EGHOC-0133", 4355)):
                conn.execute("INSERT INTO clinical_visits (patient_pin, doctor_id, visit_date, next_visit_date, notes, "
                             "created_at, service_type, service_code, service_name, amount, amount_paid, remaining_amount) "
                             "VALUES ('EXT-1', '101017', '2026-11-10', '', '', 0, 'nursing', ?, 'x', ?, ?, 0)",
                             (code, amount, amount))
            conn.execute("DELETE FROM clinical_settings WHERE key IN ('svc_extended_v1', 'svc_radiology_v1')")
            before = conn.execute("SELECT COUNT(*), SUM(amount) FROM clinical_visits").fetchone()
        conn.close()
        backups = len(db.list_database_backups())
        res = sc.migrate_extended_service()
        self.assertGreaterEqual(res["visits"], 2)
        self.assertTrue(res["backup"])
        self.assertEqual(len(db.list_database_backups()), backups + 1)
        self.assertTrue(sc.migrate_extended_service()["skipped"])
        conn = db_core.get_connection()
        try:
            self.assertEqual(tuple(conn.execute("SELECT COUNT(*), SUM(amount) FROM clinical_visits").fetchone()), tuple(before))
            got = dict(conn.execute("SELECT service_code, service_type FROM clinical_visits WHERE patient_pin = 'EXT-1'").fetchall())
            self.assertEqual(got, {"EGHOC-0093": "extended", "EGHOC-0089": "nursing", "EGHOC-0133": "radiology"})
            self.assertEqual(conn.execute("SELECT service_type FROM hc_service_catalog WHERE code = 'EGHOC-0155'").fetchone()[0],
                             "radiology")
            self.assertEqual(conn.execute("SELECT service_type FROM hc_service_catalog WHERE code = 'EGHOC-0049'").fetchone()[0],
                             "extended")
        finally:
            conn.close()
        ext = reports_queries.get_extended_summary(date_from="2026-11-10", date_to="2026-11-10")
        self.assertGreaterEqual(ext["totals"]["shifts"], 2)
        self.assertGreaterEqual(ext["totals"]["hours"], 24)
        cats = reports_queries.get_category_summary(date_from="2026-11-10", date_to="2026-11-10")
        self.assertIn(("extended", "Extended Care"), {(c["service_type"], c["category"]) for c in cats})
        self.assertIn("extended", dict(data.services()))
        self.assertEqual(data.staff_for_picker("extended")[0]["service_type"] in ("extended", "nursing"), True)
        # the Dashboard shows the Extended care tab and opens it when the service filter is Extended Care
        win = MainWindow()
        dash = next(s for k, _l, s in win.screens if k == "dashboard")
        dash.period.setCurrentIndex(dash.period.findData("all"))
        dash.service.setCurrentIndex(dash.service.findData("extended"))
        idx = dash.break_tabs.indexOf(dash.ext_summary.parentWidget())
        self.assertEqual(dash.break_tabs.currentIndex(), idx)
        self.assertGreaterEqual(dash.ext_items.table.rowCount(), 1)
        dash.service.setCurrentIndex(dash.service.findData("physio"))
        self.assertFalse(dash.break_tabs.isTabVisible(idx))
        req = next(s for k, _l, s in win.screens if k == "requests")
        req.prefill_service("doctor")
        self.assertIn("wound_ortho", [req.category.itemData(i) for i in range(req.category.count())])
        req.category.setCurrentIndex(req.category.findData("wound_ortho"))
        shown = [req._tariff[r]["category"] for r in range(req.tariff.rowCount()) if not req.tariff.isRowHidden(r)]
        self.assertTrue(shown and set(shown) == {"wound_ortho"})
        # Radiology sheet codes are offered under the Radiology service, no longer under Lab
        self.assertEqual(data.categories_for("radiology"), [("radiology", "Radiology")])
        self.assertNotIn("radiology", dict(data.categories_for("lab")))
        req.prefill_service("radiology")
        self.assertEqual(len(req._tariff), 24)
        win.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
