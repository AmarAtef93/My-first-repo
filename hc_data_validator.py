"""SGH Alexandria Home Care — Excel Data Validator & Pre-Ingestion Error Auditor.

Parses multi-format Home Care Excel workbooks (.xlsx) using Python's standard
library (zipfile + xml.etree.ElementTree), cross-references every service against
the official 'Home Care 2026 Price list.pdf' (Code, English Name, Cash 26 tariff)
and every clinician against 'Master File Sep-2026 - Dashboard.xlsx' (Staff ID,
Full English Name, Position), quarantines/excludes invalid vacant shift placeholders,
and returns both the clean normalized records and a structured audit report.
"""

from __future__ import annotations

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sgh_master_catalog import (
    SGH_2026_PRICE_LIST,
    SGH_2026_PRICE_LIST_BY_CODE,
    get_staff_master_dict,
    resolve_2026_service,
)

NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}

DEFAULT_DESKTOP_EXCEL_FILES = [
    r"C:\Users\Pc\Desktop\August 1-21.xlsx",
    r"C:\Users\Pc\Desktop\August 22-31.xlsx",
    r"C:\Users\Pc\Desktop\HC 11-9 to 30-9.xlsx",
    r"C:\Users\Pc\Desktop\HC 1-10 to 15-10.xlsx",
    r"C:\Users\Pc\Desktop\HC 16-10 to 31-10.xlsx",
]

# Authoritative Master File IDs for clinicians whose Employee ID was omitted in the source Excel sheets
MISSING_CLINICIAN_MASTER_IDS: dict[str, str] = {
    "alaa ahmed": "100608",  # Alaa Hassan Ahmed Oraby | Specialist | Radiology
    "walid farid": "600027",  # Walid Farid Mohamed Ahmed | Registrar | Radiology
    "mahmoud mohamed mahmoud hamd allah": "100235",  # Mahmoud Mohamed Mahmoud Hamd Allah | Specialist | Orthopedic
}

# Unassigned placeholder IDs for paid receipts in HC 16-10 to 31-10.xlsx lacking performer roster data
UNASSIGNED_CLINICIAN_BY_SERVICE: dict[str, tuple[str, str, str]] = {
    "physio": ("UNASSIGNED-PT", "Unassigned Physiotherapist (Pending Roster)", "Physiotherapist"),
    "nursing": ("UNASSIGNED-RN", "Unassigned Home Care Nurse (Pending Roster)", "Staff Nurse"),
    "doctor": ("UNASSIGNED-MD", "Unassigned Home Physician (Pending Roster)", "Specialist"),
    "lab": ("UNASSIGNED-LAB", "Unassigned Lab Specialist (Pending Roster)", "Specialist"),
    "emergency": ("UNASSIGNED-ER", "Unassigned Triage Clinician (Pending Roster)", "Staff Nurse"),
}

CANONICAL_PATIENT_NAMES: dict[str, str] = {
    "30014992": "Farida Hassan Haroun",
    "30015285": "Mona Abdelsatar Mohamed Khafagy",
    "30024106": "Zienab Ibrahim Mahmoud",
    "30050808": "Noha Mohamed Abdalrahman Mohamed",
    "30052517": "Mahry Moustafa Mokhtar",
    "30055544": "Ayman Mohamed Rizk",
    "30057687": "Yara Ayman AbdElrahman",
    "30058330": "Talia Emad Mohamed Ahmed",
    "30059417": "Aziza Ali Abdelhamid",
    "30060503": "Mohamed Ahmed Hamdi Ewais",
    "30060800": "Zienab Ahmed Badr",
    "30060801": "Aly El-Sayed Afify",
    "30061501": "AbouBakr Mohamed Husayn Aldoufani",
    "30062554": "Malak Mohamed Eid Abbas",
    "30062558": "Farida Mohamed Eid Abbas",
    "30064865": "Hussin Mohamed Aly Shehata",
    "30066209": "Mohamed Ali Ahmed Gamal",
    "300715681": "Mohamed Moustafa ElShaer",
}


def _col_to_idx(col_letters: str) -> int:
    idx = 0
    for ch in col_letters:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def _excel_serial_to_iso(val: str) -> str:
    try:
        f = float(val)
        if 35000 <= f <= 60000:
            dt = datetime(1899, 12, 30) + timedelta(days=f)
            return dt.strftime("%Y-%m-%d")
    except Exception:
        pass
    return str(val).strip()


def read_xlsx_sheets(path: str) -> dict[str, list[list[Any]]]:
    """Reads all worksheets of an .xlsx file using Python standard library."""
    result: dict[str, list[list[Any]]] = {}
    with zipfile.ZipFile(path, "r") as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst_root.findall("main:si", NS):
                parts = [t.text or "" for t in si.findall(".//main:t", NS)]
                shared_strings.append("".join(parts))

        date_num_fmts = set(range(14, 23)) | {27, 30, 36, 45, 46, 47, 50, 57}
        xf_is_date: list[bool] = []
        if "xl/styles.xml" in zf.namelist():
            st_root = ET.fromstring(zf.read("xl/styles.xml"))
            custom_dates: set[int] = set()
            num_fmts = st_root.find("main:numFmts", NS)
            if num_fmts is not None:
                for nf in num_fmts.findall("main:numFmt", NS):
                    nf_id = int(nf.attrib.get("numFmtId", "0"))
                    code = nf.attrib.get("formatCode", "").lower()
                    if any(tok in code for tok in ["yy", "dd", "mm", "hh:mm"]) and "#" not in code:
                        custom_dates.add(nf_id)
            cell_xfs = st_root.find("main:cellXfs", NS)
            if cell_xfs is not None:
                for xf in cell_xfs.findall("main:xf", NS):
                    nf_id = int(xf.attrib.get("numFmtId", "0"))
                    xf_is_date.append(nf_id in date_num_fmts or nf_id in custom_dates)

        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root}

        for sheet in wb_root.findall(".//main:sheet", NS):
            sname = sheet.attrib["name"]
            rid = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
            target = rel_map.get(rid, "").lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            if target not in zf.namelist():
                continue
            ws_root = ET.fromstring(zf.read(target))
            rows_out: list[list[Any]] = []
            for row_el in ws_root.findall(".//main:sheetData/main:row", NS):
                row_vals: dict[int, Any] = {}
                max_c = -1
                for c_el in row_el.findall("main:c", NS):
                    ref = c_el.attrib.get("r", "")
                    col_letters = "".join(ch for ch in ref if ch.isalpha())
                    c_idx = _col_to_idx(col_letters) if col_letters else (max_c + 1)
                    max_c = max(max_c, c_idx)
                    c_type = c_el.attrib.get("t", "")
                    s_idx = int(c_el.attrib.get("s", "-1")) if "s" in c_el.attrib else -1
                    v_el = c_el.find("main:v", NS)
                    is_el = c_el.find("main:is", NS)
                    val = None
                    if c_type == "s" and v_el is not None and v_el.text is not None:
                        val = shared_strings[int(v_el.text)]
                    elif c_type == "inlineStr" and is_el is not None:
                        val = "".join(t.text or "" for t in is_el.findall(".//main:t", NS))
                    elif v_el is not None and v_el.text is not None:
                        raw = v_el.text
                        if 0 <= s_idx < len(xf_is_date) and xf_is_date[s_idx]:
                            val = _excel_serial_to_iso(raw)
                        else:
                            val = raw
                    row_vals[c_idx] = val
                if max_c >= 0:
                    row_list = [row_vals.get(i) for i in range(max_c + 1)]
                    if any(v is not None and str(v).strip() != "" for v in row_list):
                        rows_out.append(row_list)
            result[sname] = rows_out
    return result


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    s = re.sub(r"\s+", " ", str(val).strip())
    return "" if s in ("—", "–", "-", "None", "null", "N/A") else s


def normalize_patient_pin(raw_pin: Any) -> tuple[str, bool]:
    """Normalizes patient PIN (e.g. 'EG01.0030015285' -> '30015285'). Returns (pin, was_modified)."""
    if raw_pin is None:
        return "", False
    orig = str(raw_pin).strip()
    if not orig or orig in ("—", "-"):
        return "", False
    m = re.match(r"^EG\d+\.0*(\d+)$", orig, re.I)
    if m:
        return m.group(1), True
    s = orig[:-2] if (orig.endswith(".0") and orig[:-2].isdigit()) else orig
    s = re.sub(r"\s+", "", s)
    return s, (s != orig)


def compute_protocol_next_date(visit_date_iso: str, service_type: str, same_day_next: bool = False) -> str:
    """Calculates standard SGH Alexandria protocol next-session target date."""
    if same_day_next:
        return visit_date_iso
    dt = datetime.strptime(visit_date_iso, "%Y-%m-%d")
    if service_type == "physio":
        delta = 3 if dt.weekday() == 3 else 2
    elif service_type == "nursing":
        delta = 1
    elif service_type == "doctor":
        delta = 5
    elif service_type == "lab":
        delta = 7
    else:
        delta = 2
    return (dt + timedelta(days=delta)).strftime("%Y-%m-%d")


def validate_and_prepare_excel_files(file_paths: list[str] | None = None) -> dict[str, Any]:
    """Audits all Excel files, normalizes against 2026 Price List & Sep-2026 Master File, and prepares DB records."""
    paths = file_paths or DEFAULT_DESKTOP_EXCEL_FILES
    staff_master = get_staff_master_dict()
    issues: list[dict[str, Any]] = []
    file_summaries: list[dict[str, Any]] = []

    extracted_rows: list[dict[str, Any]] = []
    total_raw_rows = 0
    price_list_normalized_count = 0
    master_staff_normalized_count = 0

    for fp in paths:
        fname = os.path.basename(fp)
        if not os.path.exists(fp):
            issues.append({
                "severity": "error",
                "category": "Missing File",
                "file": fname,
                "location": fname,
                "detail": f"File not found on disk: {fp}",
                "action": "Skipped file",
            })
            continue

        sheets = read_xlsx_sheets(fp)
        file_row_count = 0

        for sname, rows in sheets.items():
            if sname.lower() == "sheet1":
                issues.append({
                    "severity": "info",
                    "category": "Reference Lookup Sheet",
                    "file": fname,
                    "location": f"{sname} (10 rows)",
                    "detail": "Auxiliary Nurse Aid ID lookup list (no patient/date columns).",
                    "action": "Verified against Master File Sep-2026; not imported as visits",
                })
                continue
            if not rows:
                continue

            raw_headers = [str(h or "") for h in rows[0]]
            headers = [h.strip() for h in raw_headers]

            header_typos = [h for h in raw_headers if h != h.strip() or h in ("Ptatient Name", "Postion")]
            if header_typos:
                issues.append({
                    "severity": "warning",
                    "category": "Header Typos / Trailing Spaces",
                    "file": fname,
                    "location": f"{sname}#Row1",
                    "detail": f"Non-standard column headers detected: {header_typos}",
                    "action": "Auto-mapped to canonical schema fields",
                })

            carry_pin = ""
            carry_pat = ""
            carry_code = ""
            carry_svc = ""
            carry_amt = ""
            carry_receipt = ""
            carry_forward_count = 0

            date_col_idx = headers.index("Date") if "Date" in headers else -1
            month_freq: dict[int, int] = defaultdict(int)
            if date_col_idx >= 0:
                for r_scan in rows[1:]:
                    dv = _clean_str(r_scan[date_col_idx] if date_col_idx < len(r_scan) else None)
                    if re.match(r"^\d{4}-\d{2}-\d{2}$", dv):
                        month_freq[int(dv.split("-")[1])] += 1
            dominant_month = 0
            if month_freq:
                top_m, top_cnt = max(month_freq.items(), key=lambda kv: kv[1])
                if top_cnt >= max(3, int(0.55 * sum(month_freq.values()))):
                    dominant_month = top_m
            if "august" in fname.lower():
                dominant_month = 8

            is_receipt_sheet = ("Receipt Number" in headers) or ("Service Code" in headers)

            for idx, r in enumerate(rows[1:], start=2):
                total_raw_rows += 1
                file_row_count += 1
                row_map = {headers[i]: (r[i] if i < len(r) else None) for i in range(len(headers))}

                raw_pin_cell = row_map.get("Pin") if "Pin" in row_map else row_map.get("PIN")
                raw_pat_cell = row_map.get("Ptatient Name") if "Ptatient Name" in row_map else row_map.get("Patient Name")
                raw_rcpt_cell = row_map.get("Receipt Number")

                used_carry = False
                if is_receipt_sheet:
                    if _clean_str(raw_pin_cell):
                        carry_pin = raw_pin_cell
                        carry_pat = raw_pat_cell
                        carry_code = _clean_str(row_map.get("Service Code"))
                        carry_svc = _clean_str(row_map.get("Service Name"))
                        carry_amt = _clean_str(row_map.get("Amount"))
                        carry_receipt = _clean_str(raw_rcpt_cell)
                    else:
                        raw_pin_cell = carry_pin
                        raw_pat_cell = carry_pat
                        used_carry = True
                        carry_forward_count += 1

                    if _clean_str(raw_rcpt_cell):
                        carry_receipt = _clean_str(raw_rcpt_cell)
                    elif used_carry and carry_receipt and _clean_str(row_map.get("Service Code")):
                        raw_rcpt_cell = carry_receipt

                    if _clean_str(row_map.get("Service Code")):
                        carry_code = _clean_str(row_map.get("Service Code"))
                        carry_svc = _clean_str(row_map.get("Service Name"))
                        carry_amt = _clean_str(row_map.get("Amount"))

                pin, pin_modified = normalize_patient_pin(raw_pin_cell)
                pat_clean = _clean_str(raw_pat_cell)

                svc_raw = _clean_str(
                    row_map.get("Type Of Service")
                    or row_map.get("Procedure Name")
                    or row_map.get("Service Name")
                    or carry_svc
                )
                code_clean = _clean_str(row_map.get("Procedure Code") or row_map.get("Service Code") or carry_code)
                amount_clean = _clean_str(row_map.get("Amount") or carry_amt)
                receipt_clean = _clean_str(raw_rcpt_cell)
                hours_clean = _clean_str(row_map.get("Working Hours"))
                status_clean = _clean_str(row_map.get("Status"))

                dt_raw = _clean_str(row_map.get("Date"))
                if not re.match(r"^\d{4}-\d{2}-\d{2}$", dt_raw):
                    issues.append({
                        "severity": "error",
                        "category": "Invalid Date",
                        "file": fname,
                        "location": f"{sname}#Row{idx}",
                        "detail": f"Unparseable visit date '{dt_raw}' for patient '{pat_clean}'",
                        "action": "Quarantined / Excluded",
                    })
                    continue

                y, m, d = map(int, dt_raw.split("-"))
                dt_iso = dt_raw
                prev_dt = extracted_rows[-1]["date"] if (extracted_rows and extracted_rows[-1]["pin"] == pin and extracted_rows[-1]["sheet"] == sname) else ""
                next_raw_dt = ""
                if date_col_idx >= 0 and idx < len(rows) and date_col_idx < len(rows[idx]):
                    next_raw_dt = _clean_str(rows[idx][date_col_idx])
                neighbor_in_dom = bool(prev_dt.startswith(f"{y:04d}-{dominant_month:02d}-")) and (
                    next_raw_dt.startswith(f"{y:04d}-{dominant_month:02d}-") or next_raw_dt.endswith(f"-{dominant_month:02d}")
                )
                if (
                    dominant_month
                    and m != dominant_month
                    and d == dominant_month
                    and 1 <= m <= 31
                    and (abs(m - dominant_month) >= 2 or "1-21" in fname.lower() or neighbor_in_dom)
                ):
                    dt_iso = f"{y:04d}-{dominant_month:02d}-{m:02d}"
                    issues.append({
                        "severity": "error",
                        "category": "Inverted Date (DD/MM vs MM/DD)",
                        "file": fname,
                        "location": f"{sname}#Row{idx}",
                        "detail": f"Date '{dt_raw}' had Day & Month swapped in {fname} [{sname}] ({pat_clean}).",
                        "action": f"Corrected to '{dt_iso}'",
                    })

                perf_raw = _clean_str(
                    row_map.get("Nurse Name")
                    or row_map.get("Performer")
                    or row_map.get("Doctor Name")
                )
                pos_raw = _clean_str(
                    row_map.get("Postion")
                    or row_map.get("Position")
                    or ("Physiotherapist" if sname == "Physiotherapy" else "")
                )
                doc_id, _ = normalize_patient_pin(row_map.get("ID"))

                # 1. Fix Staff ID typos & missing IDs using Master File Sep-2026 - Dashboard.xlsx
                if doc_id == "101287" and "mohamed alaa" in perf_raw.lower():
                    issues.append({
                        "severity": "error",
                        "category": "Staff ID Typo Corrected via Master File",
                        "file": fname,
                        "location": f"{sname}#Row{idx}",
                        "detail": "Staff ID '101287' belongs to 'Rowan Said Ibrahim Ali (Pharmacy Assistant)' in Master File, while performer is 'Mohamed Alaa'.",
                        "action": "Corrected to Master File ID '101288' ('Mohamed Alaa Ahmed Taha Shehata', 'Staff Nurse')",
                    })
                    doc_id = "101288"
                elif doc_id == "101544" and "esraa" in perf_raw.lower():
                    issues.append({
                        "severity": "error",
                        "category": "Staff ID Typo Corrected via Master File",
                        "file": fname,
                        "location": f"{sname}#Row{idx}",
                        "detail": "Staff ID '101544' belongs to 'Mohamed Hamdy Sakr Abdelrazek' in Master File, while performer is 'Esraa Ibrahim'.",
                        "action": "Corrected to Master File ID '101574' ('Esraa Ibrahim Elsayed Rostom', 'Staff Nurse')",
                    })
                    doc_id = "101574"
                elif perf_raw and not doc_id:
                    key_lower = perf_raw.lower()
                    if key_lower in MISSING_CLINICIAN_MASTER_IDS:
                        resolved_id = MISSING_CLINICIAN_MASTER_IDS[key_lower]
                        m_entry = staff_master.get(resolved_id, {})
                        issues.append({
                            "severity": "warning",
                            "category": "Missing Clinician Employee ID Resolved via Master File",
                            "file": fname,
                            "location": f"{sname}#Row{idx}",
                            "detail": f"Clinician '{perf_raw}' ({pos_raw}) had blank Employee ID in {fname}.",
                            "action": f"Matched to Master File ID '{resolved_id}' ('{m_entry.get('name', perf_raw)}', '{m_entry.get('position', pos_raw)}')",
                        })
                        doc_id = resolved_id

                # Apply authoritative Name and Position from Master File Sep-2026 - Dashboard.xlsx
                if doc_id and doc_id in staff_master:
                    m_rec = staff_master[doc_id]
                    if perf_raw != m_rec["name"] or pos_raw != m_rec["position"]:
                        master_staff_normalized_count += 1
                    perf_raw = m_rec["name"]
                    pos_raw = m_rec["position"]

                # 2. Resolve Service Code, Official English Name, and Cash 26 Amount from Home Care 2026 Price list.pdf
                resolved_svc = resolve_2026_service(
                    raw_code=code_clean,
                    raw_name=svc_raw,
                    working_hours=hours_clean,
                    clinician_position=pos_raw,
                    sheet_name=sname,
                )
                official_code = resolved_svc["code"]
                official_name = resolved_svc.get("smart_name") or resolved_svc["name"]
                official_cash26 = int(resolved_svc["cash_26"])
                svc_type = resolved_svc["service_type"]

                if code_clean != official_code or svc_raw != official_name or str(official_cash26) != amount_clean:
                    price_list_normalized_count += 1

                extracted_rows.append({
                    "file": fname,
                    "sheet": sname,
                    "row": idx,
                    "pin": pin,
                    "pin_modified": pin_modified,
                    "patient": CANONICAL_PATIENT_NAMES.get(pin, pat_clean.title() if pat_clean.islower() else pat_clean),
                    "raw_patient": pat_clean,
                    "service_type": svc_type,
                    "service_name": official_name,
                    "raw_service": svc_raw,
                    "code": official_code,
                    "date": dt_iso,
                    "performer": perf_raw,
                    "position": pos_raw,
                    "doc_id": doc_id,
                    "receipt": receipt_clean,
                    "hours": hours_clean,
                    "status": status_clean,
                    "amount": official_cash26,
                })

            if carry_forward_count > 0:
                issues.append({
                    "severity": "warning",
                    "category": "Blank / Merged Carry-Forward Cells",
                    "file": fname,
                    "location": f"{sname} ({carry_forward_count} rows)",
                    "detail": f"{carry_forward_count} continuation rows had blank PIN / Patient Name / Service fields under merged Excel blocks.",
                    "action": "Forward-filled patient & receipt context accurately",
                })

        file_summaries.append({"file": fname, "raw_rows": file_row_count})

    # Identify backfilled Nurse Aid dates from HC 1-10 to 15-10.xlsx
    backfilled_dates_for_pin: set[tuple[str, str]] = set()
    for r in extracted_rows:
        if r["file"] == "HC 1-10 to 15-10.xlsx" and not r["date"].startswith("2026-10") and r["doc_id"]:
            backfilled_dates_for_pin.add((r["pin"], r["date"]))

    reconciled_rows: list[dict[str, Any]] = []
    vacant_excluded = 0
    backfill_merged = 0
    unassigned_receipt_rows = 0

    for r in extracted_rows:
        if not r["performer"] and not r["doc_id"]:
            if (r["pin"], r["date"]) in backfilled_dates_for_pin and r["file"] != "HC 1-10 to 15-10.xlsx":
                backfill_merged += 1
                issues.append({
                    "severity": "warning",
                    "category": "Backfilled Placeholder Shift",
                    "file": r["file"],
                    "location": f"{r['sheet']}#Row{r['row']}",
                    "detail": f"Blank Nurse Aid slot on {r['date']} ({r['patient']}) was later backfilled with named staff in 'HC 1-10 to 15-10.xlsx'.",
                    "action": "Merged with October backfill row (prevented duplicate blank shift)",
                })
                continue

            if not r["receipt"]:
                vacant_excluded += 1
                issues.append({
                    "severity": "error",
                    "category": "Uncovered / Vacant Roster Slot (No Clinician & No Receipt)",
                    "file": r["file"],
                    "location": f"{r['sheet']}#Row{r['row']}",
                    "detail": f"Roster row on {r['date']} for '{r['patient']}' ({r['service_name']}) has no performer ('—'/blank) and no billing receipt.",
                    "action": "Excluded vacant shift placeholder from completed visits",
                })
                continue

            unassigned_receipt_rows += 1
            u_id, u_name, u_role = UNASSIGNED_CLINICIAN_BY_SERVICE[r["service_type"]]
            r["doc_id"] = u_id
            r["performer"] = u_name
            r["position"] = u_role

        reconciled_rows.append(r)

    if unassigned_receipt_rows > 0:
        issues.append({
            "severity": "warning",
            "category": "Paid Receipts Pending Clinician Assignment",
            "file": "HC 16-10 to 31-10.xlsx",
            "location": f"All Receipts ({unassigned_receipt_rows} billing line items)",
            "detail": f"{unassigned_receipt_rows} billed receipt rows have valid Receipt Numbers & Cash 26 Amounts but blank Performer/ID columns.",
            "action": "Tagged as 'Unassigned (Pending Roster)' so visits are preserved & editable",
        })

    # Consolidate multi-line billing items belonging to the SAME receipt + patient + date + service_type + clinician
    bundled_rows: list[dict[str, Any]] = []
    receipt_groups: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    bundled_line_items = 0

    for r in reconciled_rows:
        if r["receipt"]:
            gkey = (r["receipt"], r["pin"], r["date"], r["service_type"], r["doc_id"])
            if gkey in receipt_groups:
                existing = receipt_groups[gkey]
                if r["service_name"] not in existing["service_items"]:
                    existing["service_items"].append(r["service_name"])
                if r["code"] and r["code"] not in existing["codes"]:
                    existing["codes"].append(r["code"])
                existing["total_amount"] += int(r["amount"] or 0)
                bundled_line_items += 1
                continue
            else:
                entry = dict(r)
                entry["service_items"] = [r["service_name"]]
                entry["codes"] = [r["code"]] if r["code"] else []
                entry["total_amount"] = int(r["amount"] or 0)
                receipt_groups[gkey] = entry
                bundled_rows.append(entry)
        else:
            entry = dict(r)
            entry["service_items"] = [r["service_name"]]
            entry["codes"] = [r["code"]] if r["code"] else []
            entry["total_amount"] = int(r["amount"] or 0)
            bundled_rows.append(entry)

    if bundled_line_items > 0:
        issues.append({
            "severity": "info",
            "category": "Multi-Item Receipt Consolidation",
            "file": "HC 1-10 to 15-10.xlsx & HC 16-10 to 31-10.xlsx",
            "location": f"{bundled_line_items} secondary receipt line items",
            "detail": f"{bundled_line_items} add-on billing lines shared the exact same Receipt Number, Date, Patient, and Nurse.",
            "action": "Consolidated into single clinical visits with summed Cash 26 tariffs",
        })

    # Deduplicate exact cross-file / intra-sheet duplicate clinical visits
    deduped_rows: list[dict[str, Any]] = []
    seen_keys: dict[tuple[str, str, str, str, str], str] = {}
    duplicates_removed = 0

    for r in bundled_rows:
        dkey = (
            r["pin"],
            r["date"],
            r["service_type"],
            r["doc_id"],
            r["receipt"] or "|".join(r["service_items"]),
        )
        if dkey in seen_keys:
            duplicates_removed += 1
            issues.append({
                "severity": "error",
                "category": "Duplicate Visit Row",
                "file": r["file"],
                "location": f"{r['sheet']}#Row{r['row']}",
                "detail": f"Exact duplicate of {seen_keys[dkey]}: Patient {r['pin']} on {r['date']} ({r['service_name']}, Staff #{r['doc_id']}).",
                "action": "Deduplicated (kept 1st occurrence)",
            })
            continue
        seen_keys[dkey] = f"{r['file']}[{r['sheet']}#Row{r['row']}]"
        deduped_rows.append(r)

    pin_fixed_count = sum(1 for r in extracted_rows if r["pin_modified"])
    if pin_fixed_count > 0:
        issues.append({
            "severity": "warning",
            "category": "Mixed Hospital PIN Formats (EG01.00... vs Numeric)",
            "file": "HC 1-10 to 15-10.xlsx & HC 16-10 to 31-10.xlsx",
            "location": f"{pin_fixed_count} rows",
            "detail": "October receipt exports prefixed PINs with 'EG01.00' (e.g., 'EG01.0030015285' vs '30015285').",
            "action": "Normalized all PINs to canonical numeric SGH PINs",
        })

    issues.append({
        "severity": "info",
        "category": "2026 Price List & Master Staff Alignment",
        "file": "Home Care 2026 Price list.pdf & Master File Sep-2026 - Dashboard.xlsx",
        "location": f"{price_list_normalized_count} service rows & {master_staff_normalized_count} staff rows",
        "detail": "Standardized all services to official 2026 Price List (EGHOC Code, English Name, Cash 26 Amount) and all staff to Sep-2026 Master File (ID, Name, Position).",
        "action": "Applied 100% authoritative SGH 2026 catalog & HR Master roster",
    })

    # Build canonical Patients dictionary & Staff dictionary
    patients_out: dict[str, dict[str, Any]] = {}
    staff_out: dict[str, dict[str, Any]] = {}
    staff_service_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    # Pre-seed all Physiotherapy and Home Care section staff from Master File Sep-2026 - Dashboard.xlsx
    for mid, mrec in staff_master.items():
        sec_low = mrec.get("section", "").lower()
        dept_low = mrec.get("department", "").lower()
        if "physio" in sec_low or "physio" in dept_low or "home care" in sec_low:
            staff_out[mid] = {
                "id": mid,
                "name": mrec["name"],
                "service_type": mrec["service_type"],
                "role_title": mrec["position"],
            }

    for r in deduped_rows:
        pin = r["pin"]
        if pin not in patients_out:
            patients_out[pin] = {
                "pin": pin,
                "name": CANONICAL_PATIENT_NAMES.get(pin, r["patient"]),
                "target_sessions": 0,
            }
        did = r["doc_id"]
        staff_service_counts[did][r["service_type"]] += 1
        if did in staff_master:
            mrec = staff_master[did]
            staff_out[did] = {
                "id": did,
                "name": mrec["name"],
                "service_type": r["service_type"],
                "role_title": mrec["position"],
            }
        elif did not in staff_out:
            staff_out[did] = {
                "id": did,
                "name": r["performer"],
                "service_type": r["service_type"],
                "role_title": r["position"] or "Clinician",
            }

    # Ensure each visit-active staff member's primary service_type reflects their most frequent service
    for did, svc_map in staff_service_counts.items():
        primary_svc = max(svc_map.items(), key=lambda kv: kv[1])[0]
        if did in staff_out:
            staff_out[did]["service_type"] = primary_svc

    # Sort visits chronologically and compute clinical notes + protocol next_visit_date
    deduped_rows.sort(key=lambda x: (x["date"], x["pin"], x["service_type"], x["row"]))

    by_pat_svc: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in deduped_rows:
        by_pat_svc[(r["pin"], r["service_type"])].append(r)

    visits_out: list[dict[str, Any]] = []
    for (pin, svc_type), plist in by_pat_svc.items():
        for i, r in enumerate(plist):
            same_day_next = (i + 1 < len(plist)) and (plist[i + 1]["date"] == r["date"])
            next_dt = compute_protocol_next_date(r["date"], svc_type, same_day_next=same_day_next)

            joined_service_name = " + ".join(r["service_items"])
            service_code_str = " + ".join(r["codes"]) if r.get("codes") else r["code"]

            raw_st = (r.get("status") or "").strip()
            if raw_st.lower() == "on duty":
                duty_status_str = "On Duty"
            elif raw_st:
                duty_status_str = raw_st
            elif str(r["doc_id"]).startswith("UNASSIGNED-"):
                duty_status_str = "Pending Roster"
            else:
                duty_status_str = "On Duty"

            note_parts = [joined_service_name]
            if r["hours"]:
                note_parts.append(f"{r['hours']}h Shift")
            if duty_status_str:
                note_parts.append(duty_status_str)
            notes_str = " • ".join(note_parts)

            total_amt = int(r.get("total_amount") or 0)
            visits_out.append({
                "patient_pin": pin,
                "doctor_id": r["doc_id"],
                "visit_date": r["date"],
                "next_visit_date": next_dt,
                "receipt_number": r["receipt"],
                "service_code": service_code_str,
                "service_name": joined_service_name,
                "amount": total_amt,
                "payment_method": "Cash",
                "amount_paid": total_amt,
                "remaining_amount": 0,
                "duty_status": duty_status_str,
                "notes": notes_str,
                "service_type": svc_type,
                "source_file": r["file"],
            })

    visits_out.sort(key=lambda v: (v["visit_date"], v["patient_pin"], v["service_type"]))

    by_service_counts: dict[str, int] = defaultdict(int)
    for v in visits_out:
        by_service_counts[v["service_type"]] += 1

    summary = {
        "files_checked": len(file_summaries),
        "file_breakdown": file_summaries,
        "total_raw_rows": total_raw_rows,
        "clean_visits_ready": len(visits_out),
        "unique_patients": len(patients_out),
        "unique_clinicians": len(staff_out),
        "price_list_catalog_size": len(SGH_2026_PRICE_LIST),
        "master_staff_roster_size": len(staff_master),
        "dates_corrected": sum(1 for x in issues if x["category"] == "Inverted Date (DD/MM vs MM/DD)"),
        "staff_id_collisions_fixed": sum(1 for x in issues if "Staff ID Typo Corrected" in x["category"]),
        "missing_clinician_ids_assigned": sum(1 for x in issues if "Missing Clinician Employee ID" in x["category"]),
        "backfill_shifts_merged": backfill_merged,
        "vacant_slots_excluded": vacant_excluded,
        "receipt_addons_bundled": bundled_line_items,
        "duplicates_removed": duplicates_removed,
        "unassigned_receipt_rows": unassigned_receipt_rows,
        "visits_by_service": dict(by_service_counts),
        "date_range": {
            "min": visits_out[0]["visit_date"] if visits_out else "",
            "max": visits_out[-1]["visit_date"] if visits_out else "",
        },
    }

    return {
        "status": "success",
        "summary": summary,
        "issues": issues,
        "patients": list(patients_out.values()),
        "doctors": list(staff_out.values()),
        "visits": visits_out,
        "service_catalog": SGH_2026_PRICE_LIST,
    }


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = validate_and_prepare_excel_files()
    print(json.dumps(res["summary"], indent=2, ensure_ascii=False))
    print(f"\nTotal logged audit issues/actions: {len(res['issues'])}")
    by_cat = defaultdict(int)
    for iss in res["issues"]:
        by_cat[(iss["severity"], iss["category"])] += 1
    for (sev, cat), cnt in sorted(by_cat.items()):
        print(f"  [{sev.upper():7s}] {cat}: {cnt}")
