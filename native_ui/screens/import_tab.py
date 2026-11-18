"""Settings & Tools > Excel import of visits."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

import db
from .. import data, i18n
from ..widgets import Column, DataTable, confirm, info, warn
from .base import Screen


from .tools_common import _h


# ---------------------------------------------------------------------------------------------
class ImportTab(QWidget):
    """Check an Excel workbook first (dry run), then add only the verified visits."""

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        self.path = ""
        self.result: dict | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)

        top = QHBoxLayout()
        choose = QPushButton("Choose Excel file…")
        choose.setObjectName("primary")
        choose.clicked.connect(self._choose)
        self.file_label = QLabel("No file chosen")
        self.file_label.setObjectName("muted")
        self.file_label.setProperty("is_data", True)  # shows a file name once chosen
        self.add_btn = QPushButton("Add verified visits")
        self.add_btn.setEnabled(False)
        self.add_btn.clicked.connect(self._commit)
        top.addWidget(choose)
        top.addWidget(self.file_label, 1)
        top.addWidget(self.add_btn)
        lay.addLayout(top)

        self.summary = QLabel("Step 1: choose a workbook (.xlsx). It is checked first and nothing is added yet.")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)

        self.issues = DataTable([
            Column("severity", "Severity", 80, fmt=lambda v, r: str(v or "").title()),
            Column("category", "Finding", 230),
            Column("location", "Where", 170),
            Column("detail", "Detail", stretch=True),
            Column("action", "What happens", 260),
        ], "No findings yet.")
        lay.addWidget(self.issues, 3)
        lay.addWidget(_h("Visits that would be added (first 25)"))
        self.preview = DataTable([
            Column("visit_date", "Date", 95),
            Column("patient_pin", "PIN", 100),
            Column("service_name", "Service", stretch=True),
            Column("receipt_number", "Receipt #", 140, fmt=lambda v, r: v or "—"),
            Column("amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
        ], "Nothing new to add.")
        lay.addWidget(self.preview, 2)

    def refresh(self) -> None:
        pass  # keeps the last check on screen

    def _choose(self) -> None:
        start = os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, i18n.tr("Choose Excel workbook"), start,
                                                  i18n.tr("Excel workbook (*.xlsx)"))
        if not path:
            return
        self.path = path
        self.file_label.setText(os.path.basename(path))
        self._check()

    def _run(self, commit: bool) -> dict | None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return db.validate_or_import_excel_file(self.path, original_filename=os.path.basename(self.path),
                                                    commit=commit, service_type="all")
        except Exception as exc:
            warn(self, "Could not read the workbook", str(exc))
            return None
        finally:
            QApplication.restoreOverrideCursor()

    def _check(self) -> None:
        res = self._run(commit=False)
        self.result = res
        if res is None:
            self.add_btn.setEnabled(False)
            return
        sm = res["summary"]
        sev: dict[str, int] = {}
        for it in res["issues"]:
            sev[it.get("severity", "info")] = sev.get(it.get("severity", "info"), 0) + 1
        ready = int(sm.get("new_visits_ready") or 0)
        counts_line = (
            f"{sm.get('total_raw_rows', 0)} row(s) read  ·  {sm.get('clean_visits_ready', 0)} valid  ·  "
            f"{sm.get('already_in_db', 0)} already in the database  ·  "
            f"{sm.get('receipt_conflicts', 0)} receipt conflict(s)  ·  "
            f"{sev.get('error', 0)} error(s), {sev.get('warning', 0)} warning(s)"
        )
        verdict = f"{ready} new visit(s) ready to add." if ready else "Nothing new to add."
        self.summary.setText(counts_line + "\n" + verdict)
        order = {"error": 0, "warning": 1, "info": 2}
        self.issues.set_rows(sorted(res["issues"], key=lambda i: order.get(str(i.get("severity") or ""), 3)),
                             row_color=lambda r: {"error": "#c0392b", "warning": "#b45309"}.get(str(r.get("severity") or "")))
        self.preview.set_rows(res.get("preview_visits", []))
        self.add_btn.setText(f"Add {ready} verified visit(s)" if ready else "Add verified visits")
        self.add_btn.setEnabled(ready > 0)

    def _commit(self) -> None:
        if not self.result:
            return
        ready = int(self.result["summary"].get("new_visits_ready") or 0)
        question = (f"Add {ready} verified visit(s) from {os.path.basename(self.path)}?\n\n"
                    "A backup is made first. Rows with errors are left out.")
        if not confirm(self, "Add visits", question, "Add"):
            return
        res = self._run(commit=True)
        if res is None:
            return
        info(self, "Import complete",
             f"{res['committed_count']} visit(s) added.\nBackup made first: {res.get('backup', '')}")
        self.owner.status.emit(f"Imported {res['committed_count']} visit(s) from {os.path.basename(self.path)}")
        self.owner.changed.emit()
        self._check()
