"""Patients screen: directory with progress against the session target."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from .. import data
from ..dialogs import PatientDialog
from ..widgets import Column, DataTable, card, title_row, warn
from .base import Screen


def _progress(_v, r: dict) -> str:
    target = int(r.get("target_sessions") or 0)
    return f"{r.get('visits', 0)} / {target}" if target else str(r.get("visits", 0))


class PatientsScreen(Screen):
    def __init__(self) -> None:
        super().__init__()
        self._all: list[dict] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        add = QPushButton("New patient")
        add.setObjectName("primary")
        add.clicked.connect(self._add)
        root.addLayout(title_row("Patients", add))

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, Arabic name, PIN or phone")
        self.search.textChanged.connect(self._filter)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.count)
        root.addLayout(bar)

        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("pin", "PIN", 110),
            Column("name", "Name", stretch=True),
            Column("name_ar", "Arabic name", 200),
            Column("phone", "Phone", 120),
            Column("district", "District", 120),
            Column("visits", "Sessions", 90, "right", fmt=_progress),
            Column("billed", "Billed (EGP)", 110, "right", fmt=lambda v, r: data.money(v)),
        ], "No patients yet. Use “New patient”.")
        self.table.table.doubleClicked.connect(lambda *_: self._edit())
        lay.addWidget(self.table)
        root.addWidget(box, 1)

        btns = QHBoxLayout()
        edit = QPushButton("Edit")
        edit.clicked.connect(self._edit)
        btns.addWidget(edit)
        btns.addStretch(1)
        root.addLayout(btns)

    def show_search(self, text: str) -> None:
        self.search.setText(text)

    def refresh(self) -> None:
        self._all = data.patients()
        self._filter()

    def _filter(self) -> None:
        needle = self.search.text().strip().casefold()
        rows = [p for p in self._all if not needle or needle in
                f"{p['pin']} {p['name']} {p['name_ar']} {p['phone']}".casefold()]
        self.table.set_rows(rows)
        self.count.setText(f"{len(rows)} of {len(self._all)}")

    def _add(self) -> None:
        if PatientDialog(self).exec():
            self.changed.emit()

    def _edit(self) -> None:
        p = self.table.selected_row()
        if not p:
            warn(self, "Nothing selected", "Select a patient first.")
            return
        if PatientDialog(self, p).exec():
            self.changed.emit()
