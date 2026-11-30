"""Undo after delete, merge and combine.

Those actions take an encrypted backup first. Right after one, the window shows a bar ("Visit REQ-… deleted  [Undo]")
for UNDO_SECONDS. Undo puts the backup back through db_core.undo_with_backup, which refuses when anything else was
saved in the meantime and keeps the action in the audit trail.

A screen uses it like this:
    before = undo.mark()
    res = db.delete_done_request(rid)          # returns {"backup": ...}
    BUS.data_changed.emit()
    undo.offer(f"Visit {rid} deleted", res.get("backup"), before)
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

import db_core
from . import i18n

UNDO_SECONDS = 30


def mark() -> int:
    """Call just before the action."""
    return db_core.audit_mark()


def offer(text: str, backup: str | None, before: int) -> None:
    """Call right after the action (and after the screens refreshed): shows the Undo bar."""
    if not backup:
        return
    from .widgets import BUS
    BUS.undo_offered.emit({"text": text, "backup": backup, "before": int(before),
                           "fingerprint": db_core.content_fingerprint()})


class UndoBar(QFrame):
    """The strip at the bottom of the window with the last action and its Undo button."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("undoBar")
        self.setStyleSheet("QFrame#undoBar { background: #0B2540; border-radius: 8px; } "
                           "QFrame#undoBar QLabel { color: #ffffff; } "
                           "QPushButton#undoBtn { background: transparent; color: #7FD3F7; border: 1px solid #7FD3F7; "
                           "font-weight: 600; padding: 4px 14px; } "
                           "QPushButton#undoClose { background: transparent; color: #9fb3cc; border: none; padding: 4px 8px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 6, 8, 6)
        self.label = QLabel("")
        self.label.setProperty("is_data", True)       # already in the interface language
        self.button = QPushButton(i18n.tr("Undo"))
        self.button.setObjectName("undoBtn")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.undo)
        close = QPushButton("✕")
        close.setObjectName("undoClose")
        close.setToolTip(i18n.tr("Close"))
        close.clicked.connect(self.dismiss)
        row.addWidget(self.label, 1)
        row.addWidget(self.button)
        row.addWidget(close)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.info: dict[str, Any] | None = None
        self.message: Callable[[str], Any] | None = None   # set by the window: shows a status-bar message
        self.hide()

    def show_offer(self, info: dict[str, Any]) -> None:
        self.info = info
        self.button.setText(i18n.tr("Undo"))
        self.label.setText(i18n.tr(info["text"]) + "  ·  " + i18n.tr("A backup was made first."))
        self.show()
        self.timer.start(UNDO_SECONDS * 1000)

    def dismiss(self) -> None:
        self.timer.stop()
        self.info = None
        self.hide()

    def undo(self) -> None:
        info = self.info
        if not info:
            return
        self.dismiss()
        from .widgets import BUS, warn
        try:
            db_core.undo_with_backup(info["backup"], info["before"], info["fingerprint"], info["text"])
        except ValueError as exc:
            warn(self.window(), "Undo", str(exc))
            return
        BUS.data_changed.emit()
        if callable(self.message):
            self.message(i18n.tr("Undone: ") + i18n.tr(info["text"]))
