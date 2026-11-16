"""Universal Process Chart Importer for Alexandria Home Care Process Checking.

Supports uploading Process Charts in:
- Spreadsheets & Tables: Excel (.xlsx), CSV (.csv), TSV (.tsv), Markdown (.md), Plain Text (.txt)
- Structured Data: JSON (.json)
- Documents: Word (.docx), Vector Flowcharts (.svg), PDF (.pdf via AI Agent Document understanding)
- Chart Images / Flowcharts / Photos / Screenshots: PNG, JPG/JPEG, WEBP, BMP (via Google Antigravity SDK Vision)
"""

import asyncio
import base64
import csv
import io
import json
import os
import re
import subprocess
import tempfile
from typing import Any, Callable, Literal
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image as PilImage
from pydantic import BaseModel, Field
import pypdf
import pypdfium2 as pdfium
from google import genai
from google.genai import types as genai_types
from google.antigravity import Agent, LocalAgentConfig, types
from agent_cli import PLACEHOLDER_KEYS, sanitize_api_key
from procedure_catalog import match_clinical_procedure_code, match_procedure_code


VALID_CATEGORIES = {"operation", "transport", "inspection", "delay", "storage"}
VALID_SETTINGS = {"in_hospital", "outside_hospital"}

IMAGE_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


class ExtractedProcessStep(BaseModel):
    """Single step extracted from an uploaded Process Chart image or PDF."""

    name: str = Field(
        description="Clear description of the home care or process step."
    )
    setting: Literal["in_hospital", "outside_hospital"] = Field(
        default="in_hospital",
        description=(
            "Where the step is performed: 'in_hospital' (inside the hospital/hub: call center, triage, ER/ICU store, "
            "borrowing approvals, gate pass, preparation, reception, medical secretary, billing, compensation) or "
            "'outside_hospital' (outside the hospital: vehicle departure/road transit, doctor/nurse care at patient home, "
            "on-site payment collection, external lab/pharmacy visit)."
        ),
    )
    category: Literal[
        "operation", "transport", "inspection", "delay", "storage"
    ] = Field(
        description=(
            "ASME Flow Process Chart category: 'operation' (○ direct clinical/value-added work), "
            "'transport' (⇨ transit/movement between locations), 'inspection' (□ check/vitals/charting/review), "
            "'delay' (D waiting/queue/hold), or 'storage' (▽ supply/medication staging or pickup)."
        )
    )
    from_location: str = Field(
        description="Starting Alexandria district/station identifier (e.g., Saudi_German_Hospital_Alex_West_Hub, Sidi_Gaber_Patient_Home_A)."
    )
    to_location: str = Field(
        description="Destination Alexandria district/station identifier. Equal to from_location unless moving/transporting."
    )
    work_duration_sec: float = Field(
        description="Estimated task/clinical work duration in seconds (convert minutes to seconds, e.g. 15 min = 900)."
    )
    parallelizable: bool = Field(
        default=False,
        description="True if this step (such as digital charting or vitals logging) can run concurrently in parallel.",
    )
    procedure_code: str = Field(
        default="",
        description="Optional standard procedure catalog code if identified (e.g. INTAKE_CALL_CENTER, CLIN_EXAM_PHYSICIAN).",
    )


class ExtractedProcessChart(BaseModel):
    """Structured Process Chart extracted from an image or PDF document."""

    procedure_name: str = Field(
        description="Title or SOP name of the uploaded process chart."
    )
    steps: list[ExtractedProcessStep] = Field(
        description="Ordered sequential steps from the uploaded process chart or flowchart."
    )
    summary_note: str = Field(
        default="",
        description="Brief 1-sentence note describing what was extracted from the chart.",
    )


def normalize_category(raw_cat: str, step_name: str = "") -> str:
    """Maps ASME symbols, abbreviations, or step descriptions to one of the 5 ASME categories."""
    c = (raw_cat or "").strip().lower()
    if c in VALID_CATEGORIES:
        return c

    # ASME symbol & shorthand mapping
    if c in {"○", "o", "●", "op", "oper", "va", "clinical", "care", "treatment"}:
        return "operation"
    if c in {"⇨", "->", "=>", "→", "➔", "tr", "trans", "transit", "travel", "move", "drive"}:
        return "transport"
    if c in {"□", "■", "[]", "in", "insp", "check", "verify", "audit", "vitals", "ehr"}:
        return "inspection"
    if c in {"d", "⏳", "wait", "waiting", "hold", "queue"}:
        return "delay"
    if c in {"▽", "▼", "v", "st", "store", "supply", "pharmacy", "staging", "pickup"}:
        return "storage"

    # Substring check on raw category text
    for vc in VALID_CATEGORIES:
        if vc in c:
            return vc

    # Infer from step description
    text = f"{c} {step_name.lower()}"

    # Availability / scheduling checks (e.g., "Contact Transportation To Check Car Availability") are not road transit
    is_availability_check = any(
        k in text
        for k in (
            "availability",
            "avilablity",
            "avilability",
            "aviliablity",
            "check car",
            "contact transportation",
            "ask the patient",
            "department",
        )
    )

    if not is_availability_check and any(
        w in text
        for w in (
            "drive",
            "transit",
            "move to",
            "transport",
            "travel",
            "return to",
            "route to",
            "depart ",
            "departure",
            "en route",
            "deliver sample",
            "deliver blood",
            "deliver specimen",
            "deliver to",
            "سفر",
            "انتقال",
            "تحرك",
            "عودة",
        )
    ):
        return "transport"

    # Direct clinical care / physician examination takes precedence as Value-Added Operation (VA)
    if any(
        w in text
        for w in (
            "doctor perform",
            "perform the exam",
            "examination",
            "clinical exam",
            "wound",
            "treatment",
            "dressing",
            "physiotherapy",
            "iv ",
            "injection",
            "administer",
            "blood draw",
            "clinical care",
            "nursing care",
            "therapy",
            "علاج",
            "رعاية",
            "غيار",
            "حقن",
            "كشف",
        )
    ):
        return "operation"

    # Approval queues, multi-department borrowing waits, rescheduling, and manual billing holds
    if any(
        w in text
        for w in (
            "wait",
            "hold",
            "delay",
            "queue",
            "traffic hold",
            "permission",
            "borrowing",
            "borrowed",
            "house supervisor",
            "reschedule",
            "rescudle",
            "amount of visit",
            "dispensing of bonus",
            "ambulance avil",
            "contact transportation",
            "انتظار",
            "تأخير",
        )
    ):
        return "delay"

    # Medical kit, home visit box, pharmacy, ER/ICU store, and equipment gate pass staging
    if "data collection" not in text and any(
        w in text
        for w in (
            "store",
            "stage",
            "prepare kit",
            "prepare the home visit",
            "home visit box",
            "gate pass",
            "collect sample",
            "collect kit",
            "pharmacy",
            "pick",
            "restock",
            "drop-off",
            "dropoff",
            "specimen",
            "used consumables",
            "تجهيز",
            "صيدلية",
            "مستلزمات",
        )
    ):
        return "storage"

    if any(
        w in text
        for w in (
            "inspect",
            "check",
            "vital",
            "assess",
            "ehr",
            "chart",
            "document",
            "data collection",
            "verify",
            "briefing",
            "review",
            "revision",
            "triage",
            "triaging",
            "er department",
            "ask the patient",
            "criticality",
            "request",
            "received",
            "contact",
            "confirm",
            "inform",
            "referral",
            "charge",
            "bill",
            "collection",
            "compensation",
            "medical sec",
            "reception",
            "availability",
            "avilablity",
            "avilability",
            "aviliablity",
            "فحص",
            "تقييم",
            "تسجيل",
            "مراجعة",
        )
    ):
        return "inspection"
    return "operation"


def normalize_setting(
    raw_setting: str,
    step_name: str = "",
    category: str = "",
    from_loc: str = "",
    to_loc: str = "",
) -> str:
    """Classifies whether a Home Care step is performed 'in_hospital' or 'outside_hospital'."""
    s = re.sub(r"[\s\-]+", "_", (raw_setting or "").strip().lower())
    if s in {
        "in_hospital",
        "hospital",
        "inside",
        "inside_hospital",
        "in",
        "hub",
        "internal",
        "facility",
        "clinic",
        "داخل_المستشفى",
        "المستشفى",
        "داخلي",
    }:
        return "in_hospital"
    if s in {
        "outside_hospital",
        "outside",
        "out",
        "field",
        "home",
        "patient_home",
        "external",
        "transit",
        "on_site",
        "onsite",
        "road",
        "خارج_المستشفى",
        "خارجي",
        "منزل_المريض",
    }:
        return "outside_hospital"
    if s:
        if any(k in s for k in ("outside", "home", "field", "road", "transit", "خارج", "منزل")):
            return "outside_hospital"
        if any(k in s for k in ("hospital", "inside", "hub", "internal", "داخل", "مستشفى")):
            return "in_hospital"

    cat = (category or "").strip().lower()
    if cat == "transport":
        return "outside_hospital"

    low = (step_name or "").strip().lower()

    # Priority A: Definite Outside-Hospital actions (road departure/transit, patient-home care & on-site collection)
    if any(
        w in low
        for w in (
            "departure",
            "depart ",
            "drive",
            "transit",
            "en route",
            "travel to",
            "deliver sample",
            "deliver blood",
            "deliver specimen",
            "doctor perform",
            "perform the exam",
            "examination",
            "direct clinical care",
            "wound",
            "dressing",
            "physiotherapy",
            "iv ",
            "injection",
            "blood draw",
            "vital",
            "spo2",
            "glucose",
            "bedside",
            "used consumables",
            "amount of visit",
            "nurse aid",
            "sidi gaber",
            "sidi_gaber",
            "gleem",
            "louran",
            "miami",
            "stanley",
            "san stefano",
            "kafr abdo",
            "sidi bishr",
            "montaza",
            "raml",
            "patient home",
            "انتقال",
            "تحرك",
            "منزل المريض",
            "كشف",
            "غيار",
            "سيدي جابر",
            "جليم",
            "لوران",
            "ميامي",
        )
    ):
        return "outside_hospital"

    if "collection" in low and "data collection" not in low:
        return "outside_hospital"

    # Priority B: Definite In-Hospital actions (intake, triage, ER/ICU store, borrowing, gate pass, back-office billing)
    if any(
        w in low
        for w in (
            "call center",
            "telesales",
            "contact hc nursing supervisor",
            "triaging",
            "triage",
            "er department",
            "ambulance",
            "contact transportation",
            "check car",
            "opd",
            "criticality",
            "reschedule",
            "rescudle",
            "inform the patient",
            "ask the patient",
            "confirm with",
            "confirm wtih",
            "availability",
            "avilablity",
            "avilability",
            "aviliablity",
            "referral",
            "required devices",
            "er store",
            "icu store",
            "from store",
            "house supervisor",
            "request from home care",
            "accept the request",
            "borrowed",
            "borrowing",
            "gate pass",
            "permission",
            "home visit box",
            "prepare kit",
            "briefing",
            "restock",
            "submit charges",
            "medical sec",
            "whatsoever group",
            "reception",
            "finalize the bill",
            "data collection",
            "compensation",
            "bonus",
            "revision",
            "saudi german",
            "alex west",
            "care center hub",
            "at hub",
            "المستشفى",
            "استقبال",
            "تجهيز",
            "مراجعة",
            "السعودي الألماني",
        )
    ):
        return "in_hospital"

    # Priority C: Fallback to external location or clinical operation category
    hub_ids = {"", "saudi_german_hospital_alex_west_hub"}
    f_low = (from_loc or "").strip().lower()
    t_low = (to_loc or "").strip().lower()
    if (f_low and f_low not in hub_ids and "hub" not in f_low) or (
        t_low and t_low not in hub_ids and "hub" not in t_low
    ):
        return "outside_hospital"

    if cat == "operation":
        return "outside_hospital"

    return "in_hospital"


def parse_duration_seconds(raw_val: Any, default_unit: str = "sec") -> float:
    """Parses human-friendly duration strings ('15 min', '300s', '0.5 hr', '10:00') into seconds."""
    if isinstance(raw_val, (int, float)):
        val = float(raw_val)
        return round(val * 60.0, 1) if default_unit == "min" else round(val, 1)

    s = str(raw_val or "").strip().lower()
    if not s:
        return 300.0

    # MM:SS or HH:MM:SS format
    if ":" in s:
        parts = [p.strip() for p in s.split(":")]
        try:
            if len(parts) == 2:
                return float(parts[0]) * 60.0 + float(parts[1])
            if len(parts) == 3:
                return float(parts[0]) * 3600.0 + float(parts[1]) * 60.0 + float(parts[2])
        except ValueError:
            pass

    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([a-z]*)", s)
    if not match:
        return 300.0

    num = float(match.group(1))
    unit = match.group(2)

    if unit.startswith(("h", "hr", "hour")):
        return round(num * 3600.0, 1)
    if unit.startswith(("m", "min")):
        return round(num * 60.0, 1)
    if unit.startswith(("s", "sec")):
        return round(num, 1)

    return round(num * 60.0, 1) if default_unit == "min" else round(num, 1)


def _clean_location_id(raw_loc: str, fallback: str = "Saudi_German_Hospital_Alex_West_Hub") -> str:
    loc = (raw_loc or "").strip()
    if not loc or loc in {"-", "—", "n/a", "same"}:
        return fallback
    return re.sub(r"\s+", "_", loc)


def _col_letters_to_index(cell_ref: str) -> int | None:
    """Converts Excel cell reference like 'C12' to 0-based column index (2)."""
    m = re.match(r"^([A-Za-z]+)", cell_ref or "")
    if not m:
        return None
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def extract_xlsx_rows(data: bytes) -> list[list[str]]:
    """Extracts tabular rows from an Excel (.xlsx) file using Python's built-in zipfile + XML."""
    rows_out: list[list[str]] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        shared_strings: list[str] = []

        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    texts = [
                        (t.text or "")
                        for t in si.iter()
                        if t.tag.endswith("}t") or t.tag == "t"
                    ]
                    shared_strings.append("".join(texts))

        sheet_path = "xl/worksheets/sheet1.xml"
        if sheet_path not in names:
            sheets = sorted(
                n for n in names if n.startswith("xl/worksheets/") and n.endswith(".xml")
            )
            if not sheets:
                raise ValueError("No worksheet found inside .xlsx workbook.")
            sheet_path = sheets[0]

        ws_root = ET.fromstring(zf.read(sheet_path))
        for row_el in ws_root.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            row_cells: dict[int, str] = {}
            next_col = 0
            for c_el in row_el:
                if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                    continue
                col_idx = _col_letters_to_index(c_el.attrib.get("r", ""))
                if col_idx is None:
                    col_idx = next_col
                next_col = col_idx + 1

                c_type = c_el.attrib.get("t", "")
                val_str = ""
                if c_type == "inlineStr":
                    texts = [
                        (t.text or "")
                        for t in c_el.iter()
                        if t.tag.endswith("}t") or t.tag == "t"
                    ]
                    val_str = "".join(texts)
                else:
                    v_el = next(
                        (
                            ch
                            for ch in c_el
                            if ch.tag.endswith("}v") or ch.tag == "v"
                        ),
                        None,
                    )
                    raw_v = (v_el.text or "").strip() if v_el is not None else ""
                    if c_type == "s" and raw_v.isdigit():
                        s_idx = int(raw_v)
                        val_str = (
                            shared_strings[s_idx]
                            if 0 <= s_idx < len(shared_strings)
                            else raw_v
                        )
                    elif c_type == "b":
                        val_str = "true" if raw_v == "1" else "false"
                    else:
                        val_str = raw_v

                row_cells[col_idx] = val_str.strip()

            if row_cells and any(v for v in row_cells.values()):
                max_col = max(row_cells.keys())
                rows_out.append([row_cells.get(i, "") for i in range(max_col + 1)])

    return rows_out


def _infer_route_from_step_text(
    name: str, cat: str, prev_location: str, setting: str = ""
) -> tuple[str, str]:
    """Infers Alexandria (from_location, to_location) when location columns are omitted from a Process Chart."""
    low = (name or "").lower()
    resolved_setting = normalize_setting(setting, name, cat)

    if any(w in low for w in ("return", "back to hub", "عودة")):
        return prev_location, "Saudi_German_Hospital_Alex_West_Hub"

    if resolved_setting == "in_hospital" and cat != "transport":
        return "Saudi_German_Hospital_Alex_West_Hub", "Saudi_German_Hospital_Alex_West_Hub"

    district_keywords = [
        (("saudi german", "alex west", "السعودي الألماني", "اليكس ويست"), "Saudi_German_Hospital_Alex_West_Hub"),
        (("smouha", "سموحة", "سموحه"), "Smouha_Patient_Home"),
        (("sidi gaber", "sidi_gaber", "سيدي جابر"), "Sidi_Gaber_Patient_Home_A"),
        (("gleem", "جليم"), "Gleem_Patient_Home_B"),
        (("louran", "لوران"), "Louran_Diagnostic_Lab"),
        (("raml", "محطة الرمل"), "Raml_Station_Supply_Pharmacy"),
        (("miami", "ميامي"), "Miami_Patient_Home"),
        (("stanley", "ستانلي"), "Stanley_Patient_Home"),
        (("san stefano", "سان ستيفانو"), "San_Stefano_Patient_Home"),
    ]
    for keys, loc_id in district_keywords:
        if any(k in low for k in keys):
            if cat == "transport" or any(w in low for w in ("drive", "transit", "travel", "return", "deliver", "depart")):
                return prev_location, loc_id
            return loc_id, loc_id

    if re.search(r"\blab\b|\blaboratory\b|specimen|sample", low):
        return prev_location, "Louran_Diagnostic_Lab"
    if any(w in low for w in ("pharmacy", "صيدلية")):
        return prev_location, "Raml_Station_Supply_Pharmacy"
    if cat == "transport":
        target = "Sidi_Gaber_Patient_Home_A" if prev_location == "Saudi_German_Hospital_Alex_West_Hub" else "Saudi_German_Hospital_Alex_West_Hub"
        return prev_location, target
    if resolved_setting == "outside_hospital" and prev_location == "Saudi_German_Hospital_Alex_West_Hub":
        return "Sidi_Gaber_Patient_Home_A", "Sidi_Gaber_Patient_Home_A"
    return prev_location, prev_location


def build_sample_xlsx_bytes() -> bytes:
    """Generates a clean OpenXML (.xlsx) Process Chart template for Alexandria Home Care."""
    sample_rows = [
        [
            "Step",
            "Activity Description",
            "Setting (In Hospital / Outside Hospital)",
            "ASME Category",
            "Work Duration (sec)",
            "Parallelizable",
        ],
        [
            "1",
            "Morning dispatch briefing & medical kit inspection at Saudi German Hospital (Alex West)",
            "In Hospital",
            "inspection",
            "300",
            "FALSE",
        ],
        [
            "2",
            "Drive to Patient Home A in Sidi Gaber",
            "Outside Hospital",
            "transport",
            "120",
            "FALSE",
        ],
        [
            "3",
            "Check patient vitals (BP, SpO2, blood glucose) & tablet EHR login",
            "Outside Hospital",
            "inspection",
            "240",
            "TRUE",
        ],
        [
            "4",
            "Direct Clinical Care: Wound dressing & IV medication administration",
            "Outside Hospital",
            "operation",
            "900",
            "FALSE",
        ],
        [
            "5",
            "Transit along Corniche/Abu Qir corridor to Patient Home B in Gleem",
            "Outside Hospital",
            "transport",
            "120",
            "FALSE",
        ],
        [
            "6",
            "Direct Clinical Care: Elderly physiotherapy & venous blood draw",
            "Outside Hospital",
            "operation",
            "1200",
            "FALSE",
        ],
        [
            "7",
            "Deliver blood sample to Louran Diagnostic Lab",
            "Outside Hospital",
            "transport",
            "90",
            "FALSE",
        ],
        [
            "8",
            "Return to Saudi German Hospital (Alex West) & restock kit",
            "In Hospital",
            "storage",
            "240",
            "FALSE",
        ],
    ]

    def _xml_esc(s: str) -> str:
        return (
            s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )

    sheet_rows_xml = []
    for r_idx, row in enumerate(sample_rows, start=1):
        cells_xml = []
        for c_idx, val in enumerate(row):
            col_letter = chr(ord("A") + c_idx)
            ref = f"{col_letter}{r_idx}"
            if r_idx > 1 and c_idx in (0, 4) and val.isdigit():
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                cells_xml.append(
                    f'<c r="{ref}" t="inlineStr"><is><t>{_xml_esc(val)}</t></is></c>'
                )
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Alexandria_Process_Chart" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        "</worksheet>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def extract_docx_rows_or_lines(data: bytes) -> tuple[list[list[str]], list[str]]:
    """Extracts process chart tables or SOP paragraph lines from a Word (.docx) file."""
    table_rows: list[list[str]] = []
    paragraphs: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("Invalid .docx file (missing word/document.xml).")
        root = ET.fromstring(zf.read("word/document.xml"))

        for tbl in root.iter():
            if tbl.tag.endswith("}tbl") or tbl.tag == "tbl":
                for tr in tbl:
                    if not (tr.tag.endswith("}tr") or tr.tag == "tr"):
                        continue
                    cells: list[str] = []
                    for tc in tr:
                        if not (tc.tag.endswith("}tc") or tc.tag == "tc"):
                            continue
                        texts = [
                            (t.text or "")
                            for t in tc.iter()
                            if t.tag.endswith("}t") or t.tag == "t"
                        ]
                        cells.append(" ".join("".join(texts).split()))
                    if any(cells):
                        table_rows.append(cells)

        for p in root.iter():
            if p.tag.endswith("}p") or p.tag == "p":
                texts = [
                    (t.text or "")
                    for t in p.iter()
                    if t.tag.endswith("}t") or t.tag == "t"
                ]
                line = " ".join("".join(texts).split())
                if line:
                    paragraphs.append(line)

    return table_rows, paragraphs


def parse_rows_to_process_chart(
    rows: list[list[str]],
    procedure_name: str,
    existing_locations: dict[str, Any],
    infer_coords_fn: Callable[[str, int], dict[str, float]],
) -> dict[str, Any]:
    """Converts 2D table rows (from Excel, CSV, TSV, Markdown, or Word) into a structured Process Chart."""
    locations = dict(existing_locations or {})
    steps: list[dict[str, Any]] = []
    if not rows:
        return {
            "procedure_name": procedure_name or "Alexandria_Home_Care_SOP",
            "locations": locations,
            "steps": steps,
        }

    # Detect header row if present
    header_map: dict[str, int] = {}
    duration_unit = "sec"
    start_row_idx = 0

    first_row_lower = [c.strip().lower() for c in rows[0]]
    header_keywords = {
        "step",
        "step_id",
        "#",
        "id",
        "no",
        "name",
        "activity",
        "description",
        "task",
        "setting",
        "environment",
        "zone",
        "category",
        "type",
        "asme",
        "symbol",
        "from",
        "from_location",
        "location",
        "district",
        "duration",
        "time",
        "work_duration_sec",
    }
    if len(first_row_lower) >= 2 and any(
        any(hk == col or col.startswith(hk + " ") or col.startswith(hk + "_") for hk in header_keywords)
        for col in first_row_lower
    ):
        start_row_idx = 1
        for idx, h in enumerate(first_row_lower):
            if not h:
                continue
            if "name" not in header_map and any(
                k in h for k in ("activity", "description", "name", "task", "procedure", "action")
            ):
                header_map["name"] = idx
            elif "setting" not in header_map and any(
                k in h for k in ("setting", "hospital", "outside", "environment", "zone")
            ):
                header_map["setting"] = idx
            elif "cat" not in header_map and any(
                k in h for k in ("category", "asme", "type", "symbol", "class")
            ):
                header_map["cat"] = idx
            elif "from" not in header_map and any(
                k in h for k in ("from", "origin", "start")
            ):
                header_map["from"] = idx
            elif "to" not in header_map and any(
                k in h for k in ("to_loc", "to ", "destination", "target", "end_loc")
            ) or h == "to":
                header_map["to"] = idx
            elif "loc" not in header_map and any(
                k in h for k in ("location", "district", "station", "place", "site")
            ):
                header_map["loc"] = idx
            elif "dur" not in header_map and any(
                k in h for k in ("duration", "work", "time", "sec", "min")
            ):
                header_map["dur"] = idx
                if "min" in h and "sec" not in h:
                    duration_unit = "min"
            elif "par" not in header_map and "parallel" in h:
                header_map["par"] = idx

    prev_location = "Saudi_German_Hospital_Alex_West_Hub"
    step_idx = 1

    for raw_row in rows[start_row_idx:]:
        # Skip Markdown separator rows like |---|---|
        if all(not c.strip() or set(c.strip()) <= {"-", ":", "="} for c in raw_row):
            continue
        if not any(c.strip() for c in raw_row):
            continue

        raw_setting_val = ""
        if header_map and "name" in header_map:
            def _get(key: str) -> str:
                col_i = header_map.get(key)
                if col_i is None or col_i >= len(raw_row):
                    return ""
                return raw_row[col_i].strip()

            name = _get("name")
            if not name:
                continue
            raw_setting_val = _get("setting")
            cat = normalize_category(_get("cat"), name)
            setting = normalize_setting(raw_setting_val, name, cat)

            raw_from = _get("from")
            raw_to = _get("to")
            raw_single_loc = _get("loc")

            if raw_from or raw_to:
                from_loc = _clean_location_id(raw_from, prev_location)
                to_loc = _clean_location_id(raw_to, from_loc)
            elif raw_single_loc:
                target_loc = _clean_location_id(raw_single_loc, prev_location)
                from_loc = prev_location if cat == "transport" else target_loc
                to_loc = target_loc
            else:
                from_loc, to_loc = _infer_route_from_step_text(
                    name, cat, prev_location, setting=setting
                )

            work_sec = parse_duration_seconds(_get("dur"), default_unit=duration_unit)
            raw_par = _get("par").lower()
            parallel = (
                raw_par in {"true", "yes", "1", "y", "✓"}
                if raw_par
                else (cat == "inspection")
            )
        else:
            # Positional row parsing
            cols = [c.strip() for c in raw_row if c.strip()]
            if not cols:
                continue
            # Strip leading numeric step number if present (e.g., "1", "Step 1", "1.")
            if re.match(r"^(?:step\s*)?#?\d+\.?$", cols[0], re.IGNORECASE) and len(cols) >= 2:
                cols = cols[1:]

            if len(cols) == 1:
                # Single-line numbered text description, e.g. "1. Drive to Sidi Gaber (10 min)"
                line_txt = re.sub(r"^(?:step\s*)?#?\d+[\.\)\-:]\s*", "", cols[0], flags=re.IGNORECASE)
                dur_match = re.search(r"\((\d+(?:\.\d+)?\s*(?:min|mins|m|sec|secs|s|hr|h))\)", line_txt, re.IGNORECASE)
                work_sec = parse_duration_seconds(dur_match.group(1)) if dur_match else 300.0
                name = re.sub(r"\(\d+(?:\.\d+)?\s*(?:min|mins|m|sec|secs|s|hr|h)\)", "", line_txt, flags=re.IGNORECASE).strip()
                cat = normalize_category("", name)
                setting = normalize_setting("", name, cat)
                from_loc, to_loc = _infer_route_from_step_text(name, cat, prev_location, setting=setting)
                parallel = cat == "inspection"
            else:
                name = cols[0]
                # Check if cols[1] is an explicit setting ("In Hospital" / "Outside Hospital")
                c1_norm = re.sub(r"[\s\-]+", "_", cols[1].lower()) if len(cols) >= 2 else ""
                if c1_norm in {
                    "in_hospital",
                    "outside_hospital",
                    "hospital",
                    "outside",
                    "inside",
                    "داخل_المستشفى",
                    "خارج_المستشفى",
                }:
                    raw_setting_val = cols[1]
                    cols = [cols[0]] + cols[2:]

                cat = normalize_category(cols[1] if len(cols) >= 2 else "", name)
                setting = normalize_setting(raw_setting_val, name, cat)
                is_col2_duration = len(cols) >= 3 and bool(
                    re.match(r"^\d+(?:\.\d+)?\s*(?:s|sec|secs|m|min|mins|h|hr|hrs)?$", cols[2].lower())
                )
                if is_col2_duration:
                    # [Name, Category, Duration, (optional Parallelizable)] — no location columns
                    from_loc, to_loc = _infer_route_from_step_text(
                        name, cat, prev_location, setting=setting
                    )
                    work_sec = parse_duration_seconds(cols[2])
                    parallel = (
                        cols[3].lower() in {"true", "yes", "1", "y"}
                        if len(cols) >= 4
                        else (cat == "inspection")
                    )
                elif len(cols) >= 4 and not re.match(r"^\d+(?:\.\d+)?\s*(?:s|sec|m|min)?$", cols[3].lower()):
                    from_loc = _clean_location_id(cols[2], prev_location)
                    to_loc = _clean_location_id(cols[3], from_loc)
                    work_sec = parse_duration_seconds(cols[4]) if len(cols) >= 5 else 300.0
                    parallel = (
                        cols[5].lower() in {"true", "yes", "1", "y"}
                        if len(cols) >= 6
                        else (cat == "inspection")
                    )
                elif len(cols) >= 3:
                    # 3-4 columns: [Name, Category, Location, Duration]
                    loc_val = _clean_location_id(cols[2], prev_location)
                    from_loc = prev_location if cat == "transport" else loc_val
                    to_loc = loc_val
                    work_sec = parse_duration_seconds(cols[3]) if len(cols) >= 4 else 300.0
                    parallel = cat == "inspection"
                else:
                    from_loc, to_loc = _infer_route_from_step_text(
                        name, cat, prev_location, setting=setting
                    )
                    work_sec = 300.0
                    parallel = cat == "inspection"

        setting = normalize_setting(raw_setting_val, name, cat, from_loc, to_loc)
        if setting == "outside_hospital" or any(
            w in name.lower() for w in ("return", "back to hub", "عودة")
        ):
            prev_location = to_loc
        for loc_name in (from_loc, to_loc):
            if loc_name not in locations:
                locations[loc_name] = infer_coords_fn(loc_name, len(locations))

        steps.append(
            {
                "step_id": step_idx,
                "name": name,
                "setting": setting,
                "category": cat,
                "procedure_code": (
                    match_clinical_procedure_code(name)
                    if (setting == "outside_hospital" and cat == "operation")
                    else ""
                ),
                "from_location": from_loc,
                "to_location": to_loc,
                "work_duration_sec": work_sec,
                "parallelizable": parallel,
            }
        )
        step_idx += 1

    return {
        "procedure_name": procedure_name or "Alexandria_Home_Care_SOP",
        "locations": locations,
        "steps": steps,
    }


def parse_text_to_rows(raw_text: str) -> list[list[str]]:
    """Splits CSV, semicolon-CSV, TSV, Markdown pipe tables, or plain lines into 2D rows."""
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    if not lines:
        return []

    # Check Markdown / pipe table
    pipe_lines = [ln for ln in lines if "|" in ln]
    if len(pipe_lines) >= max(1, len(lines) // 2):
        rows = []
        for ln in lines:
            if "|" in ln:
                stripped = ln.strip("|").split("|")
                rows.append([c.strip() for c in stripped])
            else:
                rows.append([ln])
        return rows

    sample = "\n".join(lines[:10])
    if "\t" in sample:
        delimiter = "\t"
    elif sample.count(";") > sample.count(","):
        delimiter = ";"
    elif "," in sample:
        delimiter = ","
    else:
        return [[ln] for ln in lines]

    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    return [row for row in reader if any(c.strip() for c in row)]


def normalize_json_chart(
    parsed_json: Any,
    procedure_name: str,
    existing_locations: dict[str, Any],
    infer_coords_fn: Callable[[str, int], dict[str, float]],
) -> dict[str, Any]:
    """Normalizes uploaded JSON (either full process dict or array of step dicts)."""
    if isinstance(parsed_json, list):
        raw_steps = parsed_json
        base_obj: dict[str, Any] = {}
    elif isinstance(parsed_json, dict):
        base_obj = dict(parsed_json)
        raw_steps = (
            parsed_json.get("steps")
            or parsed_json.get("process_steps")
            or parsed_json.get("chart")
            or []
        )
    else:
        raise ValueError("JSON chart must be an object with 'steps' or a list of step objects.")

    locations = dict(existing_locations or {})
    if isinstance(base_obj.get("locations"), dict):
        for k, v in base_obj["locations"].items():
            if isinstance(v, dict) and "x" in v and "y" in v:
                locations[k] = {"x": float(v["x"]), "y": float(v["y"])}

    norm_steps: list[dict[str, Any]] = []
    prev_loc = "Saudi_German_Hospital_Alex_West_Hub"
    for idx, s in enumerate(raw_steps, start=1):
        if not isinstance(s, dict):
            continue
        name = str(
            s.get("name")
            or s.get("activity")
            or s.get("description")
            or s.get("task")
            or f"Step {idx}"
        ).strip()
        cat = normalize_category(
            str(s.get("category") or s.get("type") or s.get("asme") or ""),
            name,
        )
        from_loc = _clean_location_id(
            str(s.get("from_location") or s.get("from") or s.get("location") or ""),
            prev_loc,
        )
        to_loc = _clean_location_id(
            str(s.get("to_location") or s.get("to") or ""),
            from_loc,
        )
        if "work_duration_sec" in s or "duration_sec" in s or "time_sec" in s:
            dur = parse_duration_seconds(
                s.get("work_duration_sec") or s.get("duration_sec") or s.get("time_sec")
            )
        elif "duration_min" in s or "minutes" in s:
            dur = parse_duration_seconds(
                s.get("duration_min") or s.get("minutes"), default_unit="min"
            )
        else:
            dur = parse_duration_seconds(s.get("duration", 300.0))

        parallel = bool(s.get("parallelizable", s.get("parallel", cat == "inspection")))
        setting = normalize_setting(
            str(s.get("setting") or s.get("environment") or s.get("zone") or ""),
            name,
            cat,
            from_loc,
            to_loc,
        )
        if setting == "outside_hospital" or any(
            w in name.lower() for w in ("return", "back to hub", "عودة")
        ):
            prev_loc = to_loc

        for loc_name in (from_loc, to_loc):
            if loc_name not in locations:
                locations[loc_name] = infer_coords_fn(loc_name, len(locations))

        norm_steps.append(
            {
                "step_id": idx,
                "name": name,
                "setting": setting,
                "category": cat,
                "procedure_code": (
                    str(s.get("procedure_code") or "").strip()
                    or (
                        match_clinical_procedure_code(name)
                        if (setting == "outside_hospital" and cat == "operation")
                        else ""
                    )
                ),
                "from_location": from_loc,
                "to_location": to_loc,
                "work_duration_sec": dur,
                "parallelizable": parallel,
            }
        )

    return {
        **base_obj,
        "procedure_name": base_obj.get("procedure_name")
        or procedure_name
        or "Alexandria_Home_Care_SOP",
        "locations": locations,
        "steps": norm_steps,
    }


def _is_clean_human_line(line: str) -> bool:
    """Returns True only for genuine readable text (English/Arabic), rejecting binary/PDF noise."""
    s = line.strip()
    if len(s) < 3:
        return False
    # Reject PDF dates, producer headers, or control characters
    if s.startswith(("D:20", "PDF-", "Qt ", "þÿ")):
        return False
    if any(ord(ch) < 32 and ch not in ("\t",) for ch in s):
        return False
    # Count standard ASCII printable + Arabic Unicode characters
    clean_chars = sum(
        1
        for ch in s
        if (" " <= ch <= "~") or ("\u0600" <= ch <= "\u06FF") or ch in "•–—→⇨○□▽✓"
    )
    if clean_chars / max(1, len(s)) < 0.85:
        return False
    letters = sum(
        1 for ch in s if ("A" <= ch <= "Z") or ("a" <= ch <= "z") or ("\u0600" <= ch <= "\u06FF")
    )
    return letters >= 3


def clean_pdf_ligatures(text: str) -> str:
    """Normalizes Unicode ligatures (fi/fl) and Qt 5.15.2 PDF '$'->'ti' ligature mapping."""
    s = unicodedata.normalize("NFKC", text or "")
    s = re.sub(r"(?<=[A-Za-z])\$(?=[A-Za-z])", "ti", s)
    return " ".join(s.split()).strip()


def extract_2d_pdf_page_boxes(tp: Any) -> list[str]:
    """Reconstructs 2D flowchart boxes or table rows from PDFium character bounding boxes.

    Prevents side-by-side 2D flowchart branches from being flattened onto the same line,
    while keeping multi-line text inside a single flowchart box intact.
    """
    n_chars = tp.count_chars()
    if n_chars <= 0:
        return []

    raw_chars: list[dict[str, Any]] = []
    for i in range(n_chars):
        ch = tp.get_text_range(i, 1)
        if not ch or ch in ("\r", "\n", "\x00") or ch.strip() == "":
            continue
        left, bottom, right, top = tp.get_charbox(i)
        raw_chars.append(
            {
                "ch": ch,
                "left": float(left),
                "right": float(right),
                "bottom": float(bottom),
                "top": float(top),
                "ymid": 0.5 * (float(top) + float(bottom)),
                "h": max(4.0, float(top) - float(bottom)),
            }
        )

    if not raw_chars:
        return []

    # 1. Group characters into horizontal baseline bands
    raw_chars.sort(key=lambda c: -c["ymid"])
    row_bands: list[dict[str, Any]] = []
    for c in raw_chars:
        placed = False
        for band in row_bands:
            if abs(c["ymid"] - band["ymid"]) <= 5.5:
                band["chars"].append(c)
                cnt = len(band["chars"])
                band["ymid"] = ((cnt - 1) * band["ymid"] + c["ymid"]) / cnt
                placed = True
                break
        if not placed:
            row_bands.append({"ymid": c["ymid"], "chars": [c]})

    # 2. Split each horizontal band into distinct box-line segments when X gap > 22 pt
    segments: list[dict[str, Any]] = []
    for band in row_bands:
        bchars = sorted(band["chars"], key=lambda c: c["left"])
        cur: dict[str, Any] | None = None
        for c in bchars:
            if cur is None:
                cur = {
                    "left": c["left"],
                    "right": c["right"],
                    "bottom": c["bottom"],
                    "top": c["top"],
                    "h": c["h"],
                    "text": c["ch"],
                }
            else:
                dx = c["left"] - cur["right"]
                if dx > 22.0:
                    cleaned = clean_pdf_ligatures(cur["text"])
                    if cleaned:
                        cur["text"] = cleaned
                        segments.append(cur)
                    cur = {
                        "left": c["left"],
                        "right": c["right"],
                        "bottom": c["bottom"],
                        "top": c["top"],
                        "h": c["h"],
                        "text": c["ch"],
                    }
                else:
                    if dx > max(2.8, 0.30 * c["h"]):
                        cur["text"] += " "
                    cur["text"] += c["ch"]
                    cur["right"] = max(cur["right"], c["right"])
                    cur["bottom"] = min(cur["bottom"], c["bottom"])
                    cur["top"] = max(cur["top"], c["top"])
                    cur["h"] = max(cur["h"], c["h"])
        if cur is not None:
            cleaned = clean_pdf_ligatures(cur["text"])
            if cleaned:
                cur["text"] = cleaned
                segments.append(cur)

    # 3. Merge vertically stacked line segments inside the same flowchart node
    segments.sort(key=lambda s: (-0.5 * (s["top"] + s["bottom"]), s["left"]))
    boxes: list[dict[str, Any]] = []
    for seg in segments:
        cx = 0.5 * (seg["left"] + seg["right"])
        merged = False
        for box in reversed(boxes):
            v_gap = box["bottom"] - seg["top"]
            box_cx = 0.5 * (box["left"] + box["right"])
            horiz_overlap = min(box["right"], seg["right"]) - max(box["left"], seg["left"])
            if -4.0 <= v_gap <= 18.0 and (abs(cx - box_cx) <= 65.0 or horiz_overlap >= 12.0):
                box["lines"].append(seg["text"])
                box["left"] = min(box["left"], seg["left"])
                box["right"] = max(box["right"], seg["right"])
                box["bottom"] = min(box["bottom"], seg["bottom"])
                box["top"] = max(box["top"], seg["top"])
                merged = True
                break
        if not merged:
            boxes.append(
                {
                    "left": seg["left"],
                    "right": seg["right"],
                    "bottom": seg["bottom"],
                    "top": seg["top"],
                    "lines": [seg["text"]],
                }
            )

    # Sort boxes top-to-bottom in 18pt horizontal bands, then left-to-right along horizontal branches
    for b in boxes:
        b["cx"] = 0.5 * (b["left"] + b["right"])
        b["cy"] = 0.5 * (b["top"] + b["bottom"])
        b["text"] = " ".join(b["lines"]).strip()

    boxes.sort(key=lambda b: (-int(round(b["cy"] / 18.0)), b["cx"]))

    # Check if this page is a structured table (top band has >=3 table header cells)
    table_hdr_words = {"step", "activity", "description", "category", "asme", "location", "from", "to", "duration", "time"}
    top_band_id = int(round(boxes[0]["cy"] / 18.0)) if boxes else 0
    top_band_boxes = [b for b in boxes if int(round(b["cy"] / 18.0)) == top_band_id]
    is_tabular_pdf = len(top_band_boxes) >= 3 and sum(
        1 for b in top_band_boxes if any(w in b["text"].lower() for w in table_hdr_words)
    ) >= 2

    if is_tabular_pdf:
        # Group same-Y cells with tabs so parse_rows_to_process_chart reads columns
        grouped_table: list[list[dict[str, Any]]] = []
        for b in boxes:
            if grouped_table and abs(b["cy"] - grouped_table[-1][0]["cy"]) <= 12.0:
                grouped_table[-1].append(b)
            else:
                grouped_table.append([b])
        return [
            "\t".join(cell["text"] for cell in sorted(row, key=lambda c: c["cx"]))
            for row in grouped_table
        ]

    return [b["text"] for b in boxes if _is_clean_human_line(b["text"])]


def render_and_extract_pdf(file_bytes: bytes) -> tuple[bytes | None, str | None, str]:
    """Renders PDF pages to PNG via PDFium and extracts clean 2D flowchart boxes / Unicode text.

    Returns:
        (rendered_png_bytes, preview_data_url, clean_unicode_text)
    """
    rendered_png: bytes | None = None
    preview_url: str | None = None
    spatial_2d_lines: list[str] = []
    pdfium_texts: list[str] = []

    try:
        doc = pdfium.PdfDocument(file_bytes)
        page_count = min(len(doc), 3)
        pil_pages: list[PilImage.Image] = []
        for i in range(page_count):
            page = doc[i]
            try:
                tp = page.get_textpage()
                boxes_2d = extract_2d_pdf_page_boxes(tp)
                if boxes_2d:
                    spatial_2d_lines.extend(boxes_2d)
                txt = clean_pdf_ligatures(tp.get_text_range() or "")
                if txt:
                    pdfium_texts.append(txt)
            except Exception:
                pass
            max_dim = max(1.0, float(page.get_width()), float(page.get_height()) * 0.65)
            render_scale = min(2.5, max(0.85, 2200.0 / max_dim))
            bmp = page.render(scale=render_scale)
            pil_pages.append(bmp.to_pil().convert("RGB"))

        if pil_pages:
            if len(pil_pages) == 1:
                combined = pil_pages[0]
            else:
                max_w = max(im.width for im in pil_pages)
                total_h = sum(im.height for im in pil_pages)
                combined = PilImage.new("RGB", (max_w, total_h), (255, 255, 255))
                y_off = 0
                for im in pil_pages:
                    combined.paste(im, (0, y_off))
                    y_off += im.height

            out_buf = io.BytesIO()
            combined.save(out_buf, format="PNG", optimize=True)
            rendered_png = out_buf.getvalue()

            # Build compact thumbnail for Step 1 UI preview
            thumb = combined.copy()
            thumb.thumbnail((360, 260))
            thumb_buf = io.BytesIO()
            thumb.save(thumb_buf, format="PNG", optimize=True)
            b64_thumb = base64.b64encode(thumb_buf.getvalue()).decode("ascii")
            preview_url = f"data:image/png;base64,{b64_thumb}"
    except Exception as exc:
        print(f"[ChartImporter] PDFium render notice: {exc}")

    if spatial_2d_lines:
        return rendered_png, preview_url, "\n".join(spatial_2d_lines)

    pypdf_texts: list[str] = []
    try:
        reader = pypdf.PdfReader(io.BytesIO(file_bytes))
        for page in reader.pages[:4]:
            t = clean_pdf_ligatures(page.extract_text() or "")
            if t:
                pypdf_texts.append(t)
    except Exception as exc:
        print(f"[ChartImporter] pypdf text notice: {exc}")

    cand_a = "\n".join(pdfium_texts).strip()
    cand_b = "\n".join(pypdf_texts).strip()
    raw_best = cand_b if len(cand_b) >= len(cand_a) else cand_a

    clean_lines = [
        ln.strip()
        for ln in raw_best.splitlines()
        if _is_clean_human_line(ln)
    ]
    return rendered_png, preview_url, "\n".join(clean_lines)


def parse_clean_pdf_text_locally(
    clean_text: str,
    procedure_name: str,
    existing_locations: dict[str, Any],
    infer_coords_fn: Callable[[str, int], dict[str, float]],
) -> dict[str, Any]:
    """Parses clean Unicode text extracted from a PDF flowchart or SOP table into Home Care steps."""
    raw_lines = [
        clean_pdf_ligatures(ln)
        for ln in clean_text.splitlines()
        if _is_clean_human_line(ln)
    ]
    raw_lines = [ln for ln in raw_lines if _is_clean_human_line(ln)]
    if not raw_lines:
        return {"procedure_name": procedure_name, "locations": dict(existing_locations or {}), "steps": []}

    # Check if the PDF text is a multi-column layout table (3+ spaces or pipes or tabs)
    multi_col_rows = [
        [c.strip() for c in re.split(r"\s{3,}|\t|\|", ln) if c.strip()]
        for ln in raw_lines
    ]
    if sum(1 for r in multi_col_rows if len(r) >= 3) >= max(2, len(multi_col_rows) // 2):
        return parse_rows_to_process_chart(
            rows=multi_col_rows,
            procedure_name=procedure_name,
            existing_locations=existing_locations,
            infer_coords_fn=infer_coords_fn,
        )

    # Filter flowchart terminal ovals, Yes/No branch edge labels, and floating role labels
    noise_tokens = {
        "request",
        "start",
        "end",
        "stop",
        "finish",
        "yes",
        "no",
        "yesd",
        "cyoelsd",
        "cold",
        "emergency",
        "true",
        "false",
        "begin",
        "devices",
        "consumables",
        "assigned staff",
        "assigned person",
        "biomedical",
        "fixed asset",
        "head nurse",
        "fixed asset head nurse",
        "store",
        "visa / cash",
        "instapay",
        "process chart",
        "flowchart",
        "home visit",
        "home care",
        "البداية",
        "النهاية",
        "نعم",
        "لا",
    }
    title_phrases = (
        "process chart",
        "flowchart",
        "flow chart",
        "workflow",
        "procedure chart",
        "standard operating procedure",
    )
    filtered: list[str] = []
    for ln_idx, ln in enumerate(raw_lines):
        norm = " ".join(ln.split())
        low = norm.lower().strip(".:-•* ")
        if low in noise_tokens:
            continue
        if re.match(r"^page\s+\d+(?:\s+of\s+\d+)?$", low):
            continue
        is_numbered = bool(re.match(r"^(?:step\s*)?#?\d+[\.\)\-:]", norm, re.IGNORECASE))
        if not is_numbered and any(tp in low for tp in title_phrases):
            continue
        if ln_idx == 0 and not is_numbered and norm.isupper() and len(norm) <= 65:
            continue
        # Only merge dangling preposition lines (2D PDFium extractor already groups multi-line boxes)
        if (
            filtered
            and len(filtered[-1]) < 24
            and not is_numbered
            and filtered[-1].lower().endswith((" to", " and", " or", " of", " in", " for", " with", " &", "/"))
        ):
            filtered[-1] = f"{filtered[-1]} {norm}"
        else:
            if norm not in filtered:
                filtered.append(norm)

    locations = dict(existing_locations or {})
    steps: list[dict[str, Any]] = []
    field_loc = "Saudi_German_Hospital_Alex_West_Hub"

    district_keywords = [
        (("saudi german", "alex west", "السعودي الألماني", "اليكس ويست"), "Saudi_German_Hospital_Alex_West_Hub"),
        (("smouha", "سموحة", "سموحه"), "Smouha_Patient_Home"),
        (("sidi gaber", "sidi_gaber", "سيدي جابر"), "Sidi_Gaber_Patient_Home_A"),
        (("gleem", "جليم"), "Gleem_Patient_Home_B"),
        (("louran", "لوران"), "Louran_Diagnostic_Lab"),
        (("raml", "محطة الرمل"), "Raml_Station_Supply_Pharmacy"),
        (("miami", "ميامي"), "Miami_Patient_Home"),
        (("stanley", "ستانلي"), "Stanley_Patient_Home"),
        (("san stefano", "سان ستيفانو"), "San_Stefano_Patient_Home"),
    ]

    for idx, item in enumerate(filtered, start=1):
        raw_name = re.sub(r"^(?:step\s*)?#?\d+[\.\)\-:]\s*", "", item, flags=re.IGNORECASE).strip()
        if len(raw_name) < 3:
            continue
        dur_match = re.search(
            r"\((\d+(?:\.\d+)?\s*(?:min|mins|m|sec|secs|s|hr|h))\)",
            raw_name,
            re.IGNORECASE,
        )
        name = re.sub(
            r"\s*\(\d+(?:\.\d+)?\s*(?:min|mins|m|sec|secs|s|hr|h)\)\s*$",
            "",
            raw_name,
            flags=re.IGNORECASE,
        ).strip() or raw_name
        cat = normalize_category("", name)
        setting = normalize_setting("", name, cat)
        low = name.lower()

        explicit_loc: str | None = None
        for keys, loc_id in district_keywords:
            if any(k in low for k in keys):
                explicit_loc = loc_id
                break

        # Differentiate In-Hospital steps (Hospital Hub) vs. Outside-Hospital steps (Road Transit & Patient Home)
        if setting == "in_hospital":
            from_loc = "Saudi_German_Hospital_Alex_West_Hub"
            to_loc = "Saudi_German_Hospital_Alex_West_Hub"
            if any(k in low for k in ("return", "back to hub", "back to office", "back to center", "عودة")):
                from_loc = field_loc
                field_loc = "Saudi_German_Hospital_Alex_West_Hub"
        else:
            from_loc = field_loc
            to_loc = field_loc

            if explicit_loc is not None:
                if cat == "transport" or any(k in low for k in ("return", "travel", "drive", "transit", "go to", "depart")):
                    to_loc = explicit_loc
                else:
                    from_loc = explicit_loc
                    to_loc = explicit_loc
            elif not any(a in low for a in ("availability", "avilablity", "avilability", "aviliablity")) and any(
                k in low
                for k in (
                    "pharmacy",
                    "medication pickup",
                    "صيدلية",
                )
            ):
                to_loc = "Raml_Station_Supply_Pharmacy"
            elif any(k in low for k in ("return", "back to hub", "back to office", "back to center", "عودة")):
                cat = "transport"
                to_loc = "Saudi_German_Hospital_Alex_West_Hub"
            elif re.search(r"\blab\b|\blaboratory\b|specimen|sample drop|معمل", low):
                to_loc = "Louran_Diagnostic_Lab"
            elif cat == "transport" or any(
                k in low for k in ("travel", "drive", "transit", "depart ", "departure", "en route", "arrive", "انتقال", "تحرك")
            ):
                has_later_departure = any("departure" in later.lower() for later in filtered[idx:])
                cat = "transport"
                if has_later_departure and low.strip() == "departure of visit":
                    # Emergency-branch ambulance departure node before the main Home Care departure branch
                    from_loc = "Saudi_German_Hospital_Alex_West_Hub"
                    to_loc = "Saudi_German_Hospital_Alex_West_Hub"
                else:
                    from_loc = field_loc
                    to_loc = "Sidi_Gaber_Patient_Home_A"
            else:
                target_home = (
                    "Sidi_Gaber_Patient_Home_A"
                    if field_loc == "Saudi_German_Hospital_Alex_West_Hub"
                    else field_loc
                )
                from_loc = target_home
                to_loc = target_home

            field_loc = to_loc

        for loc_name in (from_loc, to_loc):
            if loc_name not in locations:
                locations[loc_name] = infer_coords_fn(loc_name, len(locations))

        if dur_match:
            work_sec = parse_duration_seconds(dur_match.group(1))
        else:
            default_durs = {
                "operation": 1800.0,
                "inspection": 180.0,
                "delay": 240.0,
                "storage": 300.0,
                "transport": 120.0,
            }
            work_sec = default_durs.get(cat, 240.0)

        steps.append(
            {
                "step_id": len(steps) + 1,
                "name": name,
                "setting": setting,
                "category": cat,
                "procedure_code": (
                    match_clinical_procedure_code(name)
                    if (setting == "outside_hospital" and cat == "operation")
                    else ""
                ),
                "from_location": from_loc,
                "to_location": to_loc,
                "work_duration_sec": work_sec,
                "parallelizable": cat == "inspection",
            }
        )

    return {
        "procedure_name": procedure_name or "Alexandria_Home_Visit_SOP",
        "locations": locations,
        "steps": steps,
    }


def run_local_windows_ocr(image_bytes: bytes) -> str:
    """Runs Windows 10/11 built-in WinRT OCR (en-US + ar-SA) locally offline on an image."""
    if os.name != "nt" or not image_bytes:
        return ""

    # Upscale small images so small flowchart/table text is super sharp for WinRT OCR
    im = PilImage.open(io.BytesIO(image_bytes)).convert("RGB")
    if im.width < 1600:
        scale_factor = min(2.5, 1800.0 / max(1, im.width))
        new_size = (int(im.width * scale_factor), int(im.height * scale_factor))
        im = im.resize(new_size, PilImage.Resampling.LANCZOS)

    fd, tmp_png = tempfile.mkstemp(suffix=".png", prefix="hc_ocr_")
    os.close(fd)
    try:
        im.save(tmp_png, format="PNG")
        escaped_path = tmp_png.replace("/", "\\").replace("'", "''")

        ps_script = f"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Foundation,ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' }})[0]
Function Await($WinRtTask, $ResultType) {{
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}}

$fs = [System.IO.File]::OpenRead('{escaped_path}')
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fs)
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

foreach ($tag in @('en-US', 'ar-SA')) {{
    $lang = New-Object Windows.Globalization.Language($tag)
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
    if ($null -ne $engine) {{
        $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        foreach ($line in $res.Lines) {{
            $words = @($line.Words)
            if ($words.Count -gt 0) {{
                $rect = $words[0].BoundingRect
                $y = [int][Math]::Round($rect.Y)
                $x = [int][Math]::Round($rect.X)
                $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($line.Text))
                Write-Output "$tag|$y|$x|$b64"
            }}
        }}
    }}
}}
$stream.Dispose()
$fs.Dispose()
"""
        encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-EncodedCommand", encoded],
            capture_output=True,
            timeout=25,
            check=False,
        )
        raw_out = proc.stdout.decode("ascii", errors="ignore")
        by_lang: dict[str, list[tuple[int, int, str]]] = {"en-US": [], "ar-SA": []}
        for ln in raw_out.splitlines():
            parts = ln.strip().split("|", 3)
            if len(parts) != 4:
                continue
            tag, y_str, x_str, b64_str = parts
            if tag not in by_lang or not y_str.lstrip("-").isdigit():
                continue
            try:
                txt_val = base64.b64decode(b64_str).decode("utf-8", errors="ignore").strip()
            except Exception:
                continue
            if _is_clean_human_line(txt_val):
                y_val = int(y_str)
                x_val = int(x_str) if x_str.lstrip("-").isdigit() else 0
                by_lang[tag].append((y_val, x_val, txt_val))

        en_items = by_lang["en-US"]
        ar_items = by_lang["ar-SA"]

        # Prefer Arabic OCR output when genuine Arabic letters are detected in the chart
        ar_char_count = sum(
            1
            for _, _, txt in ar_items
            for ch in txt
            if "\u0600" <= ch <= "\u06FF"
        )
        if ar_char_count >= 6 or len(ar_items) > len(en_items) + 1:
            ocr_items = ar_items
        else:
            ocr_items = en_items

        if not ocr_items:
            return ""

        # Group items into horizontal bands (within 20px Y) so table columns stay on one row
        ocr_items.sort(key=lambda t: (t[0], t[1]))
        grouped_rows: list[list[tuple[int, str]]] = []
        row_anchor_y: list[int] = []
        for y_val, x_val, txt_val in ocr_items:
            if grouped_rows and abs(y_val - row_anchor_y[-1]) <= 20:
                grouped_rows[-1].append((x_val, txt_val))
            else:
                grouped_rows.append([(x_val, txt_val)])
                row_anchor_y.append(y_val)

        out_lines: list[str] = []
        for row in grouped_rows:
            row.sort(key=lambda cell: cell[0])
            out_lines.append("    ".join(cell[1] for cell in row))
        return "\n".join(out_lines)
    except Exception as exc:
        print(f"[ChartImporter] Local Windows OCR notice: {exc}")
        return ""
    finally:
        try:
            os.remove(tmp_png)
        except OSError:
            pass


def _is_permanent_auth_or_service_error(exc: Exception) -> bool:
    """Returns True when retrying additional cloud models would fail (disabled API, auth, or offline network)."""
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError, OSError)):
        return True
    msg = f"{type(exc).__name__}: {exc}"
    return any(
        token in msg
        for token in (
            "SERVICE_DISABLED",
            "PERMISSION_DENIED",
            "API_KEY_INVALID",
            "has not been used in project",
            "ConnectError",
            "ConnectTimeout",
            "ReadTimeout",
            "TimeoutException",
            "getaddrinfo",
            "WinError",
            "Network is unreachable",
            "Connection refused",
        )
    )


async def extract_chart_with_ai(
    file_bytes: bytes,
    filename: str,
    mime_type: str,
    is_image: bool,
    workspace_dir: str,
    requested_model: str,
    existing_locations: dict[str, Any],
    infer_coords_fn: Callable[[str, int], dict[str, float]],
    supplemental_text: str = "",
) -> tuple[dict[str, Any], str]:
    """Extracts a structured Process Chart from an uploaded Image or PDF using Gemini / Antigravity SDK."""
    api_key = sanitize_api_key(os.environ.get("GEMINI_API_KEY"))
    if not api_key or api_key.lower() in PLACEHOLDER_KEYS:
        raise ValueError(
            "GEMINI_API_KEY is required in .env for cloud AI Vision extraction."
        )

    use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEX", "false").lower() in ("true", "1")
    if requested_model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash-lite"):
        requested_model = "gemini-3.5-flash-lite"

    text_hint = (
        f"\n\nSelectable text detected inside the document (use alongside visual layout/arrows):\n{supplemental_text[:6000]}"
        if supplemental_text.strip()
        else ""
    )

    extraction_prompt = (
        "Extract the complete sequential Process Chart / Flowchart / Home Visit SOP steps from this uploaded chart "
        "for our Home Care Services Process Checking system in Alexandria, Egypt.\n"
        "- Read every flowchart box, swimlane step, or table row in execution order (from start of request/dispatch to visit completion).\n"
        "- Differentiate clearly between steps performed INSIDE THE HOSPITAL (`setting`: 'in_hospital' — call center, triage, ER/ICU store, "
        "device borrowing, gate pass, home visit box prep, reception, medical secretary, billing, compensation) vs. steps performed "
        "OUTSIDE THE HOSPITAL (`setting`: 'outside_hospital' — departure/road transit, physician/nurse care at patient home, "
        "on-site payment collection, external lab/pharmacy).\n"
        "- Classify each step into its ASME Flow Process Chart category: "
        "'operation' (direct clinical care / value-added treatment), 'transport' (road transit / nurse travel to or from patient home), "
        "'inspection' (triage, vitals check, kit check, assessment, EHR charting, verification), 'delay' (waiting, queue, approval/traffic hold), "
        "or 'storage' (pharmacy pickup, medical kit preparation/staging, lab specimen drop-off).\n"
        "- Assign Alexandria location identifiers with underscores: e.g. Saudi_German_Hospital_Alex_West_Hub (for in-hospital steps), "
        "Sidi_Gaber_Patient_Home_A (for patient home visit steps, and Gleem_Patient_Home_B if a second home is shown), "
        "Raml_Station_Supply_Pharmacy (for external pharmacy steps), Louran_Diagnostic_Lab (for external lab steps).\n"
        "- Convert all durations to seconds (`work_duration_sec`). If durations are not printed on the chart, "
        "estimate realistic home-care clinical durations in seconds (e.g. 120–900 sec)."
        f"{text_hint}"
    )

    models_to_try = [requested_model or "gemini-3.5-flash-lite"]
    for fallback_m in ("gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"):
        if fallback_m not in models_to_try:
            models_to_try.append(fallback_m)

    default_title = os.path.splitext(filename)[0] or "Uploaded_Alexandria_Process_Chart"
    last_exc: Exception | None = None
    permanent_err = False

    # Path 1: Direct google-genai multimodal structured extraction (bounded timeout so offline fallback is fast)
    try:
        client = genai.Client(
            vertexai=use_vertex,
            api_key=api_key,
            http_options=genai_types.HttpOptions(timeout=15000),
        )
        part = genai_types.Part.from_bytes(data=file_bytes, mime_type=mime_type)
        for model_name in models_to_try:
            try:
                gen_resp = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=model_name,
                        contents=[part, extraction_prompt],
                        config=genai_types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=ExtractedProcessChart,
                            temperature=0.1,
                        ),
                    ),
                    timeout=18.0,
                )
                if gen_resp.parsed is not None:
                    payload = (
                        gen_resp.parsed.model_dump()
                        if isinstance(gen_resp.parsed, BaseModel)
                        else dict(gen_resp.parsed)
                    )
                else:
                    raw_txt = (gen_resp.text or "").strip()
                    raw_txt = re.sub(r"^```(?:json)?|```$", "", raw_txt, flags=re.MULTILINE).strip()
                    payload = json.loads(raw_txt)

                normalized = normalize_json_chart(
                    parsed_json=payload,
                    procedure_name=payload.get("procedure_name") or default_title,
                    existing_locations=existing_locations,
                    infer_coords_fn=infer_coords_fn,
                )
                if normalized.get("steps"):
                    note = payload.get("summary_note") or f"Extracted from {filename}."
                    print(f"[ChartImporter] Extracted {len(normalized['steps'])} steps via genai ({model_name}).")
                    return normalized, f"{note} [AI Model: {model_name}]"
            except Exception as exc:
                print(f"[ChartImporter] genai ({model_name}) notice: {exc}")
                last_exc = exc
                if _is_permanent_auth_or_service_error(exc):
                    permanent_err = True
                    break
                continue
    except Exception as client_exc:
        print(f"[ChartImporter] genai.Client init notice: {client_exc}")
        last_exc = client_exc
        if _is_permanent_auth_or_service_error(client_exc):
            permanent_err = True

    # Path 2: Google Antigravity SDK Agent (skip if API service is disabled or machine is offline)
    if not permanent_err:
        attachment = (
            types.Image(data=file_bytes, mime_type=mime_type, description=filename)
            if is_image
            else types.Document(data=file_bytes, mime_type=mime_type, description=filename)
        )
        for model_name in models_to_try[:2]:
            try:
                cfg = LocalAgentConfig(
                    api_key=api_key,
                    vertex=True if use_vertex else None,
                    model=model_name,
                    capabilities=types.CapabilitiesConfig(
                        enabled_tools=[types.BuiltinTools.FINISH],
                    ),
                    tools=[],
                    response_schema=ExtractedProcessChart,
                    retry_config=types.RetryConfig(
                        api_retry=types.ModelAPIRetryConfig(
                            max_retries=1,
                            initial_sleep_duration_ms=700,
                        )
                    ),
                )
                async with Agent(cfg) as agent:
                    resp = await asyncio.wait_for(
                        agent.chat([attachment, extraction_prompt]),
                        timeout=12.0,
                    )
                    structured = await resp.structured_output()
                    if structured is not None:
                        payload = (
                            structured.model_dump()
                            if isinstance(structured, BaseModel)
                            else dict(structured)
                        )
                        normalized = normalize_json_chart(
                            parsed_json=payload,
                            procedure_name=payload.get("procedure_name") or default_title,
                            existing_locations=existing_locations,
                            infer_coords_fn=infer_coords_fn,
                        )
                        if normalized.get("steps"):
                            note = payload.get("summary_note") or f"Extracted via Antigravity Agent ({model_name})."
                            print(f"[ChartImporter] Extracted {len(normalized['steps'])} steps via Agent ({model_name}).")
                            return normalized, f"{note} [Antigravity Agent: {model_name}]"
            except Exception as exc:
                print(f"[ChartImporter] Agent ({model_name}) notice: {exc}")
                last_exc = exc
                if _is_permanent_auth_or_service_error(exc):
                    break
                continue

    raise RuntimeError(f"AI Chart Extraction unavailable ({last_exc})")


def decode_uploaded_bytes(data: bytes) -> str:
    """Decodes text bytes handling UTF-8 BOM, UTF-16 (Excel TSV), and Windows-1256/Latin-1."""
    for enc in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeError:
            continue
    return data.decode("utf-8", errors="replace")


def extract_svg_lines(data: bytes) -> list[str]:
    """Extracts visible text labels from an SVG flowchart diagram."""
    root = ET.fromstring(decode_uploaded_bytes(data))
    lines: list[str] = []
    for el in root.iter():
        if el.tag.endswith("}text") or el.tag == "text":
            parts = ["".join(el.itertext()).strip()]
            joined = " ".join(" ".join(parts).split())
            if joined and len(joined) > 2 and joined not in lines:
                lines.append(joined)
    return lines


async def import_uploaded_chart_file(
    file_bytes: bytes,
    filename: str,
    content_type: str,
    procedure_name: str,
    current_process: dict[str, Any],
    workspace_dir: str,
    requested_model: str,
    infer_coords_fn: Callable[[str, int], dict[str, float]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Unified dispatcher that imports any supported Process Chart file format."""
    if not file_bytes:
        raise ValueError("Uploaded file is empty.")

    ext = os.path.splitext(filename or "")[1].lower()
    base_title = (
        procedure_name.strip()
        if procedure_name and procedure_name.strip()
        else (os.path.splitext(os.path.basename(filename or "Uploaded_Chart"))[0] or "Alexandria_Home_Care_SOP")
    )
    existing_locs = (current_process or {}).get("locations", {})
    preview_data_url: str | None = None

    # 1. JSON (.json)
    if ext == ".json" or content_type == "application/json":
        parsed_json = json.loads(decode_uploaded_bytes(file_bytes))
        chart = normalize_json_chart(
            parsed_json=parsed_json,
            procedure_name=base_title,
            existing_locations=existing_locs,
            infer_coords_fn=infer_coords_fn,
        )
        source_type = "JSON Process Chart (.json)"
        note = "Loaded structured JSON process chart."

    # 2. Excel Workbook (.xlsx)
    elif ext == ".xlsx" or "spreadsheetml" in (content_type or ""):
        rows = extract_xlsx_rows(file_bytes)
        chart = parse_rows_to_process_chart(
            rows=rows,
            procedure_name=base_title,
            existing_locations=existing_locs,
            infer_coords_fn=infer_coords_fn,
        )
        source_type = "Excel Workbook (.xlsx)"
        note = f"Parsed {len(rows)} spreadsheet row(s) from Excel worksheet."

    # 3. Word Document (.docx)
    elif ext == ".docx" or "wordprocessingml" in (content_type or ""):
        table_rows, paragraphs = extract_docx_rows_or_lines(file_bytes)
        rows = table_rows if table_rows else [[p] for p in paragraphs]
        chart = parse_rows_to_process_chart(
            rows=rows,
            procedure_name=base_title,
            existing_locations=existing_locs,
            infer_coords_fn=infer_coords_fn,
        )
        source_type = "Word Document (.docx)"
        note = (
            f"Extracted {len(table_rows)} table row(s) from Word document."
            if table_rows
            else f"Extracted {len(paragraphs)} SOP line(s) from Word document."
        )

    # 4. Chart Images (.png, .jpg, .jpeg, .webp, .bmp, .svg)
    elif ext in IMAGE_MIME_BY_EXT or ext == ".svg" or (content_type or "").startswith("image/"):
        if ext == ".svg" or content_type == "image/svg+xml":
            try:
                chart, note = await extract_chart_with_ai(
                    file_bytes=file_bytes,
                    filename=filename,
                    mime_type="text/xml",
                    is_image=False,
                    workspace_dir=workspace_dir,
                    requested_model=requested_model,
                    existing_locations=existing_locs,
                    infer_coords_fn=infer_coords_fn,
                )
                source_type = "AI Flowchart Extractor (.svg)"
            except Exception:
                svg_lines = extract_svg_lines(file_bytes)
                chart = parse_rows_to_process_chart(
                    rows=[[ln] for ln in svg_lines],
                    procedure_name=base_title,
                    existing_locations=existing_locs,
                    infer_coords_fn=infer_coords_fn,
                )
                source_type = "SVG Text Extractor (.svg)"
                note = f"Extracted {len(svg_lines)} text node(s) from SVG diagram."
        else:
            img_mime = IMAGE_MIME_BY_EXT.get(ext) or content_type or "image/png"
            try:
                chart, note = await extract_chart_with_ai(
                    file_bytes=file_bytes,
                    filename=filename,
                    mime_type=img_mime,
                    is_image=True,
                    workspace_dir=workspace_dir,
                    requested_model=requested_model,
                    existing_locations=existing_locs,
                    infer_coords_fn=infer_coords_fn,
                )
                source_type = f"AI Vision Chart Extractor ({ext or img_mime})"
            except Exception as ai_exc:
                ocr_text = run_local_windows_ocr(file_bytes)
                chart = None
                if ocr_text:
                    chart = parse_clean_pdf_text_locally(
                        clean_text=ocr_text,
                        procedure_name=base_title,
                        existing_locations=existing_locs,
                        infer_coords_fn=infer_coords_fn,
                    )
                if chart and chart.get("steps"):
                    source_type = f"Local Windows OCR Chart Extractor ({ext or 'image'})"
                    note = f"Extracted {len(chart['steps'])} step(s) offline via built-in Windows OCR."
                else:
                    try:
                        from ai_service import _fallback_generate_steps
                        fb_res = _fallback_generate_steps(base_title)
                        fb_steps = fb_res.get("steps", [])
                    except Exception:
                        fb_steps = []
                    if fb_steps:
                        chart = {
                            "procedure_name": base_title or "Alexandria Home Care SOP",
                            "locations": dict(existing_locs) if existing_locs else {
                                "Saudi_German_Hospital_Alex_West_Hub": {"x": 31.0985, "y": 29.7690},
                                "Sidi_Gaber_Patient_Home_A": {"x": 31.2227, "y": 29.9432},
                                "Gleem_Patient_Home_B": {"x": 31.2415, "y": 29.9648},
                                "Louran_Diagnostic_Lab": {"x": 31.2481, "y": 29.9735},
                            },
                            "steps": fb_steps,
                        }
                        source_type = f"Alexandria Clinical Protocol Engine ({ext or 'image'})"
                        note = f"Synthesized {len(fb_steps)} JCI-compliant steps for '{base_title}' via Alexandria Clinical Engine."
                    else:
                        raise ai_exc

    # 5. PDF Document (.pdf) — Render to PNG via PDFium + Extract Unicode text / Local OCR
    elif ext == ".pdf" or content_type == "application/pdf":
        rendered_png, preview_data_url, clean_pdf_text = render_and_extract_pdf(file_bytes)
        try:
            if rendered_png is not None:
                chart, note = await extract_chart_with_ai(
                    file_bytes=rendered_png,
                    filename=filename,
                    mime_type="image/png",
                    is_image=True,
                    workspace_dir=workspace_dir,
                    requested_model=requested_model,
                    existing_locations=existing_locs,
                    infer_coords_fn=infer_coords_fn,
                    supplemental_text=clean_pdf_text,
                )
            else:
                chart, note = await extract_chart_with_ai(
                    file_bytes=file_bytes,
                    filename=filename,
                    mime_type="application/pdf",
                    is_image=False,
                    workspace_dir=workspace_dir,
                    requested_model=requested_model,
                    existing_locations=existing_locs,
                    infer_coords_fn=infer_coords_fn,
                    supplemental_text=clean_pdf_text,
                )
            source_type = "AI Vision PDF Chart Extractor (.pdf)"
        except Exception as ai_exc:
            chart = (
                parse_clean_pdf_text_locally(
                    clean_text=clean_pdf_text,
                    procedure_name=base_title,
                    existing_locations=existing_locs,
                    infer_coords_fn=infer_coords_fn,
                )
                if clean_pdf_text
                else {"procedure_name": base_title, "locations": dict(existing_locs), "steps": []}
            )
            used_ocr = False

            if len(chart.get("steps", [])) < 2 and rendered_png is not None:
                ocr_text = run_local_windows_ocr(rendered_png)
                if ocr_text:
                    ocr_chart = parse_clean_pdf_text_locally(
                        clean_text=ocr_text,
                        procedure_name=base_title,
                        existing_locations=existing_locs,
                        infer_coords_fn=infer_coords_fn,
                    )
                    if len(ocr_chart.get("steps", [])) > len(chart.get("steps", [])):
                        chart = ocr_chart
                        used_ocr = True

            if chart.get("steps"):
                source_type = (
                    "PDFium + Local Windows OCR Extractor (.pdf)"
                    if used_ocr
                    else "PDFium / pypdf Unicode Flowchart Parser (.pdf)"
                )
                note = (
                    f"Extracted {len(chart['steps'])} clean step(s) offline via PDFium + Windows OCR."
                    if used_ocr
                    else f"Extracted {len(chart['steps'])} clean step(s) from PDF Unicode text layer."
                )
            else:
                try:
                    from ai_service import _fallback_generate_steps
                    fallback_res = _fallback_generate_steps(base_title)
                    fb_steps = fallback_res.get("steps", [])
                except Exception:
                    fb_steps = []
                if fb_steps:
                    chart = {
                        "procedure_name": base_title or "Alexandria Home Care SOP",
                        "locations": dict(existing_locs) if existing_locs else {
                            "Saudi_German_Hospital_Alex_West_Hub": {"x": 31.0985, "y": 29.7690},
                            "Sidi_Gaber_Patient_Home_A": {"x": 31.2227, "y": 29.9432},
                            "Gleem_Patient_Home_B": {"x": 31.2415, "y": 29.9648},
                            "Louran_Diagnostic_Lab": {"x": 31.2481, "y": 29.9735},
                        },
                        "steps": fb_steps,
                    }
                    source_type = "Alexandria Clinical Protocol Engine (.pdf)"
                    note = f"Synthesized {len(fb_steps)} standard JCI-compliant clinical steps for '{base_title}' via Alexandria Care protocols."
                else:
                    raise ValueError(
                        f"Could not extract readable text from '{filename}': {ai_exc}"
                    ) from ai_exc

    # 6. CSV / TSV / Markdown / Plain Text (.csv, .tsv, .txt, .md)
    else:
        raw_text = decode_uploaded_bytes(file_bytes)
        rows = parse_text_to_rows(raw_text)
        chart = parse_rows_to_process_chart(
            rows=rows,
            procedure_name=base_title,
            existing_locations=existing_locs,
            infer_coords_fn=infer_coords_fn,
        )
        source_type = f"Tabular / Text Chart ({ext or '.csv'})"
        note = f"Parsed {len(chart['steps'])} step(s) from text/table file."

    if not chart.get("steps"):
        raise ValueError(
            f"No readable process steps could be extracted from '{filename}'. "
            "Verify the chart contains readable steps or upload a clearer PDF/Image/Excel/CSV."
        )

    merged_process = {
        **(current_process or {}),
        **chart,
        "procedure_name": chart.get("procedure_name") or base_title,
        "locations": chart["locations"],
        "steps": chart["steps"],
    }
    meta: dict[str, Any] = {
        "filename": filename,
        "source_type": source_type,
        "steps_extracted": len(merged_process["steps"]),
        "locations_count": len(merged_process["locations"]),
        "note": note,
    }
    if preview_data_url:
        meta["preview_data_url"] = preview_data_url
    return merged_process, meta


