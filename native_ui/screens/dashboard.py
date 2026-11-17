"""Dashboard: today's picture, alerts (overdue, nearing target, unpaid) and this month's revenue.

Built on the shared operational queries in reports_queries.py (the same ones Reports and
notifications use), so every number here matches the other screens.
"""

from __future__ import annotations

import datetime

from PySide6.QtCore import QDate, QLocale, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout

import db_core
import reports_queries
from .. import data
from ..widgets import Column, DataTable, card, kpi, title_row
from .base import Screen


class DashboardScreen(Screen):
    navigate = Signal(str, str)  # screen key, search text to apply there

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        self.updated = QLabel("")
        self.updated.setObjectName("muted")
        reload_btn = QPushButton("Refresh")
        reload_btn.clicked.connect(self.refresh)
        root.addLayout(title_row("Dashboard", self.updated, reload_btn))

        row = QHBoxLayout()
        self.k_pending = kpi("0", "Pending intake")
        self.k_arr = kpi("0", "In arrangement")
        self.k_overdue = kpi("0", "Overdue visits")
        self.k_done = kpi("0", "Visits this month")
        self.k_rev = kpi("0.00", "Billed this month (EGP)")
        self.k_unpaid = kpi("0.00", "Outstanding (EGP)")
        for k in (self.k_pending, self.k_arr, self.k_overdue, self.k_done, self.k_rev, self.k_unpaid):
            row.addWidget(k)
        root.addLayout(row)

        body = QHBoxLayout()
        body.addWidget(self._alerts_card(), 3)
        right = QVBoxLayout()
        right.addWidget(self._today_card(), 1)
        right.addWidget(self._revenue_card(), 1)
        body.addLayout(right, 2)
        root.addLayout(body, 1)

    # ---- layout -------------------------------------------------------------------------
    @staticmethod
    def _heading(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet("font-weight:600; font-size:11pt;")
        return lab

    def _alerts_card(self):
        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.addWidget(self._heading("Needs attention"))
        self.tabs = QTabWidget()
        self.overdue = DataTable([
            Column("request_id", "Request", 120),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 140, fmt=lambda v, r: data.service_name(v)),
            Column("scheduled_at", "Was due", 95, fmt=lambda v, r: str(v or "")[:10]),
            Column("staff_name", "Clinician", 150, fmt=lambda v, r: v or "—"),
        ], "No overdue visits.")
        self.overdue.table.doubleClicked.connect(self._open_overdue)
        self.nearing = DataTable([
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 110, fmt=lambda v, r: data.service_name(v)),
            Column("completed_sessions", "Done", 70, "right"),
            Column("package_total", "Package", 80, "right"),
            Column("remaining", "Left", 70, "right"),
        ], "No packages close to their session target.")
        self.nearing.table.doubleClicked.connect(self._open_patient)
        self.unpaid = DataTable([
            Column("patient_name", "Patient", stretch=True),
            Column("visit_date", "Visit date", 95, fmt=lambda v, r: str(v or "")[:10]),
            Column("service_type", "Service", 110, fmt=lambda v, r: data.service_name(v)),
            Column("remaining_amount", "Remaining (EGP)", 120, "right", fmt=lambda v, r: data.money(v)),
            Column("receipt_number", "Receipt #", 130, fmt=lambda v, r: v or "—"),
        ], "No unpaid balances.")
        self.unpaid.table.doubleClicked.connect(self._open_patient)
        self.tabs.addTab(self.overdue, "Overdue")
        self.tabs.addTab(self.nearing, "Nearing target")
        self.tabs.addTab(self.unpaid, "Unpaid")
        lay.addWidget(self.tabs, 1)
        return box

    def _today_card(self):
        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        self.today_title = self._heading("Today's schedule")
        lay.addWidget(self.today_title)
        self.today = DataTable([
            Column("staff_name", "Clinician", stretch=True, fmt=lambda v, r: v or "Unassigned"),
            Column("patient_name", "Patient", 170),
            Column("service_type", "Service", 100, fmt=lambda v, r: data.service_name(v)),
        ], "Nothing scheduled for today.")
        self.today.table.doubleClicked.connect(self._open_today)
        lay.addWidget(self.today, 1)
        return box

    def _revenue_card(self):
        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        self.rev_title = self._heading("This month by service")
        lay.addWidget(self.rev_title)
        self.revenue = DataTable([
            Column("service_type", "Service", stretch=True, fmt=lambda v, r: data.service_name(v)),
            Column("visits", "Visits", 60, "right"),
            Column("total_amount", "Billed", 100, "right", fmt=lambda v, r: data.money(v)),
            Column("total_remaining", "Unpaid", 100, "right", fmt=lambda v, r: data.money(v)),
        ], "No visits this month.")
        lay.addWidget(self.revenue, 1)
        return box

    # ---- data ---------------------------------------------------------------------------
    def refresh(self) -> None:
        today = datetime.date.today()
        first = today.replace(day=1)
        conn = db_core.get_connection()
        try:
            notes = reports_queries.get_notifications_summary(conn=conn)
            month = reports_queries.get_revenue_summary(conn=conn, date_from=first.isoformat(),
                                                        date_to=today.isoformat())
            schedule = reports_queries.get_daily_schedule(conn=conn, date_str=today.isoformat())
            overdue_all = reports_queries.get_overdue_visits(conn=conn)
            unpaid_all = reports_queries.get_unpaid_balances(conn=conn)
            counts = {
                "new": conn.execute("SELECT COUNT(*) FROM hc_requests WHERE status='new'").fetchone()[0],
                "arranging": conn.execute("SELECT COUNT(*) FROM hc_requests WHERE status='arranging'").fetchone()[0],
            }
        finally:
            conn.close()

        totals = month["totals"]
        self.k_pending.value_label.setText(str(counts["new"]))
        self.k_arr.value_label.setText(str(counts["arranging"]))
        self.k_overdue.value_label.setText(str(len(overdue_all)))
        self.k_done.value_label.setText(str(totals.get("total_visits") or 0))
        self.k_rev.value_label.setText(data.money(totals.get("total_amount")))
        self.k_unpaid.value_label.setText(data.money(sum(float(u.get("remaining_amount") or 0) for u in unpaid_all)))

        self.overdue.set_rows(overdue_all[:200], row_color=lambda r: "#c0392b")
        nearing = notes["nearing_target"]
        for n in nearing:
            n["remaining"] = int(n.get("package_total") or 0) - int(n.get("completed_sessions") or 0)
        self.nearing.set_rows(nearing)
        self.unpaid.set_rows(unpaid_all[:200])
        self.tabs.setTabText(0, f"Overdue ({len(overdue_all)})")
        self.tabs.setTabText(1, f"Nearing target ({notes['nearing_target_count']})")
        self.tabs.setTabText(2, f"Unpaid ({len(unpaid_all)})")
        self.today_title.setText(f"Today's schedule  ·  {len(schedule)}")
        self.today.set_rows(schedule)
        month_label = QLocale().toString(QDate(today.year, today.month, 1), "MMMM yyyy")  # follows UI language
        self.rev_title.setText(f"{month_label} by service")
        self.revenue.set_rows(month["by_service"])
        self.updated.setText(f"Updated {datetime.datetime.now().strftime('%H:%M')}")

    # ---- navigation ---------------------------------------------------------------------
    def _open_overdue(self) -> None:
        r = self.overdue.selected_row()
        if r:
            self.navigate.emit("arrangement", r["request_id"])

    def _open_today(self) -> None:
        r = self.today.selected_row()
        if r:
            self.navigate.emit("arrangement", r["request_id"])

    def _open_patient(self) -> None:
        table = self.nearing if self.tabs.currentIndex() == 1 else self.unpaid
        r = table.selected_row()
        if r:
            self.navigate.emit("patients", r["patient_pin"])
