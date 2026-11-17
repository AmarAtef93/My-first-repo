"""Base class for screens."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


class Screen(QWidget):
    """A screen refreshes its data when shown and tells the shell when data changed."""

    changed = Signal()  # emitted after any write so other screens/badges can refresh
    status = Signal(str)  # short message for the status bar

    def refresh(self) -> None:  # pragma: no cover - overridden
        pass
