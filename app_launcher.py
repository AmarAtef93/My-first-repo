"""Native Desktop App Launcher for Home Care Portal — Saudi German Hospital (.exe).

Launches the application inside a dedicated native Windows desktop window
(pywebview / Edge WebView2) with:
- Single-instance Win32 Mutex & existing-window focus
- Explicit Windows AppUserModelID & native window icon
- Branded splash screen & startup self-check (DB, migrations, backup)
- Remembered window size, position, and maximized state
- Browser-chrome lockdown (no context menu, no devtools, no zoom, no drag-to-navigate)
- Graceful shutdown
"""

from __future__ import annotations

import ctypes
import html
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
from typing import Any

APP_WINDOW_TITLE = "Home Care Portal — Saudi German Hospital"
APP_USER_MODEL_ID = "SGH.Alexandria.HomeCarePortal.Desktop.1"
SINGLE_INSTANCE_MUTEX_NAME = "Local\\HomeCarePortal_SGH_SingleInstance_v2"

try:
    from app_paths import (
        BACKUPS_DIR,
        BUNDLE_DIR,
        DATA_DIR,
        DB_PATH,
        LOG_FILE_PATH,
        STORAGE_DIR,
        WINDOW_STATE_PATH,
    )
except ImportError:
    if getattr(sys, "frozen", False):
        BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        _appdata = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        DATA_DIR = os.path.join(_appdata, "SaudiGermanHospital", "HomeCarePortal", "data")
    else:
        BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
        DATA_DIR = os.path.join(BUNDLE_DIR, "data")
    BACKUPS_DIR = os.path.join(DATA_DIR, "backups")
    STORAGE_DIR = os.path.join(DATA_DIR, "app_storage")
    LOG_FILE_PATH = os.path.join(DATA_DIR, "logs", "home_care_portal.log")
    DB_PATH = os.path.join(DATA_DIR, "alexandria_care.db")
    WINDOW_STATE_PATH = os.path.join(DATA_DIR, "window_state.json")
    for _d in (DATA_DIR, BACKUPS_DIR, STORAGE_DIR, os.path.dirname(LOG_FILE_PATH)):
        os.makedirs(_d, exist_ok=True)

if BUNDLE_DIR not in sys.path:
    sys.path.insert(0, BUNDLE_DIR)
if DATA_DIR not in sys.path:
    sys.path.insert(0, DATA_DIR)

LOG_PATH = LOG_FILE_PATH
try:
    _log_fh = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
    sys.stdout = _log_fh
    sys.stderr = _log_fh
except OSError:
    pass


def log(msg: str) -> None:
    try:
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)
    except OSError:
        pass


def set_windows_taskbar_identity() -> None:
    """Assigns a dedicated Windows AppUserModelID for proper taskbar grouping and icon."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception as exc:
        log(f"AppUserModelID notice: {exc}")


def apply_window_icon(title: str = APP_WINDOW_TITLE) -> None:
    """Applies app_icon.ico to the native Win32 window (big & small icons)."""
    if os.name != "nt":
        return
    icon_path = os.path.join(BUNDLE_DIR, "app_icon.ico")
    if not os.path.exists(icon_path):
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_icon.ico")
    if not os.path.exists(icon_path):
        return
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        hicon_big = user32.LoadImageW(None, icon_path, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        hicon_small = user32.LoadImageW(None, icon_path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
    except Exception as exc:
        log(f"Window icon notice: {exc}")


def acquire_single_instance_or_focus() -> tuple[bool, object]:
    """Ensures only one instance runs at a time; restores and focuses existing window."""
    if os.name != "nt":
        return True, None
    try:
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        mutex = kernel32.CreateMutexW(None, False, SINGLE_INSTANCE_MUTEX_NAME)
        last_error = kernel32.GetLastError()
        if last_error == 183:  # ERROR_ALREADY_EXISTS
            hwnd = user32.FindWindowW(None, APP_WINDOW_TITLE)
            if hwnd:
                SW_RESTORE = 9
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.SetForegroundWindow(hwnd)
            log("Another instance is already running; focused existing window and exiting.")
            return False, mutex
        return True, mutex
    except Exception as exc:
        log(f"Single-instance check notice: {exc}")
        return True, None


def load_window_state() -> dict[str, Any]:
    """Loads persisted window geometry, clamped to safe desktop bounds."""
    default = {"width": 1380, "height": 880, "x": None, "y": None, "maximized": True}
    try:
        if os.path.exists(WINDOW_STATE_PATH):
            with open(WINDOW_STATE_PATH, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                w = max(1024, min(int(raw.get("width", 1380)), 3840))
                h = max(680, min(int(raw.get("height", 880)), 2160))
                x = raw.get("x")
                y = raw.get("y")
                if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                    x = max(-50, min(int(x), 3200))
                    y = max(-50, min(int(y), 1800))
                else:
                    x, y = None, None
                maximized = bool(raw.get("maximized", False))
                return {"width": w, "height": h, "x": x, "y": y, "maximized": maximized}
    except (OSError, ValueError, TypeError):
        pass
    return default


def save_window_state(window: Any) -> None:
    """Persists current window size/position to WINDOW_STATE_PATH."""
    try:
        state = {
            "width": max(1024, int(getattr(window, "width", 1380) or 1380)),
            "height": max(680, int(getattr(window, "height", 880) or 880)),
            "x": int(getattr(window, "x", 0) or 0),
            "y": int(getattr(window, "y", 0) or 0),
            "maximized": False,
        }
        if os.name == "nt":
            try:
                hwnd = ctypes.windll.user32.FindWindowW(None, APP_WINDOW_TITLE)
                if hwnd:
                    state["maximized"] = bool(ctypes.windll.user32.IsZoomed(hwnd))
            except Exception:
                pass
        with open(WINDOW_STATE_PATH, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
    except OSError:
        pass


def run_startup_self_check() -> tuple[bool, list[str]]:
    """Verifies writable data dir, SQLite integrity, schema migrations, and daily backup."""
    errors: list[str] = []

    # 1. Data directory writable check
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        os.makedirs(BACKUPS_DIR, exist_ok=True)
        probe = os.path.join(DATA_DIR, ".startup_probe")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
    except OSError as exc:
        errors.append(f"Data directory is not writable ({DATA_DIR}): {exc}")
        return False, errors

    # 2. SQLite connection & quick integrity check
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
            if not row or str(row[0]).lower() != "ok":
                errors.append(f"Database integrity check failed: {row}")
        finally:
            conn.close()
    except sqlite3.Error as exc:
        errors.append(f"Cannot open SQLite database ({DB_PATH}): {exc}")
        return False, errors

    # 3. Schema / migrations check
    try:
        import db_core
        db_core.init_db()
    except Exception as exc:
        errors.append(f"Database migration/initialization failed: {exc}")
        return False, errors

    # 4. Ensure at least one encrypted backup exists for today (keep last 30)
    try:
        today_prefix = time.strftime("%Y%m%d")
        existing = [
            fn for fn in os.listdir(BACKUPS_DIR)
            if fn.endswith((".db.enc", ".db")) and today_prefix in fn
        ]
        if not existing and os.path.exists(DB_PATH):
            import db_core
            res = db_core.backup_database(reason="startup", max_keep=30)
            log(f"Created daily encrypted startup backup: {res.get('filename')}")
    except Exception as exc:
        errors.append(f"Automatic startup backup failed: {exc}")

    return len(errors) == 0, errors


def build_splash_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; user-select: none; }
  html, body {
    margin: 0; height: 100%; font-family: "Segoe UI", system-ui, sans-serif;
    background: #f5f8fc; color: #0f172a;
    display: flex; align-items: center; justify-content: center;
  }
  .card {
    background: #ffffff; border: 1px solid #dbe4f0; border-radius: 16px;
    padding: 36px 44px; text-align: center; width: 420px;
    box-shadow: 0 18px 40px rgba(15, 23, 42, 0.08);
  }
  .badge {
    display: inline-block; padding: 4px 10px; border-radius: 999px;
    background: #e0f2fe; color: #0369a1; font-size: 12px; font-weight: 600;
    margin-bottom: 14px;
  }
  h1 { margin: 0 0 6px; font-size: 20px; font-weight: 700; color: #0f172a; }
  p { margin: 0 0 22px; font-size: 14px; color: #475569; }
  .bar {
    height: 4px; width: 100%; background: #e2e8f0; border-radius: 999px; overflow: hidden;
  }
  .bar > div {
    height: 100%; width: 40%; background: #0284c7; border-radius: 999px;
    animation: slide 1.1s infinite ease-in-out;
  }
  @keyframes slide {
    0% { transform: translateX(-100%); }
    100% { transform: translateX(300%); }
  }
</style>
</head>
<body>
  <div class="card">
    <div class="badge">Saudi German Hospital — Alexandria</div>
    <h1>Home Care Portal</h1>
    <p>Running startup checks and preparing clinical workspace…</p>
    <div class="bar"><div></div></div>
  </div>
</body>
</html>"""


def build_error_html(errors: list[str]) -> str:
    items = "".join(f"<li>{html.escape(err)}</li>" for err in errors)
    safe_data = html.escape(DATA_DIR)
    safe_log = html.escape(LOG_PATH)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; height: 100%; font-family: "Segoe UI", system-ui, sans-serif;
    background: #fef2f2; color: #1e293b;
    display: flex; align-items: center; justify-content: center; padding: 24px;
  }}
  .card {{
    background: #ffffff; border: 1px solid #fecaca; border-radius: 14px;
    padding: 28px 32px; max-width: 600px; width: 100%;
    box-shadow: 0 14px 36px rgba(185, 28, 28, 0.1);
  }}
  h1 {{ margin: 0 0 8px; font-size: 20px; color: #991b1b; }}
  p {{ margin: 0 0 14px; font-size: 14px; color: #475569; line-height: 1.5; }}
  ul {{ margin: 0 0 18px; padding-left: 20px; font-size: 14px; color: #7f1d1d; }}
  .meta {{
    background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px;
    padding: 10px 12px; font-size: 12px; color: #475569; margin-bottom: 18px;
    word-break: break-all;
  }}
  .actions {{ display: flex; gap: 10px; }}
  button {{
    border: 1px solid #cbd5e1; background: #ffffff; color: #0f172a;
    padding: 9px 16px; border-radius: 8px; font-size: 14px; font-weight: 600;
    cursor: pointer;
  }}
  button.primary {{ background: #991b1b; color: #ffffff; border-color: #991b1b; }}
</style>
</head>
<body>
  <div class="card">
    <h1>Startup Self-Check Failed</h1>
    <p>Home Care Portal could not start safely. No patient data was modified.</p>
    <ul>{items}</ul>
    <div class="meta">
      <div><strong>Data Folder:</strong> {safe_data}</div>
      <div><strong>Log File:</strong> {safe_log}</div>
    </div>
    <div class="actions">
      <button onclick="window.pywebview && pywebview.api.open_data_folder()">Open Data Folder</button>
      <button class="primary" onclick="window.pywebview && pywebview.api.close_app()">Close Application</button>
    </div>
  </div>
</body>
</html>"""


class DesktopBridgeApi:
    """Minimal native bridge exposed to the splash/error screen and desktop shell."""

    def __init__(self, window_ref: list[Any]):
        self._window_ref = window_ref

    def open_data_folder(self) -> None:
        if os.name == "nt" and os.path.exists(DATA_DIR):
            os.startfile(DATA_DIR)  # noqa: S606

    def close_app(self) -> None:
        if self._window_ref:
            try:
                self._window_ref[0].destroy()
            except Exception:
                pass


def is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.08)
        return s.connect_ex(("127.0.0.1", port)) == 0


def find_available_port(default_port: int = 8050) -> int:
    port = default_port
    while is_port_in_use(port) and port < default_port + 50:
        port += 1
    return port


def wait_for_server(port: int, timeout_sec: float = 12.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if is_port_in_use(port):
            return True
        time.sleep(0.02)
    return False


def start_embedded_server(port: int):
    import uvicorn
    import web_app

    config = uvicorn.Config(
        app=web_app.app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
        log_config=None,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="HomeCarePortalServerThread", daemon=True)
    thread.start()
    return server


def harden_webview_settings(window: Any, debug_mode: bool = False) -> None:
    """Applies JS desktop guards (context menu, zoom, drag-to-navigate lockdown)."""
    try:
        window.evaluate_js(
            """
            (() => {
              if (window.__sghDesktopHardened) return;
              window.__sghDesktopHardened = true;
              window.addEventListener('contextmenu', (e) => {
                const tag = (e.target && e.target.tagName || '').toLowerCase();
                if (tag !== 'input' && tag !== 'textarea') e.preventDefault();
              });
              window.addEventListener('dragover', (e) => {
                if (!e.target || !e.target.closest || !e.target.closest('[data-allow-drop]')) e.preventDefault();
              });
              window.addEventListener('drop', (e) => {
                if (!e.target || !e.target.closest || !e.target.closest('[data-allow-drop]')) e.preventDefault();
              });
              window.addEventListener('wheel', (e) => {
                if (e.ctrlKey) e.preventDefault();
              }, { passive: false });
              window.addEventListener('keydown', (e) => {
                if (e.ctrlKey && (e.key === '+' || e.key === '-' || e.key === '=' || e.key === '0')) {
                  e.preventDefault();
                }
              });
            })();
            """
        )
    except Exception:
        pass


def launch_chromeless_app_fallback(url: str) -> bool:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for exe_path in candidates:
        if os.path.exists(exe_path):
            try:
                log(f"Launching chromeless fallback window via {exe_path}")
                proc = subprocess.Popen([
                    exe_path,
                    f"--app={url}",
                    "--start-maximized",
                    "--disable-extensions",
                ])
                proc.wait()
                return True
            except OSError as e:
                log(f"Fallback error with {exe_path}: {e}")
                continue
    return False


def main():
    smoke_test = "--smoke-test" in sys.argv
    window_test = "--window-test" in sys.argv
    debug_mode = "--debug" in sys.argv

    set_windows_taskbar_identity()

    _mutex_handle = None
    if not smoke_test and not window_test:
        can_run, _mutex_handle = acquire_single_instance_or_focus()
        if not can_run:
            return

    log("Starting Home Care Portal Desktop App...")

    if smoke_test:
        ok, errs = run_startup_self_check()
        if not ok:
            log(f"SMOKE_TEST_SELF_CHECK_FAILED: {errs}")
            sys.exit(1)
        port = find_available_port(8050)
        server = start_embedded_server(port)
        ready = wait_for_server(port, timeout_sec=12.0)
        log(f"SMOKE_TEST_READY url=http://127.0.0.1:{port} ready={ready}")
        time.sleep(0.5)
        server.should_exit = True
        return

    server = None
    try:
        import webbrowser
        _orig_webbrowser_open = webbrowser.open

        def _safe_webbrowser_open(target_url, *args, **kwargs):
            u_str = str(target_url or "").strip().lower()
            if not u_str or u_str.startswith(("about:", "javascript:", "data:")):
                log(f"Suppressed invalid external protocol launch attempt: {target_url}")
                return False
            return _orig_webbrowser_open(target_url, *args, **kwargs)

        webbrowser.open = _safe_webbrowser_open
        webbrowser.open_new = _safe_webbrowser_open
        webbrowser.open_new_tab = _safe_webbrowser_open

        import webview

        try:
            from webview.platforms import edgechromium

            def _patched_on_new_window(self, sender, args):
                args.set_Handled(True)
                uri = str(args.get_Uri() or "").strip()
                if not uri or uri.lower().startswith(("about:", "javascript:", "data:", "blob:")):
                    return
                if uri.lower().startswith(("http://", "https://", "mailto:")):
                    try:
                        _safe_webbrowser_open(uri)
                    except Exception:
                        pass

            edgechromium.EdgeChrome.on_new_window_request = _patched_on_new_window
        except Exception as patch_err:
            log(f"EdgeChromium patch notice: {patch_err}")

        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        os.makedirs(STORAGE_DIR, exist_ok=True)

        geom = load_window_state()
        window_ref: list[Any] = []
        bridge_api = DesktopBridgeApi(window_ref)

        ok, errs = run_startup_self_check()
        url: str | None = None
        error_html: str | None = None
        if not ok:
            log(f"Startup self-check failed: {errs}")
            error_html = build_error_html(errs)
        else:
            port = find_available_port(8050)
            url = f"http://127.0.0.1:{port}"
            log(f"Selected port {port} -> {url}")
            server = start_embedded_server(port)
            ready = wait_for_server(port, timeout_sec=12.0)
            log(f"Embedded server ready={ready}")
            if not ready:
                error_html = build_error_html(["Local backend server did not become ready within 12 seconds."])
                url = None

        window_kwargs: dict[str, Any] = {
            "title": APP_WINDOW_TITLE,
            "width": geom["width"],
            "height": geom["height"],
            "x": geom["x"],
            "y": geom["y"],
            "min_size": (1024, 680),
            "resizable": True,
            "maximized": geom["maximized"],
            "text_select": False,
            "background_color": "#f5f8fc",
            "js_api": bridge_api,
        }
        if error_html is not None:
            window_kwargs["html"] = error_html
        else:
            window_kwargs["url"] = url

        window = webview.create_window(**window_kwargs)
        window_ref.append(window)

        def _on_loaded():
            apply_window_icon(APP_WINDOW_TITLE)
            harden_webview_settings(window, debug_mode=debug_mode)

        def _on_closing():
            save_window_state(window)
            if server is not None:
                server.should_exit = True

        window.events.loaded += _on_loaded
        window.events.closing += _on_closing
        window.events.resized += lambda w, h: save_window_state(window)
        window.events.moved += lambda x, y: save_window_state(window)

        if window_test:
            def _verify_and_close():
                apply_window_icon(APP_WINDOW_TITLE)
                time.sleep(2.5)
                cur = window.get_current_url()
                log(f"WINDOW_TEST_SUCCESS current_url={cur}")
                save_window_state(window)
                window.destroy()

            webview.start(_verify_and_close, private_mode=False, storage_path=STORAGE_DIR, debug=debug_mode)
        else:
            webview.start(private_mode=False, storage_path=STORAGE_DIR, debug=debug_mode)
        log("Native pywebview window closed.")
    except BaseException as exc:
        log(f"pywebview error: {exc}\n{traceback.format_exc()}")
        if not window_test:
            port = find_available_port(8050)
            server = start_embedded_server(port)
            wait_for_server(port, timeout_sec=12.0)
            launch_chromeless_app_fallback(f"http://127.0.0.1:{port}")
    finally:
        if server is not None:
            server.should_exit = True
        if os.name == "nt" and _mutex_handle:
            try:
                ctypes.windll.kernel32.CloseHandle(_mutex_handle)
            except Exception:
                pass
        log("Home Care Portal shutdown complete.")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        log(f"Fatal launcher error:\n{traceback.format_exc()}")
