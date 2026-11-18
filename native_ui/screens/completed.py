"""Completed Visits screen: done visits by specialty, not-done log with reopen, Excel export."""

from __future__ import annotations

import os

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTabBar, QVBoxLayout,
)

from .. import data, i18n, privacy
from ..widgets import Column, DataTable, card, info, title_row, warn
from .base import Screen


class CompletedScreen(Screen):
    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        self.export_btn = QPushButton("Export to Excel")
        self.export_btn.clicked.connect(self._export)
        root.addLayout(title_row("Completed Visits", self.export_btn))

        self.tabs = QTabBar()
        self.tabs.addTab("All")
        self._tab_keys = [""]
        for key, name in data.services():
            self.tabs.addTab(name)
            self._tab_keys.append(key)
        self.tabs.currentChanged.connect(self.refresh)
        root.addWidget(self.tabs)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by PIN, name, mobile, receipt or clinician")
        self.search.textChanged.connect(self.refresh)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.summary)
        root.addLayout(bar)

        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("id", "Request", 110),
            Column("scheduled_at", "Visit date", 135, fmt=lambda v, r: (str(v or "")[:10] + " " + str(r.get("scheduled_time") or "")).strip() or "—"),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 150, fmt=lambda v, r: data.service_name(v)),
            Column("service_detail", "Sub-category", 190, fmt=lambda v, r: v or "—"),
            Column("staff_name", "Clinician", stretch=True, fmt=lambda v, r: v or "—"),
            Column("receipt_number", "Receipt #", 140, fmt=lambda v, r: v or "—"),
            Column("payment_method", "Payment", 80),
            Column("total_amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
        ], "No visits to show.")
        lay.addWidget(self.table)
        root.addWidget(box, 1)


    def show_search(self, text: str) -> None:
        self.tabs.setCurrentIndex(0)
        self.search.setText(text)

    def refresh(self) -> None:
        key = self._tab_keys[max(0, self.tabs.currentIndex())]
        rows = data.requests("done", key, self.search.text().strip())
        self.table.set_rows(rows)
        total = sum(float(r.get("total_amount") or 0) for r in rows)
        self.summary.setText(f"{len(rows)} visit(s)  ·  {data.money(total)} EGP")
        self._rows = rows

    def _export(self) -> None:
        rows = getattr(self, "_rows", [])
        if not rows:
            info(self, "Nothing to export", "There are no visits in the current view.")
            return
        if not privacy.confirm_export(self, "completed_visits", len(rows)):
            return
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        # File name carries no patient data (just the view and the date).
        import datetime
        suggested = os.path.join(docs, f"homecare_done_{datetime.date.today().isoformat()}.xlsx")
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("Export to Excel"), suggested,
                                                  i18n.tr("Excel workbook (*.xlsx)"))
        if not path:
            return
        try:
            from openpyxl import Workbook
            wb = Workbook()
            ws = wb.active
            ws.title = "Visits"
            ws.sheet_view.rightToLeft = False
            heads = ["Request", "Visit date", "PIN", "Patient", "Service", "Clinician", "Receipt #",
                     "Payment", "Amount (EGP)", "Not-done reason"]
            if privacy.prefs()["watermark"]:
                ws.append([privacy.notice()])
            ws.append(heads)
            for r in rows:
                ws.append(privacy.mask_row_values(heads, [
                    r["id"], str(r.get("scheduled_at") or "")[:10], r.get("patient_pin"),
                    r.get("patient_name") or "", data.service_name(r.get("service_type", "")),
                    r.get("staff_name") or "", r.get("receipt_number") or "", r.get("payment_method") or "",
                    float(r.get("total_amount") or 0), r.get("not_done_reason") or ""]))
            for col, width in zip("ABCDEFGHIJ", (14, 12, 12, 32, 18, 28, 16, 12, 14, 28)):
                ws.column_dimensions[col].width = width
            wb.save(path)
        except Exception as exc:
            warn(self, "Export failed", str(exc))
            return
        privacy.record_export("completed_visits", path, len(rows), "xlsx")
        self.status.emit(f"Exported {len(rows)} row(s) to {os.path.basename(path)}")
