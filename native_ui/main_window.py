"""Main window: sidebar navigation, screen stack, status bar, shortcuts, remembered geometry."""

from __future__ import annotations

import json
import os
from typing import Any

from PySide6.QtCore import QLocale, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from . import data, i18n, search, theme
from .palette import Palette
from .screens.arrangement import ArrangementScreen
from .screens.completed import CompletedScreen
from .screens.dashboard import DashboardScreen
from .screens.patients import PatientsScreen
from .screens.reports import ReportsScreen
from .screens.requests import RequestsScreen
from .screens.tools import ToolsScreen

APP_TITLE = "Home Care Portal — Saudi German Hospital"


class MainWindow(QMainWindow):
    def __init__(self, state_path: str | None = None, icon_path: str | None = None,
                 prefs_path: str | None = None) -> None:
        i18n.install_hooks()  # before any widget exists, so every text setter is tracked
        super().__init__()
        self.state_path = state_path
        self.prefs_path = prefs_path
        self.setWindowTitle(APP_TITLE)
        if icon_path and os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.setMinimumSize(1024, 680)

        self.screens: list[tuple[str, str, Any]] = [
            ("dashboard", "Dashboard", DashboardScreen()),
            ("requests", "Requests", RequestsScreen()),
            ("arrangement", "Arrangement", ArrangementScreen()),
            ("completed", "Completed Visits", CompletedScreen()),
            ("patients", "Patients", PatientsScreen()),
            ("reports", "Reports", ReportsScreen()),
            ("tools", "Settings && Tools", ToolsScreen()),
        ]

        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(230)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 18, 0, 10)
        sl.setSpacing(0)
        brand = QLabel("Home Care Portal")
        brand.setObjectName("brand")
        brand.setContentsMargins(16, 0, 16, 0)
        sub = QLabel("Saudi German Hospital Alexandria")
        sub.setObjectName("brandSub")
        sub.setContentsMargins(16, 0, 16, 14)
        sl.addWidget(brand)
        sl.addWidget(sub)

        top_buttons: list[QPushButton] = []
        bottom_buttons: list[QPushButton] = []
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.nav: dict[str, QPushButton] = {}
        for i, (key, label, screen) in enumerate(self.screens):
            btn = QPushButton(label)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, idx=i: self.show_screen(idx))
            self.group.addButton(btn)
            (bottom_buttons if key == "tools" else top_buttons).append(btn)
            self.nav[key] = btn
            self.stack.addWidget(screen)
            screen.changed.connect(self.refresh_all)
            if hasattr(screen, "navigate"):
                screen.navigate.connect(self.open_screen)
            if hasattr(screen, "log_session"):
                screen.log_session.connect(self.start_session_for)
            screen.status.connect(lambda msg: self.statusBar().showMessage(msg, 6000))
        for b in top_buttons:
            sl.addWidget(b)
        sl.addStretch(1)
        for b in bottom_buttons:
            sl.addWidget(b)
        self.search_btn = QPushButton("Search   Ctrl+K")
        self.search_btn.setObjectName("nav")
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.clicked.connect(self.open_palette)
        sl.insertWidget(2, self.search_btn)  # right under the brand
        self.lang_btn = QPushButton("العربية")
        self.lang_btn.setObjectName("nav")
        self.lang_btn.setCursor(Qt.PointingHandCursor)
        self.lang_btn.clicked.connect(self.toggle_language)
        sl.addWidget(self.lang_btn)
        foot = QLabel("Local administrator")
        foot.setObjectName("navFoot")
        sl.addWidget(foot)

        content = QWidget()
        content.setObjectName("content")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.stack)

        outer.addWidget(side)
        outer.addWidget(content, 1)
        self.statusBar().showMessage("Ready")

        for i in range(len(self.screens)):
            act = QAction(self)
            act.setShortcut(QKeySequence(f"Ctrl+{i + 1}"))
            act.triggered.connect(lambda _=False, idx=i: self.show_screen(idx))
            self.addAction(act)
        find = QAction(self)
        find.setShortcut(QKeySequence("Ctrl+K"))
        find.triggered.connect(self.open_palette)
        self.addAction(find)
        refresh = QAction(self)
        refresh.setShortcut(QKeySequence("F5"))
        refresh.triggered.connect(self.refresh_all)
        self.addAction(refresh)

        self.restore_state()
        self.show_screen(0)
        self.refresh_badges()
        if i18n.is_rtl():
            self._apply_direction()
            i18n.apply(self)

    # ---- navigation -----------------------------------------------------------------------
    def show_screen(self, index: int) -> None:
        index = max(0, min(index, len(self.screens) - 1))
        self.stack.setCurrentIndex(index)
        self.nav[self.screens[index][0]].setChecked(True)
        self.screens[index][2].refresh()
        i18n.apply(self)

    # ---- language -------------------------------------------------------------------------
    def _apply_direction(self) -> None:
        rtl = i18n.is_rtl()
        app = QApplication.instance()
        app.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        app.setStyleSheet(theme.qss(rtl))
        # Arabic month/day names in date pickers, but Western digits like the rest of the app.
        QLocale.setDefault(QLocale("ar_AE") if rtl else QLocale("en_US"))
        self.lang_btn.setText("English" if rtl else "العربية")

    def set_language(self, lang: str, persist: bool = True) -> None:
        i18n.set_language(lang)
        self._apply_direction()
        if persist and self.prefs_path:
            i18n.save_pref(self.prefs_path, i18n.LANG)
        self.refresh_all()
        self.statusBar().showMessage("Ready")

    def toggle_language(self) -> None:
        self.set_language("en" if i18n.is_rtl() else "ar")

    def open_screen(self, key: str, search: str = "") -> None:
        """Jump to a screen, optionally pre-filling its search box (Dashboard click-through, Ctrl+K)."""
        for i, (k, _label, screen) in enumerate(self.screens):
            if k == key:
                if search and hasattr(screen, "show_search"):
                    screen.show_search(search)
                elif search and hasattr(screen, "search"):
                    screen.search.setText(search)
                self.show_screen(i)
                return

    # ---- command palette (Ctrl+K) ----------------------------------------------------------
    def open_palette(self) -> None:
        screens = [(k, i18n.tr(label)) for k, label, _s in self.screens]
        cmds = [search.Hit("command", i18n.tr("Switch language"), "",
                           {"command": "language", "alt": "Switch language English Arabic"}, 2)]
        pal = Palette(self, screens, cmds)
        for c in pal.commands:  # English screen names also match while the UI is Arabic
            if c.kind == "screen":
                c.target["alt"] = next((l for k, l, _s in self.screens if k == c.target["screen"]), "")
        pal.chosen.connect(self.go_to)
        self._palette = pal
        pal.move(self.geometry().center().x() - pal.width() // 2, self.geometry().top() + 90)
        pal.exec()

    def start_session_for(self, service_type: str) -> None:
        """From the SOP: open Requests with that service already chosen."""
        self._screen_obj("requests").prefill_service(service_type)
        self.show_screen(self._screen_index("requests"))

    def go_to(self, hit) -> None:
        t = hit.target
        if hit.kind == "screen":
            self.open_screen(t["screen"])
        elif hit.kind == "command" and t.get("command") == "language":
            self.toggle_language()
        elif hit.kind == "patient":
            self.open_screen("patients", t["pin"])
        elif hit.kind in ("request", "receipt"):
            status, rid = t.get("status"), t["request"]
            if status == "new":
                self.open_screen("requests", rid)
            elif status == "arranging":
                self.open_screen("arrangement", rid)
            else:
                self._screen_obj("completed").show_search(rid, "not_done" if status == "not_done" else "done")
                self.show_screen(self._screen_index("completed"))
        elif hit.kind == "staff":
            self._screen_obj("tools").show_staff(t["name"])
            self.show_screen(self._screen_index("tools"))

    def _screen_index(self, key: str) -> int:
        return next(i for i, (k, _l, _s) in enumerate(self.screens) if k == key)

    def _screen_obj(self, key: str):
        return self.screens[self._screen_index(key)][2]

    def refresh_all(self) -> None:
        self.screens[self.stack.currentIndex()][2].refresh()
        self.refresh_badges()
        i18n.apply(self)

    def refresh_badges(self) -> None:
        c = data.counts()
        labels = {
            "dashboard": "Dashboard",
            "requests": f"Requests  ({c['new']})" if c["new"] else "Requests",
            "arrangement": f"Arrangement  ({c['arranging']})" if c["arranging"] else "Arrangement",
            "completed": "Completed Visits",
            "reports": "Reports",
            "tools": "Settings && Tools",
            "patients": f"Patients  ({c['patients']})" if c["patients"] else "Patients",
        }
        for key, text in labels.items():
            self.nav[key].setText(text)

    # ---- remembered window geometry -------------------------------------------------------
    def restore_state(self) -> None:
        geom: dict = {}
        if self.state_path and os.path.exists(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as fh:
                    geom = json.load(fh)
            except (OSError, ValueError):
                geom = {}
        w = int(geom.get("width") or 1280)
        h = int(geom.get("height") or 800)
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        if screen is not None:  # never open larger than the usable screen (taskbar excluded)
            avail = screen.availableGeometry()
            w, h = min(w, avail.width()), min(h, avail.height())
        self.resize(w, h)
        x, y = geom.get("x"), geom.get("y")
        if isinstance(x, int) and isinstance(y, int):
            if any(s.availableGeometry().contains(x + 40, y + 40) for s in QGuiApplication.screens()):
                self.move(x, y)
        if geom.get("maximized"):
            QTimer.singleShot(0, self.showMaximized)

    def save_state(self) -> None:
        if not self.state_path:
            return
        maximized = self.isMaximized()
        g = self.normalGeometry() if maximized else self.geometry()
        try:
            with open(self.state_path, "w", encoding="utf-8") as fh:
                json.dump({"width": g.width(), "height": g.height(), "x": g.x(), "y": g.y(),
                           "maximized": maximized}, fh)
        except OSError:
            pass

    def closeEvent(self, event) -> None:  # noqa: N802
        self.save_state()
        super().closeEvent(event)
