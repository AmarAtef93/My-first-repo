"""Data quality audit, duplicate detection, quick updates, and auto-clean utilities."""

import datetime
import re
import sqlite3
import time
from typing import Any

from db_core import (
    get_connection,
    sync_visit_to_request,
    classify_visit_procedure_role,
    is_receipt_conflict,
    backup_database,
)
from db_visits import HOMECARE_SERVICES, DEFAULT_SGH_CODE_BY_SERVICE, ensure_physio_seeded


def _is_12h_shift_service(service_name: str, service_code: str = "") -> bool:
    """Return True for 12-hour nursing shifts (up to 2 per day: day + night)."""
    sn = str(service_name or "").upper()
    sc = str(service_code or "").upper()
    return (
        "12 HOUR" in sn
        or "12H SHIFT" in sn
        or "12 HRS" in sn
        or "NURSING SHIFT 12" in sn
        or "12H" in sc
    )


def _is_8h_shift_service(service_name: str, service_code: str = "") -> bool:
    """Return True for 8-hour nursing/nurse-aid shifts (up to 3 per day: morning/evening/night)."""
    sn = str(service_name or "").upper()
    sc = str(service_code or "").upper()
    return (
        "8 HOUR" in sn
        or "8H SHIFT" in sn
        or "8 HRS" in sn
        or "NURSE AID 8" in sn
        or "8H" in sc
    )


def _classify_clinician_procedure(doctor_id: str, service_name: str) -> tuple[str, str]:
    """Differentiate whether a visit requires a Doctor, Nurse, Lab, or Physio clinician."""
    return classify_visit_procedure_role(doctor_id, service_name)


def audit_data_quality(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """Scans SQLite database for duplicate visits, unassigned staff, missing receipts,
    missing patient contact details, and incomplete tariffs.
    Returns comprehensive metrics, categorized issues, and flat issue list.
    """
    ensure_physio_seeded(force_reset=False)
    close_conn = False
    if conn is None:
        conn = get_connection()
        close_conn = True

    try:
        patients_map: dict[str, dict[str, Any]] = {}
        for p in conn.execute("SELECT pin, name, phone, district, target_sessions FROM clinical_patients").fetchall():
            patients_map[str(p["pin"]).strip()] = dict(p)

        staff_map: dict[str, dict[str, Any]] = {}
        for s in conn.execute("SELECT id, name, position, service_type FROM hc_staff_master").fetchall():
            staff_map[str(s["id"]).strip()] = dict(s)
        for d in conn.execute("SELECT id, name FROM clinical_staff").fetchall():
            d_id = str(d["id"]).strip()
            if d_id not in staff_map:
                staff_map[d_id] = {"id": d_id, "name": d["name"], "position": "Clinician"}

        total_visits = conn.execute("SELECT COUNT(*) FROM clinical_visits").fetchone()[0]
        total_patients = conn.execute("SELECT COUNT(*) FROM clinical_patients").fetchone()[0]

        # 1. Duplicate Visit Groups (same patient_pin, visit_date, service_code)
        dup_groups_raw = conn.execute("""
            SELECT patient_pin, visit_date, service_code, COUNT(*) as cnt, GROUP_CONCAT(id) as visit_ids
            FROM clinical_visits
            GROUP BY patient_pin, visit_date, service_code
            HAVING cnt > 1
            ORDER BY cnt DESC, visit_date DESC
        """).fetchall()

        duplicate_visits: list[dict[str, Any]] = []
        dup_visit_ids_set: set[int] = set()
        for dg in dup_groups_raw:
            pin = str(dg["patient_pin"]).strip()
            v_ids = [int(x) for x in str(dg["visit_ids"]).split(",") if x.strip()]
            p_info = patients_map.get(pin, {"name": f"Patient #{pin}", "phone": "", "district": ""})

            placeholders = ",".join("?" for _ in v_ids)
            group_rows = conn.execute(
                f"SELECT * FROM clinical_visits WHERE id IN ({placeholders}) ORDER BY id ASC",
                v_ids
            ).fetchall()

            # Allow up to 2 x 12-hour nursing shifts or up to 3 x 8-hour shifts on the same date
            first_svc = group_rows[0]["service_name"] if group_rows else ""
            if _is_12h_shift_service(first_svc, dg["service_code"]) and len(group_rows) <= 2:
                continue
            if _is_8h_shift_service(first_svc, dg["service_code"]) and len(group_rows) <= 3:
                continue

            # Same patient on the same day with DIFFERENT Receipt # is NOT a duplicate
            def _norm_rcpt_key(raw_val: Any) -> str:
                s = str(raw_val or "").strip()
                sl = s.lower()
                if not s or "tbd" in sl or "pending" in sl:
                    return ""
                return sl

            rcpt_counts: dict[str, int] = {}
            for r in group_rows:
                rk = _norm_rcpt_key(r["receipt_number"])
                rcpt_counts[rk] = rcpt_counts.get(rk, 0) + 1

            conflicting_rows = [
                r for r in group_rows
                if rcpt_counts.get(_norm_rcpt_key(r["receipt_number"]), 0) > 1
            ]
            if len(conflicting_rows) < 2:
                continue

            group_rows = conflicting_rows
            v_ids = [int(r["id"]) for r in group_rows]
            dup_visit_ids_set.update(v_ids)

            visits_in_group = []
            for r in group_rows:
                doc_id = str(r["doctor_id"] or "").strip()
                doc_name = staff_map.get(doc_id, {}).get("name", doc_id or "Unassigned")
                visits_in_group.append({
                    "id": r["id"],
                    "doctor_id": doc_id,
                    "doctor_name": doc_name,
                    "receipt_number": r["receipt_number"] or "",
                    "amount": float(r["amount"] or 0),
                    "amount_paid": float(r["amount_paid"] or 0),
                    "remaining_amount": float(r["remaining_amount"] or 0),
                    "notes": r["notes"] or "",
                    "duty_status": r["duty_status"] or "On Duty",
                    "payment_method": r["payment_method"] or "Cash",
                })

            exact_match = (
                len(set(v["doctor_id"] for v in visits_in_group)) == 1 and
                len(set(v["amount"] for v in visits_in_group)) == 1 and
                len(set(v["receipt_number"] for v in visits_in_group)) == 1
            )

            duplicate_visits.append({
                "group_key": f"{pin}_{dg['visit_date']}_{dg['service_code']}",
                "patient_pin": pin,
                "patient_name": p_info.get("name", pin),
                "district": p_info.get("district", ""),
                "phone": p_info.get("phone", ""),
                "visit_date": dg["visit_date"],
                "service_code": dg["service_code"],
                "service_name": group_rows[0]["service_name"] or dg["service_code"],
                "count": len(group_rows),
                "exact_clone": exact_match,
                "visits": visits_in_group,
            })

        # 2. Duplicate Receipt Numbers
        dup_receipts_raw = conn.execute("""
            SELECT receipt_number, COUNT(*) as cnt, GROUP_CONCAT(id) as visit_ids
            FROM clinical_visits
            WHERE receipt_number != '' AND receipt_number IS NOT NULL
              AND receipt_number NOT LIKE '%TBD%'
              AND receipt_number NOT LIKE '%Pending%'
              AND LOWER(receipt_number) NOT LIKE '%inpatient%'
            GROUP BY receipt_number
            HAVING cnt > 1
        """).fetchall()

        duplicate_receipts: list[dict[str, Any]] = []
        for dr in dup_receipts_raw:
            v_ids = [int(x) for x in str(dr["visit_ids"]).split(",") if x.strip()]
            placeholders = ",".join("?" for _ in v_ids)
            r_rows = [dict(rr) for rr in conn.execute(
                f"SELECT id, patient_pin, doctor_id, visit_date, service_type, service_name, amount FROM clinical_visits WHERE id IN ({placeholders})",
                v_ids
            ).fetchall()]
            has_conflict = any(
                is_receipt_conflict(r_rows[i], r_rows[j])
                for i in range(len(r_rows))
                for j in range(i + 1, len(r_rows))
            )
            if not has_conflict:
                continue
            duplicate_receipts.append({
                "receipt_number": dr["receipt_number"],
                "count": dr["cnt"],
                "visits": [
                    {
                        "id": rr["id"],
                        "patient_pin": rr["patient_pin"],
                        "patient_name": patients_map.get(str(rr["patient_pin"]).strip(), {}).get("name", rr["patient_pin"]),
                        "visit_date": rr["visit_date"],
                        "service_name": rr["service_name"],
                        "amount": float(rr["amount"] or 0),
                    }
                    for rr in r_rows
                ]
            })

        # 3. Missing / Unassigned Clinicians
        missing_doctors_rows = conn.execute("""
            SELECT id, patient_pin, visit_date, service_code, service_name, doctor_id, receipt_number, amount
            FROM clinical_visits
            WHERE doctor_id = '' OR doctor_id IS NULL OR doctor_id LIKE '%UNASSIGNED%' OR doctor_id = '0'
            ORDER BY visit_date DESC
        """).fetchall()

        missing_doctors: list[dict[str, Any]] = []
        for r in missing_doctors_rows:
            pin = str(r["patient_pin"]).strip()
            p_info = patients_map.get(pin, {})
            cand = conn.execute("""
                SELECT doctor_id FROM clinical_visits
                WHERE patient_pin = ? AND doctor_id != '' AND doctor_id NOT LIKE '%UNASSIGNED%' AND doctor_id != '0'
                ORDER BY visit_date DESC LIMIT 1
            """, (pin,)).fetchone()
            sugg_doc_id = cand[0] if cand else ""
            sugg_doc_name = staff_map.get(sugg_doc_id, {}).get("name", "") if sugg_doc_id else ""

            proc_role, proc_label = _classify_clinician_procedure(r["doctor_id"] or "", r["service_name"] or "")
            missing_doctors.append({
                "visit_id": r["id"],
                "patient_pin": pin,
                "patient_name": p_info.get("name", pin),
                "visit_date": r["visit_date"],
                "service_code": r["service_code"] or "",
                "service_name": r["service_name"] or "",
                "receipt_number": r["receipt_number"] or "",
                "amount": float(r["amount"] or 0),
                "current_doctor_id": r["doctor_id"] or "Unassigned",
                "suggested_doctor_id": sugg_doc_id,
                "suggested_doctor_name": sugg_doc_name,
                "procedure_role": proc_role,
                "procedure_role_label": proc_label,
            })

        # 4. Missing Receipts (skip prepaid/covered package follow-up sessions)
        missing_receipts_rows = conn.execute("""
            SELECT id, patient_pin, visit_date, service_code, service_name, doctor_id, amount, amount_paid, payment_method
            FROM clinical_visits
            WHERE (receipt_number = '' OR receipt_number IS NULL OR receipt_number LIKE '%TBD%' OR receipt_number LIKE '%Pending%')
              AND COALESCE(TRIM(package_id), '') = ''
              AND LOWER(COALESCE(payment_method, '')) NOT LIKE '%package%'
              AND LOWER(COALESCE(payment_method, '')) NOT LIKE '%prepaid%'
            ORDER BY visit_date DESC
        """).fetchall()

        missing_receipts: list[dict[str, Any]] = []
        for r in missing_receipts_rows:
            pin = str(r["patient_pin"]).strip()
            missing_receipts.append({
                "visit_id": r["id"],
                "patient_pin": pin,
                "patient_name": patients_map.get(pin, {}).get("name", pin),
                "visit_date": r["visit_date"],
                "service_code": r["service_code"] or "",
                "service_name": r["service_name"] or "",
                "amount": float(r["amount"] or 0),
                "amount_paid": float(r["amount_paid"] or 0),
                "payment_method": r["payment_method"] or "Cash",
            })

        # 5. Missing Patient Info (Phone or District)
        missing_patient_info_rows = conn.execute("""
            SELECT pin, name, phone, district, target_sessions
            FROM clinical_patients
            WHERE phone = '' OR phone IS NULL OR district = '' OR district IS NULL
            ORDER BY name ASC
        """).fetchall()

        missing_patient_info: list[dict[str, Any]] = []
        for p in missing_patient_info_rows:
            pin = str(p["pin"]).strip()
            missing_fields = []
            if not p["phone"] or not str(p["phone"]).strip():
                missing_fields.append("phone")
            if not p["district"] or not str(p["district"]).strip():
                missing_fields.append("district")

            v_count = conn.execute("SELECT COUNT(*) FROM clinical_visits WHERE patient_pin = ?", (pin,)).fetchone()[0]
            missing_patient_info.append({
                "patient_pin": pin,
                "patient_name": p["name"],
                "missing_fields": missing_fields,
                "phone": p["phone"] or "",
                "district": p["district"] or "",
                "visits_count": v_count,
            })

        # 6. Incomplete Tariffs
        incomplete_tariffs_rows = conn.execute("""
            SELECT id, patient_pin, visit_date, service_code, service_name, amount, amount_paid, remaining_amount
            FROM clinical_visits
            WHERE amount <= 0
            ORDER BY visit_date DESC
        """).fetchall()

        incomplete_tariffs: list[dict[str, Any]] = []
        for r in incomplete_tariffs_rows:
            pin = str(r["patient_pin"]).strip()
            incomplete_tariffs.append({
                "visit_id": r["id"],
                "patient_pin": pin,
                "patient_name": patients_map.get(pin, {}).get("name", pin),
                "visit_date": r["visit_date"],
                "service_code": r["service_code"] or "",
                "service_name": r["service_name"] or "",
                "amount": float(r["amount"] or 0),
                "amount_paid": float(r["amount_paid"] or 0),
                "remaining_amount": float(r["remaining_amount"] or 0),
                "reason": "Tariff is 0.00 EGP or unbilled",
            })

        # 7. Flat issues list
        flat_issues: list[dict[str, Any]] = []

        # Duplicate Visits
        for dg in duplicate_visits:
            for v in dg["visits"][1:]:
                flat_issues.append({
                    "issue_id": f"dup_visit_{v['id']}",
                    "category": "duplicate_visit",
                    "category_label": "Duplicate Visit",
                    "severity": "critical",
                    "entity": "visit",
                    "entity_id": v["id"],
                    "patient_pin": dg["patient_pin"],
                    "patient_name": dg["patient_name"],
                    "date": dg["visit_date"],
                    "service_name": dg["service_name"],
                    "field_name": "Visit Session",
                    "current_value": f"ID #{v['id']} matches #{dg['visits'][0]['id']}",
                    "suggested_action": "delete_duplicate",
                    "details": f"Repeated visit on {dg['visit_date']} for {dg['service_name']}. Primary row is #{dg['visits'][0]['id']}.",
                })

        # Missing Clinicians
        _role_field_labels = {
            "doctor": "Attending Doctor (MD)",
            "nurse": "Attending Nurse (RN)",
            "lab": "Lab / Nursing Staff",
            "physio": "Physiotherapist (PT)",
        }
        for md in missing_doctors:
            proc_role = md.get("procedure_role", "clinician")
            flat_issues.append({
                "issue_id": f"miss_doc_{md['visit_id']}",
                "category": "missing_doctor",
                "category_label": "Missing Clinician",
                "severity": "warning",
                "entity": "visit",
                "entity_id": md["visit_id"],
                "patient_pin": md["patient_pin"],
                "patient_name": md["patient_name"],
                "date": md["visit_date"],
                "service_name": md["service_name"],
                "procedure_role": proc_role,
                "procedure_role_label": md.get("procedure_role_label", "Clinical Procedure"),
                "field_name": _role_field_labels.get(proc_role, "Attending Doctor / Staff"),
                "current_value": md["current_doctor_id"],
                "suggested_action": "assign_doctor",
                "suggested_value": md["suggested_doctor_id"],
                "details": f"Suggested: {md['suggested_doctor_name']}" if md["suggested_doctor_name"] else f"Assign {md.get('procedure_role_label', 'rostered clinician')}",
            })

        # Missing Receipts
        for mr in missing_receipts:
            flat_issues.append({
                "issue_id": f"miss_rcpt_{mr['visit_id']}",
                "category": "missing_receipt",
                "category_label": "Missing Receipt #",
                "severity": "info",
                "entity": "visit",
                "entity_id": mr["visit_id"],
                "patient_pin": mr["patient_pin"],
                "patient_name": mr["patient_name"],
                "date": mr["visit_date"],
                "service_name": mr["service_name"],
                "field_name": "Receipt / WCS Number",
                "current_value": "— None —",
                "suggested_action": "set_receipt",
                "details": f"Tariff: {mr['amount']:,.2f} EGP ({mr['payment_method']})",
            })

        # Missing Patient Info
        for mp in missing_patient_info:
            flat_issues.append({
                "issue_id": f"miss_pat_{mp['patient_pin']}",
                "category": "missing_patient_info",
                "category_label": "Missing Contact Info",
                "severity": "warning",
                "entity": "patient",
                "entity_id": mp["patient_pin"],
                "patient_pin": mp["patient_pin"],
                "patient_name": mp["patient_name"],
                "date": "—",
                "service_name": f"{mp['visits_count']} visits on file",
                "field_name": " & ".join(f.title() for f in mp["missing_fields"]),
                "current_value": "Missing in Registry",
                "suggested_action": "update_patient",
                "details": f"Phone: {mp['phone'] or 'Missing'} • District: {mp['district'] or 'Missing'}",
            })

        # Incomplete Tariffs
        for it in incomplete_tariffs:
            flat_issues.append({
                "issue_id": f"inc_tariff_{it['visit_id']}",
                "category": "incomplete_tariff",
                "category_label": "Zero Tariff",
                "severity": "warning",
                "entity": "visit",
                "entity_id": it["visit_id"],
                "patient_pin": it["patient_pin"],
                "patient_name": it["patient_name"],
                "date": it["visit_date"],
                "service_name": it["service_name"],
                "field_name": "Cash 26 Amount",
                "current_value": "0.00 EGP",
                "suggested_action": "update_amount",
                "details": it["reason"],
            })

        penalty = min(60.0, (len(duplicate_visits) * 1.5) + (len(missing_doctors) * 0.8) + (len(missing_receipts) * 0.2) + (len(missing_patient_info) * 1.0))
        health_score = round(max(30.0, 100.0 - penalty), 1)

        summary = {
            "total_issues": len(flat_issues),
            "duplicate_groups_count": len(duplicate_visits),
            "duplicate_rows_count": len(dup_visit_ids_set) - len(duplicate_visits),
            "duplicate_receipts_count": len(duplicate_receipts),
            "missing_doctors_count": len(missing_doctors),
            "missing_receipts_count": len(missing_receipts),
            "missing_patient_info_count": len(missing_patient_info),
            "incomplete_tariffs_count": len(incomplete_tariffs),
            "total_visits_audited": total_visits,
            "total_patients_audited": total_patients,
            "data_health_score": health_score,
        }

        return {
            "summary": summary,
            "duplicate_visits": duplicate_visits,
            "duplicate_receipts": duplicate_receipts,
            "missing_doctors": missing_doctors,
            "missing_receipts": missing_receipts,
            "missing_patient_info": missing_patient_info,
            "incomplete_tariffs": incomplete_tariffs,
            "all_issues_flat": flat_issues,
        }
    finally:
        if close_conn:
            conn.close()


def check_duplicate_visit_candidate(
    patient_pin: str,
    visit_date: str,
    service_code: str = "",
    exclude_id: int | None = None,
    receipt_number: str = "",
) -> list[dict[str, Any]]:
    """Checks whether one or more visits already exist for this patient on the specified date."""
    pin = str(patient_pin or "").strip()
    vd = str(visit_date or "").strip()
    sc = str(service_code or "").strip()
    if not pin or not vd:
        return []

    conn = get_connection()
    q = """
        SELECT id, patient_pin, doctor_id, visit_date, service_code, service_name, amount, receipt_number, notes
        FROM clinical_visits
        WHERE LOWER(TRIM(patient_pin)) = LOWER(TRIM(?)) AND LOWER(TRIM(visit_date)) = LOWER(TRIM(?))
    """
    params: list[Any] = [pin, vd]
    if sc:
        q += " AND LOWER(TRIM(service_code)) = LOWER(TRIM(?))"
        params.append(sc)
    if exclude_id is not None:
        q += " AND id != ?"
        params.append(int(exclude_id))

    rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    conn.close()
    # If candidate has a specific receipt #, exclude existing visits with a different receipt #
    cand_rcpt = str(receipt_number or "").strip().lower()
    if cand_rcpt and "tbd" not in cand_rcpt and "pending" not in cand_rcpt:
        rows = [
            r for r in rows
            if not str(r.get("receipt_number") or "").strip()
            or str(r.get("receipt_number") or "").strip().lower() == cand_rcpt
        ]
    # Allow up to 2 x 12-hour nursing shifts per day (Day + Night shift)
    if rows and all(_is_12h_shift_service(r.get("service_name", ""), r.get("service_code", "")) for r in rows) and len(rows) < 2:
        return []
    return rows


def quick_update_record(
    entity: str,
    entity_id: str | int,
    field: str,
    value: Any,
) -> dict[str, Any]:
    """Quickly updates a single field on a visit or patient in SQLite."""
    conn = get_connection()
    entity_clean = str(entity).strip().lower()
    field_clean = str(field).strip().lower()

    allowed_visit_fields = {
        "doctor_id", "receipt_number", "amount", "amount_paid", "remaining_amount",
        "notes", "payment_method", "duty_status", "visit_date", "next_visit_date", "service_code", "service_name"
    }
    allowed_patient_fields = {"phone", "district", "name", "target_sessions"}

    with conn:
        if entity_clean == "visit":
            if field_clean not in allowed_visit_fields:
                conn.close()
                raise ValueError(f"Field '{field}' is not allowed for visit updates.")
            conn.execute(
                f"UPDATE clinical_visits SET {field_clean} = ? WHERE id = ?",
                (value, int(entity_id))
            )
            sync_visit_to_request(conn, int(entity_id))
        elif entity_clean == "patient":
            if field_clean not in allowed_patient_fields:
                conn.close()
                raise ValueError(f"Field '{field}' is not allowed for patient updates.")
            conn.execute(
                f"UPDATE clinical_patients SET {field_clean} = ? WHERE pin = ?",
                (value, str(entity_id).strip())
            )
        else:
            conn.close()
            raise ValueError(f"Unknown entity type: '{entity}'")

    conn.close()
    return {"status": "success", "entity": entity_clean, "id": entity_id, "field": field_clean, "value": value}


def auto_fix_data_quality() -> dict[str, Any]:
    """Applies high-confidence auto-fixes for safe missing data:
    1. Infers patient districts from visit notes or existing patient records
    2. Infers unassigned doctors when patient had an active clinician in that service
    3. Standardizes payment method to 'Cash' if amount is paid but method was blank
    """
    try:
        backup_database(reason="pre_auto_fix")
    except Exception:
        pass
    conn = get_connection()
    fixed_count = 0
    actions_taken: list[str] = []

    ALEX_DISTRICTS = [
        "Smouha", "Miami", "Roushdy", "Gleem", "Sidi Gaber", "San Stefano",
        "Stanley", "Sporting", "Kafr Abdo", "Moharam Bek", "Sidi Bishr",
        "Montaza", "Mandara", "Asafra", "Agami", "Borg El Arab", "Alex West"
    ]

    with conn:
        # A) District inference from visit notes
        patients_no_dist = conn.execute("SELECT pin FROM clinical_patients WHERE district = '' OR district IS NULL").fetchall()
        for p in patients_no_dist:
            pin = p["pin"]
            notes_rows = conn.execute("SELECT notes FROM clinical_visits WHERE patient_pin = ? AND notes != ''", (pin,)).fetchall()
            found_district = ""
            for nr in notes_rows:
                n_text = str(nr["notes"] or "").lower()
                for d in ALEX_DISTRICTS:
                    if d.lower() in n_text:
                        found_district = d
                        break
                if found_district:
                    break
            if found_district:
                conn.execute("UPDATE clinical_patients SET district = ? WHERE pin = ?", (found_district, pin))
                fixed_count += 1
                actions_taken.append(f"Inferred district '{found_district}' for Patient PIN #{pin}")

        # B) Infer unassigned clinicians
        unassigned_visits = conn.execute("""
            SELECT id, patient_pin, service_type, visit_date
            FROM clinical_visits
            WHERE doctor_id = '' OR doctor_id IS NULL OR doctor_id LIKE '%UNASSIGNED%' OR doctor_id = '0'
        """).fetchall()

        for v in unassigned_visits:
            cand = conn.execute("""
                SELECT doctor_id FROM clinical_visits
                WHERE patient_pin = ? AND service_type = ? AND doctor_id != '' AND doctor_id NOT LIKE '%UNASSIGNED%' AND doctor_id != '0'
                ORDER BY visit_date DESC LIMIT 1
            """, (v["patient_pin"], v["service_type"])).fetchone()
            if cand and cand[0]:
                conn.execute("UPDATE clinical_visits SET doctor_id = ? WHERE id = ?", (cand[0], v["id"]))
                fixed_count += 1
                actions_taken.append(f"Auto-assigned Clinician '{cand[0]}' to Visit #{v['id']} based on prior patient roster")

        # C) Fix blank payment method if amount was paid
        conn.execute("""
            UPDATE clinical_visits
            SET payment_method = 'Cash'
            WHERE (payment_method = '' OR payment_method IS NULL) AND amount_paid > 0
        """)

    conn.close()
    return {"status": "success", "fixed_count": fixed_count, "actions": actions_taken}

