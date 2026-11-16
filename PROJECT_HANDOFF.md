# SGH Home Care Clinical Portal — Project Handoff & Architecture Guide

**Project Location:** `C:\SGH_HomeCare_Portal`  
**Organization:** Saudi German Hospital – Alexandria (Home Care Department)  
**Last Updated:** 2026-11-15  
**Verification Status:** 55 / 55 Automated Tests Passed (100.0%)

---

## 1. Project Overview & Workflow Architecture

This application is a local, offline-capable multidisciplinary clinical services management portal supporting **6 Core Services**:
1. **Physical Therapy & Rehab (`physio`)**
2. **Home Nursing Services (`nursing`)**
3. **Home Physician Visits (`doctor`)**
4. **Home Lab & Diagnostics (`lab`)**
5. **Home Radiology & Imaging (`radiology`)**
6. **Emergency Transfer & Triage (`emergency`)**

### Core 4-Stage Request Lifecycle
1. **`📥 Requests Received` (Landing Tab)**:
   - Service intake form with Patient selector (18 registered patients + instant add modal), Channel, Priority, and Service Type selector.
   - Interactive **Service Pre-List & Tariff Calculator** (162 validated SGH services, quick bundles, custom quantities, and discount reason calculation).
   - Option to submit directly to **Ongoing Arrangement** or mark immediately as **Not Done** with a categorized reason.
2. **`🗓️ Ongoing Arrangement` (Tab 2)**:
   - Assign attending clinical staff (from 1,062 SGH staff master records), schedule visit date, enter receipt #, and choose payment method.
   - **Pagination (`25 | 50 | 100 | All`)** and **Quick Filter Preset Pills** (`All`, `Unassigned Staff`, `Missing Receipt`, `Ready for Done`, `Legacy Rows`, `New Intake`).
   - **Multi-Select Batch Actions Toolbar**: Bulk assign clinician, bulk set date, bulk payment method, 1-click **`📜 Verify Offline`** (`OFFLINE-VERIFIED` + `Cash`), and bulk atomic delete.
   - **Validation Guard**: Staff assignment, scheduled date, and receipt # are mandatory to mark `Done`. Duplicate receipt numbers display a non-blocking `⚠️ Duplicate` badge.
3. **`🩺 Service Sheets` (Tab 3 — Completed Visits Register)**:
   - Displays all **`done` requests** organized by medical specialty tabs (`All Done Visits`, `Physical Therapy`, `Home Nursing`, `Physician Visits`, `Home Lab`, `Radiology`, `Emergency`).
   - Includes search, sorting (`Latest`, `Oldest`, `Highest Total`), pagination, Excel export (`/api/visits/export`), and 1-click confirmation for ready legacy visits.
4. **`❌ Not Done Sheet` (Tab 4)**:
   - Permanent audit log of cancelled, refused, or unstaffed requests with categorized Not-Done reasons and 1-click **Reopen to Arrangement**.

### Additional Productivity Features
- **Global Command Palette (`Ctrl+K` / `Cmd+K`)**: Instant search across all Patients, Staff, Catalog Services, Requests, and Receipts.
- **Universal Slide-Over Detail Drawer**: Clicking any chip (Patient PIN, Request ID, Visit ID, Staff ID, Service Code, Receipt #) opens `/api/entity/{type}/{id}` with full cross-linked clinical & billing details.
- **Live Navigation Badges**: Real-time tab counters for `Requests Received`, `Ongoing Arrangement`, `Service Sheets (Done)`, and `Not Done`.
- **Analytics Dashboard, Missing & Duplicate Data Audit, Alexandria Routing Map (OSRM), and Clinical SOP Protocols**.

---

## 2. Key Files & Directory Structure

| Path | Description |
| :--- | :--- |
| `dist/HomeCarePortal.exe` | Compiled standalone Windows executable (36.3 MB) — double-click to launch |
| `web_app.py` | Starlette/Uvicorn ASGI backend server & REST API endpoints |
| `db.py` | SQLite database layer (`batch_update_requests`, `transition_request_status`, `resolve_entity_detail`, etc.) |
| `static/index.html` | Single-page application shell, navigation tabs, and mode containers |
| `static/js/request_workflow.js` | Frontend state, Intake, Ongoing Arrangement, Service Sheets, Not Done, Command Palette, & Detail Drawer |
| `static/css/professional.css` | Enterprise clinical UI styles, badges, pagination, batch toolbar, and modals |
| `data/alexandria_care.db` | Canonical SQLite database (323 clinical visits, 18 patients, 162 catalog services, 1,062 staff) |
| `HomeCarePortal_Source_Code.zip` | Clean source code distribution archive (0.81 MB) |
| `docs/` | Verification reports, data audit, and workflow plan |

---

## 3. Running & Developing from This Folder

* **Launch Desktop App:** Double-click `dist\HomeCarePortal.exe` or `Start Home Care Portal.cmd`.
* **Run Development Server:**
  ```powershell
  python web_app.py
  ```
  (Requires packages from `requirements.txt`: `starlette`, `uvicorn`, `pywebview`, `openpyxl`, etc.)
* **Continuing in Antigravity IDE:**
  Open `C:\SGH_HomeCare_Portal` as your active workspace (`File -> Open Folder -> C:\SGH_HomeCare_Portal`). Mention `@PROJECT_HANDOFF.md` in your first prompt so the agent immediately has full context.
