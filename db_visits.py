"""Home Care clinical visits, patients, staff, and Excel import/validation."""

import json
import os
import re
import sqlite3
import time
from typing import Any

from db_core import backup_database, get_connection, log_audit_event, sync_visit_to_request, is_receipt_conflict, DATA_DIR, BUNDLE_DIR

# ---------------- HOME CARE MULTI-SERVICE CLINICAL VISITS ENGINE (ALL 8 SERVICES) ----------------

HOMECARE_SERVICES: dict[str, dict[str, Any]] = {
    "physio": {
        "id": "physio",
        "name": "Physical Therapy & Rehab",
        "short_name": "Physical Therapy",
        "icon": "🏃",
        "doctor_label": "Physiotherapist",
        "doctor_plural": "Physiotherapists",
        "session_label": "Physiotherapy Session",
        "default_target": 10,
        "default_interval_days": 2,
        "preset_chips": ["+ Lumbar Spine", "+ Knee Rehab", "+ Cervical", "+ TENS & Mobilization"],
        "color": "#28a848",
    },
    "nursing": {
        "id": "nursing",
        "name": "Home Nursing Services",
        "short_name": "Nursing Services",
        "icon": "💉",
        "doctor_label": "Home Care Nurse",
        "doctor_plural": "Home Care Nurses",
        "session_label": "Nursing Visit",
        "default_target": 12,
        "default_interval_days": 2,
        "preset_chips": ["+ Wound Dressing", "+ IV Infusion", "+ Vital Signs", "+ Catheter Care"],
        "color": "#10a0d8",
    },
    "extended": {
        "id": "extended",
        "name": "Extended Care (Shifts & Packages)",
        "short_name": "Extended Care",
        "icon": "🛏️",
        "doctor_label": "Shift Nurse / Nurse Aid",
        "doctor_plural": "Shift Nurses & Nurse Aids",
        "session_label": "Extended Care Shift",
        "default_target": 28,
        "default_interval_days": 1,
        "preset_chips": ["+ Nurse 12H Shift", "+ Nurse Aid 8H", "+ 24H Care", "+ 4-Week Package"],
        "color": "#0d9488",
    },
    "doctor": {
        "id": "doctor",
        "name": "Home Physician Visits",
        "short_name": "Physician Visits",
        "icon": "👨‍⚕️",
        "doctor_label": "Attending Physician",
        "doctor_plural": "Home Physicians",
        "session_label": "Physician Consultation",
        "default_target": 4,
        "default_interval_days": 7,
        "preset_chips": ["+ Chronic Disease Review", "+ HTN & Diabetes", "+ Medication Adjustment", "+ Full Physical Exam"],
        "color": "#6366f1",
    },
    "lab": {
        "id": "lab",
        "name": "Home Lab & Diagnostics",
        "short_name": "Lab & Diagnostics",
        "icon": "🧪",
        "doctor_label": "Phlebotomist / Tech",
        "doctor_plural": "Phlebotomists & Lab Techs",
        "session_label": "Diagnostic Sampling",
        "default_target": 6,
        "default_interval_days": 7,
        "preset_chips": ["+ Venipuncture CBC/INR", "+ Bedside Glucose", "+ Urine Analysis", "+ Mobile 12-lead ECG"],
        "color": "#0c87b8",
    },
    "radiology": {
        "id": "radiology",
        "name": "Home Radiology & Imaging",
        "short_name": "Radiology & Imaging",
        "icon": "🩻",
        "doctor_label": "Radiology Specialist / Tech",
        "doctor_plural": "Radiology Specialists & Techs",
        "session_label": "Radiology & Imaging Study",
        "default_target": 2,
        "default_interval_days": 7,
        "preset_chips": ["+ Portable X-Ray One View", "+ Ultrasound Scan", "+ Doppler Study", "+ Bedside Echocardiography"],
        "color": "#8b5cf6",
    },
    "emergency": {
        "id": "emergency",
        "name": "Emergency Transfer & Triage",
        "short_name": "Emergency Transfer",
        "icon": "🚨",
        "doctor_label": "Paramedic / Triage Lead",
        "doctor_plural": "Paramedics & Triage Leads",
        "session_label": "Emergency Triage & Transfer",
        "default_target": 2,
        "default_interval_days": 1,
        "preset_chips": ["+ SGH Alex West Admission", "+ Mobile ICU Dispatched", "+ Red-Flag Vitals Alert", "+ Direct ER Handover"],
        "color": "#dc2626",
    },
}

INITIAL_STAFF_BY_SERVICE: dict[str, list[tuple[str, str, str]]] = {
    "physio": [
        ("100166", "Mohamed Mostafa Sidky Mahmoud", "Senior Physiotherapy specialist"),
        ("100224", "Yasser Abdelhamid Mohamed Shams El Dien", "Head of Physiotherapy"),
        ("100255", "Hager Mahmoud Kasem Abdel Naby", "Senior physiotherapist"),
        ("100688", "Aliaa Samy Abdel Latif Essawy", "Sr. Physiotherapist"),
        ("100773", "Seif El Dien Atef Sayed Ahmed Abdel Majeed", "Senior Physiotherapy"),
        ("101108", "Mayar Reda Manosur Ahmed", "Trainer"),
        ("101113", "Marwan Magdy Ibrahim Abdelmawgoud", "Physiotherapist"),
        ("101375", "Amira Ahmed Mostafa Ahmed", "Physiotherapist"),
        ("101621", "Salma Medhat Abdelaziz Mohamed", "Physiotherapist"),
        ("300040", "Ahmed Mostafa Abdelshahed Abdellatif", "Physiotherapist Intern"),
    ],
    "nursing": [
        ("101631", "Ammar Atef Abdelmajeed Mohamed", "Home Care Administrative Supervisor"),
        ("101017", "Remon Wagdy Fadel Gergous", "Staff Nurse"),
        ("101038", "Mostafa Ibrahim Mahmoud Mostafa", "Staff Nurse"),
        ("101528", "Nada Ali Fathy Ameen", "Staff Nurse"),
        ("101529", "Dina Kamel Abdelrazeq Alhammady", "Staff Nurse"),
        ("101544", "Mohamed Hamdy Sakr Abdelrazek", "Staff Nurse"),
        ("101574", "Esraa Ibrahim Elsayed Rostom", "Staff Nurse"),
        ("101582", "Mayar Mohamed Elsayed Ismaeil", "Staff Nurse"),
        ("101521", "Samiha Abdelaziz Ismail Abdelaziz", "Inpatient Clerk"),
    ],
    "doctor": [
        ("100361", "Mohamed Lotfy Mohamed Abou Agwa Amer", "Associate Consultant"),
        ("101497", "Ahmed Salah Mohamed Mohamed", "Associate Consultant"),
        ("100235", "Mahmoud Mohamed Mahmoud Hamd Allah", "Specialist"),
        ("100741", "Mostafa Mamdouh Mohamed Metwally", "Resident"),
    ],
    "lab": [
        ("100608", "Alaa Hassan Ahmed Oraby", "Specialist"),
        ("600027", "Walid Farid Mohamed Ahmed", "Registrar"),
    ],
    "radiology": [
        ("100141", "Aya Abdo Mohamed Abdel Moaty Badr", "Senior Technologist"),
        ("100144", "Ismail Said Ismail Abdo", "Senior Technologist"),
        ("100145", "Mohamed Ahmed Ahmed Elmarasy", "Senior Technologist"),
        ("100147", "Mohamed Ahmed Mohamed Ibrahim Desouki", "Senior Technologist"),
        ("100152", "Abdel Monaim Gamal Abdel Satar Hewidy", "Senior Technologist"),
        ("100227", "Ahmed Saad Fathy Youssief Ali", "Senior Technologist"),
    ],
    "emergency": [
        ("100338", "Alaa Shaaban Abdelshafy Mohamed", "Staff Nurse"),
        ("100544", "Walid Emad Hamdy Ahmed", "Ambulance Driver"),
        ("101288", "Mohamed Alaa Ahmed Taha Shehata", "Staff Nurse"),
    ],
}


_SERVICES_SEEDED = False


def _load_validated_hc_seed() -> dict[str, Any] | None:
    """Loads the pre-validated 5-workbook Home Care dataset (validated_hc_seed.json)."""
    candidates = [
        os.path.join(DATA_DIR, "validated_hc_seed.json"),
        os.path.join(BUNDLE_DIR, "validated_hc_seed.json"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "validated_hc_seed.json"),
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict) and data.get("visits"):
                    return data
            except Exception:
                pass
    # Deliberately no fallback to hc_data_validator's hard-coded Desktop workbooks:
    # startup must never silently import patient spreadsheets from the user's
    # Desktop (it turned the shipped demo DB into real patient data on this PC).
    # Excel data enters only through the explicit Excel Import tool.
    return None


def ensure_physio_seeded(force_reset: bool = False, service_type: str | None = None) -> None:
    """Seeds validated Excel clinical records (patients, staff, visits, and audit log) into SQLite."""
    global _SERVICES_SEEDED
    if _SERVICES_SEEDED and not force_reset:
        return

    from sgh_master_catalog import SGH_2026_PRICE_LIST, get_staff_master_dict

    seed_bundle = _load_validated_hc_seed()
    staff_master = get_staff_master_dict()
    conn = get_connection()
    with conn:
        migrated_row = conn.execute(
            "SELECT value FROM clinical_settings WHERE key = 'hc_excel_5files_v4_master2026'"
        ).fetchone()
        needs_excel_migration = seed_bundle is not None and (not migrated_row or migrated_row["value"] != "1")

        # Always keep 2026 Price List catalog and Master Staff table populated
        conn.executemany(
            """INSERT OR REPLACE INTO hc_service_catalog
               (code, name, cash_26, international_26, service_type, smart_name, included_visits, is_package, package_type,
                unit_rate_egp, category, arabic_name)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    str(item["code"]),
                    str(item["name"]),
                    float(item.get("cash_26") or 0),
                    float(item.get("international_26") or 0),
                    str(item.get("service_type") or "nursing"),
                    str(item.get("smart_name") or item["name"]),
                    int(item.get("included_visits") or 1),
                    1 if item.get("is_package") else 0,
                    str(item.get("package_type") or "Single Visit"),
                    float(item.get("unit_rate_egp") or item.get("cash_26") or 0),
                    str(item.get("category") or ""),
                    str(item.get("arabic_name") or ""),
                )
                for item in SGH_2026_PRICE_LIST
            ],
        )
        # The master file only ADDS staff and fills EMPTY fields. It used to "INSERT OR REPLACE" every row on every
        # start (wiping Arabic names and anything corrected through the Staff Excel import) and to delete everyone
        # outside three departments (removing staff added by the import). The parsed master is already filtered.
        if staff_master:
            conn.executemany(
                """INSERT INTO hc_staff_master
                   (id, name, position, section, department, service_type, arabic_name)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     name = CASE WHEN TRIM(COALESCE(hc_staff_master.name, '')) = '' THEN excluded.name ELSE hc_staff_master.name END,
                     position = CASE WHEN TRIM(COALESCE(hc_staff_master.position, '')) = '' THEN excluded.position ELSE hc_staff_master.position END,
                     section = CASE WHEN TRIM(COALESCE(hc_staff_master.section, '')) = '' THEN excluded.section ELSE hc_staff_master.section END,
                     department = CASE WHEN TRIM(COALESCE(hc_staff_master.department, '')) = '' THEN excluded.department ELSE hc_staff_master.department END,
                     service_type = CASE WHEN TRIM(COALESCE(hc_staff_master.service_type, '')) = '' THEN excluded.service_type ELSE hc_staff_master.service_type END,
                     arabic_name = CASE WHEN TRIM(COALESCE(hc_staff_master.arabic_name, '')) = '' THEN excluded.arabic_name ELSE hc_staff_master.arabic_name END""",
                [
                    (
                        str(s["id"]),
                        str(s["name"]),
                        str(s.get("position") or "Staff Member"),
                        str(s.get("section") or ""),
                        str(s.get("department") or ""),
                        str(s.get("service_type") or "nursing"),
                        str(s.get("arabic_name") or ""),
                    )
                    for s in staff_master.values()
                ],
            )

        if force_reset or needs_excel_migration:
            if force_reset and service_type and service_type in HOMECARE_SERVICES and not needs_excel_migration:
                conn.execute("DELETE FROM clinical_visits WHERE service_type = ?", (service_type,))
                conn.execute("DELETE FROM clinical_staff WHERE service_type = ?", (service_type,))
            else:
                conn.execute("DELETE FROM clinical_visits;")
                conn.execute("DELETE FROM clinical_staff;")
                conn.execute("DELETE FROM clinical_patients;")
                conn.execute("DELETE FROM homecare_patient_targets;")
                if force_reset:
                    conn.execute("DELETE FROM clinical_settings;")

        # Visits of a service this build does not know are never deleted (a newer build may have added the service,
        # e.g. Extended Care); only stale roster rows and targets are tidied.
        active_keys = tuple(HOMECARE_SERVICES.keys())
        placeholders = ",".join("?" for _ in active_keys)
        conn.execute(f"DELETE FROM clinical_staff WHERE service_type NOT IN ({placeholders})", active_keys)
        conn.execute(f"DELETE FROM homecare_patient_targets WHERE service_type NOT IN ({placeholders})", active_keys)

        now = time.time()
        # Seed patients/visits only on the one-time import or an explicit reset.
        # Previously any service with zero visits was refilled from the seed on every
        # start, resurrecting deleted visits and filling fresh installs with real data.
        if seed_bundle and (force_reset or needs_excel_migration):
            # 1. Seed Validated Excel Patients (18 canonical patients)
            pat_cnt = conn.execute("SELECT COUNT(*) FROM clinical_patients").fetchone()[0]
            if pat_cnt == 0:
                conn.executemany(
                    "INSERT OR REPLACE INTO clinical_patients (pin, name, target_sessions) VALUES (?, ?, ?)",
                    [
                        (str(p["pin"]), str(p["name"]), int(p.get("target_sessions") or 0))
                        for p in seed_bundle.get("patients", [])
                    ],
                )

            # 2. Seed Validated Excel Staff + Official SGH Roster Fallback
            target_services = (
                [service_type]
                if (force_reset and service_type and service_type in HOMECARE_SERVICES and not needs_excel_migration)
                else list(HOMECARE_SERVICES.keys())
            )
            doc_cnt_total = conn.execute("SELECT COUNT(*) FROM clinical_staff").fetchone()[0]
            if doc_cnt_total == 0 or force_reset or needs_excel_migration:
                excel_docs = [
                    (str(d["id"]), str(d["name"]), str(d["service_type"]), str(d.get("role_title") or "Clinician"))
                    for d in seed_bundle.get("doctors", [])
                    if str(d.get("service_type")) in target_services
                ]
                if excel_docs:
                    conn.executemany(
                        "INSERT OR REPLACE INTO clinical_staff (id, name, service_type, role_title) VALUES (?, ?, ?, ?)",
                        excel_docs,
                    )
                for roster_svc in ("physio", "emergency"):
                    if roster_svc in target_services and roster_svc in INITIAL_STAFF_BY_SERVICE:
                        conn.executemany(
                            "INSERT OR IGNORE INTO clinical_staff (id, name, service_type, role_title) VALUES (?, ?, ?, ?)",
                            [(sid, sname, roster_svc, srole) for (sid, sname, srole) in INITIAL_STAFF_BY_SERVICE[roster_svc]],
                        )

            # 3. Seed Validated Excel Visits (normalized against 2026 Price List & Sep-2026 Master File)
            for svc_id in target_services:
                svc_vis_cnt = conn.execute("SELECT COUNT(*) FROM clinical_visits WHERE service_type = ?", (svc_id,)).fetchone()[0]
                if svc_vis_cnt == 0:
                    svc_visits = [
                        (
                            str(v["patient_pin"]),
                            str(v["doctor_id"]),
                            str(v["visit_date"]),
                            str(v["next_visit_date"]),
                            str(v.get("notes") or ""),
                            now,
                            svc_id,
                            str(v.get("receipt_number") or ""),
                            str(v.get("service_code") or ""),
                            str(v.get("service_name") or ""),
                            float(v.get("amount") or 0),
                            str(v.get("payment_method") or "Cash"),
                            float(v.get("amount_paid") if v.get("amount_paid") is not None else (v.get("amount") or 0)),
                            float(v.get("remaining_amount") or 0),
                            str(v.get("duty_status") or "On Duty"),
                        )
                        for v in seed_bundle.get("visits", [])
                        if str(v.get("service_type")) == svc_id
                    ]
                    if svc_visits:
                        conn.executemany(
                            """INSERT INTO clinical_visits 
                               (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status) 
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            svc_visits,
                        )

            # Persist Pre-Ingestion Audit Report & migration marker
            audit_payload = {
                "summary": seed_bundle.get("summary", {}),
                "issues": seed_bundle.get("issues", []),
            }
            conn.execute(
                "INSERT OR REPLACE INTO clinical_settings (key, value) VALUES ('latest_excel_audit_report', ?)",
                (json.dumps(audit_payload, ensure_ascii=False),),
            )
            conn.execute(
                "INSERT OR REPLACE INTO clinical_settings (key, value) VALUES ('hc_excel_5files_v4_master2026', '1')"
            )
        elif not seed_bundle:
            # Without a validated seed, only the staff directory is pre-filled.
            # No patients or visits are ever invented: a fresh install starts empty.
            for svc_id, staff_list in INITIAL_STAFF_BY_SERVICE.items():
                if service_type and service_type != svc_id and force_reset:
                    continue
                svc_staff_cnt = conn.execute("SELECT COUNT(*) FROM clinical_staff WHERE service_type = ?", (svc_id,)).fetchone()[0]
                if svc_staff_cnt == 0:
                    conn.executemany(
                        "INSERT OR REPLACE INTO clinical_staff (id, name, service_type, role_title) VALUES (?, ?, ?, ?)",
                        [(sid, sname, svc_id, srole) for (sid, sname, srole) in staff_list],
                    )

        # 4. Seed Default Targets in Settings
        for svc_id, svc_info in HOMECARE_SERVICES.items():
            tgt_key = f"default_session_target_{svc_id}"
            def_tgt = conn.execute("SELECT value FROM clinical_settings WHERE key = ?", (tgt_key,)).fetchone()
            if not def_tgt:
                conn.execute(
                    "INSERT OR REPLACE INTO clinical_settings (key, value) VALUES (?, ?)",
                    (tgt_key, str(svc_info["default_target"])),
                )
        # Physio backward compatibility key
        def_physio = conn.execute("SELECT value FROM clinical_settings WHERE key = 'default_session_target'").fetchone()
        if not def_physio:
            conn.execute("INSERT OR REPLACE INTO clinical_settings (key, value) VALUES ('default_session_target', '10')")

    conn.close()
    if not service_type or service_type == "all":
        _SERVICES_SEEDED = True


def get_physio_data(service_type: str = "physio", conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Returns staff, patients, visits, targets, and summary metrics for a service (or all services)."""
    ensure_physio_seeded(force_reset=False)
    own_conn = conn is None
    if own_conn:
        conn = get_connection()

    valid_service = service_type if (service_type in HOMECARE_SERVICES or service_type == "all") else "physio"

    # Multi-service summary counts for home cards
    summary_rows = conn.execute("""
        SELECT service_type, COUNT(id) as visit_count, COUNT(DISTINCT patient_pin) as patient_count 
        FROM clinical_visits 
        GROUP BY service_type
    """).fetchall()
    summary: dict[str, dict[str, int]] = {k: {"visits": 0, "patients": 0} for k in HOMECARE_SERVICES}
    for r in summary_rows:
        st = str(r["service_type"] or "physio")
        if st in summary:
            summary[st] = {"visits": int(r["visit_count"]), "patients": int(r["patient_count"])}

    # Fetch Doctors / Staff (include cross-service clinicians who performed visits in valid_service)
    active_keys = tuple(HOMECARE_SERVICES.keys())
    active_ph = ",".join("?" for _ in active_keys)
    if valid_service == "all":
        doc_rows = conn.execute(
            f"SELECT id, name, service_type, role_title FROM clinical_staff WHERE service_type IN ({active_ph}) ORDER BY service_type ASC, id ASC",
            active_keys,
        ).fetchall()
    else:
        doc_rows = conn.execute(
            """
            SELECT id, name, service_type, role_title
            FROM clinical_staff
            WHERE service_type = ?
               OR id IN (SELECT DISTINCT doctor_id FROM clinical_visits WHERE service_type = ?)
            ORDER BY id ASC
            """,
            (valid_service, valid_service),
        ).fetchall()

    doctors = [
        {
            "id": str(r["id"]),
            "name": str(r["name"]),
            "service_type": str(r["service_type"] or valid_service),
            "role_title": str(r["role_title"] or "Clinician"),
        }
        for r in doc_rows
    ]

    # Fetch Patients
    patients_rows = conn.execute("SELECT * FROM clinical_patients ORDER BY rowid ASC").fetchall()
    patients = [
        {
            "pin": str(r["pin"]),
            "name": str(r["name"]),
            "name_ar": str(r["name_ar"] or "") if "name_ar" in r.keys() else "",
            "phone": str(r["phone"] or "") if "phone" in r.keys() else "",
            "district": str(r["district"] or "") if "district" in r.keys() else "",
            "target_sessions": int(r["target_sessions"] or 0) if "target_sessions" in r.keys() else 0,
        }
        for r in patients_rows
    ]

    # Patient Targets for this service
    target_rows = conn.execute("SELECT patient_pin, target_sessions FROM homecare_patient_targets WHERE service_type = ?", (valid_service,)).fetchall()
    patient_targets: dict[str, int] = {str(r["patient_pin"]): int(r["target_sessions"]) for r in target_rows if r["target_sessions"] > 0}

    # Backward compatibility for physio
    if valid_service == "physio":
        for r in patients_rows:
            if r["target_sessions"] and int(r["target_sessions"]) > 0 and str(r["pin"]) not in patient_targets:
                patient_targets[str(r["pin"])] = int(r["target_sessions"])

    # Fetch Visits
    if valid_service == "all":
        vis_rows = conn.execute(f"""
            SELECT id, patient_pin, doctor_id, visit_date, next_visit_date, notes, service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status, package_id, package_seq, package_total_sessions, additional_staff_ids
            FROM clinical_visits 
            WHERE service_type IN ({active_ph})
            ORDER BY visit_date ASC, id ASC
        """, active_keys).fetchall()
    else:
        vis_rows = conn.execute("""
            SELECT id, patient_pin, doctor_id, visit_date, next_visit_date, notes, service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status, package_id, package_seq, package_total_sessions, additional_staff_ids
            FROM clinical_visits 
            WHERE service_type = ? 
            ORDER BY visit_date ASC, id ASC
        """, (valid_service,)).fetchall()

    from sgh_master_catalog import SGH_2026_PRICE_LIST, get_staff_master_dict, resolve_2026_service

    # Build staff lookup for resolving additional_staff_ids
    staff_lookup: dict[str, dict[str, str]] = {}
    for d in doctors:
        staff_lookup[str(d["id"]).strip()] = {
            "id": str(d["id"]).strip(),
            "name": str(d["name"]).strip(),
            "position": str(d.get("role_title") or "Clinician"),
        }
    for sm_id, sm_rec in get_staff_master_dict().items():
        sid = str(sm_id).strip()
        if sid not in staff_lookup:
            staff_lookup[sid] = {
                "id": sid,
                "name": str(sm_rec.get("name") or sid),
                "position": str(sm_rec.get("position") or "Clinician"),
            }

    # Precompute package completion & remaining counts by package_id and per patient
    pkg_stats: dict[str, dict[str, int]] = {}
    patient_pkg_ids: dict[str, set[str]] = {}
    for pk_row in conn.execute("""
        SELECT patient_pin, package_id, COUNT(*) AS done_cnt, MAX(package_total_sessions) AS tot_cnt
        FROM clinical_visits
        WHERE package_id IS NOT NULL AND TRIM(package_id) != ''
        GROUP BY patient_pin, package_id
    """).fetchall():
        ppin = str(pk_row["patient_pin"] or "").strip()
        pid = str(pk_row["package_id"]).strip()
        done_c = int(pk_row["done_cnt"] or 0)
        tot_c = max(done_c, int(pk_row["tot_cnt"] or 1))
        pkg_stats[pid] = {
            "done": done_c,
            "total": tot_c,
            "remaining": max(0, tot_c - done_c),
        }
        if ppin:
            patient_pkg_ids.setdefault(ppin, set()).add(pid)

    for p_obj in patients:
        pids = patient_pkg_ids.get(p_obj["pin"], set())
        p_obj["total_packages_count"] = len(pids)
        p_obj["packages_done_count"] = sum(1 for pid in pids if pkg_stats.get(pid, {}).get("remaining", 1) == 0)
        p_obj["packages_remaining_sessions"] = sum(pkg_stats.get(pid, {}).get("remaining", 0) for pid in pids)

    visits = []
    for r in vis_rows:
        amt_val = float(r["amount"] or 0)
        paid_val = float(r["amount_paid"] if r["amount_paid"] is not None else amt_val)
        rem_val = max(0.0, round(amt_val - paid_val, 2))
        code_val = str(r["service_code"] or "").strip()
        sname_val = str(r["service_name"] or "").strip()
        smart_meta = resolve_2026_service(code_val, sname_val)
        pkg_id = str(r["package_id"] or "").strip() if "package_id" in r.keys() else ""
        pkg_seq = int(r["package_seq"] or 0) if "package_seq" in r.keys() else 0
        pkg_tot = int(r["package_total_sessions"] or smart_meta.get("included_visits") or 1) if "package_total_sessions" in r.keys() else int(smart_meta.get("included_visits") or 1)
        pstat = pkg_stats.get(pkg_id)
        pkg_done = pstat["done"] if pstat else (1 if pkg_tot > 1 else 0)
        pkg_rem = pstat["remaining"] if pstat else max(0, pkg_tot - pkg_done)

        raw_add = r["additional_staff_ids"] if "additional_staff_ids" in r.keys() else None
        add_ids: list[str] = []
        if raw_add:
            try:
                parsed_add = json.loads(raw_add) if isinstance(raw_add, str) else list(raw_add)
                add_ids = [str(x).strip() for x in parsed_add if str(x).strip() and str(x).strip() != str(r["doctor_id"]).strip()]
            except Exception:
                add_ids = []
        add_staff = [staff_lookup.get(aid, {"id": aid, "name": aid, "position": "Clinician"}) for aid in add_ids]

        visits.append({
            "id": int(r["id"]),
            "patient_pin": str(r["patient_pin"]),
            "doctor_id": str(r["doctor_id"]),
            "additional_staff_ids": add_ids,
            "additional_staff": add_staff,
            "visit_date": str(r["visit_date"]),
            "next_visit_date": str(r["next_visit_date"]),
            "receipt_number": str(r["receipt_number"] or ""),
            "service_code": code_val,
            "service_name": sname_val or smart_meta.get("name", ""),
            "smart_name": smart_meta.get("smart_name") or sname_val or smart_meta.get("name", ""),
            "included_visits": int(smart_meta.get("included_visits") or 1),
            "is_package": bool(smart_meta.get("is_package", False) or pkg_id),
            "package_type": str(smart_meta.get("package_type") or "Single Visit"),
            "package_id": pkg_id,
            "package_seq": pkg_seq,
            "package_total_sessions": pkg_tot,
            "package_done_sessions": pkg_done,
            "package_remaining_sessions": pkg_rem,
            "unit_rate_egp": float(smart_meta.get("unit_rate_egp") or amt_val),
            "amount": amt_val,
            "payment_method": str(r["payment_method"] or "Cash"),
            "amount_paid": paid_val,
            "remaining_amount": rem_val,
            "duty_status": str(r["duty_status"] or "On Duty"),
            "notes": str(r["notes"] or ""),
            "service_type": str(r["service_type"] or valid_service),
        })

    # Fetch 2026 Price List Service Catalog & Sep-2026 Staff Master
    service_catalog = SGH_2026_PRICE_LIST
    staff_master_list = list(get_staff_master_dict().values())

    # Default Target
    tgt_key = f"default_session_target_{valid_service}" if valid_service != "all" else "default_session_target_physio"
    tgt_row = conn.execute("SELECT value FROM clinical_settings WHERE key = ?", (tgt_key,)).fetchone()
    if not tgt_row and valid_service == "physio":
        tgt_row = conn.execute("SELECT value FROM clinical_settings WHERE key = 'default_session_target'").fetchone()

    fallback_tgt = HOMECARE_SERVICES.get(valid_service, {}).get("default_target", 10)
    default_target = int(tgt_row["value"]) if tgt_row and str(tgt_row["value"]).isdigit() else fallback_tgt

    audit_summary: dict[str, Any] = {}
    try:
        ar_row = conn.execute("SELECT value FROM clinical_settings WHERE key = 'latest_excel_audit_report'").fetchone()
        if ar_row and ar_row["value"]:
            parsed_ar = json.loads(ar_row["value"])
            if isinstance(parsed_ar, dict):
                audit_summary = parsed_ar.get("summary", {})
    except Exception:
        pass

    if own_conn:
        conn.close()

    service_info = HOMECARE_SERVICES.get(valid_service, HOMECARE_SERVICES["physio"])

    return {
        "status": "success",
        "service_type": valid_service,
        "service_info": service_info,
        "services": list(HOMECARE_SERVICES.values()),
        "services_summary": summary,
        "doctors": doctors,
        "patients": patients,
        "visits": visits,
        "service_catalog": service_catalog,
        "staff_master": staff_master_list,
        "default_target": default_target,
        "patient_targets": patient_targets,
        "audit_summary": audit_summary,
    }


DEFAULT_SGH_CODE_BY_SERVICE: dict[str, tuple[str, str]] = {
    "physio": ("EGHOC-0127", "HOME CARE PHYSIOTHERAPY ONE SESSION"),
    "nursing": ("EGHOC-0089", "HOME CARE SHORT NURSE CARE (2HRS)"),
    "extended": ("EGHOC-0093", "HOME CARE NURSING SHIFT 12 HOURS"),
    "doctor": ("EGHOC-0024", "HOME CARE SPECIALIST FOLLOW UP"),
    "lab": ("EGHOC-0046", "HOME CARE LAB SAMPLING FOR NEAR AREAS UP TO 5 KM"),
    "radiology": ("EGHOC-0155", "HOME CARE PORTAL XRAY ONE VIEW"),
    "emergency": ("EGHOC-0049", "HOME CARE ICU NURSING SHIFT 24 HOURS"),
}


def _normalize_additional_staff_json(
    additional_staff_ids: list[str] | str | None,
    primary_doctor_id: str = "",
) -> str:
    """Normalize optional co-performer IDs into a JSON array string excluding primary_doctor_id."""
    if not additional_staff_ids:
        return "[]"
    if isinstance(additional_staff_ids, str):
        s = additional_staff_ids.strip()
        if not s:
            return "[]"
        try:
            parsed = json.loads(s)
            items = parsed if isinstance(parsed, list) else [s]
        except Exception:
            items = [x.strip() for x in s.split(",") if x.strip()]
    else:
        items = list(additional_staff_ids)
    prim = str(primary_doctor_id or "").strip()
    cleaned = []
    seen = set()
    for item in items:
        sid = str(item or "").strip()
        if sid and sid != prim and sid not in seen:
            seen.add(sid)
            cleaned.append(sid)
    return json.dumps(cleaned)


def add_physio_visit(
    patient_pin: str,
    doctor_id: str,
    visit_date: str,
    next_visit_date: str,
    notes: str = "",
    service_type: str = "physio",
    receipt_number: str = "",
    service_code: str = "",
    service_name: str = "",
    amount: float = 0.0,
    duty_status: str = "On Duty",
    payment_method: str = "Cash",
    amount_paid: float | None = None,
    auto_generate_multi_visits: bool = False,
    start_date: str = "",
    end_date: str = "",
    date_interval_days: int = 2,
    multi_visit_dates: list[str] | None = None,
    tariff_allocation: str = "unit_rate",
    additional_staff_ids: list[str] | str | None = None,
) -> dict[str, Any]:
    """Inserts one or multiple scheduled clinical visits into SQLite for any of the Home Care services."""
    ensure_physio_seeded(force_reset=False)
    from sgh_master_catalog import SGH_2026_PRICE_LIST_BY_CODE, get_staff_master_dict

    st = service_type if service_type in HOMECARE_SERVICES else "physio"
    default_note = HOMECARE_SERVICES[st]["session_label"]
    def_code, def_sname = DEFAULT_SGH_CODE_BY_SERVICE.get(st, ("EGHOC-0127", default_note))
    clean_scode = str(service_code or "").strip().upper() or def_code
    cat_entry = SGH_2026_PRICE_LIST_BY_CODE.get(clean_scode)

    clean_sname = str(service_name or "").strip() or (cat_entry.get("smart_name", cat_entry["name"]) if cat_entry else def_sname)
    clean_notes = str(notes or clean_sname or default_note).strip()
    clean_status = str(duty_status or "On Duty").strip() or "On Duty"
    clean_pay_method = str(payment_method or "Cash").strip() or "Cash"

    try:
        clean_amt = max(0.0, float(amount)) if (amount is not None and str(amount).strip() != "") else 0.0
    except (TypeError, ValueError):
        clean_amt = 0.0
    if clean_amt <= 0 and cat_entry:
        clean_amt = float(cat_entry["cash_26"])

    if amount_paid is not None and str(amount_paid).strip() != "":
        try:
            clean_paid = max(0.0, float(amount_paid))
        except (TypeError, ValueError):
            clean_paid = clean_amt
    else:
        clean_paid = clean_amt
    clean_rem = max(0.0, round(clean_amt - clean_paid, 2))

    clean_doc_id = str(doctor_id).strip()
    staff_master = get_staff_master_dict()

    inc_visits = int(cat_entry.get("included_visits", 1)) if cat_entry else 1
    should_multi = bool(auto_generate_multi_visits and inc_visits > 1)

    import datetime as _dt

    conn = get_connection()
    with conn:
        if clean_doc_id in staff_master:
            sm = staff_master[clean_doc_id]
            conn.execute(
                "INSERT OR IGNORE INTO clinical_staff (id, name, service_type, role_title) VALUES (?, ?, ?, ?)",
                (clean_doc_id, sm["name"], st, sm["position"]),
            )

        if should_multi:
            # 1. Resolve explicit or computed schedule dates
            if multi_visit_dates and len(multi_visit_dates) >= inc_visits:
                dates = [str(d).strip() for d in multi_visit_dates[:inc_visits] if str(d).strip()]
            else:
                s_iso = (start_date or visit_date or _dt.date.today().isoformat()).strip()
                try:
                    d_start = _dt.date.fromisoformat(s_iso)
                except Exception:
                    d_start = _dt.date.today()

                interval = max(1, int(date_interval_days or 2))
                if end_date and not date_interval_days:
                    try:
                        d_end = _dt.date.fromisoformat(end_date.strip())
                        tot_days = max(1, (d_end - d_start).days)
                        interval = max(1, round(tot_days / max(1, inc_visits - 1)))
                    except Exception:
                        pass
                dates = [(d_start + _dt.timedelta(days=i * interval)).isoformat() for i in range(inc_visits)]

            # 2. Tariff distribution across visits
            is_unit_rate = (tariff_allocation != "first_visit_full")
            if is_unit_rate:
                unit_amt = round(clean_amt / inc_visits, 2)
                unit_paid = round(clean_paid / inc_visits, 2) if clean_paid > 0 else 0.0
            else:
                unit_amt = 0.0
                unit_paid = 0.0

            created_ids: list[int] = []
            pkg_id = f"PKG-{str(patient_pin).strip()}-{clean_scode.replace('-', '')}-{int(time.time())}"
            for i, cur_dt in enumerate(dates):
                if is_unit_rate:
                    if i == inc_visits - 1:
                        v_amt = round(clean_amt - unit_amt * (inc_visits - 1), 2)
                        v_paid = round(clean_paid - unit_paid * (inc_visits - 1), 2) if clean_paid > 0 else 0.0
                    else:
                        v_amt = unit_amt
                        v_paid = unit_paid
                    v_rem = max(0.0, round(v_amt - v_paid, 2))
                    v_pay_method = clean_pay_method if i == 0 else "Package (Prepaid)"
                else:
                    if i == 0:
                        v_amt = clean_amt
                        v_paid = clean_paid
                        v_rem = clean_rem
                        v_pay_method = clean_pay_method
                    else:
                        v_amt = 0.0
                        v_paid = 0.0
                        v_rem = 0.0
                        v_pay_method = "Package (Prepaid)"

                # Next scheduled date
                if i + 1 < len(dates):
                    nxt_dt = dates[i + 1]
                else:
                    try:
                        nxt_dt = (_dt.date.fromisoformat(cur_dt) + _dt.timedelta(days=interval)).isoformat()
                    except Exception:
                        nxt_dt = cur_dt

                v_note = f"Session {i + 1} of {inc_visits} \u2022 {clean_notes}"
                v_duty = clean_status if i == 0 else "Scheduled"

                cur = conn.execute(
                    """
                    INSERT INTO clinical_visits
                    (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status, package_id, package_seq, package_total_sessions, package_total_amount, additional_staff_ids)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(patient_pin).strip(),
                        clean_doc_id,
                        cur_dt,
                        nxt_dt,
                        v_note,
                        time.time() + (i * 0.01),
                        st,
                        str(receipt_number or "").strip(),
                        clean_scode,
                        clean_sname,
                        v_amt,
                        v_pay_method,
                        v_paid,
                        v_rem,
                        v_duty,
                        pkg_id,
                        i + 1,
                        inc_visits,
                        clean_amt,
                        _normalize_additional_staff_json(additional_staff_ids, clean_doc_id),
                    ),
                )
                created_ids.append(cur.lastrowid)
                sync_visit_to_request(conn, cur.lastrowid)

            # Auto-align patient session target goal to match package
            conn.execute(
                "INSERT OR REPLACE INTO homecare_patient_targets (patient_pin, service_type, target_sessions) VALUES (?, ?, ?)",
                (str(patient_pin).strip(), st, inc_visits),
            )
            conn.execute(
                "UPDATE clinical_patients SET target_sessions = ? WHERE pin = ?",
                (inc_visits, str(patient_pin).strip()),
            )

            new_id = created_ids[0] if created_ids else None
            count_created = len(created_ids)
        else:
            # Single visit insertion
            cur = conn.execute(
                """
                INSERT INTO clinical_visits
                (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status, additional_staff_ids)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(patient_pin).strip(),
                    clean_doc_id,
                    str(visit_date).strip(),
                    str(next_visit_date).strip(),
                    clean_notes,
                    time.time(),
                    st,
                    str(receipt_number or "").strip(),
                    clean_scode,
                    clean_sname,
                    clean_amt,
                    clean_pay_method,
                    clean_paid,
                    clean_rem,
                    clean_status,
                    _normalize_additional_staff_json(additional_staff_ids, clean_doc_id),
                ),
            )
            new_id = cur.lastrowid
            sync_visit_to_request(conn, new_id)
            count_created = 1

    res = get_physio_data(service_type=st, conn=conn)
    conn.close()
    res["new_id"] = new_id
    res["id"] = new_id
    res["created_visits_count"] = count_created
    if should_multi:
        res["multi_visit_scheduled"] = True
        res["start_date"] = dates[0]
        res["end_date"] = dates[-1]
        res["included_visits"] = inc_visits
        res["message"] = f"Successfully scheduled all {count_created} visits from {dates[0]} to {dates[-1]}!"
    return res


def edit_physio_visit(
    visit_id: int | str,
    patient_pin: str,
    doctor_id: str,
    visit_date: str,
    next_visit_date: str,
    notes: str = "",
    service_type: str = "physio",
    receipt_number: str = "",
    service_code: str | None = None,
    service_name: str | None = None,
    amount: float | None = None,
    duty_status: str | None = None,
    payment_method: str | None = None,
    amount_paid: float | None = None,
    additional_staff_ids: list[str] | str | None = None,
) -> dict[str, Any]:
    """Updates an existing clinical visit in SQLite."""
    ensure_physio_seeded(force_reset=False)
    from sgh_master_catalog import SGH_2026_PRICE_LIST_BY_CODE, get_staff_master_dict

    st = service_type if service_type in HOMECARE_SERVICES else "physio"
    default_note = HOMECARE_SERVICES[st]["session_label"]
    def_code, def_sname = DEFAULT_SGH_CODE_BY_SERVICE.get(st, ("EGHOC-0127", default_note))
    conn = get_connection()
    existing = conn.execute(
        "SELECT service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status, additional_staff_ids FROM clinical_visits WHERE id = ?",
        (int(visit_id),),
    ).fetchone()
    ex_code = str(existing["service_code"] or "") if existing else ""
    ex_name = str(existing["service_name"] or "") if existing else ""
    ex_amt = float(existing["amount"] or 0.0) if existing else 0.0
    ex_pay_method = str(existing["payment_method"] or "Cash") if existing else "Cash"
    ex_paid = float(existing["amount_paid"] if (existing and existing["amount_paid"] is not None) else ex_amt)
    ex_stat = str(existing["duty_status"] or "On Duty") if existing else "On Duty"

    clean_notes = str(notes or default_note).strip()
    final_code = (str(service_code).strip().upper() if service_code is not None else ex_code) or def_code
    cat_entry = SGH_2026_PRICE_LIST_BY_CODE.get(final_code)
    final_name = (
        (str(service_name).strip() if service_name is not None else ex_name)
        or (cat_entry["name"] if cat_entry else "")
        or (clean_notes.split("•")[0].strip() or def_sname)
    )
    final_stat = (str(duty_status).strip() if duty_status is not None else ex_stat) or "On Duty"
    final_pay_method = (str(payment_method).strip() if payment_method is not None else ex_pay_method) or "Cash"

    if amount is not None and str(amount).strip() != "":
        try:
            final_amt = max(0.0, float(amount))
        except (TypeError, ValueError):
            final_amt = ex_amt
    elif cat_entry and ex_amt <= 0:
        final_amt = float(cat_entry["cash_26"])
    else:
        final_amt = ex_amt

    if amount_paid is not None and str(amount_paid).strip() != "":
        try:
            final_paid = max(0.0, float(amount_paid))
        except (TypeError, ValueError):
            final_paid = ex_paid
    else:
        final_paid = ex_paid
    final_rem = max(0.0, round(final_amt - final_paid, 2))

    clean_doc_id = str(doctor_id).strip()
    staff_master = get_staff_master_dict()

    ex_add_staff = str(existing["additional_staff_ids"] or "[]") if (existing and "additional_staff_ids" in existing.keys()) else "[]"
    final_add_staff = (
        _normalize_additional_staff_json(additional_staff_ids, str(doctor_id).strip())
        if additional_staff_ids is not None
        else ex_add_staff
    )

    with conn:
        if clean_doc_id in staff_master:
            sm = staff_master[clean_doc_id]
            conn.execute(
                "INSERT OR IGNORE INTO clinical_staff (id, name, service_type, role_title) VALUES (?, ?, ?, ?)",
                (clean_doc_id, sm["name"], st, sm["position"]),
            )
        conn.execute(
            """
            UPDATE clinical_visits
            SET patient_pin = ?, doctor_id = ?, visit_date = ?, next_visit_date = ?, notes = ?, service_type = ?, receipt_number = ?, service_code = ?, service_name = ?, amount = ?, payment_method = ?, amount_paid = ?, remaining_amount = ?, duty_status = ?, additional_staff_ids = ?
            WHERE id = ?
            """,
            (
                str(patient_pin).strip(),
                clean_doc_id,
                str(visit_date).strip(),
                str(next_visit_date).strip(),
                clean_notes,
                st,
                str(receipt_number or "").strip(),
                final_code,
                final_name,
                final_amt,
                final_pay_method,
                final_paid,
                final_rem,
                final_stat,
                final_add_staff,
                int(visit_id),
            ),
        )
        sync_visit_to_request(conn, int(visit_id))
    res = get_physio_data(service_type=st, conn=conn)
    conn.close()
    return res



def delete_physio_visit(visit_id: int | str, service_type: str = "physio") -> dict[str, Any]:
    """Deletes a clinical visit session by ID and returns the updated dataset."""
    ensure_physio_seeded(force_reset=False)
    st = service_type if (service_type in HOMECARE_SERVICES or service_type == "all") else "physio"
    conn = get_connection()
    with conn:
        vid = int(visit_id)
        old_visit = conn.execute("SELECT * FROM clinical_visits WHERE id = ?", (vid,)).fetchone()
        # Clean up any linked requests (preserve append-only audit log)
        req_row = conn.execute("SELECT id FROM hc_requests WHERE visit_id = ?", (vid,)).fetchone()
        if req_row:
            rid = req_row["id"]
            conn.execute("DELETE FROM hc_request_items WHERE request_id = ?", (rid,))
            log_audit_event(conn, "request", rid, "delete", note="Linked request deleted with visit", request_id=rid)
            conn.execute("DELETE FROM hc_requests WHERE id = ?", (rid,))
        conn.execute("DELETE FROM clinical_visits WHERE id = ?", (vid,))
        if old_visit:
            log_audit_event(conn, "visit", str(vid), "delete", old_value=dict(old_visit), note="Visit deleted")
    res = get_physio_data(service_type=st, conn=conn)
    conn.close()
    return res



def set_physio_target(
    default_target: int | None = None,
    patient_pin: str | None = None,
    patient_target: int | None = None,
    service_type: str = "physio",
) -> dict[str, Any]:
    """Updates the global default target or an individualized patient target for a specific service."""
    ensure_physio_seeded(force_reset=False)
    st = service_type if service_type in HOMECARE_SERVICES else "physio"
    conn = get_connection()
    with conn:
        if default_target is not None and int(default_target) > 0:
            tgt_val = str(int(default_target))
            old_set = conn.execute("SELECT value FROM clinical_settings WHERE key = ?", (f"default_session_target_{st}",)).fetchone()
            conn.execute(
                "INSERT OR REPLACE INTO clinical_settings (key, value) VALUES (?, ?)",
                (f"default_session_target_{st}", tgt_val),
            )
            log_audit_event(
                conn,
                "setting",
                f"default_session_target_{st}",
                "update",
                old_value=old_set["value"] if old_set else None,
                new_value=tgt_val,
                note=f"Updated default target for {st}",
            )
            if st == "physio":
                conn.execute(
                    "INSERT OR REPLACE INTO clinical_settings (key, value) VALUES ('default_session_target', ?)",
                    (tgt_val,),
                )
        if patient_pin:
            tgt_num = max(0, int(patient_target or 0))
            if tgt_num > 0:
                conn.execute(
                    "INSERT OR REPLACE INTO homecare_patient_targets (patient_pin, service_type, target_sessions) VALUES (?, ?, ?)",
                    (str(patient_pin).strip(), st, tgt_num),
                )
            else:
                conn.execute(
                    "DELETE FROM homecare_patient_targets WHERE patient_pin = ? AND service_type = ?",
                    (str(patient_pin).strip(), st),
                )
            if st == "physio":
                conn.execute(
                    "UPDATE clinical_patients SET target_sessions = ? WHERE pin = ?",
                    (tgt_num, str(patient_pin).strip()),
                )
    res = get_physio_data(service_type=st, conn=conn)
    conn.close()
    return res



def add_physio_patient(
    pin: str,
    name: str,
    target_sessions: int = 0,
    service_type: str = "physio",
    phone: str = "",
    district: str = "",
    name_ar: str = "",
) -> dict[str, Any]:
    """Adds or updates a Home Care patient with optional phone, district, and Arabic name."""
    ensure_physio_seeded(force_reset=False)
    st = service_type if service_type in HOMECARE_SERVICES else "physio"
    tgt = max(0, int(target_sessions or 0))
    clean_pin = str(pin).strip()
    from patient_names import complete as _complete_names
    clean_name, clean_name_ar = _complete_names(name, name_ar)      # either language in, both stored
    clean_phone = str(phone or "").strip()
    clean_district = str(district or "").strip()

    conn = get_connection()
    with conn:
        conn.execute(
            """INSERT OR REPLACE INTO clinical_patients (pin, name, name_ar, target_sessions, phone, district)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (clean_pin, clean_name, clean_name_ar, tgt, clean_phone, clean_district),
        )
        if tgt > 0:
            conn.execute(
                "INSERT OR REPLACE INTO homecare_patient_targets (patient_pin, service_type, target_sessions) VALUES (?, ?, ?)",
                (clean_pin, st, tgt),
            )
    res = get_physio_data(service_type=st, conn=conn)
    conn.close()
    return res


def update_physio_patient(
    original_pin: str,
    pin: str,
    name: str,
    target_sessions: int = 0,
    service_type: str = "physio",
    phone: str = "",
    district: str = "",
    name_ar: str | None = None,
) -> dict[str, Any]:
    """Updates an existing Home Care patient's demographics, target, and (if changed) cascades PIN updates."""
    ensure_physio_seeded(force_reset=False)
    st = service_type if service_type in HOMECARE_SERVICES else "physio"
    tgt = max(0, int(target_sessions or 0))
    orig_pin = str(original_pin or "").strip()
    new_pin = str(pin or orig_pin).strip()
    clean_name = str(name or "").strip()
    clean_phone = str(phone or "").strip()
    clean_district = str(district or "").strip()

    if not orig_pin or not new_pin or not clean_name:
        raise ValueError("Patient PIN and Patient Full Name are required.")

    conn = get_connection()
    try:
        existing = conn.execute(
            "SELECT pin, COALESCE(name_ar, '') AS name_ar FROM clinical_patients WHERE pin = ?", (orig_pin,)
        ).fetchone()
        if not existing:
            raise ValueError(f"Patient with PIN '{orig_pin}' was not found.")

        clean_name_ar = str(name_ar).strip() if name_ar is not None else str(existing["name_ar"] or "").strip()
        from patient_names import complete as _complete_names
        clean_name, clean_name_ar = _complete_names(clean_name, clean_name_ar)   # either language in, both stored

        if new_pin != orig_pin:
            conflict = conn.execute(
                "SELECT pin FROM clinical_patients WHERE pin = ?", (new_pin,)
            ).fetchone()
            if conflict:
                raise ValueError(f"Another patient already uses PIN '{new_pin}'.")

        with conn:
            if new_pin != orig_pin:
                conn.execute(
                    """UPDATE clinical_patients
                       SET pin = ?, name = ?, name_ar = ?, target_sessions = ?, phone = ?, district = ?
                       WHERE pin = ?""",
                    (new_pin, clean_name, clean_name_ar, tgt, clean_phone, clean_district, orig_pin),
                )
                conn.execute(
                    "UPDATE clinical_visits SET patient_pin = ? WHERE patient_pin = ?",
                    (new_pin, orig_pin),
                )
                conn.execute(
                    "UPDATE hc_requests SET patient_pin = ? WHERE patient_pin = ?",
                    (new_pin, orig_pin),
                )
                conn.execute(
                    "UPDATE homecare_patient_targets SET patient_pin = ? WHERE patient_pin = ?",
                    (new_pin, orig_pin),
                )
            else:
                conn.execute(
                    """UPDATE clinical_patients
                       SET name = ?, name_ar = ?, target_sessions = ?, phone = ?, district = ?
                       WHERE pin = ?""",
                    (clean_name, clean_name_ar, tgt, clean_phone, clean_district, orig_pin),
                )

            if tgt > 0:
                conn.execute(
                    "INSERT OR REPLACE INTO homecare_patient_targets (patient_pin, service_type, target_sessions) VALUES (?, ?, ?)",
                    (new_pin, st, tgt),
                )
            else:
                conn.execute(
                    "DELETE FROM homecare_patient_targets WHERE patient_pin = ? AND service_type = ?",
                    (new_pin, st),
                )

        res = get_physio_data(service_type=st, conn=conn)
        return res
    finally:
        conn.close()


def _dup_signature(name: Any, phone: Any) -> str:
    """What the duplicate alert is based on. A cleared alert only stays cleared while this is unchanged."""
    norm_name = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", str(name or "")).strip().lower())
    phones = sorted({re.sub(r"\D", "", t)[-9:] for t in re.split(r"[/,\s]+", str(phone or "")) if len(re.sub(r"\D", "", t)) >= 8})
    return f"{norm_name}|{','.join(phones)}"


def clear_duplicate_alert(pins: list[str]) -> dict[str, Any]:
    """Mark patients as "not a duplicate": their possible-duplicate alert is cleared (and audited)."""
    from db_core import _resolve_actor
    clean = [str(p).strip() for p in (pins or []) if str(p).strip()]
    if not clean:
        raise ValueError("Select at least one patient.")
    conn = get_connection()
    try:
        done = []
        with conn:
            for pin in clean:
                row = conn.execute("SELECT pin, name, COALESCE(phone, '') AS phone FROM clinical_patients WHERE pin = ?", (pin,)).fetchone()
                if not row:
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO patient_duplicate_dismissals (pin, signature, dismissed_at, dismissed_by) VALUES (?, ?, ?, ?)",
                    (pin, _dup_signature(row["name"], row["phone"]), time.time(), _resolve_actor()))
                log_audit_event(conn, "patient", pin, "clear_duplicate_alert", note="Marked as not a duplicate")
                done.append(pin)
        return {"cleared": done}
    finally:
        conn.close()


def restore_duplicate_alert(pins: list[str]) -> dict[str, Any]:
    """Undo "not a duplicate" so the patient is checked for duplicates again."""
    clean = [str(p).strip() for p in (pins or []) if str(p).strip()]
    conn = get_connection()
    try:
        with conn:
            for pin in clean:
                conn.execute("DELETE FROM patient_duplicate_dismissals WHERE pin = ?", (pin,))
                log_audit_event(conn, "patient", pin, "restore_duplicate_alert", note="Duplicate alert switched back on")
        return {"restored": clean}
    finally:
        conn.close()


def get_patient_data_log() -> dict[str, Any]:
    """Returns enriched patient registry log with visit/request totals and potential duplicate hints."""
    ensure_physio_seeded(force_reset=False)
    conn = get_connection()
    try:
        patients_rows = conn.execute(
            "SELECT pin, name, COALESCE(name_ar, '') AS name_ar, COALESCE(phone, '') AS phone, COALESCE(district, '') AS district, COALESCE(target_sessions, 0) AS target_sessions FROM clinical_patients ORDER BY rowid ASC"
        ).fetchall()

        visit_stats: dict[str, dict[str, Any]] = {}
        for vr in conn.execute(
            """SELECT patient_pin,
                      COUNT(*) AS visits_count,
                      ROUND(SUM(COALESCE(amount, 0)), 2) AS total_billed,
                      ROUND(SUM(COALESCE(amount_paid, amount, 0)), 2) AS total_paid,
                      ROUND(SUM(COALESCE(remaining_amount, 0)), 2) AS total_remaining,
                      MAX(visit_date) AS last_visit_date
               FROM clinical_visits
               GROUP BY patient_pin"""
        ).fetchall():
            visit_stats[str(vr["patient_pin"])] = dict(vr)

        req_stats: dict[str, dict[str, Any]] = {}
        for rr in conn.execute(
            """SELECT patient_pin,
                      COUNT(*) AS requests_count,
                      SUM(CASE WHEN status IN ('new', 'received') THEN 1 ELSE 0 END) AS received_count,
                      SUM(CASE WHEN status = 'arranging' AND is_legacy = 0 THEN 1 ELSE 0 END) AS arranging_count,
                      SUM(CASE WHEN status = 'not_done' THEN 1 ELSE 0 END) AS not_done_count,
                      MAX(requested_at) AS last_request_date
               FROM hc_requests
               GROUP BY patient_pin"""
        ).fetchall():
            req_stats[str(rr["patient_pin"])] = dict(rr)

        # Detect potential duplicate patients by normalized phone digits or normalized name
        phone_groups: dict[str, list[str]] = {}
        name_groups: dict[str, list[str]] = {}
        for pr in patients_rows:
            pin = str(pr["pin"])
            raw_phone = str(pr["phone"] or "")
            for tok in re.split(r"[/,\s]+", raw_phone):
                digits = re.sub(r"\D", "", tok)
                if len(digits) >= 8:
                    key = digits[-9:]
                    phone_groups.setdefault(key, []).append(pin)
            norm_name = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", str(pr["name"] or "")).strip().lower())
            if len(norm_name) >= 3:
                name_groups.setdefault(norm_name, []).append(pin)

        dup_pins: set[str] = set()
        for grp in list(phone_groups.values()) + list(name_groups.values()):
            if len(set(grp)) > 1:
                dup_pins.update(grp)

        dismissed = {str(r["pin"]): str(r["signature"]) for r in conn.execute(
            "SELECT pin, signature FROM patient_duplicate_dismissals")}
        cleared_pins: set[str] = set()
        for pr in patients_rows:
            pin = str(pr["pin"])
            if pin in dup_pins and dismissed.get(pin) == _dup_signature(pr["name"], pr["phone"]):
                cleared_pins.add(pin)
        dup_pins -= cleared_pins

        items = []
        for pr in patients_rows:
            pin = str(pr["pin"])
            vs = visit_stats.get(pin, {})
            rs = req_stats.get(pin, {})
            items.append({
                "pin": pin,
                "name": str(pr["name"]),
                "name_ar": str(pr["name_ar"] or ""),
                "phone": str(pr["phone"] or ""),
                "district": str(pr["district"] or ""),
                "target_sessions": int(pr["target_sessions"] or 0),
                "is_temp_pin": pin.startswith("WA-"),
                "is_potential_duplicate": pin in dup_pins,
                "duplicate_alert_cleared": pin in cleared_pins,
                "visits_count": int(vs.get("visits_count") or 0),
                "total_billed": float(vs.get("total_billed") or 0.0),
                "total_paid": float(vs.get("total_paid") or 0.0),
                "total_remaining": float(vs.get("total_remaining") or 0.0),
                "last_visit_date": str(vs.get("last_visit_date") or ""),
                "requests_count": int(rs.get("requests_count") or 0),
                "received_count": int(rs.get("received_count") or 0),
                "arranging_count": int(rs.get("arranging_count") or 0),
                "not_done_count": int(rs.get("not_done_count") or 0),
                "last_request_date": str(rs.get("last_request_date") or ""),
            })

        return {
            "status": "success",
            "patients": items,
            "summary": {
                "total": len(items),
                "clinical": sum(1 for x in items if not x["is_temp_pin"]),
                "temp_wa": sum(1 for x in items if x["is_temp_pin"]),
                "potential_duplicates": sum(1 for x in items if x["is_potential_duplicate"]),
                "cleared_duplicates": sum(1 for x in items if x["duplicate_alert_cleared"]),
            },
        }
    finally:
        conn.close()


def merge_physio_patients(
    source_pins: list[str],
    target_pin: str,
    service_type: str = "physio",
) -> dict[str, Any]:
    """Merges one or more source patient records into target_pin across visits, requests, and targets."""
    ensure_physio_seeded(force_reset=False)
    st = service_type if service_type in HOMECARE_SERVICES else "physio"
    clean_target = str(target_pin or "").strip()
    clean_sources = [str(p).strip() for p in (source_pins or []) if str(p).strip() and str(p).strip() != clean_target]

    if not clean_target:
        raise ValueError("Target patient PIN is required.")
    if not clean_sources:
        raise ValueError("Select at least one source patient (different from target) to merge.")

    conn = get_connection()
    now = time.time()
    now_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    try:
        tgt_row = conn.execute(
            "SELECT pin, name, COALESCE(name_ar, '') AS name_ar, COALESCE(phone, '') AS phone, COALESCE(district, '') AS district, COALESCE(target_sessions, 0) AS target_sessions FROM clinical_patients WHERE pin = ?",
            (clean_target,),
        ).fetchone()
        if not tgt_row:
            raise ValueError(f"Target patient PIN '{clean_target}' was not found.")
        # A merge deletes patient records and cannot be undone by hand: fail closed without a backup.
        merge_backup = backup_database(reason="pre_merge")["filename"]

        merged_phone = str(tgt_row["phone"] or "").strip()
        merged_district = str(tgt_row["district"] or "").strip()
        merged_name_ar = str(tgt_row["name_ar"] or "").strip()
        from patient_names import complete as _complete_names
        # an Arabic name that is only the automatic suggestion gives way to one typed on the other record
        tgt_ar_is_auto = merged_name_ar == _complete_names(str(tgt_row["name"] or ""), "")[1]
        merged_target = int(tgt_row["target_sessions"] or 0)

        visits_moved = 0
        requests_moved = 0
        merged_count = 0

        with conn:
            for src_pin in clean_sources:
                src_row = conn.execute(
                    "SELECT pin, name, COALESCE(name_ar, '') AS name_ar, COALESCE(phone, '') AS phone, COALESCE(district, '') AS district, COALESCE(target_sessions, 0) AS target_sessions FROM clinical_patients WHERE pin = ?",
                    (src_pin,),
                ).fetchone()
                if not src_row:
                    continue

                if not merged_phone and str(src_row["phone"] or "").strip():
                    merged_phone = str(src_row["phone"]).strip()
                if not merged_district and str(src_row["district"] or "").strip():
                    merged_district = str(src_row["district"]).strip()
                src_ar = str(src_row["name_ar"] or "").strip()
                src_ar_is_auto = src_ar == _complete_names(str(src_row["name"] or ""), "")[1]
                if src_ar and (not merged_name_ar or (tgt_ar_is_auto and not src_ar_is_auto)):
                    merged_name_ar = src_ar
                    tgt_ar_is_auto = src_ar_is_auto
                if merged_target <= 0 and int(src_row["target_sessions"] or 0) > 0:
                    merged_target = int(src_row["target_sessions"])

                v_cur = conn.execute(
                    "UPDATE clinical_visits SET patient_pin = ? WHERE patient_pin = ?",
                    (clean_target, src_pin),
                )
                visits_moved += v_cur.rowcount

                req_rows = conn.execute(
                    "SELECT id, status FROM hc_requests WHERE patient_pin = ?", (src_pin,)
                ).fetchall()
                r_cur = conn.execute(
                    "UPDATE hc_requests SET patient_pin = ?, updated_at = ? WHERE patient_pin = ?",
                    (clean_target, now, src_pin),
                )
                requests_moved += r_cur.rowcount
                for rr in req_rows:
                    conn.execute(
                        """INSERT INTO hc_request_events
                           (request_id, event_type, from_status, to_status, user_note, created_at, created_str)
                           VALUES (?, 'PATIENT_MERGED', ?, ?, ?, ?, ?)""",
                        (
                            rr["id"],
                            rr["status"],
                            rr["status"],
                            f"Merged patient {src_pin} ({src_row['name']}) into {clean_target} ({tgt_row['name']})",
                            now,
                            now_str,
                        ),
                    )

                # Merge per-service targets without violating PK
                src_targets = conn.execute(
                    "SELECT service_type, target_sessions FROM homecare_patient_targets WHERE patient_pin = ?",
                    (src_pin,),
                ).fetchall()
                for st_row in src_targets:
                    has_tgt = conn.execute(
                        "SELECT 1 FROM homecare_patient_targets WHERE patient_pin = ? AND service_type = ?",
                        (clean_target, st_row["service_type"]),
                    ).fetchone()
                    if not has_tgt and int(st_row["target_sessions"] or 0) > 0:
                        conn.execute(
                            "INSERT INTO homecare_patient_targets (patient_pin, service_type, target_sessions) VALUES (?, ?, ?)",
                            (clean_target, st_row["service_type"], int(st_row["target_sessions"])),
                        )
                conn.execute("DELETE FROM homecare_patient_targets WHERE patient_pin = ?", (src_pin,))
                conn.execute("DELETE FROM clinical_patients WHERE pin = ?", (src_pin,))
                log_audit_event(
                    conn, "patient", clean_target, "merge",
                    old_value={"merged_pin": src_pin, "merged_name": str(src_row["name"])},
                    new_value={"target_pin": clean_target, "pre_merge_backup": merge_backup},
                    note=f"Merged patient {src_pin} ({src_row['name']}) into {clean_target} ({tgt_row['name']})",
                )
                merged_count += 1

            conn.execute(
                """UPDATE clinical_patients
                   SET phone = ?, district = ?, name_ar = ?, target_sessions = ?
                   WHERE pin = ?""",
                (merged_phone, merged_district, merged_name_ar, merged_target, clean_target),
            )

        import db_core
        db_core.reconcile_multi_visit_packages()
        res = get_physio_data(service_type=st, conn=conn)
        res["merge_summary"] = {
            "target_pin": clean_target,
            "merged_count": merged_count,
            "visits_moved": visits_moved,
            "requests_moved": requests_moved,
            "backup": merge_backup,
        }
        return res
    finally:
        conn.close()


def check_duplicate_receipt(receipt_number: str, exclude_id: int | None = None, patient_pin: str = "",
                            visit_date: str = "", service_code: str = "") -> list[dict[str, Any]]:
    """Visits that already use this receipt in a way the receipt rule forbids (see db_core.is_receipt_conflict).

    The visit being checked is either an existing one (`exclude_id`) or one about to be saved, described by
    `patient_pin`, `visit_date` and `service_code` (given values win over the stored ones). With neither, every
    other visit using the receipt is returned.
    """
    rcpt = str(receipt_number or "").strip()
    if not rcpt or "inpatient" in rcpt.lower():
        return []
    conn = get_connection()
    q = """SELECT id, patient_pin, doctor_id, visit_date, service_type, service_code, service_name, amount, payment_method, receipt_number
           FROM clinical_visits
           WHERE LOWER(TRIM(receipt_number)) = LOWER(TRIM(?))"""
    params: list[Any] = [rcpt]
    target_visit: dict[str, Any] | None = None
    try:
        if exclude_id is not None:
            tv = conn.execute(
                "SELECT id, patient_pin, visit_date, service_code FROM clinical_visits WHERE id = ?",
                (int(exclude_id),),
            ).fetchone()
            if tv:
                target_visit = dict(tv)
            q += " AND id != ?"
            params.append(int(exclude_id))
        given = {k: str(v).strip() for k, v in (("patient_pin", patient_pin), ("visit_date", visit_date),
                                                ("service_code", service_code)) if str(v or "").strip()}
        if given:
            target_visit = {**(target_visit or {}), **given}
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    finally:
        conn.close()
    if target_visit:
        rows = [r for r in rows if is_receipt_conflict(target_visit, r)]
    return rows


def settle_physio_visit_balance(
    visit_id: int,
    amount_paid: float,
    receipt_number: str = "",
    payment_method: str = "Cash",
    notes_append: str = "",
    service_type: str = "all"
) -> dict[str, Any]:
    """Settles the outstanding balance of a visit by updating payment_method, amount_paid, and remaining_amount."""
    ensure_physio_seeded(force_reset=False)
    conn = get_connection()
    with conn:
        row = conn.execute("SELECT amount, amount_paid, notes, receipt_number, payment_method FROM clinical_visits WHERE id = ?", (int(visit_id),)).fetchone()
        if not row:
            conn.close()
            raise ValueError(f"Visit #{visit_id} not found")
        tot = float(row["amount"] or 0)
        paid = max(0.0, float(amount_paid))
        rem = max(0.0, round(tot - paid, 2))
        rcpt = str(receipt_number or row["receipt_number"] or "").strip()
        pm = str(payment_method or row["payment_method"] or "Cash").strip()
        n = str(row["notes"] or "")
        if notes_append:
            n = f"{n} | {notes_append}".strip(" |")
        conn.execute("""
            UPDATE clinical_visits
            SET amount_paid = ?, remaining_amount = ?, receipt_number = ?, payment_method = ?, notes = ?
            WHERE id = ?
        """, (paid, rem, rcpt, pm, n, int(visit_id)))
        log_audit_event(
            conn,
            "receipt",
            str(visit_id),
            "update",
            old_value={"amount_paid": row["amount_paid"], "receipt_number": row["receipt_number"], "payment_method": row["payment_method"]},
            new_value={"amount_paid": paid, "remaining_amount": rem, "receipt_number": rcpt, "payment_method": pm},
            note="Balance settled",
        )
        sync_visit_to_request(conn, int(visit_id))
    res = get_physio_data(service_type=service_type, conn=conn)
    conn.close()
    return res



def add_physio_doctor(doc_id: str, name: str, service_type: str = "physio", role_title: str = "") -> dict[str, Any]:
    """Adds or updates a clinician / healthcare staff member for any of the 8 services."""
    ensure_physio_seeded(force_reset=False)
    st = service_type if service_type in HOMECARE_SERVICES else "physio"
    default_role = HOMECARE_SERVICES[st]["doctor_label"]
    conn = get_connection()
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO clinical_staff (id, name, service_type, role_title) VALUES (?, ?, ?, ?)",
            (str(doc_id).strip(), str(name).strip(), st, str(role_title or default_role).strip()),
        )
        log_audit_event(
            conn,
            "staff",
            str(doc_id).strip(),
            "upsert",
            new_value={"id": str(doc_id).strip(), "name": str(name).strip(), "service_type": st},
            note="Clinician/staff saved",
        )
    res = get_physio_data(service_type=st, conn=conn)
    conn.close()
    return res



def get_excel_audit_report() -> dict[str, Any]:
    """Returns the pre-ingestion data validation & error audit report stored in SQLite."""
    ensure_physio_seeded(force_reset=False)
    conn = get_connection()
    row = conn.execute("SELECT value FROM clinical_settings WHERE key = 'latest_excel_audit_report'").fetchone()
    conn.close()
    if row and row["value"]:
        try:
            parsed = json.loads(row["value"])
            if isinstance(parsed, dict):
                return {
                    "status": "success",
                    "summary": parsed.get("summary", {}),
                    "issues": parsed.get("issues", []),
                }
        except Exception:
            pass
    seed_bundle = _load_validated_hc_seed()
    if seed_bundle:
        return {
            "status": "success",
            "summary": seed_bundle.get("summary", {}),
            "issues": seed_bundle.get("issues", []),
        }
    return {"status": "success", "summary": {}, "issues": []}


def validate_or_import_excel_file(
    file_path: str,
    original_filename: str = "",
    commit: bool = False,
    service_type: str = "physio",
) -> dict[str, Any]:
    """Checks an uploaded .xlsx file for data errors before adding, and commits clean rows when commit=True."""
    ensure_physio_seeded(force_reset=False)
    import hc_data_validator

    audit = hc_data_validator.validate_and_prepare_excel_files([file_path])
    display_name = original_filename or os.path.basename(file_path)

    # Rewrite temporary file names in issues/summary to the user's real file name
    temp_base = os.path.basename(file_path)
    for iss in audit.get("issues", []):
        if iss.get("file") == temp_base:
            iss["file"] = display_name
    for fb in audit.get("summary", {}).get("file_breakdown", []):
        if fb.get("file") == temp_base:
            fb["file"] = display_name

    conn = get_connection()
    existing_rows = conn.execute(
        "SELECT patient_pin, doctor_id, visit_date, service_type, receipt_number, notes FROM clinical_visits"
    ).fetchall()
    existing_keys = {
        (
            str(r["patient_pin"]),
            str(r["doctor_id"]),
            str(r["visit_date"]),
            str(r["service_type"]),
            str(r["receipt_number"] or ""),
            str(r["notes"] or ""),
        )
        for r in existing_rows
    }

    new_visits: list[dict[str, Any]] = []
    already_in_db = 0
    for v in audit.get("visits", []):
        vkey = (
            str(v["patient_pin"]),
            str(v["doctor_id"]),
            str(v["visit_date"]),
            str(v["service_type"]),
            str(v.get("receipt_number") or ""),
            str(v.get("notes") or ""),
        )
        if vkey in existing_keys:
            already_in_db += 1
        else:
            new_visits.append(v)

    if already_in_db > 0:
        audit["issues"].append({
            "severity": "info",
            "category": "Already Present in SQLite Database",
            "file": display_name,
            "location": f"{already_in_db} verified row(s)",
            "detail": f"{already_in_db} validated visit(s) already exist identically in alexandria_care.db.",
            "action": "Skipped during import to prevent database duplication",
        })

    # Receipt rule (shared with marking a visit Done): a receipt may cover several services of the
    # SAME patient, but a number already used by a different patient is a conflict. Such rows are
    # left out of the import and reported, never silently added.
    existing_receipt_owner: dict[str, set[str]] = {}
    for r in existing_rows:
        rc = str(r["receipt_number"] or "").strip().lower()
        if rc and "inpatient" not in rc:
            existing_receipt_owner.setdefault(rc, set()).add(str(r["patient_pin"]))
    file_receipt_owner: dict[str, str] = {}
    accepted: list[dict[str, Any]] = []
    receipt_conflicts = 0
    for v in new_visits:
        rc = str(v.get("receipt_number") or "").strip().lower()
        pin = str(v["patient_pin"])
        if rc and "inpatient" not in rc:
            owners = existing_receipt_owner.get(rc, set()) | ({file_receipt_owner[rc]} if rc in file_receipt_owner else set())
            if owners and owners != {pin}:
                receipt_conflicts += 1
                audit["issues"].append({
                    "severity": "error",
                    "category": "Receipt Used By Another Patient",
                    "file": display_name,
                    "location": f"Patient {pin} on {v.get('visit_date')}",
                    "detail": f"Receipt '{v.get('receipt_number')}' already belongs to a different patient.",
                    "action": "Excluded from import; correct the receipt number in the workbook",
                })
                continue
            file_receipt_owner.setdefault(rc, pin)
        accepted.append(v)
    new_visits = accepted
    blank_receipts = sum(1 for v in new_visits if not str(v.get("receipt_number") or "").strip())
    if blank_receipts:
        audit["issues"].append({
            "severity": "warning",
            "category": "Visits Without Receipt Number",
            "file": display_name,
            "location": f"{blank_receipts} visit(s)",
            "detail": f"{blank_receipts} visit(s) in this file have no receipt number.",
            "action": "Imported as-is; they will appear in Tools > Receipt cleanup for manual correction",
        })

    audit["summary"]["already_in_db"] = already_in_db
    audit["summary"]["new_visits_ready"] = len(new_visits)
    audit["summary"]["receipt_conflicts"] = receipt_conflicts

    committed_count = 0
    backup_name = ""
    if commit and new_visits:
        # Fail closed: no backup, no import.
        backup_name = backup_database(reason="pre_import")["filename"]
        now = time.time()
        with conn:
            for p in audit.get("patients", []):
                conn.execute(
                    "INSERT OR IGNORE INTO clinical_patients (pin, name, target_sessions) VALUES (?, ?, ?)",
                    (str(p["pin"]), str(p["name"]), int(p.get("target_sessions") or 0)),
                )
            for d in audit.get("doctors", []):
                if str(d.get("service_type")) in HOMECARE_SERVICES:
                    conn.execute(
                        "INSERT OR IGNORE INTO clinical_staff (id, name, service_type, role_title) VALUES (?, ?, ?, ?)",
                        (str(d["id"]), str(d["name"]), str(d["service_type"]), str(d.get("role_title") or "Clinician")),
                    )
            for v in new_visits:
                if str(v.get("service_type")) not in HOMECARE_SERVICES:
                    continue
                cur = conn.execute(
                    """INSERT INTO clinical_visits
                       (patient_pin, doctor_id, visit_date, next_visit_date, notes, created_at, service_type, receipt_number, service_code, service_name, amount, payment_method, amount_paid, remaining_amount, duty_status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        str(v["patient_pin"]), str(v["doctor_id"]), str(v["visit_date"]), str(v["next_visit_date"]),
                        str(v.get("notes") or ""), now, str(v["service_type"]), str(v.get("receipt_number") or ""),
                        str(v.get("service_code") or ""), str(v.get("service_name") or ""), float(v.get("amount") or 0),
                        str(v.get("payment_method") or "Cash"),
                        float(v.get("amount_paid") if v.get("amount_paid") is not None else (v.get("amount") or 0)),
                        float(v.get("remaining_amount") or 0), str(v.get("duty_status") or "On Duty"),
                    ),
                )
                # Link to the request workflow so imported visits show up in Completed Visits/Reports.
                sync_visit_to_request(conn, cur.lastrowid)
                committed_count += 1
            log_audit_event(
                conn, "import", display_name, "excel_import",
                new_value={"visits_added": committed_count, "pre_import_backup": backup_name},
                note=f"Excel import of {display_name}: {committed_count} visit(s) added",
            )

    st = service_type if (service_type in HOMECARE_SERVICES or service_type == "all") else "physio"
    updated_data = get_physio_data(service_type=st, conn=conn) if commit else None
    conn.close()

    return {
        "status": "success",
        "committed": bool(commit),
        "committed_count": committed_count,
        "backup": backup_name,
        "filename": display_name,
        "summary": audit["summary"],
        "issues": audit["issues"],
        "preview_visits": new_visits[:25],
        "data": updated_data,
    }



def try_create_unique_receipt_index(conn: sqlite3.Connection) -> bool:
    """Creates a partial unique index on non-empty clinical_visits.receipt_number if no duplicates remain."""
    dups = conn.execute("""
        SELECT TRIM(receipt_number) AS rcpt
        FROM clinical_visits
        WHERE TRIM(COALESCE(receipt_number, '')) != ''
        GROUP BY TRIM(receipt_number)
        HAVING COUNT(*) > 1
        LIMIT 1
    """).fetchone()
    if dups:
        return False
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_clinical_visits_unique_receipt
        ON clinical_visits(TRIM(receipt_number))
        WHERE TRIM(COALESCE(receipt_number, '')) != ''
    """)
    return True


def get_receipt_cleanup_items() -> dict[str, Any]:
    """Returns blank-receipt visits and duplicate-receipt groups for manual cleanup."""
    conn = get_connection()
    try:
        blanks = conn.execute("""
            SELECT v.id, v.patient_pin, COALESCE(p.name, '') AS patient_name, v.visit_date,
                   v.service_type, v.service_code, v.amount, v.payment_method,
                   v.package_id, v.package_seq, v.receipt_number
            FROM clinical_visits v
            LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
            WHERE TRIM(COALESCE(v.receipt_number, '')) = ''
            ORDER BY v.visit_date DESC, v.id DESC
        """).fetchall()
        dup_groups = conn.execute("""
            SELECT TRIM(receipt_number) AS rcpt, COUNT(*) AS cnt
            FROM clinical_visits
            WHERE TRIM(COALESCE(receipt_number, '')) != ''
            GROUP BY TRIM(receipt_number)
            HAVING COUNT(*) > 1
            ORDER BY cnt DESC
        """).fetchall()
        dup_rows: list[dict[str, Any]] = []
        for g in dup_groups:
            rows = conn.execute("""
                SELECT v.id, v.patient_pin, COALESCE(p.name, '') AS patient_name, v.visit_date,
                       v.service_type, v.service_code, v.amount, v.payment_method, v.receipt_number
                FROM clinical_visits v
                LEFT JOIN clinical_patients p ON p.pin = v.patient_pin
                WHERE TRIM(v.receipt_number) = ?
                ORDER BY v.visit_date DESC, v.id DESC
            """, (g["rcpt"],)).fetchall()
            dup_rows.extend([dict(r) for r in rows])
        return {
            "blank_count": len(blanks),
            "duplicate_group_count": len(dup_groups),
            "blanks": [dict(r) for r in blanks],
            "duplicates": dup_rows,
        }
    finally:
        conn.close()


def fix_visit_receipt(visit_id: int, new_receipt: str) -> dict[str, Any]:
    """Manually updates a visit's receipt_number after verifying non-empty uniqueness."""
    rcpt = str(new_receipt or "").strip()
    if not rcpt:
        raise ValueError("Receipt number cannot be blank.")
    conn = get_connection()
    try:
        # Same shared rule as marking a visit Done: one hospital receipt may cover several
        # services of the SAME patient; reuse across different patients is the conflict.
        conflicts = check_duplicate_receipt(rcpt, exclude_id=int(visit_id))
        if conflicts:
            ids = ", ".join(f"#{d['id']}" for d in conflicts)
            raise ValueError(f"Receipt '{rcpt}' is already used on Visit {ids}.")
        old_row = conn.execute(
            "SELECT id, receipt_number FROM clinical_visits WHERE id = ?", (int(visit_id),)
        ).fetchone()
        if not old_row:
            raise ValueError(f"Visit #{visit_id} not found.")
        with conn:
            conn.execute(
                "UPDATE clinical_visits SET receipt_number = ? WHERE id = ?",
                (rcpt, int(visit_id)),
            )
            conn.execute(
                "UPDATE hc_requests SET receipt_number = ? WHERE visit_id = ?",
                (rcpt, int(visit_id)),
            )
            log_audit_event(
                conn,
                "receipt",
                str(visit_id),
                "cleanup_update",
                old_value={"receipt_number": old_row["receipt_number"]},
                new_value={"receipt_number": rcpt},
                note="Manual receipt cleanup",
            )
            index_created = try_create_unique_receipt_index(conn)
        return {"ok": True, "visit_id": int(visit_id), "receipt_number": rcpt, "unique_index_active": index_created}
    finally:
        conn.close()
