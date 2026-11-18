# -*- coding: utf-8 -*-
"""Home Care Portal — native desktop application (Qt). No web server, no browser engine, no HTML.

Entry point for the stand-alone exe. Reuses the launcher's single-instance mutex,
startup self-check, daily backup and window-state helpers.
"""

from __future__ import annotations

import os
import sys
import traceback

import app_launcher as launcher  # shared helpers only; its web window code is not used here
from app_paths import BUNDLE_DIR, DATA_DIR, WINDOW_STATE_PATH


def _show_fatal(title: str, text: str) -> None:
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    QMessageBox.critical(None, title, text)
    del app


def main() -> int:
    smoke = "--smoke-test" in sys.argv
    if not smoke:
        can_run, _mutex = launcher.acquire_single_instance_or_focus()
        if not can_run:
            return 0
    launcher.set_windows_taskbar_identity()
    launcher.log("Starting Home Care Portal (native)...")

    ok, errors = launcher.run_startup_self_check()
    if not ok:
        launcher.log(f"Startup self-check failed: {errors}")
        _show_fatal("Home Care Portal cannot start",
                    "The startup check failed:\n\n" + "\n".join(f"• {e}" for e in errors))
        return 1

    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    import security_auth
    # Sign-in is switched off during development (see security_auth.LOGIN_REQUIRED); every
    # action is attributed to the local administrator in the audit trail.
    security_auth.CURRENT_ACTOR.set(security_auth.LOCAL_SESSION["username"])
    security_auth.CURRENT_ROLE.set(security_auth.LOCAL_SESSION["role"])  # the local administrator

    from native_ui import i18n, privacy, theme
    from native_ui.main_window import APP_TITLE, MainWindow

    # data protection: only this Windows user (plus SYSTEM / Administrators) may open the data folder
    if privacy.prefs()["harden_folder"]:
        ok, msg = privacy.harden_data_folder()
        launcher.log(f"Data folder permissions: {msg}")

    prefs_path = os.path.join(DATA_DIR, "ui_prefs.json")
    i18n.set_language(i18n.load_pref(prefs_path))

    app = QApplication(sys.argv)
    app.setApplicationName("Home Care Portal")
    app.setOrganizationName("Saudi German Hospital")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(theme.qss(i18n.is_rtl()))

    icon = os.path.join(BUNDLE_DIR, "app_icon.ico")
    win = MainWindow(state_path=WINDOW_STATE_PATH, icon_path=icon, prefs_path=prefs_path)
    win.setWindowTitle(APP_TITLE)
    win.show()
    launcher.log("Native window shown.")

    if smoke:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, app.quit)
    code = app.exec()
    launcher.log("Home Care Portal (native) closed.")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        launcher.log(f"Fatal error:\n{traceback.format_exc()}")
        try:
            _show_fatal("Home Care Portal", "An unexpected error occurred. Details were written to the log file.")
        except Exception:
            pass
        sys.exit(1)
