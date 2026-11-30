# Changelog

## [Unreleased] — branch `hardening/phase1`

### Lists and screens easier to read (2026-11-30)
- **Settings & Tools as a grouped list**: the twelve tabs (some hidden behind scroll arrows) are now a list on the side in three groups, Daily work (Clinical SOP, Route map, Staff directory), Data (Data quality, Receipt cleanup, Excel import, Audit log) and System (Backup & restore, Mobile app, Users, Privacy, About); all visible at once. The page fits a laptop screen (Route map controls slimmer, "Round trip" on its own line).
- **Back button** in the top bar (and Alt+Left): returns to the screen you came from after a Dashboard card, a search result or a link, or steps out of a details page. The arrow points the other way in Arabic.
- Sidebar counts are small pills again (they had stretched into tall boxes).
- **Undo after delete, merge and combine**: a bar at the bottom ("Visit … deleted · A backup was made first. [Undo]") for 30 seconds after deleting a completed visit or requests (Arrangement, the queue), merging patients or a request with a visit, and combining same-day visits. Undo puts back the backup taken just before; it refuses (and says how to restore by hand) if anything else was saved in the meantime, and the audit log keeps the action plus an "undone" entry. Deleting requests in Arrangement and the queue now takes a backup first and keeps the deleted request in the audit log.
- **Request numbers are never reused**: after a request was deleted, the next new request could get its number, mixing two requests' histories in the audit log.
- **Columns sized to what they hold** (every list): request numbers, dates, receipts, PINs, phone numbers and amounts are never cut; every heading is readable; text columns share the rest by how much they hold, so an almost empty column (Flags, Clinician) stays narrow. Hovering a cut name or note shows it in full. Widths you set by hand are still remembered.
- **Names stay as typed in Arabic**: a name such as "Father of Rania" was shown as "Father من Rania"; names are no longer passed through translation.
- **Completed Visits newest first** (by visit date), **Not Done newest first** (by request date); imported records used to appear in a jumbled order.
- **New request**: the quantity is visible in its box, and service codes and prices are shown whole.
- **Sub-categories and price list in Arabic**: on Arabic screens the Sub-category column (Completed Visits, a patient's past visits, the Excel export) uses the price list's Arabic names ("إجراءات التمريض · رعاية تمريضية قصيرة (ساعتين)"); Extended Care reads naturally ("مساعد تمريض 12 ساعة · باقة أسبوعين · ورديتان"). The New request price list shows the Arabic service names, cut in the middle so the part that tells them apart ("ستة جلسات", "متقدم") stays visible; the English name is on hover. Switching language renames them at once.
- **Friendly dates in every list**: "Wed 19 Nov" (year added when it is not this year), "Today", "Tomorrow", "Yesterday", in Arabic too ("الخميس 19 نوفمبر"); the visit time stays ("Today 10:00"). Sorting still follows the real date, which shows on hover. Open visits (Arrangement, a patient's current arrangement, the Dashboard's overdue list) show today's date in bold blue and past-due dates in red. Excel exports keep real dates.
- Date boxes no longer cut the last digit; the visits chart counts in whole steps (no "12.5 visits").
- **New request fits a laptop screen**: the total, discount, notes and the Save / Send buttons stay at the bottom of the form, always in view; the fields and the price list scroll inside the form. The counters above are one slim row (still clickable), caller and phone share a line, as do service and requested date. The patient box no longer stretches the form to the longest patient name. Price-list names drop the common "Home Care" prefix (full name on hover, still searchable).

### Receipt rule, phone app safety (2026-11-30)
- **Receipt rule as agreed**: one receipt number covers one patient's services of **one day**, or the sessions of **one multi-visit package** on different days. A second service of the same patient on the same day with the same receipt is no longer refused; reusing a receipt on another day (non-package) or for another patient is refused, both on screen and by the database itself. On the live data this matches all 21 shared receipts (20 same-day, 1 twelve-session physiotherapy package).
- **Phone reports**: a refused report (e.g. a receipt already used) changes nothing and can be applied again after a fix without a doubled "[Phone report]" note; a blank phone receipt no longer wipes one typed on the desktop; one malformed report can no longer break the Phone reports inbox; the server keeps report fields only in the expected shapes.
- **Phone sign-in**: new PINs are 6 to 8 digits (older 4-digit PINs still work; give those staff a new one); besides 5 wrong PINs per staff ID, 20 wrong PINs from one network address lock it for 15 minutes; an unknown staff ID answers as slowly as a wrong PIN; the server checks PINs off its main loop, so one sign-in no longer holds up every phone.
- Removed an unused function that would have copied the database, unencrypted, into Downloads.
- **Every staff member counts**: choosing a clinician in the Dashboard / Reports filters, their daily schedule and their details page now include visits where they were the second staff member (e.g. the evening nurse of a combined day); the clinician picker lists them too.
- **New installs audit from the first minute**: on a brand-new database the audit log was created without its newer columns, so sign-ins and changes of the first day were not recorded until the app was started again. Fixed.
- **Sync server**: announces HTTPS-only to browsers (HSTS) and refuses an oversized upload while reading it instead of after.

### Better Excel exports (2026-11-22)
- One layout for every Excel export (`native_ui/xlsx_export.py`): hospital logo and name, report title, period / filters, who printed it and when, a blue-green brand line, the confidentiality notice when switched on.
- Tables with a coloured header row, banded rows and borders; dates and amounts are real Excel dates and numbers (sortable, filterable, summable) with thousands separators; a bold totals row; frozen header and filters; one sheet per section (e.g. Not done: Requests + Reasons summary); A4 print setup fitted to the page width with repeated header rows, page numbers and the hospital name in the footer; right-to-left in Arabic.
- Completed Visits export now also has visit time, Arabic name, mobile, district, sub-category, every staff member and a total; Not Done has a numeric visit amount with "Recorded / Estimated" and the reasons summary; Audit log and Data quality save as formatted Excel (CSV still available); the staff export (import template) gets a styled, frozen, filterable header.
- Sample with made-up data: `docs/Excel_export_sample.xlsx`.

### Clinician phone app (2026-11-19)
- **Phone web app** (`mobile_server/static`, any Android or iPhone, add to home screen): staff ID + PIN sign-in, the clinician's own visits (today, upcoming, last 3 days), visit report at the patient's home (Done / Not done + reason, arrival / finish time, procedures, vital signs, payment, amount, receipt, notes). Works offline (reports wait on the phone), Arabic and English.
- **Cloud sync server** (`mobile_server/app.py`, Dockerfile): relays visits to phones and reports to the desktop; PINs only as salted PBKDF2 hashes, lockout after 5 wrong PINs, 14-hour sessions, each clinician sees only their own visits, reports deleted 7 days after the desktop collected them, HTTPS and strict security headers.
- **Desktop**: Settings & Tools > **Mobile app** — server address and desktop key (DPAPI-encrypted), Set PIN / turn access on or off, sync every 5 minutes (background) or "Sync now", and a **Phone reports** inbox: nothing changes a visit until a coordinator applies (Done / Not done with the phone's times, receipt, payment, amount and notes) or rejects it; all audited. The bell shows waiting reports.
- Setup and data-protection notes: `docs/MOBILE_APP.md`.

### Interface review: medium and lower items (2026-11-19)
- Every service name has a dot in the service's colour; status cells are coloured (Done, Arranging, Queue, Not done).
- Menu badges: filled = work waiting, outlined = a total (Patients). Empty lists offer the next step ("Back up now", "Load today's visits…"). Patients shows "Visits / target".
- Lists remember the column widths and sort a user chose (`ui_prefs.json`); Settings & Tools > About can reset them, and has a Text size setting (100 / 115 / 130 %).
- Shortcuts: Ctrl+N new request, Ctrl+E edit the selected row; menu tooltips show Ctrl+1…8. Larger sidebar icons.
- PDF and Excel headers in the hospital blue, with a blue-green brand line.

### New colours and interface fixes (2026-11-19)
- **Palette from the SGH logo**: logo blue `#10A0D8`, primary buttons `#0B6FA4`, brand green `#28A848`, success `#0B7A3B`, navy sidebar `#0B2540`, one red `#C0392B`; the old slate / sky colours were replaced in every screen (65 places).
- **Fits a 1366-pixel screen**: Dashboard cards in two rows (queue now, then the period) and a filter summary that clips instead of widening the page; tables shrink text columns before scrolling sideways while request numbers, dates and amounts keep their width.
- Full request numbers; the page name appears once (top bar), and an open details page names itself there ("Patient — …").
- Sub-category no longer repeats the service; Arrangement groups clinician / date / payment under **Change…**; chart labels no longer collide (Arabic); Not Done stages read "Intake" / "Arrangement", amount next to the reason; Arabic values in the details page sit beside their label.

### Test run, interface review and fixes (2026-11-19)
- Review report: `docs/UI_REVIEW_2026-11-19.md` (test results, 20 interface improvements, logo and colour palette proposal).
- **Staff Arabic names no longer wiped at start-up**: the staff master file only adds new staff and fills empty fields (it used to rewrite every row, erasing Arabic names and Excel-import corrections, and to delete staff of other departments).
- **Patient names in both languages** wherever they are entered: forms fill the other box on opening and from a name typed on the Requests screen; every save stores both; patients missing one get it at start-up (backup first); merges keep a typed Arabic name over a suggestion. Mixed names ("Ahmed محمد") are handled word by word.
- "Lab & Diagnostics" / "Radiology & Imaging" tabs no longer show "_"; the details "Close" button no longer looks disabled.

### Requests split view, full-screen details, not-done amounts (2026-11-19)
- **Requests**: the right side shows the picked patient's **past visits** (type of visit, every staff member, amount, unpaid) above their **current arrangement** (queue and arranging requests, date and time, clinician); double-click opens it. The pending queue is one click away ("Queue (n)" chip, and the Pending / Urgent cards).
- **Details open full screen**: clicking a patient, request, receipt, clinician or service shows its details over the whole page with a **Close** button (Esc too); choosing another screen closes it.
- **Edit request…** button in the request details.
- **Not Done**: every case has a visit amount: its recorded total, or (marked ≈) the standard price of one visit of its service; "Value not realised" and the reasons summary use it. **Set amount…** records the real service from the price list or a typed amount (audited).
- Combining all same-day visits of a patient names the backup in every day's audit note.

### Edit and delete in Completed Visits (2026-11-18, night)
- **Edit** opens the request editor on a completed visit: patient (hospital PIN, name, merge), clinician, **other staff** (add / clear, e.g. the second nurse of a combined day), date, time, receipt, payment, amount, notes. Changing the amount of a settled visit keeps it settled; an open balance follows the new amount.
- **Delete** removes the visit and its request after an encrypted backup; the audit event keeps the deleted request, items and visit.

### Combine same-day visits; visit type in the sub-category (2026-11-18, night)
- **Combine same-day visits** (Completed Visits): a patient's visits of one day and one service become one visit and one request with every staff member on it (for example a morning and an evening nurse-aid shift). Backup first, audited with the old rows; amounts are added up; the visit remembers how many shifts it covers (`units`), so package counting, Extended Care shifts and care hours do not change, and the package recalculation keeps a combined visit's exact amount. "This day only" or "all such days of this patient".
- **Every staff member shown everywhere**: Completed Visits (and its Excel export), Arrangement, the details panel (visit tables and the request's Clinician), Dashboard overdue and today's schedule, the printed daily schedule, the patient statement and the merge picker all show "Hanan Aly + Sherine Abdelrahman", not only the main clinician.
- **Different times stay separate**: visits of the same day with different recorded times are never offered for combining and are refused (e.g. a patient seen morning and evening).
- **Sub-category shows the type of visit**: "Nursing Procedures · Short Nursing Visit (2 Hours) + IV Fluid Infusion Bottle", "Extended Care · Nurse aid 8h · 4-week package · 2 shifts".

### Service sub-categories and Extended Care (2026-11-18, night)
- **Sub-categories from "Home Care 2026 Price list.xlsx"**: all 162 codes carry their price-list category (Doctor Visits, Nursing Procedures, Wound & Ortho Care, Diagnostics & Lab, Radiology, Equipment Rental, Extended Care, Foreign Nursing, Physiotherapy, ENT & Dental) and Arabic name (`service_categories.py`, generated from the sheet; prices were checked and match the catalogue).
- **Extended Care is its own service**: the 45 shift and multi-week package codes (local and foreign nurses, nurse aids, ICU, specialty, premium, in-hospital private care). On first start of this build the matching visits and requests move from Nursing to Extended Care, once, after an encrypted backup, with one audit event; amounts are not touched. On the live data this is 182 visits.
- **Dashboard**: "By sub-category" and "Extended care" breakdowns (shifts, care hours, patients, packages still running, billed / unpaid, a line per item and per patient); the Extended care tab opens by itself when the service filter is Extended Care.
- **Visits and requests**: "Sub-category" column in Completed Visits (Extended Care shows role, hours and package); new-request tariff can be filtered by sub-category and searched by Arabic name; nurses are offered first for Extended Care visits.
- **Radiology service**: the 24 codes of the price list's Radiology sheet (ultrasound, Doppler, portable X-ray, ultrasound-guided procedures) now belong to the Radiology service instead of Lab, so it has a service list to choose from. Existing records move once at start-up after a backup (2 visits on the live data).
- **Safety**: start-up no longer deletes visits of a service the running build does not know (an older copy would otherwise have removed every Extended Care visit).

### Open items closed (2026-11-18, evening)
- **Arabic staff names**: all 566 staff got a suggested Arabic name (larger name dictionary, "Abdel…/El…" handling, doubled letters); typed names are never changed; "Fill missing Arabic names" in the Staff directory.
- **Receipt rule in the database**: triggers refuse a receipt number that already belongs to another patient (blank and "Inpatient Bill" exempt), so no screen, import or script can break it.
- **Notification bell** (top bar): overdue visits, packages with 1-2 sessions left, missing/old backup; each opens its record. Daily automatic backup while the app stays open; Dashboard banner when the newest backup is older than 2 days.
- **Code**: Settings & Tools split into one module per tab; one JSON translation catalogue with a checker; explicit `db.py` exports; unused imports removed; SQL moved out of screens and dialogs (`details_queries.py`, `native_ui/data.py`); `mypy` clean (fixed attributes that hid Qt methods: `result`, `mask`, `scroll`, `render`); pre-commit hook; hash-locked `requirements-desktop.lock`; CI workflow; real click-through test.
- **Performance**: long lists page 500 rows at a time with whole-list sorting; Dashboard results cached by filter.
- **Security**: every sign-in attempt audited (never the password); Audit log filter by action; the old web server and AI modules are no longer packed into the exe (62.8 → 47.4 MB).

### Arrangement, patients and route map (2026-11-18)
- **Merge from the details panel and Arrangement ("Merge…")**: merge a request with an existing visit (it becomes Done with that visit's clinician, date, receipt and amount; the placeholder request is removed so nothing is counted twice) or merge a patient into a registered one. Backup and audit first.
- **Settled balances**: all visits are settled (the 0.08 EGP package-rounding remainder was cleared, and package re-calculation no longer recreates it).
- **Patient statement** lists only patients with a hospital PIN.
- **Daily schedule**: "Edit visit…" (or double-click) edits the visit behind a row; the clinician name and visit time now show correctly.
- **Possible duplicates**: "Not a duplicate" clears the alert per patient (it returns if the name or phone changes); "Restore alert" undoes it.
- **Staff directory**: "Import Excel…" updates staff data from an Excel file with a preview (new / update / skipped), blank cells never erase data, backup first; "Export staff to Excel" makes a ready template; Arabic name column and search.
- **Clinical SOP** shows all 8 pathways, searches across every procedure, and shows long protocol texts in full.
- **Missing staff**: clinician drop-downs (edit request, schedule, assign) now list everyone: the visit's own service first, then staff of other services marked with their service, plus people who exist only in the clinical staff table (6 were missing). The Staff directory lists them too. The `UNASSIGNED-RN` placeholder is never offered.
- **Route map review and fixes**:
  - OSRM road legs are remembered for the session: changing visit minutes, start time or preparation no longer re-asks the server (before, every small change re-fetched every leg).
  - "Sort shortest route" now improves the nearest-neighbour order with 2-opt and accounts for the trip back to base.
  - Two visits in the same district: 0 km between them, and their markers are fanned out so both are visible and clickable.
  - Stops loaded from the schedule carry the patient name and appointment time; arrivals more than 15 minutes late are shown in red (map, table, note). "Order by appointment time" and an automatic start time that reaches the first appointment on time.
  - Patient districts written differently ("Agami", "sidi gaber", "Bitash") are matched to the map.
  - On the street map, approximate paths are dashed with a legend (choose "Road: OSRM" for real streets); the grey corridor line is hidden there.
  - The last card reads "Last visit ends" unless the trip returns to base. Delete removes the selected stop.
- **Route map street map**: a real OpenStreetMap background (streets, sea, landmarks) behind the route and stops, with the attribution. Tiles for the visible area are fetched in the background (two connections at most), cached in the data folder (`map_cache`) and retried after a failure; only tile numbers are requested, never patient data. Switch it off with "Street map (needs internet)" or set `SGH_NO_MAP_TILES=1`; offline the plain map is shown. The empty map now frames the area around the base instead of being stretched by far districts.
- **Route map**: "Load visits from the schedule…" turns a day's visits into stops; distance and time on each leg; controls panel scrolls.
- **Tables**: columns share the width in proportion instead of the first column taking all the free space.
- Request ids stay unique after a request is deleted (they were numbered by counting).
- **Installer** no longer asks for administrator approval: it installs for the current user (`%LOCALAPPDATA%\Programs`); "all users" (Program Files) is still available when run as administrator.
- **Fix**: clicking a clinician (or any name) inside the details panel's own tables crashed the app; the panel now updates after the click finishes.
- **Visit time**: requests have an optional visit time (edit dialog, "Set date" with time, schedules); shown in Arrangement, Completed and the details panel.
- **Edit request**: enter the hospital PIN (replaces a temporary `WA-` PIN everywhere), correct the English/Arabic name, or merge the patient into a registered one ("Merge with a registered patient…", or type a PIN that already exists); backup and audit as in the merge hub.
- **Names**: type a name in English or Arabic and the other box fills in (dictionary of common Egyptian names plus letter rules; hand-typed text is never overwritten). Works in New patient and Edit request.
- **New request**: typing or picking a PIN, mobile number or name fetches the patient (name, Arabic name, PIN, mobile, district, visits, last visit, unpaid, open requests) and fills the phone and caller; an unknown PIN/mobile pre-fills New patient.
- **Multi-visit schedule**: "Schedule visits…" in Arrangement creates one request per visit (every N days or chosen weekdays, optional time, clinician, amount), linked as "1/5, 2/5…"; each visit is marked Done on its own. The details panel lists the whole schedule.
- **Route map**: choose the procedure (from the SOP) for every visit or per stop, or custom minutes; optional hospital preparation and documentation; start time; clock times at each stop, time at visits, whole-trip time and return time, in the table, on the map and in the PDF/Excel.
- Lookup indexes on receipt, request id and clinician. `docs/NOT_DONE_ITEMS.md` lists the improvement recommendations that are still open.

### Data protection and leakage prevention (Settings & Tools > Privacy, administrators)
- **Export guard**: every Excel, PDF, CSV export and print asks for confirmation first ("patient data is leaving the app") and is written to the audit log (who, what, rows, file, folder, time). The Privacy tab lists recent exports.
- **Traceable files**: exports carry "CONFIDENTIAL ... exported by <user> on <time>" (PDF banner, Excel first row and footer, CSV first row).
- **Masking (optional)**: PIN, mobile and patient names can be masked in all exports (`••••4992`, `0122•••770`, `Farida H. H.`).
- **Privacy cover**: after N idle minutes (default 5) the whole window is covered; an optional privacy PIN (stored hashed with argon2) lifts it.
- **Screen capture block (optional)**: the window is excluded from screenshots, recordings and screen sharing (Windows 10 2004+).
- **Data folder permissions**: at start-up the data folder (database, backups, exports, logs) is restricted to the signed-in Windows user, SYSTEM and Administrators. Applied to the folder only and verified afterwards; if the check fails the original permissions are restored, so nobody is locked out.
- Settings live in `privacy_prefs.json` in the data folder. Tests: 1 new (guard, notice, masking, audit, cover, PIN, tab).

### Native app — second improvement batch
- **Side panel** collapses to an icon rail (menu button or Ctrl+B), with labels as tooltips; the choice is remembered between launches.
- **Not Done** is its own screen (per-service tabs, reasons summary, period/category/search filters, Reopen, Excel export) and the Dashboard shows not-done KPIs and a breakdown.
- **Revenue report** is much richer: totals, by service / payment method / clinician / patient, trend, not-done value, chart, service filter.
- **Settings > Users** (administrators only): add users, edit name/role, reset passwords, deactivate; the last active administrator is protected; every change is audited and sessions are cut on role/password/deactivation changes.
- **Requests**: patients are found by hospital PIN, name (English or Arabic) or mobile; **Staff directory** has department/service filters; text alignment follows the reading direction.
- **Route map** is interactive: mouse-wheel zoom, drag to pan, "Fit map", click a numbered stop to select it, double-click to remove it, hover tooltips, adaptive scale bar; the OSRM request can no longer outlive the program or leave stale results.
- **Small screens**: pages scroll, the window can shrink to 820 × 520, and the side panel auto-collapses on narrow windows.
- **Details panel**: click a patient, clinician, service, receipt or request anywhere to see everything related, with Back navigation.
- **Exports**: PDF/Excel follow the language (Arabic, right-to-left); Completed Visits list is 40x faster on large data.
- **Data**: imported `HC 16-10 to 31-10.xlsx` (93 new visits, 0 duplicates, 0 receipt conflicts; automatic `pre_import` backup taken first). Live database now holds 342 visits (2026-07-30 to 2026-11-15).

### Security — default credentials and distributed data (Phase 1, item 4)
- Removed the hard-coded default passwords for `admin`, `coordinator`, `clinician` and `viewer`. A fresh install now has no accounts and shows a one-time "Create administrator" screen (`/api/auth/setup-status`, `/api/auth/setup`); setup is refused once an Admin exists.
- Accounts still using one of the previously published default passwords are forced to choose a new one at next sign-in; every other API call returns 403 until they do (`/api/auth/change-password`). Changing a password revokes the user's other sessions.
- Password policy: 10–128 characters, letters and numbers, not a published default, not containing the username. Usernames are length- and character-limited.
- Sessions are now checked against the user record, so disabling an account or changing its role takes effect immediately.
- Login rejects malformed (non-object) JSON bodies with 400 instead of a server error.
- First launch only ever seeds `demo_alexandria_care.db`; it no longer falls back to copying a bundled live `alexandria_care.db` (in a source checkout with an empty data dir it previously copied the real patient database).
- `scripts/build_demo_db.py` now also clears user accounts, embeddings and import-report settings, reads the source through SQLite's backup API, refuses to overwrite the live DB, and aborts if any patient, request, account or audit row survives.
- Fixed the login overlay showing "Session expired" on a fresh start when no session existed.
- Tests: 7 new regression tests (16–22); the suite uses test-only passwords from environment variables.

### Security — password hashing and session tokens (Phase 1, item 1)
- Passwords are now hashed with argon2id (`argon2-cffi`, 64 MiB / t=3 / p=4). Existing PBKDF2 hashes still verify and are upgraded to argon2id automatically at the user's next successful sign-in.
- Sign-in for an unknown username performs a dummy hash check, so response time no longer reveals which usernames exist.
- The session token is accepted only in the `X-SGH-Session-Token` header; the `?token=` query-string fallback was removed (URLs end up in logs and history).
- New shared `downloadApiFile()` in `static/js/core/api_client.js` for authenticated file downloads. The Data Quality "Excel" and "CSV" export buttons used a plain link that could not send the session header and always failed with 401; they now work.
- Static UI assets are served with `Cache-Control: no-cache` (ETag revalidation), and module imports are versioned, so an updated build never runs stale cached JavaScript.
- Tests: 6 new regression tests (23–28); 28 total.

### Data integrity — fresh installs and startup seeding (found while building the .exe)
- A fresh install on a PC that had the original Excel workbooks on the Desktop silently imported real patients and visits at first launch (startup fell back to `hc_data_validator`'s hard-coded `C:\Users\Pc\Desktop\*.xlsx` paths). Startup no longer imports spreadsheets; Excel data enters only through the Excel Import tool.
- Removed the hard-coded sample patients (real names and PINs) and sample visits from `db_visits.py`; a fresh install starts with only the demo patient.
- Startup no longer refills a service from the seed file whenever that service has zero visits; seeding runs only on the one-time import or an explicit reset (previously deleted visits could reappear).
- The demo database keeps the "seed import done" marker so first launch never re-imports.
- UI placeholders no longer show a real patient PIN.
- Verified with the built exe: fresh install = 1 demo patient, 0 visits; a copy of the live database is unchanged after startup (74 patients, 249 visits, 306 requests, totals identical).
- Tests: 3 new regression tests (29–31); 31 total.

### Native desktop UI (Qt) — replaces the embedded web view
- New `native_ui/` package and `app_native.py` entry point built with PySide6: real Windows widgets, no local web server, no browser engine, no HTML/JavaScript. It calls the existing `db_*` modules directly, so all business rules (Done needs clinician/date/receipt, duplicate receipts, audit log, billing math) are shared with the web build.
- Dashboard (first screen): pending / in-arrangement / overdue / month-to-date / outstanding KPIs, a Needs-attention panel (overdue visits, packages nearing their session target, unpaid balances), today's schedule and this month's revenue by service, all from the shared `reports_queries` functions; double-click jumps to the matching request or patient. `scripts/screenshot_native.py` renders screens to PNG from Qt itself (never the desktop).
- Reports: daily schedule (grouped by clinician, any date), revenue summary (by service and by payment method for any period, with totals), unpaid balances, and patient statement with the SGH logo and branding. Every report exports to Excel and PDF and prints; one `Report` object feeds the on-screen table, the workbook and the PDF so they cannot disagree. Export file names carry no patient names or PINs.
- Fixed: `openpyxl` was missing from the build environment, so the Completed Visits "Export to Excel" would have failed in the packaged exe; it is now installed and bundled.
- Settings & Tools: backup and restore (list, back up now, back up with passphrase, restore with pre-restore safety copy and automatic passphrase prompt, backup-age status), receipt cleanup (blank and duplicate lists, set the real receipt number, never invented), read-only data-quality check with CSV export, staff directory search, audit log (user / date / record filters, CSV export) and an About page (version, data folder, counts).
- Fixed: two backups with the same reason in the same second overwrote each other (a passphrase-protected backup could be silently replaced by a differently keyed one); names are now made unique.
- Changed: `fix_visit_receipt` now uses the same duplicate rule as marking a visit Done (a receipt may cover several services of the same patient; reuse by a different patient is refused). It previously refused any reuse.
- Excel import (Settings & Tools): choose a workbook, review a dry-run report (rows read, valid, already present, receipt conflicts, every finding with what will happen), preview the visits that would be added, then add only the verified ones.
- Hardened the import itself (`validate_or_import_excel_file`): a backup is made first and the import is refused if it fails; imported visits are linked into the request workflow (previously they were not, so they never appeared in Completed Visits or Reports); rows whose receipt already belongs to a different patient are excluded and reported; rows without a receipt are flagged for Receipt cleanup; one audit entry per import; re-importing the same file adds nothing.
- Arabic / English interface with right-to-left layout: one button at the bottom of the sidebar switches the whole app (sidebar moves to the right, tables and forms mirror, Arabic month names in date pickers, Western digits kept). The choice is remembered (`ui_prefs.json`). Translations live in `native_ui/i18n.py` (about 350 strings plus templates for counts and names); patient names, staff names, receipt numbers and other data are never touched, and switching back restores the exact original text. `scripts/i18n_audit.py` lists any English left on screen in Arabic mode, and a test fails if there is any. PDF and Excel exports stay in English for now.
- Ctrl+K search (also the "Search Ctrl+K" button under the sidebar title): one box that finds patients (name, Arabic name, PIN, phone), requests, receipts, staff, screens and the language switch. Words are matched in any order, ignoring case, Arabic diacritics and alef/ya/ta-marbuta variants. Arrow keys and Enter open the result on the right screen with its filters cleared (patient -> Patients, new request -> Requests, request in arrangement -> Arrangement, finished or not-done visit or receipt -> Completed Visits, staff -> Staff directory). Arabic UI included.
- Clinical SOP (Settings & Tools): the six care pathways (routine nursing and wound care, physiotherapy, physician visit, lab sampling, emergency and mobile ICU, master blueprint of 41 steps) with step tables, filters by text and care setting, per-pathway timings, safety-goal flags, PDF / Excel / print of the filtered view, and "Log a session from this SOP" which opens Requests with that service chosen. The pathway data (previously hard-coded in the web JavaScript) now lives in `native_ui/assets/sop_pathways.json`. The two time cards are now labelled by what they measure (minutes outside / inside the hospital; the web build called them "bedside care" and "transit", but "outside" includes driving). The blanket "JCI accredited / compliant" banners were not carried over; only the per-step safety-goal flag is kept.
- Route map (Settings & Tools): plan a multi-stop visit route across Alexandria without a web view or map tiles. Choose a base (8 hospital hubs), add stops from 29 districts or by clicking district dots on the drawn map, reorder or remove them, round trip, sort shortest route, and pick a distance model (Alexandria road corridor offline [default], OSRM real roads when online with automatic offline fallback, street grid, straight line). Totals, estimated travel time, a per-leg table, and PDF / Excel export.
- Fixed while building: lists that must stay in visiting order were being re-sorted by Qt's default header sort; every table now keeps its query order until you click a header (before, many lists silently opened sorted by column 1 descending).
- Patient merge hub (Patients screen): summary of total / clinical / WhatsApp-temporary PINs and possible duplicates, filters (all, with completed visits, with requests, temporary PINs, possible duplicates), flags column, and "Merge selected…": choose the record to keep (a real PIN is suggested over a WhatsApp one), review what will move, confirm. Visits, requests and per-service targets move to the kept patient; its blank phone, district, Arabic name and session target are filled in from the merged records; the merged records are deleted. Editing a patient can still reassign an official PIN.
- Hardened the merge itself (`merge_physio_patients`): a backup is made first and the merge is refused if it fails; each merged record writes an audit entry (previously none); the request count shown for waiting requests now includes the current `new` status (the registry only counted the retired `received` status). The merge stays one all-or-nothing transaction.
- "Possible duplicate" is a hint, not a verdict: records are flagged when they share a normalised name or a phone number, so family members who share a phone are flagged too. Nothing is merged without a manual choice and confirmation.
- Dashboard filters and fixes: Period (today, this week, this month, last 30/90 days, this year, all time, custom range), Service and Clinician filters with a reset button. The old Dashboard only counted the current month, so it looked empty; it now defaults to the last 90 days. Period numbers (visits, billed, unpaid, chart, breakdowns) follow all filters; queue numbers (pending, in arrangement, overdue, today's schedule, nearing target) follow Service and Clinician but not the period. New native bar chart (visits per day / week / month with empty buckets kept), breakdown tabs by service, clinician and payment method. Shared report queries gained optional service / clinician / period filters; overdue now also counts waiting (`new`) requests with a past date.
- Look closer to the older version: the old design-system colours (navy sidebar, sky-blue active row, light grey page, white 10 px cards); sidebar with the SGH logo tile and two-line name, one outline icon per screen (one drawn icon set, no emojis), count pills like the old ones (blue "N New" on Requests, orange on Arrangement, grey on Patients) instead of "(n)" in the label, and a user card at the bottom; a top bar with "Home Care Portal — <screen>" plus Search (Ctrl+K) and the language switch; KPI cards with the coloured left edge and tinted icon tile. Right-to-left layout mirrors all of it.
- Interactive and live Dashboard: the chart highlights the bar under the pointer (value shown, tooltip), animates when its data changes, switches between visits and billed amount, and a click zooms the whole dashboard into that day / week / month (with a Back button to return; changing a filter by hand ends the trail). Every metric card opens what it counts (Requests, Arrangement, overdue list, Completed Visits, the revenue report for the same period, unpaid balances) with hover highlight, hand cursor, tooltip and keyboard activation; on Requests the Urgent card filters the queue to urgent requests and the other cards open or focus their lists. Sidebar icons light up on hover. The Dashboard refreshes itself every minute while it is on screen and the sidebar counts every minute.
- Patient form: "Target sessions" removed (an edited patient keeps their target, a new one gets the default); District is now a drop-down of every Alexandria district plus "Other Alexandria" and "East Coast" (a district already saved on a patient that is not in the list is kept, never changed silently); Name and Phone are mandatory and the PIN is optional. A patient saved without a PIN gets a temporary `WA-<phone digits>` PIN (made unique), and a visit cannot be marked Done until the hospital PIN is assigned (Patients > Edit; their requests follow the new PIN). Such requests are not offered as "Ready for Done".
- Screens built so far: Dashboard, Requests (intake, live tariff calculator, discounts, queue), Arrangement (filters, edit, mark done, not done, bulk assign/date/payment, bulk delete), Completed Visits (specialty tabs, not-done log with reopen, Excel export), Patients (directory, Arabic search, add/edit). Every feature of the web build is now ported to the native app.
- `HomeCarePortal.exe` is now the native build (64 MB, no `uvicorn`/`starlette`/`webview`/`static` inside). The previous web-view build spec is kept as `HomeCarePortal_web.spec`.
- Single instance, startup self-check + daily encrypted backup, remembered window size/position (clamped to the usable screen), shortcuts Ctrl+1..4 and F5.
- Tests: `tests/test_native_ui.py` (5 headless tests, including a full request-to-done lifecycle through the UI and a check that the native entry point imports no web stack).

### Sign-in temporarily switched OFF (owner's request, until the app is finished)
- Single switch `LOGIN_REQUIRED` in `security_auth.py` (default off; `SGH_REQUIRE_LOGIN=1` turns it on). While off, every request runs as the built-in local Admin `local-admin`: no login screen, no first-run admin setup, no forced password change; the dead Sign Out button is hidden.
- All account, role, lockout and argon2 code is unchanged and still covered by the tests (the suite runs with the switch on). **Re-enable before real deployment:** with sign-in off, anyone who can open the app has full Admin rights, and audit entries are attributed to `local-admin`.
- Tests 32-33: login-off behaviour and shipped default.

### Installer
- Installer version aligned with the exe (2.1.0; it still said 2.0.0).
- Setup and uninstall now detect a running portal (`AppMutex` on the app's single-instance mutex, plus Restart Manager) instead of failing to replace an exe in use.
- Built `dist\installer\HomeCarePortal_Setup_2.1.0.exe` with Inno Setup 6.7.3. User data in `%APPDATA%\SaudiGermanHospital\HomeCarePortal` is never touched by setup or uninstall.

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
