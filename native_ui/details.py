"""Details side panel: click a patient, clinician, service, receipt or request anywhere and see everything related.

`build(kind, value, row)` gathers the data (read-only SQL over the existing tables) into a plain model;
`DetailPanel` draws it. Tables inside the panel are ordinary DataTables, so clicking a name, receipt or request
number inside the panel moves the panel on to that item (with a Back button).
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

import db
from db_visits import HOMECARE_SERVICES
from . import data, i18n
from .widgets import BUS, Column, DataTable

KIND_TITLES = {"patient": "Patient", "clinician": "Clinician", "service": "Service", "receipt": "Receipt",
               "request": "Request"}
KIND_ICONS = {"patient": "patients", "clinician": "patients", "service": "chart", "receipt": "reports",
              "request": "requests"}


def _blank(v: Any) -> bool:
    return v is None or str(v).strip() in ("", "—", "-")


def _q(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    conn = db.get_connection()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def _one(sql: str, params: tuple = ()) -> dict[str, Any]:
    rows = _q(sql, params)
    return rows[0] if rows else {}


def _money(v: Any) -> str:
    return data.money(v or 0)


def _day(v: Any) -> str:
    return str(v or "")[:10] or "—"


# --- column sets reused by the tables ---------------------------------------------------------------------
def _visit_cols(patient: bool = True, clinician: bool = True) -> list[Column]:
    cols = [Column("visit_date", "Visit date", 92, fmt=lambda v, r: _day(v))]
    if patient:
        cols.append(Column("patient_name", "Patient", stretch=True))
    cols.append(Column("service_type", "Service", 115, fmt=lambda v, r: data.service_name(v)))
    if clinician:
        cols.append(Column("staff_name", "Clinician", stretch=True, fmt=lambda v, r: v or "—"))
    cols += [Column("receipt_number", "Receipt #", 105, fmt=lambda v, r: v or "—"),
             Column("amount", "Amount", 75, "right", fmt=lambda v, r: _money(v))]
    return cols


_VISIT_SQL = """
    SELECT v.visit_date, v.patient_pin, p.name AS patient_name, v.service_type, v.doctor_id,
           COALESCE(sm.name, cs.name, v.doctor_id) AS staff_name, v.receipt_number, v.amount, v.amount_paid,
           v.remaining_amount, v.payment_method, v.request_id
    FROM clinical_visits v
    LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
    LEFT JOIN hc_staff_master sm ON sm.id = v.doctor_id
    LEFT JOIN clinical_staff cs ON cs.id = v.doctor_id
"""


def _request_cols(patient: bool = True) -> list[Column]:
    cols = [Column("id", "Request", 105), Column("status", "Status", 75, fmt=lambda v, r: str(v or "").replace("_", " ").title())]
    if patient:
        cols.append(Column("patient_name", "Patient", stretch=True))
    cols += [Column("service_type", "Service", 115, fmt=lambda v, r: data.service_name(v)),
             Column("scheduled_at", "Visit date", 92, fmt=lambda v, r: _day(v))]
    return cols


_REQ_SQL = """
    SELECT r.id, r.status, r.patient_pin, p.name AS patient_name, r.service_type, r.scheduled_at, r.total_amount,
           r.assigned_staff_id, r.receipt_number
    FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin
"""


def _status_counts(rows: list[dict]) -> str:
    out: dict[str, int] = {}
    for r in rows:
        out[r["status"]] = r["n"]
    return ", ".join(f"{str(k).replace('_', ' ').title()}: {v}" for k, v in out.items()) or "—"


# --- builders ---------------------------------------------------------------------------------------------
def build(kind: str, value: str, row: dict | None = None) -> dict[str, Any]:
    row = row or {}
    fn = {"patient": _patient, "clinician": _clinician, "service": _service, "receipt": _receipt,
          "request": _request}[kind]
    return fn(str(value or "").strip(), row)


def _patient(value: str, row: dict) -> dict[str, Any]:
    pin = str(row.get("patient_pin") or row.get("pin") or "").strip()
    if not pin:  # only a name was clicked
        found = _one("SELECT pin FROM clinical_patients WHERE name = ? COLLATE NOCASE OR name_ar = ?", (value, value))
        pin = found.get("pin", "")
    p = _one("SELECT * FROM clinical_patients WHERE pin = ?", (pin,))
    if not p:
        return {"kind": "patient", "title": value or "—", "subtitle": "", "facts": [("Status", "Patient record not found")],
                "tables": [], "links": []}
    tot = _one("SELECT COUNT(*) n, COALESCE(SUM(amount),0) billed, COALESCE(SUM(amount_paid),0) paid, "
               "COALESCE(SUM(remaining_amount),0) rem, MIN(visit_date) first, MAX(visit_date) last "
               "FROM clinical_visits WHERE patient_pin = ?", (pin,))
    by_status = _q("SELECT status, COUNT(*) n FROM hc_requests WHERE patient_pin = ? GROUP BY status", (pin,))
    temp = pin.startswith("WA-")
    facts = [("Hospital PIN", pin + ("  (temporary)" if temp else "")), ("Name", p.get("name") or "—"),
             ("Arabic name", p.get("name_ar") or "—"), ("Mobile", p.get("phone") or "—"),
             ("District", p.get("district") or "—"), ("Target sessions", p.get("target_sessions") or "—"),
             ("Visits", tot["n"]), ("Billed (EGP)", _money(tot["billed"])), ("Paid (EGP)", _money(tot["paid"])),
             ("Unpaid (EGP)", _money(tot["rem"])), ("First visit", _day(tot["first"])), ("Last visit", _day(tot["last"])),
             ("Requests", _status_counts(by_status))]
    visits = _q(_VISIT_SQL + " WHERE v.patient_pin = ? ORDER BY v.visit_date DESC, v.id DESC LIMIT 25", (pin,))
    reqs = _q(_REQ_SQL + " WHERE r.patient_pin = ? ORDER BY r.created_at DESC LIMIT 25", (pin,))
    return {"kind": "patient", "title": p.get("name") or pin, "subtitle": pin, "facts": facts,
            "context": {"pin": pin},
            "tables": [("Recent visits", _visit_cols(patient=False), visits),
                       ("Requests", _request_cols(patient=False), reqs)], "links": []}


def _clinician(value: str, row: dict) -> dict[str, Any]:
    sid = str(row.get("assigned_staff_id") or row.get("staff_id") or row.get("doctor_id") or "").strip()
    if not sid:
        sid = _one("SELECT id FROM hc_staff_master WHERE name = ? COLLATE NOCASE OR arabic_name = ?", (value, value)).get("id", "")
    sid = str(sid)
    s = _one("SELECT * FROM hc_staff_master WHERE id = ?", (sid,)) or _one("SELECT id, name, service_type, role_title AS position FROM clinical_staff WHERE id = ?", (sid,))
    if not s:
        return {"kind": "clinician", "title": value or "—", "subtitle": "", "facts": [("Status", "Staff record not found")],
                "tables": [], "links": []}
    tot = _one("SELECT COUNT(*) n, COUNT(DISTINCT patient_pin) pts, COALESCE(SUM(amount),0) billed, MAX(visit_date) last "
               "FROM clinical_visits WHERE doctor_id = ?", (sid,))
    facts = [("Staff ID", sid), ("Name", s.get("name") or "—"), ("Arabic name", s.get("arabic_name") or "—"),
             ("Position", s.get("position") or "—"), ("Department", s.get("department") or "—"),
             ("Section", s.get("section") or "—"), ("Service", data.service_name(s.get("service_type") or "")),
             ("Visits", tot["n"]), ("Patients seen", tot["pts"]), ("Billed (EGP)", _money(tot["billed"])),
             ("Last visit", _day(tot["last"]))]
    visits = _q(_VISIT_SQL + " WHERE v.doctor_id = ? ORDER BY v.visit_date DESC, v.id DESC LIMIT 25", (sid,))
    open_reqs = _q(_REQ_SQL + " WHERE r.assigned_staff_id = ? AND r.status NOT IN ('done') ORDER BY r.created_at DESC LIMIT 25", (sid,))
    return {"kind": "clinician", "title": s.get("name") or sid, "subtitle": s.get("position") or sid, "facts": facts,
            "tables": [("Recent visits", _visit_cols(clinician=False), visits),
                       ("Open requests", _request_cols(), open_reqs)], "links": []}


def _service(value: str, row: dict) -> dict[str, Any]:
    key = str(row.get("service_type") or "").strip().lower()
    if key not in HOMECARE_SERVICES:
        key = next((k for k, v in HOMECARE_SERVICES.items()
                    if value.lower() in (k, str(v.get("short_name", "")).lower(), str(v.get("name", "")).lower())), key or value.lower())
    name = data.service_name(key)
    v = _one("SELECT COUNT(*) n, COUNT(DISTINCT patient_pin) pts, COUNT(DISTINCT doctor_id) docs, COALESCE(SUM(amount),0) billed, "
             "COALESCE(SUM(amount_paid),0) paid, COALESCE(SUM(remaining_amount),0) rem, MAX(visit_date) last "
             "FROM clinical_visits WHERE service_type = ?", (key,))
    by_status = _q("SELECT status, COUNT(*) n FROM hc_requests WHERE service_type = ? GROUP BY status", (key,))
    info = HOMECARE_SERVICES.get(key, {})
    facts = [("Service", name), ("Code", key), ("Requests", _status_counts(by_status)), ("Visits", v["n"]),
             ("Patients", v["pts"]), ("Clinicians", v["docs"]), ("Billed (EGP)", _money(v["billed"])),
             ("Paid (EGP)", _money(v["paid"])), ("Unpaid (EGP)", _money(v["rem"])), ("Last visit", _day(v["last"]))]
    if info.get("description"):
        facts.append(("About", info["description"]))
    top_staff = _q("SELECT v.doctor_id, COALESCE(sm.name, cs.name, v.doctor_id) AS staff_name, COUNT(*) AS visits, "
                   "COALESCE(SUM(v.amount),0) AS amount FROM clinical_visits v "
                   "LEFT JOIN hc_staff_master sm ON sm.id = v.doctor_id LEFT JOIN clinical_staff cs ON cs.id = v.doctor_id "
                   "WHERE v.service_type = ? GROUP BY v.doctor_id ORDER BY visits DESC LIMIT 8", (key,))
    top_pts = _q("SELECT v.patient_pin, p.name AS patient_name, COUNT(*) AS visits, COALESCE(SUM(v.amount),0) AS amount "
                 "FROM clinical_visits v LEFT JOIN clinical_patients p ON p.pin = v.patient_pin WHERE v.service_type = ? "
                 "GROUP BY v.patient_pin ORDER BY visits DESC LIMIT 8", (key,))
    recent = _q(_REQ_SQL + " WHERE r.service_type = ? ORDER BY r.created_at DESC LIMIT 15", (key,))
    return {"kind": "service", "title": name, "subtitle": key, "facts": facts,
            "tables": [("Most active clinicians", [Column("staff_name", "Clinician", stretch=True), Column("visits", "Visits", 60, "right"),
                                                  Column("amount", "Amount", 80, "right", fmt=lambda v, r: _money(v))], top_staff),
                       ("Most active patients", [Column("patient_name", "Patient", stretch=True), Column("visits", "Visits", 60, "right"),
                                                 Column("amount", "Amount", 80, "right", fmt=lambda v, r: _money(v))], top_pts),
                       ("Recent requests", _request_cols(), recent)], "links": []}


def _receipt(value: str, row: dict) -> dict[str, Any]:
    rn = value
    visits = _q(_VISIT_SQL + " WHERE v.receipt_number = ? ORDER BY v.visit_date, v.id", (rn,))
    reqs = _q(_REQ_SQL + " WHERE r.receipt_number = ? ORDER BY r.created_at", (rn,))
    pins = {v["patient_pin"] for v in visits} | {r["patient_pin"] for r in reqs}
    amount = sum(float(v["amount"] or 0) for v in visits)
    paid = sum(float(v["amount_paid"] or 0) for v in visits)
    rem = sum(float(v["remaining_amount"] or 0) for v in visits)
    methods = sorted({str(v["payment_method"]) for v in visits if v["payment_method"]})
    dates = sorted(_day(v["visit_date"]) for v in visits)
    facts = [("Receipt number", rn), ("Patients", len(pins)), ("Visits", len(visits)), ("Requests", len(reqs)),
             ("Total (EGP)", _money(amount)), ("Paid (EGP)", _money(paid)), ("Unpaid (EGP)", _money(rem)),
             ("Payment method", ", ".join(methods) or "—"),
             ("Dates", f"{dates[0]} → {dates[-1]}" if dates else "—")]
    if len(pins) > 1:
        facts.append(("Warning", "This receipt number is used by more than one patient"))
    return {"kind": "receipt", "title": rn, "subtitle": "", "facts": facts,
            "tables": [("Visits on this receipt", _visit_cols(), visits), ("Requests on this receipt", _request_cols(), reqs)],
            "links": []}


def _request(value: str, row: dict) -> dict[str, Any]:
    rid = value
    r = _one("SELECT r.*, p.name AS patient_name, p.phone AS patient_phone, s.name AS staff_name, s.position AS staff_position "
             "FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin "
             "LEFT JOIN hc_staff_master s ON s.id = r.assigned_staff_id WHERE r.id = ?", (rid,))
    if not r:
        return {"kind": "request", "title": rid, "subtitle": "", "facts": [("Status", "Request not found")], "tables": [], "links": []}
    reason = r.get("not_done_reason") or ""
    facts = [("Request", rid), ("Status", str(r["status"]).replace("_", " ").title()), ("Service", data.service_name(r["service_type"])),
             ("Priority", str(r.get("priority") or "").title() or "—"), ("Channel", r.get("channel") or "—"),
             ("Caller", " · ".join(x for x in (r.get("caller_name"), r.get("caller_phone")) if x) or "—"),
             ("Received", _day(r.get("received_at"))), ("Requested for", _day(r.get("requested_at"))),
             ("Visit date", (_day(r.get("scheduled_at")) + " " + str(r.get("scheduled_time") or "")).strip()),
             ("Patient", f"{r.get('patient_name') or '—'}  ({r.get('patient_pin') or '—'})"),
             ("Mobile", r.get("patient_phone") or "—"),
             ("Clinician", r.get("staff_name") or "Not assigned"),
             ("Receipt", r.get("receipt_number") or "—"), ("Payment", r.get("payment_method") or "—"),
             ("Total (EGP)", _money(r.get("total_amount"))), ("Discount", f"{r.get('discount_pct') or 0}%  {r.get('discount_reason') or ''}".strip())]
    if reason:
        facts += [("Not done reason", reason), ("Not done at stage", str(r.get("not_done_stage") or "").replace("_", " ").title() or "—"),
                  ("Not done note", r.get("not_done_note") or "—")]
    if r.get("notes"):
        facts.append(("Notes", r["notes"]))
    if r.get("package_id"):
        facts.append(("Package", f"{r['package_id']}  (session {r.get('package_seq') or 1} of {r.get('package_total_sessions') or 1})"))
    items = _q("SELECT service_code, service_name, qty, unit_price, line_total FROM hc_request_items WHERE request_id = ?", (rid,))
    events = _q("SELECT created_str, event_type, from_status, to_status, user_note, user_id FROM hc_request_events "
                "WHERE request_id = ? ORDER BY created_at DESC, id DESC LIMIT 30", (rid,))
    links = []
    if r.get("patient_pin"):
        links.append((r.get("patient_name") or r["patient_pin"], "patient", r["patient_pin"], {"patient_pin": r["patient_pin"]}))
    if r.get("assigned_staff_id"):
        links.append((r.get("staff_name") or str(r["assigned_staff_id"]), "clinician", r.get("staff_name") or "",
                      {"assigned_staff_id": r["assigned_staff_id"]}))
    links.append((data.service_name(r["service_type"]), "service", r["service_type"], {"service_type": r["service_type"]}))
    if r.get("receipt_number"):
        links.append((r["receipt_number"], "receipt", r["receipt_number"], {}))
    schedule = []
    if r.get("schedule_id"):
        schedule = _q("SELECT id, status, scheduled_at, scheduled_time, schedule_seq, schedule_total FROM hc_requests "
                      "WHERE schedule_id = ? ORDER BY schedule_seq, scheduled_at", (r["schedule_id"],))
        for x in schedule:
            x["visit_no"] = f"{x['schedule_seq']}/{x['schedule_total']}"
            x["when"] = (_day(x["scheduled_at"]) + " " + str(x["scheduled_time"] or "")).strip()
        facts.append(("Visit schedule", f"visit {r.get('schedule_seq')} of {r.get('schedule_total')}"))
    return {"kind": "request", "title": rid, "subtitle": data.service_name(r["service_type"]), "facts": facts,
            "context": {"id": rid, "pin": r.get("patient_pin") or "", "status": r["status"], "visit_id": r.get("visit_id")},
            "tables": ([("Visit schedule", [Column("visit_no", "Visit #", 60), Column("id", "Request", 120),
                                            Column("when", "Visit date", 125),
                                            Column("status", "Status", 80, fmt=lambda v, r: str(v or "").replace("_", " ").title())],
                         schedule)] if schedule else []) + [("Items", [Column("service_name", "Service", stretch=True), Column("qty", "Qty", 50, "right"),
                                  Column("line_total", "Total", 80, "right", fmt=lambda v, r: _money(v))], items),
                       ("History", [Column("created_str", "When", 125), Column("event_type", "Event", 90),
                                    Column("to_status", "To", 70), Column("user_note", "Note", stretch=True, fmt=lambda v, r: v or "")], events)],
            "links": links}


# --- the panel --------------------------------------------------------------------------------------------
class DetailPanel(QFrame):
    WIDTH = 480

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("detailPanel")
        self.setFixedWidth(self.WIDTH)
        self.setStyleSheet("QFrame#detailPanel { background: #ffffff; border-left: 1px solid #d9e1ec; } QScrollArea, QScrollArea > QWidget > QWidget { background: #ffffff; }")
        self._history: list[tuple[str, str, dict]] = []
        self._current: tuple[str, str, dict] | None = None
        self.hide()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QFrame()
        head.setStyleSheet("background:#eaf0f8;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(10, 8, 10, 8)
        self.back_btn = QPushButton("‹")
        self.back_btn.setFixedSize(30, 28)
        self.back_btn.setStyleSheet("padding:0; font-size:16px; font-weight:700;")
        self.back_btn.setToolTip("Back")
        self.back_btn.clicked.connect(self.back)
        self.kind_label = QLabel("")
        self.kind_label.setStyleSheet("color:#0b6ea8; font-weight:700;")
        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(30, 28)
        self.close_btn.setStyleSheet("padding:0; font-size:18px; font-weight:700;")
        self.close_btn.setToolTip("Close")
        self.close_btn.clicked.connect(self.close_panel)
        hl.addWidget(self.back_btn)
        hl.addWidget(self.kind_label, 1)
        hl.addWidget(self.close_btn)
        root.addWidget(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(self.scroll, 1)
        self.body: QWidget | None = None

    # ---- navigation
    def request(self, kind: str, value: str, row: dict | None = None) -> None:
        """Called from clicks. The page that was clicked is replaced, so do it after the click has finished
        (replacing a table from inside its own click handler crashed the app)."""
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: self.show_entity(kind, value, row))

    def show_entity(self, kind: str, value: str, row: dict | None = None, push: bool = True) -> None:
        if _blank(value) and kind != "patient":
            return
        if push and self._current is not None:
            self._history.append(self._current)
            self._history = self._history[-30:]
        self._current = (kind, value, row or {})
        self._render()
        self.show()

    def back(self) -> None:
        if self._history:
            k, v, r = self._history.pop()
            self._current = (k, v, r)
            self._render()

    def close_panel(self) -> None:
        self.hide()
        self._history.clear()
        self._current = None

    def reload(self) -> None:
        if self._current is not None and self.isVisible():
            self._render()

    # ---- merge actions
    def _add_actions(self, lay: QVBoxLayout, model: dict) -> None:
        ctx = model.get("context")
        if not ctx:
            return
        buttons: list[tuple[str, Any]] = []
        if model["kind"] == "request":
            buttons.append(("Merge with registered patient…", lambda: self._merge_patient(ctx["pin"], ctx["id"])))
            if not (ctx["status"] == "done" and ctx.get("visit_id")):
                buttons.append(("Merge with a visit…", lambda: self._merge_visit(ctx["id"])))
        elif model["kind"] == "patient":
            buttons.append(("Merge into another patient…", lambda: self._merge_patient(ctx["pin"], "")))
        if not buttons:
            return
        row = QHBoxLayout()
        row.setSpacing(6)
        for text, fn in buttons:
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, fn=fn: self.request_action(fn))
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

    def request_action(self, fn) -> None:
        """Run a merge after the click has finished (the panel is rebuilt afterwards)."""
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, fn)

    def _merge_patient(self, pin: str, request_id: str) -> None:
        from .merge_flows import merge_patient_into_registered
        target = merge_patient_into_registered(self, pin)
        if not target:
            return
        BUS.data_changed.emit()
        if request_id:
            self.show_entity("request", request_id, {}, push=False)
        else:
            self.show_entity("patient", "", {"patient_pin": target}, push=False)

    def _merge_visit(self, request_id: str) -> None:
        from .merge_flows import merge_request_with_visit
        req = db.get_request(request_id)
        if req and merge_request_with_visit(self, req):
            BUS.data_changed.emit()
            self.show_entity("request", request_id, {}, push=False)

    # ---- drawing
    def _render(self) -> None:
        kind, value, row = self._current
        try:
            model = build(kind, value, row)
        except Exception as exc:  # never break the app because a details lookup failed
            model = {"kind": kind, "title": value, "subtitle": "", "facts": [("Status", f"Could not load details: {exc}")],
                     "tables": [], "links": []}
        self.back_btn.setVisible(bool(self._history))
        self.kind_label.setText(i18n.tr(KIND_TITLES[kind]))
        body = QWidget()
        body.setObjectName("detailBody")
        body.setStyleSheet("QWidget#detailBody { background: #ffffff; }")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)
        title = QLabel(str(model["title"]))
        title.setWordWrap(True)
        title.setStyleSheet("font-size:17px; font-weight:700; color:#0f1b2d;")
        title.setProperty("is_data", True)
        lay.addWidget(title)
        if model["subtitle"]:
            sub = QLabel(str(model["subtitle"]))
            sub.setObjectName("muted")
            sub.setProperty("is_data", True)
            lay.addWidget(sub)
        if model["links"]:
            chips = QGridLayout()
            chips.setSpacing(6)
            for i, (label, k, v, extra) in enumerate(model["links"]):
                btn = QPushButton(str(label))
                btn.setProperty("is_data", True)
                btn.setObjectName("chip")
                btn.setMinimumWidth(10)
                btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                btn.setStyleSheet("text-align:left;")
                btn.setToolTip(i18n.tr(KIND_TITLES[k]) + ": " + str(label))
                btn.clicked.connect(lambda _=False, k=k, v=v, extra=extra: self.request(k, v, extra))
                chips.addWidget(btn, i // 2, i % 2)
            lay.addLayout(chips)
        self._add_actions(lay, model)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(5)
        for i, (label, val) in enumerate(model["facts"]):
            l = QLabel(i18n.tr(str(label)))
            l.setObjectName("muted")
            l.setAlignment(Qt.AlignTop | Qt.AlignLeading)
            v = QLabel(i18n.tr(str(val)) if label in ("Status", "Warning") else str(val))
            v.setProperty("is_data", True)
            v.setWordWrap(True)
            v.setMinimumWidth(10)
            v.setTextInteractionFlags(Qt.TextSelectableByMouse)
            if label == "Warning":
                v.setStyleSheet("color:#b91c1c; font-weight:600;")
            grid.addWidget(l, i, 0)
            grid.addWidget(v, i, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        for heading, cols, rows in model["tables"]:
            h = QLabel(i18n.tr(heading) + f"  ({len(rows)})")
            h.setStyleSheet("font-weight:700; margin-top:8px;")
            lay.addWidget(h)
            t = DataTable(cols, "Nothing to show.", sortable=False)
            t.set_rows(rows)
            t.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            t.setFixedHeight(min(300, 38 + 30 * max(1, len(rows))))
            lay.addWidget(t)
        lay.addStretch(1)
        i18n.apply(body)
        self.scroll.setWidget(body)
        self.body = body
