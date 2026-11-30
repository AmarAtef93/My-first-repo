"""Sidebar navigation button: outline icon, label, and an optional count badge (like the old design)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

from . import icons

# filled badges mean work waiting; "total" is only a count (outlined, so it does not look like a to-do)
BADGE_STYLES = {
    "blue": "background:#10A0D8; color:#ffffff;",
    "orange": "background:#D97706; color:#ffffff;",
    "gray": "background:#12355A; color:#D6E6F2;",
    "total": "background:transparent; color:#9FC3DD; border:1px solid #2E5378;",
}


class NavButton(QPushButton):
    """A checkable sidebar row. `text()` / `setText()` address the label so callers treat it like a button."""

    def __init__(self, label: str, icon_name: str) -> None:
        super().__init__()
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.icon_name = icon_name
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(10)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(22, 22)
        self.icon_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.text_label = QLabel(label.replace("&&", "&"))  # a QLabel has no shortcut marker to escape
        self.text_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.badge = QLabel("")
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.badge.setFixedHeight(20)              # a small pill, not a box the height of the row
        self.badge.setMinimumWidth(26)
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.hide()
        row.addWidget(self.icon_label)
        row.addWidget(self.text_label, 1)
        row.addWidget(self.badge, 0, Qt.AlignVCenter)
        self.toggled.connect(self._restyle)
        self._restyle(False)

    def _restyle(self, checked: bool) -> None:
        color = "#ffffff" if checked else "#cbd5e1"
        self.icon_label.setPixmap(icons.pixmap(self.icon_name, 22, color))
        weight = "600" if checked else "400"
        self.text_label.setStyleSheet(f"color:{'#ffffff' if checked else '#D6E6F2'}; font-weight:{weight}; background:transparent;")

    def enterEvent(self, ev) -> None:  # noqa: N802
        if not self.isChecked():
            self.icon_label.setPixmap(icons.pixmap(self.icon_name, 22, "#7dd3fc"))
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:  # noqa: N802
        self._restyle(self.isChecked())
        super().leaveEvent(ev)

    def set_collapsed(self, collapsed: bool) -> None:
        """Icon-only row (label and count hidden, label shown as a tooltip)."""
        self.text_label.setVisible(not collapsed)
        self._collapsed = collapsed
        if collapsed:
            self.badge.hide()
        self.layout().setContentsMargins(0 if collapsed else 12, 0, 0 if collapsed else 12, 0)
        self.layout().setAlignment(self.icon_label, Qt.AlignCenter if collapsed else Qt.Alignment())
        self.setToolTip(self.text_label.text() if collapsed else "")

    def text(self) -> str:  # noqa: D102
        return self.text_label.text()

    def setText(self, text: str) -> None:  # noqa: N802, D102
        self.text_label.setText(text.replace("&&", "&"))

    def set_badge(self, text: str, kind: str = "gray") -> None:
        """Show a small count pill ('' hides it)."""
        self._badge_text = text
        if not text or getattr(self, "_collapsed", False):
            self.badge.hide()
            return
        self.badge.setText(text)
        self._badge_text = text
        self.badge.setStyleSheet(f"{BADGE_STYLES.get(kind, BADGE_STYLES['gray'])} border-radius:10px; padding:0px 8px; "
                                 "font-size:8pt; font-weight:600;")
        self.badge.show()
