"""Settings & Tools > Receipt cleanup."""

from __future__ import annotations


from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

import db
from .. import data, i18n
from ..widgets import Column, DataTable, warn
from .base import Screen




# ---------------------------------------------------------------------------------------------
class ReceiptsTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        lay.addWidget(self.summary)
        cols = [
            Column("id", "Visit", 70, "right"),
            Column("visit_date", "Date", 95, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 110, fmt=lambda v, r: data.service_name(v)),
            Column("receipt_number", "Receipt #", 150, fmt=lambda v, r: v or "—"),
            Column("amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
        ]
        self.tabs = QTabWidget()
        self.blank = DataTable(cols, "No visits are missing a receipt number.")
        self.dups = DataTable(cols, "No duplicate receipt numbers.")
        self.tabs.addTab(self.blank, "Missing receipt")
        self.tabs.addTab(self.dups, "Duplicate receipt")
        lay.addWidget(self.tabs, 1)
        btns = QHBoxLayout()
        fix = QPushButton("Set receipt number…")
        fix.setObjectName("primary")
        fix.clicked.connect(self._fix)
        hint = QLabel("Receipt numbers are never invented: enter the real number from the hospital receipt.")
        hint.setObjectName("muted")
        btns.addWidget(fix)
        btns.addWidget(hint, 1)
        lay.addLayout(btns)

    def refresh(self) -> None:
        items = db.get_receipt_cleanup_items()
        self.blank.set_rows(items["blanks"])
        self.dups.set_rows(items["duplicates"])
        self.tabs.setTabText(0, f"Missing receipt ({items['blank_count']})")
        self.tabs.setTabText(1, f"Duplicate receipt ({items['duplicate_group_count']} groups)")
        self.summary.setText(f"{items['blank_count']} visit(s) without a receipt number; "
                             f"{items['duplicate_group_count']} receipt number(s) used on more than one visit "
                             "(one receipt covering several services of the same patient is normal).")

    def _fix(self) -> None:
        table = self.blank if self.tabs.currentIndex() == 0 else self.dups
        row = table.selected_row()
        if not row:
            warn(self, "Nothing selected", "Select a visit first.")
            return
        prompt = i18n.tr(f"{row.get('patient_name', '')}  ·  {str(row.get('visit_date') or '')[:10]}\nReceipt number:")
        text, ok = QInputDialog.getText(self, i18n.tr(f"Receipt for visit #{row['id']}"), prompt,
                                        QLineEdit.Normal, row.get("receipt_number") or "")
        if not ok:
            return
        try:
            db.fix_visit_receipt(int(row["id"]), text)
        except Exception as exc:
            warn(self, "Could not save", str(exc))
            return
        self.owner.status.emit(f"Receipt saved for visit #{row['id']}")
        self.owner.changed.emit()
