"""Clinical SOP tab: six care pathways with their step tables, timings and safety flags."""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from .. import reporting, sop
from ..widgets import Column, DataTable, card, kpi
from .reports import export_report
from .base import Screen


class SopTab(QWidget):
    log_session = Signal(str)  # service type to prefill in Requests

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        self.key = sop.PATHWAYS[0][0]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)

        chips = QGridLayout()           # every pathway is shown, wrapped over several rows when the window is narrow
        chips.setHorizontalSpacing(6)
        chips.setVerticalSpacing(6)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.chip_btns: dict[str, QPushButton] = {}
        per_row = 4
        for i, (key, name, _svc) in enumerate(sop.PATHWAYS):
            b = QPushButton(name.replace("&", "&&"))  # a lone & would be eaten as a shortcut marker
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.select(k))
            self.group.addButton(b)
            self.chip_btns[key] = b
            chips.addWidget(b, i // per_row, i % per_row)
        for c in range(per_row):
            chips.setColumnStretch(c, 1)
        lay.addLayout(chips)

        self.title = QLabel("")
        self.title.setStyleSheet("font-weight:600; font-size:13pt;")
        self.desc = QLabel("")
        self.desc.setObjectName("muted")
        self.desc.setWordWrap(True)
        lay.addWidget(self.title)
        lay.addWidget(self.desc)

        row = QHBoxLayout()
        self.k_steps = kpi("0", "Steps")
        self.k_out = kpi("0", "Minutes outside hospital")
        self.k_in = kpi("0", "Minutes inside hospital")
        self.k_safe = kpi("0", "Safety-goal steps")
        self.k_role = kpi("—", "Most frequent role")
        for k in (self.k_steps, self.k_out, self.k_in, self.k_safe, self.k_role):
            row.addWidget(k)
        lay.addLayout(row)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search procedures by name, role or code")
        self.search.textChanged.connect(self.render_steps)
        self.all_box = QCheckBox("Search all procedures")
        self.all_box.setChecked(True)
        self.all_box.setToolTip("When ticked, a search looks through every pathway, not only the one selected")
        self.all_box.toggled.connect(self.render_steps)
        self.setting = QComboBox()
        self.setting.addItem("All care settings", "all")
        self.setting.addItem("Hospital hub", "in_hospital")
        self.setting.addItem("Patient home / field", "outside_hospital")
        self.setting.currentIndexChanged.connect(self.render_steps)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.all_box)
        bar.addWidget(self.setting)
        bar.addWidget(self.count)
        lay.addLayout(bar)

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("step_id", "#", 50, "right"),
            Column("pathway_name", "Pathway", 170),
            Column("procedure_code", "Code", 80),
            Column("name", "Clinical protocol and action", stretch=True),
            Column("role", "Assigned role", 190),
            Column("setting", "Care setting", 150, fmt=lambda v, r: sop.SETTING_LABEL.get(v, v or "")),
            Column("minutes", "Minutes", 80, "right"),
            Column("safety", "Safety flag", 110),
        ], "No steps match the filter.")
        self.table.table.setWordWrap(True)       # long protocol texts are shown in full, not cut off with "…"
        bl.addWidget(self.table)
        lay.addWidget(box, 1)

        btns = QHBoxLayout()
        pdf = QPushButton("Export PDF")
        pdf.clicked.connect(lambda: self._export("pdf"))
        xl = QPushButton("Export Excel")
        xl.clicked.connect(lambda: self._export("xlsx"))
        prn = QPushButton("Print")
        prn.clicked.connect(self._print)
        log = QPushButton("Log a session from this SOP")
        log.setObjectName("primary")
        log.clicked.connect(lambda: self.log_session.emit(sop.service_for(self.key)))
        for b in (pdf, xl, prn):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(log)
        lay.addLayout(btns)
        self.select(self.key)

    # ---- data ---------------------------------------------------------------------------
    def select(self, key: str) -> None:
        self.key = key
        self.chip_btns[key].setChecked(True)
        pw = sop.pathway(key)
        self.title.setText(pw.get("procedure_name", ""))
        self.desc.setText(pw.get("description", ""))
        m = sop.metrics(pw["steps"])
        self.k_steps.value_label.setText(str(m["steps"]))
        self.k_out.value_label.setText(f"{m['outside_min']}")
        self.k_in.value_label.setText(f"{m['inside_min']}")
        self.k_safe.value_label.setText(str(m["safety_critical"]))
        self.k_role.value_label.setText(m["primary_role"])
        self.k_role.value_label.setStyleSheet("font-size:11pt; font-weight:600;")
        self.render_steps()

    def _across_all(self) -> bool:
        return bool(self.search.text().strip()) and self.all_box.isChecked()

    def filtered(self) -> list[dict]:
        if self._across_all():
            steps = sop.all_steps()
        else:
            name = next((n for k, n, _s in sop.PATHWAYS if k == self.key), "")
            steps = [{**s, "pathway_key": self.key, "pathway_name": name} for s in sop.pathway(self.key)["steps"]]
        return sop.filter_steps(steps, self.search.text(), self.setting.currentData())

    def render_steps(self) -> None:
        rows = []
        for st in self.filtered():
            rows.append({**st, "minutes": round(float(st.get("work_duration_sec") or 0) / 60.0, 1),
                         "safety": "Safety goal" if sop.is_safety_critical(st) else "Standard"})
        self.table.set_rows(rows, row_color=lambda r: "#c0392b" if r["safety"] == "Safety goal" else None)
        self.table.table.resizeRowsToContents()
        total = len(sop.all_steps()) if self._across_all() else len(sop.pathway(self.key)["steps"])
        self.count.setText(f"{len(rows)} of {total}")

    def refresh(self) -> None:
        self.render_steps()

    # ---- output -------------------------------------------------------------------------
    def _report(self) -> reporting.Report:
        pw = sop.pathway(self.key)
        steps = self.filtered()
        return reporting.sop_report(pw.get("procedure_name", ""), pw.get("description", ""), steps,
                                    sop.metrics(steps))

    def _export(self, ext: str) -> None:
        rep = self._report()
        if rep.is_empty():
            return
        path = export_report(self, rep, ext, f"sop_{self.key}")
        if path:
            self.owner.status.emit(f"Saved {os.path.basename(path)}")

    def _print(self) -> None:
        rep = self._report()
        if not rep.is_empty():
            reporting.print_report(rep, self)
