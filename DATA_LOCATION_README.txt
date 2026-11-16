Home Care Portal — Application Data Storage
=============================================
All application data (SQLite database, automated backups, Edge WebView2 profile,
master catalogs, and clinical logs) has been consolidated into ONE single canonical location:

  C:\Antigravity\HomeCarePortal\data\
  (also directly accessible via the junction: C:\Antigravity\data\)

Files in data/:
- alexandria_care.db    : Single live master SQLite database
- sgh_staff_master.json : SGH Master Staff directory (1,062 clinicians)
- validated_hc_seed.json: Validated Home Care 2026 catalog & baseline seed
- sample_process.json   : JCI Clinical Process blueprint
- backups/              : All automated and 1-click database snapshots
- app_storage/          : Edge WebView2 user cache and local storage
- logs/                 : Runtime logs (home_care_portal.log)
- exports/              : Generated patient statements and audit spreadsheets
