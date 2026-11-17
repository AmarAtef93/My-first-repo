"""Lists UI texts that are still English while the app is in Arabic mode.

Run with HOMECARE_DATA_DIR pointing at a COPY of real data so dynamic texts appear:
    python scripts/i18n_audit.py
"""

from __future__ import annotations

import os
import re
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ENGLISH = re.compile(r"[A-Za-z]{3,}")
ARABIC = re.compile(r"[؀-ۿ]")
ALLOWED = {"English"}  # the language button shows the other language's name on purpose


def collect(window) -> set[str]:
    """All user-visible UI chrome texts under the window (not table cell data)."""
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QLineEdit, QTabBar, QTableWidget, QWidget

    texts: set[str] = set()
    for w in [window] + list(window.findChildren(QWidget)):
        if isinstance(w, QLabel) and w.text() and not w.property("is_data"):
            texts.add(w.text())
        elif isinstance(w, QAbstractButton) and w.text():
            texts.add(w.text())
        if isinstance(w, QLineEdit) and w.placeholderText():
            texts.add(w.placeholderText())
        if isinstance(w, QTabBar):
            texts.update(w.tabText(i) for i in range(w.count()))
        if isinstance(w, QTableWidget):
            for c in range(w.columnCount()):
                it = w.horizontalHeaderItem(c)
                if it is not None:
                    texts.add(it.text())
        if isinstance(w, QComboBox) and w.count() <= 30 and not w.property("is_data"):  # staff lists are data
            texts.update(w.itemText(i) for i in range(w.count()))
    return texts


def untranslated(texts: set[str]) -> list[str]:
    out = []
    for t in sorted(texts):
        if ":\\" in t:  # file system paths are data
            continue
        for line in t.split("\n"):
            if ENGLISH.search(line) and not ARABIC.search(line) and line.strip() not in ALLOWED:
                out.append(line.strip())
    return sorted(set(out))


def walk_everything(win, app) -> set[str]:
    """Visit every screen and every tab so all texts are created, collecting what is shown."""
    from PySide6.QtWidgets import QTabWidget

    seen: set[str] = set()
    for i in range(len(win.screens)):
        win.show_screen(i)
        app.processEvents()
        seen |= collect(win)
        for tabs in win.screens[i][2].findChildren(QTabWidget):
            for t in range(tabs.count()):
                tabs.setCurrentIndex(t)
                win.refresh_all()
                app.processEvents()
                seen |= collect(win)
    # every SOP pathway (only one is on screen at a time) and a sample route
    tools = next(sc for k, _l, sc in win.screens if k == "tools")
    for key, _name, _svc in __import__("native_ui.sop", fromlist=["x"]).PATHWAYS:
        tools.sop.select(key)
        win.refresh_all()
        seen |= collect(win)
    tools.route.add_stop(tools.route.districts[0])
    win.refresh_all()
    seen |= collect(win)
    tools.route.clear_stops()
    return seen


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from PySide6.QtWidgets import QApplication

    import security_auth
    from native_ui import i18n, theme
    from native_ui.main_window import MainWindow

    security_auth.CURRENT_ACTOR.set("local-admin")
    security_auth.CURRENT_ROLE.set("Admin")
    app = QApplication([])
    app.setStyleSheet(theme.QSS)
    win = MainWindow()
    win.show()
    win.set_language("ar", persist=False)
    seen = walk_everything(win, app)
    # Dialogs are built on demand: create each one and collect its texts too.
    import db
    from native_ui.dialogs import EditRequestDialog, PatientDialog
    from PySide6.QtWidgets import QDialog
    dialogs: list[QDialog] = [PatientDialog(win), PatientDialog(win, {"pin": "1", "name": "A", "target_sessions": 1})]
    reqs = db.list_requests(status="arranging", limit=1)
    if reqs:
        dialogs.append(EditRequestDialog(win, reqs[0]))
    from native_ui.palette import Palette
    pal = Palette(win, [(k, l) for k, l, _s in win.screens])
    dialogs.append(pal)
    for query in ("a", "REQ", "zzzzzz"):  # results, mixed kinds, and the empty state
        pal.box.setText(query)
        seen |= collect(pal)
    from native_ui.screens.patients import MergeDialog
    sample = [{"pin": "A1", "name": "Sample One", "name_ar": "", "phone": "", "visits_count": 2, "requests_count": 1, "is_temp_pin": False},
              {"pin": "WA-2", "name": "Sample One", "name_ar": "", "phone": "", "visits_count": 0, "requests_count": 3, "is_temp_pin": True}]
    dialogs.append(MergeDialog(win, sample))
    for d in dialogs:
        seen |= collect(d)
    bad = untranslated(seen)
    print(f"{len(seen)} distinct texts seen, {len(bad)} untranslated")
    for t in bad:
        print("  ", repr(t))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
