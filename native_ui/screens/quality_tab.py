"""Settings & Tools > Data quality."""

from __future__ import annotations

import csv
import datetime
import os

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

import db
from .. import i18n, privacy
from ..widgets import Column, DataTable, info, warn
from .base import Screen




# ---------------------------------------------------------------------------------------------
class QualityTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.score = QLabel("")
        self.score.setStyleSheet("font-weight:600; font-size:11pt;")
        lay.addWidget(self.score)
        self.table = DataTable([
            Column("category_label", "Issue", 170),
            Column("severity", "Severity", 80),
            Column("date", "Date", 95, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", 220),
            Column("detail", "Detail", stretch=True),
        ], "No data-quality issues found.")
        lay.addWidget(self.table, 1)
        btns = QHBoxLayout()
        exp = QPushButton("Export issues to CSV")
        exp.clicked.connect(self._export)
        note = QLabel("Read-only check. Fix the records on their own screens; nothing here changes data.")
        note.setObjectName("muted")
        btns.addWidget(exp)
        btns.addWidget(note, 1)
        lay.addLayout(btns)
        self._rows: list[dict] = []

    def refresh(self) -> None:
        audit = db.audit_data_quality()
        s = audit["summary"]
        self.score.setText(f"Data health: {s['data_health_score']}%   ·   {s['total_issues']} issue(s) in "
                           f"{s['total_visits_audited']} visits and {s['total_patients_audited']} patients")
        rows = []
        for it in audit.get("all_issues_flat", []):
            rows.append({**it, "detail": it.get("detail") or it.get("message") or it.get("service_name") or ""})
        self._rows = rows
        self.table.set_rows(rows)

    def _export(self) -> None:
        if not self._rows:
            info(self, "Nothing to export", "No issues found.")
            return
        if not privacy.confirm_export(self, "data_quality", len(self._rows)):
            return
        from .reports import export_dir
        path, _ = QFileDialog.getSaveFileName(
            self, i18n.tr("Export issues"), os.path.join(export_dir(), f"data_quality_{datetime.date.today().isoformat()}.xlsx"),
            i18n.tr("Excel workbook (*.xlsx)") + ";;" + i18n.tr("CSV (*.csv)"))
        if not path:
            return
        if not path.lower().endswith(".csv"):
            from .. import reporting
            if not path.lower().endswith(".xlsx"):
                path += ".xlsx"
            cols: list[reporting.Col] = [("issue", "Issue", "text"), ("severity", "Severity", "text"), ("date", "Date", "date"),
                                         ("pin", "PIN", "text"), ("patient", "Patient", "text"), ("detail", "Detail", "text")]
            rows = [{"issue": r.get("category_label", ""), "severity": r.get("severity", ""), "date": str(r.get("date") or "")[:10],
                     "pin": r.get("patient_pin", ""), "patient": r.get("patient_name", ""), "detail": r.get("detail", "")}
                    for r in self._rows]
            by_issue: dict[str, int] = {}
            for r in rows:
                by_issue[r["issue"]] = by_issue.get(r["issue"], 0) + 1
            summary = [{"issue": k, "count": v} for k, v in sorted(by_issue.items(), key=lambda kv: -kv[1])]
            try:
                reporting.write_xlsx(reporting.Report("data_quality", "Data quality issues", "",
                                                      meta=[("Issues", str(len(rows)))], sections=[
                    reporting.Section("Summary", [("issue", "Issue", "text"), ("count", "Count", "int")], summary,
                                      {"issue": "Total", "count": len(rows)}),
                    reporting.Section("Issues", cols, rows)]), path)
            except Exception as exc:
                warn(self, "Export failed", str(exc))
                return
            privacy.record_export("data_quality", path, len(self._rows), "xlsx")
            self.owner.status.emit(f"Exported {len(self._rows)} issue(s)")
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            heads = ["Issue", "Severity", "Date", "PIN", "Patient", "Detail"]
            if privacy.prefs()["watermark"]:
                w.writerow([privacy.notice()])
            w.writerow(heads)
            for r in self._rows:
                w.writerow(privacy.mask_row_values(heads, [
                    r.get("category_label", ""), r.get("severity", ""), str(r.get("date") or "")[:10],
                    r.get("patient_pin", ""), r.get("patient_name", ""), r.get("detail", "")]))
        privacy.record_export("data_quality", path, len(self._rows), "csv")
        self.owner.status.emit(f"Exported {len(self._rows)} issue(s)")
