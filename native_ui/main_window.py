"""Main window: sidebar navigation, screen stack, status bar, shortcuts, remembered geometry."""

from __future__ import annotations

import time

import json
import os
from typing import Any

from PySide6.QtCore import QLocale, QObject, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
    QWidget,
)

from . import data, i18n, icons, reporting, search, theme
from .details import DetailPanel
from .privacy_cover import PrivacyCover
from . import privacy
from .widgets import BUS
from .nav import NavButton
from .palette import Palette
from .screens.arrangement import ArrangementScreen
from .screens.completed import CompletedScreen
from .screens.dashboard import DashboardScreen
from .screens.notdone import NotDoneScreen
from .screens.patients import PatientsScreen
from .screens.reports import ReportsScreen
from .screens.requests import RequestsScreen
from .screens.tools import ToolsScreen

APP_TITLE = "Home Care Portal — Saudi German Hospital"


class _ActivityFilter(QObject):
    """Remembers when the user last touched the mouse or keyboard (drives the privacy cover)."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self._win = win

    def eventFilter(self, _obj, ev) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if ev.type() in (QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.KeyPress, QEvent.Wheel):
            self._win._last_activity = time.monotonic()
        return False


class ScreenStack(QStackedWidget):
    """Pages sit in scroll areas, so on a small or heavily scaled screen the window can shrink and the page scrolls
    instead of forcing the whole window to be larger than the display. currentWidget() still returns the screen."""

    def addWidget(self, screen: QWidget) -> int:  # noqa: N802
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        area.setWidget(screen)
        return super().addWidget(area)

    def currentWidget(self) -> QWidget:  # noqa: N802
        w = super().currentWidget()
        return w.widget() if isinstance(w, QScrollArea) else w  # type: ignore[return-value]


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
        self.setMinimumSize(820, 520)

        self.screens: list[tuple[str, str, Any]] = [
            ("dashboard", "Dashboard", DashboardScreen()),
            ("requests", "Requests", RequestsScreen()),
            ("arrangement", "Arrangement", ArrangementScreen()),
            ("completed", "Completed Visits", CompletedScreen()),
            ("notdone", "Not Done", NotDoneScreen()),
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
        side.setFixedWidth(240)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 16, 0, 10)
        sl.setSpacing(0)

        # brand: logo tile + two-line name, as in the old sidebar
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(14, 0, 14, 16)
        brand_row.setSpacing(10)
        tile = QFrame()
        tile.setObjectName("logoTile")
        tile.setFixedSize(42, 42)
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(5, 5, 5, 5)
        logo = QLabel()
        logo.setAlignment(Qt.AlignCenter)
        lp = reporting.logo_path()
        if lp:
            logo.setPixmap(QPixmap(lp).scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        tl.addWidget(logo)
        self.brand_text = QWidget()
        names = QVBoxLayout(self.brand_text)
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(0)
        brand = QLabel("Home Care Portal")
        brand.setObjectName("brand")
        sub = QLabel("Saudi German Hospital Alexandria")
        sub.setObjectName("brandSub")
        sub.setWordWrap(True)
        names.addWidget(brand)
        names.addWidget(sub)
        brand_row.addWidget(tile)
        brand_row.addWidget(self.brand_text, 1)
        self.brand_row = brand_row
        sl.addLayout(brand_row)

        icon_for = {"dashboard": "dashboard", "requests": "requests", "arrangement": "calendar",
                    "completed": "check", "notdone": "cancel", "patients": "people", "reports": "report", "tools": "gear"}
        top_buttons: list[NavButton] = []
        bottom_buttons: list[NavButton] = []
        self.stack = ScreenStack()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.nav: dict[str, NavButton] = {}
        for i, (key, label, screen) in enumerate(self.screens):
            btn = NavButton(label, icon_for.get(key, "dashboard"))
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

        card_ = QFrame()
        card_.setObjectName("userCard")
        cr = QHBoxLayout(card_)
        cr.setContentsMargins(10, 8, 10, 8)
        avatar = QLabel("LA")
        avatar.setObjectName("avatar")
        avatar.setFixedSize(30, 30)
        avatar.setAlignment(Qt.AlignCenter)
        self.who_text = QWidget()
        who = QVBoxLayout(self.who_text)
        who.setContentsMargins(0, 0, 0, 0)
        who.setSpacing(0)
        who_name = QLabel("Local administrator")
        who_name.setObjectName("userName")
        who_role = QLabel("Admin")
        who_role.setObjectName("userRole")
        who.addWidget(who_name)
        who.addWidget(who_role)
        cr.addWidget(avatar)
        cr.addWidget(self.who_text, 1)
        self.user_card_layout = cr
        sl.addWidget(card_)
        self.side = side

        # top bar: page title on one side, search and language on the other
        topbar = QWidget()
        topbar.setObjectName("topbar")
        topbar.setFixedHeight(52)
        tb = QHBoxLayout(topbar)
        tb.setContentsMargins(20, 0, 16, 0)
        self.menu_btn = QPushButton()
        self.menu_btn.setObjectName("topbtn")
        self.menu_btn.setIcon(icons.icon("menu", 20, "#52606D"))
        self.menu_btn.setToolTip("Collapse or expand the side panel (Ctrl+B)")
        self.menu_btn.setCursor(Qt.PointingHandCursor)
        self.menu_btn.setFixedWidth(40)
        self.menu_btn.clicked.connect(self.toggle_sidebar)
        tb.addWidget(self.menu_btn)
        # Back: to the screen you came from (after a Dashboard card, a search result, a link), or out of a details page
        self.back_btn = QPushButton()
        self.back_btn.setObjectName("topbtn")
        self.back_btn.setToolTip("Back (Alt+Left)")
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.setFixedWidth(40)
        self.back_btn.clicked.connect(self.go_back)
        self.back_btn.hide()
        self._screen_history: list[int] = []
        tb.addWidget(self.back_btn)
        self.page_title = QLabel("Home Care Portal")
        self.page_title.setObjectName("pageTitle")
        self.search_btn = QPushButton("Search   Ctrl+K")
        self.search_btn.setObjectName("topbtn")
        self.search_btn.setIcon(icons.icon("search", 18, "#52606D"))
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.clicked.connect(self.open_palette)
        self.lang_btn = QPushButton("العربية")
        self.lang_btn.setObjectName("topbtn")
        self.lang_btn.setIcon(icons.icon("globe", 18, "#52606D"))
        self.lang_btn.setCursor(Qt.PointingHandCursor)
        self.lang_btn.clicked.connect(self.toggle_language)
        self.bell_btn = QPushButton("")
        self.bell_btn.setObjectName("topbtn")
        self.bell_btn.setIcon(icons.icon("bell", 18, "#52606D"))
        self.bell_btn.setCursor(Qt.PointingHandCursor)
        self.bell_btn.setToolTip("Notifications: overdue visits, packages near their target, backups")
        self.bell_btn.clicked.connect(self.show_alerts)
        self._alerts: list = []
        tb.addWidget(self.page_title, 1)
        tb.addWidget(self.bell_btn)
        tb.addWidget(self.search_btn)
        tb.addWidget(self.lang_btn)

        content = QWidget()
        content.setObjectName("content")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(topbar)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.stack, 1)
        self.details = DetailPanel()     # patient / clinician / service / receipt / request details (click any of them)
        self.details.covers = self.stack  # opens full screen over the page; Close / Esc returns to it
        self.details.title_label = self.page_title  # shows "Patient — name" while a details page is open
        self.details.restore_title = lambda: self.page_title.setText(
            self.screens[self.stack.currentIndex()][1].replace("&&", "&"))
        self.details.on_visibility = self._update_back
        body.addWidget(self.details, 1)
        cl.addLayout(body, 1)
        from .undo import UndoBar                     # "Visit … deleted  [Undo]" after delete / merge / combine
        self.undo_bar = UndoBar()
        self.undo_bar.message = lambda msg: self.statusBar().showMessage(msg, 8000)
        ubox = QHBoxLayout()
        ubox.setContentsMargins(20, 0, 20, 8)
        ubox.addWidget(self.undo_bar)
        cl.addLayout(ubox)
        BUS.undo_offered.connect(self.undo_bar.show_offer)
        BUS.entity_requested.connect(self.details.request)
        BUS.data_changed.connect(self._after_data_changed)
        # privacy cover after inactivity
        self.cover = PrivacyCover(self.centralWidget())  # type: ignore[arg-type]  # set just above
        self._last_activity = time.monotonic()
        self._idle_timer = QTimer(self)
        self._idle_timer.timeout.connect(self.check_idle)
        self._idle_timer.start(10_000)
        self._backup_timer = QTimer(self)            # daily backup while the app stays open
        self._backup_timer.timeout.connect(self._auto_backup)
        self._backup_timer.start(60 * 60 * 1000)
        self._phone_timer = QTimer(self)             # clinician phone app: sync every 5 minutes when set up
        self._phone_timer.timeout.connect(self._auto_sync_phones)
        self._phone_timer.start(5 * 60 * 1000)
        self._activity = _ActivityFilter(self)
        QApplication.instance().installEventFilter(self._activity)
        esc = QAction(self)
        esc.setShortcut(QKeySequence("Esc"))
        esc.triggered.connect(lambda: self.details.close_panel() if self.details.isVisible() else None)
        self.addAction(esc)

        # the panel floats over a spacer: hovering a collapsed panel opens it over the page without moving anything
        self.side_holder = QWidget()
        self.side_holder.setFixedWidth(240)
        outer.addWidget(self.side_holder)
        outer.addWidget(content, 1)
        side.setParent(self.centralWidget())
        side.show()
        self._hovering = False
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._maybe_close_hover)
        side.installEventFilter(self)
        self.side_holder.installEventFilter(self)
        self.centralWidget().installEventFilter(self)
        self.statusBar().showMessage("Ready")

        for i in range(len(self.screens)):
            act = QAction(self)
            act.setShortcut(QKeySequence(f"Ctrl+{i + 1}"))
            act.triggered.connect(lambda _=False, idx=i: self.show_screen(idx))
            self.addAction(act)
        side_act = QAction(self)
        side_act.setShortcut(QKeySequence("Ctrl+B"))
        side_act.triggered.connect(self.toggle_sidebar)
        self.addAction(side_act)
        find = QAction(self)
        find.setShortcut(QKeySequence("Ctrl+K"))
        find.triggered.connect(self.open_palette)
        self.addAction(find)
        refresh = QAction(self)
        refresh.setShortcut(QKeySequence("F5"))
        refresh.triggered.connect(self.refresh_all)
        self.addAction(refresh)
        new_req = QAction(self)                      # Ctrl+N: log a new request (patient box ready to type)
        new_req.setShortcut(QKeySequence("Ctrl+N"))
        new_req.triggered.connect(self.new_request)
        self.addAction(new_req)
        back = QAction(self)                         # Alt+Left: back to the previous screen (or out of a details page)
        back.setShortcut(QKeySequence("Alt+Left"))
        back.triggered.connect(self.go_back)
        self.addAction(back)
        edit = QAction(self)                         # Ctrl+E: edit the selected row of the current screen
        edit.setShortcut(QKeySequence("Ctrl+E"))
        edit.triggered.connect(self.edit_current)
        self.addAction(edit)
        for i, (key, label, _s) in enumerate(self.screens):  # every menu item names its shortcut
            self.nav[key].setToolTip(f"{label.replace('&&', '&')}  (Ctrl+{i + 1})")

        self.sidebar_collapsed = False
        self.restore_state()
        self.show_screen(0)
        self.refresh_badges()
        self._badge_timer = QTimer(self)  # sidebar counts follow changes made elsewhere (e.g. another window)
        self._badge_timer.setInterval(60_000)
        self._badge_timer.timeout.connect(self.refresh_badges)
        self._badge_timer.start()
        if i18n.is_rtl():
            self._apply_direction()
            i18n.apply(self)
        self._history_on = True               # screens chosen from here on can be returned to with Back

    # ---- navigation -----------------------------------------------------------------------
    def show_screen(self, index: int, remember: bool = True) -> None:
        index = max(0, min(index, len(self.screens) - 1))
        if self.details.isVisible():         # a full-screen details page closes when another screen is chosen
            self.details.close_panel()
        current = self.stack.currentIndex()
        if remember and current != index and getattr(self, "_history_on", False):
            self._screen_history = (self._screen_history + [current])[-20:]
        self.stack.setCurrentIndex(index)
        self.nav[self.screens[index][0]].setChecked(True)
        self.page_title.setText(self.screens[index][1].replace('&&', '&'))
        self.screens[index][2].refresh()
        i18n.apply(self)
        self._update_back()

    def go_back(self) -> None:
        """Out of a details page (one step at a time), otherwise to the previous screen."""
        if self.details.isVisible():
            if self.details._history:
                self.details.back()
            else:
                self.details.close_panel()
            self._update_back()
            return
        if self._screen_history:
            self.show_screen(self._screen_history.pop(), remember=False)

    def _update_back(self) -> None:
        btn = getattr(self, "back_btn", None)
        if btn is None:
            return
        btn.setIcon(icons.icon("forward" if i18n.is_rtl() else "back", 20, "#52606D"))
        btn.setVisible(bool(self._screen_history) or self.details.isVisible())

    # ---- side panel: minimise / maximise ----------------------------------------------------
    EXPANDED_WIDTH, COLLAPSED_WIDTH = 240, 68

    def _place_side(self) -> None:
        h, w = self.side_holder, self.side.width()
        x = h.x() if not self.isRightToLeft() else h.x() + h.width() - w
        self.side.setGeometry(x, h.y(), w, h.height())
        self.side.raise_()
        if getattr(self, "cover", None) is not None and self.cover.isVisible():
            self.cover.raise_()     # the privacy cover always stays on top of the side panel

    def _resize_side(self, w: int) -> None:
        self.side.setFixedWidth(w)
        self.side_holder.setFixedWidth(w)
        self._place_side()

    def _after_data_changed(self) -> None:
        self.refresh_all()
        self.details.reload()

    # ---- privacy: cover after inactivity, capture block --------------------------------------
    def apply_privacy_prefs(self) -> None:
        privacy.apply_capture_block(self, bool(privacy.prefs()["block_capture"]))

    def check_idle(self, now: float | None = None) -> None:
        minutes = int(privacy.prefs()["cover_minutes"] or 0)
        if minutes <= 0 or self.cover.isVisible():
            return
        if (now if now is not None else time.monotonic()) - self._last_activity >= minutes * 60:
            self.show_privacy_cover()

    def show_privacy_cover(self) -> None:
        self.details.hide()
        self.cover.lock()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.apply_privacy_prefs()

    def eventFilter(self, obj, ev):  # noqa: N802
        from PySide6.QtCore import QEvent
        t = ev.type()
        if obj is self.side:
            if t == QEvent.Enter and self.sidebar_collapsed:
                self._hover_timer.stop()
                self._hover_open(True)
            elif t == QEvent.Leave and self._hovering:
                self._hover_timer.start(250)
        elif obj in (self.side_holder, self.centralWidget()) and t in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.LayoutRequest):
            self._place_side()
            if obj is self.centralWidget() and self.cover.isVisible():
                self.cover.setGeometry(self.centralWidget().rect())
        return super().eventFilter(obj, ev)

    def _maybe_close_hover(self) -> None:
        if self._hovering and not self.side.underMouse():
            self._hover_open(False)

    def _hover_open(self, opening: bool) -> None:
        """Temporarily widen a collapsed panel over the page while the pointer is on it."""
        from PySide6.QtCore import QVariantAnimation
        if opening == self._hovering or not self.sidebar_collapsed:
            return
        self._hovering = opening
        if opening:
            self._style_sidebar(False)
        anim = getattr(self, "_side_anim", None)
        if anim is not None:
            anim.stop()
        anim = QVariantAnimation(self)
        anim.setDuration(150)
        anim.setStartValue(self.side.width())
        anim.setEndValue(self.EXPANDED_WIDTH if opening else self.COLLAPSED_WIDTH)
        anim.valueChanged.connect(lambda v: (self.side.setFixedWidth(int(v)), self._place_side()))
        if not opening:
            anim.finished.connect(lambda: self._style_sidebar(True) if not self._hovering else None)
            self._style_sidebar(True)
        self._side_anim = anim
        anim.start()

    def set_sidebar_collapsed(self, collapsed: bool, animate: bool = True) -> None:
        from PySide6.QtCore import QVariantAnimation
        self.sidebar_collapsed = collapsed
        self._hovering = False
        start = self.side.width()
        end = self.COLLAPSED_WIDTH if collapsed else self.EXPANDED_WIDTH
        # texts go away before the panel narrows and come back after it widens, so nothing is ever squeezed
        if collapsed:
            self._style_sidebar(True)
        anim = getattr(self, "_side_anim", None)
        if anim is not None:
            anim.stop()
        if not animate or start == end:
            self._resize_side(end)
            self._style_sidebar(collapsed)
            return
        anim = QVariantAnimation(self)
        anim.setDuration(180)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.valueChanged.connect(lambda v: self._resize_side(int(v)))
        anim.finished.connect(lambda: self._style_sidebar(collapsed))
        self._side_anim = anim
        anim.start()

    def _style_sidebar(self, collapsed: bool) -> None:
        self.brand_text.setVisible(not collapsed)
        self.who_text.setVisible(not collapsed)
        self.brand_row.setContentsMargins(13 if collapsed else 14, 0, 13 if collapsed else 14, 16)
        for b in self.nav.values():
            b.set_collapsed(collapsed)
        self.refresh_badges()
        self.menu_btn.setToolTip(i18n.tr("Expand the side panel (Ctrl+B)" if collapsed else "Collapse the side panel (Ctrl+B)"))

    def toggle_sidebar(self) -> None:
        self._auto_collapsed = False          # the user decided: stop managing it automatically
        self.set_sidebar_collapsed(not self.sidebar_collapsed)
        self.save_state()

    NARROW_WIDTH, WIDE_WIDTH = 1100, 1250

    def resizeEvent(self, event) -> None:  # noqa: N802
        """Small windows (or a 150 % scaled 1080p screen) get the icon rail automatically; it opens again when wide."""
        super().resizeEvent(event)
        if not hasattr(self, "side_holder"):
            return
        w = event.size().width()
        if w < self.NARROW_WIDTH and not self.sidebar_collapsed:
            self._auto_collapsed = True
            self.set_sidebar_collapsed(True, animate=False)
        elif w >= self.WIDE_WIDTH and self.sidebar_collapsed and getattr(self, "_auto_collapsed", False):
            self._auto_collapsed = False
            self.set_sidebar_collapsed(False, animate=False)

    # ---- language -------------------------------------------------------------------------
    def _apply_direction(self) -> None:
        rtl = i18n.is_rtl()
        app = QApplication.instance()
        app.setLayoutDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
        sheet = theme.qss(rtl)
        if app.styleSheet() != sheet:  # skip the expensive re-polish when nothing changed
            app.setStyleSheet(sheet)
        # Arabic month/day names in date pickers, but Western digits like the rest of the app.
        QLocale.setDefault(QLocale("ar_AE") if rtl else QLocale("en_US"))
        self.lang_btn.setText("English" if rtl else "العربية")

    def set_language(self, lang: str, persist: bool = True) -> None:
        i18n.set_language(lang)
        self._apply_direction()
        if persist and self.prefs_path:
            i18n.save_pref(self.prefs_path, i18n.LANG)
        self.refresh_all()
        self.details.reload()
        self._update_back()                  # the arrow points the other way in Arabic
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
                target = "notdone" if status == "not_done" else "completed"
                self._screen_obj(target).show_search(rid)
                self.show_screen(self._screen_index(target))
        elif hit.kind == "staff":
            # the clinician's page: their details (visits, patients, open requests) beside the Staff directory
            self._screen_obj("tools").show_staff(t["name"])
            self.show_screen(self._screen_index("tools"))
            self.details.show_entity("clinician", t["name"], {"staff_id": t["id"]})

    def _screen_index(self, key: str) -> int:
        return next(i for i, (k, _l, _s) in enumerate(self.screens) if k == key)

    def _screen_obj(self, key: str):
        return self.screens[self._screen_index(key)][2]

    def refresh_all(self) -> None:
        self._screen_obj("dashboard").invalidate_cache()     # something changed: no stale dashboard numbers
        self.screens[self.stack.currentIndex()][2].refresh()
        self.refresh_badges()
        i18n.apply(self)

    # ---- notifications -----------------------------------------------------------------------
    def refresh_alerts(self) -> None:
        from . import alerts
        try:
            self._alerts = alerts.collect()
        except Exception:          # the bell must never break the window
            self._alerts = []
        n = len(self._alerts)
        self.bell_btn.setText(str(n) if n else "")
        self.bell_btn.setStyleSheet("QPushButton#topbtn { color: #C0392B; font-weight: 700; }" if n else "")

    def show_alerts(self) -> None:
        from PySide6.QtWidgets import QMenu
        self.refresh_alerts()
        menu = QMenu(self)
        groups = [("overdue", "Overdue visits"), ("package", "Packages near their target"), ("backup", "Backups")]
        if not self._alerts:
            act = menu.addAction(i18n.tr("Nothing needs attention."))
            act.setEnabled(False)
        for kind, heading in groups:
            items = [a for a in self._alerts if a.kind == kind]
            if not items:
                continue
            head = menu.addAction(f"{i18n.tr(heading)}  ({len(items)})")
            head.setEnabled(False)
            for a in items[:8]:
                act = menu.addAction(f"   {i18n.tr(a.title)}  —  {i18n.tr(a.detail)}")
                act.triggered.connect(lambda _=False, a=a: self.open_alert(a))
            if len(items) > 8:
                more = menu.addAction("   " + i18n.tr(f"…and {len(items) - 8} more"))
                more.triggered.connect(lambda _=False, a=items[8]: self.open_alert(a))
            menu.addSeparator()
        self._alert_menu = menu
        menu.popup(self.bell_btn.mapToGlobal(self.bell_btn.rect().bottomLeft()))

    def open_alert(self, alert) -> None:
        if alert.kind == "overdue":
            self.open_screen("arrangement", alert.target["request"])
            self.details.show_entity("request", alert.target["request"], {})
        elif alert.kind == "package":
            self.open_screen("patients", alert.target["pin"])
            self.details.show_entity("patient", "", {"patient_pin": alert.target["pin"]})
        elif alert.kind == "phone":
            self.open_mobile()
        elif alert.kind == "backup":
            tools = self._screen_obj("tools")
            tools.tabs.setCurrentWidget(tools.backups)
            self.show_screen(self._screen_index("tools"))

    def open_mobile(self) -> None:
        tools = self._screen_obj("tools")
        tools.tabs.setCurrentWidget(tools.mobile)
        self.show_screen(self._screen_index("tools"))

    def _auto_sync_phones(self) -> None:
        """Every few minutes while the app is open: send visits to the phones and fetch their reports (background)."""
        from . import mobile_sync
        from .screens.mobile_tab import runner
        if not mobile_sync.configured():
            return

        def done(res, err) -> None:
            if not err and res and res.get("new_reports"):
                self.refresh_badges()
                self.statusBar().showMessage(f"{res['new_reports']} new phone report(s)", 8000)
        runner().start(done)

    def _auto_backup(self) -> None:
        """While the app stays open for days, keep a daily backup (the start-up backup only runs at launch)."""
        from . import alerts
        try:
            age = alerts.backup_age_hours()
            if age is None or age >= 24:
                import db_core
                db_core.backup_database(reason="auto_daily")
                self.refresh_alerts()
        except Exception:
            pass

    def new_request(self) -> None:
        self.show_screen(self._screen_index("requests"))
        scr = self._screen_obj("requests")
        scr.patient.setFocus()
        scr.patient.lineEdit().selectAll()

    def edit_current(self) -> None:
        """Edit the selected row of the screen on show (Arrangement, Completed Visits, Patients)."""
        scr = self.screens[self.stack.currentIndex()][2]
        for name in ("edit_selected", "_edit"):
            fn = getattr(scr, name, None)
            if callable(fn):
                fn()
                return

    def refresh_badges(self) -> None:
        self.refresh_alerts()
        c = data.counts()
        self.nav["requests"].set_badge(f"{c['new']} New" if c["new"] else "", "blue")
        self.nav["arrangement"].set_badge(str(c["arranging"]) if c["arranging"] else "", "orange")
        self.nav["patients"].set_badge(str(c["patients"]) if c["patients"] else "", "total")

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
        if geom.get("sidebar_collapsed"):
            self.set_sidebar_collapsed(True, animate=False)

    def save_state(self) -> None:
        if not self.state_path:
            return
        maximized = self.isMaximized()
        g = self.normalGeometry() if maximized else self.geometry()
        try:
            with open(self.state_path, "w", encoding="utf-8") as fh:
                json.dump({"width": g.width(), "height": g.height(), "x": g.x(), "y": g.y(),
                           "maximized": maximized, "sidebar_collapsed": bool(getattr(self, "sidebar_collapsed", False)) and not getattr(self, "_auto_collapsed", False)}, fh)
        except OSError:
            pass

    def closeEvent(self, event) -> None:  # noqa: N802
        self.save_state()
        super().closeEvent(event)
