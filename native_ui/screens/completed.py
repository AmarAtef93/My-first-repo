"""Completed Visits screen: done visits by specialty, not-done log with reopen, Excel export."""

from __future__ import annotations

import os

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTabBar, QVBoxLayout,
)

import db
from .. import data, i18n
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
        self.kind = QComboBox()
        self.kind.addItem("Done visits", "done")
        self.kind.addItem("Not done", "not_done")
        self.kind.currentIndexChanged.connect(self.refresh)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search patient, PIN, receipt, clinician")
        self.search.textChanged.connect(self.refresh)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        bar.addWidget(self.kind)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.summary)
        root.addLayout(bar)

        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("id", "Request", 110),
            Column("scheduled_at", "Visit date", 95, fmt=lambda v, r: str(v or "")[:10] or "—"),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 110, fmt=lambda v, r: data.service_name(v)),
            Column("staff_name", "Clinician", 170, fmt=lambda v, r: v or "—"),
            Column("receipt_number", "Receipt #", 130, fmt=lambda v, r: v or "—"),
            Column("payment_method", "Payment", 90),
            Column("total_amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
            Column("not_done_reason", "Not-done reason", 170, fmt=lambda v, r: v or ""),
        ], "No visits to show.")
        lay.addWidget(self.table)
        root.addWidget(box, 1)

        btns = QHBoxLayout()
        self.reopen = QPushButton("Reopen to arrangement")
        self.reopen.clicked.connect(self._reopen)
        btns.addWidget(self.reopen)
        btns.addStretch(1)
        root.addLayout(btns)
        self.kind.currentIndexChanged.connect(self._sync_buttons)
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        not_done = self.kind.currentData() == "not_done"
        self.reopen.setVisible(not_done)
        self.table.table.setColumnHidden(8, not not_done)

    def show_search(self, text: str, kind: str = "done") -> None:
        self.tabs.setCurrentIndex(0)
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)))
        self.search.setText(text)

    def refresh(self) -> None:
        key = self._tab_keys[max(0, self.tabs.currentIndex())]
        rows = data.requests(self.kind.currentData(), key, self.search.text().strip())
        self.table.set_rows(rows)
        total = sum(float(r.get("total_amount") or 0) for r in rows)
        self.summary.setText(f"{len(rows)} visit(s)  ·  {data.money(total)} EGP")
        self._rows = rows

    def _reopen(self) -> None:
        rows = self.table.selected_rows()
        if not rows:
            warn(self, "Nothing selected", "Select one or more rows first.")
            return
        for r in rows:
            try:
                db.transition_request_status(r["id"], "reopen", {})
            except Exception as exc:
                warn(self, "Could not reopen", f"{r['id']}: {exc}")
        self.changed.emit()

    def _export(self) -> None:
        rows = getattr(self, "_rows", [])
        if not rows:
            info(self, "Nothing to export", "There are no visits in the current view.")
            return
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        # File name carries no patient data (just the view and the date).
        import datetime
        suggested = os.path.join(docs, f"homecare_{self.kind.currentData()}_{datetime.date.today().isoformat()}.xlsx")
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
            ws.append(["Request", "Visit date", "PIN", "Patient", "Service", "Clinician", "Receipt #",
                       "Payment", "Amount (EGP)", "Not-done reason"])
            for r in rows:
                ws.append([r["id"], str(r.get("scheduled_at") or "")[:10], r.get("patient_pin"),
                           r.get("patient_name") or "", data.service_name(r.get("service_type", "")),
                           r.get("staff_name") or "", r.get("receipt_number") or "", r.get("payment_method") or "",
                           float(r.get("total_amount") or 0), r.get("not_done_reason") or ""])
            for col, width in zip("ABCDEFGHIJ", (14, 12, 12, 32, 18, 28, 16, 12, 14, 28)):
                ws.column_dimensions[col].width = width
            wb.save(path)
        except Exception as exc:
            warn(self, "Export failed", str(exc))
            return
        self.status.emit(f"Exported {len(rows)} row(s) to {os.path.basename(path)}")
