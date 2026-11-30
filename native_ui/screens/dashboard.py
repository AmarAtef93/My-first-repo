"""Dashboard: filters (period, service, clinician), trend, breakdowns and what needs attention.

Everything comes from the shared queries in reports_queries.py (the same ones Reports and the
notifications use), so every number here matches the other screens.

Two kinds of numbers
--------------------
* Period numbers (visits, billed, unpaid in period, the chart and the breakdowns) follow the period,
  service and clinician filters.
* Queue numbers (pending intake, in arrangement, overdue, today's schedule, nearing target) describe
  the situation right now, so they follow the service and clinician filters but never the period.
"""

from __future__ import annotations

import datetime

from PySide6.QtCore import QDate, QLocale, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QCompleter, QDateEdit, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QTabWidget,
    QVBoxLayout, QWidget,
)

import db_core
import reports_queries
from .. import data, i18n
from ..widgets import BarChart, Column, DataTable, card, kpi, title_row
from .base import Screen

PERIODS = [
    ("today", "Today"), ("week", "This week"), ("month", "This month"), ("30", "Last 30 days"),
    ("90", "Last 90 days"), ("year", "This year"), ("all", "All time"), ("custom", "Custom range"),
]
DEFAULT_PERIOD = "90"


def period_range(key: str, today: datetime.date | None = None,
                 custom: tuple[str, str] | None = None) -> tuple[str, str]:
    """(date_from, date_to) as ISO strings; empty strings mean unbounded (all time)."""
    t = today or datetime.date.today()
    if key == "today":
        return t.isoformat(), t.isoformat()
    if key == "week":
        return (t - datetime.timedelta(days=t.weekday())).isoformat(), t.isoformat()
    if key == "month":
        return t.replace(day=1).isoformat(), t.isoformat()
    if key == "30":
        return (t - datetime.timedelta(days=29)).isoformat(), t.isoformat()
    if key == "90":
        return (t - datetime.timedelta(days=89)).isoformat(), t.isoformat()
    if key == "year":
        return t.replace(month=1, day=1).isoformat(), t.isoformat()
    if key == "custom" and custom:
        a, b = custom
        return (b, a) if a > b else (a, b)
    return "", ""


class DashboardScreen(Screen):
    navigate = Signal(str, str)  # screen key, search text to apply there

    def __init__(self) -> None:
        super().__init__()
        self._loading = False
        self._metric = "visits"            # what the chart shows: visits | amount
        self._trend: dict = {"bucket": "day", "points": []}
        self._range_stack: list[tuple[str, str, str]] = []   # filters to return to after drilling into a bar
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        self.updated = QLabel("")
        self.updated.setObjectName("muted")
        reload_btn = QPushButton("Refresh")
        reload_btn.clicked.connect(self.refresh)
        root.addLayout(title_row("Dashboard", self.updated, reload_btn))
        self.backup_banner = QLabel("")
        self.backup_banner.setWordWrap(True)
        self.backup_banner.setStyleSheet("background:#fef2f2; color:#991b1b; border:1px solid #fecaca; border-radius:6px; "
                                         "padding:6px 10px; font-weight:600;")
        self.backup_banner.hide()
        root.addWidget(self.backup_banner)
        root.addWidget(self._filter_bar())

        # two rows so the cards fit a 1366-pixel screen: the queue right now, then the selected period
        row = QHBoxLayout()
        row2 = QHBoxLayout()
        self.k_pending = kpi("0", "Pending intake", "#0B6FA4", "requests")
        self.k_arr = kpi("0", "In arrangement", "#10A0D8", "calendar")
        self.k_overdue = kpi("0", "Overdue visits", "#C0392B", "alert")
        self.k_done = kpi("0", "Visits in period", "#0B7A3B", "check")
        self.k_rev = kpi("0.00", "Billed in period (EGP)", "#0f766e", "coin")
        self.k_unpaid = kpi("0.00", "Unpaid in period (EGP)", "#b45309", "clock")
        self.k_notdone = kpi("0", "Not done in period", "#52606D", "cancel")
        for k in (self.k_pending, self.k_arr, self.k_overdue):
            row.addWidget(k, 1)
        for k in (self.k_done, self.k_rev, self.k_unpaid, self.k_notdone):
            row2.addWidget(k, 1)
        root.addLayout(row)
        root.addLayout(row2)

        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self._trend_card(), 2)
        left.addWidget(self._alerts_card(), 3)
        right = QVBoxLayout()
        right.addWidget(self._today_card(), 2)
        right.addWidget(self._breakdown_card(), 3)
        body.addLayout(left, 3)
        body.addLayout(right, 2)
        root.addLayout(body, 1)
        self._load_clinicians()
        self._sync_custom()
        self._wire_cards()
        # keep the numbers live: refresh once a minute while the Dashboard is on screen
        self.timer = QTimer(self)
        self.timer.setInterval(60_000)
        self.timer.timeout.connect(self._auto_refresh)
        self.timer.start()

    def _auto_refresh(self) -> None:
        if self.isVisible():
            self.refresh()

    def _wire_cards(self) -> None:
        """Every metric card opens what it counts."""
        self.k_pending.set_action(lambda: self.navigate.emit("requests", ""), "Open Requests")
        self.k_arr.set_action(lambda: self.navigate.emit("arrangement", ""), "Open Arrangement")
        self.k_overdue.set_action(self._focus_overdue, "Show the overdue visits")
        self.k_done.set_action(lambda: self.navigate.emit("completed", ""), "Open Completed Visits")
        self.k_rev.set_action(self._open_revenue, "Open the revenue report for this period")
        self.k_unpaid.set_action(lambda: self.navigate.emit("reports", "unpaid"), "Open unpaid balances")
        self.k_notdone.set_action(lambda: self.navigate.emit("notdone", ""), "Open Not Done")

    def _focus_overdue(self) -> None:
        self.tabs.setCurrentIndex(0)
        self.overdue.table.setFocus()
        if self.overdue.rows:
            self.overdue.table.selectRow(0)

    def _open_revenue(self) -> None:
        f = self.current_filters()
        self.navigate.emit("reports", f"revenue|{f['date_from']}|{f['date_to']}")

    # ---- filters ------------------------------------------------------------------------
    def _filter_bar(self):
        box = card()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.addWidget(QLabel("Period"))
        self.period = QComboBox()
        for key, label in PERIODS:
            self.period.addItem(label, key)
        self.period.setCurrentIndex(self.period.findData(DEFAULT_PERIOD))
        self.period.currentIndexChanged.connect(self._filters_changed)
        lay.addWidget(self.period)
        self.d_from = self._date_edit(QDate.currentDate().addDays(-29))
        self.d_to = self._date_edit(QDate.currentDate())
        self.lbl_to = QLabel("to")
        lay.addWidget(self.d_from)
        lay.addWidget(self.lbl_to)
        lay.addWidget(self.d_to)
        lay.addWidget(QLabel("Service"))
        self.service = QComboBox()
        self.service.addItem("All services", "")
        for key, name in data.services():
            self.service.addItem(name, key)
        self.service.currentIndexChanged.connect(self._filters_changed)
        lay.addWidget(self.service)
        lay.addWidget(QLabel("Clinician"))
        self.clinician = QComboBox()
        self.clinician.setEditable(True)
        self.clinician.setInsertPolicy(QComboBox.NoInsert)
        self.clinician.setProperty("is_data", True)
        self.clinician.setMinimumWidth(210)
        self.clinician.activated.connect(self._filters_changed)
        lay.addWidget(self.clinician)
        reset = QPushButton("Reset filters")
        reset.clicked.connect(self.reset_filters)
        lay.addWidget(reset)
        self.scope = QLabel("")
        self.scope.setObjectName("muted")
        # the summary may be clipped on small screens instead of making the whole page wider (full text in the tooltip)
        self.scope.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.scope.setMinimumWidth(0)
        lay.addWidget(self.scope, 1)
        return box

    @staticmethod
    def _date_edit(d: QDate) -> QDateEdit:
        e = QDateEdit(d)
        e.setCalendarPopup(True)
        e.setDisplayFormat("yyyy-MM-dd")
        return e

    def _load_clinicians(self) -> None:
        keep = self.clinician_id()
        self.clinician.blockSignals(True)
        self.clinician.clear()
        self.clinician.addItem("All clinicians", "")
        for c in reports_queries.list_visit_clinicians():
            self.clinician.addItem(f"{c['staff_name']}  ({c['visits']})", c["staff_id"])
        comp = QCompleter(self.clinician.model(), self.clinician)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.clinician.setCompleter(comp)
        i = self.clinician.findData(keep)
        self.clinician.setCurrentIndex(max(0, i))
        self.clinician.blockSignals(False)

    def clinician_id(self) -> str:
        i = self.clinician.currentIndex()
        if i >= 0 and self.clinician.itemText(i) == self.clinician.currentText():
            return str(self.clinician.itemData(i) or "")
        return ""

    def _sync_custom(self) -> None:
        custom = self.period.currentData() == "custom"
        for w in (self.d_from, self.lbl_to, self.d_to):
            w.setVisible(custom)

    def _filters_changed(self, *_: object) -> None:
        self._sync_custom()
        if not self._loading:
            self._range_stack.clear()  # a manual change ends any drill-down trail
            self._sync_back()
            self.refresh()

    def reset_filters(self) -> None:
        self._loading = True
        self.period.setCurrentIndex(self.period.findData(DEFAULT_PERIOD))
        self.service.setCurrentIndex(0)
        self.clinician.setCurrentIndex(0)
        self._loading = False
        self._filters_changed()

    # ---- drill-down: click a bar to zoom into its day / week / month -------------------------
    def _bucket_range(self, key: str, bucket: str) -> tuple[str, str]:
        d = datetime.date.fromisoformat(key if bucket != "month" else key + "-01")
        if bucket == "day":
            return d.isoformat(), d.isoformat()
        if bucket == "week":
            return d.isoformat(), (d + datetime.timedelta(days=6)).isoformat()
        nxt = (d.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
        return d.isoformat(), (nxt - datetime.timedelta(days=1)).isoformat()

    def drill_into(self, index: int) -> None:
        pts = self._trend.get("points", [])
        if not (0 <= index < len(pts)):
            return
        d0, d1 = self._bucket_range(pts[index]["key"], self._trend["bucket"])
        cur = self.current_filters()
        if (d0, d1) == (cur["date_from"], cur["date_to"]):
            return
        self._range_stack.append((self.period.currentData(), self.d_from.date().toString("yyyy-MM-dd"),
                                  self.d_to.date().toString("yyyy-MM-dd")))
        self._set_custom(d0, d1)

    def _set_custom(self, d0: str, d1: str) -> None:
        self._loading = True
        self.period.setCurrentIndex(self.period.findData("custom"))
        self.d_from.setDate(QDate.fromString(d0, "yyyy-MM-dd"))
        self.d_to.setDate(QDate.fromString(d1, "yyyy-MM-dd"))
        self._loading = False
        self._sync_custom()
        self._sync_back()
        self.refresh()

    def go_back(self) -> None:
        if not self._range_stack:
            return
        key, a, b = self._range_stack.pop()
        self._loading = True
        self.period.setCurrentIndex(self.period.findData(key))
        self.d_from.setDate(QDate.fromString(a, "yyyy-MM-dd"))
        self.d_to.setDate(QDate.fromString(b, "yyyy-MM-dd"))
        self._loading = False
        self._sync_custom()
        self._sync_back()
        self.refresh()

    def _sync_back(self) -> None:
        self.back_btn.setVisible(bool(self._range_stack))

    def set_metric(self, metric: str) -> None:
        self._metric = metric
        (self.chip_visits if metric == "visits" else self.chip_amount).setChecked(True)
        self._draw_trend(self._trend)

    def current_filters(self) -> dict:
        custom = (self.d_from.date().toString("yyyy-MM-dd"), self.d_to.date().toString("yyyy-MM-dd"))
        d0, d1 = period_range(self.period.currentData(), custom=custom)
        return {"date_from": d0, "date_to": d1, "service_type": self.service.currentData() or "",
                "staff_id": self.clinician_id()}

    # ---- layout -------------------------------------------------------------------------
    @staticmethod
    def _heading(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet("font-weight:600; font-size:11pt;")
        return lab

    def _trend_card(self):
        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 10, 14, 10)
        head = QHBoxLayout()
        self.trend_title = self._heading("Visits over time")
        head.addWidget(self.trend_title)
        head.addStretch(1)
        self.back_btn = QPushButton("Back")
        self.back_btn.setToolTip("Return to the previous range")
        self.back_btn.clicked.connect(self.go_back)
        self.back_btn.hide()
        head.addWidget(self.back_btn)
        self.chip_visits = QPushButton("Visits")
        self.chip_amount = QPushButton("Billed (EGP)")
        group = QButtonGroup(self)
        group.setExclusive(True)
        for chip, metric in ((self.chip_visits, "visits"), (self.chip_amount, "amount")):
            chip.setObjectName("chip")
            chip.setCheckable(True)
            group.addButton(chip)
            chip.clicked.connect(lambda _=False, m=metric: self.set_metric(m))
            head.addWidget(chip)
        self.chip_visits.setChecked(True)
        lay.addLayout(head)
        self.chart = BarChart()
        self.chart.empty_text = "No visits in this period."
        self.chart.bar_clicked.connect(self.drill_into)
        lay.addWidget(self.chart, 1)
        hint = QLabel("Click a bar to zoom into that period")
        hint.setObjectName("muted")
        lay.addWidget(hint)
        return box

    def _alerts_card(self):
        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.addWidget(self._heading("Needs attention"))
        self.tabs = QTabWidget()
        self.overdue = DataTable([
            Column("request_id", "Request", 150),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 140, fmt=lambda v, r: data.service_name(v)),
            Column("scheduled_at", "Was due", 95, due=True, fmt=lambda v, r: str(v or "")[:10]),
            Column("staff_name", "Clinician", 150, fmt=lambda v, r: data.all_staff(v, r)),
        ], "No overdue visits.")
        self.overdue.table.doubleClicked.connect(self._open_overdue)
        self.nearing = DataTable([
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 170, fmt=lambda v, r: data.service_name(v)),
            Column("completed_sessions", "Done", 70, "right"),
            Column("package_total", "Package", 80, "right"),
            Column("remaining", "Left", 70, "right"),
        ], "No packages close to their session target.")
        self.nearing.table.doubleClicked.connect(self._open_patient)
        self.unpaid = DataTable([
            Column("patient_name", "Patient", stretch=True),
            Column("visit_date", "Visit date", 95, fmt=lambda v, r: str(v or "")[:10]),
            Column("service_type", "Service", 170, fmt=lambda v, r: data.service_name(v)),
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
            Column("staff_name", "Clinician", stretch=True,
                   fmt=lambda v, r: data.all_staff(v, r) if v or r.get("additional_staff_ids") not in (None, "", "[]")
                   else "Unassigned"),
            Column("patient_name", "Patient", 170),
            Column("service_type", "Service", 100, fmt=lambda v, r: data.service_name(v)),
        ], "Nothing scheduled for today.")
        self.today.table.doubleClicked.connect(self._open_today)
        lay.addWidget(self.today, 1)
        return box

    def _breakdown_card(self):
        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        self.rev_title = self._heading("Breakdown")
        lay.addWidget(self.rev_title)
        self.break_tabs = QTabWidget()
        self.revenue = DataTable([
            Column("service_type", "Service", stretch=True, fmt=lambda v, r: data.service_name(v)),
            Column("visits", "Visits", 60, "right"),
            Column("total_amount", "Billed", 100, "right", fmt=lambda v, r: data.money(v)),
            Column("total_remaining", "Unpaid", 100, "right", fmt=lambda v, r: data.money(v)),
        ], "No visits in this period.")
        self.by_clinician = DataTable([
            Column("staff_name", "Clinician", stretch=True),
            Column("visits", "Visits", 60, "right"),
            Column("amount", "Billed", 100, "right", fmt=lambda v, r: data.money(v)),
        ], "No visits in this period.")
        self.by_payment = DataTable([
            Column("payment_method", "Payment method", stretch=True),
            Column("visits", "Visits", 60, "right"),
            Column("total_paid", "Paid", 100, "right", fmt=lambda v, r: data.money(v)),
        ], "No visits in this period.")
        self.by_category = DataTable([
            Column("category", "Sub-category", stretch=True),
            Column("service_type", "Service", 110, fmt=lambda v, r: data.service_name(v)),
            Column("visits", "Visits", 60, "right"),
            Column("patients", "Patients", 65, "right"),
            Column("total_amount", "Billed", 100, "right", fmt=lambda v, r: data.money(v)),
        ], "No visits in this period.")
        self.break_tabs.addTab(self.revenue, "By service")
        self.break_tabs.addTab(self.by_category, "By sub-category")
        self.break_tabs.addTab(self._extended_tab(), "Extended care")
        self.break_tabs.addTab(self.by_clinician, "By clinician")
        self.not_done = DataTable([
            Column("reason", "Reason", stretch=True, fmt=lambda v, r: v),
            Column("count", "Requests", 80, "right"),
            Column("share", "Share", 70, "right", fmt=lambda v, r: f"{v:.0f}%"),
        ], "Nothing was marked not done in this period.")
        self.not_done.table.doubleClicked.connect(lambda *_: self.navigate.emit("notdone", ""))
        self.break_tabs.addTab(self.by_payment, "By payment")
        self.break_tabs.addTab(self.not_done, "Not done")
        lay.addWidget(self.break_tabs, 1)
        return box

    def _extended_tab(self) -> QWidget:
        """Extended Care (shift and package nursing) on its own: totals, each item, each patient."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        self.ext_summary = QLabel("")
        self.ext_summary.setWordWrap(True)
        self.ext_summary.setStyleSheet("background:#f0fdfa; border:1px solid #99f6e4; border-radius:6px; padding:6px 8px;")
        lay.addWidget(self.ext_summary)
        self.ext_items = DataTable([
            Column("item", "Item", stretch=True),
            Column("plan", "Plan", 110),
            Column("shifts", "Shifts", 55, "right"),
            Column("hours", "Hours", 60, "right"),
            Column("patients", "Patients", 65, "right"),
            Column("amount", "Billed", 95, "right", fmt=lambda v, r: data.money(v)),
        ], "No Extended Care shifts in this period.")
        self.ext_patients = DataTable([
            Column("patient_name", "Patient", stretch=True),
            Column("items", "Care", 150),
            Column("shifts", "Shifts", 55, "right"),
            Column("last", "Last shift", 90, fmt=lambda v, r: str(v or "")[:10]),
            Column("remaining", "Unpaid", 85, "right", fmt=lambda v, r: data.money(v)),
        ], "No Extended Care patients in this period.")
        self.ext_patients.table.doubleClicked.connect(self._open_ext_patient)
        lay.addWidget(self.ext_items, 1)
        lay.addWidget(self.ext_patients, 1)
        return w

    def _open_ext_patient(self) -> None:
        r = self.ext_patients.selected_row()
        if r:
            self.navigate.emit("patients", r["patient_pin"])

    # ---- data ---------------------------------------------------------------------------
    CACHE_SECONDS = 30

    def invalidate_cache(self) -> None:
        """Called whenever data changed anywhere in the app."""
        self._cache: dict = {}

    def refresh(self) -> None:
        self._load_clinicians()
        f = self.current_filters()
        q = {"service_type": f["service_type"], "staff_id": f["staff_id"]}
        today = datetime.date.today()
        # the same filters within CACHE_SECONDS (timer ticks, switching screens back and forth) reuse the last result
        import time as _time
        key = (tuple(sorted(f.items())), today.isoformat())
        cache = getattr(self, "_cache", {})
        hit = cache.get(key)
        if hit and _time.monotonic() - hit[0] < self.CACHE_SECONDS:
            (counts, overdue, nearing, schedule, summary, unpaid, trend, clinicians, not_done, cats, ext) = hit[1]
            self._apply(f, counts, overdue, nearing, schedule, summary, unpaid, trend, clinicians, not_done)
            self._apply_categories(f, cats, ext)
            return
        conn = db_core.get_connection()
        try:
            counts = reports_queries.get_request_counts(conn=conn, **q)
            overdue = reports_queries.get_overdue_visits(conn=conn, **q)
            nearing = reports_queries.get_nearing_target(conn=conn, **q)
            schedule = reports_queries.get_daily_schedule(conn=conn, date_str=today.isoformat(), **q)
            summary = reports_queries.get_revenue_summary(conn=conn, date_from=f["date_from"], date_to=f["date_to"], **q)
            unpaid = reports_queries.get_unpaid_balances(conn=conn, date_from=f["date_from"], date_to=f["date_to"], **q)
            trend = reports_queries.get_visit_trend(conn=conn, date_from=f["date_from"], date_to=f["date_to"], **q)
            clinicians = reports_queries.get_clinician_summary(conn=conn, date_from=f["date_from"],
                                                               date_to=f["date_to"], **q)
            not_done = reports_queries.get_not_done_summary(conn=conn, date_from=f["date_from"], date_to=f["date_to"], **q)
            cats = reports_queries.get_category_summary(conn=conn, date_from=f["date_from"], date_to=f["date_to"], **q)
            ext = reports_queries.get_extended_summary(conn=conn, date_from=f["date_from"], date_to=f["date_to"],
                                                       staff_id=f["staff_id"])
        finally:
            conn.close()
        self._cache = {key: (_time.monotonic(), (counts, overdue, nearing, schedule, summary, unpaid, trend, clinicians,
                                                 not_done, cats, ext))}
        self._apply(f, counts, overdue, nearing, schedule, summary, unpaid, trend, clinicians, not_done)
        self._apply_categories(f, cats, ext)

    def _apply_categories(self, f: dict, cats: list, ext: dict) -> None:
        """The sub-category breakdown and the Extended Care tab (hidden when another service is filtered)."""
        self.by_category.set_rows(cats)
        t = ext["totals"]
        self.ext_summary.setText(
            f"{t['shifts']} shift(s)  ·  {t['hours']:,} care hours  ·  {t['patients']} patient(s)  ·  "
            f"{t['packages']} package(s), {t['open_packages']} still running  ·  billed {data.money(t['amount'])} EGP, "
            f"unpaid {data.money(t['remaining'])} EGP")
        self.ext_items.set_rows(ext["by_item"])
        self.ext_patients.set_rows(ext["by_patient"])
        idx = self.break_tabs.indexOf(self.ext_summary.parentWidget())
        svc = f["service_type"]
        self.break_tabs.setTabVisible(idx, svc in ("", "extended"))
        self.break_tabs.setTabText(idx, f"Extended care ({t['shifts']})")
        if svc == "extended" and getattr(self, "_last_service", None) != "extended":
            self.break_tabs.setCurrentIndex(idx)
        self._last_service = svc

    def _apply(self, f, counts, overdue, nearing, schedule, summary, unpaid, trend, clinicians, not_done) -> None:
        """Show one set of dashboard numbers (fresh or from the cache)."""
        self._backup_banner()
        totals = summary["totals"]
        self.k_pending.value_label.setText(str(counts["new"]))
        self.k_arr.value_label.setText(str(counts["arranging"]))
        self.k_overdue.value_label.setText(str(len(overdue)))
        self.k_done.value_label.setText(str(totals.get("total_visits") or 0))
        self.k_rev.value_label.setText(data.money(totals.get("total_amount")))
        self.k_unpaid.value_label.setText(data.money(sum(float(u.get("remaining_amount") or 0) for u in unpaid)))

        self.overdue.set_rows(overdue[:200], row_color=lambda r: "#c0392b")
        for n in nearing:
            n["remaining"] = int(n.get("package_total") or 0) - int(n.get("completed_sessions") or 0)
        self.nearing.set_rows(nearing)
        self.unpaid.set_rows(unpaid[:200])
        self.tabs.setTabText(0, f"Overdue ({len(overdue)})")
        self.tabs.setTabText(1, f"Nearing target ({len(nearing)})")
        self.tabs.setTabText(2, f"Unpaid ({len(unpaid)})")
        self.today_title.setText(f"Today's schedule  ·  {len(schedule)}")
        self.today.set_rows(schedule)

        self.revenue.set_rows(summary["by_service"])
        self.by_clinician.set_rows(clinicians)
        self.by_payment.set_rows(summary["by_payment_method"])
        self.not_done.set_rows(not_done["by_reason"])
        self.k_notdone.value_label.setText(str(not_done["count"]))
        self.rev_title.setText(f"Breakdown  ·  {totals.get('total_visits') or 0} visit(s)")
        self._draw_trend(trend)
        self._scope_text(f)
        self.updated.setText(f"Updated {datetime.datetime.now().strftime('%H:%M')}")

    def _backup_banner(self) -> None:
        from .. import alerts
        banner = getattr(self, "backup_banner", None)
        if banner is None:
            return
        try:
            age = alerts.backup_age_hours()
        except Exception:
            age = None
        if age is not None and age <= alerts.BACKUP_MAX_AGE_H:
            banner.hide()
            return
        banner.setText("No backup has been made yet. Open Settings & Tools > Backup & restore and make one now."
                       if age is None else f"The last backup is {int(age // 24)} day(s) old. Make a backup now (Settings & Tools > Backup & restore).")
        banner.show()

    def _draw_trend(self, trend: dict) -> None:
        self._trend = trend
        bucket = trend["bucket"]
        money = self._metric == "amount"
        loc = QLocale()
        pts = []
        for p in trend["points"]:
            d = p["key"]
            if bucket == "month":
                y, m = int(d[:4]), int(d[5:7])
                label = loc.toString(QDate(y, m, 1), "MMM yy")
                when = loc.toString(QDate(y, m, 1), "MMMM yyyy")
            else:
                qd = QDate.fromString(d, "yyyy-MM-dd")
                label = loc.toString(qd, "d MMM")
                when = (f"{d} →" if bucket == "week" else d)
            tip = f"{when}\n{p['visits']} visit(s)  ·  {data.money(p['amount'])} EGP"
            pts.append((label, float(p["amount"] if money else p["visits"]), i18n.tr(tip)))
        self.chart.value_format = "{:,.0f}" if money else "{:g}"
        self.chart.clickable = bucket != "day" or len(pts) > 1
        self.chart.set_points(pts)
        names = ({"day": "Billed per day (EGP)", "week": "Billed per week (EGP)", "month": "Billed per month (EGP)"} if money else
                 {"day": "Visits per day", "week": "Visits per week", "month": "Visits per month"})
        self.trend_title.setText(names.get(bucket, "Visits over time"))

    def _scope_text(self, f: dict) -> None:
        if f["date_from"] or f["date_to"]:
            span = f"{f['date_from'] or '…'} → {f['date_to'] or '…'}"
        else:
            span = i18n.tr("All time")
        bits = [span, self.service.currentText() if f["service_type"] else i18n.tr("All services"),
                self.clinician.currentText().split("  (")[0] if f["staff_id"] else i18n.tr("All clinicians")]
        self.scope.setText("  ·  ".join(bits))
        self.scope.setToolTip("  ·  ".join(bits))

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
