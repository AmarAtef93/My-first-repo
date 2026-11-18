"""Settings & Tools > Staff directory (with the Excel import)."""

from __future__ import annotations

import datetime
import os

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

import db
import security_auth
from .. import data, i18n, staff_import
from ..widgets import Column, DataTable, confirm, info, warn
from .base import Screen




# ---------------------------------------------------------------------------------------------
class StaffTab(QWidget):
    """Staff directory: search plus department and service filters, with a count per department."""

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        self._all: list[dict] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, ID, position or department")
        self.search.textChanged.connect(self._filter)
        self.dept = QComboBox()
        self.dept.setProperty("is_data", True)  # department names come from the staff records
        self.dept.currentIndexChanged.connect(self._filter)
        self.service = QComboBox()
        self.service.addItem("All services", "")
        for key, name in data.services():
            self.service.addItem(name, key)
        self.service.currentIndexChanged.connect(self._filter)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.dept)
        bar.addWidget(self.service)
        bar.addWidget(self.count)
        can_edit = security_auth.CURRENT_ROLE.get() in ("Admin", "Coordinator")
        self.import_btn = QPushButton("Import Excel…")
        self.import_btn.setToolTip("Update staff data from an Excel file (ID, Name, Arabic name, Position, Department, Section, Service)")
        self.import_btn.clicked.connect(self._import)
        self.import_btn.setEnabled(can_edit)
        self.template_btn = QPushButton("Export staff to Excel")
        self.template_btn.setToolTip("Save the current staff list as an Excel file in the format the import expects")
        self.template_btn.clicked.connect(self._export)
        self.arabic_btn = QPushButton("Fill missing Arabic names")
        self.arabic_btn.setToolTip("Suggest an Arabic spelling for every staff member who has none (names typed by hand are kept)")
        self.arabic_btn.clicked.connect(self._fill_arabic)
        self.arabic_btn.setEnabled(can_edit)
        bar.addWidget(self.arabic_btn)
        bar.addWidget(self.template_btn)
        bar.addWidget(self.import_btn)
        lay.addLayout(bar)
        self.table = DataTable([
            Column("id", "ID", 90),
            Column("name", "Name", stretch=True, entity="clinician"),
            Column("arabic_name", "Arabic name", 170),
            Column("position", "Position", 200),
            Column("department", "Department", 170),
            Column("service_type", "Service", 130, fmt=lambda v, r: data.service_name(v) if v else "—"),
        ], "No staff records match.")
        self.table.table.verticalHeader().setDefaultSectionSize(34)
        lay.addWidget(self.table, 1)

    def refresh(self) -> None:
        conn = db.get_connection()
        try:
            self._all = [dict(r) for r in conn.execute(
                "SELECT id, name, COALESCE(arabic_name,'') AS arabic_name, COALESCE(position,'') AS position, "
                "COALESCE(department,'') AS department, COALESCE(service_type,'') AS service_type "
                "FROM hc_staff_master ORDER BY name COLLATE NOCASE")]
        finally:
            conn.close()
        known = {r["id"] for r in self._all}                 # people who exist only in the clinical staff table
        self._all += [{**r, "arabic_name": "", "department": ""} for r in data.staff("") if r["id"] not in known]
        self._all.sort(key=lambda r: str(r["name"]).casefold())
        keep = self.dept.currentData()
        self.dept.blockSignals(True)
        self.dept.clear()
        self.dept.addItem("All departments", "")
        counts: dict[str, int] = {}
        for r in self._all:
            counts[r["department"] or "—"] = counts.get(r["department"] or "—", 0) + 1
        for d, n in sorted(counts.items(), key=lambda kv: kv[0].casefold()):
            self.dept.addItem(f"{d}  ({n})", d if d != "—" else "—")
        self.dept.setCurrentIndex(max(0, self.dept.findData(keep)))
        self.dept.blockSignals(False)
        self._filter()

    def _filter(self) -> None:
        needle = self.search.text().strip().casefold()
        dept, svc = self.dept.currentData() or "", self.service.currentData() or ""
        rows = [r for r in self._all
                if (not needle or needle in f"{r['id']} {r['name']} {r['arabic_name']} {r['position']} {r['department']}".casefold())
                and (not dept or (r["department"] or "—") == dept) and (not svc or r["service_type"] == svc)]
        self.table.set_rows(rows)
        self.count.setText(f"{len(rows)} of {len(self._all)}")

    def _fill_arabic(self) -> None:
        missing = sum(1 for r in self._all if not str(r.get("arabic_name") or "").strip())
        if not missing:
            info(self, "Arabic names", "Every staff member already has an Arabic name.")
            return
        if not confirm(self, "Arabic names", f"Fill a suggested Arabic name for {missing} staff member(s)? Names already typed are "
                       "kept, and you can correct any suggestion with the Excel import. A backup is made first.", "Fill names"):
            return
        res = staff_import.fill_missing_arabic_names()
        self.owner.status.emit(f"Arabic names filled for {res['filled']} staff member(s)")
        self.refresh()

    # ---- Excel import / export ---------------------------------------------------------------
    def _export(self) -> None:
        from .reports import export_dir
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("Export staff to Excel"),
                                              os.path.join(export_dir(), f"staff_{datetime.date.today().isoformat()}.xlsx"),
                                              i18n.tr("Excel workbook (*.xlsx)"))
        if path:
            n = staff_import.export_xlsx(path)
            self.owner.status.emit(f"Exported {n} staff record(s)")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, i18n.tr("Choose the staff Excel file"), "", i18n.tr("Excel workbook (*.xlsx)"))
        if not path:
            return
        try:
            rows, problems = staff_import.read_rows(path)
        except Exception as exc:
            warn(self, "Could not read the file", str(exc))
            return
        if problems:
            warn(self, "Could not read the file", problems[0])
            return
        result = staff_import.plan(rows)
        dlg = StaffImportDialog(self, result, os.path.basename(path))
        if dlg.exec():
            self.owner.status.emit(f"Staff import: {dlg.summary['added']} added, {dlg.summary['updated']} updated")
            self.owner.changed.emit()
            self.refresh()


class StaffImportDialog(QDialog):
    """Preview of an Excel import: what is added, what changes, what is skipped. Nothing is written until Apply."""

    def __init__(self, parent, result: dict, filename: str) -> None:
        super().__init__(parent)
        self.result, self.filename, self.summary = result, filename, {"added": 0, "updated": 0}
        self.setWindowTitle("Import staff from Excel")
        self.setMinimumSize(820, 520)
        lay = QVBoxLayout(self)
        n_new, n_upd, n_bad = len(result["new"]), len(result["updated"]), len(result["invalid"])
        head = QLabel(f"{filename}:  {result['total']} row(s)  ·  {n_new} new  ·  {n_upd} to update  ·  "
                      f"{result['unchanged']} unchanged  ·  {n_bad} skipped")
        head.setStyleSheet("font-weight:700;")
        lay.addWidget(head)
        note = QLabel("A blank cell never erases existing data and nothing is deleted. A backup is made before anything is written.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        rows = []
        for s in result["new"]:
            rows.append({"kind": "New", "id": s["id"], "name": s["name"], "what": ", ".join(f for f in ("position", "department", "service_type") if s[f]) or "—"})
        for u in result["updated"]:
            rows.append({"kind": "Update", "id": u["id"], "name": u["name"],
                         "what": "; ".join(f"{staff_import.LABELS[f]}: {a or '—'} → {b}" for f, (a, b) in u["changes"].items())})
        for b in result["invalid"]:
            rows.append({"kind": "Skipped", "id": b["id"], "name": b["name"], "what": f"Row {b['row']}: {b['reason']}"})
        self.table = DataTable([Column("kind", "Change", 90), Column("id", "ID", 90), Column("name", "Name", 220),
                                Column("what", "Details", stretch=True)], "Nothing to import.", sortable=False)
        self.table.set_rows(rows, row_color=lambda r: "#c0392b" if r["kind"] == "Skipped" else ("#15803d" if r["kind"] == "New" else None))
        lay.addWidget(self.table, 1)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = box.button(QDialogButtonBox.Ok)
        self.ok.setText("Apply import")
        self.ok.setObjectName("primary")
        self.ok.setEnabled(bool(n_new or n_upd))
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        i18n.apply(self)

    def accept(self) -> None:  # noqa: D102
        try:
            self.summary = staff_import.apply(self.result, self.filename)
        except Exception as exc:
            warn(self, "Import failed", f"{exc}\n\nNothing was changed.")
            return
        info(self, "Import complete", f"{self.summary['added']} added, {self.summary['updated']} updated. "
                                      f"Backup made first: {self.summary['backup']}")
        super().accept()
