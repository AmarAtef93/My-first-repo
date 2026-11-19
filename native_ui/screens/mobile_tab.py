"""Settings & Tools > Mobile app: connection to the phone-app server, phone access (PINs) and the phone-report inbox."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPushButton, QSplitter, QVBoxLayout, QWidget,
)
from PySide6.QtCore import Qt

import security_auth
from .. import data, i18n, mobile_sync
from ..widgets import BUS, Column, DataTable, card, confirm, info, warn
from .base import Screen
from .tools_common import _h


class SyncRunner:
    """Runs mobile_sync.sync() off the interface thread; `done(result, error)` is called back on the interface thread."""

    def __init__(self) -> None:
        self.busy = False
        self._result: tuple[Any, str] | None = None
        self._timer = QTimer()
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._poll)
        self._done: Callable[[Any, str], None] | None = None

    def start(self, done: Callable[[Any, str], None]) -> bool:
        if self.busy:
            return False
        self.busy, self._result, self._done = True, None, done

        def work() -> None:
            try:
                self._result = (mobile_sync.sync(), "")
            except Exception as exc:                      # network or server problems are reported, never raised
                self._result = (None, str(exc))
        threading.Thread(target=work, daemon=True).start()
        self._timer.start()
        return True

    def _poll(self) -> None:
        if self._result is None:
            return
        self._timer.stop()
        self.busy = False
        res, err = self._result
        if self._done:
            self._done(res, err)


RUNNER: SyncRunner | None = None


def runner() -> SyncRunner:
    global RUNNER
    if RUNNER is None:
        RUNNER = SyncRunner()
    return RUNNER


class MobileTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)

        # ---- connection
        conn = card()
        form = QFormLayout(conn)
        form.setContentsMargins(14, 10, 14, 10)
        self.url = QLineEdit(mobile_sync.server_url())
        self.url.setProperty("is_data", True)
        save = QPushButton("Save address")
        save.clicked.connect(self._save_url)
        keyb = QPushButton("Create desktop key…")
        keyb.setToolTip("Creates the key this PC uses to talk to the server; the server needs its fingerprint")
        keyb.clicked.connect(self._new_key)
        urow = QHBoxLayout()
        urow.addWidget(self.url, 1)
        urow.addWidget(save)
        urow.addWidget(keyb)
        form.addRow("Server address", urow)
        self.sync_btn = QPushButton("Sync now")
        self.sync_btn.setObjectName("primary")
        self.sync_btn.clicked.connect(self.sync_now)
        self.state = QLabel("")
        self.state.setObjectName("muted")
        self.state.setWordWrap(True)
        srow = QHBoxLayout()
        srow.addWidget(self.sync_btn)
        srow.addWidget(self.state, 1)
        form.addRow("Sync", srow)
        admin = security_auth.is_admin()
        for w in (self.url, save, keyb):
            w.setEnabled(admin)
        lay.addWidget(conn)

        split = QSplitter(Qt.Horizontal)
        # ---- phone access
        left = card()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 10, 12, 10)
        ll.addWidget(_h("Phone access"))
        self.staff = DataTable([
            Column("name", "Clinician", stretch=True, entity="clinician"),
            Column("staff_id", "Staff ID", 80),
            Column("access", "Access", 90),
            Column("open_visits", "Open visits", 85, "right"),
        ], "Nobody has visits in Arrangement yet.")
        ll.addWidget(self.staff, 1)
        brow = QHBoxLayout()
        pin = QPushButton("Set PIN…")
        pin.clicked.connect(self._set_pin)
        off = QPushButton("Turn off")
        off.clicked.connect(lambda: self._set_active(False))
        on = QPushButton("Turn on")
        on.clicked.connect(lambda: self._set_active(True))
        for b in (pin, on, off):
            brow.addWidget(b)
        brow.addStretch(1)
        ll.addLayout(brow)
        split.addWidget(left)

        # ---- reports inbox
        right = card()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 10, 12, 10)
        head = QHBoxLayout()
        head.addWidget(_h("Phone reports"))
        head.addStretch(1)
        self.filter = QComboBox()
        for key, label in (("new", "Waiting"), ("applied", "Applied"), ("rejected", "Rejected"), ("all", "All")):
            self.filter.addItem(label, key)
        self.filter.currentIndexChanged.connect(self._load_reports)
        head.addWidget(self.filter)
        rl.addLayout(head)
        self.reports = DataTable([
            Column("request_id", "Request", 150),
            Column("patient_name", "Patient", stretch=True),
            Column("staff_name", "Clinician", 150),
            Column("status", "Result", 80, fmt=lambda v, r: "Done" if v == "done" else "Not done"),
            Column("receipt_number", "Receipt #", 110, fmt=lambda v, r: v or "—"),
            Column("amount_collected", "Collected", 85, "right", fmt=lambda v, r: data.money(v) if str(v or "").strip() else "—"),
            Column("summary", "Report", stretch=True, fmt=lambda v, r: (str(r.get("not_done_reason") or "") + "  ·  " if r.get("not_done_reason") else "") + (v or "")),
            Column("state_note", "Note", 120, fmt=lambda v, r: v or ""),
        ], "No phone reports waiting.")
        rl.addWidget(self.reports, 1)
        arow = QHBoxLayout()
        apply_b = QPushButton("Apply to the visit")
        apply_b.setObjectName("primary")
        apply_b.setToolTip("Mark the visit Done (or Not done) with the times, receipt, payment and notes from the phone")
        apply_b.clicked.connect(self.apply_selected)
        rej = QPushButton("Reject…")
        rej.setObjectName("danger")
        rej.clicked.connect(self.reject_selected)
        openb = QPushButton("Open request")
        openb.clicked.connect(self._open_request)
        arow.addWidget(apply_b)
        arow.addWidget(openb)
        arow.addStretch(1)
        arow.addWidget(rej)
        rl.addLayout(arow)
        split.addWidget(right)
        split.setStretchFactor(0, 2)
        split.setStretchFactor(1, 5)
        lay.addWidget(split, 1)

    # ---- data
    def refresh(self) -> None:
        self.staff.set_rows(mobile_sync.staff_access())
        self._load_reports()
        cfg = mobile_sync.load_config()
        if not mobile_sync.configured():
            self.state.setText("Not set up: enter the server address and create the desktop key (see docs/MOBILE_APP.md).")
        else:
            self.state.setText(f"Last sync: {cfg.get('last_sync') or 'never'}. Syncs every 5 minutes while the app is open.")

    def _load_reports(self, *_: object) -> None:
        self.reports.set_rows(mobile_sync.reports(self.filter.currentData() or "new"))

    # ---- connection
    def _save_url(self) -> None:
        try:
            mobile_sync.set_server(self.url.text())
        except ValueError as exc:
            warn(self, "Server address", str(exc))
            return
        self.refresh()

    def _new_key(self) -> None:
        if mobile_sync.load_config().get("key") and not confirm(
                self, "Desktop key", "A desktop key exists. A new one stops syncing until the server is given its new "
                "fingerprint. Create a new key?", "Create"):
            return
        fp = mobile_sync.new_desk_key()
        dlg = QInputDialog(self)
        dlg.setWindowTitle(i18n.tr("Desktop key"))
        dlg.setLabelText(i18n.tr("Give this fingerprint to whoever runs the server (setting DESK_KEY_SHA256). "
                                 "The key itself stays on this PC, encrypted for this Windows account."))
        dlg.setTextValue(fp)
        dlg.exec()
        self.refresh()

    def sync_now(self) -> None:
        if not mobile_sync.configured():
            warn(self, "Mobile app", "Enter the server address and create the desktop key first.")
            return
        self.sync_btn.setEnabled(False)
        self.state.setText("Syncing…")
        if not runner().start(self._synced):
            self.sync_btn.setEnabled(True)

    def _synced(self, res: Any, err: str) -> None:
        self.sync_btn.setEnabled(True)
        if err:
            self.state.setText(f"Sync failed at {time.strftime('%H:%M')}: {err}")
            return
        self.state.setText(f"Synced at {time.strftime('%H:%M')}: {res['visits']} visit(s) sent to {res['staff']} phone user(s), "
                           f"{res['new_reports']} new report(s).")
        self.refresh()
        BUS.data_changed.emit()

    # ---- phone access
    def _set_pin(self) -> None:
        r = self.staff.selected_row()
        if not r:
            info(self, "Set PIN", "Select a clinician first.")
            return
        pin, ok = QInputDialog.getText(self, i18n.tr("Set PIN"), i18n.tr(f"New PIN for {r['name']} (4 to 8 digits):"),
                                       QLineEdit.Password)
        if not ok:
            return
        try:
            mobile_sync.set_pin(r["staff_id"], pin)
        except ValueError as exc:
            warn(self, "Set PIN", str(exc))
            return
        info(self, "Set PIN", i18n.tr(f"Give {r['name']} their staff ID ({r['staff_id']}), the PIN, and the address "
                                      f"{mobile_sync.server_url() or '(not set yet)'}. It takes effect at the next sync."))
        self.refresh()

    def _set_active(self, active: bool) -> None:
        r = self.staff.selected_row()
        if not r or r.get("active") is None:
            info(self, "Phone access", "Select a clinician who has a PIN.")
            return
        mobile_sync.set_active(r["staff_id"], active)
        self.refresh()

    # ---- reports
    def apply_selected(self) -> bool:
        r = self.reports.selected_row()
        if not r or r.get("state") != "new":
            info(self, "Phone reports", "Select a waiting report first.")
            return False
        try:
            rid = mobile_sync.apply_report(r["report_id"])
        except ValueError as exc:
            warn(self, "Could not apply", i18n.tr(f"{exc}\n\nOpen the request, add what is missing, then apply again."))
            return False
        self.owner.status.emit(f"{rid} updated from the phone report")
        BUS.data_changed.emit()
        self.refresh()
        return True

    def reject_selected(self) -> None:
        r = self.reports.selected_row()
        if not r or r.get("state") != "new":
            info(self, "Phone reports", "Select a waiting report first.")
            return
        reason, ok = QInputDialog.getText(self, i18n.tr("Reject report"), i18n.tr("Reason (kept in the audit log):"))
        if not ok:
            return
        mobile_sync.reject_report(r["report_id"], reason.strip())
        self.refresh()

    def _open_request(self) -> None:
        r = self.reports.selected_row()
        if r:
            BUS.entity_requested.emit("request", r["request_id"], {})
