"""Arrangement screen: assign clinicians, dates and receipts, then mark visits done."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QVBoxLayout

import db
from .. import data
from ..dialogs import EditRequestDialog, VisitScheduleDialog, ask_choice, ask_date_time, staff_combo
from ..widgets import Column, DataTable, card, confirm, title_row, warn
from .base import Screen

PRESETS = [
    ("all", "All"),
    ("unassigned", "No clinician"),
    ("no_receipt", "Missing receipt"),
    ("ready", "Ready for Done"),
    ("legacy", "Legacy rows"),
]


def _unassigned(r: dict) -> bool:
    sid = str(r.get("assigned_staff_id") or "").strip()
    return (not sid) or sid == "0" or "UNASSIGNED" in sid.upper() or "PENDING" in sid.upper()


def _ready(r: dict) -> bool:
    return (not _unassigned(r)) and bool((r.get("scheduled_at") or "").strip()) \
        and bool((r.get("receipt_number") or "").strip()) \
        and not str(r.get("patient_pin") or "").upper().startswith("WA-")  # needs the hospital PIN first


class ArrangementScreen(Screen):
    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        root.addLayout(title_row("Arrangement"))

        bar = QHBoxLayout()
        self.service = QComboBox()
        self.service.addItem("All services", "")
        for key, name in data.services():
            self.service.addItem(name, key)
        self.preset = QComboBox()
        for key, label in PRESETS:
            self.preset.addItem(label, key)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search patient, PIN, receipt, clinician")
        for w in (self.service, self.preset):
            w.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        bar.addWidget(self.service)
        bar.addWidget(self.preset)
        bar.addWidget(self.search, 1)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        bar.addWidget(self.count)
        root.addLayout(bar)

        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("id", "Request", 150),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 150, fmt=lambda v, r: data.service_name(v)),
            Column("staff_name", "Clinician", stretch=True, fmt=lambda v, r: data.all_staff(v, r)),
            Column("scheduled_at", "Visit date", 135, due=True,
                   fmt=lambda v, r: (str(v or "")[:10] + " " + str(r.get("scheduled_time") or "")).strip() or "—"),
            Column("schedule_label", "Visit #", 70, "right"),
            Column("receipt_number", "Receipt #", 140,
                   fmt=lambda v, r: (v or "—") + ("  (duplicate)" if r.get("is_duplicate_receipt") else "")),
            Column("payment_method", "Payment", 80),
            Column("total_amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
        ], "No requests in arrangement.")
        self.table.table.doubleClicked.connect(lambda *_: self._edit())
        lay.addWidget(self.table)
        root.addWidget(box, 1)

        btns = QHBoxLayout()
        edit = QPushButton("Edit")
        edit.clicked.connect(self._edit)
        done = QPushButton("Mark done")
        done.setObjectName("primary")
        done.clicked.connect(self._done)
        nd = QPushButton("Not done")
        nd.clicked.connect(self._not_done)
        merge = QPushButton("Merge…")
        merge.setToolTip("Merge the selected request with an existing visit, or its patient with a registered patient")
        merge.clicked.connect(self._merge)
        sched = QPushButton("Schedule visits…")
        sched.setToolTip("Plan several visits for this patient at once; each is marked done on its own")
        sched.clicked.connect(self._schedule)
        # clinician / date / payment for the selected rows, grouped in one menu instead of three buttons
        change = QPushButton("Change…")
        change.setToolTip("Change the clinician, visit date or payment of the selected requests")
        self.change_menu = QMenu(change)
        self.change_menu.addAction("Assign clinician…", self._bulk_staff)
        self.change_menu.addAction("Set visit date and time…", self._bulk_date)
        self.change_menu.addAction("Set payment method…", self._bulk_payment)
        change.setMenu(self.change_menu)
        dele = QPushButton("Delete")
        dele.setObjectName("danger")
        dele.clicked.connect(self._delete)
        for b in (done, edit, change, nd, sched, merge):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(dele)
        root.addLayout(btns)

    def show_search(self, text: str) -> None:
        """Jump here from search: clear the filters so the record cannot be hidden by them."""
        self.service.setCurrentIndex(0)
        self.preset.setCurrentIndex(0)
        self.search.setText(text)

    def refresh(self) -> None:
        rows = data.requests("arranging", self.service.currentData() or "", self.search.text().strip())
        preset = self.preset.currentData()
        if preset == "unassigned":
            rows = [r for r in rows if _unassigned(r)]
        elif preset == "no_receipt":
            rows = [r for r in rows if not (r.get("receipt_number") or "").strip()]
        elif preset == "ready":
            rows = [r for r in rows if _ready(r)]
        elif preset == "legacy":
            rows = [r for r in rows if r.get("is_legacy")]
        for r in rows:
            n, tot = int(r.get("schedule_seq") or 0), int(r.get("schedule_total") or 0)
            r["schedule_label"] = f"{n}/{tot}" if tot > 1 else ""
        self.table.set_rows(rows, row_color=lambda r: "#b45309" if r.get("is_duplicate_receipt") else None)
        self.count.setText(f"{len(rows)} request(s)")

    # ---- helpers ------------------------------------------------------------------------
    def _need_selection(self) -> list[dict]:
        rows = self.table.selected_rows()
        if not rows:
            warn(self, "Nothing selected", "Select one or more rows first.")
        return rows

    def _done_payload(self, r: dict) -> dict:
        return {
            "assigned_staff_id": r.get("assigned_staff_id") or "",
            "scheduled_at": r.get("scheduled_at") or "",
            "receipt_number": r.get("receipt_number") or "",
            "payment_method": r.get("payment_method") or "Cash",
        }

    # ---- actions ------------------------------------------------------------------------
    def _edit(self) -> None:
        r = self.table.selected_row()
        if not r:
            warn(self, "Nothing selected", "Select a row first.")
            return
        full = db.get_request(r["id"]) or r
        full = {**r, **full}
        if EditRequestDialog(self, full).exec():
            self.changed.emit()

    def _merge(self) -> None:
        r = self.table.selected_row()
        if not r:
            warn(self, "Nothing selected", "Select a request first.")
            return
        full = {**r, **(db.get_request(r["id"]) or {})}
        choice = ask_choice(self, "Merge", "What do you want to merge?",
                            [("This request with an existing visit", "visit"), ("This patient with a registered patient", "patient")])
        if choice == "visit":
            from ..merge_flows import merge_request_with_visit
            if merge_request_with_visit(self, full):
                self.changed.emit()
        elif choice == "patient":
            from ..merge_flows import merge_patient_into_registered
            if merge_patient_into_registered(self, str(full["patient_pin"])):
                self.changed.emit()

    def _schedule(self) -> None:
        r = self.table.selected_row()
        if not r:
            warn(self, "Nothing selected", "Select a request first; its patient and service are used for the schedule.")
            return
        full = {**r, **(db.get_request(r["id"]) or {})}
        dlg = VisitScheduleDialog(self, full)
        if dlg.exec() and dlg.created:
            self.status.emit(f"{dlg.created['count']} visit(s) scheduled")
            self.changed.emit()

    def _done(self) -> None:
        rows = self._need_selection()
        if not rows:
            return
        problems, ok = [], 0
        for r in rows:
            try:
                db.transition_request_status(r["id"], "done", self._done_payload(r))
                ok += 1
            except ValueError as exc:
                problems.append(f"{r['id']} ({r.get('patient_name') or r.get('patient_pin')}): {exc}")
            except Exception as exc:
                problems.append(f"{r['id']}: {exc}")
        if problems:
            warn(self, "Not everything could be completed", "\n\n".join(problems[:8]) +
                 (f"\n\n…and {len(problems) - 8} more" if len(problems) > 8 else ""))
        self.status.emit(f"{ok} visit(s) marked done")
        self.changed.emit()

    def _not_done(self) -> None:
        rows = self._need_selection()
        if not rows:
            return
        reasons = data.not_done_reasons()
        reason = ask_choice(self, "Not done", "Reason:", [(x, x) for x in reasons]) if reasons else None
        if not reason:
            return
        for r in rows:
            try:
                db.transition_request_status(r["id"], "not_done", {"not_done_reason": reason})
            except Exception as exc:
                warn(self, "Could not update", f"{r['id']}: {exc}")
        self.changed.emit()

    def _bulk(self, updates: dict, rows: list[dict]) -> None:
        from .. import undo
        before = undo.mark()
        res = db.batch_update_requests([r["id"] for r in rows], updates)
        if not res.get("success"):
            warn(self, "Update failed", str(res.get("error") or "Unknown error"))
            return
        deleting = updates.get("action") == "delete"
        self.status.emit(f"{'Deleted' if deleting else 'Updated'} {res.get('updated_count', 0)} request(s)")
        self.changed.emit()
        if deleting:
            undo.offer(f"{res.get('updated_count', 0)} request(s) deleted", res.get("backup"), before)

    def _bulk_staff(self) -> None:
        rows = self._need_selection()
        if not rows:
            return
        combo = staff_combo("", include_blank=False)
        options = [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]
        sid = ask_choice(self, "Assign clinician", f"Clinician for {len(rows)} request(s):", options)
        if sid:
            self._bulk({"assigned_staff_id": sid}, rows)

    def _bulk_date(self) -> None:
        rows = self._need_selection()
        if not rows:
            return
        picked = ask_date_time(self, f"Visit date for {len(rows)} request(s)")
        if picked:
            day, hhmm = picked
            self._bulk({"scheduled_at": day, "scheduled_time": hhmm}, rows)

    def _bulk_payment(self) -> None:
        rows = self._need_selection()
        if not rows:
            return
        pm = ask_choice(self, "Payment method", f"Payment for {len(rows)} request(s):",
                        [(p, p) for p in data.PAYMENT_METHODS])
        if pm:
            self._bulk({"payment_method": pm}, rows)

    def _delete(self) -> None:
        rows = self._need_selection()
        if not rows:
            return
        if confirm(self, "Delete requests",
                   f"Delete {len(rows)} request(s)? A backup is made first, and you can undo it right after.",
                   "Delete"):
            self._bulk({"action": "delete"}, rows)
