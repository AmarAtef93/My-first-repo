"""Settings & Tools > Privacy: data protection and leakage prevention (administrators)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

import db_core
from .. import i18n, privacy
from ..widgets import Column, DataTable, card, info, warn
from .base import Screen


class PrivacyTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        intro = QLabel("Controls that keep patient data inside the hospital: what happens when a file is exported, "
                       "when the screen is left open, and who can open the data folder.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(14, 12, 14, 12)
        self.confirm = QCheckBox("Ask for confirmation before any export or print")
        self.watermark = QCheckBox("Add a confidentiality notice (user and time) to every export")
        self.mask_box = QCheckBox("Mask PIN, mobile and patient names in exports")
        self.capture = QCheckBox("Block screenshots, screen recording and screen sharing of this window")
        self.harden = QCheckBox("Restrict the data folder to this Windows user at start-up")
        for c in (self.confirm, self.watermark, self.mask_box, self.capture, self.harden):
            c.toggled.connect(self._changed)
            bl.addWidget(c)
        row = QHBoxLayout()
        row.addWidget(QLabel("Hide the screen after (minutes, 0 = never):"))
        self.cover = QSpinBox()
        self.cover.setRange(0, 240)
        self.cover.valueChanged.connect(self._changed)
        row.addWidget(self.cover)
        self.pin_state = QLabel("")
        self.pin_state.setObjectName("muted")
        self.set_pin = QPushButton("Set privacy PIN…")
        self.set_pin.clicked.connect(self._set_pin)
        self.clear_pin = QPushButton("Remove PIN")
        self.clear_pin.clicked.connect(self._clear_pin)
        row.addWidget(self.pin_state)
        row.addWidget(self.set_pin)
        row.addWidget(self.clear_pin)
        row.addStretch(1)
        bl.addLayout(row)
        row2 = QHBoxLayout()
        self.folder = QLabel("")
        self.folder.setObjectName("muted")
        self.folder.setProperty("is_data", True)
        apply_btn = QPushButton("Restrict data folder now")
        apply_btn.clicked.connect(self._harden_now)
        row2.addWidget(QLabel("Data folder access:"))
        row2.addWidget(self.folder, 1)
        row2.addWidget(apply_btn)
        bl.addLayout(row2)
        lay.addWidget(box)

        lay.addWidget(QLabel("Recent exports and prints"))
        self.table = DataTable([
            Column("created_str", "When", 140), Column("user_id", "User", 110),
            Column("user_note", "What was exported", stretch=True), Column("record_id", "File", 260),
        ], "Nothing has been exported yet.", sortable=False)
        lay.addWidget(self.table, 1)

    def refresh(self) -> None:
        p = privacy.prefs()
        self._loading = True
        self.confirm.setChecked(p["confirm_export"])
        self.watermark.setChecked(p["watermark"])
        self.mask_box.setChecked(p["mask_exports"])
        self.capture.setChecked(p["block_capture"])
        self.harden.setChecked(p["harden_folder"])
        self.cover.setValue(int(p["cover_minutes"]))
        self._loading = False
        self.pin_state.setText("Privacy PIN is set" if p["pin_hash"] else "No privacy PIN")
        self.clear_pin.setEnabled(bool(p["pin_hash"]))
        self.folder.setText(i18n.tr(privacy.folder_status()))
        try:
            rows = db_core.query_audit_events(record_type="export", limit=100)
        except Exception:
            rows = []
        self.table.set_rows(rows)

    def _changed(self, *_: object) -> None:
        if self._loading:
            return
        privacy.save(confirm_export=self.confirm.isChecked(), watermark=self.watermark.isChecked(),
                     mask_exports=self.mask_box.isChecked(), block_capture=self.capture.isChecked(),
                     harden_folder=self.harden.isChecked(), cover_minutes=self.cover.value())
        win = self.window()
        if hasattr(win, "apply_privacy_prefs"):
            win.apply_privacy_prefs()
        self.owner.status.emit("Privacy settings saved")

    def _set_pin(self) -> None:
        pin, ok = QInputDialog.getText(self, i18n.tr("Privacy PIN"), i18n.tr("New privacy PIN (at least 4 characters):"),
                                       QLineEdit.Password)
        if not ok or not pin:
            return
        try:
            privacy.set_pin(pin)
        except ValueError as exc:
            warn(self, "Could not set the PIN", str(exc))
            return
        self.refresh()

    def _clear_pin(self) -> None:
        privacy.set_pin("")
        self.refresh()

    def _harden_now(self) -> None:
        ok, msg = privacy.harden_data_folder()
        (info if ok else warn)(self, "Data folder", msg)
        self.refresh()
