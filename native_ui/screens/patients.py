"""Patients screen: patient registry, possible duplicates and the merge hub.

Besides the directory (search, add, edit, PIN reassignment) this is where duplicate patients and
temporary WhatsApp PINs ("WA-...") are cleaned up: pick two or more records, choose the one to keep,
and their visits and requests move to it. A backup is made first.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)

import db
from .. import data, i18n
from ..dialogs import PatientDialog
from ..widgets import Column, DataTable, card, confirm, info, title_row, warn
from .base import Screen

FILTERS = [
    ("all", "All patients"),
    ("visits", "With completed visits"),
    ("requests", "With intake requests"),
    ("temp", "WhatsApp / temporary PINs"),
    ("duplicates", "Possible duplicates"),
    ("cleared", "Duplicate alert cleared"),
]


def _progress(_v, r: dict) -> str:
    target = int(r.get("target_sessions") or 0)
    return f"{r.get('visits', 0)} / {target}" if target else str(r.get("visits", 0))


def _flags(_v, r: dict) -> str:
    bits = []
    if r.get("is_potential_duplicate"):
        bits.append("Possible duplicate")
    elif r.get("duplicate_alert_cleared"):
        bits.append("Not a duplicate")
    if r.get("is_temp_pin"):
        bits.append("Temporary PIN")
    return " · ".join(i18n.tr(b) for b in bits)


def suggest_target(rows: list[dict]) -> dict:
    """The record to keep: a real (non-WhatsApp) PIN first, then the one with the most visits and requests."""
    return sorted(rows, key=lambda r: (bool(r.get("is_temp_pin")), -(r.get("visits_count") or 0),
                                       -(r.get("requests_count") or 0), r["pin"]))[0]


class MergeDialog(QDialog):
    """Choose which patient to keep and review what will move before merging."""

    def __init__(self, parent, rows: list[dict]) -> None:
        super().__init__(parent)
        self.rows = rows
        self.setWindowTitle("Merge patients")
        self.setMinimumWidth(860)
        lay = QVBoxLayout(self)
        intro = QLabel("The record you keep stays; the others are merged into it and then deleted. Their visits "
                       "and requests move to the kept patient, and a missing phone, district, Arabic name or "
                       "session target is filled in from them. A backup is made first.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        lay.addWidget(QLabel("Patient to keep"))
        self.keep = QComboBox()
        for r in rows:
            self.keep.addItem(f"{r['name']}  ·  {r['pin']}  ·  {r['visits_count']} visit(s), {r['requests_count']} request(s)",
                              r["pin"])
        self.keep.setCurrentIndex(max(0, self.keep.findData(suggest_target(rows)["pin"])))
        self.keep.currentIndexChanged.connect(self._summary)
        lay.addWidget(self.keep)

        self.table = DataTable([
            Column("pin", "PIN", 110), Column("name", "Name", stretch=True, entity="patient"), Column("name_ar", "Arabic name", 160),
            Column("phone", "Phone", 120), Column("visits_count", "Visits", 60, "right"),
            Column("requests_count", "Requests", 80, "right"), Column("role", "Action", 160),
        ], "")
        self.table.setMinimumHeight(170)
        lay.addWidget(self.table)
        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.result_label.setStyleSheet("font-weight:600;")
        lay.addWidget(self.result_label)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = box.button(QDialogButtonBox.Ok)
        self.ok.setText("Merge")
        self.ok.setObjectName("primary")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        self._summary()
        i18n.apply(self)

    def target_pin(self) -> str:
        return str(self.keep.currentData())

    def source_pins(self) -> list[str]:
        return [r["pin"] for r in self.rows if r["pin"] != self.target_pin()]

    def _summary(self) -> None:
        keep = self.target_pin()
        rows = [{**r, "role": "Keep" if r["pin"] == keep else "Merge and delete"} for r in self.rows]
        self.table.set_rows(rows, row_color=lambda r: "#0B7A3B" if r["role"] == "Keep" else "#c0392b")
        moved_v = sum(r["visits_count"] for r in self.rows if r["pin"] != keep)
        moved_r = sum(r["requests_count"] for r in self.rows if r["pin"] != keep)
        self.result_label.setText(i18n.tr(f"{len(self.rows) - 1} record(s) will be merged: {moved_v} visit(s) and "
                                    f"{moved_r} request(s) move to {keep}."))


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

        pills = QHBoxLayout()
        self.pill_total = QLabel("")
        self.pill_clinical = QLabel("")
        self.pill_temp = QLabel("")
        self.pill_dups = QPushButton("")
        self.pill_dups.setFlat(True)
        self.pill_dups.clicked.connect(lambda: self.filter.setCurrentIndex(self.filter.findData("duplicates")))  # type: ignore[has-type]
        for w in (self.pill_total, self.pill_clinical, self.pill_temp):
            w.setObjectName("muted")
            pills.addWidget(w)
        pills.addWidget(self.pill_dups)
        pills.addStretch(1)
        root.addLayout(pills)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, Arabic name, PIN or phone")
        self.search.textChanged.connect(self._filter)
        self.filter = QComboBox()
        for key, label in FILTERS:
            self.filter.addItem(label, key)
        self.filter.currentIndexChanged.connect(self._filter)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.filter)
        bar.addWidget(self.count)
        root.addLayout(bar)

        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("pin", "PIN", 110),
            Column("name", "Name", stretch=True, entity="patient"),
            Column("name_ar", "Arabic name", 190),
            Column("phone", "Phone", 120),
            Column("district", "District", 110),
            Column("visits", "Visits / target", 110, "right", fmt=_progress),
            Column("billed", "Billed (EGP)", 100, "right", fmt=lambda v, r: data.money(v)),
            Column("requests_count", "Requests", 80, "right"),
            Column("flags", "Flags", 250, fmt=_flags),
        ], "No patients yet. Use “New patient”.")
        self.table.table.doubleClicked.connect(lambda *_: self._edit())
        self.table.table.itemSelectionChanged.connect(self._sync_buttons)
        lay.addWidget(self.table)
        root.addWidget(box, 1)

        btns = QHBoxLayout()
        edit = QPushButton("Edit")
        edit.clicked.connect(self._edit)
        self.merge_btn = QPushButton("Merge selected…")
        self.merge_btn.setToolTip("Select two or more patients (Ctrl+click) to merge duplicates")
        self.merge_btn.clicked.connect(self._merge)
        self.merge_btn.setEnabled(False)
        self.clear_btn = QPushButton("Not a duplicate")
        self.clear_btn.setToolTip("Clear the possible-duplicate alert for the selected patients")
        self.clear_btn.clicked.connect(self._clear_alert)
        self.clear_btn.setEnabled(False)
        self.restore_btn = QPushButton("Restore alert")
        self.restore_btn.setToolTip("Switch the possible-duplicate alert back on for the selected patients")
        self.restore_btn.clicked.connect(self._restore_alert)
        self.restore_btn.setEnabled(False)
        btns.addWidget(edit)
        btns.addWidget(self.merge_btn)
        btns.addWidget(self.clear_btn)
        btns.addWidget(self.restore_btn)
        btns.addStretch(1)
        root.addLayout(btns)

    def show_search(self, text: str) -> None:
        self.filter.setCurrentIndex(0)
        self.search.setText(text)

    def refresh(self) -> None:
        log = db.get_patient_data_log()
        billed = {p["pin"]: p["billed"] for p in data.patients()}
        self._all = []
        for p in log["patients"]:
            self._all.append({**p, "visits": p["visits_count"], "billed": billed.get(p["pin"], p["total_billed"])})
        s = log["summary"]
        self.pill_total.setText(f"Total patients: {s['total']}")
        self.pill_clinical.setText(f"Clinical PINs: {s['clinical']}")
        self.pill_temp.setText(f"WhatsApp / temporary PINs: {s['temp_wa']}")
        self.pill_dups.setText(f"Possible duplicates: {s['potential_duplicates']}")
        self.pill_dups.setStyleSheet("color:#c0392b; font-weight:600;" if s["potential_duplicates"] else "color:#52606D;")
        self._filter()

    def _filter(self) -> None:
        needle = self.search.text().strip().casefold()
        mode = self.filter.currentData()

        def keep(p: dict) -> bool:
            if needle and needle not in f"{p['pin']} {p['name']} {p['name_ar']} {p['phone']} {p['district']}".casefold():
                return False
            return {"all": True, "visits": p["visits_count"] > 0, "requests": p["requests_count"] > 0,
                    "temp": p["is_temp_pin"], "duplicates": p["is_potential_duplicate"],
                    "cleared": p.get("duplicate_alert_cleared", False)}.get(mode, True)

        rows = [p for p in self._all if keep(p)]
        self.table.set_rows(rows)
        self.count.setText(f"{len(rows)} of {len(self._all)}")
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        rows = self.table.selected_rows()
        self.merge_btn.setEnabled(len(rows) >= 2)
        self.clear_btn.setEnabled(any(r.get("is_potential_duplicate") for r in rows))
        self.restore_btn.setEnabled(any(r.get("duplicate_alert_cleared") for r in rows))

    def _clear_alert(self) -> None:
        pins = [r["pin"] for r in self.table.selected_rows() if r.get("is_potential_duplicate")]
        if not pins:
            warn(self, "Nothing selected", "Select patients that show a possible-duplicate alert.")
            return
        db.clear_duplicate_alert(pins)
        self.status.emit(f"Duplicate alert cleared for {len(pins)} patient(s)")
        self.changed.emit()

    def _restore_alert(self) -> None:
        pins = [r["pin"] for r in self.table.selected_rows() if r.get("duplicate_alert_cleared")]
        if pins:
            db.restore_duplicate_alert(pins)
            self.status.emit(f"Duplicate alert restored for {len(pins)} patient(s)")
            self.changed.emit()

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

    def _merge(self) -> None:
        rows = self.table.selected_rows()
        if len(rows) < 2:
            warn(self, "Select patients", "Select two or more patients to merge.")
            return
        dlg = MergeDialog(self, rows)
        if not dlg.exec():
            return
        keep, sources = dlg.target_pin(), dlg.source_pins()
        if not confirm(self, "Merge patients",
                       f"Merge {len(sources)} record(s) into {keep} and delete them? A backup is made first.", "Merge"):
            return
        from .. import undo
        before = undo.mark()
        try:
            res = db.merge_physio_patients(sources, keep)
        except Exception as exc:
            warn(self, "Merge failed", str(exc) + "\n\nNothing was changed.")
            return
        m = res["merge_summary"]
        info(self, "Merge complete",
             f"{m['merged_count']} record(s) merged into {m['target_pin']}: {m['visits_moved']} visit(s) and "
             f"{m['requests_moved']} request(s) moved.\nBackup made first: {m['backup']}")
        self.status.emit(f"Merged {m['merged_count']} patient record(s) into {m['target_pin']}")
        self.changed.emit()
        undo.offer(f"{m['merged_count']} patient record(s) merged into {m['target_pin']}", m.get("backup"), before)
