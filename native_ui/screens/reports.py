"""Reports screen: daily schedule, revenue summary, unpaid balances, patient statement.

Each tab renders a `reporting.Report` on screen and exports/prints that same report.
"""

from __future__ import annotations

import datetime
import os
from typing import Callable

from PySide6.QtCore import QDate, QStandardPaths, Qt
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDateEdit, QFileDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QTabWidget,
    QVBoxLayout, QWidget,
)

import db
from .. import data, privacy, reporting, i18n
from ..dialogs import EditRequestDialog
from ..widgets import Column, DataTable, card, title_row, warn
from .base import Screen

_ALIGN = {"money": "right", "int": "right"}


def export_dir() -> str:
    base = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
    path = os.path.join(base, "HomeCarePortal Exports")
    os.makedirs(path, exist_ok=True)
    return path


def export_report(parent: QWidget, report: "reporting.Report", ext: str, file_stem: str) -> str | None:
    """Ask where to save, write the report as .xlsx or .pdf, and return the path (None if cancelled/failed).

    File names never contain patient names or PINs.
    """
    rows = sum(len(s.rows) for s in report.sections)
    if rows and not privacy.confirm_export(parent, file_stem, rows):
        return None
    name = f"{file_stem}_{datetime.datetime.now():%Y%m%d_%H%M}.{ext}"
    flt = "Excel workbook (*.xlsx)" if ext == "xlsx" else "PDF document (*.pdf)"
    path, _ = QFileDialog.getSaveFileName(parent, i18n.tr(f"Export {ext.upper()}"),
                                          os.path.join(export_dir(), name), i18n.tr(flt))
    if not path:
        return None
    try:
        if ext == "xlsx":
            reporting.write_xlsx(report, path)
        else:
            reporting.write_pdf(report, path)
    except Exception as exc:
        warn(parent, "Export failed", str(exc))
        return None
    privacy.record_export(file_stem, path, rows, ext)
    return path


class ReportTab(QWidget):
    """Controls on top, the report's sections as tables, and Excel / PDF / Print buttons."""

    def __init__(self, owner: "ReportsScreen", build: Callable[[], reporting.Report],
                 controls: list[QWidget], file_stem: str) -> None:
        super().__init__()
        self.owner, self.build, self.file_stem = owner, build, file_stem
        self.report: reporting.Report | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)

        bar = QHBoxLayout()
        for w in controls:
            bar.addWidget(w)
        bar.addStretch(1)
        self.excel = QPushButton("Export Excel")
        self.excel.clicked.connect(lambda: self._export("xlsx"))
        self.pdf = QPushButton("Export PDF")
        self.pdf.clicked.connect(lambda: self._export("pdf"))
        self.print_btn = QPushButton("Print")
        self.print_btn.clicked.connect(self._print)
        self.edit_btn = QPushButton("Edit visit…")
        self.edit_btn.setToolTip("Change the clinician, date, time, receipt or patient details of the selected visit")
        self.edit_btn.clicked.connect(self.edit_selected)
        self.edit_btn.setVisible(file_stem == "daily_schedule")
        for b in (self.edit_btn, self.excel, self.pdf, self.print_btn):
            bar.addWidget(b)
        lay.addLayout(bar)
        self._tables: list = []

        self.subtitle = QLabel("")
        self.subtitle.setObjectName("muted")
        lay.addWidget(self.subtitle)

        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(self.body)
        lay.addWidget(scroll, 1)

    # ---- rendering ----------------------------------------------------------------------
    def refresh(self) -> None:
        try:
            self.report = self.build()
        except Exception as exc:  # report errors are shown, never crash the app
            self.report = None
            self._clear()
            self.subtitle.setText(f"Could not build report: {exc}")
            self._enable(False)
            return
        self._show(self.report)

    def selected_request_id(self) -> str:
        for t in self._tables:
            row = t.selected_row()
            if row and str(row.get("request") or "").startswith("REQ"):
                return str(row["request"])
        return ""

    def edit_selected(self) -> None:
        """Edit the request behind the selected row (daily schedule)."""
        rid = self.selected_request_id()
        if not rid:
            warn(self, "Nothing selected", "Select a visit first.")
            return
        req = db.get_request(rid)
        if not req:
            warn(self, "Not found", f"Request {rid} no longer exists.")
            return
        if EditRequestDialog(self, {**req}).exec():
            self.owner.changed.emit()
            self.refresh()

    def _clear(self) -> None:
        self._tables = []
        while self.body_lay.count():
            item = self.body_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _show(self, rep: reporting.Report) -> None:
        self._clear()
        meta = "   ·   ".join(f"{k}: {v}" for k, v in rep.meta)
        self.subtitle.setText("   ·   ".join(x for x in (rep.subtitle, meta) if x))
        if rep.chart:
            from ..widgets import BarChart
            cbox = card()
            cl = QVBoxLayout(cbox)
            cl.setContentsMargins(10, 10, 10, 10)
            head = QLabel("Billed over time (EGP)")
            head.setStyleSheet("font-weight:600; font-size:11pt;")
            cl.addWidget(head)
            chart = BarChart()
            chart.value_format = "{:,.0f}"
            chart.clickable = False
            chart.setFixedHeight(190)
            chart.set_points([(a, v, i18n.tr(t)) for a, v, t in rep.chart])
            cl.addWidget(chart)
            self.body_lay.addWidget(cbox)
        for sec in rep.sections:
            box = card()
            lay = QVBoxLayout(box)
            lay.setContentsMargins(10, 10, 10, 10)
            if sec.heading:
                h = QLabel(sec.heading)
                h.setStyleSheet("font-weight:600; font-size:11pt;")
                lay.addWidget(h)
            first_text = next((i for i, (_k, _t, kind) in enumerate(sec.columns) if kind == "text"), len(sec.columns) - 1)
            cols = [Column(k, t, max(110, 8 * len(i18n.tr(t)) + 34), _ALIGN.get(kind, "left"),
                           fmt=(lambda v, r, kind=kind: reporting.fmt(v, kind)), stretch=(i == first_text))  # type: ignore[misc]
                    for i, (k, t, kind) in enumerate(sec.columns)]
            table = DataTable(cols, "No data for this selection.")
            table.set_rows(list(sec.rows) + ([sec.totals] if sec.totals else []))
            self._tables.append(table)
            if self.file_stem == "daily_schedule":
                table.table.doubleClicked.connect(lambda *_: self.edit_selected())
            # fixed height: the page scrolls instead of squeezing the tables on top of each other
            table.setFixedHeight(min(380, 48 + 30 * (len(sec.rows) + (1 if sec.totals else 0)) + 6))
            lay.addWidget(table)
            self.body_lay.addWidget(box)
        self.body_lay.addStretch(1)
        self._enable(not rep.is_empty())

    def _enable(self, on: bool) -> None:
        for b in (self.excel, self.pdf, self.print_btn):
            b.setEnabled(on)

    # ---- output -------------------------------------------------------------------------
    def _export(self, ext: str) -> None:
        if self.report is None or self.report.is_empty():
            return
        path = export_report(self, self.report, ext, self.file_stem)
        if path:
            self.owner.status.emit(f"Saved {os.path.basename(path)}")

    def _print(self) -> None:
        if self.report is None or self.report.is_empty():
            return
        rows = sum(len(s.rows) for s in self.report.sections)
        if not privacy.confirm_export(self, self.report.key, rows):
            return
        try:
            if reporting.print_report(self.report, self):
                privacy.record_export(self.report.key, "", rows, "print")
        except Exception as exc:
            warn(self, "Print failed", str(exc))


class ReportsScreen(Screen):
    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        root.addLayout(title_row("Reports"))
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        # Daily schedule
        self.sched_date = self._date_edit(QDate.currentDate())
        self.t_sched = ReportTab(self, lambda: reporting.daily_schedule(self.sched_date.date().toString("yyyy-MM-dd")),
                                 [QLabel("Date"), self.sched_date], "daily_schedule")
        self.sched_date.dateChanged.connect(self.t_sched.refresh)

        # Revenue
        today = QDate.currentDate()
        self.rev_from = self._date_edit(QDate(today.year(), today.month(), 1))
        self.rev_to = self._date_edit(today)
        self.rev_service = QComboBox()
        self.rev_service.addItem("All services", "")
        for key, name in data.services():
            self.rev_service.addItem(name, key)
        self.t_rev = ReportTab(self, lambda: reporting.revenue(self.rev_from.date().toString("yyyy-MM-dd"),
                                                               self.rev_to.date().toString("yyyy-MM-dd"),
                                                               self.rev_service.currentData() or ""),
                               [QLabel("From"), self.rev_from, QLabel("To"), self.rev_to, self.rev_service], "revenue")
        self.rev_service.currentIndexChanged.connect(self.t_rev.refresh)
        self.rev_from.dateChanged.connect(self.t_rev.refresh)
        self.rev_to.dateChanged.connect(self.t_rev.refresh)

        # Unpaid
        self.t_unpaid = ReportTab(self, reporting.unpaid, [], "unpaid_balances")

        # Statement
        self.pat = QComboBox()
        self.pat.setProperty("is_data", True)  # patient list, not interface text
        self.pat.setEditable(True)
        self.pat.setInsertPolicy(QComboBox.NoInsert)
        self.pat.setMinimumWidth(320)
        self.pat.lineEdit().setPlaceholderText("Choose a patient")
        self.t_stmt = ReportTab(self, self._statement, [QLabel("Patient"), self.pat], "statement")
        self.pat.activated.connect(lambda *_: self.t_stmt.refresh())

        self.tabs.addTab(self.t_sched, "Daily schedule")
        self.tabs.addTab(self.t_rev, "Revenue")
        self.tabs.addTab(self.t_unpaid, "Unpaid balances")
        self.tabs.addTab(self.t_stmt, "Patient statement")
        self.tabs.currentChanged.connect(lambda *_: self._current().refresh())

    @staticmethod
    def _date_edit(d: QDate) -> QDateEdit:
        e = QDateEdit(d)
        e.setCalendarPopup(True)
        e.setDisplayFormat("yyyy-MM-dd")
        return e

    def _current(self) -> ReportTab:
        return self.tabs.currentWidget()  # type: ignore[return-value]  # every tab is a ReportTab

    def _statement(self) -> reporting.Report:
        idx = self.pat.currentIndex()
        pin = self.pat.itemData(idx) if idx >= 0 and self.pat.itemText(idx) == self.pat.currentText() else None
        if not pin or str(pin).upper().startswith("WA-"):
            return reporting.Report("statement", "Patient statement", "Choose a patient to see their statement.",
                                    sections=[], landscape=False)
        return reporting.patient_statement(str(pin))

    def refresh(self) -> None:
        keep = self.pat.currentText()
        self.pat.blockSignals(True)
        self.pat.clear()
        for p in data.patients():
            if str(p["pin"]).upper().startswith("WA-"):      # statements are only for patients with a hospital PIN
                continue
            self.pat.addItem(f"{p['name']}  ({p['pin']})", p["pin"])
        comp = QCompleter(self.pat.model(), self.pat)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.pat.setCompleter(comp)
        i = self.pat.findText(keep)
        self.pat.setCurrentIndex(i)
        if i < 0:
            self.pat.setEditText("")
        self.pat.blockSignals(False)
        self._current().refresh()

    def show_search(self, text: str) -> None:
        """Jump from the Dashboard: "revenue|from|to" or "unpaid" (empty dates mean all time)."""
        parts = text.split("|")
        if parts[0] == "revenue":
            a = QDate.fromString(parts[1], "yyyy-MM-dd") if len(parts) > 1 and parts[1] else QDate(2000, 1, 1)
            b = QDate.fromString(parts[2], "yyyy-MM-dd") if len(parts) > 2 and parts[2] else QDate.currentDate()
            self.rev_from.setDate(a)
            self.rev_to.setDate(b)
            self.tabs.setCurrentWidget(self.t_rev)
        elif parts[0] == "unpaid":
            self.tabs.setCurrentWidget(self.t_unpaid)

    def open_statement(self, pin: str) -> None:
        """Used by other screens: show a patient's statement."""
        i = self.pat.findData(pin)
        if i >= 0:
            self.pat.setCurrentIndex(i)
            self.tabs.setCurrentWidget(self.t_stmt)
            self.t_stmt.refresh()
