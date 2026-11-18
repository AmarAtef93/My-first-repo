"""Privacy cover: hides the whole window after a period of inactivity."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from . import i18n, icons, privacy


class PrivacyCover(QWidget):
    lifted = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("privacyCover")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#privacyCover { background: #0f1b2d; } QLabel { color: #e2e8f0; }")
        self.setFocusPolicy(Qt.StrongFocus)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        self.icon = QLabel()
        self.icon.setPixmap(icons.icon("lock", 56, "#94a3b8").pixmap(56, 56))
        self.icon.setAlignment(Qt.AlignCenter)
        self.title = QLabel("Screen hidden to protect patient data")
        self.title.setStyleSheet("font-size:20px; font-weight:700; color:#ffffff;")
        self.title.setAlignment(Qt.AlignCenter)
        self.hint = QLabel("")
        self.hint.setAlignment(Qt.AlignCenter)
        self.pin = QLineEdit()
        self.pin.setEchoMode(QLineEdit.Password)
        self.pin.setFixedWidth(240)
        self.pin.setPlaceholderText("Privacy PIN")
        self.pin.setStyleSheet("background:#ffffff; color:#0f1b2d; padding:6px;")
        self.pin.returnPressed.connect(self._try)
        self.btn = QPushButton("Continue")
        self.btn.setObjectName("primary")
        self.btn.setFixedWidth(240)
        self.btn.clicked.connect(self._try)
        self.error = QLabel("")
        self.error.setStyleSheet("color:#fca5a5;")
        self.error.setAlignment(Qt.AlignCenter)
        for w in (self.icon, self.title, self.hint, self.pin, self.btn, self.error):
            lay.addWidget(w, 0, Qt.AlignHCenter)
        self.hide()

    def lock(self) -> None:
        needs_pin = bool(privacy.prefs()["pin_hash"])
        self.pin.setVisible(needs_pin)
        self.btn.setVisible(needs_pin)
        self.pin.clear()
        self.error.setText("")
        self.hint.setText("Enter the privacy PIN to continue." if needs_pin else "Click anywhere or press a key to continue.")
        i18n.apply(self)
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        (self.pin if needs_pin else self).setFocus()

    def _try(self) -> None:
        if privacy.check_pin(self.pin.text()):
            self.hide()
            self.lifted.emit()
        else:
            self.error.setText("Wrong PIN.")
            self.pin.selectAll()

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if not privacy.prefs()["pin_hash"]:
            self._try()

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if not privacy.prefs()["pin_hash"]:
            self._try()
        else:
            super().keyPressEvent(ev)
