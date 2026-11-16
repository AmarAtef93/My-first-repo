"""Listed Home Care procedure catalog with ideal (standard) times — Saudi German Hospital, Alex West.

Traceable benchmarks with clinical ownership, governance review dates, and safety notes.
Ideal times reflect standard sterile technique, patient safety, and clinical assessment.
Faster completion is NOT rewarded if safety checks, aseptic preparation, or patient communication are truncated.
"""

from __future__ import annotations

import re
from typing import Any

DEFAULT_BENCHMARK_SOURCE = "Saudi German Health Clinical SOP & JCI Home Care Standards (Accreditation 7th Ed.)"
DEFAULT_CLINICAL_OWNER = "Clinical Quality Directorate & Home Healthcare Committee (SGH Alex West)"
DEFAULT_REVIEW_DATE = "2026-01-15 (Annual Review)"
DEFAULT_SAFETY_NOTE = (
    "Benchmark times reflect standard sterile technique, patient safety, and clinical assessment. "
    "Faster completion must NEVER compromise aseptic protocol, patient identification, or medication double-checks."
)

# fmt: off
PROCEDURE_CATALOG: list[dict[str, Any]] = [
    # ---------------- 1. Intake, Triage & Scheduling (In Hospital) ----------------
    {
        "code": "INT-01",
        "group": "Intake & Triage",
        "name": "Receive Home Visit Call (Call Center)",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Call Center Operations & Patient Experience",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Ensure demographic verification and symptom chief complaint capture.",
        "keywords": ["call center", "call received", "receive call"],
    },
    {
        "code": "INT-02",
        "group": "Intake & Triage",
        "name": "Request Received from TeleSales",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "TeleSales & Home Care Coordination",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Service eligibility check and insurance / package pre-validation.",
        "keywords": ["telesales", "tele sales"],
    },
    {
        "code": "INT-03",
        "group": "Intake & Triage",
        "name": "Contact HC Nursing Supervisor",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Nursing Directorate",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Nurse roster assignment and clinical skill matching.",
        "keywords": ["contact hc nursing supervisor", "nursing supervisor"],
    },
    {
        "code": "INT-04",
        "group": "Intake & Triage",
        "name": "Medical Triaging (Telephone Assessment)",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 300,
        "tolerance_pct": 15,
        "source": "Emergency Triage Standards (MTS / SGH Triage Protocol)",
        "owner": "Emergency Medical Services & Triage Physician",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Rule out red-flag symptoms (chest pain, stroke signs, severe dyspnea) before dispatching home visit.",
        "keywords": ["triag", "triage"],
    },
    {
        "code": "INT-05",
        "group": "Intake & Triage",
        "name": "Emergency Referral to ER Department",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 15,
        "source": "Emergency Dispatch Protocol",
        "owner": "Emergency Department Head",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Critical decision point: reroutes patient to immediate ER care; not part of routine home visits.",
        "keywords": ["er department", "emergency department"],
    },
    {
        "code": "INT-06",
        "group": "Intake & Triage",
        "name": "Check Ambulance Availability",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": "Ambulance Dispatch Guidelines",
        "owner": "Fleet & Paramedic Operations",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Check crew readiness and life-support equipment for urgent transfers.",
        "keywords": ["ambulance"],
    },
    {
        "code": "INT-07",
        "group": "Intake & Triage",
        "name": "Inform Patient of Visit Cost & Availability",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 240,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Patient Financial Services & Coordination",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Transparent price disclosure, deposit policy, and estimated arrival window.",
        "keywords": ["cost of the visit", "inform the patient", "visit cost"],
    },
    {
        "code": "SCH-01",
        "group": "Scheduling & Coordination",
        "name": "Check Transportation Car Availability",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Transport Dispatch Coordinator",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Ensure vehicle sanitization and fuel status.",
        "keywords": ["transportation to check car", "car avilability", "car availability", "contact transportation"],
    },
    {
        "code": "SCH-02",
        "group": "Scheduling & Coordination",
        "name": "Contact OPD Manager",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Outpatient Clinics Management",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Clinician release authorization.",
        "keywords": ["opd manager"],
    },
    {
        "code": "SCH-03",
        "group": "Scheduling & Coordination",
        "name": "Assess Case Criticality",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 15,
        "source": "Clinical Triage Guidelines",
        "owner": "Clinical Quality Supervisor",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Classify priority: Urgent (<2 hrs), Priority (<4 hrs), Routine (Same-day scheduled).",
        "keywords": ["criticality"],
    },
    {
        "code": "SCH-04",
        "group": "Scheduling & Coordination",
        "name": "Reschedule Visit to Nearest Slot",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Operations",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Alternative pathway branch when patient or clinician is unavailable.",
        "keywords": ["rescudle", "reschedule", "re-schedule", "nearest time"],
    },
    {
        "code": "SCH-05",
        "group": "Scheduling & Coordination",
        "name": "Confirm Visit Time with Patient",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Coordination",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Verify patient presence at home address in Alexandria.",
        "keywords": ["confirm wtih the time", "confirm with the time", "confirm the time", "confirm time"],
    },
    {
        "code": "SCH-06",
        "group": "Scheduling & Coordination",
        "name": "Check Doctor & Transportation Availability",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 240,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Medical Staff Scheduling Office",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Coordinated pairing of assigned clinician and designated driver.",
        "keywords": ["doctor availability", "doctor avilability"],
    },
    {
        "code": "SCH-07",
        "group": "Scheduling & Coordination",
        "name": "Refer Patient to OPD Clinic",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Outpatient Scheduling",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Alternative pathway branch: booked directly for hospital consultation.",
        "keywords": ["referral the patient to opd", "refer the patient to opd", "referral to opd", "to opd"],
    },
    {
        "code": "SCH-08",
        "group": "Scheduling & Coordination",
        "name": "Advise Patient to Visit Nearest Hospital",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Patient Safety Officer",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Emergency triage diversion branch.",
        "keywords": ["nearest hospital"],
    },
    {
        "code": "SCH-09",
        "group": "Scheduling & Coordination",
        "name": "Final Confirmation with Patient",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Coordination",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Confirm team dispatch and provide driver phone number.",
        "keywords": ["confirm with patient", "confirm with the patient"],
    },

    # ---------------- 2. Supplies, Devices & Release (In Hospital) ----------------
    {
        "code": "SUP-01",
        "group": "Supplies & Devices",
        "name": "Check Required Medical Devices with Doctor",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Biomedical & Nursing Supervisor",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Verification of portable ECG, suction, monitor or infusion pump readiness.",
        "keywords": ["required devices", "required device"],
    },
    {
        "code": "SUP-02",
        "group": "Supplies & Devices",
        "name": "Check Consumables in ER / ICU Store",
        "setting": "in_hospital",
        "category": "storage",
        "ideal_sec": 300,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Central Pharmacy & Materials Management",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Primary target for Lean pre-staging (eliminating borrowing forms).",
        "keywords": ["er store", "icu store", "consumables in", "aviliablity of consumables", "availability of consumables"],
    },
    {
        "code": "SUP-03",
        "group": "Supplies & Devices",
        "name": "Contact House Supervisor",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Hospital House Supervisor Office",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Inter-department borrowing authorization.",
        "keywords": ["house supervisor"],
    },
    {
        "code": "SUP-04",
        "group": "Supplies & Devices",
        "name": "Send Device Request from Home Care",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Operations",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Electronic device requisition voucher.",
        "keywords": ["send request from home care", "send request"],
    },
    {
        "code": "SUP-05",
        "group": "Supplies & Devices",
        "name": "Determine Lending Unit for Device",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Biomedical Engineering",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Unit allocation check.",
        "keywords": ["unit should the device", "borrowed from", "determine unit"],
    },
    {
        "code": "SUP-06",
        "group": "Supplies & Devices",
        "name": "Submit Device Borrowing Form",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 240,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Materials Management",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Equipment tracking voucher with serial number capture.",
        "keywords": ["borrowing form", "device borrowing"],
    },
    {
        "code": "SUP-07",
        "group": "Supplies & Devices",
        "name": "Store Accepts Request",
        "setting": "in_hospital",
        "category": "storage",
        "ideal_sec": 300,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Pharmacy Storekeeper",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Stock issuance from hospital depot.",
        "keywords": ["request from store", "accept the request from store"],
    },
    {
        "code": "SUP-08",
        "group": "Supplies & Devices",
        "name": "Home Care Accepts Request",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Nurse Supervisor",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Physical inventory handover verification.",
        "keywords": ["accept the request from home care", "request from home care"],
    },
    {
        "code": "SUP-09",
        "group": "Supplies & Devices",
        "name": "Issue Gate Pass",
        "setting": "in_hospital",
        "category": "storage",
        "ideal_sec": 300,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Hospital Security & Asset Protection",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Physical security checkpoint pass for hospital-owned capital assets.",
        "keywords": ["gate pass"],
    },
    {
        "code": "SUP-10",
        "group": "Supplies & Devices",
        "name": "Obtain Exit Permission",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Medical Administration",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Staff out-of-building attendance status update.",
        "keywords": ["permission"],
    },
    {
        "code": "SUP-11",
        "group": "Supplies & Devices",
        "name": "Prepare Home Visit Box / Medical Kit",
        "setting": "in_hospital",
        "category": "storage",
        "ideal_sec": 600,
        "tolerance_pct": 15,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Charge Nurse",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Critical double-check: medication expiry, cold-chain ice pack, PPE, sterile sets.",
        "keywords": ["home visit box", "prepare kit", "medical kit", "visit box"],
    },

    # ---------------- 3. Dispatch & Transit (Outside Hospital) ----------------
    {
        "code": "TRN-01",
        "group": "Dispatch & Transit",
        "name": "Departure of Home Visit Team (Dispatch Handover)",
        "setting": "outside_hospital",
        "category": "transport",
        "ideal_sec": 120,
        "tolerance_pct": 25,
        "source": "Fleet Operations Guidelines",
        "owner": "Transport Supervisor",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Log departure timestamp and mobile kit stowage in vehicle trunk.",
        "keywords": ["departure of the visit", "departure of visit", "departure", "dispatch", "drive to", "transit"],
    },
    {
        "code": "TRN-02",
        "group": "Dispatch & Transit",
        "name": "Emergency Ambulance Dispatch",
        "setting": "outside_hospital",
        "category": "transport",
        "ideal_sec": 120,
        "tolerance_pct": 25,
        "source": "Emergency Medical Services Standard",
        "owner": "Ambulance Operations",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Immediate ambulance wheels-rolling protocol (<2 min from alert).",
        "keywords": ["ambulance dispatch"],
    },
    {
        "code": "TRN-03",
        "group": "Dispatch & Transit",
        "name": "Return to Hospital & Restock",
        "setting": "in_hospital",
        "category": "storage",
        "ideal_sec": 300,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Nursing Team",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Post-visit equipment decontamination and biohazard disposal.",
        "keywords": ["return to", "restock"],
    },

    # ---------------- 4. Clinical Procedures at Patient Home (Outside Hospital, Done After Departure) ----------------
    {
        "code": "CLN-01",
        "group": "Clinical Procedures at Home",
        "name": "Doctor Home Examination & Comprehensive Clinical Assessment",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 1200,
        "tolerance_pct": 20,
        "source": "SGH Internal Medicine Clinical Practice Guidelines",
        "owner": "Chief of Medical Staff & Home Health Committee",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Full clinical history, physical exam, vitals, diagnosis, and treatment plan.",
        "clinical_note": "Comprehensive patient examination must never be rushed below 15 minutes.",
        "keywords": ["doctor perform", "examination", "consultation", "doctor visit", "clinical assessment"],
    },
    {
        "code": "CLN-02",
        "group": "Clinical Procedures at Home",
        "name": "Comprehensive Nursing Assessment & Vital Signs Monitoring",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 600,
        "tolerance_pct": 20,
        "source": "Nursing Clinical Competency Standards",
        "owner": "Director of Nursing",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "BP, pulse, SpO2, temp, blood glucose profiling, and physical nursing assessment.",
        "clinical_note": "Full vital signs panel and medication reconciliation at bedside.",
        "keywords": ["nursing assessment", "vital", "vitals", "bp", "spo2"],
    },
    {
        "code": "CLN-03",
        "group": "Clinical Procedures at Home",
        "name": "Simple Surgical Wound Dressing & Antiseptic Care",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 900,
        "tolerance_pct": 20,
        "source": "Wound Care Society Guidelines & Infection Control Manual",
        "owner": "Wound Care Specialist Nurse & Infection Control",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Clean post-op incision, sterile saline wash, antiseptic dressing and bandage.",
        "clinical_note": "Requires strict sterile field setup and aseptic non-touch technique (ANTT).",
        "keywords": ["simple wound", "wound dressing", "dressing", "incision"],
    },
    {
        "code": "CLN-04",
        "group": "Clinical Procedures at Home",
        "name": "Complex Wound, Diabetic Foot & Pressure Ulcer (Bed Sore) Care",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 1800,
        "tolerance_pct": 20,
        "source": "National Pressure Ulcer Advisory Panel (NPUAP) Guidelines",
        "owner": "Lead Wound Care Consultant",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Wound bed debridement, cavity packing, silver/hydrocolloid dressing, offloading.",
        "clinical_note": "Thorough photographic documentation, measurement, and sterile debridement.",
        "keywords": ["complex wound", "bed sore", "bedsore", "pressure ulcer", "diabetic foot", "debridement"],
    },
    {
        "code": "CLN-05",
        "group": "Clinical Procedures at Home",
        "name": "IV Cannulation & Antibiotic / Fluid Infusion Setup",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 900,
        "tolerance_pct": 20,
        "source": "Infusion Nurses Society (INS) Standards of Practice",
        "owner": "IV Therapy Lead Nurse",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Peripheral venipuncture, cannula securement, priming, infusion pump or drip setup.",
        "clinical_note": "Skin antisepsis with chlorhexidine (30s dry time mandatory). Never rush cannulation.",
        "keywords": ["iv", "cannulation", "cannula", "infusion", "iv medication", "antibiotic infusion"],
    },
    {
        "code": "CLN-06",
        "group": "Clinical Procedures at Home",
        "name": "IM / SC Injection Administration & Patient Observation",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 300,
        "tolerance_pct": 25,
        "source": "Clinical Pharmacology & Medication Administration SOP",
        "owner": "Pharmacy & Therapeutics Committee",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Intramuscular or subcutaneous medication administration with 5-minute allergy check.",
        "clinical_note": "5 Rights of medication administration must be verified at bedside.",
        "keywords": ["injection", "intramuscular", "subcutaneous", "im", "sc"],
    },
    {
        "code": "CLN-07",
        "group": "Clinical Procedures at Home",
        "name": "Phlebotomy & Diagnostic Blood Sample Collection",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 600,
        "tolerance_pct": 20,
        "source": "CLSI Phlebotomy Guidelines (GP41)",
        "owner": "Laboratory Medical Director",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Sterile blood draw, tube labeling, cold storage packaging for hospital lab.",
        "clinical_note": "Positive 2-identifier patient check and immediate tube inversion at bedside.",
        "keywords": ["blood sample", "sample collection", "venipuncture", "phlebotomy", "lab draw"],
    },
    {
        "code": "CLN-08",
        "group": "Clinical Procedures at Home",
        "name": "Urinary Foley Catheter Insertion / Replacement & Balloon Care",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 1200,
        "tolerance_pct": 20,
        "source": "CDC CAUTI Prevention Guidelines & SGH Urological Protocol",
        "owner": "Urology Clinical Lead & Infection Control",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Sterile perineal prep, catheter insertion, balloon inflation, urine bag connection.",
        "clinical_note": "High risk of catheter-associated UTI: strict sterile technique non-negotiable.",
        "keywords": ["catheter", "foley", "urinary catheter", "catheterization"],
    },
    {
        "code": "CLN-09",
        "group": "Clinical Procedures at Home",
        "name": "Nasogastric (NG) Tube Insertion / Replacement & Enteral Feeding",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 1200,
        "tolerance_pct": 20,
        "source": "Clinical Nutrition & Gastroenterology Nursing SOP",
        "owner": "Gastroenterology Lead",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "NG tube placement, aspiration pH check, securement, and feeding trial.",
        "clinical_note": "pH paper gastric aspirate check required before any enteral feed trial.",
        "keywords": ["ng tube", "nasogastric", "ryle", "enteral feeding"],
    },
    {
        "code": "CLN-10",
        "group": "Clinical Procedures at Home",
        "name": "Tracheostomy Tube Care, Deep Suctioning & Cannula Cleaning",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 1200,
        "tolerance_pct": 20,
        "source": "Respiratory Care Protocol & Airway Management Manual",
        "owner": "ICU & Respiratory Therapy Lead",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Airway suctioning, inner cannula wash/replacement, stoma care and tie change.",
        "clinical_note": "Pre-oxygenation and sterile catheter suctioning (<15s per pass).",
        "keywords": ["tracheostomy", "suction", "trach care", "cannula cleaning"],
    },
    {
        "code": "CLN-11",
        "group": "Clinical Procedures at Home",
        "name": "12-Lead Electrocardiogram (ECG) Recording & Tele-Consult",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 600,
        "tolerance_pct": 20,
        "source": "Cardiology Diagnostic Protocol",
        "owner": "Cardiology Department Head",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Electrode placement, 12-lead strip acquisition, upload to hospital cardiologist.",
        "clinical_note": "Artifact-free tracing required; tele-cardiologist confirmation for acute changes.",
        "keywords": ["ecg", "electrocardiogram", "ekg"],
    },
    {
        "code": "CLN-12",
        "group": "Clinical Procedures at Home",
        "name": "Home Physical Therapy & Rehabilitation Session",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 2700,
        "tolerance_pct": 15,
        "source": "Physical Medicine & Rehabilitation Protocol",
        "owner": "Chief Physical Therapist",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Range-of-motion exercises, gait training, therapeutic ultrasound, neuro-rehab.",
        "clinical_note": "Full 45-minute structured session required for therapeutic neuro-muscular adaptation.",
        "keywords": ["physiotherapy", "physio", "physical therapy", "rehabilitation"],
    },
    {
        "code": "CLN-13",
        "group": "Clinical Procedures at Home",
        "name": "Palliative Care, Oncology Support & Pain Protocol",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 2400,
        "tolerance_pct": 20,
        "source": "WHO Palliative Care Guidelines",
        "owner": "Palliative Care Specialist",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Pain scoring, analgesia titration, symptom control, and family caregiver counseling.",
        "clinical_note": "Holistic psychological support and family counseling require adequate unhurried time.",
        "keywords": ["palliative", "oncology", "pain management", "cancer care"],
    },
    {
        "code": "CLN-14",
        "group": "Clinical Procedures at Home",
        "name": "Surgical Drain Care, Suture / Staple Removal & Steri-Strips",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 900,
        "tolerance_pct": 20,
        "source": "Surgical Site Infection (SSI) Guidelines",
        "owner": "General Surgery Quality Committee",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Drain bulb emptying and measurement, sterile suture removal and wound steri-strips.",
        "clinical_note": "Check wound edge approximation before complete staple extraction.",
        "keywords": ["suture removal", "staple removal", "drain care", "stitches"],
    },
    {
        "code": "CLN-15",
        "group": "Clinical Procedures at Home",
        "name": "Bedridden Patient Total Hygiene, Skin Barrier & Turning",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 2400,
        "tolerance_pct": 20,
        "source": "Basic Nursing Care & Pressure Ulcer Prevention Standards",
        "owner": "Nursing Supervisor",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Bed bath, pressure-point barrier cream, sheet change, ergonomic repositioning.",
        "clinical_note": "Full ergonomic turning, skin inspection of sacrum and heels, clean linen change.",
        "keywords": ["bedridden", "hygiene", "bed bath", "repositioning"],
    },
    {
        "code": "CLN-16",
        "group": "Clinical Procedures at Home",
        "name": "Stoma / Colostomy / Ileostomy Bag Change & Peristomal Care",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 1200,
        "tolerance_pct": 20,
        "source": "Wound Ostomy and Continence Nurses Society (WOCN)",
        "owner": "Stoma Care Lead",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Stoma inspection, wafer measurement, barrier paste and pouch change.",
        "clinical_note": "Measure stoma diameter carefully to prevent corrosive skin erythema.",
        "keywords": ["stoma", "colostomy", "ileostomy", "ostomy bag"],
    },
    {
        "code": "CLN-17",
        "group": "Clinical Procedures at Home",
        "name": "Nebulizer Inhalation Therapy & Chest Physiotherapy",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 900,
        "tolerance_pct": 20,
        "source": "British Thoracic Society (BTS) Home Care Guidance",
        "owner": "Pulmonology Consultant",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Bronchodilator nebulization, postural drainage, and percussion/vibration.",
        "clinical_note": "Pre- and post-therapy lung auscultation and pulse oximetry check.",
        "keywords": ["nebulizer", "inhalation", "chest physio"],
    },
    {
        "code": "CLN-18",
        "group": "Clinical Procedures at Home",
        "name": "Pediatric Medical Home Examination & Immunization",
        "setting": "outside_hospital",
        "category": "operation",
        "ideal_sec": 1200,
        "tolerance_pct": 20,
        "source": "Egyptian MoHP & AAP Pediatric Guidelines",
        "owner": "Pediatric Department Head",
        "review_date": DEFAULT_REVIEW_DATE,
        "description": "Pediatric developmental check, immunization administration, parent guidance.",
        "clinical_note": "Growth chart plotting, vaccine cold chain verification, anaphylaxis kit check.",
        "keywords": ["pediatric", "child", "vaccine", "vaccination", "infant"],
    },
    {
        "code": "CLN-19",
        "group": "Clinical Procedures at Home",
        "name": "Report Used Consumables to HC Supervisor",
        "setting": "outside_hospital",
        "category": "storage",
        "ideal_sec": 180,
        "tolerance_pct": 25,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Home Care Nursing Team",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Nurse counts and reports items consumed to supervisor for tariff sync.",
        "keywords": ["used consumables"],
    },
    {
        "code": "CLN-20",
        "group": "Clinical Procedures at Home",
        "name": "Receive Visit Amount from HC Supervisor",
        "setting": "outside_hospital",
        "category": "delay",
        "ideal_sec": 180,
        "tolerance_pct": 25,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Patient Accounting Office",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Waiting for pricing verification; target for digital instant tariff push.",
        "keywords": ["amount of visit", "nurse aid"],
    },
    {
        "code": "CLN-21",
        "group": "Clinical Procedures at Home",
        "name": "Payment Collection at Patient Home (Cash / Visa / InstaPay)",
        "setting": "outside_hospital",
        "category": "inspection",
        "ideal_sec": 300,
        "tolerance_pct": 25,
        "source": "Hospital Financial Regulations",
        "owner": "Revenue Cycle Management",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Issuing digital receipt and confirming electronic receipt via POS / InstaPay.",
        "keywords": ["collection", "payment"],
    },

    # ---------------- 5. Billing, Documentation & Closure (In Hospital) ----------------
    {
        "code": "BIL-01",
        "group": "Billing & Closure",
        "name": "Submit Charges Paper to Medical Secretary",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Medical Secretary Office",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Paper handoff; target for Lean direct bedside EHR posting.",
        "keywords": ["submit charges", "charges paper"],
    },
    {
        "code": "BIL-02",
        "group": "Billing & Closure",
        "name": "Share Screen to WhatsApp Group & Reception Charge",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Reception & Cashier Management",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Redundant manual communication; target for HIS integration.",
        "keywords": ["whatsoever group", "whatsapp", "sent the screen"],
    },
    {
        "code": "BIL-03",
        "group": "Billing & Closure",
        "name": "Reception Charges the Procedure",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 240,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Hospital Reception",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "HIS charge entry by reception clerk.",
        "keywords": ["reception charges"],
    },
    {
        "code": "BIL-04",
        "group": "Billing & Closure",
        "name": "Medical Secretary Charges Consumables",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 240,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Medical Secretary Team",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Consumables deduction in pharmacy ledger.",
        "keywords": ["medical sec charges", "charges the consumables"],
    },
    {
        "code": "BIL-05",
        "group": "Billing & Closure",
        "name": "Finalize Bill & Send to Patient",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 300,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Revenue Cycle & Billing Office",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Invoice reconciliation and SMS/WhatsApp link dispatch.",
        "keywords": ["finalize the bill", "final bill"],
    },
    {
        "code": "BIL-06",
        "group": "Billing & Closure",
        "name": "Document Visit in HC Data Collection Sheet",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 180,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Quality & Medical Records (MRD)",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Clinical audit register entry.",
        "keywords": ["data collection sheet", "document the visit", "data collection"],
    },
    {
        "code": "BIL-07",
        "group": "Billing & Closure",
        "name": "Send to Compensation Team",
        "setting": "in_hospital",
        "category": "inspection",
        "ideal_sec": 120,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Human Resources & Payroll",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Staff mileage and visit incentive transmission.",
        "keywords": ["compensation team", "compensation"],
    },
    {
        "code": "BIL-08",
        "group": "Billing & Closure",
        "name": "Revision & Dispensing of Bonus",
        "setting": "in_hospital",
        "category": "delay",
        "ideal_sec": 240,
        "tolerance_pct": 20,
        "source": DEFAULT_BENCHMARK_SOURCE,
        "owner": "Finance Directorate",
        "review_date": DEFAULT_REVIEW_DATE,
        "clinical_note": "Payroll approval of per-visit incentives.",
        "keywords": ["bonus", "revision"],
    },
]
# fmt: on

CATALOG_BY_CODE: dict[str, dict[str, Any]] = {p["code"]: p for p in PROCEDURE_CATALOG}

# JCI Safety-Critical steps that must NEVER be compressed below standard benchmark durations
SAFETY_CRITICAL_CODES: set[str] = {
    "INT-04",  # Medical Triaging (Red-flag detection)
    "INT-05",  # Emergency Referral to ER Department
    "SUP-11",  # Prepare Home Visit Box / Medical Kit (Expiry & cold-chain check)
    "CLN-01",  # Doctor Home Examination
    "CLN-02",  # Comprehensive Nursing Assessment & Vitals
    "CLN-03",  # Simple Surgical Wound Dressing (Sterile ANTT)
    "CLN-04",  # Complex Wound & Diabetic Foot Care
    "CLN-05",  # IV Cannulation & Infusion Therapy
    "CLN-06",  # IM / SC High-Alert Medication Injection
    "CLN-09",  # Venipuncture Blood Draw & IPSG.1 2-Identifier Check
    "CLN-14",  # Home Physiotherapy & Rehabilitation Session
}

for _code, _item in CATALOG_BY_CODE.items():
    _is_sc = _code in SAFETY_CRITICAL_CODES or _item.get("group") == "Clinical Procedures at Home" and _item.get("category") == "operation"
    _item["safety_critical"] = bool(_is_sc)
    _item["do_not_compress"] = bool(_is_sc)


def is_safety_critical_step(name: Any = "", code: str = "", category: str = "", setting: str = "") -> bool:
    """Determines whether a step is a JCI safety-critical step that must not be time-compressed."""
    if isinstance(name, dict):
        step_dict = name
        if step_dict.get("safety_critical") is True:
            return True
        code = str(step_dict.get("procedure_code") or code or "")
        category = str(step_dict.get("category") or category or "")
        setting = str(step_dict.get("setting") or setting or "")
        name = str(step_dict.get("name") or "")
    if code and code in SAFETY_CRITICAL_CODES:
        return True
    low = str(name or "").lower()
    if any(
        kw in low
        for kw in (
            "ipsg",
            "2 patient identifier",
            "two identifier",
            "sbar",
            "red-flag",
            "triaging",
            "sterile",
            "wound dressing",
            "venipuncture",
            "clinical examination",
            "stabilization",
            "home visit box",
            "physiotherapy",
        )
    ):
        return True
    if setting == "outside_hospital" and category == "operation":
        return True
    return False

CLINICAL_PROCEDURES_AFTER_DEPARTURE: list[dict[str, Any]] = [
    p for p in PROCEDURE_CATALOG
    if p["group"] == "Clinical Procedures at Home" and p["category"] == "operation"
]

DEFAULT_IDEAL_TRANSIT_SPEED_MPS = 11.1  # ≈ 40 km/h off-peak


def match_clinical_procedure_code(name: str) -> str:
    """Matches a clinical step done after departure to the best clinical procedure code."""
    low = f" {(name or '').lower()} "
    best_code = "CLN-01"
    best_score = 0.0
    for proc in CLINICAL_PROCEDURES_AFTER_DEPARTURE:
        for kw in proc.get("keywords", []):
            if kw in low:
                score = 10.0 + len(kw)
                if score > best_score:
                    best_score = score
                    best_code = proc["code"]
    return best_code


def match_procedure_code(name: str, category: str = "", setting: str = "") -> str:
    """Auto-matches a free-text Process Chart step to the best listed catalog procedure code."""
    low = f" {(name or '').lower()} "
    low = re.sub(r"\s+", " ", low)
    best_code = ""
    best_score = 0.0
    for proc in PROCEDURE_CATALOG:
        score = 0.0
        for kw in proc.get("keywords", []):
            if kw in low:
                score = max(score, 10.0 + len(kw))
        if score <= 0:
            continue
        if category and proc.get("category") == category:
            score += 3.0
        if setting and proc.get("setting") == setting:
            score += 2.0
        if score > best_score:
            best_score = score
            best_code = proc["code"]
    return best_code


def evaluate_ideal_time(actual_sec: float, ideal_sec: float, tolerance_pct: float) -> dict[str, Any]:
    """Compares actual vs ideal time and returns status, variance, and safety-aware assessment.

    Note: Faster is NOT automatically better for clinical exams, medication checks, and aseptic procedures!
    """
    actual = max(0.0, float(actual_sec))
    ideal = max(0.0, float(ideal_sec))
    tol = max(0.0, float(tolerance_pct))
    variance = actual - ideal
    variance_pct = (variance / ideal * 100.0) if ideal > 0 else 0.0
    upper = ideal * (1.0 + tol / 100.0)
    lower = ideal * (1.0 - tol / 100.0)

    if ideal <= 0:
        status, label = "no_standard", "No Ideal Standard"
        safety_status = "untracked"
        safety_note = "Activity has no benchmark standard; evaluate against clinical workflow."
    elif actual > upper:
        status, label = "over_ideal", "Over Ideal Time (Bottleneck / Delay)"
        safety_status = "delayed"
        safety_note = f"Actual time ({round(actual/60,1)} min) exceeds ideal standard by {round(variance/60,1)} min. Target for workflow streamlining."
    elif actual < lower:
        status, label = "under_ideal", "Below Ideal (Quality Review Required)"
        safety_status = "caution"
        safety_note = (
            f"Completed in {round(actual/60,1)} min (ideal is {round(ideal/60,1)} min). "
            "WARNING: Faster is not better if clinical history, sterile technique, or communication was truncated."
        )
    else:
        status, label = "on_ideal", "Within Ideal Standard (Target Range)"
        safety_status = "safe"
        safety_note = "Within approved clinical benchmark tolerance band."

    efficiency = (ideal / actual * 100.0) if actual > 0 and ideal > 0 else 0.0
    return {
        "status": status,
        "status_label": label,
        "safety_status": safety_status,
        "safety_note": safety_note,
        "variance_sec": round(variance, 1),
        "variance_pct": round(variance_pct, 1),
        "tolerance_band_sec": [round(lower, 1), round(upper, 1)],
        "efficiency_pct": round(efficiency, 1),
    }


def catalog_for_client() -> dict[str, Any]:
    """Returns the procedure catalog for the web UI with governance and clinical review metadata."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for p in PROCEDURE_CATALOG:
        groups.setdefault(p["group"], []).append(
            {
                "code": p["code"],
                "name": p["name"],
                "setting": p["setting"],
                "category": p["category"],
                "ideal_sec": p["ideal_sec"],
                "tolerance_pct": p["tolerance_pct"],
                "source": p.get("source", DEFAULT_BENCHMARK_SOURCE),
                "owner": p.get("owner", DEFAULT_CLINICAL_OWNER),
                "review_date": p.get("review_date", DEFAULT_REVIEW_DATE),
                "clinical_note": p.get("clinical_note", DEFAULT_SAFETY_NOTE),
            }
        )
    return {
        "hospital": "Saudi German Hospital – Alex West, Alexandria",
        "benchmark_governance": {
            "source": DEFAULT_BENCHMARK_SOURCE,
            "owner": DEFAULT_CLINICAL_OWNER,
            "review_date": DEFAULT_REVIEW_DATE,
            "safety_policy": DEFAULT_SAFETY_NOTE,
        },
        "ideal_transit_speed_mps": DEFAULT_IDEAL_TRANSIT_SPEED_MPS,
        "clinical_procedures_after_departure": [
            {
                "code": p["code"],
                "name": p["name"],
                "category": p["category"],
                "ideal_sec": p["ideal_sec"],
                "ideal_min": round(p["ideal_sec"] / 60.0, 1),
                "tolerance_pct": p["tolerance_pct"],
                "description": p.get("description", p["name"]),
                "source": p.get("source", DEFAULT_BENCHMARK_SOURCE),
                "owner": p.get("owner", DEFAULT_CLINICAL_OWNER),
                "review_date": p.get("review_date", DEFAULT_REVIEW_DATE),
                "clinical_note": p.get("clinical_note", DEFAULT_SAFETY_NOTE),
            }
            for p in CLINICAL_PROCEDURES_AFTER_DEPARTURE
        ],
        "by_code": {
            code: {
                **item,
                "source": item.get("source", DEFAULT_BENCHMARK_SOURCE),
                "owner": item.get("owner", DEFAULT_CLINICAL_OWNER),
                "review_date": item.get("review_date", DEFAULT_REVIEW_DATE),
                "clinical_note": item.get("clinical_note", DEFAULT_SAFETY_NOTE),
            }
            for code, item in CATALOG_BY_CODE.items()
        },
        "groups": [{"group": g, "procedures": items} for g, items in groups.items()],
        "procedures": [
            {
                "code": p["code"],
                "group": p["group"],
                "name": p["name"],
                "setting": p["setting"],
                "category": p["category"],
                "ideal_sec": p["ideal_sec"],
                "tolerance_pct": p["tolerance_pct"],
                "source": p.get("source", DEFAULT_BENCHMARK_SOURCE),
                "owner": p.get("owner", DEFAULT_CLINICAL_OWNER),
                "review_date": p.get("review_date", DEFAULT_REVIEW_DATE),
                "clinical_note": p.get("clinical_note", DEFAULT_SAFETY_NOTE),
            }
            for p in PROCEDURE_CATALOG
        ],
    }
