"""Service sub-categories from the official 'Home Care 2026 Price list.xlsx', and the Extended Care service.

* Every price-list code belongs to one of the sheet's 10 categories (Doctor Visits, Nursing Procedures, ...). The
  category is a sub-category of the service a visit belongs to: a Lab visit can be "Diagnostics & Lab" or "Radiology".
* "Extended Care" and "Foreign Nursing" (nursing / nurse-aid shifts and multi-week packages) form their own service,
  ``extended``, instead of being counted with short nursing visits. Each of those codes also carries what the
  dashboard needs: who (nurse, nurse aid, ICU nurse ...), shift length, package length, local or foreign staff.
* Codes on the "Radiology" sheet (ultrasound, Doppler, portable X-ray) belong to the Radiology service (they used to
  be counted under Lab).
* ``migrate_service_moves`` moves existing visits and requests of those codes to their service, once each, after
  an encrypted backup, with an audit event per move.

The code table below is generated from the spreadsheet, so the app does not need the file at run time.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

EXTENDED = "extended"

# key, English name, Arabic name, description (from the Overview sheet)
CATEGORIES: tuple[tuple[str, str, str, str], ...] = (
    ("doctor_visits", "Doctor Visits", "زيارات الأطباء", "Home doctor visits, follow-ups, supervision & online consultations"),
    ("nursing_procedures", "Nursing Procedures", "إجراءات التمريض", "Home nursing procedures & short nursing care"),
    ("wound_ortho", "Wound & Ortho Care", "رعاية الجروح والعظام", "Wound dressing, suturing, minor surgery, casts & splints"),
    ("diagnostics_lab", "Diagnostics & Lab", "التشخيص والمعمل", "ECG, echo, Holter, EEG, CTG, audiology & lab sampling"),
    ("radiology", "Radiology", "الأشعة", "Home ultrasound, Doppler & portable X-ray"),
    ("equipment_rental", "Equipment Rental", "تأجير الأجهزة الطبية", "Medical equipment rental"),
    ("extended_care", "Extended Care", "الرعاية الممتدة", "Local nursing & nurse-aid shifts and packages"),
    ("foreign_nursing", "Foreign Nursing", "التمريض الأجنبي", "Foreign nursing shifts and packages"),
    ("physiotherapy", "Physiotherapy", "العلاج الطبيعي", "Home physiotherapy sessions & packages"),
    ("ent_dental", "ENT & Dental", "الأنف والأذن والأسنان", "Ear wash & dental services"),
)
CATEGORY_NAMES = {k: n for k, n, _a, _d in CATEGORIES}
CATEGORY_NAMES_AR = {k: a for k, _n, a, _d in CATEGORIES}
EXTENDED_CATEGORIES = ("extended_care", "foreign_nursing")
# Arabic for the Extended Care roles that extended_info() reads from the price-list names
ROLE_AR = {"ICU nurse": "تمريض رعاية مركزة", "Nurse aid": "مساعد تمريض", "Specialty nurse": "تمريض تخصصي",
           "Premium nurse": "تمريض مميز", "Short nursing care": "رعاية تمريضية قصيرة", "Extra hour": "ساعة إضافية",
           "Nurse": "تمريض"}

# (code, category, official name, cash 2026, international 2026, Arabic name) from 'Home Care 2026 Price list.xlsx'
PRICE_LIST_2026: tuple[tuple[str, str, str, int, int, str], ...] = (
    ('EGHOC-0017', 'doctor_visits', 'CONSULTANT CONSULTATION UP TO 10 KM', 5810, 8715, 'كشف منزلي بواسطة إستشاري حتى 10 كم'),
    ('EGHOC-0015', 'doctor_visits', 'CONSULTANT CONSULTATION OVER 10 KM UP TO 20 KM', 6535, 9805, 'كشف منزلي بواسطة إستشاري مسافة اكثر من 10 كم وحتى 20 كم'),
    ('EGHOC-0016', 'doctor_visits', 'CONSULTANT CONSULTATION OVER 20 KM UP TO 30 KM', 7260, 10890, 'كشف منزلي بواسطة إستشاري مسافة اكثر من 20 كم وحتى 30 كم'),
    ('EGHOC-0014', 'doctor_visits', 'CONSULTANT CONSULTATION FOR EVERY KM AFTER 30 KM', 1090, 1635, 'كشف منزلي بواسطة إستشاري عن كل كم بعد 30 كم'),
    ('EGHOC-0021', 'doctor_visits', 'SPECIALIST CONSULTATION UP TO 10 KM', 2905, 4360, 'كشف منزلي بواسطة اخصائي حتى مسافة 10 كم'),
    ('EGHOC-0019', 'doctor_visits', 'SPECIALIST CONSULTATION OVER 10 KM UP TO 20 KM', 3630, 5445, 'كشف منزلي بواسطة اخصائي مسافة اكثر من 10 كم وحتى 20 كم'),
    ('EGHOC-0020', 'doctor_visits', 'SPECIALIST CONSULTATION OVER 20 KM UP TO 30 KM', 4355, 6535, 'كشف منزلي بواسطة اخصائي مسافة اكثر من 20 كم وحتى 30 كم'),
    ('EGHOC-0018', 'doctor_visits', 'SPECIALIST CONSULTATION FOR EVERY KM AFTER 30 KM', 725, 1090, 'كشف منزلي بواسطة اخصائي عن كل كم بعد 30 كم'),
    ('EGHOC-0023', 'doctor_visits', 'CONSULTANT FOLLOW UP', 4355, 6535, 'متابعة منزلية بواسطة استشاري'),
    ('EGHOC-0024', 'doctor_visits', 'SPECIALIST FOLLOW UP', 2905, 4360, 'متابعة منزلية بواسطة أخصائي'),
    ('EGHOC-0026', 'doctor_visits', 'CONSULTANT MEDICAL SUPERVISION', 1450, 2175, 'اشراف استشاري لحالة بالمنزل'),
    ('EGHOC-0025', 'doctor_visits', 'SPECIALIST SUPERVISION', 1090, 1635, 'اشراف أخصائي لحالة بالمنزل'),
    ('EGHOC-0114', 'doctor_visits', 'WEEKLY NUTRITION FOLLOW UP', 1450, 2175, 'متابعة التغذية أسبوعيا'),
    ('EGHOC-0159', 'doctor_visits', 'CLINICAL PHARMACY WEEKLY FOLLOW-UP', 1450, 2175, 'متابعة الصيدلة الاكلينيكية - اسبوع'),
    ('EGHOC-0164', 'doctor_visits', 'ONLINE MEDICAL CONSULTATION BY CONSULTANT', 3025, 4540, 'استشارة طبية عن بعد (استشاري)'),
    ('EGHOC-0165', 'doctor_visits', 'ONLINE MEDICAL CONSULTATION BY SPECIALIST', 2420, 3630, 'استشارة طبية عن بعد (اخصائي)'),
    ('EGHOC-0166', 'doctor_visits', 'ONLINE PSYCHIATRY CONSULTATION BY CONSULTANT', 3630, 5445, 'استشارة طب نفسي عن بعد (استشاري)'),
    ('EGHOC-0063', 'nursing_procedures', 'NURSE CARE FOR EVERY EXTRA HOUR (AFTER 1ST 2 HRS) AS EXTRA FEES', 145, 220, 'رعاية تمريضية لكل ساعة اضافية تحسب كرسوم إضافية'),
    ('EGHOC-0089', 'nursing_procedures', 'SHORT NURSE CARE (2HRS)', 1090, 1635, 'رعاية تمريضية قصيرة (ساعتين)'),
    ('EGHOC-0097', 'nursing_procedures', 'BLOOD PRESSURE MEASURING', 145, 220, 'قياس الضغط'),
    ('EGHOC-0098', 'nursing_procedures', 'BLOOD SUGAR RANDOM', 220, 330, 'قياس سكر عشوائي بالدم'),
    ('EGHOC-0099', 'nursing_procedures', 'CANNULA INSERTION', 505, 760, 'تركيب كانيولا'),
    ('EGHOC-0028', 'nursing_procedures', 'CANNULA INSERTION / I.V INJECTION BY CANNULATION TEAM MEMBER', 725, 1090, 'تركيب كانيولا أو حقن وريدى بواسطة متخصص'),
    ('EGHOC-0106', 'nursing_procedures', 'INJECTION (IM / IV / SC)', 220, 330, 'حقنه عضل / تحت الجلد أو وريدي'),
    ('EGHOC-0103', 'nursing_procedures', 'IV SOLUTION/BOTTLE', 505, 760, 'محلول وريدى / زجاجه في المنزل'),
    ('EGHOC-0100', 'nursing_procedures', 'CLEANSING ENEMA', 870, 1305, 'حقنة شرجية بالمنزل'),
    ('EGHOC-0102', 'nursing_procedures', 'FOLEY CATHETER/ RADIVAC REMOVAL BY NURSE', 725, 1090, 'إزالة قسطرة (بولية أو درنقة) بالمنزل'),
    ('EGHOC-0104', 'nursing_procedures', 'URINARY CATHETER INSERTION/REMOVAL', 1450, 2175, 'تركيب أو تغيير قسطرة بولية بالمنزل'),
    ('EGHOC-0111', 'nursing_procedures', 'SUPRAPUBIC URINARY CATHETERIZATION EXCHANGE', 3920, 5880, 'تغيير قسطرة فوق العانة خلال المثانة بالمنزل'),
    ('EGHOC-0107', 'nursing_procedures', 'NASOGASTRIC INSERTION', 1450, 2175, 'وضع انبوبه معده بالمنزل'),
    ('EGHOC-0029', 'nursing_procedures', 'NEBULIZER SET / SESSION', 1450, 2175, 'جلسة نفس لعلاج الربو أو صعوبة التنفس (جلسة واحدة)'),
    ('EGHOC-0030', 'nursing_procedures', 'TRACHEOSTOMY TUBE CHANGE', 7260, 10890, 'تغيير أنبوب القصبة الهوائية'),
    ('EGHOC-0105', 'nursing_procedures', 'VEIN VIEWER USAGE', 145, 220, 'استخدام مظهر الأوردة بالمنزل'),
    ('EGHOC-0110', 'nursing_procedures', 'SENSITIVITY TEST (NOT INCLUDED EXTRA PROCEDURES TAKEN IN CASE OF ACTUAL SENSITIVITY)', 505, 760, 'اختبار حساسيه (غير متضمن إجراءات علاج الحساسية في حالة ظهورها)'),
    ('EGHOC-0096', 'wound_ortho', 'DRESSING - SMALL (MAX 3 CM)', 870, 1305, 'غيار على جرح – جرح صغير بالمنزل'),
    ('EGHOC-0101', 'wound_ortho', 'DRESSING - MEDIUM (3 CM TO 7 CM)', 1450, 2175, 'غيار على جرح – جرح متوسط بالمنزل'),
    ('EGHOC-0095', 'wound_ortho', 'DRESSING - LARGE (ABOVE 7 CM)', 1885, 2830, 'غيار على جرح – جرح كبير بالمنزل'),
    ('EGHOC-0112', 'wound_ortho', 'DRESSING FOR FIRST/SECOND DEGREE BEDSORES', 725, 1090, 'غيار على قرح فراش من الدرجه الأولى / الثانيه'),
    ('EGHOC-0113', 'wound_ortho', 'DRESSING FOR THIRD/FORTH DEGREE BEDSORES', 1160, 1740, 'غيار على قرح فراش من الدرجه الثالثه / الرابعه'),
    ('EGHOC-0009', 'wound_ortho', 'STITCH REMOVAL', 1450, 2175, 'فك غرز جراحية بالمنزل'),
    ('EGHOC-0011', 'wound_ortho', 'SMALL CUT WOUND SUTURING', 1745, 2620, 'عمل غرز جراحيه جرح صغير بالمنزل'),
    ('EGHOC-0012', 'wound_ortho', 'LARGE CUT WOUND SUTURING', 2470, 3705, 'عمل غرز جراحيه جرح كبير بالمنزل'),
    ('EGHOC-0010', 'wound_ortho', 'SUPERFICIAL ABSCESS DRAINAGE', 4355, 6535, 'فتح خراج سطحي'),
    ('EGHOC-0013', 'wound_ortho', 'NAIL EXTRACTION', 2180, 3270, 'استئصال ظفر / ظفر غائر تحت مخدر موضعي'),
    ('EGHOC-0008', 'wound_ortho', 'COLOSTOMY CARE', 1450, 2175, 'متابعة كولوستومي (فتحة للقولون على الجلد – تحويل مخرج البراز)'),
    ('EGHOC-0117', 'wound_ortho', 'CAST', 5080, 7620, 'عمل جبس بالمنزل'),
    ('EGHOC-0118', 'wound_ortho', 'CAST REMOVAL', 2180, 3270, 'فك جبس بالمنزل'),
    ('EGHOC-0121', 'wound_ortho', 'SPLINT', 3630, 5445, 'جبيرة بالمنزل'),
    ('EGHOC-0122', 'wound_ortho', 'SPLINT REMOVAL', 1160, 1740, 'فك جبيرة بالمنزل'),
    ('EGHOC-0119', 'wound_ortho', 'INTRA-ARTICULAR INJECTION', 5325, 7990, 'حقن موضعي عظام مفاصل بالمنزل'),
    ('EGHOC-0120', 'wound_ortho', 'KNEE ASPIRATION', 4840, 7260, 'بذل للركبه بالمنزل'),
    ('EGHOC-0001', 'diagnostics_lab', 'ECG', 1450, 2175, 'رسم قلب بالمنزل'),
    ('EGHOC-0002', 'diagnostics_lab', 'ECHOCARDIOGRAPHY', 5080, 7620, 'موجات فوق صوتية على القلب بالمنزل'),
    ('EGHOC-0003', 'diagnostics_lab', 'HOLTER MONITOR 24 HOURS', 5080, 7620, 'تركيب جهاز هولتر 24 ساعة بالمنزل'),
    ('EGHOC-0004', 'diagnostics_lab', 'HOLTER MONITOR 48 HOURS', 5810, 8715, 'تركيب جهاز هولتر 48 ساعة بالمنزل'),
    ('EGHOC-0048', 'diagnostics_lab', 'E.E.G', 6535, 9805, 'رسم مخ بالمنزل'),
    ('EGHOC-0116', 'diagnostics_lab', 'CTG', 2540, 3810, 'رسم نبض الجنين مقارنة بتقلصات الرحم أثناء الحمل بالمنزل'),
    ('EGHOC-0007', 'diagnostics_lab', 'FULL AUDIOLOGIC EVALUATION', 3630, 5445, 'مقياس سمع كامل (قياس السمع بالنغمات النقية والكلمات + قياس ضغط الأذن الوسطى) بالمنزل'),
    ('EGHOC-0022', 'diagnostics_lab', 'JAUNDICE METER', 655, 985, 'قياس صفراء عن طريق الجلد'),
    ('EGHOC-0045', 'diagnostics_lab', 'ABG', 2180, 3270, 'عمل تحليل غازات دم بالمنزل'),
    ('EGHOC-0046', 'diagnostics_lab', 'LAB SAMPLING FOR NEAR AREAS UP TO 5 KM', 180, 270, 'سحب عينة للتحاليل من المنزل للمناطق القريبة حتى 5 كم'),
    ('EGHOC-0047', 'diagnostics_lab', 'COVID SWAB', 2180, 3270, 'سحب عينه من الأنف (كوفيد سواب)'),
    ('EGHOC-0133', 'radiology', 'ABDOMEN & PELVIS COMBINED U/S', 4355, 6535, 'موجات صوتيه على البطن و الحوض'),
    ('EGHOC-0134', 'radiology', 'CHEST U/S', 4355, 6535, 'موجات صوتيه على الصدر'),
    ('EGHOC-0135', 'radiology', 'THYROID GLAND U/S', 4355, 6535, 'موجات صوتيه على الغده الدرقيه'),
    ('EGHOC-0143', 'radiology', 'ULTRASOUND SUPERFICIAL ORGANS', 4355, 6535, 'موجات صوتيه على الانسجه السطحيه'),
    ('EGHOC-0144', 'radiology', 'TESTICLE U/S', 5080, 7620, 'موجات صوتيه على الخصيه'),
    ('EGHOC-0145', 'radiology', 'PREGNANCY U/S', 4355, 6535, 'موجات صوتيه على الحمل'),
    ('EGHOC-0146', 'radiology', 'ULTRASOUND & DOPPLER FOR PREGNANCY', 5810, 8715, 'موجات صوتيه على الحمل مع عمل دوبلر'),
    ('EGHOC-0115', 'radiology', 'ULTRASOUND SCAN W/O PHOTO', 2180, 3270, 'موجات فوق صوتية لمتابعة الحمل بدون تصوير بالمنزل'),
    ('EGHOC-0147', 'radiology', 'UNILATERAL BREAST U/S', 4355, 6535, 'موجات صوتية على الثدي جانب واحد'),
    ('EGHOC-0148', 'radiology', 'BILATERAL BREAST U/S', 5810, 8715, 'موجات صوتيه على الثدي جانبين'),
    ('EGHOC-0149', 'radiology', 'MUSCULOSKELETAL ULTRASOUND ONE SIDE', 5810, 8715, 'موجات صوتيه على العضلات طرف واحد'),
    ('EGHOC-0136', 'radiology', 'CAROTID DOPPLER', 5080, 7620, 'دوبلر على شرايين الرقبه'),
    ('EGHOC-0137', 'radiology', 'DOPPLER VENOUS UNILATERAL (LOWER OR UPPER) LIMB', 5080, 7620, 'اشعه دوبلر على أورده طرف علوي / سفلي واحد'),
    ('EGHOC-0138', 'radiology', 'DOPPLER VENOUS BILATERAL (LOWER / UPPER) LIMB', 6535, 9805, 'اشعه دوبلر على أورده الطرفين العلويين / السفليين'),
    ('EGHOC-0139', 'radiology', 'DOPPLER ARTERIAL UNILATERAL (LOWER OR UPPER) LIMB', 5080, 7620, 'اشعه دوبلر على شرايين طرف واحد علوي / سفلي'),
    ('EGHOC-0140', 'radiology', 'DOPPLER ARTERIAL BILATERAL (LOWER / UPPER) LIMB', 6535, 9805, 'اشعه دوبلر على شرايين الطرفين علوي / سفلي'),
    ('EGHOC-0141', 'radiology', 'DOPPLER VENOUS & ARTERIAL UNILATERAL (LOWER OR UPPER) LIMB', 6535, 9805, 'اشعه دوبلر على أورده و شرايين طرف علوي / سفلي واحد'),
    ('EGHOC-0142', 'radiology', 'DOPPLER VENOUS & ARTERIAL BILATERAL (LOWER / UPPER) LIMB', 7985, 11980, 'اشعه دوبلر على أورده و شرايين الطرفين علوي / سفلي'),
    ('EGHOC-0152', 'radiology', 'DOPPLER ARTERIES BOTH LIMBS', 6535, 9805, 'أشعة دوبلر على الشرايين للطرفين العلويين أو السفليين بالمنزل'),
    ('EGHOC-0153', 'radiology', 'DOPPLER VEINS ONE LIMB', 5080, 7620, 'أشعة دوبلر على الأوردة لطرف علوى أو سفلى بالمنزل'),
    ('EGHOC-0150', 'radiology', 'ULTRASOUND GUIDING ASPIRATION DRAINAGE / BIOPSY', 7985, 11980, 'بذل عينات من البطن'),
    ('EGHOC-0151', 'radiology', 'PIG TAIL INSERTION FOR THORACOCENTESIS OF CHEST', 14520, 21780, 'بذل استسقاء من البطن مع تركيب قسطرة ذيل خنزير'),
    ('EGHOC-0155', 'radiology', 'PORTABLE X-RAY ONE VIEW', 3630, 5445, 'أشعة عادية بالمنزل وضع واحد'),
    ('EGHOC-0154', 'radiology', 'PORTABLE X-RAY EXTRA VIEW', 870, 1305, 'أشعة عادية بالمنزل وضع إضافي'),
    ('EGHOC-0032', 'equipment_rental', 'MONITOR RENTING PER DAY', 1450, 2175, 'رسم ايجار شاشة طبية ليوم واحد'),
    ('EGHOC-0031', 'equipment_rental', 'MONITOR RENTING 15 DAY', 9440, 14160, 'رسم ايجار شاشة طبية لمدة 15 يوم'),
    ('EGHOC-0034', 'equipment_rental', 'NEBULIZER RENTING PER DAY', 290, 435, 'رسم إيجار جهاز الرذاذ الطبي لمدة يوم'),
    ('EGHOC-0033', 'equipment_rental', 'NEBULIZER RENTING 15 DAY', 4135, 6205, 'رسم إيجار جهاز الرذاذ الطبي لمدة 15 يوم'),
    ('EGHOC-0039', 'equipment_rental', 'OXYGEN CONCENTRATOR 5 L RENTING PER DAY', 655, 985, 'رسم ايجار مكثف اكسجين 5 لتر لليوم'),
    ('EGHOC-0038', 'equipment_rental', 'OXYGEN CONCENTRATOR 5 L RENTING - 15 DAYS', 5810, 8715, 'رسم ايجار مكثف اكسجين 5 لتر - 15 يوم'),
    ('EGHOC-0037', 'equipment_rental', 'OXYGEN CONCENTRATOR 10 L RENTING PER DAY', 1220, 1830, 'رسم ايجار مكثف اكسجين 10 لتر لليوم'),
    ('EGHOC-0036', 'equipment_rental', 'OXYGEN CONCENTRATOR 10 L RENTING - 15 DAYS', 10165, 15250, 'رسم ايجار مكثف اكسجين 10 لتر - 15 يوم'),
    ('EGHOC-0035', 'equipment_rental', 'OXYGEN CONCENTRATOR 10 L RENTING - 1 MONTH', 17425, 26140, 'رسم ايجار مكثف اكسجين 10 لتر - شهر'),
    ('EGHOC-0027', 'equipment_rental', 'BI-PAP 5 L RENTING – 15 DAYS WITHOUT MASK', 10890, 16335, 'رسم ايجار جهاز ضخ هوائي - 15 يوم (بدون ماسك)'),
    ('EGHOC-0041', 'equipment_rental', 'SUCTION UNIT RENTING PER DAY', 655, 985, 'رسم إيجار جهاز الشفط لمدة يوم واحد'),
    ('EGHOC-0040', 'equipment_rental', 'SUCTION UNIT RENTING PER 15 DAY', 8820, 13230, 'رسم إيجار جهاز الشفط لمدة 15 يوم'),
    ('EGHOC-0043', 'equipment_rental', 'SYRINGE PUMP RENTING PER DAY', 655, 985, 'رسم ايجار مضخة حقن المحاليل لمدة يوم واحد'),
    ('EGHOC-0042', 'equipment_rental', 'SYRINGE PUMP RENTING 15 DAY', 8820, 13230, 'رسم ايجار مضخة حقن المحاليل لمدة 15 يوم'),
    ('EGHOC-0044', 'equipment_rental', 'ONE WEEK RENTAL OF VAC', 10165, 15250, 'ايجار جهاز ال VAC لمده أسبوع'),
    ('EGHOC-0161', 'equipment_rental', 'RENT AIR MATTRESS / PER DAY', 1450, 2175, 'ايجار مرتبة هوائية / اليوم'),
    ('EGHOC-0160', 'equipment_rental', 'RENT BED + AIR MATTRESS / PER DAY', 3630, 5445, 'ايجار سرير + مرتبة هوائية / اليوم'),
    ('EGHOC-0093', 'extended_care', 'NURSING SHIFT 12 HOURS', 2320, 3480, 'ممرضة 12 ساعة -رعاية منزلية-'),
    ('EGHOC-0065', 'extended_care', 'NURSE FOR 12 HRS. FOR 1 WEEK', 15680, 23520, 'ممرضة 12 ساعة -رعاية منزلية- باكدج اسبوع'),
    ('EGHOC-0067', 'extended_care', 'NURSE FOR 12 HRS. FOR 2 WEEKS', 31510, 47265, 'ممرضة 12 ساعة -رعاية منزلية- باكدج اسبوعان'),
    ('EGHOC-0069', 'extended_care', 'NURSE FOR 12 HRS. FOR 4 WEEKS', 63020, 94530, 'ممرضة 12 ساعة -رعاية منزلية- باكدج أربعة أسابيع'),
    ('EGHOC-0091', 'extended_care', 'SPECIALITY NURSING SHIFT 24 HOURS', 4940, 7410, 'ممرضة متخصصة 24 ساعة -رعاية منزلية-'),
    ('EGHOC-0087', 'extended_care', 'PREMIUM GENERAL NURSING SHIFT 24 HOURS', 4215, 6325, 'ممرضة 24 ساعة -رعاية منزلية-'),
    ('EGHOC-0049', 'extended_care', 'ICU NURSING SHIFT 24 HOURS', 5810, 8715, 'ممرضة رعاية مركزة 24 ساعة -رعاية منزلية-'),
    ('EGHOC-0156', 'extended_care', 'ICU NURSE 24 HOUR FOR 1-WEEK', 37750, 56625, 'ممرضة رعاية مركزة 24 ساعة -رعاية منزلية- اسبوع'),
    ('EGHOC-0157', 'extended_care', 'ICU NURSE 24 HOUR FOR 2 WEEKS', 74780, 112170, 'ممرضة رعاية مركزة 24 ساعة -رعاية منزلية- اسبوعان'),
    ('EGHOC-0158', 'extended_care', 'ICU NURSE 24 HOUR FOR 4 WEEKS', 148105, 222160, 'ممرضة رعاية مركزة 24 ساعة -رعاية منزلية- اربعة اسابيع'),
    ('EGHOC-0083', 'extended_care', 'NURSING SHIFT 24 HOURS', 4215, 6325, 'ممرضة 24 ساعة -رعاية منزلية-'),
    ('EGHOC-0071', 'extended_care', 'NURSE FOR 24 HRS. FOR 1 WEEK', 28605, 42910, 'ممرضة 24 ساعة -رعاية منزلية- باكدج اسبوع'),
    ('EGHOC-0073', 'extended_care', 'NURSE FOR 24 HRS. FOR 2 WEEKS', 57210, 85815, 'ممرضة 24 ساعة -رعاية منزلية- باكدج اسبوعان'),
    ('EGHOC-0075', 'extended_care', 'NURSE FOR 24 HRS. FOR 4 WEEKS', 114415, 171625, 'ممرضة 24 ساعة -رعاية منزلية- باكدج أربعة أسابيع'),
    ('EGHOC-0085', 'extended_care', 'NURSING SHIFT 8 HOURS', 2035, 3055, 'ممرضة 8 ساعات -رعاية منزلية-'),
    ('EGHOC-0077', 'extended_care', 'NURSE FOR 8 HRS. FOR 1 WEEK', 13795, 20695, 'ممرضة 8 ساعات -رعاية منزلية- باكدج اسبوع'),
    ('EGHOC-0079', 'extended_care', 'NURSE FOR 8 HRS. FOR 2 WEEKS', 27590, 41385, 'ممرضة 8 ساعات -رعاية منزلية- باكدج اسبوعان'),
    ('EGHOC-0081', 'extended_care', 'NURSE FOR 8 HRS. FOR 4 WEEKS', 55175, 82765, 'ممرضة 8 ساعات -رعاية منزلية- باكدج أربعة أسابيع'),
    ('EGHOC-0051', 'extended_care', 'NURSE AID 12 HOURS', 1450, 2175, 'مساعد ممرض 12 ساعة -رعاية منزلية-'),
    ('EGHOC-0052', 'extended_care', 'NURSE AID 12 HOURS FOR 1 WEEK', 7845, 11770, 'مساعد ممرض 12 ساعة -رعاية منزلية- باكدج اسبوع'),
    ('EGHOC-0054', 'extended_care', 'NURSE AID 12 HOURS FOR TWO WEEKS', 15245, 22870, 'مساعد ممرض 12 ساعة -رعاية منزلية- باكدج اسبوعان'),
    ('EGHOC-0053', 'extended_care', 'NURSE AID 12 HOURS FOR FOUR WEEKS', 29765, 44650, 'مساعد ممرض 12 ساعة -رعاية منزلية- باكدج اربعة اسابيع'),
    ('EGHOC-0055', 'extended_care', 'NURSE AID 24 HOURS', 2035, 3055, 'مساعد ممرض 24 ساعة -رعاية منزلية-'),
    ('EGHOC-0056', 'extended_care', 'NURSE AID 24 HOURS FOR 1 WEEK', 13795, 20695, 'مساعد ممرض 24 ساعة -رعاية منزلية- باكدج اسبوع'),
    ('EGHOC-0058', 'extended_care', 'NURSE AID 24 HOURS FOR TWO WEEKS', 26720, 40080, 'مساعد ممرض 24 ساعة -رعاية منزلية- باكدج اسبوعان'),
    ('EGHOC-0057', 'extended_care', 'NURSE AID 24 HOURS FOR FOUR WEEKS', 51840, 77760, 'مساعد ممرض 24 ساعة -رعاية منزلية- باكدج اربعة اسابيع'),
    ('EGHOC-0059', 'extended_care', 'NURSE AID 8 HOURS', 1020, 1530, 'مساعد ممرض 8 ساعات -رعاية منزلية-'),
    ('EGHOC-0060', 'extended_care', 'NURSE AID 8 HOURS FOR 1 WEEK', 6390, 9585, 'مساعد ممرض 8 ساعات -رعاية منزلية- باكدج اسبوع'),
    ('EGHOC-0061', 'extended_care', 'NURSE AID 8 HOURS FOR 2 WEEKS', 12340, 18510, 'مساعد ممرض 8 ساعات -رعاية منزلية- باكدج اسبوعان'),
    ('EGHOC-0062', 'extended_care', 'NURSE AID 8 HOURS FOR FOUR WEEKS', 23960, 35940, 'مساعد ممرض 8 ساعات -رعاية منزلية- باكدج اربعة اسابيع'),
    ('EGHOC-0109', 'extended_care', 'PRIVATE NURSING CARE 12 H IN HOSPITAL', 3400, 5100, 'تمريض خاص 12 ساعة بالمستشفى'),
    ('EGHOC-0108', 'extended_care', 'PRIVATE NURSING AID CARE 12 H IN HOSPITAL', 1700, 2550, 'مساعد تمريض خاص 12 ساعة بالمستشفى'),
    ('EGHOC-0090', 'foreign_nursing', 'SHORT NURSE CARE (2HRS) (FOREIGN NURSING)', 1635, 2455, 'رعاية تمريضية قصيرة (ساعتين) (تمريض اجنبي)'),
    ('EGHOC-0064', 'foreign_nursing', 'NURSE CARE FOR EVERY EXTRA HOUR (AFTER 1ST 2 HRS) AS EXTRA FEES (FOREIGN NURSING)', 585, 880, 'رعاية تمريضية لكل ساعة اضافية تحسب كرسوم إضافية (تمريض اجنبي)'),
    ('EGHOC-0094', 'foreign_nursing', 'NURSING SHIFT 12 HOURS (FOREIGN NURSING)', 3485, 5230, 'ممرضة 12 ساعة - رعاية منزلية - (تمريض اجنبي)'),
    ('EGHOC-0084', 'foreign_nursing', 'NURSING SHIFT 24 HOURS (FOREIGN NURSING)', 6315, 9475, 'ممرضة 24 ساعة - رعاية منزلية - (تمريض اجنبي)'),
    ('EGHOC-0088', 'foreign_nursing', 'PREMIUM GENERAL NURSING SHIFT 24 HOURS (FOREIGN NURSING)', 6315, 9475, 'ممرضة 24 ساعه - رعاية منزلية - (تمريض اجنبي)'),
    ('EGHOC-0092', 'foreign_nursing', 'SPECIALITY NURSING SHIFT 24 HOURS (FOREIGN NURSING)', 7405, 11110, 'ممرضة متخصصة 24 ساعه - رعاية منزلية - (تمريض اجنبي)'),
    ('EGHOC-0050', 'foreign_nursing', 'ICU NURSING SHIFT 24 HOURS (FOREIGN NURSING)', 25265, 37900, 'ممرضة رعاية مركزه 24 ساعه - رعاية منزلية - (تمريض اجنبي)'),
    ('EGHOC-0066', 'foreign_nursing', 'NURSE FOR 12 HRS. FOR 1 WEEK (FOREIGN NURSING)', 79860, 119790, 'ممرضة 12 ساعة - رعاية منزلية - باكدج اسبوع (تمريض اجنبي)'),
    ('EGHOC-0068', 'foreign_nursing', 'NURSE FOR 12 HRS. FOR 2 WEEKS (FOREIGN NURSING)', 155365, 233050, 'ممرضة 12 ساعة - رعاية منزلية - باكدج اسبوعان (تمريض اجنبي)'),
    ('EGHOC-0070', 'foreign_nursing', 'NURSE FOR 12 HRS. FOR 4 WEEKS (FOREIGN NURSING)', 304920, 457380, 'ممرضة 12 ساعة - رعاية منزلية - باكدج أربعة أسابيع (تمريض اجنبي)'),
    ('EGHOC-0072', 'foreign_nursing', 'NURSE FOR 24 HRS. FOR 1 WEEK (FOREIGN NURSING)', 155365, 233050, 'ممرضة 24 ساعة - رعاية منزلية - باكدج اسبوع (تمريض اجنبي)'),
    ('EGHOC-0074', 'foreign_nursing', 'NURSE FOR 24 HRS. FOR 2 WEEKS (FOREIGN NURSING)', 304920, 457380, 'ممرضة 24 ساعة - رعاية منزلية - باكدج اسبوعان (تمريض اجنبي)'),
    ('EGHOC-0076', 'foreign_nursing', 'NURSE FOR 24 HRS. FOR 4 WEEKS (FOREIGN NURSING)', 580800, 871200, 'ممرضة 24 ساعة - رعاية منزلية - باكدج أربعة أسابيع (تمريض اجنبي)'),
    ('EGHOC-0123', 'physiotherapy', 'PHYSIOTHERAPY ONE SESSION (DOUBLE SESSION)', 1745, 2620, 'جلسة علاج طبيعي (جلسة مزدوجة)'),
    ('EGHOC-0127', 'physiotherapy', 'PHYSIOTHERAPY ONE SESSION WITH DEVICES', 2035, 3055, 'جلسة علاج طبيعي باستخدام الأجهزة'),
    ('EGHOC-0131', 'physiotherapy', 'PHYSIOTHERAPY ONE SESSION (CHEST) BASIC', 1745, 2620, 'جلسة علاج طبيعي على الصدر'),
    ('EGHOC-0132', 'physiotherapy', 'PHYSIOTHERAPY ONE SESSION (CHEST) ADVANCED', 2180, 3270, 'جلسة علاج طبيعي على الصدر - متقدم'),
    ('EGHOC-0125', 'physiotherapy', 'PHYSIOTHERAPY THREE SESSIONS (DOUBLE SESSION)', 5080, 7620, 'جلسة علاج طبيعي - ثلاث جلسات (جلسات مزدوجة)'),
    ('EGHOC-0128', 'physiotherapy', 'PHYSIOTHERAPY THREE SESSIONS WITH DEVICES', 5905, 8860, 'جلسة علاج طبيعي باستخدام الأجهزة - ثلاث جلسات'),
    ('EGHOC-0124', 'physiotherapy', 'PHYSIOTHERAPY SIX SESSIONS (DOUBLE SESSION)', 9935, 14905, 'جلسة علاج طبيعي - ستة جلسات (جلسات مزدوجة)'),
    ('EGHOC-0129', 'physiotherapy', 'PHYSIOTHERAPY SIX SESSIONS WITH DEVICES', 11475, 17215, 'جلسة علاج طبيعي باستخدام الأجهزة - ستة جلسات'),
    ('EGHOC-0126', 'physiotherapy', 'PHYSIOTHERAPY TWELVE SESSIONS (DOUBLE SESSION)', 19240, 28860, 'جلسة علاج طبيعي - اثنتا عشرة جلسة (جلسات مزدوجة)'),
    ('EGHOC-0130', 'physiotherapy', 'PHYSIOTHERAPY TWELVE SESSIONS WITH DEVICES', 22505, 33760, 'جلسة علاج طبيعي باستخدام الأجهزة - اثنتا عشرة جلسة'),
    ('EGHOC-0006', 'ent_dental', 'EAR WASH ONE SIDE', 1450, 2175, 'غسيل أذن جانب واحد بالمنزل'),
    ('EGHOC-0005', 'ent_dental', 'EAR WASH BOTH SIDES', 2180, 3270, 'غسيل للأذن الجانبين بالمنزل'),
    ('EGHOC-0163', 'ent_dental', 'TEETH EXTRACTION', 10890, 16335, 'خلع الاسنان بالمنزل'),
    ('EGHOC-0162', 'ent_dental', 'BROKEN DENTURE REPAIR', 14520, 21780, 'اصلاح التركيبات المكسورة'),
)

CODE_CATEGORY: dict[str, str] = {c: k for c, k, *_ in PRICE_LIST_2026}
CODE_ARABIC: dict[str, str] = {c: ar for c, _k, _n, _p, _i, ar in PRICE_LIST_2026}
CODE_OFFICIAL_NAME: dict[str, str] = {c: n for c, _k, n, *_ in PRICE_LIST_2026}
EXTENDED_CODES: frozenset[str] = frozenset(c for c, k in CODE_CATEGORY.items() if k in EXTENDED_CATEGORIES)


def split_codes(code: str) -> list[str]:
    """'EGHOC-0089 + EGHOC-0103' -> ['EGHOC-0089', 'EGHOC-0103']."""
    return [p.strip().upper() for p in str(code or "").split("+") if p.strip()]


def category_key(code: str) -> str:
    """The price-list category of a (possibly combined) service code: the first code that is known decides."""
    for c in split_codes(code):
        if c in CODE_CATEGORY:
            return CODE_CATEGORY[c]
    return ""


def category_name(code_or_key: str) -> str:
    key = code_or_key if code_or_key in CATEGORY_NAMES else category_key(code_or_key)
    return CATEGORY_NAMES.get(key, "")


RADIOLOGY = "radiology"
RADIOLOGY_CODES: frozenset[str] = frozenset(c for c, k in CODE_CATEGORY.items() if k == "radiology")


def _all_in(code: str, codes: frozenset[str]) -> bool:
    parts = split_codes(code)
    return bool(parts) and all(p in codes for p in parts)


def is_extended_code(code: str) -> bool:
    """True when every part of the code is an Extended Care / Foreign Nursing item."""
    return _all_in(code, EXTENDED_CODES)


def is_radiology_code(code: str) -> bool:
    """True when every part of the code is on the price list's Radiology sheet (ultrasound, Doppler, X-ray)."""
    return _all_in(code, RADIOLOGY_CODES)


def service_for_code(code: str, current: str) -> str:
    """The service a catalogue code belongs to: Extended Care for shift / package nursing, Radiology for imaging,
    otherwise unchanged."""
    if is_extended_code(code):
        return EXTENDED
    if is_radiology_code(code):
        return RADIOLOGY
    return current


_WEEKS = (("4", ("4 WEEKS", "FOUR WEEKS", "4-WEEK")), ("2", ("2 WEEKS", "TWO WEEKS", "2-WEEK")),
          ("1", ("1 WEEK", "1-WEEK", "ONE WEEK")))


def extended_info(code: str) -> dict[str, Any]:
    """What an Extended Care item is: role, shift hours, package weeks, shifts included, staff origin, setting."""
    c = (split_codes(code) or [""])[0]
    name = CODE_OFFICIAL_NAME.get(c, "").upper()
    if not name or c not in EXTENDED_CODES:
        return {}
    if "ICU" in name:
        role = "ICU nurse"
    elif "AID" in name:
        role = "Nurse aid"
    elif "SPECIALITY" in name:
        role = "Specialty nurse"
    elif "PREMIUM" in name:
        role = "Premium nurse"
    elif "SHORT NURSE" in name:
        role = "Short nursing care"
    elif "EXTRA HOUR" in name:
        role = "Extra hour"
    else:
        role = "Nurse"
    m = re.search(r"(\d+)\s*(?:HOURS|HOUR|HRS|H)\b", name)
    hours = 2 if role == "Short nursing care" else (1 if role == "Extra hour" else (int(m.group(1)) if m else 0))
    weeks = next((int(w) for w, words in _WEEKS if any(x in name for x in words)), 0)
    origin = "Foreign" if CODE_CATEGORY.get(c) == "foreign_nursing" else "Local"
    setting = "In hospital" if "IN HOSPITAL" in name else "Home"
    label = f"{role} {hours}h" if hours and role not in ("Short nursing care", "Extra hour") else role
    plan = f"{weeks}-week package" if weeks else (
        "Single visit" if role in ("Short nursing care", "Extra hour") else "Single shift")
    return {"code": c, "role": role, "hours": hours, "weeks": weeks, "shifts": weeks * 7 if weeks else 1,
            "origin": origin, "setting": setting, "label": label, "plan": plan}


def catalogue_fields(code: str, service_type: str) -> dict[str, Any]:
    """Extra catalogue columns for one code: category, Arabic name and (for shift nursing) the extended service."""
    c = str(code or "").strip().upper()
    return {"category": CODE_CATEGORY.get(c, ""), "arabic_name": CODE_ARABIC.get(c, ""),
            "service_type": service_for_code(c, service_type)}


# ---- one-time moves of existing records to the service their price-list sheet belongs to ------------------------
# (settings flag, target service, test for a code, audit note, starred codes to seed when the service has none)
MOVES: tuple[tuple[str, str, Any, str, tuple[str, ...]], ...] = (
    ("svc_extended_v1", EXTENDED, is_extended_code, "Extended Care made its own service",
     ("EGHOC-0093", "EGHOC-0083", "EGHOC-0085", "EGHOC-0051", "EGHOC-0059")),
    ("svc_radiology_v1", RADIOLOGY, is_radiology_code, "Radiology sheet codes moved to the Radiology service",
     ("EGHOC-0155", "EGHOC-0154", "EGHOC-0133", "EGHOC-0136")),
)


def _pending(conn: sqlite3.Connection, target: str, test: Any) -> tuple[list[int], list[str], list[int]]:
    visits = [int(r[0]) for r in conn.execute("SELECT id, service_code FROM clinical_visits WHERE service_type <> ?",
                                              (target,)) if test(r[1])]
    by_req: dict[str, list[str]] = {}
    for rid, code in conn.execute("SELECT i.request_id, i.service_code FROM hc_request_items i "
                                  "JOIN hc_requests r ON r.id = i.request_id WHERE r.service_type <> ?", (target,)):
        by_req.setdefault(str(rid), []).append(str(code or ""))
    reqs = {rid for rid, codes in by_req.items() if codes and all(test(c) for c in codes)}
    for i in range(0, len(visits), 500):          # a request whose visit moved goes with it
        chunk = visits[i:i + 500]
        reqs |= {str(r[0]) for r in conn.execute(
            f"SELECT id FROM hc_requests WHERE service_type <> ? AND visit_id IN ({','.join('?' * len(chunk))})",
            (target, *chunk))}
    prelist = [int(r[0]) for r in conn.execute(
        "SELECT id, service_code FROM hc_service_prelist WHERE service_type <> ? AND COALESCE(bundle_name, '') = ''",
        (target,)) if test(r[1])]
    return visits, sorted(reqs), prelist


def migrate_service_moves(backup: bool = True) -> dict[str, Any]:
    """Run every move not done yet (each once). One encrypted backup first when any record changes; audited."""
    import time

    import db_core
    conn = db_core.get_connection()
    try:
        done = {r[0] for r in conn.execute("SELECT key FROM clinical_settings")}
        todo = [(m, _pending(conn, m[1], m[2])) for m in MOVES if m[0] not in done]
    finally:
        conn.close()
    out: dict[str, Any] = {"backup": "", "skipped": not todo}
    for m in MOVES:
        out[m[1]] = {"visits": 0, "requests": 0}
    if not todo:
        return out
    if backup and any(v or r for _m, (v, r, _p) in todo):
        out["backup"] = db_core.backup_database(reason="pre_service_move")["filename"]   # no backup, no change
    conn = db_core.get_connection()
    try:
        with conn:
            for (flag, target, _test, note, stars), (visits, reqs, prelist) in todo:
                for table, ids in (("clinical_visits", list(visits)), ("hc_requests", list(reqs))):
                    for i in range(0, len(ids), 500):
                        chunk = ids[i:i + 500]
                        conn.execute(f"UPDATE {table} SET service_type = ? WHERE id IN ({','.join('?' * len(chunk))})",
                                     (target, *chunk))
                for pid in prelist:
                    conn.execute("UPDATE hc_service_prelist SET service_type = ? WHERE id = ?", (target, pid))
                have = {r[0] for r in conn.execute("SELECT service_code FROM hc_service_prelist WHERE service_type = ? "
                                                   "AND is_starred = 1", (target,))}
                if not have & set(stars):
                    for code in stars:
                        conn.execute("INSERT INTO hc_service_prelist (service_type, service_code, is_starred, "
                                     "bundle_name, created_at) VALUES (?, ?, 1, '', ?)", (target, code, time.time()))
                if visits or reqs:
                    db_core.log_audit_event(
                        conn, "service", target, "reclassify",
                        new_value={"visits": len(visits), "requests": len(reqs), "backup": out["backup"]},
                        note=f"{note}: {len(visits)} visit(s) and {len(reqs)} request(s) moved "
                             f"(backup {out['backup'] or 'not needed'})")
                conn.execute("INSERT OR REPLACE INTO clinical_settings (key, value) VALUES (?, '1')", (flag,))
                out[target] = {"visits": len(visits), "requests": len(reqs)}
    finally:
        conn.close()
    return out


def migrate_extended_service(backup: bool = True) -> dict[str, Any]:
    """Kept for callers of the first version: runs all moves, reports the Extended Care part."""
    res = migrate_service_moves(backup=backup)
    return {**res[EXTENDED], "backup": res["backup"], "skipped": res["skipped"]}
