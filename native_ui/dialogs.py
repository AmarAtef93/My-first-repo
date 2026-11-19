"""Modal dialogs shared by several screens."""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QSpinBox, QTimeEdit, QVBoxLayout, QWidget,
)

import db
from . import data, i18n, translit
from .widgets import confirm, info, warn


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
    for s in data.staff_for_picker(service_type):
        label = f"{s['name']}  ·  {s['position']}" if s["position"] else s["name"]
        if s.get("other_service") and s["service_type"]:
            label += f"  ({data.service_name(s['service_type'])})"       # someone from another service, still available
        combo.addItem(label, s["id"])
    comp = QCompleter(combo.model(), combo)
    comp.setCaseSensitivity(Qt.CaseInsensitive)
    comp.setFilterMode(Qt.MatchContains)
    combo.setCompleter(comp)
    combo.setProperty("is_data", True)  # items are staff names, not interface text
    return combo


def link_names(name: QLineEdit, name_ar: QLineEdit) -> None:
    """Type the name in English or Arabic and the other box fills in by itself (a suggestion: a box the user has
    edited by hand is never overwritten)."""
    en0, ar0 = name.text().strip(), name_ar.text().strip()
    # a side counts as "automatic" when empty or still equal to the suggestion made from the other side
    state = {"auto_ar": not ar0 or (bool(en0) and ar0 == translit.to_arabic(en0)),
             "auto_en": not en0 or (bool(ar0) and en0 == translit.to_english(ar0))}

    def en_edited(text: str) -> None:
        if translit.has_arabic(text):                     # Arabic typed in the English box: move it where it belongs
            if state["auto_ar"] or not name_ar.text().strip():
                name_ar.setText(text)
                state["auto_ar"] = False
            name.setText(translit.to_english(text))
            state["auto_en"] = True
            return
        state["auto_en"] = False
        if state["auto_ar"] or not name_ar.text().strip():
            name_ar.setText(translit.to_arabic(text))
            state["auto_ar"] = True

    def ar_edited(text: str) -> None:
        state["auto_ar"] = False
        if not translit.has_arabic(text) and text.strip():  # English typed in the Arabic box
            if state["auto_en"] or not name.text().strip():
                name.setText(text)
                state["auto_en"] = False
            name_ar.setText(translit.to_arabic(text))
            state["auto_ar"] = True
            return
        if state["auto_en"] or not name.text().strip():
            name.setText(translit.to_english(text))
            state["auto_en"] = True

    name.textEdited.connect(en_edited)
    name_ar.textEdited.connect(ar_edited)
    # on opening: a name present in one language only (or Arabic sitting in the English box) gets its counterpart
    if en0 and (not ar0 or translit.has_arabic(en0)):
        en_edited(en0)
    elif ar0 and not en0:
        ar_edited(ar0)


def to_qdate(text: str) -> QDate:
    text = (text or "").strip()[:10]
    d = QDate.fromString(text, "yyyy-MM-dd")
    return d if d.isValid() else QDate.currentDate()


DEFAULT_TARGET_SESSIONS = 10
TEMP_PIN_PREFIX = "WA-"


def temp_pin_for(phone: str) -> str:
    """Temporary PIN for a patient registered without a hospital PIN: 'WA-' + the phone digits (made unique)."""
    base = TEMP_PIN_PREFIX + (re.sub(r"\D", "", phone) or "NEW")
    taken = data.pins_starting_with(base)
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

    def __init__(self, parent: QWidget | None = None, patient: dict | None = None, prefill: dict | None = None):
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
        for key, box in (prefill or {}).items():     # e.g. the PIN, mobile or name typed on the Requests screen
            if key == "pin":
                self.pin.setText(str(box))
            elif key == "phone":
                self.phone.setText(str(box))
            elif key == "name":
                self.name.setText(str(box))
        link_names(self.name, self.name_ar)          # after the prefill, so a typed name (either language) is translated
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
            kwargs: dict[str, Any] = dict(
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
    """Edit a request: the arrangement fields, and the patient it belongs to (hospital PIN, correct name, merge)."""

    def __init__(self, parent: QWidget | None, req: dict):
        super().__init__(parent)
        self.req = req
        self.orig_pin = str(req.get("patient_pin") or "")
        self.merged_into = ""
        self.setWindowTitle(f"Edit {req['id']}")
        self.setMinimumWidth(560)
        patient = _patient_row(self.orig_pin)
        self._patient = patient

        # ---- patient
        pform = QFormLayout()
        self.pin = QLineEdit(self.orig_pin)
        self.pin.setMaxLength(20)
        self.pin.setProperty("is_data", True)
        self.pin_hint = QLabel("")
        self.pin_hint.setObjectName("muted")
        self.pin_hint.setWordWrap(True)
        self.name = QLineEdit(patient.get("name") or req.get("patient_name") or "")
        self.name.setMaxLength(120)
        self.name_ar = QLineEdit(patient.get("name_ar") or "")
        self.name_ar.setMaxLength(120)
        self.name_ar.setLayoutDirection(Qt.RightToLeft)
        link_names(self.name, self.name_ar)
        self.merge_btn = QPushButton("Merge with a registered patient…")
        self.merge_btn.clicked.connect(self._merge)
        pform.addRow("Hospital PIN", self.pin)
        pform.addRow("", self.pin_hint)
        pform.addRow("Name", self.name)
        pform.addRow("Arabic name", self.name_ar)
        pform.addRow("", self.merge_btn)
        self.pin.textChanged.connect(self._pin_changed)
        self._pin_changed()

        # ---- visit
        form = QFormLayout()
        form.addRow("Service", QLabel(data.service_name(req.get("service_type", ""))))
        self.staff = staff_combo(req.get("service_type", ""))
        idx = self.staff.findData(str(req.get("assigned_staff_id") or ""))
        self.staff.setCurrentIndex(max(0, idx))
        self.date = QDateEdit(to_qdate(req.get("scheduled_at", "")))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.has_date = bool((req.get("scheduled_at") or "").strip())
        self.date.dateChanged.connect(lambda *_: setattr(self, "has_date", True))
        self.use_time = QCheckBox("Set a visit time")
        self.time = QTimeEdit(_to_qtime(req.get("scheduled_time", "")))
        self.time.setDisplayFormat("HH:mm")
        self.use_time.setChecked(bool((req.get("scheduled_time") or "").strip()))
        self.time.setEnabled(self.use_time.isChecked())
        self.use_time.toggled.connect(self.time.setEnabled)
        trow = QHBoxLayout()
        trow.addWidget(self.use_time)
        trow.addWidget(self.time)
        trow.addStretch(1)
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
        # other staff on the same visit (e.g. the second nurse of a combined day)
        self.extra_ids = data._extra_ids(req.get("additional_staff_ids"))
        self.extra_label = QLabel("")
        self.extra_label.setWordWrap(True)
        self.extra_label.setProperty("is_data", True)
        add_extra = QPushButton("Add…")
        add_extra.clicked.connect(self._add_extra)
        clear_extra = QPushButton("Clear")
        clear_extra.clicked.connect(lambda: (self.extra_ids.clear(), self._show_extra()))
        xrow = QHBoxLayout()
        xrow.addWidget(self.extra_label, 1)
        xrow.addWidget(add_extra)
        xrow.addWidget(clear_extra)
        form.addRow("Other staff", xrow)
        self._show_extra()
        form.addRow("Visit date", self.date)
        form.addRow("Visit time", trow)
        form.addRow("Receipt #", self.receipt)
        form.addRow("Payment", self.payment)
        form.addRow("Total (EGP)", self.amount)
        form.addRow("Notes", self.notes)
        lay = QVBoxLayout(self)
        head = QLabel("Patient")
        head.setStyleSheet("font-weight:700;")
        lay.addWidget(head)
        lay.addLayout(pform)
        head2 = QLabel("Visit")
        head2.setStyleSheet("font-weight:700; margin-top:6px;")
        lay.addWidget(head2)
        lay.addLayout(form)
        lay.addWidget(_buttons(self))
        i18n.apply(self)

    def _show_extra(self) -> None:
        names = data._staff_name_map() if self.extra_ids else {}
        self.extra_label.setText(", ".join(names.get(i, i) for i in self.extra_ids) or "—")

    def _add_extra(self) -> None:
        combo = staff_combo(self.req.get("service_type", ""), include_blank=False)
        options = [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())
                   if combo.itemData(i) and combo.itemData(i) not in self.extra_ids]
        sid = ask_choice(self, "Other staff", "Staff member who was also on this visit:", options)
        if sid and str(sid) != str(self.staff.currentData() or ""):
            self.extra_ids.append(str(sid))
            self._show_extra()

    # ---- patient identity ------------------------------------------------------------------------
    def _pin_changed(self, *_: object) -> None:
        pin = self.pin.text().strip()
        if pin.upper().startswith("WA-"):
            self.pin_hint.setText("Temporary PIN. Enter the hospital PIN so visits can be marked Done.")
        elif pin and pin != self.orig_pin and _patient_row(pin):
            other = _patient_row(pin)
            self.pin_hint.setText(i18n.tr(f"This PIN belongs to a registered patient: {other.get('name', '')}. Saving will offer to merge."))
        else:
            self.pin_hint.setText("")

    def _merge(self) -> None:
        """Merge the patient of this request into a patient that is already registered."""
        current = self.pin.text().strip() or self.orig_pin
        rows = [p for p in data.patients() if str(p["pin"]) != current and not str(p["pin"]).upper().startswith("WA-")]
        if not rows:
            info(self, "Merge", "There is no registered patient to merge with.")
            return
        options = [(f"{p['name']}  ·  {p['pin']}  ·  {p.get('phone') or '—'}", p["pin"]) for p in rows]
        target = ask_choice(self, "Merge with a registered patient", "Registered patient to keep:", options)
        if not target:
            return
        self._do_merge(self.orig_pin, str(target))

    def _do_merge(self, source: str, target: str) -> bool:
        if not confirm(self, "Merge patients",
                       f"Merge {source} into {target}? Their visits and requests move to {target}, and {source} is "
                       "deleted. A backup is made first.", "Merge"):
            return False
        try:
            db.merge_physio_patients([source], target)
        except Exception as exc:
            warn(self, "Merge failed", f"{exc}\n\nNothing was changed.")
            return False
        self.merged_into = target
        self.orig_pin = target
        self.req["patient_pin"] = target
        p = _patient_row(target)
        self._patient = p
        self.pin.setText(target)
        self.name.setText(p.get("name") or "")
        self.name_ar.setText(p.get("name_ar") or "")
        self.merge_btn.setEnabled(False)
        info(self, "Merge complete", f"The request now belongs to {p.get('name') or target} ({target}).")
        return True

    def _save_patient(self) -> bool:
        """Apply PIN / name changes. True when the patient part is consistent and the request can be saved."""
        p = self._patient
        if not p:
            return True
        new_pin = self.pin.text().strip() or self.orig_pin
        name, name_ar = self.name.text().strip(), self.name_ar.text().strip()
        if not name:
            warn(self, "Missing data", "The patient name is required.")
            return False
        unchanged = (new_pin == self.orig_pin and name == (p.get("name") or "") and name_ar == (p.get("name_ar") or ""))
        if unchanged:
            return True
        if new_pin != self.orig_pin and _patient_row(new_pin):
            # that hospital PIN already belongs to a registered patient: this is the same person, so merge
            return self._do_merge(self.orig_pin, new_pin)
        try:
            db.update_physio_patient(self.orig_pin, new_pin, name, int(p.get("target_sessions") or 0),
                                     phone=p.get("phone") or "", district=p.get("district") or "", name_ar=name_ar)
        except Exception as exc:
            warn(self, "Could not save patient", str(exc))
            return False
        self.orig_pin = new_pin
        self.req["patient_pin"] = new_pin
        return True

    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "assigned_staff_id": self.staff.currentData() or "",
            "receipt_number": self.receipt.text().strip(),
            "payment_method": self.payment.currentText().strip() or "Cash",
            "total_amount": self.amount.value(),
            "notes": self.notes.toPlainText().strip(),
            "scheduled_time": self.time.time().toString("HH:mm") if self.use_time.isChecked() else "",
            "additional_staff_ids": [i for i in self.extra_ids if i != str(self.staff.currentData() or "")],
        }
        if self.has_date:
            out["scheduled_at"] = self.date.date().toString("yyyy-MM-dd")
        return out

    def accept(self) -> None:  # noqa: D102
        if not self._save_patient():
            return
        try:
            res = db.update_request(self.req["id"], self.values())
        except Exception as exc:
            warn(self, "Could not save", str(exc))
            return
        if not res.get("success", True):
            warn(self, "Could not save", str(res.get("error") or "Unknown error"))
            return
        super().accept()


def _patient_row(pin: str) -> dict:
    return data.patient_row(pin)


def _to_qtime(text: str) -> QTime:
    t = QTime.fromString((text or "").strip()[:5], "HH:mm")
    return t if t.isValid() else QTime(9, 0)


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


def generate_dates(start: _dt.date, count: int, mode: str = "every", step: int = 1,
                   weekdays: tuple[int, ...] = ()) -> list[_dt.date]:
    """Visit dates for a schedule. mode "every": every `step` days from `start`; mode "weekdays": the chosen weekdays
    (Monday=0 ... Sunday=6) from `start` on, until `count` dates are produced."""
    count = max(0, min(int(count), 120))
    out: list[_dt.date] = []
    if mode == "weekdays" and weekdays:
        d = start
        while len(out) < count and (d - start).days < 3660:
            if d.weekday() in weekdays:
                out.append(d)
            d += _dt.timedelta(days=1)
        return out
    step = max(1, int(step))
    return [start + _dt.timedelta(days=step * i) for i in range(count)]


class VisitScheduleDialog(QDialog):
    """Plan several visits for one patient at once. Each visit becomes its own request in Arrangement, so they are
    marked Done one by one."""

    DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    def __init__(self, parent: QWidget | None, req: dict):
        super().__init__(parent)
        self.req = req
        self.created: dict | None = None
        self.setWindowTitle("Schedule visits")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        who = QLabel(f"{req.get('patient_name') or ''}  ({req.get('patient_pin')})  ·  {data.service_name(req.get('service_type', ''))}")
        who.setProperty("is_data", True)
        who.setStyleSheet("font-weight:700;")
        lay.addWidget(who)
        form = QFormLayout()
        self.start = QDateEdit(to_qdate(req.get("scheduled_at", "")))
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat("yyyy-MM-dd")
        self.count = QSpinBox()
        self.count.setRange(1, 120)
        self.count.setValue(5)
        self.mode = QComboBox()
        self.mode.addItem("Every N days", "every")
        self.mode.addItem("On chosen weekdays", "weekdays")
        self.step = QSpinBox()
        self.step.setRange(1, 60)
        self.step.setValue(1)
        self.step.setPrefix("every ")
        self.step.setSuffix(" day(s)")
        mrow = QHBoxLayout()
        mrow.addWidget(self.mode)
        mrow.addWidget(self.step)
        self.day_boxes = []
        drow = QHBoxLayout()
        for i, d in enumerate(self.DAYS):
            cb = QCheckBox(d)
            cb.setChecked(i in (0, 2, 4))
            cb.toggled.connect(self._regen)
            self.day_boxes.append(cb)
            drow.addWidget(cb)
        self.days_widget = QWidget()
        self.days_widget.setLayout(drow)
        drow.setContentsMargins(0, 0, 0, 0)
        self.use_time = QCheckBox("Visit time")
        self.time = QTimeEdit(_to_qtime(req.get("scheduled_time", "")))
        self.time.setDisplayFormat("HH:mm")
        self.time.setEnabled(False)
        self.use_time.toggled.connect(self.time.setEnabled)
        self.use_time.toggled.connect(self._regen)
        trow = QHBoxLayout()
        trow.addWidget(self.use_time)
        trow.addWidget(self.time)
        trow.addStretch(1)
        self.staff = staff_combo(req.get("service_type", ""))
        self.staff.setCurrentIndex(max(0, self.staff.findData(str(req.get("assigned_staff_id") or ""))))
        self.amount = QDoubleSpinBox()
        self.amount.setRange(0, 10_000_000)
        self.amount.setDecimals(2)
        self.amount.setValue(float(req.get("total_amount") or 0))
        self.replace = QCheckBox("Replace the selected request with this schedule")
        self.replace.setChecked(True)
        form.addRow("First visit", self.start)
        form.addRow("Number of visits", self.count)
        form.addRow("Repeat", mrow)
        form.addRow("", self.days_widget)
        form.addRow("Time", trow)
        form.addRow("Clinician", self.staff)
        form.addRow("Amount per visit (EGP)", self.amount)
        lay.addLayout(form)
        lay.addWidget(self.replace)

        lay.addWidget(QLabel("Planned visits"))
        self.list = QListWidget()
        self.list.setMinimumHeight(150)
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        lay.addWidget(self.list)
        brow = QHBoxLayout()
        self.add_btn = QPushButton("Add a date…")
        self.add_btn.clicked.connect(self._add_date)
        self.remove_btn = QPushButton("Remove selected")
        self.remove_btn.clicked.connect(self._remove)
        brow.addWidget(self.add_btn)
        brow.addWidget(self.remove_btn)
        brow.addStretch(1)
        lay.addLayout(brow)
        lay.addWidget(_buttons(self, "Create schedule"))
        for w in (self.start, self.count, self.step):
            w.valueChanged.connect(self._regen) if hasattr(w, "valueChanged") else w.dateChanged.connect(self._regen)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.time.timeChanged.connect(self._regen)
        self._mode_changed()
        i18n.apply(self)

    def _mode_changed(self) -> None:
        weekly = self.mode.currentData() == "weekdays"
        self.step.setVisible(not weekly)
        self.days_widget.setVisible(weekly)
        self._regen()

    def _hhmm(self) -> str:
        return self.time.time().toString("HH:mm") if self.use_time.isChecked() else ""

    def _regen(self, *_: object) -> None:
        days = tuple(i for i, cb in enumerate(self.day_boxes) if cb.isChecked())
        d0 = self.start.date()
        dates = generate_dates(_dt.date(d0.year(), d0.month(), d0.day()), self.count.value(), self.mode.currentData(),
                               self.step.value(), days)
        self.list.clear()
        for d in dates:
            self._append(d)

    def _append(self, d: _dt.date) -> None:
        text = f"{d.isoformat()}  {self.DAYS[d.weekday()]}" + (f"  {self._hhmm()}" if self._hhmm() else "")
        it = QListWidgetItem(text)
        it.setData(Qt.UserRole, d.isoformat())
        self.list.addItem(it)

    def _add_date(self) -> None:
        d = ask_date(self, "Add a visit date")
        if d:
            self._append(_dt.date.fromisoformat(d))
            items = sorted((self.list.item(i).data(Qt.UserRole), self.list.item(i).text()) for i in range(self.list.count()))
            self.list.clear()
            for key, text in items:
                it = QListWidgetItem(text)
                it.setData(Qt.UserRole, key)
                self.list.addItem(it)

    def _remove(self) -> None:
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))

    def dates(self) -> list[str]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]

    def accept(self) -> None:  # noqa: D102
        dates = self.dates()
        if not dates:
            warn(self, "No visits", "Add at least one visit date.")
            return
        hhmm = self._hhmm()
        try:
            self.created = db.create_visit_schedule(
                self.req["patient_pin"], self.req["service_type"],
                [{"scheduled_at": d, "scheduled_time": hhmm} for d in dates],
                assigned_staff_id=self.staff.currentData() or "", amount_each=self.amount.value(),
                payment_method=self.req.get("payment_method") or "Cash", notes=self.req.get("notes") or "",
                channel=self.req.get("channel") or "Call Center", priority=self.req.get("priority") or "routine")
            if self.replace.isChecked() and not self.req.get("visit_id") and self.req.get("status") == "arranging":
                db.batch_update_requests([self.req["id"]], {"action": "delete"})
        except Exception as exc:
            warn(self, "Could not create the schedule", str(exc))
            return
        super().accept()


def ask_date_time(parent: QWidget, title: str) -> tuple[str, str] | None:
    """Date plus an optional time. Returns (date, "HH:mm" or "") or None when cancelled."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    de = QDateEdit(QDate.currentDate())
    de.setCalendarPopup(True)
    de.setDisplayFormat("yyyy-MM-dd")
    lay.addWidget(de)
    row = QHBoxLayout()
    use = QCheckBox("Set a visit time")
    te = QTimeEdit(QTime(9, 0))
    te.setDisplayFormat("HH:mm")
    te.setEnabled(False)
    use.toggled.connect(te.setEnabled)
    row.addWidget(use)
    row.addWidget(te)
    row.addStretch(1)
    lay.addLayout(row)
    lay.addWidget(_buttons(dlg, "OK"))
    i18n.apply(dlg)
    if dlg.exec() != QDialog.Accepted:
        return None
    return de.date().toString("yyyy-MM-dd"), (te.time().toString("HH:mm") if use.isChecked() else "")


def today_iso() -> str:
    return _dt.date.today().isoformat()
