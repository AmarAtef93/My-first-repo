# Test report and improvement plan

Date: 2026-11-17 · Branch `hardening/phase1` · Build: HomeCarePortal 2.1.0 (native Qt)

## 1. What was tested

| Area | How | Result |
|---|---|---|
| Automated tests | `tests.test_portal_suite` (backend / auth) + `tests.test_native_ui` (offscreen Qt) | **58 / 58 pass** (~40 s) |
| Screens, tabs, buttons | Script opened every screen and every tab in English **and** Arabic on a copy of the live data, rendered each, resized 1000×650 → 1920×1080 | 16 screen visits, 50 tab visits, 62 visible buttons, 40 drop-downs, 72 tables (3,946 rows): **0 errors**, 0 buttons without a handler |
| Icons | Rendered all 17 painted icons at 16/20/24 px | All render (none blank) |
| Keyboard | Ctrl+1…8 (screens), Ctrl+K (search), Ctrl+B (side panel), F5 (refresh), Esc (close details) | All registered |
| Arabic completeness | `scripts/i18n_audit.py` over every screen/tab/dialog | **0 untranslated** of 470 texts (1 found and fixed during this run: the "back up now" banner) |
| Static code | `compileall` + `pyflakes` | Compiles; 2 real bugs found and fixed, ~25 unused imports (cosmetic) |
| Live data | Read-only audit of a copy of `alexandria_care.db` | Integrity OK, 0 FK violations; findings in section 3 |
| Built exe | `--smoke-test` in English and Arabic against an empty data folder | exit 0 |

Screen load times (copy of live data, offscreen): all screens 0.1–0.6 s; Settings & Tools 0.9–1.2 s (many tabs refreshed on open).

## 2. Bugs found and fixed in this run
1. `db_policies.py` used `sqlite3` without importing it → the full-text-search fallback would raise `NameError` instead of falling back to LIKE.
2. `db_requests.py` used `DEFAULT_SGH_CODE_BY_SERVICE` without importing it → completing a request that has no service items would raise `NameError`.
3. The Backups banner ("Last backup … back up now") was missing in Arabic.

## 3. Data findings (live database, 342 visits / 76 patients / 399 requests)
| Finding | Count | Why it matters | Suggested action |
|---|---|---|---|
| Done visits with **no receipt number** | 88 | Cannot be reconciled with billing; payment method is "Cash" for all 342 visits | Decide the rule for blank receipts (open question since the start) |
| Receipt "Inpatient Bill" used by 2 patients (and 61 of the newest 93 visits) | 1 receipt | It is a label, not a unique receipt, so the uniqueness rule can't protect it | Treat "Inpatient Bill" as an allowed non-unique label or capture the real bill number |
| Requests assigned to a staff id missing from the staff directory | 27 | Clinician name can show blank in lists/details | Add the missing staff or re-map ids (`clinical_staff` vs `hc_staff_master`) |
| Done requests without a clinician | 2 | Done should require a clinician | Fix the 2 records; keep the guard |
| Visits whose doctor id is in neither staff table | 2 | Same | Same |
| Temporary `WA-` PINs | 56 of 76 patients | These patients cannot have visits completed until a real hospital PIN is added | Work-list "needs real PIN" (see 4.2) |
| Patients without phone / district / Arabic name | 8 / 7 / 2 | Phone is now mandatory for new patients | Filter + bulk-fix list |
| Same phone on two patients | 2 numbers | Possible duplicates or family members | Review in the Merge hub |
| Same patient + clinician + day + service on 2+ visits | 18 groups | Legitimate for multi-shift nursing, otherwise duplicates | Review once, then document |
| Staff with no Arabic name | 566 / 566 | Arabic UI shows English staff names | Add the Arabic column to the staff master |
| Unique-receipt rule is enforced in code only | – | Direct DB edits or a bug could bypass it | Add a partial unique index (patient + receipt) |
| Only 11 indexes, none on `clinical_visits.receipt_number` / `request_id` | – | Fine at 342 rows; receipts and details panel will slow down at tens of thousands | Add indexes on receipt_number, request_id, doctor_id |

## 4. Improvement recommendations (ordered by value)

### 4.1 Before real deployment (must)
1. **Turn sign-in back on** (`LOGIN_REQUIRED`) and create real accounts in Settings → Users; right now everyone is the local administrator.
2. **Encrypted/automatic backups on a schedule** (daily + before every import/merge already exist). Add "restore from backup" in the UI and a visible "last backup" warning on the Dashboard.
3. **Code-signing the exe/installer** (Windows SmartScreen warns on unsigned builds) and an auto-update or "check for update" step.
4. **Receipt/payment policy**: settle blank receipts, the "Inpatient Bill" label and payment method per visit (currently all Cash).

### 4.2 Workflow and data quality
1. A **Data Quality screen** listing the 88 blank receipts, 56 temporary PINs, 27 missing staff ids, phone duplicates, with "fix here" actions (the checks above exist as queries).
2. **Bulk actions** in Arrangement/Completed: multi-select → assign clinician, set receipt, set payment (partly there).
3. **Staff master**: import the Arabic names, add active/inactive, and a "service" filter on every clinician picker.
4. **Patient timeline** in the new details panel: merge visits, requests and events into one chronological list; add "Open in screen" and "New request for this patient" buttons.
5. **Details panel actions**: edit patient, copy receipt number, print patient statement straight from the panel.

### 4.3 UI / UX
1. Remember column widths, sort order and filters per screen between launches.
2. Show a **toast/undo** after destructive actions (delete, merge, not-done) instead of only dialogs.
3. Large tables: add "Export this view" (CSV/Excel) on every list, not only Completed/Not done.
4. Dashboard: let the user **pin their own KPI cards** and compare with the previous period (the chart already supports drill-down).
5. Accessibility: tab order and visible focus rings audit; high-contrast theme; font-size setting (hospital PCs are often 125–150 % scaled).
6. Narrow windows: with the details panel open, the main table loses width; allow dragging the panel width and collapse the panel to a rail like the side panel.
7. Notifications: an in-app bell for overdue requests, nearing-target packages and backups older than 2 days.

### 4.4 Code and architecture
1. `native_ui/screens/tools.py` (800+ lines) bundles 10 tabs; split into one module per tab, like `route_view.py` / `sop_view.py`.
2. Replace the exact-match Arabic dictionary files (`i18n.py` + `i18n_extra.py`, duplicate "Clinician" key) with one `.json`/`.ts` catalogue and a CI check that fails on missing keys (the audit script already does this).
3. Remove ~25 unused imports (`pyflakes` list), replace `from db_* import *` in `db.py` with explicit exports so static tools can see real errors.
4. Move SQL in `native_ui/details.py` and `native_ui/data.py` into `reports_queries.py`/`db_*` so there is one place for data rules and one place to optimise.
5. Add type checking (`mypy` on `native_ui`) and a pre-commit hook running `pyflakes` + the fast tests.
6. Add UI **click-through tests** that drive real mouse clicks for Requests → Arrangement → Completed (today most tests call widget methods directly) and a headless screenshot comparison for the main screens.
7. Pin `requirements.txt` fully (hashes) and keep the Inno/PyInstaller build in CI; the build currently only runs by hand.

### 4.5 Performance and scale
1. Tables load everything (limit 2,000 rows) into widgets; switch to a model/view (`QAbstractTableModel`) with server-side paging when visits pass ~20k.
2. Settings & Tools refreshes every tab on open (≈1 s); refresh lazily per tab.
3. Dashboard queries are recomputed every 60 s and on every filter change; add a short-lived cache keyed by filters.

### 4.6 Security
1. Encrypt the live database at rest (backups are already `.enc`), or at least restrict the data folder ACL to the user.
2. Audit log viewer: filter by user/action and export; log every login failure once sign-in is on.
3. Remove the old web UI/server from the installer if it is no longer used (smaller attack surface, smaller exe).

## 5. Not covered by this run
- Real mouse/keyboard use on a physical screen (checks were offscreen renders and signal-level clicks).
- Printing to a real printer and PDF visual review on paper.
- OSRM routing with live internet (tested with the offline fallback and a stub).
- A fresh installation on a second PC, and Windows high-DPI scaling.
- Load tests with more than a few thousand visits.
