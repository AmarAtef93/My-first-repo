# Saudi German Hospital Alexandria — Home Care Portal

Desktop and local-web clinical workflow portal for **Saudi German Hospital (SGH) Alexandria — Home Care Department**.

## Core Workflow
1. **Dashboard**: Operational KPIs, package adherence, and caseload summaries.
2. **Requests**: Service intake, tariff/discount calculator, and incoming request queue.
3. **Schedule (Arrangement)**: Clinician assignment, scheduling, receipt entry, and batch updates.
4. **Completed Visits (Service Sheets)**: Specialty-filtered completed visits register and Excel exports.
5. **Patients**: Patient directory, package targets, and printable/HTML financial statements.
6. **Reports**: Official `.xlsx` workbooks, UTF-8 CSV extracts, A4 print/PDF, and Not Done log.
7. **Settings & Tools**: Clinical SOP (6 Protocols), Data Audit & Clean, Excel Import, Simplified Alexandria Route Map, Staff Directory, and Database Backup & Restore.

## Architecture
- `app_launcher.py`: Native Windows desktop launcher (`pywebview` / Edge WebView2) with single-instance lock, splash screen, startup self-check, window state persistence, and browser lockdown.
- `app_paths.py`: Resolves `DATA_DIR` to `<repo>/data` in development and `%APPDATA%\SaudiGermanHospital\HomeCarePortal\data` when packaged.
- `web_app.py`: Starlette ASGI server bound to `127.0.0.1` with session-token auth, RBAC, security headers, and CSP.
- `security_auth.py`: Local PBKDF2-HMAC-SHA256 authentication, 5-attempt lockout, roles (`Admin`, `Coordinator`, `Clinician`, `Read-only`), and mutation audit log.
- `db_core.py`, `db_visits.py`, `db_requests.py`, `db_audit.py`, `db_policies.py`: Modular SQLite layer (`clinical_visits`, `clinical_patients`, `clinical_staff`, `clinical_settings`, `hc_requests`, `hc_request_items`).
- `static/`: Left-sidebar desktop UI (`index.html`, `css/design_system.css`, ES modules under `js/core/` and `js/modules/`).

## Running in Development
```powershell
C:\Antigravity\.venv\Scripts\python.exe app_launcher.py
# Or run tests:
C:\Antigravity\.venv\Scripts\python.exe -m unittest tests.test_portal_suite -v
```

## Building Executable & Windows Installer
```powershell
.\installer\build_installer.ps1
```
- PyInstaller outputs `dist\HomeCarePortal.exe`.
- Inno Setup (`installer\HomeCarePortal.iss`) compiles `dist\installer\HomeCarePortal_Setup_2.1.0.exe` (installs for the current user without administrator approval, into `%LOCALAPPDATA%\Programs`; run it as administrator or choose "all users" to install into `Program Files`; stores user data in `%APPDATA%\SaudiGermanHospital\HomeCarePortal\data`).
- To generate an anonymized demo database for distribution: `python scripts\build_demo_db.py`.
