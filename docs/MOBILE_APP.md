# Clinician phone app — how it works and how to set it up

## What it is
- **Phone app** (web app, any Android or iPhone, no app store): a clinician signs in with their **staff ID and PIN**,
  sees their own visits (today, upcoming, the last 3 days), and writes the visit report at the patient's home:
  Done / Not done (with reason), arrival and finish time, procedures done, vital signs, payment method, amount
  collected, receipt number, notes. It works **without signal**: reports wait on the phone and are sent when there is
  a connection. Arabic and English.
- **Cloud server** (`mobile_server/`): relays between the phones and the desktop. It stores only the clinicians'
  upcoming visits and the reports not yet collected by the desktop; collected reports are deleted after 7 days.
- **Desktop app** (system of record): Settings & Tools > **Mobile app**. Gives PINs, sends visits, and collects reports
  into a **Phone reports** inbox. **Nothing a phone sends changes a visit until a coordinator clicks
  "Apply to the visit"** (or "Reject…"). Applying marks the visit Done (receipt, payment, amount, visit time, a
  "[Phone report]" line in the notes) or Not done (reason), exactly as if done on the desktop, and is audited.
  The desktop syncs every 5 minutes while it is open, or with "Sync now". The bell shows waiting reports.

## Data protection (decide before going live)
The server holds, for the next days only: patient name (English / Arabic), hospital PIN, mobile number, district,
service, visit time, coordinator notes; and the reports. Using a cloud host means this data is stored by a third
party: **get the hospital's data-protection / IT approval and choose a host and region they accept** (for example
the hospital's own Azure or AWS account, or a server inside the hospital reachable over VPN).
Built-in protections: HTTPS only (the desktop refuses a non-https address); PINs never stored in clear (salted
PBKDF2, 200,000 rounds; the desktop sends only the hash); 5 wrong PINs lock that staff ID, and 20 lock that network address, for 15 minutes (set
`FORWARDED_ALLOW_IPS=*` behind the host's HTTPS proxy, as the Dockerfile does); a phone
session lasts 14 hours; a clinician sees and reports only their own visits; turning phone access off in the desktop
signs that clinician out at the next sync; the desktop key is kept encrypted for its Windows account (DPAPI); the
server keeps only the key's SHA-256; strict browser security headers; signing out wipes the phone's copy.

## Setting up the server (once, by IT)
1. Create an app on a container host that gives HTTPS and a persistent disk (Azure App Service / Container Apps,
   AWS App Runner + EFS, Render, Railway, or a hospital VM behind a reverse proxy with a certificate).
2. Build and run `mobile_server/` (Dockerfile included) — or without Docker: `pip install -r requirements.txt` then
   `uvicorn app:app --host 0.0.0.0 --port 8080 --proxy-headers`.
3. Settings (environment variables):
   - `MOBILE_DB=/data/mobile.db` on the persistent disk;
   - `DESK_KEY_SHA256=<fingerprint>` — from the desktop (step 5);
   - `REPORT_KEEP_DAYS=7` (optional).
4. Check `https://<your-address>/api/health` answers `{"ok": true}`.

## Connecting the desktop (once, by an administrator)
5. Settings & Tools > Mobile app: enter the server address (https://…), Save, then **Create desktop key…**: give the
   fingerprint shown to IT for `DESK_KEY_SHA256` (step 3) and restart the server.
6. Click **Sync now** — "Synced at …" means the link works.

## Giving a clinician access
7. Mobile app tab > Phone access: select the clinician (everyone with visits in Arrangement is listed) >
   **Set PIN…** (6-8 digits; PINs given before 2026-11-30 may be 4 digits and still work, so give those staff a new one). Tell them their staff ID, the PIN and the address. It takes effect at the next sync.
8. On the phone: open the address in Chrome (Android) or Safari (iPhone), sign in, then "Add to Home screen".
9. **Turn off** removes access (lost phone, staff leaving); a new PIN replaces the old one.

## Daily use
- Coordinator: arrange visits as usual (clinician + date/time). They reach that clinician's phone within 5 minutes.
- Clinician: open the visit, tap Done / Not done, fill the report, **Save report**. "Waiting to send" turns into
  "Reported" once it reaches the server.
- Coordinator: bell > "phone report(s) waiting", or Mobile app tab > select > **Apply to the visit**. If the desktop
  says something is missing (for example the patient still has a temporary WA- PIN, or the receipt number is already
  used), open the request, fix it, then apply again.

## Testing it locally
`tests.test_native_ui` (test 04zg) runs the real server in-process with the desktop sync and a simulated phone. For a
look in a browser, run the server with uvicorn on localhost (http is accepted only for localhost).
