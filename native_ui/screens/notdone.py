"""Not Done screen: every request that did not become a visit, with the reason, a reasons summary and Reopen."""

from __future__ import annotations

import datetime
import os

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTabBar, QTabWidget, QVBoxLayout,
)

import db
from .. import data, i18n, privacy
from ..widgets import Column, DataTable, card, info, kpi, title_row, warn
from .base import Screen

PERIODS = [("all", "All time"), ("30", "Last 30 days"), ("90", "Last 90 days"), ("year", "This year")]


def _since(key: str, today: datetime.date | None = None) -> str:
    t = today or datetime.date.today()
    return {"30": (t - datetime.timedelta(days=29)).isoformat(), "90": (t - datetime.timedelta(days=89)).isoformat(),
            "year": t.replace(month=1, day=1).isoformat()}.get(key, "")


class NotDoneScreen(Screen):
    def __init__(self) -> None:
        super().__init__()
        self._rows: list[dict] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        self.export_btn = QPushButton("Export to Excel")
        self.export_btn.clicked.connect(self._export)
        root.addLayout(title_row("Not Done", self.export_btn))

        row = QHBoxLayout()
        self.k_total = kpi("0", "Not-done requests", "#b91c1c", "alert")
        self.k_share = kpi("0%", "Share of all requests", "#b45309", "chart")
        self.k_value = kpi("0.00", "Value not realised (EGP)", "#0369a1", "coin")
        self.k_top = kpi("—", "Most common reason", "#475569", "report")
        for k in (self.k_total, self.k_share, self.k_value, self.k_top):
            row.addWidget(k)
        root.addLayout(row)

        self.tabs = QTabBar()
        self.tabs.addTab("All")
        self._tab_keys = [""]
        for key, name in data.services():
            self.tabs.addTab(name)
            self._tab_keys.append(key)
        self.tabs.currentChanged.connect(self.refresh)
        root.addWidget(self.tabs)

        bar = QHBoxLayout()
        self.period = QComboBox()
        for key, label in PERIODS:
            self.period.addItem(label, key)
        self.category = QComboBox()
        self.category.addItem("All reason types", "")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by PIN, name, mobile, reason or request")
        for w in (self.period, self.category):
            w.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        bar.addWidget(self.period)
        bar.addWidget(self.category)
        bar.addWidget(self.search, 1)
        root.addLayout(bar)

        self.views = QTabWidget()
        self.table = DataTable([
            Column("id", "Request", 120),
            Column("received_at", "Requested", 90, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 170, fmt=lambda v, r: data.service_name(v)),
            Column("not_done_reason", "Reason", 230, fmt=lambda v, r: v or "—"),
            Column("category", "Type", 110, fmt=lambda v, r: v or "—"),
            Column("not_done_stage", "Stage", 100, fmt=lambda v, r: str(v or "").replace("_", " ").title()),
            Column("total_amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
            Column("not_done_note", "Note", 200, fmt=lambda v, r: v or ""),
        ], "No not-done requests for this selection.")
        self.reasons = DataTable([
            Column("reason", "Reason", stretch=True),
            Column("category", "Type", 130),
            Column("count", "Requests", 90, "right"),
            Column("share", "Share", 80, "right", fmt=lambda v, r: f"{v:.0f}%"),
            Column("amount", "Value (EGP)", 120, "right", fmt=lambda v, r: data.money(v)),
        ], "No reasons recorded.")
        self.views.addTab(self.table, "Requests")
        self.views.addTab(self.reasons, "Reasons summary")
        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        bl.addWidget(self.views)
        root.addWidget(box, 1)

        btns = QHBoxLayout()
        self.reopen = QPushButton("Reopen to arrangement")
        self.reopen.setObjectName("primary")
        self.reopen.clicked.connect(self._reopen)
        btns.addWidget(self.reopen)
        btns.addStretch(1)
        root.addLayout(btns)

    # ---- data ---------------------------------------------------------------------------
    def show_search(self, text: str) -> None:
        self.tabs.setCurrentIndex(0)
        self.period.setCurrentIndex(0)
        self.category.setCurrentIndex(0)
        self.search.setText(text)

    def _categories(self) -> dict[str, str]:
        return {r["reason_text"]: r["category"] for r in db.get_not_done_reasons()}

    def refresh(self) -> None:
        cats = self._categories()
        keep = self.category.currentData()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("All reason types", "")
        for c in sorted(set(cats.values())):
            self.category.addItem(c, c)
        self.category.setCurrentIndex(max(0, self.category.findData(keep)))
        self.category.blockSignals(False)

        svc = self._tab_keys[max(0, self.tabs.currentIndex())]
        rows = data.requests("not_done", svc, self.search.text().strip())
        since = _since(self.period.currentData())
        cat = self.category.currentData() or ""
        out = []
        for r in rows:
            r["category"] = cats.get(r.get("not_done_reason") or "", "")
            if since and str(r.get("received_at") or "")[:10] < since:
                continue
            if cat and r["category"] != cat:
                continue
            out.append(r)
        self._rows = out
        self.table.set_rows(out)

        total_all = db.get_connection().execute("SELECT COUNT(*) FROM hc_requests").fetchone()[0] or 1
        value = sum(float(r.get("total_amount") or 0) for r in out)
        by_reason: dict[str, dict] = {}
        for r in out:
            key = r.get("not_done_reason") or "Not recorded"
            g = by_reason.setdefault(key, {"reason": key, "category": r["category"], "count": 0, "amount": 0.0})
            g["count"] += 1
            g["amount"] += float(r.get("total_amount") or 0)
        summary = sorted(by_reason.values(), key=lambda g: (-g["count"], g["reason"]))
        for g in summary:
            g["share"] = 100.0 * g["count"] / max(1, len(out))
        self.reasons.set_rows(summary)
        self.k_total.value_label.setText(str(len(out)))
        self.k_share.value_label.setText(f"{100.0 * len(out) / total_all:.1f}%")
        self.k_value.value_label.setText(data.money(value))
        top = summary[0]["reason"] if summary else "—"
        self.k_top.value_label.setText(top)  # the setter translates it
        self.k_top.value_label.setStyleSheet("font-size:11pt; font-weight:600;")
        self.views.setTabText(0, f"Requests ({len(out)})")

    # ---- actions ------------------------------------------------------------------------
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
        self.status.emit(f"{len(rows)} request(s) reopened to arrangement")
        self.changed.emit()

    def _export(self) -> None:
        rows = self._rows
        if not rows:
            info(self, "Nothing to export", "There are no requests in the current view.")
            return
        if not privacy.confirm_export(self, "not_done", len(rows)):
            return
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        suggested = os.path.join(docs, f"homecare_not_done_{datetime.date.today().isoformat()}.xlsx")
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("Export to Excel"), suggested, i18n.tr("Excel workbook (*.xlsx)"))
        if not path:
            return
        try:
            from openpyxl import Workbook
            wb = Workbook()
            ws = wb.active
            ws.title = "Not done"
            heads = ["Request", "Requested", "PIN", "Patient", "Service", "Reason", "Type", "Stage", "Amount (EGP)", "Note"]
            if privacy.prefs()["watermark"]:
                ws.append([privacy.notice()])
            ws.append(heads)
            for r in rows:
                ws.append(privacy.mask_row_values(heads, [
                    r["id"], str(r.get("received_at") or "")[:10], r.get("patient_pin"), r.get("patient_name") or "",
                    data.service_name(r.get("service_type", "")), r.get("not_done_reason") or "", r.get("category") or "",
                    str(r.get("not_done_stage") or ""), float(r.get("total_amount") or 0), r.get("not_done_note") or ""]))
            for col, width in zip("ABCDEFGHIJ", (14, 12, 14, 30, 18, 36, 14, 14, 14, 36)):
                ws.column_dimensions[col].width = width
            wb.save(path)
        except Exception as exc:
            warn(self, "Export failed", str(exc))
            return
        privacy.record_export("not_done", path, len(rows), "xlsx")
        self.status.emit(f"Exported {len(rows)} row(s) to {os.path.basename(path)}")
