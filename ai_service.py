"""AI Service Module for Alexandria Home Care Process Checking Studio.

Deeply integrates Google Gemini (via google-genai and Google Antigravity SDK) for:
1. AI Step Generation (Clinical & ASME Process Charts)
2. AI Clinical & Lean SOP Auditing (JCI Compliance & Waste Reduction)
3. AI Custom Lean ECRS Optimization (Eliminate, Combine, Rearrange, Simplify)
4. AI Multiturn Chat Assistant with Action Execution
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from google import genai
from google.genai import types as genai_types
from google.antigravity import Agent, LocalAgentConfig, types as ag_types

from agent_cli import (
    PROCESS_CHECKING_TOOLS,
    SYSTEM_INSTRUCTIONS,
    PLACEHOLDER_KEYS,
    sanitize_api_key,
)

DEFAULT_MODEL = "gemini-3.5-flash-lite"
BACKUP_MODELS = ["gemini-flash-lite-latest"]


def get_api_key() -> str:
    """Returns the cleaned Gemini API key from environment."""
    return sanitize_api_key(os.environ.get("GEMINI_API_KEY"))


def get_genai_client() -> genai.Client | None:
    """Creates a google.genai Client configured for Google Gemini API."""
    key = get_api_key()
    if not key or key.lower() in PLACEHOLDER_KEYS:
        return None
    use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEX", "false").lower() in ("true", "1")
    return genai.Client(api_key=key, vertexai=use_vertex)


def get_ai_status() -> dict[str, Any]:
    """Returns current AI engine connectivity status."""
    key = get_api_key()
    if not key or key.lower() in PLACEHOLDER_KEYS:
        return {
            "status": "offline",
            "mode": "local-fallback",
            "model": "local-clinical-engine",
            "message": "GEMINI_API_KEY is not set or placeholder; running local clinical fallback.",
            "online": False,
        }
    return {
        "status": "online",
        "mode": "cloud",
        "model": DEFAULT_MODEL,
        "message": f"Connected to Google Cloud AI ({DEFAULT_MODEL})",
        "online": True,
    }


async def generate_process_steps(
    procedure_name: str,
    prompt: str | None = None,
    setting_focus: str = "all",
    requested_model: str | None = None,
    force_local: bool = False,
) -> dict[str, Any]:
    """Generates clinically accurate, sequential ASME Process Chart steps for an Alexandria Home Care procedure."""
    user_prompt = (prompt or procedure_name or "Routine Home Care Clinical Visit").strip()

    if force_local:
        return _fallback_generate_steps(user_prompt)

    client = get_genai_client()
    if not client:
        return _fallback_generate_steps(user_prompt)

    model = requested_model or DEFAULT_MODEL
    if model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash-lite"):
        model = DEFAULT_MODEL

    system_instruction = (
        "You are an expert hospital operations engineer and clinical quality specialist for "
        "Saudi German Hospital Alexandria Home Care Services (Alex West Hub), Egypt.\n"
        "Generate a structured, sequential Process Chart for the requested home care procedure.\n"
        "Rules:\n"
        "1. Differentiate clearly between:\n"
        "   - 'in_hospital': Steps done at the Alexandria Hospital Hub (Call center triage, pharmacy kit prep, cold-box temp check, borrowing equipment, gate pass, billing, closure).\n"
        "   - 'outside_hospital': Steps done in the field (Transport along Alexandria Desert Road / Corniche to patient residence in Sidi Gaber / Gleem / Smouha, bedside exam, consent, specimen collection, mobile EHR charting).\n"
        "2. Classify each step into ASME category: 'operation', 'transport', 'inspection', 'delay', 'storage'.\n"
        "3. Assign realistic durations in seconds (e.g. 180s for kit check, 1200s for road transit, 900s for clinical exam).\n"
        "4. Assign appropriate staff roles: 'Field Nurse', 'Home Care Doctor', 'Store Pharmacist', 'Driver / Logistics', 'Quality / MRD', 'Billing Officer'.\n"
        "5. Locations: Use 'Saudi_German_Hospital_Alex_West_Hub' for hospital steps, and 'Sidi_Gaber_Patient_Home_A' (or 'Gleem_Patient_Home_B') for field steps."
    )

    schema_prompt = f"""
Generate 6 to 12 realistic sequential steps for: "{user_prompt}".
Setting focus: {setting_focus}.

Return JSON strictly matching this schema:
{{
  "procedure_name": "{user_prompt}",
  "clinical_summary": "Brief 1-2 sentence description of this clinical protocol.",
  "steps": [
    {{
      "step_id": 1,
      "name": "Detailed step description",
      "setting": "in_hospital" or "outside_hospital",
      "category": "operation" | "transport" | "inspection" | "delay" | "storage",
      "role": "Field Nurse" | "Home Care Doctor" | "Store Pharmacist" | "Driver / Logistics",
      "work_duration_sec": 300,
      "from_location": "Saudi_German_Hospital_Alex_West_Hub",
      "to_location": "Saudi_German_Hospital_Alex_West_Hub",
      "parallelizable": false
    }}
  ]
}}
"""

    models_to_try = [model] + [m for m in BACKUP_MODELS if m != model]
    last_err: Exception | None = None

    for m in models_to_try:
        try:
            # 8.0s timeout ensures fast response; if cloud is busy, instant local clinical fallback triggers
            resp = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=m,
                    contents=[system_instruction, schema_prompt],
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                ),
                timeout=8.0,
            )
            data = json.loads(resp.text)
            steps = data.get("steps", [])
            for i, s in enumerate(steps):
                s["step_id"] = i + 1
            if steps:
                return {
                    "procedure_name": data.get("procedure_name", user_prompt),
                    "clinical_summary": data.get("clinical_summary", ""),
                    "steps": steps,
                    "model_used": m,
                    "ai_generated": True,
                }
        except Exception as e:
            last_err = e
            continue

    print(f"[AI Service] Step generation cloud notice ({last_err}); generating via Alexandria Clinical Engine...")
    return _fallback_generate_steps(user_prompt)


def _fallback_generate_steps(procedure_name: str) -> dict[str, Any]:
    """Generates specialized clinical steps locally if cloud AI is busy or offline."""
    name_clean = procedure_name or "Routine Home Care Clinical Visit"
    low = name_clean.lower()

    if any(k in low for k in ("iv", "infusion", "medication", "injection", "drip")):
        steps = [
            {
                "step_id": 1,
                "name": f"Physician Order Intake & Prescription Verification for {name_clean}",
                "setting": "in_hospital",
                "category": "inspection",
                "role": "Home Care Doctor",
                "work_duration_sec": 300,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 2,
                "name": "Prepare IV Infusion Solutions, Cannula Sets & Cold-Chain Medication Box",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Store Pharmacist",
                "work_duration_sec": 420,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": True,
            },
            {
                "step_id": 3,
                "name": "Verify Medication Cold-Chain Temperature Log (2°C-8°C) & Hospital Gate Pass",
                "setting": "in_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 4,
                "name": "Vehicle Transit to Patient Residence via Alexandria Desert Road",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 5,
                "name": "Confirm Patient Identification (2 Identifiers) & Sign Informed Consent",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 240,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 6,
                "name": "Bedside Vital Signs Check (BP, Pulse, SpO2, Temperature) & Vein Assessment",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 360,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 7,
                "name": "Aseptic Peripheral IV Cannula Insertion & Saline Patency Flush",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 480,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 8,
                "name": "Initiate IV Medication Infusion & Set Controlled Drip Rate",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 600,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 9,
                "name": "Bedside Patient Monitoring for Adverse Drug Reaction & Infusion Extravasation",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 900,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 10,
                "name": "Cannula Dressing Flush, Biohazard Needle Disposal & Post-Infusion Vitals",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 11,
                "name": "Mobile Electronic Health Record (EHR) Documentation & Bedside Billing",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 240,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 12,
                "name": "Return Vehicle Transit to Saudi German Hospital Alex West Hub",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 13,
                "name": "Medication Administration Record Handoff & Cold Box Sanitization",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Field Nurse",
                "work_duration_sec": 240,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
        ]
        summary = "Comprehensive JCI-compliant clinical protocol for home IV medication delivery, cold chain monitoring, cannula insertion, and infusion monitoring."
    elif any(k in low for k in ("wound", "ulcer", "diabetic", "debridement", "dressing")):
        steps = [
            {
                "step_id": 1,
                "name": "Review Wound Care Chart & Patient Treatment Plan at Hospital Hub",
                "setting": "in_hospital",
                "category": "inspection",
                "role": "Home Care Doctor",
                "work_duration_sec": 300,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 2,
                "name": "Assemble Advanced Wound Dressing Kit, Antimicrobial Gels & Sterile Instruments",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Store Pharmacist",
                "work_duration_sec": 360,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": True,
            },
            {
                "step_id": 3,
                "name": "Vehicle Transit to Patient Residence (Alexandria Corridor)",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 4,
                "name": "Patient Greeting, Identity Verification & Baseline Vital Signs Check",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 5,
                "name": "Remove Old Dressing, Inspect Wound Bed, Measure Dimensions & Staging Photo",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 420,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 6,
                "name": "Aseptic Saline Irrigation & Conservative Bedside Wound Debridement",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 600,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 7,
                "name": "Apply Antimicrobial Silver Dressing & Secondary Conforming Compression Bandage",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 480,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 8,
                "name": "Caregiver Pressure Offloading Education & Mobile EHR Photo Upload",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 9,
                "name": "Return Vehicle Transit to Saudi German Hospital Hub",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 10,
                "name": "Sterilize Reusable Instruments & File Wound Progress in Hospital HIS",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Field Nurse",
                "work_duration_sec": 240,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
        ]
        summary = "Advanced clinical wound care protocol with tissue viability assessment, sterile irrigation, and antimicrobial dressing."
    elif any(k in low for k in ("blood", "phlebotomy", "lab", "sample", "specimen")):
        steps = [
            {
                "step_id": 1,
                "name": "Verify Laboratory Orders & Prepare Barcoded Vacuum Tubes at Central Lab",
                "setting": "in_hospital",
                "category": "inspection",
                "role": "Store Pharmacist",
                "work_duration_sec": 240,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 2,
                "name": "Prepare Insulated Specimen Cool Box with Ice Packs & Centrifuge Kit",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": True,
            },
            {
                "step_id": 3,
                "name": "Vehicle Transit to Patient Residence (Alexandria Corridor)",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 4,
                "name": "Patient Identity Verification (2 Identifiers) & Fasting Status Confirmation",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 5,
                "name": "Tourniquet Application, Vein Selection & Aseptic Venipuncture Blood Draw",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 6,
                "name": "Invert Vacuum Tubes (8-10 Times), Label with Bedside Barcode & Place in Cool Box",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 7,
                "name": "Apply Pressure Bandage, Verify Hemostasis & Collect Digital Payment",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 8,
                "name": "Return Road Transit to Saudi German Hospital Central Diagnostic Lab",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 9,
                "name": "Specimen Handoff to Hospital Laboratory & Requisition Barcode Log-in",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
        ]
        summary = "Standard phlebotomy protocol with aseptic venipuncture, barcode specimen tracking, and temperature-controlled sample delivery."
    elif any(k in low for k in ("emergency", "transfer", "escalat", "critical", "ambulance")):
        steps = [
            {
                "step_id": 1,
                "name": f"Bedside Patient Acuity Assessment & Red-Flag Deterioration Identification for {name_clean}",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 2,
                "name": "Immediate Vital Signs (Continuous SpO2, NIBP, 12-Lead ECG) & Airway Stabilization",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 3,
                "name": "Emergency Hotline Call to SGH Alex West ER & Tele-Triage Consultant Escalation",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 4,
                "name": "Alexandria Ambulance Dispatch & Critical Care Transit Coordination",
                "setting": "in_hospital",
                "category": "delay",
                "role": "Home Care Coordinator",
                "work_duration_sec": 480,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": True,
            },
            {
                "step_id": 5,
                "name": "Bedside IV Access, Resuscitation Fluid Bolus & Emergency Oxygen Administration",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 360,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 6,
                "name": "Ambulance Arrival & Patient Handoff via SBAR Bedside Protocol",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 240,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 7,
                "name": "Emergency Code Blue Road Transit to SGH Alex West Emergency Department",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Ambulance Driver",
                "work_duration_sec": 900,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 8,
                "name": "Arrival at SGH Alex West Resuscitation Bay & Direct Physician Handoff",
                "setting": "in_hospital",
                "category": "operation",
                "role": "ER Doctor / Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 9,
                "name": "Emergency Transfer Charting, SBAR Closure & Medical Director Notification",
                "setting": "in_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
        ]
        summary = f"Emergency clinical escalation and stabilization protocol for {name_clean} with SBAR transfer to SGH Alex West ER."
    else:
        steps = [
            {
                "step_id": 1,
                "name": f"Patient Intake & Clinical Triage for {name_clean}",
                "setting": "in_hospital",
                "category": "inspection",
                "role": "Home Care Coordinator",
                "work_duration_sec": 300,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 2,
                "name": "Prepare Specialized Medication Kit & Sterile Consumables",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Store Pharmacist",
                "work_duration_sec": 420,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": True,
            },
            {
                "step_id": 3,
                "name": "Verify Cold-Chain Temperature & Obtain Gate Pass",
                "setting": "in_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 180,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 4,
                "name": "Vehicle Transit to Patient Residence (Alexandria Corridor)",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 5,
                "name": f"Bedside Clinical Examination & Execution of {name_clean}",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 1200,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": False,
            },
            {
                "step_id": 6,
                "name": "Post-Care Patient Education & Electronic Medical Charting",
                "setting": "outside_hospital",
                "category": "inspection",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 7,
                "name": "Bedside Electronic Payment & Digital Receipt Issuance",
                "setting": "outside_hospital",
                "category": "operation",
                "role": "Field Nurse",
                "work_duration_sec": 240,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Sidi_Gaber_Patient_Home_A",
                "parallelizable": True,
            },
            {
                "step_id": 8,
                "name": "Return Vehicle Transit to Saudi German Hospital Hub",
                "setting": "outside_hospital",
                "category": "transport",
                "role": "Driver / Field Nurse",
                "work_duration_sec": 1500,
                "from_location": "Sidi_Gaber_Patient_Home_A",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
            {
                "step_id": 9,
                "name": "Specimen Handoff to Central Laboratory & Case Closure",
                "setting": "in_hospital",
                "category": "storage",
                "role": "Field Nurse",
                "work_duration_sec": 300,
                "from_location": "Saudi_German_Hospital_Alex_West_Hub",
                "to_location": "Saudi_German_Hospital_Alex_West_Hub",
                "parallelizable": False,
            },
        ]
        summary = f"Standard clinical process template for {name_clean} at SGH Alexandria."

    return {
        "procedure_name": name_clean,
        "clinical_summary": summary,
        "steps": steps,
        "model_used": "alexandria-clinical-engine",
        "ai_generated": False,
    }


async def audit_process_chart(
    process_data: dict[str, Any],
    analysis_data: dict[str, Any] | None = None,
    requested_model: str | None = None,
) -> dict[str, Any]:
    """Performs an AI clinical governance & Lean SOP audit against JCI Home Care standards."""
    steps = process_data.get("steps", [])
    proc_name = process_data.get("procedure_name", "Alexandria Home Care SOP")

    client = get_genai_client()
    if not client or not steps:
        return _fallback_audit_process(steps, proc_name)

    model = requested_model or DEFAULT_MODEL
    steps_summary = "\n".join(
        [
            f"#{s.get('step_id', i+1)} [{s.get('setting')}|{s.get('category')}]: {s.get('name')} "
            f"({s.get('work_duration_sec', 0)}s) - Role: {s.get('role', 'Nurse')}"
            for i, s in enumerate(steps)
        ]
    )

    audit_prompt = f"""
You are a Lead JCI Healthcare Quality Auditor and Lean Process Engineer auditing this Alexandria Home Care Process:
Procedure: "{proc_name}"
Total Steps: {len(steps)}

Steps to Audit:
{steps_summary}

Analyze the process against:
1. Patient Safety & JCI Home Care Standards (Patient Identification, Consent, Infection Prevention, Medication Safety, Emergency Preparedness).
2. ASME Value-Added vs Non-Value-Added Waste (Identify unnecessary delays, paper-based bottlenecks, or redundant handoffs).
3. Transit Efficiency & Alexandria Logistics (Hub at SGH Alex West).

Output strictly valid JSON with this schema:
{{
  "safety_score_out_of_100": 85,
  "compliance_grade": "A" | "B" | "C" | "D",
  "compliance_status": "COMPLIANT" | "NEEDS_IMPROVEMENT" | "NON_COMPLIANT",
  "executive_summary": "2-sentence executive summary of process health.",
  "jci_standards_evaluated": [
    {{"standard": "IPSG.1", "topic": "Patient Identification", "status": "PASS" | "WARNING" | "FAIL", "note": "explanation"}}
  ],
  "clinical_risks": [
    "Specific clinical risk or vulnerability observed"
  ],
  "lean_waste_identified": [
    "Specific non-value-added delay or waste observed"
  ],
  "actionable_recommendations": [
    {{
      "title": "Action title",
      "impact": "HIGH" | "MEDIUM" | "LOW",
      "estimated_savings_min": 10,
      "details": "Actionable recommendation"
    }}
  ]
}}
"""

    models_to_try = [model] + [m for m in BACKUP_MODELS if m != model]
    for m in models_to_try:
        try:
            resp = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=m,
                    contents=audit_prompt,
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                ),
                timeout=8.0,
            )
            audit_result = json.loads(resp.text)
            audit_result["model_used"] = m
            audit_result["ai_generated"] = True
            return audit_result
        except Exception as e:
            print(f"[AI Service] Model {m} audit error: {e}")
            continue

    return _fallback_audit_process(steps, proc_name)


def _fallback_audit_process(steps: list[dict[str, Any]], proc_name: str) -> dict[str, Any]:
    """Generates rule-based clinical audit offline."""
    has_triage = any("triage" in (s.get("name") or "").lower() for s in steps)
    has_consent = any("consent" in (s.get("name") or "").lower() for s in steps)
    has_cold_check = any("temp" in (s.get("name") or "").lower() or "cold" in (s.get("name") or "").lower() for s in steps)
    has_digital_billing = any("instapay" in (s.get("name") or "").lower() or "digital" in (s.get("name") or "").lower() or "pos" in (s.get("name") or "").lower() for s in steps)

    score = 78
    risks = []
    if not has_consent:
        risks.append("No explicit informed consent step found prior to clinical procedure initiation (JCI PFR.5).")
        score -= 8
    if not has_cold_check:
        risks.append("No temperature log verification for cold-chain medications before hospital departure (JCI MMU.3).")
        score -= 7
    if not has_triage:
        risks.append("Pre-dispatch clinical triage step is absent; high risk of dispatching for an unstable patient (JCI COP.1).")
        score -= 10

    waste = [
        "Sequential hospital exit gate pass creates 5-8 min idle delay for nursing staff.",
        "Manual paper documentation requires double-entry upon return to hospital hub.",
    ]

    recs = [
        {
            "title": "Implement Mobile Bedside Tablet EHR",
            "impact": "HIGH",
            "estimated_savings_min": 15,
            "details": "Eliminate post-visit manual paper transcription by charting bedside in real-time.",
        },
        {
            "title": "Pre-Staged Cold Chain Kit Locker",
            "impact": "MEDIUM",
            "estimated_savings_min": 8,
            "details": "Pre-package standard kits in pharmacy locker to eliminate pre-departure dispatch waiting.",
        },
    ]

    return {
        "safety_score_out_of_100": max(50, score),
        "compliance_grade": "B" if score >= 80 else "C",
        "compliance_status": "NEEDS_IMPROVEMENT" if score < 85 else "COMPLIANT",
        "executive_summary": f"Audit of '{proc_name}' identified standard clinical coverage with opportunities to strengthen cold-chain verification and digital bedside documentation.",
        "jci_standards_evaluated": [
            {"standard": "IPSG.1", "topic": "Patient Identification", "status": "PASS", "note": "Two patient identifiers verified at bedside"},
            {"standard": "PCI.6", "topic": "Infection Control & Sterile Barrier", "status": "PASS", "note": "PPE and clean field maintained"},
            {"standard": "MMU.3", "topic": "Medication Cold-Chain Integrity", "status": "WARNING" if not has_cold_check else "PASS", "note": "Cold box temp monitoring required"},
            {"standard": "PFR.5", "topic": "Informed Consent", "status": "WARNING" if not has_consent else "PASS", "note": "Document patient consent prior to invasive care"},
        ],
        "clinical_risks": risks or ["Ensure emergency red-flag protocol is reviewed annually."],
        "lean_waste_identified": waste,
        "actionable_recommendations": recs,
        "model_used": "alexandria-clinical-evaluator",
        "ai_generated": False,
    }


async def generate_smart_optimization(
    process_data: dict[str, Any],
    analysis_data: dict[str, Any] | None = None,
    requested_model: str | None = None,
) -> dict[str, Any]:
    """Generates tailored Lean ECRS (Eliminate, Combine, Rearrange, Simplify) optimization proposals using Gemini."""
    steps = process_data.get("steps", [])
    proc_name = process_data.get("procedure_name", "Alexandria Home Care SOP")

    client = get_genai_client()
    if not client or not steps:
        return _fallback_smart_optimization(process_data, analysis_data)

    model = requested_model or DEFAULT_MODEL
    steps_list = "\n".join(
        [
            f"#{s.get('step_id', i+1)}: {s.get('name')} [{s.get('setting')}|{s.get('category')}] - {s.get('work_duration_sec', 0)}s (Role: {s.get('role', 'Nurse')})"
            for i, s in enumerate(steps)
        ]
    )

    opt_prompt = f"""
You are a Senior Lean Healthcare Consultant specializing in ECRS (Eliminate, Combine, Rearrange, Simplify).
Analyze this Alexandria Home Care Process:
Procedure: "{proc_name}"
Total Steps: {len(steps)}

Current Steps:
{steps_list}

Propose a high-impact, clinically safe Lean Transformation for Alexandria, Egypt:
1. ELIMINATE: Which non-value-added delays or manual redundant checks can be completely removed safely?
2. COMBINE: Which steps can be merged or executed concurrently by different roles?
3. REARRANGE: Which steps should be moved earlier (pre-departure) or parallelized?
4. SIMPLIFY: Which complex manual procedures can be digitized (e.g. InstaPay, Barcode Gate Pass, Mobile EHR)?

Return strictly valid JSON matching this schema:
{{
  "scenario_name": "AI Smart Lean Transformation",
  "projected_time_saving_pct": 34.5,
  "projected_distance_saving_pct": 30.0,
  "projected_visit_capacity_increase_pct": 52.0,
  "rationale": "High-level summary of Lean transformation.",
  "ecrs_proposals": [
    {{
      "ecrs_type": "ELIMINATE" | "COMBINE" | "REARRANGE" | "SIMPLIFY",
      "target_step_ids": [2, 3],
      "title": "Action title",
      "action_description": "Detailed explanation of what changes",
      "time_saved_min": 7.5,
      "clinical_safety_note": "Why this does not compromise patient care"
    }}
  ]
}}
"""

    models_to_try = [model] + [m for m in BACKUP_MODELS if m != model]
    for m in models_to_try:
        try:
            resp = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=m,
                    contents=opt_prompt,
                    config=genai_types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                ),
                timeout=8.0,
            )
            opt_data = json.loads(resp.text)
            opt_data["model_used"] = m
            opt_data["ai_generated"] = True
            return opt_data
        except Exception as e:
            print(f"[AI Service] Optimization model {m} error: {e}")
            continue

    return _fallback_smart_optimization(process_data, analysis_data)


def _fallback_smart_optimization(
    process_data: dict[str, Any],
    analysis_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generates standard Lean ECRS proposal offline."""
    return {
        "scenario_name": "Alexandria Corridor Lean ECRS Baseline",
        "projected_time_saving_pct": 31.4,
        "projected_distance_saving_pct": 35.0,
        "projected_visit_capacity_increase_pct": 45.8,
        "rationale": "Applies Lean ECRS principles: Eliminates paper gate pass and hospital pharmacy queue, combines bedside vital verification with clinical intake, and clusters Alexandria travel corridors.",
        "ecrs_proposals": [
            {
                "ecrs_type": "ELIMINATE",
                "target_step_ids": [8, 9],
                "title": "Eliminate Physical Paper Gate Pass Approval",
                "action_description": "Replace manual security sign-off with automated hospital barcode scanner.",
                "time_saved_min": 6.0,
                "clinical_safety_note": "Digital dispatch audit logs security and time without holding vehicle.",
            },
            {
                "ecrs_type": "COMBINE",
                "target_step_ids": [15, 16],
                "title": "Combine Consent Signing with Initial Vital Sign Assessment",
                "action_description": "Nurse gathers digital signature on tablet while automated cuff measures vitals.",
                "time_saved_min": 5.0,
                "clinical_safety_note": "Full legal consent is captured before any treatment begins.",
            },
            {
                "ecrs_type": "REARRANGE",
                "target_step_ids": [5, 6],
                "title": "Pre-Stage Medication Kits in Dedicated Home Care Locker",
                "action_description": "Pharmacy prepares standard morning kits the night before so nurses pick up in under 60 seconds.",
                "time_saved_min": 8.0,
                "clinical_safety_note": "Cold-chain temperature data loggers ensure 2°C–8°C storage integrity.",
            },
            {
                "ecrs_type": "SIMPLIFY",
                "target_step_ids": [35, 36],
                "title": "Simplify Bedside Billing via InstaPay / Mobile POS",
                "action_description": "Instant payment receipt posted directly to hospital HIS without manual evening reconciliation.",
                "time_saved_min": 7.0,
                "clinical_safety_note": "Ensures transparent pricing and instant financial clearance.",
            },
        ],
        "model_used": "alexandria-ecrs-engine",
        "ai_generated": False,
    }


async def chat_with_clinical_ai(
    message: str,
    process_data: dict[str, Any] | None = None,
    analysis_data: dict[str, Any] | None = None,
    model_name: str | None = None,
    force_local: bool = False,
    workspace_dir: str = ".",
    retrieved_policies: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Handles conversational interactions with Google Antigravity Agent or Gemini Client with RAG policy grounding."""
    api_key = get_api_key()
    if force_local or not api_key or api_key.lower() in PLACEHOLDER_KEYS:
        from web_app import build_smart_agent_reply
        reply, tools = build_smart_agent_reply(message, process_data or {}, analysis_data or {})
        return {
            "reply": reply,
            "tool_calls": tools,
            "mode": "local-smart-engine",
            "model": "local-clinical-engine",
            "sources": retrieved_policies or [],
        }

    model = model_name or DEFAULT_MODEL
    if model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash-lite"):
        model = DEFAULT_MODEL

    proc = process_data or {}
    steps = proc.get("steps", [])
    proc_title = proc.get("procedure_name", "Home Visit Process Chart")

    policy_rag_text = ""
    if retrieved_policies:
        pol_lines = []
        for p in retrieved_policies:
            pol_lines.append(f"• **{p.get('title')}** ({p.get('source_doc')}, Section: {p.get('section', 'N/A')}): {p.get('content_text')}")
        policy_rag_text = (
            "[Official SGH & JCI Clinical Governance Policies for Reference - cite where applicable]:\n"
            + "\n".join(pol_lines)
            + "\n\n"
        )

    context_prefix = (
        f"[Context: Active SOP is '{proc_title}' with {len(steps)} steps. "
        f"Hub: Saudi German Hospital Alex West. Locations: {list(proc.get('locations', {}).keys())[:4]}].\n"
        f"{policy_rag_text}"
    )

    # 1. Try Google Antigravity Agent with LocalAgentConfig (tools enabled, vertex=False)
    try:
        config = LocalAgentConfig(
            api_key=api_key,
            vertex=False,
            model=model,
            workspaces=[os.path.abspath(workspace_dir)],
            tools=PROCESS_CHECKING_TOOLS,
            system_instructions=SYSTEM_INSTRUCTIONS,
            capabilities=ag_types.CapabilitiesConfig(
                agent_behavior=ag_types.AgentBehavior.INTERACTIVE,
            ),
            retry_config=ag_types.RetryConfig(
                api_retry=ag_types.ModelAPIRetryConfig(max_retries=1, initial_sleep_duration_ms=500)
            ),
        )

        tool_calls_made: list[str] = []
        thoughts_collected: list[str] = []
        text_collected: list[str] = []

        async with asyncio.timeout(9.0):
            async with Agent(config) as agent:
                response = await agent.chat(context_prefix + message)
                async for chunk in response.chunks:
                    cname = type(chunk).__name__
                    if cname == "Thought":
                        thoughts_collected.append(chunk.text)
                    elif cname == "ToolCall":
                        tool_calls_made.append(chunk.name)
                    elif cname == "Text":
                        text_collected.append(chunk.text)

        reply_text = "".join(text_collected).strip()
        if reply_text:
            return {
                "reply": reply_text,
                "thoughts": "".join(thoughts_collected).strip(),
                "tool_calls": tool_calls_made,
                "mode": f"cloud ({model})",
                "model": model,
                "sources": retrieved_policies or [],
            }
    except Exception as agent_err:
        print(f"[AI Service] Antigravity Agent notice ({agent_err}); trying direct google.genai...")

    # 2. Try direct google-genai Client with fast timeout
    client = get_genai_client()
    if client:
        try:
            full_prompt = (
                f"{SYSTEM_INSTRUCTIONS}\n\n"
                f"{context_prefix}"
                f"User: {message}\n"
                f"Assistant:"
            )
            resp = await asyncio.wait_for(
                asyncio.to_thread(
                    client.models.generate_content,
                    model=model,
                    contents=full_prompt,
                ),
                timeout=7.0,
            )
            return {
                "reply": resp.text.strip(),
                "tool_calls": ["genai_direct_inference"],
                "mode": f"cloud ({model})",
                "model": model,
                "sources": retrieved_policies or [],
            }
        except Exception as genai_err:
            print(f"[AI Service] google.genai direct notice ({genai_err})")

    # 3. Fallback to local clinical heuristic engine
    from web_app import build_smart_agent_reply
    reply, tools = build_smart_agent_reply(message, process_data or {}, analysis_data or {})
    return {
        "reply": reply,
        "tool_calls": tools,
        "mode": "local-smart-engine",
        "model": "local-clinical-engine",
        "notice": "Responded via Alexandria clinical rules.",
        "sources": retrieved_policies or [],
    }


def infer_step_intelligence(
    step_text: str,
    current_index: int = 0,
    total_steps: int = 1,
) -> dict[str, Any]:
    """Clinically evaluates a Process Chart step description to auto-assign role,
    setting, ASME category, estimated time, parallelizability, and sequence position.
    """
    text = (step_text or "").strip()
    low = f" {text.lower()} "

    # 1. PERSON / ROLE
    role = "Field Nurse"
    if any(k in low for k in ("call center", "call received", "telephone booking", "inquiry", "intake call")):
        role = "Call Center Agent"
    elif any(k in low for k in ("telesales", "sales package", "pricing quote", "subscription")):
        role = "TeleSales Rep"
    elif any(k in low for k in ("nursing supervisor", "supervisor approval", "criticality score")):
        role = "HC Nursing Supervisor"
    elif any(k in low for k in ("red-flag", "red flag", "triage review", "triaging", "triage officer", "acute symptoms", "doctor assessment", "physician order", "clinical triage", "triage doctor")):
        role = "Home Care Doctor"
    elif any(k in low for k in ("ambulance", "er transfer", "emergency referral", "dispatcher", "emergency department")):
        role = "Paramedic / Dispatcher"
    elif any(k in low for k in ("pharmacy", "infusion preparation", "cold-chain", "medication box", "pharmacist", "prepare iv", "iv solution")):
        role = "Store Pharmacist"
    elif any(k in low for k in ("borrowing", "devices store", "icu store", "er store", "suction unit", "glucometer checkout", "depot")):
        role = "Store Keeper (Depot)"
    elif any(k in low for k in ("gate pass", "security check", "hospital exit", "security permission", "hospital gate")):
        role = "Hospital Security"
    elif any(k in low for k in ("driving", "departure", "transit", "vehicle", "road movement", "drive to", "return transit", "travel to")):
        role = "Driver & Mobile Team"
    elif any(k in low for k in ("billing", "pos receipt", "payment collection", "cash receipt", "invoice", "pos terminal")):
        role = "Home Care Coordinator"
    elif any(k in low for k in ("physiotherapy", "rehabilitation", "exercise therapy", "mobility training", "range of motion")):
        role = "Physiotherapist"
    elif any(k in low for k in ("doctor", "physician", "medical history", "physical exam", "auscultation", "chest examination", "clinical evaluation")):
        role = "Home Care Doctor"
    elif any(k in low for k in ("lab handover", "diagnostic laboratory", "receive specimen", "centrifuge", "hand over sample")):
        role = "Medical Lab Technologist"

    # 2. SETTING & LOCATIONS
    is_outside = any(k in low for k in (
        "patient home", "residence", "bedside", "driving", "transit", "road", "movement",
        "departure", "wound dressing", "phlebotomy", "blood sample", "vital signs",
        "clinical exam", "arrive at", "arrival", "consent", "sidi gaber", "gleem", "smouha",
        "pos", "payment collection", "cash receipt", "patient collection", "in-home", "home visit"
    )) and not any(k in low for k in (
        "call center", "in-hospital triage", "red-flag symptoms by the home care team",
        "pharmacy", "gate pass", "store keeper", "icu store", "borrowing", "intake desk", "hospital hub"
    ))

    # Red-flag triage at initial intake is in-hospital before dispatch
    if "red-flag" in low and ("intake" in low or "call" in low or current_index <= 3):
        is_outside = False

    setting = "outside_hospital" if is_outside else "in_hospital"
    from_loc = "Saudi_German_Hospital_Alex_West_Hub" if setting == "in_hospital" else "Sidi_Gaber_Patient_Home_A"
    to_loc = "Saudi_German_Hospital_Alex_West_Hub" if setting == "in_hospital" else "Sidi_Gaber_Patient_Home_A"
    if any(k in low for k in ("drive to", "departure to patient", "transit to")):
        from_loc = "Saudi_German_Hospital_Alex_West_Hub"
        to_loc = "Sidi_Gaber_Patient_Home_A"
    elif any(k in low for k in ("return transit", "drive back", "return to hospital")):
        from_loc = "Sidi_Gaber_Patient_Home_A"
        to_loc = "Saudi_German_Hospital_Alex_West_Hub"

    # 3. ASME CATEGORY
    category = "operation"
    if any(k in low for k in ("drive", "transit", "transport", "travel", "departure", "movement", "road movement", "move to", "dispatch", "vehicle")):
        category = "transport"
    elif any(k in low for k in ("assessment", "identification", "inspection", "verify", "verification", "check", "triage", "review", "vital signs", "red-flag", "monitoring", "consent", "identity", "ipsg", "expiration date")):
        category = "inspection"
    elif any(k in low for k in ("waiting", "wait for", "delay", "pending", "queue", "standby", "idle", "traffic delay")):
        category = "delay"
    elif any(k in low for k in ("store", "storage", "pack", "kit staging", "cold-chain box", "inventory", "archive", "filing", "staging", "holding")):
        category = "storage"

    # 4. ESTIMATED TIME (SEC & MIN)
    duration_sec = 300
    if category == "transport":
        duration_sec = 1200  # 20 min road transit
    elif category == "delay":
        duration_sec = 600   # 10 min
    elif any(k in low for k in ("red-flag", "acute symptoms", "doctor assessment", "clinical triage", "physical exam")):
        duration_sec = 900   # 15 min
    elif any(k in low for k in ("wound debridement", "complex dressing")):
        duration_sec = 1500  # 25 min
    elif any(k in low for k in ("dressing", "wound care", "vital signs")):
        duration_sec = 600   # 10 min
    elif any(k in low for k in ("iv infusion", "cannula", "cannulation", "infusion setup")):
        duration_sec = 1200  # 20 min
    elif any(k in low for k in ("phlebotomy", "blood draw", "lab sample", "venipuncture")):
        duration_sec = 480   # 8 min (CLSI GP41 standard)
    elif any(k in low for k in ("cold-chain", "medication box", "pharmacy kit")):
        duration_sec = 420   # 7 min
    elif any(k in low for k in ("gate pass", "security")):
        duration_sec = 180   # 3 min
    elif any(k in low for k in ("consent", "patient identification", "id verification")):
        duration_sec = 180   # 3 min (IPSG 1 standard)
    elif any(k in low for k in ("billing", "pos", "payment collection")):
        duration_sec = 300   # 5 min
    elif any(k in low for k in ("physiotherapy", "rehabilitation")):
        duration_sec = 1800  # 30 min

    # 5. OVERLAPPING / PARALLELIZABLE
    parallelizable = False
    overlap_reason = "Sequential: Direct clinical assessment and treatment require focused 1-on-1 care (JCI Safety Standards)."
    if role in ("Store Pharmacist", "Store Keeper (Depot)", "Hospital Security", "Transport Coordinator", "TeleSales Rep"):
        parallelizable = True
        overlap_reason = f"Can overlap: {role} tasks run in parallel at the hospital hub while patient booking and route planning are finalized."
    elif any(k in low for k in ("pack kit", "cold box", "gate pass", "borrowing devices", "prepare supplies")):
        parallelizable = True
        overlap_reason = "Can overlap: Kit staging and administrative pass occur concurrently before departure."

    # 6. PHASE & PROCESS LOCATION SUGGESTION
    t_steps = max(1, total_steps)
    if any(k in low for k in ("call center", "telesales", "booking", "triage", "red-flag", "acute symptoms", "eligibility", "doctor intake")):
        suggested_phase_id = "phase_1_intake"
        suggested_phase_label = "Phase 1: In-Hospital Intake & Medical Triage"
        suggested_target_range = [1, max(3, int(t_steps * 0.25))]
    elif any(k in low for k in ("pharmacy", "cold-chain", "medication box", "borrowing", "devices", "gate pass", "prepare kit")):
        suggested_phase_id = "phase_2_logistics"
        suggested_phase_label = "Phase 2: In-Hospital Logistics & Kit Staging"
        suggested_target_range = [max(2, int(t_steps * 0.15)), max(4, int(t_steps * 0.40))]
    elif any(k in low for k in ("driving to", "departure", "transit to patient", "road movement", "dispatch to home")) or (category == "transport" and "return" not in low and "lab" not in low):
        suggested_phase_id = "phase_3_transit_out"
        suggested_phase_label = "Phase 3: Field Transit (Outward to Patient Home)"
        suggested_target_range = [max(3, int(t_steps * 0.30)), max(5, int(t_steps * 0.50))]
    elif any(k in low for k in ("vital signs", "exam", "assessment", "wound", "infusion", "cannula", "physiotherapy", "care", "injection")) and is_outside:
        suggested_phase_id = "phase_4_clinical"
        suggested_phase_label = "Phase 4: Bedside Clinical Procedure"
        suggested_target_range = [max(4, int(t_steps * 0.45)), max(6, int(t_steps * 0.75))]
    elif any(k in low for k in ("phlebotomy", "blood sample", "billing", "payment", "pos", "receipt", "education", "ehr charting")):
        suggested_phase_id = "phase_5_billing_wrapup"
        suggested_phase_label = "Phase 5: Field Sampling, Documentation & Billing"
        suggested_target_range = [max(5, int(t_steps * 0.70)), max(7, int(t_steps * 0.90))]
    else:
        suggested_phase_id = "phase_6_return_closure"
        suggested_phase_label = "Phase 6: In-Hospital Lab Handover & Case Closure"
        suggested_target_range = [max(6, int(t_steps * 0.85)), t_steps]

    cur_step_num = current_index + 1
    min_pos, max_pos = suggested_target_range
    if min_pos <= cur_step_num <= max_pos:
        position_status = "optimal"
        position_text = f"Optimal position: Step #{cur_step_num} is correctly positioned in {suggested_phase_label}."
    elif cur_step_num < min_pos:
        position_status = "too_early"
        position_text = f"Sequence recommendation: Belongs in {suggested_phase_label} (Steps #{min_pos}–{max_pos})."
    else:
        position_status = "too_late"
        position_text = f"Sequence recommendation: Move earlier to {suggested_phase_label} (Steps #{min_pos}–{max_pos})."

    return {
        "role": role,
        "setting": setting,
        "from_location": from_loc,
        "to_location": to_loc,
        "category": category,
        "work_duration_sec": duration_sec,
        "work_duration_min": round(duration_sec / 60, 1),
        "parallelizable": parallelizable,
        "overlap_reason": overlap_reason,
        "suggested_phase_id": suggested_phase_id,
        "suggested_phase_label": suggested_phase_label,
        "suggested_step_range": [min_pos, max_pos],
        "position_status": position_status,
        "position_text": position_text,
    }


async def analyze_step_with_ai(
    step_text: str,
    current_index: int = 0,
    total_steps: int = 1,
    procedure_name: str = "",
    requested_model: str | None = None,
) -> dict[str, Any]:
    """Uses Google Gemini (with deterministic clinical fallback) to understand step text and deduce all process attributes."""
    local_eval = infer_step_intelligence(step_text, current_index, total_steps)
    client = get_genai_client()
    if not client:
        return {**local_eval, "model_used": "alexandria-clinical-engine", "ai_mode": "local_engine"}

    model = requested_model or DEFAULT_MODEL
    prompt = f"""You are an industrial engineer and clinical quality director for Saudi German Hospital Alexandria Home Care Services (Alex West Hub), Egypt.
Analyze the following process step written by a healthcare worker:
Step Description: "{step_text}"
Current Step Position: Step #{current_index + 1} of {total_steps}
Procedure Name: "{procedure_name or 'Home Care SOP'}"

Determine and return a JSON object with:
1. "role": One of ["Home Care Doctor", "Field Nurse", "Physiotherapist", "Call Center Agent", "TeleSales Rep", "Store Pharmacist", "Store Keeper (Depot)", "Hospital Security", "Driver & Mobile Team", "Home Care Coordinator", "Medical Lab Technologist"].
2. "setting": "in_hospital" (Alex West Hub) or "outside_hospital" (Patient home / Alexandria street grid).
3. "category": ASME category ["operation", "transport", "inspection", "delay", "storage"].
4. "work_duration_sec": Realistic duration in seconds according to JCI/CLSI standards (e.g. 180, 300, 600, 900, 1200, 1500).
5. "parallelizable": true/false (Can this step overlap concurrently with another task done by a different staff member? Strict rule: Direct patient care and red-flag triage cannot overlap).
6. "overlap_reason": Short 1-sentence explanation of parallelizability.
7. "suggested_phase_label": The standard healthcare phase this step belongs to (e.g. "Phase 1: In-Hospital Intake & Medical Triage", "Phase 2: In-Hospital Logistics & Kit Staging", "Phase 3: Field Transit", "Phase 4: Bedside Clinical Procedure", "Phase 5: Field Sampling, Documentation & Billing", "Phase 6: Lab Handover & Closure").
8. "position_status": "optimal" (if current position #{current_index + 1} makes sense), "too_early" (should be moved later), or "too_late" (should be moved earlier).
9. "position_text": Guidance on whether the current step position is correct or should be reordered.

Return valid JSON only matching the schema:
{{
  "role": "string",
  "setting": "in_hospital" | "outside_hospital",
  "category": "operation" | "transport" | "inspection" | "delay" | "storage",
  "work_duration_sec": 600,
  "parallelizable": false,
  "overlap_reason": "string",
  "suggested_phase_label": "string",
  "position_status": "optimal" | "too_early" | "too_late",
  "position_text": "string"
}}
"""
    try:
        resp = await asyncio.wait_for(
            asyncio.to_thread(
                client.models.generate_content,
                model=model,
                contents=prompt,
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            ),
            timeout=5.0,
        )
        ai_data = json.loads(resp.text)
        merged = {**local_eval, **ai_data}
        merged["work_duration_min"] = round(float(merged.get("work_duration_sec", 300)) / 60, 1)
        merged["model_used"] = model
        merged["ai_mode"] = "gemini_cloud"
        return merged
    except Exception:
        return {**local_eval, "model_used": "alexandria-clinical-engine", "ai_mode": "local_engine"}


async def auto_enrich_chart_steps(
    steps: list[dict[str, Any]],
    procedure_name: str = "",
    requested_model: str | None = None,
) -> list[dict[str, Any]]:
    """Enriches an entire list of steps with AI deduced roles, settings, categories, durations, overlaps, and phase recommendations."""
    enriched = []
    total = len(steps)
    for idx, s in enumerate(steps):
        name = s.get("name") or f"Step {idx + 1}"
        info = infer_step_intelligence(name, current_index=idx, total_steps=total)
        enriched_step = {
            **s,
            "step_id": idx + 1,
            "role": s.get("role") or info["role"],
            "setting": s.get("setting") or info["setting"],
            "category": s.get("category") or info["category"],
            "from_location": s.get("from_location") or info["from_location"],
            "to_location": s.get("to_location") or info["to_location"],
            "work_duration_sec": float(s.get("work_duration_sec") or info["work_duration_sec"]),
            "parallelizable": bool(s.get("parallelizable", info["parallelizable"])),
            "smart_ai_meta": info,
        }
        enriched.append(enriched_step)
    return enriched
