# Clean-Machine Windows Verification Checklist (No Python Installed)

1. **Install**: Run `HomeCarePortal_Setup_2.0.0.exe` on a clean Windows 10/11 PC (without Python). Confirm installation under `C:\Program Files\SGH Home Care Portal\HomeCarePortal.exe` and shortcuts on Start Menu / Desktop.
2. **First Run & User Data Location**: Launch from Start Menu. Verify splash screen appears, login overlay prompts for credentials, and data is created in `%APPDATA%\SaudiGermanHospital\HomeCarePortal\data\alexandria_care.db` (never inside `Program Files`).
3. **Migration of Existing DB**: Copy a legacy `alexandria_care.db` (with `physio_*` tables) into `%APPDATA%\SaudiGermanHospital\HomeCarePortal\data\`, restart the app, and confirm `clinical_visits`, `clinical_patients`, `clinical_staff`, and `clinical_settings` are populated with zero row loss.
4. **Encrypted Backup & Validated Restore**: Sign in as `Admin`, open **Settings & Tools -> Backup DB**, confirm `.db.enc` is created in `backups/`, and test **Restore** with validation.
5. **Auto-Update & Rollback**: Point update manifest to a test package with valid SHA-256 (and one with invalid SHA-256 to confirm rejection).
6. **Uninstall**: Run **Apps & Features -> Home Care Portal -> Uninstall**. Confirm `Program Files\SGH Home Care Portal` is removed while `%APPDATA%\SaudiGermanHospital\HomeCarePortal\data` patient backups remain preserved.
