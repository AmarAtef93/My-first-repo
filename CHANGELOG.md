# Changelog

## [2.0.0] — 2026-11-16

### Native Desktop Shell (Step 2)
- Updated `app_paths.py` so packaged builds store user data in `%APPDATA%\SaudiGermanHospital\HomeCarePortal\data` (never beside the executable).
- Enhanced `app_launcher.py` with Windows `AppUserModelID`, native window icon loading, startup splash screen, startup self-check (writable data dir, SQLite `PRAGMA quick_check`, schema migrations, daily startup backup) with an actionable error screen, remembered `window_state.json`, Edge WebView2 browser-chrome lockdown (disabled context menu, devtools, zoom, status bar, drag-to-navigate), and graceful shutdown.
- Added Inno Setup installer script (`installer/HomeCarePortal.iss`) and build script (`installer/build_installer.ps1`) for Program Files installation and Start Menu / Desktop shortcuts.

### UI Simplification & Design System (Step 3)
- Created `static/css/design_system.css` with design tokens, light theme default + optional dark mode (`toggleAppTheme()`), 14px minimum base typography, sticky table headers, and `user-select: none` on UI chrome.
- Replaced the horizontal tab bar in `static/index.html` with a left sidebar (`Dashboard`, `Requests`, `Schedule`, `Completed Visits`, `Patients`, `Reports`, plus `Settings & Tools` at the footer) using outline SVG icons without decorative emojis.
- Kept Clinical SOP (`mode-view-sop`) and simplified Alexandria Route Map (`mode-view-map`, removing the 6-basemap switcher) accessible under `Settings & Tools`.
- Removed `mode-view-welcome`, `mode-view-multi_agent`, `chatSidebar`, `aiGeneratorModal`, and `versionModal`.

### Code Structure & Database Migration (Step 4)
- Added ES modules `static/js/core/api_client.js`, `static/js/core/state_store.js`, and `static/js/modules/portal_shell.js`.
- Removed duplicate root JSON copies (`sgh_staff_master.json`, `validated_hc_seed.json`, `sample_process.json`); canonical copies live in `data/`.
- Added reversible migration `physio_to_clinical_v1` in `db_core.py` renaming `physio_visits`, `physio_patients`, `physio_doctors`, and `physio_settings` to `clinical_visits`, `clinical_patients`, `clinical_staff`, and `clinical_settings`.

### Security & Quality (Step 5)
- Added `security_auth.py` with PBKDF2-HMAC-SHA256 password hashing, 5-attempt account lockout, 4 roles (`Admin`, `Coordinator`, `Clinician`, `Read-only`), per-session token (`X-SGH-Session-Token`), and HTTP mutation audit logging (`security_audit_log`).
- Added `SecurityAndSessionMiddleware` and restricted localhost CORS in `web_app.py` with `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and `Content-Security-Policy` headers.
- Added `scripts/build_demo_db.py` for anonymized distributable databases and `tests/test_portal_suite.py` automated test suite.
