"""Settings & Tools > Audit log."""

from __future__ import annotations

import csv
import datetime
import os
import re
from typing import Any

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

import db_core
from .. import i18n, privacy
from ..widgets import Column, DataTable, info, warn
from .base import Screen




# ---------------------------------------------------------------------------------------------
class AuditTab(QWidget):
    RECORD_TYPES = ["", "request", "visit", "patient", "receipt", "setting", "backup", "export"]

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        bar = QHBoxLayout()
        self.user = QLineEdit()
        self.user.setPlaceholderText("User")
        self.user.setMaximumWidth(140)
        self.d_from = QLineEdit()
        self.d_from.setPlaceholderText("From YYYY-MM-DD")
        self.d_from.setMaximumWidth(140)
        self.d_to = QLineEdit()
        self.d_to.setPlaceholderText("To YYYY-MM-DD")
        self.d_to.setMaximumWidth(140)
        self.rtype = QComboBox()
        for t in self.RECORD_TYPES:
            self.rtype.addItem(t.title() if t else "All records", t)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search record id, note or values")
        for w in (self.user, self.d_from, self.d_to, self.q):
            w.returnPressed.connect(self.refresh)
        self.rtype.currentIndexChanged.connect(self.refresh)
        go = QPushButton("Search")
        go.clicked.connect(self.refresh)
        exp = QPushButton("Export CSV")
        exp.clicked.connect(self._export)
        for box in (self.user, self.d_from, self.d_to, self.rtype):
            bar.addWidget(box)
        bar.addWidget(self.q, 1)
        bar.addWidget(go)
        bar.addWidget(exp)
        lay.addLayout(bar)
        self.table = DataTable([
            Column("created_str", "When", 140),
            Column("user_id", "User", 100),
            Column("record_type", "Record", 80),
            Column("record_id", "ID", 120, fmt=lambda v, r: v or r.get("request_id") or ""),
            Column("action", "Action", 110),
            Column("user_note", "Note", stretch=True),
        ], "No audit events match.")
        lay.addWidget(self.table, 1)
        self._rows: list[dict] = []

    def _filters(self) -> dict[str, Any]:
        return dict(user_id=self.user.text().strip(), date_from=self.d_from.text().strip(),
                    date_to=self.d_to.text().strip(), record_type=self.rtype.currentData() or "",
                    q=self.q.text().strip(), limit=500)

    def refresh(self) -> None:
        for field in (self.d_from, self.d_to):
            t = field.text().strip()
            if t and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
                warn(self, "Date format", "Use dates like 2026-11-17.")
                return
        self._rows = db_core.query_audit_events(**self._filters())
        self.table.set_rows(self._rows)

    def _export(self) -> None:
        if not self._rows:
            info(self, "Nothing to export", "No events match the filters.")
            return
        if not privacy.confirm_export(self, "audit_log", len(self._rows)):
            return
        from .reports import export_dir
        path, _ = QFileDialog.getSaveFileName(
            self, i18n.tr("Export audit log"), os.path.join(export_dir(), f"audit_log_{datetime.date.today().isoformat()}.csv"),
            i18n.tr("CSV (*.csv)"))
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            if privacy.prefs()["watermark"]:
                w.writerow([privacy.notice()])
            w.writerow(["When", "User", "Record type", "Record id", "Action", "Note", "Old value", "New value"])
            for r in self._rows:
                w.writerow([r.get("created_str", ""), r.get("user_id", ""), r.get("record_type", ""),
                            r.get("record_id") or r.get("request_id") or "", r.get("action", ""),
                            r.get("user_note", ""), r.get("old_value_json", ""), r.get("new_value_json", "")])
        privacy.record_export("audit_log", path, len(self._rows), "csv")
        self.owner.status.emit(f"Exported {len(self._rows)} audit event(s)")
