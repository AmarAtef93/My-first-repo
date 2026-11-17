"""Renders native screens to PNG files using Qt's own widget grab (offscreen).

Captures only the application's widgets, never the desktop. Usage:
    python scripts/screenshot_native.py <out_dir> [screen_key ...]
Run with HOMECARE_DATA_DIR pointing at a COPY of the data you want to show.
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def main() -> int:
    out_dir = sys.argv[1]
    wanted = sys.argv[2:]
    os.makedirs(out_dir, exist_ok=True)
    from PySide6.QtWidgets import QApplication

    import security_auth
    from native_ui import theme
    from native_ui.main_window import MainWindow

    security_auth.CURRENT_ACTOR.set("local-admin")
    security_auth.CURRENT_ROLE.set("Admin")
    app = QApplication([])
    app.setStyleSheet(theme.QSS)
    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    if os.environ.get("SGH_UI_LANG") == "ar":
        win.set_language("ar", persist=False)
    for i, (key, _label, _screen) in enumerate(win.screens):
        if wanted and key not in wanted:
            continue
        win.show_screen(i)
        app.processEvents()
        path = os.path.join(out_dir, f"{key}.png")
        win.grab().save(path)
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
