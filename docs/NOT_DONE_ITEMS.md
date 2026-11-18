# Not-done list: improvement recommendations still open

Checked against the code on 2026-11-18 (branch `hardening/phase1`). Source: `docs/TEST_REPORT_AND_IMPROVEMENTS.md`.
Status: **Open** = nothing done, **Partly** = started, **Needs decision** = waiting for you, **Done** = finished (kept so you can see progress).

## A. Needs a decision from you
| # | Item | Why it matters | Status |
|---|---|---|---|
| A1 | Rule for the **88 done visits with no receipt number** (all paid "Cash") | They cannot be reconciled with billing | Needs decision |
| A2 | **"Inpatient Bill"** is a label used as a receipt number (shared by 2 patients, 61 of the newest 93 visits) | The unique-receipt rule cannot protect it | Needs decision |
| A3 | **Turn sign-in on** (accounts exist, passwords unknown to the assistant) | Everyone is the local administrator today | Needs decision |
| A4 | **Encrypt the live database file** (SQLCipher or similar; today only backups are encrypted) | Data at rest; BitLocker on the PC is the stop-gap | Needs decision |
| A5 | **Code-sign** the exe and installer | Windows SmartScreen warns on unsigned installers | Needs decision |
| A6 | Real **install test on a second PC** and a hands-on pass with a real mouse | Nothing so far was run on another machine | Open |

## B. Data clean-up (live database)
| # | Item | Count | Status |
|---|---|---|---|
| B1 | Requests assigned to a staff id missing from the staff directory | 27 | Open |
| B2 | Done requests with no clinician | 2 | Open |
| B3 | Visits whose clinician id is in neither staff table | 2 | Open |
| B4 | Patients with a temporary `WA-` PIN | 56 of 76 | **Partly**: the request editor now takes the hospital PIN, corrects the name and merges into a registered patient; the records themselves still need doing |
| B5 | Patients without phone / district / Arabic name | 8 / 7 / 2 | Open |
| B6 | Same mobile number on two patients | 2 numbers | Open (review in the merge hub) |
| B7 | Same patient + clinician + day + service on 2+ visits | 18 groups | Open (legitimate for multi-shift nursing, otherwise duplicates) |
| B8 | Staff without an Arabic name | 566 of 566 | Open (the new name translator can propose spellings) |
| B9 | Unique-receipt rule enforced only in code, not by the database | n/a | Open (add a partial unique index after A1/A2) |
| B10 | Indexes on receipt, request id, clinician | n/a | **Done** (added 2026-11-18) |

## C. Workflow and screens
| # | Item | Status |
|---|---|---|
| C1 | Data Quality **work-list** with "fix here" actions (blank receipts, temporary PINs, missing staff, duplicate phones) | Partly (Data quality tab lists issues, no fix actions) |
| C2 | Bulk actions in Arrangement / Completed | Partly (assign clinician, date + time, payment, done, not done, schedule visits; no bulk receipt) |
| C3 | Import the Arabic staff names; active/inactive staff | Open |
| C4 | Patient **timeline** in the details panel (visits, requests and events in one list) and "New request for this patient" | Partly (details panel exists) |
| C5 | Details panel actions: edit patient, copy receipt, print statement | Open |
| C6 | Completed Visits: edit the visit time / correct a done visit | Open |
| C7 | Add extra dates to an existing schedule; shift all remaining visits of a schedule | Open |
| C8 | Package prices for multi-visit schedules (amount is entered per visit) | Open |
| C9 | A "visit time" field on the new-request form | Open |

## D. UI / UX
| # | Item | Status |
|---|---|---|
| D1 | Remember column widths, sort order and filters per screen | Open |
| D2 | Toast with **undo** after delete / merge / not-done | Open |
| D3 | "Export this view" on every list | Partly (Completed, Not done, Reports, Data quality, Audit) |
| D4 | User-pinned Dashboard cards and period comparison | Open |
| D5 | Accessibility: focus rings, tab order, high-contrast theme, font-size setting | Open |
| D6 | Resizable / collapsible details panel | Open |
| D7 | Notification bell (overdue requests, packages near target, old backup) | Open |
| D8 | Narrow windows | **Done** (scrolling pages, 820 x 520 minimum, auto-collapsing side panel) |

## E. Code and architecture
| # | Item | Status |
|---|---|---|
| E1 | Split `native_ui/screens/tools.py` (about 800 lines, 11 tabs) into one module per tab | Open (privacy tab already separate) |
| E2 | One translation catalogue instead of `i18n.py` + `i18n_extra.py` (a duplicate "Clinician" key exists) | Open |
| E3 | Remove about 25 unused imports; replace `from db_* import *` in `db.py` | Open |
| E4 | Move SQL out of `native_ui/details.py`, `data.py` and the dialogs into `db_*` / `reports_queries.py` | Open |
| E5 | `mypy` on `native_ui` and a pre-commit hook (pyflakes + fast tests) | Open |
| E6 | Real mouse/keyboard click-through tests and screenshot comparison | Open |
| E7 | Fully pinned `requirements.txt` with hashes; build in CI | Open |
| E8 | Name translation is dictionary + letter rules; unknown names get a rough suggestion | Partly (always editable; could be improved with a larger name list) |

## F. Performance and scale
| # | Item | Status |
|---|---|---|
| F1 | Model/view tables with paging (today each list loads up to 2,000 rows into widgets) | Open |
| F2 | Settings & Tools refreshes every tab on open (about 1 s) | Open |
| F3 | Cache Dashboard queries by filter | Open |
| F4 | Duplicate-receipt scan that was slow at 25,000 visits | **Done** |

## G. Security and privacy
| # | Item | Status |
|---|---|---|
| G1 | Export guard, audit, confidentiality notice, masking, privacy cover, capture block, data-folder permissions | **Done** |
| G2 | Audit log viewer: filter by user/action; log failed sign-ins once sign-in is on | Partly |
| G3 | Remove the old web UI and server from the installer (smaller attack surface and size) | Open |
| G4 | Scheduled automatic backups and a visible "last backup" warning on the Dashboard | Partly (backups before imports/merges exist; banner in Backup tab only) |

## H. Items from the latest request that are only partly covered
| # | Item | Note |
|---|---|---|
| H1 | Route map "calculate all the time of a visit" | **Done**: procedure per trip or per stop, minutes at home from the SOP, hospital preparation optional, clock times and whole-trip total, in the PDF/Excel too. Not covered: waiting time, traffic by hour of day |
| H2 | Visit time | **Done** for requests (edit, set date + time, schedules, lists, details). Not covered: showing the time on the Completed export |
| H3 | Fetch patient by PIN or mobile on a new request | **Done** (card with record, history, unpaid, open requests; fills phone and caller). Not covered: lookup by partial mobile number |
