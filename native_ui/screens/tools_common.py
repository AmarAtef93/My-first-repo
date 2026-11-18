"""Shared helpers for the Settings & Tools tabs."""

from __future__ import annotations

import os
import re

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QLabel,
)





def _h(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet("font-weight:600; font-size:11pt;")
    return lab


def _open_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def backup_reason(filename: str) -> str:
    m = re.match(r"alexandria_care_\d{8}_\d{6}_(.+?)(?:_\d+)?\.db(?:\.enc)?$", filename)
    return (m.group(1) if m else "").replace("_", " ")
