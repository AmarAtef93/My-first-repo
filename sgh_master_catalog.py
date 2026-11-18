"""SGH Alexandria — Official 2026 Home Care Price List & Sep-2026 Master Staff Catalog.

Authoritative sources:
1. C:\\Users\\Pc\\Downloads\\Home Care  2026 Price list.pdf
   - Provides official Service Code (EGHOC-xxxx), English Name, Cash 26 EGP tariff, and International 26 tariff.
2. C:\\Users\\Pc\\Downloads\\Master File Sep-2026 - Dashboard.xlsx
   - Provides official SGH Alexandria Staff ID, Full English Name, Position, Section, and Department.
"""

from __future__ import annotations

import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from typing import Any

MASTER_STAFF_XLSX_PATH = r"C:\Users\Pc\Downloads\Master File Sep-2026 - Dashboard.xlsx"
PRICE_LIST_PDF_PATH = r"C:\Users\Pc\Downloads\Home Care  2026 Price list.pdf"


def _resource_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


try:
    from app_paths import STAFF_MASTER_PATH
    BUNDLED_STAFF_MASTER_JSON = STAFF_MASTER_PATH
except ImportError:
    BUNDLED_STAFF_MASTER_JSON = os.path.join(_resource_dir(), "sgh_staff_master.json")


# Complete 105-item SGH Alexandria Home Care 2026 Price List (extracted from Home Care 2026 Price list.pdf)
# Tuple format: (code, english_name, cash_26, international_26, service_type)
_RAW_2026_PRICE_LIST: list[tuple[str, str, int, int, str]] = [
    # Page 1
    ("EGHOC-0164", "ONLINE MEDICAL CONSULTATION BY CONSULTANT", 3025, 4540, "doctor"),
    ("EGHOC-0165", "ONLINE MEDICAL CONSULTATION BY SPECIALIST", 2420, 3630, "doctor"),
    ("EGHOC-0166", "ONLINE PSYCHIATRY CONSULTATION BY CONSULTANT", 3630, 5445, "doctor"),
    ("EGHOC-0160", "HOME CARE RENT BED + AIR MATTRESS / PER DAY", 3630, 5445, "nursing"),
    ("EGHOC-0001", "HOME CARE ECG", 1450, 2175, "lab"),
    ("EGHOC-0002", "HOME CARE ECHOCARDIOGRAPHY", 5080, 7620, "lab"),
    ("EGHOC-0022", "HOME CARE JAUNDICE METER", 655, 985, "lab"),
    ("EGHOC-0045", "HOME CARE ABG", 2180, 3270, "lab"),
    ("EGHOC-0115", "HOME CARE ULTRASOUND SCAN W/O PHOTO", 2180, 3270, "radiology"),
    ("EGHOC-0134", "CHEST U/S", 4355, 6535, "radiology"),
    ("EGHOC-0133", "HOME CARE ABDOMEN & PELVIS COMBINED U/S", 4355, 6535, "radiology"),
    ("EGHOC-0148", "HOME CARE BILATERAL BREAST U/S", 5810, 8715, "radiology"),
    ("EGHOC-0136", "HOME CARE CAROTID DOPPLER", 5080, 7620, "radiology"),
    ("EGHOC-0140", "HOME CARE DOPPLER ARTERIAL LATERAL (LOWER / UPPER) LIMB", 6535, 9805, "radiology"),
    ("EGHOC-0139", "HOME CARE DOPPLER ARTERIAL UNILATERAL (LOWER OR UPPER) LIMB", 5080, 7620, "radiology"),
    ("EGHOC-0142", "HOME CARE DOPPLER VENOUS & ARTERIAL LATERAL (LOWER / UPPER) LIMB", 7985, 11980, "radiology"),
    ("EGHOC-0141", "HOME CARE DOPPLER VENOUS & ARTERIAL UNILATERAL (LOWER OR UPPER) LIMB", 6535, 9805, "radiology"),
    ("EGHOC-0138", "HOME CARE DOPPLER VENOUS LATERAL (LOWER / UPPER) LIMB", 6535, 9805, "radiology"),
    ("EGHOC-0137", "HOME CARE DOPPLER VENOUS UNILATERAL (LOWER OR UPPER) LIMB", 5080, 7620, "radiology"),
    ("EGHOC-0149", "HOME CARE MUSKELOSKELETAL ULTRASOUND ONE SIDE", 5810, 8715, "radiology"),
    ("EGHOC-0151", "HOME CARE PIG TAIL INSERTION FOR THORACOCENTESIS OF CHEST", 14520, 21780, "doctor"),
    ("EGHOC-0145", "HOME CARE PREGNANCY U/S", 4355, 6535, "radiology"),
    ("EGHOC-0144", "HOME CARE TESTICLE U/S", 5080, 7620, "radiology"),
    ("EGHOC-0135", "HOME CARE THYROID GLAND U/S", 4355, 6535, "radiology"),
    ("EGHOC-0146", "HOME CARE ULTRASOUND & DOPPLER FOR PREGNANCY", 5810, 8715, "radiology"),
    ("EGHOC-0150", "HOME CARE ULTRASOUND GUIDING ASPIRATION DERANGE / BIOPSY", 7985, 11980, "radiology"),
    ("EGHOC-0143", "HOME CARE ULTRASOUND SUPERFICIAL ORGANS", 4355, 6535, "radiology"),
    ("EGHOC-0147", "HOME CARE UNILATERAL BREAST U/S", 4355, 6535, "radiology"),
    ("EGHOC-0152", "HOME CARE DOPPLER ARTERIES BOTH LIMBS", 6535, 9805, "radiology"),
    ("EGHOC-0153", "HOME CARE DOPPLER VEINS ONE LIMB", 5080, 7620, "radiology"),
    ("EGHOC-0154", "HOME CARE PORTAL XRAY EXTRA VIEW", 870, 1305, "radiology"),
    ("EGHOC-0155", "HOME CARE PORTAL XRAY ONE VIEW", 3630, 5445, "radiology"),
    ("EGHOC-0003", "HOME CARE HOLTER MONITOR 24 HOURS", 5080, 7620, "lab"),
    ("EGHOC-0004", "HOME CARE HOLTER MONITOR 48 HOURS", 5810, 8715, "lab"),
    ("EGHOC-0163", "HOME CARE TEETH EXTRACTION", 10890, 16335, "doctor"),
    ("EGHOC-0162", "HOME CARE BROKEN DENTURE REPAIR", 14520, 21780, "doctor"),
    ("EGHOC-0005", "HOME CARE EAR WASH BOTH SIDES", 2180, 3270, "doctor"),
    ("EGHOC-0006", "HOME CARE EAR WASH ONE SIDE", 1450, 2175, "doctor"),
    ("EGHOC-0007", "HOME CARE FULL AUDIO LOGIC EVALUATION", 3630, 5445, "lab"),
    ("EGHOC-0008", "HOME CARE COLOSTOMY CARE", 1450, 2175, "nursing"),
    ("EGHOC-0012", "HOME CARE LARGE CUT WOUND SUTURING", 2470, 3705, "doctor"),
    ("EGHOC-0013", "HOME CARE NAIL EXTRACTION", 2180, 3270, "doctor"),
    ("EGHOC-0011", "HOME CARE SMALL CUT WOUND SUTURING", 1745, 2620, "doctor"),
    ("EGHOC-0009", "HOME CARE STITCH REMOVAL", 1450, 2175, "nursing"),
    ("EGHOC-0010", "HOME CARE SUPERFICIAL ABSCESS DRAINAGE", 4355, 6535, "doctor"),
    ("EGHOC-0027", "HOME CARE BI-PAP 5 L RENTING - 15 DAYS WITHOUT MASK", 10890, 16335, "nursing"),
    ("EGHOC-0028", "HOME CARE CANNULA INSERTION / I.V INJECTION BY CANNULATION TEAM MEMBER", 725, 1090, "nursing"),
    ("EGHOC-0014", "HOME CARE CONSULTANT CONSULTATION FOR EVERY KM AFTER 30 KM", 1090, 1635, "doctor"),
    ("EGHOC-0015", "HOME CARE CONSULTANT CONSULTATION OVER 10 KM UP TO 20 KM", 6535, 9805, "doctor"),
    ("EGHOC-0016", "HOME CARE CONSULTANT CONSULTATION OVER 20 KM UP TO 30 KM", 7260, 10890, "doctor"),
    ("EGHOC-0017", "HOME CARE CONSULTANT CONSULTATION UP TO 10 KM", 5810, 8715, "doctor"),
    ("EGHOC-0026", "HOME CARE CONSULTANT MEDICAL SUPERVISION", 1450, 2175, "doctor"),
    ("EGHOC-0031", "HOME CARE MONITOR RENTING 15 DAY", 9440, 14160, "nursing"),
    ("EGHOC-0032", "HOME CARE MONITOR RENTING PER DAY", 1450, 2175, "nursing"),
    ("EGHOC-0033", "HOME CARE NEBULIZER RENTING 15 DAY", 4135, 6205, "nursing"),
    ("EGHOC-0034", "HOME CARE NEBULIZER RENTING PER DAY", 290, 435, "nursing"),
    ("EGHOC-0029", "HOME CARE NEBULIZER SET / SESSION", 1450, 2175, "nursing"),
    ("EGHOC-0044", "HOME CARE ONE WEEK RENTAL OF VAC", 10165, 15250, "nursing"),
    ("EGHOC-0035", "HOME CARE OXYGEN CONCENTRATOR 10 L RENTING - 1 MONTH", 17425, 26140, "nursing"),
    ("EGHOC-0036", "HOME CARE OXYGEN CONCENTRATOR 10 L RENTING - 15 DAYS", 10165, 15250, "nursing"),
    ("EGHOC-0037", "HOME CARE OXYGEN CONCENTRATOR 10 L RENTING PER DAY", 1220, 1830, "nursing"),
    ("EGHOC-0038", "HOME CARE OXYGEN CONCENTRATOR 5 L RENTING - 15 DAYS", 5810, 8715, "nursing"),
    ("EGHOC-0039", "HOME CARE OXYGEN CONCENTRATOR 5 L RENTING PER DAY", 655, 985, "nursing"),
    ("EGHOC-0018", "HOME CARE SPECIALIST CONSULTATION FOR EVERY KM AFTER 30 KM", 725, 1090, "doctor"),
    ("EGHOC-0019", "HOME CARE SPECIALIST CONSULTATION OVER 10 KM UP TO 20 KM", 3630, 5445, "doctor"),
    ("EGHOC-0020", "HOME CARE SPECIALIST CONSULTATION OVER 20 KM UP TO 30 KM", 4355, 6535, "doctor"),
    ("EGHOC-0021", "HOME CARE SPECIALIST CONSULTATION UP TO 10 KM", 2905, 4360, "doctor"),
    ("EGHOC-0040", "HOME CARE SUCTION UNIT RENTING PER 15 DAY", 8820, 13230, "nursing"),
    ("EGHOC-0041", "HOME CARE SUCTION UNIT RENTING PER DAY", 655, 985, "nursing"),
    ("EGHOC-0042", "HOME CARE SYRING PUPM RENTING 15 DAY", 8820, 13230, "nursing"),
    ("EGHOC-0043", "HOME CARE SYRING PUPM RENTING PER DAY", 655, 985, "nursing"),
    ("EGHOC-0030", "HOME CARE TRACHEOSTOMY TUBE CHANGE", 7260, 10890, "nursing"),
    ("EGHOC-0161", "HOME CARE RENT AIR MATTRESS / PER DAY", 1450, 2175, "nursing"),
    ("EGHOC-0047", "HOME CARE COVID SWAP", 2180, 3270, "lab"),
    ("EGHOC-0046", "HOME CARE LAB SAMPLING FOR NEAR AREAS UP TO 5 KM", 180, 270, "lab"),
    ("EGHOC-0048", "HOME CARE E.E.G", 6535, 9805, "lab"),
    ("EGHOC-0097", "HOME CARE BLOOD PRESSURE MEASURING", 145, 220, "nursing"),
    ("EGHOC-0098", "HOME CARE BLOOD SUGAR RANDOM", 220, 330, "lab"),
    ("EGHOC-0099", "HOME CARE CANNULA INSERTION", 505, 760, "nursing"),
    ("EGHOC-0100", "HOME CARE CLEANSING ENEMA", 870, 1305, "nursing"),
    ("EGHOC-0095", "HOME CARE DRESSING - LARGE (ABOVE 7 CM)", 1885, 2830, "nursing"),
    ("EGHOC-0101", "HOME CARE DRESSING - MEDIUM (3 CM TO 7 CM)", 1450, 2175, "nursing"),
    ("EGHOC-0096", "HOME CARE DRESSING - SMALL (MAX 3 CM)", 870, 1305, "nursing"),
    ("EGHOC-0112", "HOME CARE DRESSING FOR FIRST/SECOND DEGREE BEDSORES", 725, 1090, "nursing"),
    ("EGHOC-0113", "HOME CARE DRESSING FOR THIRD/FORTH DEGREE BEDSORES", 1160, 1740, "nursing"),
    ("EGHOC-0102", "HOME CARE FOLEY CATHETER/ RADIVAC REMOVAL BY NURSE", 725, 1090, "nursing"),
    ("EGHOC-0049", "HOME CARE ICU NURSING SHIFT 24 HOURS", 5810, 8715, "emergency"),
    ("EGHOC-0050", "HOME CARE ICU NURSING SHIFT 24 HOURS (Foreign nursing)", 25265, 37900, "emergency"),
    ("EGHOC-0106", "HOME CARE INJECTION (IM\\IV\\S.C)", 220, 330, "nursing"),
    ("EGHOC-0103", "HOME CARE IV SOLUTION/BOTTLE", 505, 760, "nursing"),
    ("EGHOC-0107", "HOME CARE NASOGASTRIC INSERTION", 1450, 2175, "nursing"),
    ("EGHOC-0051", "HOME CARE NURSE AID 12 HOURS", 1450, 2175, "nursing"),
    ("EGHOC-0052", "HOME CARE NURSE AID 12 HOURS FOR 1 WEEK", 7845, 11770, "nursing"),
    ("EGHOC-0053", "HOME CARE NURSE AID 12 HOURS FOR FOUR WEEKS", 29765, 44650, "nursing"),
    ("EGHOC-0054", "HOME CARE NURSE AID 12 HOURS FOR TWO WEEKS", 15245, 22870, "nursing"),
    ("EGHOC-0055", "HOME CARE NURSE AID 24 HOURS", 2035, 3055, "nursing"),
    ("EGHOC-0056", "HOME CARE NURSE AID 24 HOURS FOR 1 WEEK", 13795, 20695, "nursing"),
    ("EGHOC-0057", "HOME CARE NURSE AID 24 HOURS FOR FOUR WEEKS", 51840, 77760, "nursing"),
    ("EGHOC-0058", "HOME CARE NURSE AID 24 HOURS FOR TWO WEEKS", 26720, 40080, "nursing"),
    ("EGHOC-0059", "HOME CARE NURSE AID 8 HOURS", 1020, 1530, "nursing"),
    # Page 2
    ("EGHOC-0060", "HOME CARE NURSE AID 8 HOURS FOR 1 WEEK", 6390, 9585, "nursing"),
    ("EGHOC-0061", "HOME CARE NURSE AID 8 HOURS FOR 2 WEEKS", 12340, 18510, "nursing"),
    ("EGHOC-0062", "HOME CARE NURSE AID 8 HOURS FOR FOUR WEEKS", 23960, 35940, "nursing"),
    ("EGHOC-0063", "HOME CARE NURSE CARE FOR EVERY EXTRA HOUR (AFTER 1ST 2 HRS) AS EXTRA FEES", 145, 220, "nursing"),
    ("EGHOC-0064", "HOME CARE NURSE CARE FOR EVERY EXTRA HOUR (AFTER 1ST 2 HRS) AS EXTRA FEES (Foreign nursing)", 585, 880, "nursing"),
    ("EGHOC-0065", "HOME CARE NURSE FOR 12 HRS. FOR 1 WEEKS", 15680, 23520, "nursing"),
    ("EGHOC-0066", "HOME CARE NURSE FOR 12 HRS. FOR 1 WEEKS (Foreign nursing)", 79860, 119790, "nursing"),
    ("EGHOC-0067", "HOME CARE NURSE FOR 12 HRS. FOR 2 WEEKS", 31510, 47265, "nursing"),
    ("EGHOC-0068", "HOME CARE NURSE FOR 12 HRS. FOR 2 WEEKS (Foreign nursing)", 155365, 233050, "nursing"),
    ("EGHOC-0069", "HOME CARE NURSE FOR 12 HRS. FOR 4 WEEKS", 63020, 94530, "nursing"),
    ("EGHOC-0070", "HOME CARE NURSE FOR 12 HRS. FOR 4 WEEKS (Foreign nursing)", 304920, 457380, "nursing"),
    ("EGHOC-0071", "HOME CARE NURSE FOR 24 HRS. FOR 1 WEEKS", 28605, 42910, "nursing"),
    ("EGHOC-0072", "HOME CARE NURSE FOR 24 HRS. FOR 1 WEEKS (Foreign nursing)", 155365, 233050, "nursing"),
    ("EGHOC-0073", "HOME CARE NURSE FOR 24 HRS. FOR 2 WEEKS", 57210, 85815, "nursing"),
    ("EGHOC-0074", "HOME CARE NURSE FOR 24 HRS. FOR 2 WEEKS (Foreign nursing)", 304920, 457380, "nursing"),
    ("EGHOC-0075", "HOME CARE NURSE FOR 24 HRS. FOR 4 WEEKS", 114415, 171625, "nursing"),
    ("EGHOC-0076", "HOME CARE NURSE FOR 24 HRS. FOR 4 WEEKS (Foreign nursing)", 580800, 871200, "nursing"),
    ("EGHOC-0077", "HOME CARE NURSE FOR 8 HRS. FOR 1 WEEKS", 13795, 20695, "nursing"),
    ("EGHOC-0079", "HOME CARE NURSE FOR 8 HRS. FOR 2 WEEKS", 27590, 41385, "nursing"),
    ("EGHOC-0081", "HOME CARE NURSE FOR 8 HRS. FOR 4 WEEKS", 55175, 82765, "nursing"),
    ("EGHOC-0083", "HOME CARE NURSING SHIFT 24 HOURS", 4215, 6325, "nursing"),
    ("EGHOC-0084", "HOME CARE NURSING SHIFT 24 HOURS (Foreign nursing)", 6315, 9475, "nursing"),
    ("EGHOC-0085", "HOME CARE NURSING SHIFT 8 HOURS", 2035, 3055, "nursing"),
    ("EGHOC-0087", "HOME CARE PREMIUM GENERAL NURSING SHIFT 24 HOURS", 4215, 6325, "nursing"),
    ("EGHOC-0088", "HOME CARE PREMIUM GENERAL NURSING SHIFT 24 HOURS (Foreign nursing)", 6315, 9475, "nursing"),
    ("EGHOC-0108", "HOME CARE PRIVATE NURSING AID CARE 12 H IN Hospital", 1700, 2550, "nursing"),
    ("EGHOC-0109", "HOME CARE PRIVATE NURSING CARE 12 H IN Hospital", 3400, 5100, "nursing"),
    ("EGHOC-0110", "HOME CARE SENSITIVITY TEST (NOT INCLUDED EXTRA PROCEDURES TAKEN INCASE OF ACTUAL SENSITIVITY)", 505, 760, "nursing"),
    ("EGHOC-0089", "HOME CARE SHORT NURSE CARE (2HRS)", 1090, 1635, "nursing"),
    ("EGHOC-0090", "HOME CARE SHORT NURSE CARE (2HRS)(Foreign nursing)", 1635, 2455, "nursing"),
    ("EGHOC-0091", "HOME CARE SPECIALITY NURSING SHIFT 24 HOURS", 4940, 7410, "nursing"),
    ("EGHOC-0092", "HOME CARE SPECIALITY NURSING SHIFT 24 HOURS(Foreign nursing)", 7405, 11110, "nursing"),
    ("EGHOC-0104", "HOME CARE URINARY CATHETER INSERTION/REMOVAL", 1450, 2175, "nursing"),
    ("EGHOC-0105", "HOME CARE VEIN VIEWER USAGE", 145, 220, "nursing"),
    ("EGHOC-0093", "HOME CARE NURSING SHIFT 12 HOURS", 2320, 3480, "nursing"),
    ("EGHOC-0094", "HOME CARE NURSING SHIFT 12 HOURS (Foreign nursing)", 3485, 5230, "nursing"),
    ("EGHOC-0156", "HOMECARE ICU NURSE 24 HOUR FOR 1-WEEK", 37750, 56625, "emergency"),
    ("EGHOC-0157", "HOMECARE ICU NURSE 24 HOUR FOR 2 WEEKS", 74780, 112170, "emergency"),
    ("EGHOC-0158", "HOMECARE ICU NURSE 24 HOUR FOR 4 WEEKS", 148105, 222160, "emergency"),
    ("EGHOC-0111", "HOME CARE SUPRAPUBIC URINARY CATHETERIZATION EXCHANGE", 3920, 5880, "nursing"),
    ("EGHOC-0114", "HOME CARE WEEKLY NUTRATION FOLLOW UP", 1450, 2175, "doctor"),
    ("EGHOC-0116", "HOME CARE CTG", 2540, 3810, "lab"),
    ("EGHOC-0117", "HOME CARE CAST", 5080, 7620, "doctor"),
    ("EGHOC-0118", "HOME CARE CAST REMOVAL", 2180, 3270, "doctor"),
    ("EGHOC-0119", "HOME CARE INTRA-ARTICULAR INJECTION", 5325, 7990, "doctor"),
    ("EGHOC-0120", "HOME CARE KNEE ASPIRATION", 4840, 7260, "doctor"),
    ("EGHOC-0121", "HOME CARE SPLINT", 3630, 5445, "doctor"),
    ("EGHOC-0122", "HOME CARE SPLINT REMOVAL", 1160, 1740, "doctor"),
    ("EGHOC-0159", "CLINICAL PHARMACY WEEKLY FOLLOW-UP", 1450, 2175, "doctor"),
    ("EGHOC-0023", "HOME CARE CONSULTANT FOLLOW UP", 4355, 6535, "doctor"),
    ("EGHOC-0024", "HOME CARE SPECIALIST FOLLOW UP", 2905, 4360, "doctor"),
    ("EGHOC-0025", "HOME CARE SPECIALIST SUPERVISION", 1090, 1635, "doctor"),
    ("EGHOC-0123", "HOME CARE PHYSIOTHERAPY ONE SESSION (Double Session)", 1745, 2620, "physio"),
    ("EGHOC-0127", "HOME CARE PHYSIOTHERAPY ONE SESSION", 2035, 3055, "physio"),
    ("EGHOC-0132", "HOME CARE PHYSIOTHERAPY ONE SESSION (CHEST) ADVANCED", 2180, 3270, "physio"),
    ("EGHOC-0131", "HOME CARE PHYSIOTHERAPY ONE SESSION (CHEST) BASIC", 1745, 2620, "physio"),
    ("EGHOC-0124", "HOME CARE PHYSIOTHERAPY SIX SESSIONS (Double Session)", 9935, 14905, "physio"),
    ("EGHOC-0129", "HOME CARE PHYSIOTHERAPY SIX SESSIONS", 11475, 17215, "physio"),
    ("EGHOC-0125", "HOME CARE PHYSIOTHERAPY THREE SESSIONS (Double Session)", 5080, 7620, "physio"),
    ("EGHOC-0128", "HOME CARE PHYSIOTHERAPY THREE SESSIONS", 5905, 8860, "physio"),
    ("EGHOC-0126", "HOME CARE PHYSIOTHERAPY TWELVE SESSIONS (Double Session)", 19240, 28860, "physio"),
    ("EGHOC-0130", "HOME CARE PHYSIOTHERAPY TWELVE SESSIONS", 22505, 33760, "physio"),
]

SMART_PROCEDURE_OVERLAY = {
    # ---------------- 1. Physiotherapy Packages & Sessions ----------------
    "EGHOC-0126": ("Home Care Physiotherapy Double (12-Session Package • 12 Visits Included)", 12, True, "12-Session Package", "physio"),
    "EGHOC-0130": ("Home Care Physiotherapy (12-Session Package • 12 Visits Included)", 12, True, "12-Session Package", "physio"),
    "EGHOC-0124": ("Home Care Physiotherapy Double (6-Session Package • 6 Visits Included)", 6, True, "6-Session Package", "physio"),
    "EGHOC-0129": ("Home Care Physiotherapy (6-Session Package • 6 Visits Included)", 6, True, "6-Session Package", "physio"),
    "EGHOC-0125": ("Home Care Physiotherapy Double (3-Session Package • 3 Visits Included)", 3, True, "3-Session Package", "physio"),
    "EGHOC-0128": ("Home Care Physiotherapy (3-Session Package • 3 Visits Included)", 3, True, "3-Session Package", "physio"),
    "EGHOC-0123": ("Home Care Physiotherapy Double (Single Session • 1 Visit)", 1, False, "Single Visit", "physio"),
    "EGHOC-0127": ("Home Care Physiotherapy (Single Session • 1 Visit)", 1, False, "Single Visit", "physio"),
    "EGHOC-0131": ("Home Care Chest Physiotherapy - Basic (1 Visit)", 1, False, "Single Visit", "physio"),
    "EGHOC-0132": ("Home Care Chest Physiotherapy - Advanced (1 Visit)", 1, False, "Single Visit", "physio"),

    # ---------------- 2. Nursing Aid Multi-Week Packages (Shifts) ----------------
    "EGHOC-0053": ("Home Care Nurse Aid 12H (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0057": ("Home Care Nurse Aid 24H (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0062": ("Home Care Nurse Aid 8H (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0054": ("Home Care Nurse Aid 12H (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0058": ("Home Care Nurse Aid 24H (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0061": ("Home Care Nurse Aid 8H (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0052": ("Home Care Nurse Aid 12H (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),
    "EGHOC-0056": ("Home Care Nurse Aid 24H (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),
    "EGHOC-0060": ("Home Care Nurse Aid 8H (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),
    "EGHOC-0051": ("Home Care Nurse Aid 12H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0055": ("Home Care Nurse Aid 24H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0059": ("Home Care Nurse Aid 8H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0108": ("Home Care In-Hospital Private Nurse Aid (12 Hours)", 1, False, "Single Shift", "nursing"),

    # ---------------- 3. Registered Nurse (RN) Multi-Week Packages ----------------
    "EGHOC-0069": ("Home Care Registered Nurse 12H (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0070": ("Home Care Registered Nurse 12H Foreign (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0075": ("Home Care Registered Nurse 24H (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0076": ("Home Care Registered Nurse 24H Foreign (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0081": ("Home Care Registered Nurse 8H (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "nursing"),
    "EGHOC-0067": ("Home Care Registered Nurse 12H (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0068": ("Home Care Registered Nurse 12H Foreign (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0073": ("Home Care Registered Nurse 24H (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0074": ("Home Care Registered Nurse 24H Foreign (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0079": ("Home Care Registered Nurse 8H (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "nursing"),
    "EGHOC-0065": ("Home Care Registered Nurse 12H (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),
    "EGHOC-0066": ("Home Care Registered Nurse 12H Foreign (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),
    "EGHOC-0071": ("Home Care Registered Nurse 24H (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),
    "EGHOC-0072": ("Home Care Registered Nurse 24H Foreign (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),
    "EGHOC-0077": ("Home Care Registered Nurse 8H (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "nursing"),

    # ---------------- 4. Single RN Shifts & Special Nursing ----------------
    "EGHOC-0083": ("Home Care Registered Nurse 24H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0084": ("Home Care Registered Nurse 24H Shift Foreign (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0085": ("Home Care Registered Nurse 8H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0087": ("Home Care Premium General Nurse 24H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0088": ("Home Care Premium General Nurse 24H Shift Foreign (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0091": ("Home Care Specialty Nurse 24H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0092": ("Home Care Specialty Nurse 24H Shift Foreign (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0093": ("Home Care Registered Nurse 12H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0094": ("Home Care Registered Nurse 12H Shift Foreign (Single Shift • 1 Visit)", 1, False, "Single Shift", "nursing"),
    "EGHOC-0089": ("Home Care Short Nursing Visit (2 Hours)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0090": ("Home Care Short Nursing Visit - Foreign (2 Hours)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0063": ("Home Care Nurse Care Extra Hour (Beyond 2 Hours)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0064": ("Home Care Nurse Care Extra Hour - Foreign (Beyond 2 Hours)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0109": ("Home Care In-Hospital Private RN Nursing Care (12 Hours)", 1, False, "Single Shift", "nursing"),

    # ---------------- 5. ICU Nursing Packages & Shifts ----------------
    "EGHOC-0158": ("Home Care ICU Nurse 24H (4-Week Package • 28 Shifts Included)", 28, True, "4-Week Package (28 Shifts)", "emergency"),
    "EGHOC-0157": ("Home Care ICU Nurse 24H (2-Week Package • 14 Shifts Included)", 14, True, "2-Week Package (14 Shifts)", "emergency"),
    "EGHOC-0156": ("Home Care ICU Nurse 24H (1-Week Package • 7 Shifts Included)", 7, True, "1-Week Package (7 Shifts)", "emergency"),
    "EGHOC-0049": ("Home Care ICU Nursing 24H Shift (Single Shift • 1 Visit)", 1, False, "Single Shift", "emergency"),
    "EGHOC-0050": ("Home Care ICU Nursing 24H Shift Foreign (Single Shift • 1 Visit)", 1, False, "Single Shift", "emergency"),

    # ---------------- 6. Medical Equipment Rental Packages & Per Day ----------------
    "EGHOC-0035": ("Home Care Oxygen Concentrator 10L (1-Month Package • 30 Days Included)", 30, True, "Equipment Rental (1 Month)", "nursing"),
    "EGHOC-0027": ("Home Care Bi-PAP 5L Device (15-Day Rental Package • 15 Days Included)", 15, True, "Equipment Rental (15 Days)", "nursing"),
    "EGHOC-0031": ("Home Care Vital Signs Monitor (15-Day Rental Package • 15 Days Included)", 15, True, "Equipment Rental (15 Days)", "nursing"),
    "EGHOC-0033": ("Home Care Nebulizer Device (15-Day Rental Package • 15 Days Included)", 15, True, "Equipment Rental (15 Days)", "nursing"),
    "EGHOC-0036": ("Home Care Oxygen Concentrator 10L (15-Day Rental Package • 15 Days Included)", 15, True, "Equipment Rental (15 Days)", "nursing"),
    "EGHOC-0038": ("Home Care Oxygen Concentrator 5L (15-Day Rental Package • 15 Days Included)", 15, True, "Equipment Rental (15 Days)", "nursing"),
    "EGHOC-0040": ("Home Care Suction Unit (15-Day Rental Package • 15 Days Included)", 15, True, "Equipment Rental (15 Days)", "nursing"),
    "EGHOC-0042": ("Home Care Syringe Infusion Pump (15-Day Rental Package • 15 Days Included)", 15, True, "Equipment Rental (15 Days)", "nursing"),
    "EGHOC-0044": ("Home Care VAC Wound Therapy Unit (1-Week Package • 7 Days Included)", 7, True, "Equipment Rental (1 Week)", "nursing"),
    "EGHOC-0032": ("Home Care Vital Signs Monitor Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0034": ("Home Care Nebulizer Device Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0037": ("Home Care Oxygen Concentrator 10L Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0039": ("Home Care Oxygen Concentrator 5L Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0041": ("Home Care Suction Unit Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0043": ("Home Care Syringe Infusion Pump Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0160": ("Home Care Hospital Bed + Alternating Air Mattress Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0161": ("Home Care Alternating Air Mattress Rental (Per Day)", 1, False, "Equipment Rental (Per Day)", "nursing"),
    "EGHOC-0029": ("Home Care Nebulizer Kit & Session", 1, False, "Single Visit", "nursing"),

    # ---------------- 7. Clinical Nursing Procedures & Wound Care ----------------
    "EGHOC-0008": ("Home Care Colostomy Care & Appliance Replacement", 1, False, "Single Visit", "nursing"),
    "EGHOC-0009": ("Home Care Surgical Suture / Stitch Removal", 1, False, "Single Visit", "nursing"),
    "EGHOC-0028": ("Home Care IV Cannula Insertion & Injection (Cannulation Team)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0030": ("Home Care Tracheostomy Tube Replacement", 1, False, "Single Visit", "nursing"),
    "EGHOC-0095": ("Home Care Surgical Wound Dressing - Large (>7 cm)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0096": ("Home Care Surgical Wound Dressing - Small (up to 3 cm)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0097": ("Home Care Blood Pressure Monitoring", 1, False, "Single Visit", "nursing"),
    "EGHOC-0098": ("Home Care Random Blood Sugar (RBS)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0099": ("Home Care IV Cannula Insertion", 1, False, "Single Visit", "nursing"),
    "EGHOC-0100": ("Home Care Cleansing Enema Administration", 1, False, "Single Visit", "nursing"),
    "EGHOC-0101": ("Home Care Surgical Wound Dressing - Medium (3 to 7 cm)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0102": ("Home Care Foley Catheter / Redivac Drain Removal", 1, False, "Single Visit", "nursing"),
    "EGHOC-0103": ("Home Care IV Fluid Infusion Bottle", 1, False, "Single Visit", "nursing"),
    "EGHOC-0104": ("Home Care Urinary Catheter (Foley) Insertion / Removal", 1, False, "Single Visit", "nursing"),
    "EGHOC-0105": ("Home Care Vein Viewer / Transilluminator Assistance", 1, False, "Single Visit", "nursing"),
    "EGHOC-0106": ("Home Care Medication Injection (IM / IV / SC)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0107": ("Home Care Nasogastric (NG) Feeding Tube Insertion", 1, False, "Single Visit", "nursing"),
    "EGHOC-0110": ("Home Care Antibiotic Allergy Sensitivity Test", 1, False, "Single Visit", "nursing"),
    "EGHOC-0111": ("Home Care Suprapubic Urinary Catheter Exchange", 1, False, "Single Visit", "nursing"),
    "EGHOC-0112": ("Home Care Bedsore Dressing (Stage 1 & 2)", 1, False, "Single Visit", "nursing"),
    "EGHOC-0113": ("Home Care Bedsore Dressing (Stage 3 & 4)", 1, False, "Single Visit", "nursing"),

    # ---------------- 8. Doctor & Specialist Visits ----------------
    "EGHOC-0017": ("Home Care Consultant Home Visit (Within 10 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0015": ("Home Care Consultant Home Visit (10 to 20 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0016": ("Home Care Consultant Home Visit (20 to 30 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0014": ("Home Care Consultant Distance Surcharge (Per km after 30 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0021": ("Home Care Specialist Home Visit (Within 10 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0019": ("Home Care Specialist Home Visit (10 to 20 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0020": ("Home Care Specialist Home Visit (20 to 30 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0018": ("Home Care Specialist Distance Surcharge (Per km after 30 km)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0023": ("Home Care Consultant Follow-Up Visit", 1, False, "Single Visit", "doctor"),
    "EGHOC-0024": ("Home Care Specialist Follow-Up Visit", 1, False, "Single Visit", "doctor"),
    "EGHOC-0025": ("Home Care Specialist Medical Supervision", 1, False, "Single Visit", "doctor"),
    "EGHOC-0026": ("Home Care Consultant Medical Supervision", 1, False, "Single Visit", "doctor"),
    "EGHOC-0010": ("Home Care Superficial Abscess Incision & Drainage", 1, False, "Single Visit", "doctor"),
    "EGHOC-0011": ("Home Care Small Cut Wound Suturing", 1, False, "Single Visit", "doctor"),
    "EGHOC-0012": ("Home Care Large Cut Wound Suturing", 1, False, "Single Visit", "doctor"),
    "EGHOC-0013": ("Home Care Surgical Nail Extraction", 1, False, "Single Visit", "doctor"),
    "EGHOC-0005": ("Home Care Ear Lavage / Wash (Bilateral - Both Sides)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0006": ("Home Care Ear Lavage / Wash (Unilateral - One Side)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0117": ("Home Care Orthopedic Plaster Cast Application", 1, False, "Single Visit", "doctor"),
    "EGHOC-0118": ("Home Care Orthopedic Cast Removal", 1, False, "Single Visit", "doctor"),
    "EGHOC-0119": ("Home Care Intra-Articular Joint Injection", 1, False, "Single Visit", "doctor"),
    "EGHOC-0120": ("Home Care Knee Joint Aspiration (Arthrocentesis)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0121": ("Home Care Orthopedic Splint Application", 1, False, "Single Visit", "doctor"),
    "EGHOC-0122": ("Home Care Orthopedic Splint Removal", 1, False, "Single Visit", "doctor"),
    "EGHOC-0151": ("Home Care Chest Pigtail Catheter Insertion for Thoracentesis", 1, False, "Single Visit", "doctor"),
    "EGHOC-0162": ("Home Care Dental Broken Denture Repair", 1, False, "Single Visit", "doctor"),
    "EGHOC-0163": ("Home Care Dental Tooth Extraction", 1, False, "Single Visit", "doctor"),
    "EGHOC-0164": ("Online Teleconsultation (Consultant)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0165": ("Online Teleconsultation (Specialist)", 1, False, "Single Visit", "doctor"),
    "EGHOC-0166": ("Online Psychiatry Teleconsultation (Consultant)", 1, False, "Single Visit", "doctor"),

    # ---------------- 9. Diagnostics, Lab, Radiology & Ultrasound ----------------
    "EGHOC-0001": ("Home Care 12-Lead Electrocardiogram (ECG)", 1, False, "Single Visit", "lab"),
    "EGHOC-0002": ("Home Care Transthoracic Echocardiography (Echo)", 1, False, "Single Visit", "lab"),
    "EGHOC-0003": ("Home Care Holter Monitor (24 Hours)", 1, False, "Single Visit", "lab"),
    "EGHOC-0004": ("Home Care Holter Monitor (48 Hours)", 1, False, "Single Visit", "lab"),
    "EGHOC-0007": ("Home Care Comprehensive Audiological Evaluation", 1, False, "Single Visit", "lab"),
    "EGHOC-0022": ("Home Care Transcutaneous Jaundice Meter (Bilirubin)", 1, False, "Single Visit", "lab"),
    "EGHOC-0045": ("Home Care Arterial Blood Gases (ABG)", 1, False, "Single Visit", "lab"),
    "EGHOC-0046": ("Home Care Laboratory Sample Collection (Within 5 km)", 1, False, "Single Visit", "lab"),
    "EGHOC-0047": ("Home Care COVID-19 PCR/Antigen Swab", 1, False, "Single Visit", "lab"),
    "EGHOC-0048": ("Home Care Electroencephalogram (EEG)", 1, False, "Single Visit", "lab"),
    "EGHOC-0114": ("Home Care Weekly Clinical Nutrition Follow-Up", 1, False, "Single Visit", "doctor"),
    "EGHOC-0115": ("Home Care Obstetric Ultrasound (Bedside Scan)", 1, False, "Single Visit", "lab"),
    "EGHOC-0116": ("Home Care Cardiotocography (CTG)", 1, False, "Single Visit", "lab"),
    "EGHOC-0133": ("Home Care Abdomen & Pelvis Combined Ultrasound", 1, False, "Single Visit", "lab"),
    "EGHOC-0134": ("Home Care Chest Ultrasound (Thoracic)", 1, False, "Single Visit", "lab"),
    "EGHOC-0135": ("Home Care Thyroid Gland Ultrasound", 1, False, "Single Visit", "lab"),
    "EGHOC-0136": ("Home Care Carotid Arterial Doppler (Neck)", 1, False, "Single Visit", "lab"),
    "EGHOC-0137": ("Home Care Venous Doppler (Unilateral Limb)", 1, False, "Single Visit", "lab"),
    "EGHOC-0138": ("Home Care Venous Doppler (Bilateral Limbs)", 1, False, "Single Visit", "lab"),
    "EGHOC-0139": ("Home Care Arterial Doppler (Unilateral Limb)", 1, False, "Single Visit", "lab"),
    "EGHOC-0140": ("Home Care Arterial Doppler (Bilateral Limbs)", 1, False, "Single Visit", "lab"),
    "EGHOC-0141": ("Home Care Venous & Arterial Doppler (Unilateral Limb)", 1, False, "Single Visit", "lab"),
    "EGHOC-0142": ("Home Care Venous & Arterial Doppler (Bilateral Limbs)", 1, False, "Single Visit", "lab"),
    "EGHOC-0143": ("Home Care Superficial Organs / Soft Tissue Ultrasound", 1, False, "Single Visit", "lab"),
    "EGHOC-0144": ("Home Care Scrotal / Testicular Ultrasound", 1, False, "Single Visit", "lab"),
    "EGHOC-0145": ("Home Care Obstetric Ultrasound (Pregnancy)", 1, False, "Single Visit", "lab"),
    "EGHOC-0146": ("Home Care Obstetric Ultrasound & Doppler", 1, False, "Single Visit", "lab"),
    "EGHOC-0147": ("Home Care Unilateral Breast Ultrasound", 1, False, "Single Visit", "lab"),
    "EGHOC-0148": ("Home Care Bilateral Breast Ultrasound", 1, False, "Single Visit", "lab"),
    "EGHOC-0149": ("Home Care Musculoskeletal Ultrasound (One Side)", 1, False, "Single Visit", "lab"),
    "EGHOC-0150": ("Home Care Ultrasound-Guided Aspiration / Drainage / Biopsy", 1, False, "Single Visit", "lab"),
    "EGHOC-0152": ("Home Care Arterial Doppler (Bilateral Both Limbs)", 1, False, "Single Visit", "lab"),
    "EGHOC-0153": ("Home Care Venous Doppler (Single Limb)", 1, False, "Single Visit", "lab"),
    "EGHOC-0154": ("Home Care Portable Digital X-Ray (Extra Additional View)", 1, False, "Single Visit", "lab"),
    "EGHOC-0155": ("Home Care Portable Digital X-Ray (Single View)", 1, False, "Single Visit", "lab"),
    "EGHOC-0159": ("Home Care Clinical Pharmacy Weekly Follow-Up", 1, False, "Single Visit", "doctor"),
}

COMPOSITE_SMART_NAMES: dict[str, str] = {
    "EGHOC-0063 + EGHOC-0097": "Home Care Nurse Extra Hour + Blood Pressure Check",
    "EGHOC-0097 + EGHOC-0063": "Home Care Blood Pressure Check + Nurse Extra Hour",
    "EGHOC-0089 + EGHOC-0103": "Home Care Short Nursing Visit (2H) + IV Infusion Bottle",
    "EGHOC-0103 + EGHOC-0089": "Home Care IV Infusion Bottle + Short Nursing Visit (2H)",
    "EGHOC-0089 + EGHOC-0099": "Home Care Short Nursing Visit (2H) + IV Cannulation",
}


def compute_smart_procedure(
    code: str,
    name: str,
    cash_26: float | int,
    international_26: float | int = 0,
    service_type: str = "",
) -> dict[str, Any]:
    """Computes clinical smart metadata for an SGH Home Care procedure.
    
    Identifies multi-visit/multi-shift packages (Physiotherapy, Nursing Aid, RN Nursing,
    ICU shifts, and device rentals), calculates the included visit count and unit tariff,
    and formats an intelligent, human-friendly title with explicit package details.
    """
    clean_code = (code or "").strip().upper()
    name_clean = (name or "").strip()
    c_val = float(cash_26 or 0)
    intl_val = float(international_26 or 0)

    # 1. Authoritative canonical lookup
    if clean_code in SMART_PROCEDURE_OVERLAY:
        smart, inc, is_pkg, ptype, stype = SMART_PROCEDURE_OVERLAY[clean_code]
        unit_rate = round(c_val / inc, 2) if inc > 0 else c_val
        return {
            "code": clean_code,
            "name": name_clean,
            "smart_name": smart,
            "included_visits": inc,
            "is_package": is_pkg,
            "package_type": ptype,
            "unit_rate_egp": unit_rate,
            "cash_26": c_val,
            "international_26": intl_val,
            "service_type": stype or service_type or "nursing",
        }

    # 2. Dynamic classification fallback
    nl = name_clean.lower()
    if "twelve session" in nl or "12 session" in nl:
        is_double = "double" in nl
        included = 12
        pkg_type = "12-Session Package"
        double_txt = " Double" if is_double else ""
        smart = f"Home Care Physiotherapy{double_txt} (12-Session Package • 12 Visits Included)"
    elif "six session" in nl or "6 session" in nl:
        is_double = "double" in nl
        included = 6
        pkg_type = "6-Session Package"
        double_txt = " Double" if is_double else ""
        smart = f"Home Care Physiotherapy{double_txt} (6-Session Package • 6 Visits Included)"
    elif "three session" in nl or "3 session" in nl:
        is_double = "double" in nl
        included = 3
        pkg_type = "3-Session Package"
        double_txt = " Double" if is_double else ""
        smart = f"Home Care Physiotherapy{double_txt} (3-Session Package • 3 Visits Included)"
    elif "four week" in nl or "4 week" in nl or "4-week" in nl:
        included = 28
        pkg_type = "4-Week Package (28 Shifts)"
        hrs = "24H" if "24" in nl else ("12H" if "12" in nl else "8H")
        role = "Nurse Aid" if "aid" in nl else ("ICU Nurse" if "icu" in nl else "RN Nurse")
        foreign = " Foreign" if "foreign" in nl else ""
        smart = f"Home Care {role} {hrs}{foreign} (4-Week Package • 28 Shifts Included)"
    elif "two week" in nl or "2 week" in nl or "2-week" in nl:
        included = 14
        pkg_type = "2-Week Package (14 Shifts)"
        hrs = "24H" if "24" in nl else ("12H" if "12" in nl else "8H")
        role = "Nurse Aid" if "aid" in nl else ("ICU Nurse" if "icu" in nl else "RN Nurse")
        foreign = " Foreign" if "foreign" in nl else ""
        smart = f"Home Care {role} {hrs}{foreign} (2-Week Package • 14 Shifts Included)"
    elif "1 week" in nl or "1-week" in nl or "one week" in nl or "1 weeks" in nl:
        included = 7
        if "vac" in nl:
            pkg_type = "Equipment Rental (1 Week)"
            smart = "Home Care VAC Wound Therapy Unit (1-Week Package • 7 Days Included)"
        else:
            pkg_type = "1-Week Package (7 Shifts)"
            hrs = "24H" if "24" in nl else ("12H" if "12" in nl else "8H")
            role = "Nurse Aid" if "aid" in nl else ("ICU Nurse" if "icu" in nl else "RN Nurse")
            foreign = " Foreign" if "foreign" in nl else ""
            smart = f"Home Care {role} {hrs}{foreign} (1-Week Package • 7 Shifts Included)"
    elif "15 day" in nl or "15 days" in nl:
        included = 15
        pkg_type = "Equipment Rental (15 Days)"
        smart = f"{name_clean.title()} (15-Day Rental Package • 15 Days Included)"
    elif "1 month" in nl:
        included = 30
        pkg_type = "Equipment Rental (1 Month)"
        smart = "Home Care Oxygen Concentrator 10L (1-Month Package • 30 Days Included)"
    else:
        included = 1
        pkg_type = "Single Visit"
        t = name_clean.title()
        t = re.sub(r"Home Care", "Home Care", t, flags=re.IGNORECASE)
        t = re.sub(r"U/S", "Ultrasound", t, flags=re.IGNORECASE)
        t = re.sub(r"Ecg", "ECG", t)
        t = re.sub(r"Abg", "ABG", t)
        t = re.sub(r"Ctg", "CTG", t)
        t = re.sub(r"E\.e\.g", "EEG", t, flags=re.IGNORECASE)
        t = t.replace("Nutration", "Nutrition")
        smart = t

    unit_rate = round(c_val / included, 2) if included > 0 else c_val
    is_pkg = included > 1

    return {
        "code": clean_code or code,
        "name": name_clean,
        "smart_name": smart,
        "included_visits": included,
        "is_package": is_pkg,
        "package_type": pkg_type,
        "unit_rate_egp": unit_rate,
        "cash_26": c_val,
        "international_26": intl_val,
        "service_type": service_type or "nursing",
    }


SGH_2026_PRICE_LIST_BY_CODE: dict[str, dict[str, Any]] = {
    code: compute_smart_procedure(code, name, cash_26, intl_26, svc_type)
    for code, name, cash_26, intl_26, svc_type in _RAW_2026_PRICE_LIST
}

# Sub-category, Arabic name and the Extended Care service from 'Home Care 2026 Price list.xlsx'
from service_categories import catalogue_fields as _catalogue_fields  # noqa: E402

for _item in SGH_2026_PRICE_LIST_BY_CODE.values():
    _item.update(_catalogue_fields(_item["code"], _item["service_type"]))

SGH_2026_PRICE_LIST: list[dict[str, Any]] = sorted(
    SGH_2026_PRICE_LIST_BY_CODE.values(),
    key=lambda x: x["code"],
)


def resolve_2026_service(
    raw_code: str = "",
    raw_name: str = "",
    working_hours: str = "",
    clinician_position: str = "",
    sheet_name: str = "",
) -> dict[str, Any]:
    """Resolves any raw Excel service/procedure to its authoritative 2026 Price List entry."""
    code_up = (raw_code or "").strip().upper()
    if code_up in SGH_2026_PRICE_LIST_BY_CODE:
        return dict(SGH_2026_PRICE_LIST_BY_CODE[code_up])

    if "+" in code_up:
        if code_up in COMPOSITE_SMART_NAMES:
            c_name = COMPOSITE_SMART_NAMES[code_up]
        else:
            parts = [p.strip() for p in code_up.split("+") if p.strip()]
            resolved_parts = [
                SGH_2026_PRICE_LIST_BY_CODE.get(p, {}).get("smart_name", p)
                for p in parts
            ]
            c_name = " + ".join(resolved_parts)

        sub_codes = [c.strip() for c in code_up.split("+") if c.strip()]
        sub_items = [SGH_2026_PRICE_LIST_BY_CODE[sc] for sc in sub_codes if sc in SGH_2026_PRICE_LIST_BY_CODE]
        if sub_items:
            tot_cash = sum(it["cash_26"] for it in sub_items)
            tot_intl = sum(it["international_26"] for it in sub_items)
            official_names = " + ".join(it["name"] for it in sub_items)
            return {
                "code": " + ".join(it["code"] for it in sub_items),
                "name": official_names,
                "smart_name": c_name,
                "included_visits": 1,
                "is_package": False,
                "package_type": "Composite Service",
                "unit_rate_egp": tot_cash,
                "cash_26": tot_cash,
                "international_26": tot_intl,
                "service_type": sub_items[0]["service_type"],
            }

    name_low = (raw_name or "").strip().lower()
    hrs_clean = (working_hours or "").strip()
    pos_low = (clinician_position or "").strip().lower()
    sheet_low = (sheet_name or "").strip().lower()

    # Exact / normalized name match against catalog
    for item in SGH_2026_PRICE_LIST:
        cat_low = item["name"].lower()
        if name_low == cat_low or name_low == cat_low.replace("home care ", ""):
            return dict(item)

    # Specific deterministic mappings for August / September Excel sheets
    if "physiotherapy twelve" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0130"])
    if "physiotherapy six" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0129"])
    if "physiotherapy three" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0128"])
    if "physiotherapy" in name_low or sheet_low == "physiotherapy":
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0127"])

    if "nursing shift" in name_low or sheet_low == "nursing shift":
        if hrs_clean == "24" or "24" in name_low:
            return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0083"])
        if hrs_clean == "8" or "8 hour" in name_low:
            return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0085"])
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0093"])

    if "nurse aid" in name_low:
        if "four week" in name_low or "4 week" in name_low:
            return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0062"])
        if "two week" in name_low or "2 week" in name_low:
            return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0061"])
        if "1 week" in name_low or "one week" in name_low:
            return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0060"])
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0062"])

    if "nurse for 12 hrs" in name_low and "1 week" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0065"])

    if any(k in name_low for k in ("short nurse", "nure visit", "nurse visit", "home care nurse visit")):
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0089"])

    if "extra hour" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0063"])
    if "blood pressure" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0097"])
    if "blood sugar" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0098"])
    if "cannula" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0099"])
    if "iv solution" in name_low or "bottle" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0103"])

    if any(k in name_low for k in ("lab sampling", "lap samplinig")):
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0046"])
    if "doppler" in name_low and "venous" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0137"])
    if "abdomen" in name_low and "pelvis" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0133"])
    if "splint" in name_low:
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0121"])

    if any(k in name_low for k in ("followup", "follow up", "follow-up")):
        if "consultant" in pos_low or "consultant" in name_low:
            return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0023"])
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0024"])

    if any(k in name_low for k in ("doctor visit", "specialist visit", "consultation")):
        if "consultant" in pos_low or "consultant" in name_low:
            return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0017"])
        return dict(SGH_2026_PRICE_LIST_BY_CODE["EGHOC-0024"])

    return compute_smart_procedure(
        code=code_up or "EGHOC-0089",
        name=raw_name.upper() if raw_name else "HOME CARE SHORT NURSE CARE (2HRS)",
        cash_26=1090,
        international_26=1635,
        service_type="nursing",
    )


def _classify_staff_service_type(position: str, section: str, department: str) -> str:
    s = f"{position} {section} {department}".lower()
    if "physio" in s:
        return "physio"
    if any(k in s for k in ("radiol", "xray", "x-ray", "imaging", "sonograph")):
        return "radiology"
    if any(k in s for k in ("lab", "pathol", "blood", "phlebotom")):
        return "lab"
    if any(k in s for k in ("medical department", "consultant", "specialist", "registrar", "resident", "physician", "doctor")):
        return "doctor"
    if any(k in s for k in ("emergency", "icu", "ambulance")):
        return "emergency"
    return "nursing"


def parse_master_staff_xlsx(xlsx_path: str = MASTER_STAFF_XLSX_PATH) -> dict[str, dict[str, str]]:
    """Reads the 'Master' worksheet from Master File Sep-2026 - Dashboard.xlsx."""
    staff_by_id: dict[str, dict[str, str]] = {}
    if os.path.exists(xlsx_path):
        try:
            with zipfile.ZipFile(xlsx_path, "r") as zf:
                wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                rel_map = {rel.attrib["Id"]: rel.attrib["Target"] for rel in rels_root}
                target_xml = "xl/worksheets/sheet3.xml"
                for sh in wb_root.iter():
                    if sh.tag.endswith("}sheet") and sh.attrib.get("name", "").strip().lower() == "master":
                        rid = sh.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", "")
                        t = rel_map.get(rid, "").lstrip("/")
                        if t:
                            target_xml = t if t.startswith("xl/") else f"xl/{t}"
                        break

                ws_root = ET.fromstring(zf.read(target_xml))
                for row_el in ws_root.iter():
                    if not row_el.tag.endswith("}row"):
                        continue
                    r_num = int(row_el.attrib.get("r", "0") or 0)
                    if r_num < 4:
                        continue
                    vals: dict[str, str] = {}
                    for c_el in row_el:
                        if not c_el.tag.endswith("}c"):
                            continue
                        col_ref = "".join(ch for ch in c_el.attrib.get("r", "") if ch.isalpha())
                        text_parts = [
                            (el.text or "")
                            for el in c_el.iter()
                            if el.tag.endswith("}t") or el.tag.endswith("}v")
                        ]
                        vals[col_ref] = "".join(text_parts).strip()

                    emp_id = vals.get("D", "").strip()
                    if emp_id.endswith(".0") and emp_id[:-2].isdigit():
                        emp_id = emp_id[:-2]
                    emp_name = " ".join(vals.get("E", "").split())
                    emp_pos = " ".join(vals.get("F", "").split())
                    emp_sec = " ".join(vals.get("G", "").split())
                    emp_dept = " ".join(vals.get("H", "").split())
                    emp_cat = " ".join(vals.get("I", "").split())
                    emp_ar = " ".join(vals.get("M", "").split())
                    if not emp_id or not emp_name or emp_id.lower() == "id":
                        continue

                    staff_by_id[emp_id] = {
                        "id": emp_id,
                        "name": emp_name,
                        "position": emp_pos or "Staff Member",
                        "section": emp_sec,
                        "department": emp_dept,
                        "category": emp_cat,
                        "arabic_name": emp_ar,
                        "service_type": _classify_staff_service_type(emp_pos, emp_sec, emp_dept),
                    }
        except Exception:
            pass

    if not staff_by_id and os.path.exists(BUNDLED_STAFF_MASTER_JSON):
        try:
            with open(BUNDLED_STAFF_MASTER_JSON, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    for item in loaded:
                        if item.get("id"):
                            staff_by_id[str(item["id"])] = item
                elif isinstance(loaded, dict):
                    staff_by_id = loaded
        except Exception:
            pass

    # Keep only Medical Department, Nursing, and Physiotherapy staff in the staff master database
    allowed_depts = {"medical department", "nursing", "physiotherapy"}
    staff_by_id = {
        sid: rec
        for sid, rec in staff_by_id.items()
        if str(rec.get("department") or "").strip().lower() in allowed_depts
    }

    return staff_by_id


_CACHED_STAFF_MASTER: dict[str, dict[str, str]] | None = None


def get_staff_master_dict() -> dict[str, dict[str, str]]:
    global _CACHED_STAFF_MASTER
    if _CACHED_STAFF_MASTER is None:
        _CACHED_STAFF_MASTER = parse_master_staff_xlsx()
    return _CACHED_STAFF_MASTER
