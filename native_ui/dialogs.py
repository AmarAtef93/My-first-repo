"""Modal dialogs shared by several screens."""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
    QLineEdit, QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget,
)

import db
from . import data, i18n
from .widgets import warn


def _buttons(dialog: QDialog, ok_text: str = "Save") -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.button(QDialogButtonBox.Ok).setText(ok_text)
    box.button(QDialogButtonBox.Ok).setObjectName("primary")
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


def staff_combo(service_type: str = "", include_blank: bool = True) -> QComboBox:
    """Searchable staff selector. currentData() is the staff id ('' when none)."""
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.NoInsert)
    if include_blank:
        combo.addItem("— Unassigned —", "")
    for s in data.staff(service_type):
        label = f"{s['name']}  ·  {s['position']}" if s["position"] else s["name"]
        combo.addItem(label, s["id"])
    comp = QCompleter(combo.model(), combo)
    comp.setCaseSensitivity(Qt.CaseInsensitive)
    comp.setFilterMode(Qt.MatchContains)
    combo.setCompleter(comp)
    combo.setProperty("is_data", True)  # items are staff names, not interface text
    return combo


def to_qdate(text: str) -> QDate:
    text = (text or "").strip()[:10]
    d = QDate.fromString(text, "yyyy-MM-dd")
    return d if d.isValid() else QDate.currentDate()


DEFAULT_TARGET_SESSIONS = 10
TEMP_PIN_PREFIX = "WA-"


def temp_pin_for(phone: str) -> str:
    """Temporary PIN for a patient registered without a hospital PIN: 'WA-' + the phone digits (made unique)."""
    base = TEMP_PIN_PREFIX + (re.sub(r"\D", "", phone) or "NEW")
    conn = db.get_connection()
    try:
        taken = {r[0] for r in conn.execute("SELECT pin FROM clinical_patients WHERE pin LIKE ?", (base + "%",))}
    finally:
        conn.close()
    pin, n = base, 1
    while pin in taken:
        n += 1
        pin = f"{base}-{n}"
    return pin
EXTRA_AREAS = ["Other Alexandria", "East Coast"]


def district_names() -> list[str]:
    """Every Alexandria district (from the route-map data) plus the extra areas, without duplicates."""
    from . import geo
    names = [label.split(" (")[0] for _k, label, _la, _lo in geo.DISTRICTS]
    for extra in EXTRA_AREAS:
        if extra not in names:
            names.append(extra)
    return names


def district_combo(current: str = "") -> QComboBox:
    """Drop-down of districts. currentData() is the English name stored in the database ('' = not specified).

    A value already saved on a patient that is not in the list (old free-text entries) is kept as an extra item,
    so editing a patient never silently changes their district.
    """
    combo = QComboBox()
    combo.addItem("Not specified", "")
    names = district_names()
    for n in names:
        combo.addItem(n, n)
    cur = (current or "").strip()
    if cur:
        i = next((k for k in range(combo.count()) if str(combo.itemData(k)).casefold() == cur.casefold()), -1)
        if i < 0:
            combo.addItem(cur, cur)
            i = combo.count() - 1
        combo.setCurrentIndex(i)
    return combo


class PatientDialog(QDialog):
    """Add or edit a patient."""

    def __init__(self, parent: QWidget | None = None, patient: dict | None = None):
        super().__init__(parent)
        self.patient = patient
        self.setWindowTitle("Edit patient" if patient else "New patient")
        self.setMinimumWidth(420)
        form = QFormLayout()
        self.saved_pin = ""
        self.pin = QLineEdit(patient["pin"] if patient else "")
        self.pin.setMaxLength(20)
        self.pin.setPlaceholderText("Leave empty if the patient has no PIN yet")
        self.name = QLineEdit(patient["name"] if patient else "")
        self.name.setMaxLength(120)
        self.name_ar = QLineEdit(patient.get("name_ar", "") if patient else "")
        self.name_ar.setMaxLength(120)
        self.name_ar.setLayoutDirection(Qt.RightToLeft)
        self.phone = QLineEdit(patient.get("phone", "") if patient else "")
        self.phone.setMaxLength(30)
        self.district = district_combo(patient.get("district", "") if patient else "")
        # The session target is no longer asked for: an existing patient keeps theirs, a new one gets the default.
        self._target = int(patient.get("target_sessions", 0)) if patient else DEFAULT_TARGET_SESSIONS
        form.addRow("Name *", self.name)
        form.addRow("Phone *", self.phone)
        form.addRow("Arabic name", self.name_ar)
        form.addRow("District", self.district)
        form.addRow("PIN", self.pin)
        hint = QLabel("A hospital PIN is not needed to register a patient, but it is required before a visit can be marked Done.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(hint)
        lay.addWidget(_buttons(self))
        self.name.setFocus()
        i18n.apply(self)

    def accept(self) -> None:  # noqa: D102
        pin, name = self.pin.text().strip(), self.name.text().strip()
        phone = self.phone.text().strip()
        if not name or not phone:
            warn(self, "Missing data", "Name and phone are required.")
            return
        if len(re.sub(r"\D", "", phone)) < 7:
            warn(self, "Phone number", "Enter a valid phone number (at least 7 digits).")
            return
        try:
            if not pin:  # no hospital PIN yet: keep the current one when editing, otherwise issue a temporary one
                pin = self.patient["pin"] if self.patient else temp_pin_for(phone)
            kwargs = dict(
                name=name, target_sessions=self._target, phone=self.phone.text().strip(),
                district=self.district.currentData() or "", name_ar=self.name_ar.text().strip(),
            )
            if self.patient:
                db.update_physio_patient(self.patient["pin"], pin, **kwargs)
            else:
                db.add_physio_patient(pin, **kwargs)
        except Exception as exc:  # surface database/validation errors to the user
            warn(self, "Could not save patient", str(exc))
            return
        self.saved_pin = pin
        super().accept()


class EditRequestDialog(QDialog):
    """Edit the arrangement fields of a request."""

    def __init__(self, parent: QWidget | None, req: dict):
        super().__init__(parent)
        self.req = req
        self.setWindowTitle(f"Edit {req['id']}")
        self.setMinimumWidth(460)
        form = QFormLayout()
        who = QLabel(f"{req.get('patient_name') or ''}  ({req.get('patient_pin')})")
        who.setProperty("is_data", True)  # a person's name, not interface text
        form.addRow("Patient", who)
        form.addRow("Service", QLabel(data.service_name(req.get("service_type", ""))))
        self.staff = staff_combo(req.get("service_type", ""))
        idx = self.staff.findData(str(req.get("assigned_staff_id") or ""))
        self.staff.setCurrentIndex(max(0, idx))
        self.date = QDateEdit(to_qdate(req.get("scheduled_at", "")))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.has_date = bool((req.get("scheduled_at") or "").strip())
        self.date.dateChanged.connect(lambda *_: setattr(self, "has_date", True))
        self.receipt = QLineEdit(req.get("receipt_number") or "")
        self.receipt.setMaxLength(60)
        self.payment = QComboBox()
        self.payment.setEditable(True)
        self.payment.addItems(data.PAYMENT_METHODS)
        self.payment.setCurrentText(req.get("payment_method") or "Cash")
        self.amount = QDoubleSpinBox()
        self.amount.setRange(0, 10_000_000)
        self.amount.setDecimals(2)
        self.amount.setValue(float(req.get("total_amount") or 0))
        self.notes = QPlainTextEdit(req.get("notes") or "")
        self.notes.setFixedHeight(70)
        form.addRow("Clinician", self.staff)
        form.addRow("Visit date", self.date)
        form.addRow("Receipt #", self.receipt)
        form.addRow("Payment", self.payment)
        form.addRow("Total (EGP)", self.amount)
        form.addRow("Notes", self.notes)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_buttons(self))
        i18n.apply(self)

    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "assigned_staff_id": self.staff.currentData() or "",
            "receipt_number": self.receipt.text().strip(),
            "payment_method": self.payment.currentText().strip() or "Cash",
            "total_amount": self.amount.value(),
            "notes": self.notes.toPlainText().strip(),
        }
        if self.has_date:
            out["scheduled_at"] = self.date.date().toString("yyyy-MM-dd")
        return out

    def accept(self) -> None:  # noqa: D102
        try:
            res = db.update_request(self.req["id"], self.values())
        except Exception as exc:
            warn(self, "Could not save", str(exc))
            return
        if not res.get("success", True):
            warn(self, "Could not save", str(res.get("error") or "Unknown error"))
            return
        super().accept()


def ask_choice(parent: QWidget, title: str, label: str, options: list[tuple[str, Any]]) -> Any | None:
    """Small dialog with a searchable combo. Returns the chosen data or None."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(420)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(label))
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.NoInsert)
    for text, value in options:
        combo.addItem(text, value)
    comp = QCompleter(combo.model(), combo)
    comp.setCaseSensitivity(Qt.CaseInsensitive)
    comp.setFilterMode(Qt.MatchContains)
    combo.setCompleter(comp)
    lay.addWidget(combo)
    lay.addWidget(_buttons(dlg, "OK"))
    i18n.apply(dlg)
    if dlg.exec() != QDialog.Accepted:
        return None
    return combo.currentData()


def ask_date(parent: QWidget, title: str) -> str | None:
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    de = QDateEdit(QDate.currentDate())
    de.setCalendarPopup(True)
    de.setDisplayFormat("yyyy-MM-dd")
    lay.addWidget(de)
    lay.addWidget(_buttons(dlg, "OK"))
    i18n.apply(dlg)
    if dlg.exec() != QDialog.Accepted:
        return None
    return de.date().toString("yyyy-MM-dd")


def today_iso() -> str:
    return _dt.date.today().isoformat()
