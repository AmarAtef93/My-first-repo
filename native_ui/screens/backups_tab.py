"""Settings & Tools > Backup & restore."""

from __future__ import annotations

import datetime

from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

import db
from app_paths import BACKUPS_DIR
from .. import i18n
from ..widgets import Column, DataTable, card, confirm, info, warn
from .base import Screen


from .tools_common import _open_folder, backup_reason, human_size


# ---------------------------------------------------------------------------------------------
class BackupsTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        note = QLabel("A backup is made automatically every day the app starts; the newest 30 are kept. "
                      "Backups are encrypted (AES-256). Without a passphrase the key is tied to this Windows "
                      "account, so only this user on this PC can restore them. Choose a passphrase to make a "
                      "backup you can restore anywhere.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("created_at", "Created", 150),
            Column("reason", "Reason", stretch=True),
            Column("kind", "Type", 90),
            Column("size", "Size", 90, "right"),
            Column("filename", "File", 300),
        ], "No backups yet.")
        self.table.set_empty_action("Back up now", self._backup_now)
        bl.addWidget(self.table)
        lay.addWidget(box, 1)

        btns = QHBoxLayout()
        now = QPushButton("Back up now")
        now.setObjectName("primary")
        now.clicked.connect(self._backup_now)
        pw = QPushButton("Back up with passphrase")
        pw.clicked.connect(lambda: self._backup_now(ask_passphrase=True))
        restore = QPushButton("Restore selected")
        restore.setObjectName("danger")
        restore.clicked.connect(self._restore)
        folder = QPushButton("Open backup folder")
        folder.clicked.connect(lambda: _open_folder(BACKUPS_DIR))
        for b in (now, pw, restore):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(folder)
        lay.addLayout(btns)

    def refresh(self) -> None:
        rows = []
        for b in db.list_database_backups():
            rows.append({**b, "reason": backup_reason(b["filename"]), "kind": "Encrypted" if b["encrypted"] else "Legacy",
                         "size": human_size(b["size_bytes"])})
        self.table.set_rows(rows)
        if rows:
            newest = rows[0]
            age = datetime.datetime.now() - datetime.datetime.strptime(newest["created_at"], "%Y-%m-%d %H:%M:%S")
            hours = int(age.total_seconds() // 3600)
            ago = "less than an hour ago" if hours < 1 else (f"{hours} hour(s) ago" if hours < 48 else f"{hours // 24} days ago")
            stale = hours >= 48
            self.status.setText(f"Last backup: {newest['created_at']} ({ago}).  {len(rows)} backup(s) stored."
                                + ("  It has been more than 2 days: back up now." if stale else ""))
            self.status.setStyleSheet("color:#b45309; font-weight:600;" if stale else "color:#0B7A3B; font-weight:600;")
        else:
            self.status.setText("No backup exists yet. Back up now.")
            self.status.setStyleSheet("color:#c0392b; font-weight:600;")

    def _backup_now(self, ask_passphrase: bool = False) -> None:
        passphrase = None
        if ask_passphrase:
            text, ok = QInputDialog.getText(self, i18n.tr("Backup passphrase"),
                                            i18n.tr("Passphrase (remember it, it cannot be recovered):"),
                                            QLineEdit.Password)
            if not ok or not text.strip():
                return
            passphrase = text.strip()
        try:
            res = db.backup_database(reason="manual", max_keep=30, passphrase=passphrase)
        except Exception as exc:
            warn(self, "Backup failed", str(exc))
            return
        self.owner.status.emit(f"Backup created: {res.get('filename', '')}")
        self.refresh()

    def _restore(self) -> None:
        row = self.table.selected_row()
        if not row:
            warn(self, "Nothing selected", "Select a backup first.")
            return
        if not confirm(self, "Restore backup",
                       f"Replace ALL current data with the backup from {row['created_at']}?\n\n"
                       "Everything entered since then will be lost. A safety backup of the current data is made "
                       "first, so this can be undone.", "Restore"):
            return
        res = db.restore_database(row["filename"])
        err = str(res.get("error") or "").lower()
        if not res.get("ok") and row["encrypted"] and any(w in err for w in ("passphrase", "decrypt", "key", "tag")):
            text, ok = QInputDialog.getText(self, i18n.tr("Backup passphrase"), i18n.tr("This backup needs its passphrase:"),
                                            QLineEdit.Password)
            if not ok:
                return
            res = db.restore_database(row["filename"], passphrase=text.strip() or None)
        if not res.get("ok"):
            warn(self, "Restore failed", str(res.get("error") or "Unknown error") +
                 "\n\nYour current data was not changed.")
            return
        info(self, "Restore complete", f"Restored from {res['restored_from']}.\nSafety copy of the previous data: "
                                       f"{res['safety_backup']}")
        self.owner.changed.emit()
