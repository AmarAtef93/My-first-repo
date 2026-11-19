"""Settings & Tools > About."""

from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from app_paths import DATA_DIR, DB_PATH
from .. import APP_VERSION, data
from ..widgets import card
from .base import Screen


from .tools_common import _open_folder, human_size


# ---------------------------------------------------------------------------------------------
class AboutTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        box = card()
        form = QFormLayout(box)
        form.setContentsMargins(16, 14, 16, 14)
        self.labels: dict[str, QLabel] = {}
        for key, title in (("version", "Version"), ("folder", "Data folder"), ("db", "Database"),
                           ("counts", "Records"), ("login", "Sign-in")):
            lab = QLabel("")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(lab.textInteractionFlags() | lab.textInteractionFlags().TextSelectableByMouse)
            self.labels[key] = lab
            form.addRow(title, lab)
        # text size for small or distant screens (saved per user on this PC)
        from .. import ui_prefs
        self.text_size = QComboBox()
        for pct in ui_prefs.TEXT_SIZES:
            self.text_size.addItem(f"{pct}%", pct)
        self.text_size.setCurrentIndex(max(0, self.text_size.findData(ui_prefs.text_size())))
        self.text_size.currentIndexChanged.connect(self._text_size_changed)
        form.addRow("Text size", self.text_size)
        reset = QPushButton("Reset column widths and sorting")
        reset.setToolTip("Forget the column widths and sort order remembered for every list")
        reset.clicked.connect(self._reset_layouts)
        form.addRow("", reset)
        lay.addWidget(box)
        btns = QHBoxLayout()
        b1 = QPushButton("Open data folder")
        b1.clicked.connect(lambda: _open_folder(DATA_DIR))
        b2 = QPushButton("Open exports folder")
        b2.clicked.connect(lambda: _open_folder(self._exports()))
        btns.addWidget(b1)
        btns.addWidget(b2)
        btns.addStretch(1)
        lay.addLayout(btns)
        lay.addStretch(1)

    def _text_size_changed(self, *_: object) -> None:
        from PySide6.QtWidgets import QApplication
        from .. import theme, ui_prefs
        ui_prefs.set_text_size(int(self.text_size.currentData() or 100))
        QApplication.instance().setStyleSheet(theme.qss())

    def _reset_layouts(self) -> None:
        from .. import ui_prefs
        from ..widgets import DataTable
        ui_prefs.load()["tables"] = {}
        ui_prefs.save()
        for t in self.window().findChildren(DataTable):
            t.reset_layout()

    @staticmethod
    def _exports() -> str:
        from .reports import export_dir
        return export_dir()

    def refresh(self) -> None:
        import security_auth
        size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0
        c = data.counts()
        self.labels["version"].setText(f"Home Care Portal {APP_VERSION} (native)")
        self.labels["folder"].setText(DATA_DIR)
        self.labels["db"].setText(f"{DB_PATH}  ({human_size(size)})")
        self.labels["counts"].setText(f"{c['patients']} patients, {c['new']} new, {c['arranging']} in arrangement, "
                                      f"{c['done']} done, {c['not_done']} not done")
        self.labels["login"].setText("Required" if security_auth.LOGIN_REQUIRED else
                                     "Switched off (development build): every action is recorded as 'local-admin'")
