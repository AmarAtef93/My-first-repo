# Plan: clinician phone app, full visit workflow

Status: **plan only, nothing built yet** (30 Nov 2026). Builds on the phone app that exists today (`mobile_server/`,
`native_ui/mobile_sync.py`, `docs/MOBILE_APP.md`).

## 1. The goal in one paragraph

A coordinator assigns a visit to a clinician on the desktop. The visit appears on that clinician's phone with
everything needed at the door: the patient's details, when the request came in, where to go (address and map pin)
and which service is needed. The clinician taps **Departed**, **Arrived** and **Visit ended**, and the phone records
each time. During the visit they record the clinical data, the procedures done and the consumables used. Once they
tap **Visit ended**, the visit is locked on the phone: they can read it but not change it. From then on, only an
administrator on the desktop can correct it, and every correction is recorded in the audit log.

## 2. What exists today and what is missing

| Need | Today | Missing |
| --- | --- | --- |
| Admin assigns the visit | Yes: Arrangement > clinician; phone access per clinician (PIN) | Sending to the phone happens every 5 minutes; should be immediate when a visit is assigned or changed |
| Patient data on the phone | Name (English/Arabic), hospital PIN, mobile, district | Address, map location, age / date of birth, sex, allergies, diagnosis / reason for home care, emergency contact, last visits summary. **The patient record does not hold most of these yet** |
| Time of request | Not sent | Request received time, channel, priority, caller name and phone |
| Location | District name only | Full address, building / floor / landmark, map pin (latitude, longitude), "Open in Google Maps" |
| Service needed | Service and request items | Request notes, package progress (e.g. "session 4 of 12") are partly there; fine |
| Departure / arrival / end | Arrival and finish typed by hand at the end | Three buttons that stamp the time; status visible on the desktop **as it happens** (on the way, at the patient, finished) |
| Medical data | 5 vital signs, free notes | Structured clinical form per service (nursing, physio, doctor), assessment, plan / recommendations, pain score, wound details, etc. |
| Procedures | Tick the request's items | Add a procedure that was not on the request (from the price list), with quantity |
| Consumables | None | A consumables list (code, name, unit, price) and "used: item × quantity" |
| Lock after the visit | A report can be resent while waiting on the phone | Hard lock: after **Visit ended** the phone shows the visit read-only; the server refuses changes |
| Only admins edit afterwards | Sign-in is switched off, so every desktop user is Admin | Sign-in on, and an "edit clinical record" right for Admin (and Coordinator, if you decide so), with audit |
| Clinical record on the desktop | Phone report goes into the inbox; on Apply only times, payment and notes go into the visit | A clinical record per visit (vitals, findings, procedures, consumables, timeline) shown in the visit details, printable, and in exports |

## 3. How a visit will flow

1. **Assign (desktop).** The coordinator assigns a clinician in Arrangement. The desktop sends the visit to the server
   straight away (and still syncs every few minutes as a safety net).
2. **Receive (phone).** The visit appears in "Today" with patient, address, time, service and request details.
   A visit taken away from this clinician disappears from the phone at the next sync.
3. **Departed.** One tap; time stamped. Desktop board shows "On the way".
4. **Arrived.** One tap; time stamped (optionally the phone's location, if you approve it, see decision D4). Desktop:
   "At the patient".
5. **During the visit.** Clinical form for the service, procedures (from the request, plus any added), consumables,
   notes, payment and receipt. Saved on the phone as a draft as they type, and works without signal.
6. **Visit ended.** One tap, after a summary screen ("check before you finish"). Time stamped. The visit is now
   **locked**: read-only on the phone, sent to the server, and the server refuses any later change from a phone.
   Not done (patient absent, refused, …) ends the visit the same way with a reason.
7. **Desktop.** The visit shows "Finished, waiting for review" in the inbox. A coordinator applies it (it becomes Done
   with all the clinical data attached) or returns it with a note. Corrections after that: administrators only, on the
   desktop, each one audited with the old and new value.

Visit states: `assigned` → `on_the_way` → `arrived` → `ended` (or `not_done`) → `applied` on the desktop.
Each step goes one way only; the phone cannot go back a step once it has been sent.

## 4. Work, in phases

Each phase can be used on its own. Sizes are rough, for one developer, including tests.

### Phase 1: patient and request data on the phone (about 1 week)
- Desktop: new patient fields: address, building / floor / landmark, map location (latitude / longitude, picked on
  the existing route map or pasted from Google Maps), date of birth, sex, allergies, diagnosis / reason for home care,
  emergency contact name and phone. Shown and edited in the patient form; Arabic labels.
- Phone: visit card shows request time, priority, caller, address, "Open in Maps", allergies in a red box, last
  3 visits (date, service, clinician).
- Send-on-assign: assigning, re-assigning or rescheduling sends to the server immediately.
- Done when: a visit assigned on the desktop appears on the right phone within a minute with all the fields above,
  and disappears from a clinician it was taken away from.

### Phase 2: departure, arrival, end, and the lock (about 1 week)
- Phone: three large buttons in order; each stamps the time (phone clock, and the server's time when it arrives).
  Works offline; events queue and send in order.
- Server: a visit-event table (`departed`, `arrived`, `ended`, `not_done`) per visit; refuses events out of order and
  **anything after `ended`**. A report is immutable once ended.
- Desktop: a "Today's visits" board (in Arrangement or the Dashboard) with each visit's live state and times; late
  ones (not departed 30 min before the slot) highlighted.
- Done when: a visit cannot be changed from any phone after Visit ended (tested against the server directly, not only
  the phone screen), and the desktop board shows each state within a minute.

### Phase 3: clinical data, procedures and consumables (about 2 weeks)
- Desktop: a **consumables list** (code, name in English and Arabic, unit, price, active), editable in
  Settings & Tools > Data, importable from Excel like the staff list.
- Phone: clinical form per service. Proposed minimum (to agree with the nursing and physio leads, decision D2):
  - all: vital signs (BP, pulse, temperature, SpO2, blood sugar, respiratory rate), pain score 0–10, general
    condition, notes, recommendations / next visit;
  - nursing: wound assessment (site, size, appearance, dressing used), IV / injection details, catheter / tube care;
  - physiotherapy: session goals, exercises done, response, mobility score;
  - doctor: findings, diagnosis, prescriptions / orders.
- Phone: procedures = the request's items plus "Add procedure" from the price list of that service, each with
  quantity; consumables = search the list, quantity.
- Desktop: new tables for the clinical record (`visit_clinical`, `visit_procedures`, `visit_consumables`,
  `visit_events`), shown in the visit details, printable (A4, hospital header), and in the Completed Visits Excel
  export. Applying a report copies these in; the price of added procedures and consumables can update the visit
  amount (decision D5).
- Done when: everything recorded on the phone appears in the visit details on the desktop after Apply, in both
  languages, and prints.

### Phase 4: admin-only correction and permissions (about 3–4 days)
- Desktop sign-in switched **on** (it is off today), with roles. Proposed: Admin and Coordinator may apply / return
  phone reports; only Admin may edit a clinical record after it was applied (decision D1).
- An "Edit clinical record…" action on a completed visit: every field change audited (who, when, old → new, reason
  required). The original phone version stays visible in the history.
- Done when: a Clinician or Read-only user cannot change a clinical record on the desktop, and every admin change
  appears in the audit log with its reason.

### Phase 5: hardening and roll-out (about 3–4 days)
- Phone privacy: patient data on the phone is limited to the next days' visits, wiped at sign-out and 14 hours after
  sign-in (as today); add "clear this phone" from the desktop when a phone is lost.
- Server: encrypt the stored reports and visit data at rest; delete finished visits from the server once the desktop
  has them (7 days today; propose 3).
- Pilot with 2–3 clinicians for two weeks, then everyone; short guide in English and Arabic for clinicians and for
  coordinators.

**Total: roughly 5–6 weeks** of work, plus the pilot.

## 5. Patient data and privacy

The phone and the cloud server will hold much more health data than today (address, diagnosis, allergies, clinical
findings). Before Phase 1 goes live:
- the hospital's data-protection / IT approval of the server host and region (already required for today's app);
- send only what the visit needs, only to the assigned clinician, only for the next days;
- keep the existing protections (PIN with lockout, HTTPS only, sessions expire, each clinician sees only their own
  visits) and add encryption at rest on the server and remote wipe;
- location of the clinician (decision D4) only at the moments of Arrived / Ended, never tracked in between, and only if
  approved.

## 6. Decisions needed from you

| # | Question | Proposal |
| --- | --- | --- |
| D1 | Who counts as "admin" for corrections after the visit? | Admin only edits clinical data; Coordinator applies or returns reports |
| D2 | Which clinical fields per service? | The minimum list in Phase 3, reviewed by the nursing and physio leads |
| D3 | Where does the consumables list come from? | A list you provide (Excel), with prices if they are billed |
| D4 | Record the phone's location at Arrived / Ended as proof of visit? | Yes, only at those two moments, with staff informed |
| D5 | Do added procedures / consumables change the bill automatically? | Shown to the coordinator as a suggested new amount; they confirm |
| D6 | May a clinician add a note after Visit ended (e.g. forgot something)? | No edits; an "addendum" note that does not change the record, visible as added later |
| D7 | Patient signature on the phone at the end? | Optional; later phase |

## 7. Risks

- **Sign-in is off today**: "only admins can edit" cannot be enforced until Phase 4 switches it on.
- **Phone clocks can be wrong**: keep both the phone time and the server time for each step; show the server time
  when they differ by more than 5 minutes.
- **No signal at the patient's home**: everything works offline and sends later; the desktop shows "waiting for the
  phone" until then.
- **More data on the cloud server**: covered by section 5; do not go live without the approval.

## 8. Testing

- Server tests: order of steps, lock after end, a clinician can never read or change another clinician's visit,
  resent events are accepted once.
- Desktop tests: send-on-assign, apply copies every field, admin-only edit with audit, Arabic labels.
- End to end on two real phones (Android and iPhone), including flight mode during the visit.
