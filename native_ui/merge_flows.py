"""Merge flows used from the details panel and the edit dialog: merge a patient, or merge a request with a visit."""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

import db
from . import data, i18n
from .dialogs import _buttons, ask_choice
from .widgets import Column, DataTable, confirm, info, warn


def merge_patient_into_registered(parent, source_pin: str) -> str:
    """Pick a registered patient, confirm, merge `source_pin` into it. Returns the kept PIN, or "" if nothing happened."""
    rows = [p for p in data.patients() if str(p["pin"]) != str(source_pin) and not str(p["pin"]).upper().startswith("WA-")]
    if not rows:
        info(parent, "Merge", "There is no registered patient to merge with.")
        return ""
    options = [(f"{p['name']}  ·  {p['pin']}  ·  {p.get('phone') or '—'}", p["pin"]) for p in rows]
    target = ask_choice(parent, "Merge with a registered patient", "Registered patient to keep:", options)
    if not target:
        return ""
    if not confirm(parent, "Merge patients",
                   f"Merge {source_pin} into {target}? Their visits and requests move to {target}, and {source_pin} is "
                   "deleted. A backup is made first.", "Merge"):
        return ""
    try:
        db.merge_physio_patients([str(source_pin)], str(target))
    except Exception as exc:
        warn(parent, "Merge failed", f"{exc}\n\nNothing was changed.")
        return ""
    return str(target)


class VisitPickerDialog(QDialog):
    """Choose the existing visit a request should be merged with."""

    def __init__(self, parent, req: dict) -> None:
        super().__init__(parent)
        self.req = req
        self.visit_id: int | None = None
        self.setWindowTitle("Merge with a visit")
        self.setMinimumSize(780, 460)
        lay = QVBoxLayout(self)
        intro = QLabel("The request becomes Done and takes the visit's clinician, date, receipt, payment and amount. "
                       "A placeholder request that exists for that visit is removed so it is not counted twice. "
                       "A backup is made first.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        self.same = QCheckBox("Only this patient's visits")
        self.same.setChecked(True)
        self.same.toggled.connect(self._load)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search receipt number, date, patient or clinician")
        self.search.textChanged.connect(self._load)
        row.addWidget(self.same)
        row.addWidget(self.search, 1)
        lay.addLayout(row)
        self.table = DataTable([
            Column("visit_date", "Visit date", 100, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", stretch=True, entity=""),
            Column("service_type", "Service", 130, fmt=lambda v, r: data.service_name(v), entity=""),
            Column("staff_name", "Clinician", stretch=True, entity="", fmt=lambda v, r: v or "—"),
            Column("receipt_number", "Receipt #", 120, entity="", fmt=lambda v, r: v or "—"),
            Column("amount", "Amount", 80, "right", fmt=lambda v, r: data.money(v)),
            Column("linked", "Linked request", 130, entity=""),
        ], "No visits found.")
        self.table.table.doubleClicked.connect(lambda *_: self.accept())
        lay.addWidget(self.table, 1)
        lay.addWidget(_buttons(self, "Merge"))
        self._load()
        i18n.apply(self)

    def _load(self, *_: object) -> None:
        text = f"%{self.search.text().strip().lower()}%"
        conn = db.get_connection()
        try:
            q = ("SELECT v.id, v.visit_date, v.patient_pin, p.name AS patient_name, v.service_type, "
                 "COALESCE(sm.name, cs.name, v.doctor_id) AS staff_name, v.receipt_number, v.amount, "
                 "COALESCE((SELECT GROUP_CONCAT(r.id) FROM hc_requests r WHERE r.visit_id = v.id), '') AS linked "
                 "FROM clinical_visits v LEFT JOIN clinical_patients p ON p.pin = v.patient_pin "
                 "LEFT JOIN hc_staff_master sm ON sm.id = v.doctor_id LEFT JOIN clinical_staff cs ON cs.id = v.doctor_id "
                 "WHERE 1=1")
            params: list = []
            if self.same.isChecked():
                q += " AND v.patient_pin = ?"
                params.append(self.req.get("patient_pin"))
            if self.search.text().strip():
                q += (" AND (LOWER(v.receipt_number) LIKE ? OR v.visit_date LIKE ? OR LOWER(COALESCE(p.name,'')) LIKE ? "
                      "OR LOWER(COALESCE(sm.name, cs.name, '')) LIKE ?)")
                params += [text] * 4
            q += " ORDER BY v.visit_date DESC, v.id DESC LIMIT 300"
            rows = [dict(r) for r in conn.execute(q, params).fetchall()]
        finally:
            conn.close()
        self.table.set_rows(rows)

    def accept(self) -> None:  # noqa: D102
        r = self.table.selected_row()
        if not r:
            warn(self, "Nothing selected", "Select a visit first.")
            return
        self.visit_id = int(r["id"])
        self.picked = r
        super().accept()


def merge_request_with_visit(parent, req: dict) -> bool:
    """Full flow: pick a visit, merge the patients first if they differ, confirm, link. True when something changed."""
    if req.get("status") == "done" and req.get("visit_id"):
        info(parent, "Merge", "This request is already completed and linked to a visit.")
        return False
    dlg = VisitPickerDialog(parent, req)
    if not dlg.exec() or dlg.visit_id is None:
        return False
    picked = dlg.picked
    if str(picked["patient_pin"]) != str(req.get("patient_pin")):
        if not confirm(parent, "Merge patients",
                       f"The visit belongs to {picked['patient_name']} ({picked['patient_pin']}). Merge {req.get('patient_pin')} "
                       f"into {picked['patient_pin']} first? A backup is made first.", "Merge"):
            return False
        try:
            db.merge_physio_patients([str(req["patient_pin"])], str(picked["patient_pin"]))
        except Exception as exc:
            warn(parent, "Merge failed", f"{exc}\n\nNothing was changed.")
            return False
    elif not confirm(parent, "Merge with a visit",
                     f"Merge {req['id']} with the visit of {str(picked['visit_date'])[:10]} (receipt {picked.get('receipt_number') or '—'})?",
                     "Merge"):
        return False
    try:
        db.link_request_to_visit(req["id"], dlg.visit_id)
    except Exception as exc:
        warn(parent, "Merge failed", f"{exc}\n\nNothing was changed.")
        return False
    info(parent, "Merge complete", "The request is now completed and linked to that visit.")
    return True
