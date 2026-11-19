"""Settings & Tools > Users (administrators only)."""

from __future__ import annotations

import datetime

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

import security_auth
from .. import i18n
from ..widgets import Column, DataTable, card, info, warn
from .base import Screen




class UserDialog(QDialog):
    """Add a user, or edit one (name, role, active; username is fixed)."""

    def __init__(self, parent, user: dict | None = None) -> None:
        super().__init__(parent)
        self.user = user
        self.setWindowTitle("Edit user" if user else "Add user")
        self.setMinimumWidth(440)
        form = QFormLayout()
        self.username = QLineEdit(user["username"] if user else "")
        self.username.setMaxLength(security_auth.USERNAME_MAX_LENGTH)
        self.username.setEnabled(user is None)
        self.full_name = QLineEdit(user["full_name"] if user else "")
        self.full_name.setMaxLength(80)
        self.role = QComboBox()
        for r in security_auth.ROLES:
            self.role.addItem(r, r)
        if user:
            self.role.setCurrentIndex(max(0, self.role.findData(user["role"])))
        else:
            self.role.setCurrentIndex(self.role.findData("Coordinator"))
        self.active = QCheckBox("Account is active")
        self.active.setChecked(bool(user["is_active"]) if user else True)
        form.addRow("Username *", self.username)
        form.addRow("Full name", self.full_name)
        form.addRow("Role", self.role)
        if user is None:
            self.password = QLineEdit()
            self.password.setEchoMode(QLineEdit.Password)
            self.password2 = QLineEdit()
            self.password2.setEchoMode(QLineEdit.Password)
            form.addRow("Temporary password *", self.password)
            form.addRow("Confirm password *", self.password2)
        else:
            form.addRow("", self.active)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        note = QLabel("Passwords need at least 10 characters with letters and numbers. The person chooses their own "
                      "password the first time they sign in." if user is None else
                      "Use “Reset password” in the list to set a new temporary password.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Save")
        box.button(QDialogButtonBox.Ok).setObjectName("primary")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        i18n.apply(self)

    def accept(self) -> None:  # noqa: D102
        try:
            if self.user is None:
                if self.password.text() != self.password2.text():
                    warn(self, "Passwords differ", "The two passwords do not match.")
                    return
                security_auth.create_user(self.username.text(), self.full_name.text(), self.role.currentData(),
                                          self.password.text())
            else:
                security_auth.update_user(self.user["username"], full_name=self.full_name.text(),
                                          role=self.role.currentData(), is_active=self.active.isChecked())
        except (ValueError, PermissionError) as exc:
            warn(self, "Could not save user", str(exc))
            return
        super().accept()


class UsersTab(QWidget):
    """Administrators add and modify accounts here."""

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("username", "Username", 150),
            Column("full_name", "Full name", stretch=True),
            Column("role", "Role", 120),
            Column("status", "Status", 120),
            Column("must_change_password", "Password", 150, fmt=lambda v, r: "Must change at sign-in" if v else "Set"),
            Column("created_at", "Created", 110,
                   fmt=lambda v, r: datetime.datetime.fromtimestamp(float(v)).strftime("%Y-%m-%d") if v else ""),
        ], "No user accounts yet.")
        self.table.table.doubleClicked.connect(lambda *_: self._edit())
        bl.addWidget(self.table)
        lay.addWidget(box, 1)
        btns = QHBoxLayout()
        add = QPushButton("Add user…")
        add.setObjectName("primary")
        add.clicked.connect(self._add)
        self.edit_btn = QPushButton("Edit user…")
        self.edit_btn.clicked.connect(self._edit)
        self.reset_btn = QPushButton("Reset password…")
        self.reset_btn.clicked.connect(self._reset)
        self.toggle_btn = QPushButton("Deactivate / activate")
        self.toggle_btn.clicked.connect(self._toggle)
        for b in (add, self.edit_btn, self.reset_btn, self.toggle_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)

    def refresh(self) -> None:
        import security_auth as sa
        self.note.setText(
            "Accounts become active when sign-in is turned on. Sign-in is currently switched off, so everyone uses the "
            "built-in administrator." if not sa.LOGIN_REQUIRED else "Only administrators see this page.")
        try:
            users = security_auth.list_users()
        except PermissionError as exc:
            warn(self, "Administrators only", str(exc))
            users = []
        rows = [{**u, "status": "Locked" if u["locked"] else ("Active" if u["is_active"] else "Disabled")} for u in users]
        self.table.set_rows(rows, row_color=lambda r: "#52606D" if not r["is_active"] else None)

    def _selected(self) -> dict | None:
        u = self.table.selected_row()
        if not u:
            warn(self, "Nothing selected", "Select a user first.")
        return u

    def _add(self) -> None:
        if UserDialog(self).exec():
            self.owner.status.emit("User added")
            self.refresh()

    def _edit(self) -> None:
        u = self._selected()
        if u and UserDialog(self, u).exec():
            self.owner.status.emit(f"User {u['username']} updated")
            self.refresh()

    def _reset(self) -> None:
        u = self._selected()
        if not u:
            return
        pw, ok = QInputDialog.getText(self, i18n.tr("Reset password"),
                                      i18n.tr(f"New temporary password for {u['username']}:"), QLineEdit.Password)
        if not ok or not pw:
            return
        try:
            security_auth.update_user(u["username"], new_password=pw)
        except (ValueError, PermissionError) as exc:
            warn(self, "Could not reset the password", str(exc))
            return
        info(self, "Password reset", "The new password is temporary: the person must choose their own at next sign-in.")
        self.refresh()

    def _toggle(self) -> None:
        u = self._selected()
        if not u:
            return
        try:
            security_auth.update_user(u["username"], is_active=not u["is_active"])
        except (ValueError, PermissionError) as exc:
            warn(self, "Could not change the account", str(exc))
            return
        self.owner.status.emit(f"User {u['username']} {'deactivated' if u['is_active'] else 'activated'}")
        self.refresh()
