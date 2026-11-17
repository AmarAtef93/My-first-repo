"""Arabic strings for the SOP and route-map tabs (merged into i18n.AR)."""

from __future__ import annotations

import json
import os

EXTRA: dict[str, str] = {
    # ---- SOP tab ---------------------------------------------------------------------------
    "Clinical SOP": "الإجراءات الإكلينيكية (SOP)", "Route map": "خريطة المسارات",
    "Steps": "الخطوات", "Minutes": "الدقائق", "Minutes inside hospital": "دقائق داخل المستشفى",
    "Minutes outside hospital": "دقائق خارج المستشفى", "Safety-goal steps": "خطوات أهداف السلامة",
    "Most frequent role": "الدور الأكثر تكرارًا", "Filter steps by name, role or code": "تصفية الخطوات بالاسم أو الدور أو الكود",
    "All care settings": "كل أماكن الرعاية", "Hospital hub": "مركز المستشفى", "Patient home / field": "منزل المريض / الميدان",
    "Assigned role": "الدور المسؤول", "Care setting": "مكان الرعاية", "Safety flag": "علامة السلامة",
    "Clinical protocol and action": "البروتوكول الإكلينيكي والإجراء", "No steps match the filter.": "لا توجد خطوات مطابقة.",
    "Log a session from this SOP": "تسجيل جلسة من هذا الإجراء", "Safety goal": "هدف سلامة", "Standard": "قياسي",
    # pathway names
    "Routine Nursing & Wound": "التمريض الروتيني والجروح", "Physiotherapy & Rehab": "العلاج الطبيعي والتأهيل",
    "Physician Home Visit": "زيارة الطبيب المنزلية", "Diagnostic Lab Sampling": "سحب عينات المعمل",
    "Emergency & Mobile ICU": "الطوارئ والعناية المتنقلة", "Master Blueprint": "المخطط الرئيسي",
    "Routine Nursing Care & Wound Visit": "الرعاية التمريضية الروتينية وزيارة العناية بالجروح",
    "Home Physiotherapy & Rehabilitation": "العلاج الطبيعي والتأهيل المنزلي",
    "Doctor Home Visit & Clinical Exam": "زيارة الطبيب المنزلية والفحص الإكلينيكي",
    "Diagnostic Lab Sampling & Phlebotomy": "سحب العينات المعملية وأخذ الدم",
    "Emergency Patient Triage & Red-Flag Hospital Escalation": "فرز مرضى الطوارئ والتصعيد للمستشفى عند العلامات الحمراء",
    "Master Home Care Clinical Protocols": "البروتوكولات الإكلينيكية الرئيسية للرعاية المنزلية",
    # roles
    "Billing Officer": "مسؤول الفوترة", "Biomedical / Nurse": "الهندسة الطبية / ممرض", "Call Center Agent": "موظف مركز الاتصال",
    "Driver & Mobile Team": "السائق وفريق الانتقال", "Field Nurse": "ممرض ميداني", "Finance Controller": "مراقب مالي",
    "Fleet / Transport Coordinator": "منسق الأسطول والنقل", "HC Nursing Supervisor": "مشرف تمريض الرعاية المنزلية",
    "Head Nurse": "رئيس التمريض", "Home Care Coordinator": "منسق الرعاية المنزلية", "Home Care Doctor": "طبيب الرعاية المنزلية",
    "Home Care Scheduler": "منسق جداول الرعاية المنزلية", "Hospital Receptionist": "موظف استقبال المستشفى",
    "Hospital Security Officer": "ضابط أمن المستشفى", "House Supervisor": "المشرف المناوب", "Medical Secretary": "سكرتير طبي",
    "Medical Staff Scheduler": "منسق جداول الكادر الطبي", "OPD Manager": "مدير العيادات الخارجية",
    "Payroll / HR Officer": "مسؤول الرواتب / الموارد البشرية", "Physiotherapy Specialist": "أخصائي العلاج الطبيعي",
    "Quality / MRD Registrar": "مسجل الجودة / السجلات الطبية", "Store Keeper (ER/ICU Depot)": "أمين مخزن (الطوارئ/العناية المركزة)",
    "TeleSales Specialist": "أخصائي المبيعات الهاتفية", "Triage Officer": "مسؤول الفرز",
    # ---- Route map tab ---------------------------------------------------------------------
    "Base (hospital or dispatch hub)": "نقطة الانطلاق (المستشفى أو مركز التوزيع)", "Add a visit stop": "إضافة محطة زيارة",
    "Add stop": "إضافة محطة", "Stops in visiting order": "المحطات بترتيب الزيارة", "Stops": "المحطات", "Stop": "المحطة",
    "Add stops, or click districts on the map.": "أضف محطات أو انقر على الأحياء في الخريطة.",
    "Add at least one stop to see the route.": "أضف محطة واحدة على الأقل لعرض المسار.",
    "Move up": "نقل لأعلى", "Move down": "نقل لأسفل", "Remove": "إزالة", "Clear stops": "مسح المحطات",
    "Round trip (return to base)": "ذهاب وعودة (العودة لنقطة الانطلاق)", "Sort shortest route": "ترتيب أقصر مسار",
    "Distance model": "نموذج حساب المسافة", "Average speed (km/h)": "متوسط السرعة (كم/س)",
    "Road: Alexandria corridor (offline)": "طريق: ممر الإسكندرية (بدون إنترنت)", "Road: OSRM (needs internet)": "طريق: OSRM (يحتاج إنترنت)",
    "Street grid (Manhattan)": "شبكة الشوارع (مانهاتن)", "Straight line (Haversine)": "خط مستقيم (هافرساين)",
    "Straight line (flat)": "خط مستقيم (مسطح)", "Show district names": "إظهار أسماء الأحياء",
    "Total distance (km)": "إجمالي المسافة (كم)", "Estimated travel time (min)": "زمن الانتقال المقدّر (دقيقة)",
    "Leg": "المرحلة", "Distance (km)": "المسافة (كم)", "Basis": "الأساس", "From": "من", "To": "إلى",
    "Alexandria corridor model": "نموذج ممر الإسكندرية", "OSRM road network": "شبكة طرق OSRM",
    "Alexandria corridor model (offline fallback)": "نموذج ممر الإسكندرية (بديل بدون إنترنت)",
    "Street-grid estimate": "تقدير شبكة الشوارع", "Straight line (globe)": "خط مستقيم (على الكرة الأرضية)",
    "Asking OSRM for road routes…": "جارٍ طلب مسارات الطرق من OSRM…",
    "OSRM was not reachable: used the offline Alexandria corridor model.": "تعذّر الوصول إلى OSRM: تم استخدام نموذج ممر الإسكندرية.",
    "Click to add as a stop": "انقر للإضافة كمحطة", "Could not plan the route": "تعذّر تخطيط المسار",
    "Add at least one stop first.": "أضف محطة واحدة على الأقل أولًا.",
    # districts and hubs
    "Alex West (Saudi German Hospital)": "غرب الإسكندرية (المستشفى السعودي الألماني)", "Alex West": "غرب الإسكندرية",
    "Smouha": "سموحة", "Sidi Gaber": "سيدي جابر", "Kafr Abdo": "كفر عبده", "Rushdy": "رشدي", "Stanley": "ستانلي",
    "Saba Pasha": "سابا باشا", "Gleem": "جليم", "San Stefano": "سان ستيفانو", "Louran": "لوران", "Victoria": "فيكتوريا",
    "Sidi Bishr": "سيدي بشر", "Miami": "ميامي", "Mandara": "المندرة", "Montaza": "المنتزه", "Abu Qir": "أبو قير",
    "Cleopatra": "كليوباترا", "Sporting": "سبورتنج", "Ibrahimia": "الإبراهيمية", "Camp Caesar": "كامب شيزار",
    "Shatby": "الشاطبي", "Azarita": "الأزاريطة", "Raml Station": "محطة الرمل", "Mansheya": "المنشية",
    "Bahary / Anfoushi": "بحري / الأنفوشي", "Moharam Bek": "محرم بك", "Karmouz": "كرموز", "Wardian / Mex": "الوردية / مكس",
    "Agami / Bitash": "العجمي / البيطاش", "Borg El Arab": "برج العرب",
    "Saudi German Hospital – Alex West": "المستشفى السعودي الألماني – غرب الإسكندرية",
    "Azarita Medical Campus Hub": "مجمع الأزاريطة الطبي", "Shatby Hospital Hub": "مركز مستشفى الشاطبي",
    "Raml Station Medical Center": "مركز محطة الرمل الطبي", "Moharam Bek Hospital Hub": "مركز مستشفى محرم بك",
    "Louran Hospital Hub": "مركز مستشفى لوران", "Miami East Medical Hub": "مركز ميامي الطبي (شرق)",
    "Agami West Medical Hub": "مركز العجمي الطبي (غرب)",
    # patient merge hub
    "All patients": "كل المرضى", "With completed visits": "لديهم زيارات مكتملة", "With intake requests": "لديهم طلبات",
    "WhatsApp / temporary PINs": "أرقام واتساب / مؤقتة", "Possible duplicates": "تكرار محتمل", "Flags": "علامات",
    "Possible duplicate": "تكرار محتمل", "Temporary PIN": "رقم مؤقت", "Merge selected…": "دمج المحدد…",
    "Keep": "إبقاء", "Merge and delete": "دمج وحذف", "Merge": "دمج", "Merge patients": "دمج المرضى",
    "Patient to keep": "المريض المراد إبقاؤه", "Select patients": "اختر مرضى",
    "Select two or more patients to merge.": "اختر مريضين أو أكثر للدمج.", "Merge complete": "اكتمل الدمج",
    "Merge failed": "فشل الدمج", "Visits": "الزيارات", "Requests": "الطلبات",
    "The record you keep stays; the others are merged into it and then deleted. Their visits and requests move to the kept patient, and a missing phone, district, Arabic name or session target is filled in from them. A backup is made first.":
        "يبقى السجل الذي تختاره، وتُدمج السجلات الأخرى فيه ثم تُحذف. تنتقل زياراتها وطلباتها إلى المريض المُبقى، ويُستكمل منها أي هاتف أو منطقة أو اسم عربي أو هدف جلسات ناقص. تُؤخذ نسخة احتياطية أولًا.",
    # dashboard filters and breakdowns
    "Period": "الفترة", "Today": "اليوم", "This week": "هذا الأسبوع", "This month": "هذا الشهر",
    "Last 30 days": "آخر 30 يومًا", "Last 90 days": "آخر 90 يومًا", "This year": "هذه السنة", "All time": "كل الفترات",
    "Custom range": "نطاق مخصص", "to": "إلى", "All clinicians": "كل الأخصائيين", "Reset filters": "إعادة ضبط التصفية",
    "Visits over time": "الزيارات عبر الزمن", "Visits per day": "الزيارات يوميًا", "Visits per week": "الزيارات أسبوعيًا",
    "Visits per month": "الزيارات شهريًا", "Visits in period": "زيارات الفترة",
    "Billed in period (EGP)": "المفوتر في الفترة (ج.م)", "Unpaid in period (EGP)": "غير المسدد في الفترة (ج.م)",
    "By clinician": "حسب الأخصائي", "By payment": "حسب طريقة الدفع", "Paid": "المسدد", "Breakdown": "التفاصيل",
    "No visits in this period.": "لا توجد زيارات في هذه الفترة.",
    "Admin": "مسؤول",
    "No data.": "لا توجد بيانات.", "Printed": "تاريخ الطباعة", "Unassigned Home Care Nurse (Pending Roster)": "ممرض رعاية منزلية غير معيّن (بانتظار الجدول)",
    "Hospital PIN": "رقم المريض بالمستشفى",
    "Mobile": "الموبايل",
    "First visit": "أول زيارة",
    "Last visit": "آخر زيارة",
    "Recent visits": "أحدث الزيارات",
    "Staff ID": "رقم الموظف",
    "Section": "الوحدة",
    "Patients seen": "المرضى الذين زارهم",
    "Open requests": "الطلبات المفتوحة",
    "Clinicians": "الأخصائيون",
    "Most active clinicians": "الأخصائيون الأكثر نشاطًا",
    "Most active patients": "المرضى الأكثر زيارات",
    "Recent requests": "أحدث الطلبات",
    "Receipt number": "رقم الإيصال",
    "Dates": "التواريخ",
    "Warning": "تنبيه",
    "This receipt number is used by more than one patient": "رقم الإيصال هذا مستخدم لأكثر من مريض",
    "Visits on this receipt": "الزيارات على هذا الإيصال",
    "Requests on this receipt": "الطلبات على هذا الإيصال",
    "Requested for": "مطلوب لتاريخ",
    "Not done reason": "سبب عدم الإتمام",
    "Not done at stage": "مرحلة عدم الإتمام",
    "Not done note": "ملاحظة عدم الإتمام",
    "Items": "البنود",
    "History": "السجل",
    "Event": "الحدث",
    "Close": "إغلاق",
    "Click to see details": "انقر لعرض التفاصيل",
    "Patient record not found": "لم يُعثر على سجل المريض",
    "Staff record not found": "لم يُعثر على سجل الموظف",
    "Request not found": "لم يُعثر على الطلب",
    "Not assigned": "غير معيّن",
    "Nothing to show.": "لا شيء لعرضه.", "Fit map": "ملاءمة الخريطة", "Click to select, double-click to remove": "انقر للتحديد، وانقر مرتين للإزالة",
    "Scroll to zoom, drag to move the map": "مرّر للتكبير، واسحب لتحريك الخريطة", "Collapse or expand the side panel (Ctrl+B)": "طيّ اللوحة الجانبية أو توسيعها (Ctrl+B)",
    "Expand the side panel (Ctrl+B)": "توسيع اللوحة الجانبية (Ctrl+B)", "Collapse the side panel (Ctrl+B)": "طيّ اللوحة الجانبية (Ctrl+B)", "Users": "المستخدمون", "Add user": "إضافة مستخدم", "Edit user": "تعديل مستخدم",
    "Add user…": "إضافة مستخدم…", "Edit user…": "تعديل مستخدم…", "Reset password…": "إعادة تعيين كلمة المرور…",
    "Deactivate / activate": "إيقاف / تفعيل", "Username *": "اسم المستخدم *", "Full name": "الاسم الكامل", "Role": "الدور",
    "Account is active": "الحساب نشط", "Temporary password *": "كلمة مرور مؤقتة *", "Confirm password *": "تأكيد كلمة المرور *",
    "Username": "اسم المستخدم", "Password": "كلمة المرور", "Status": "الحالة", "Active": "نشط", "Disabled": "معطّل", "Locked": "مقفل",
    "Must change at sign-in": "يجب تغييرها عند الدخول", "Set": "معيّنة", "No user accounts yet.": "لا توجد حسابات بعد.",
    "Coordinator": "منسق", "Clinician": "أخصائي", "Read-only": "للقراءة فقط", "Reset password": "إعادة تعيين كلمة المرور",
    "Password reset": "تمت إعادة التعيين", "Passwords differ": "كلمتا المرور مختلفتان", "The two passwords do not match.": "كلمتا المرور غير متطابقتين.",
    "Could not save user": "تعذّر حفظ المستخدم", "Administrators only": "للمسؤولين فقط",
    "Could not reset the password": "تعذّرت إعادة تعيين كلمة المرور", "Could not change the account": "تعذّر تغيير الحساب",
    "Passwords need at least 10 characters with letters and numbers. The person chooses their own password the first time they sign in.":
        "تتطلب كلمات المرور 10 أحرف على الأقل مع حروف وأرقام. يختار الشخص كلمة مروره بنفسه عند أول دخول.",
    "Use “Reset password” in the list to set a new temporary password.": "استخدم «إعادة تعيين كلمة المرور» في القائمة لتعيين كلمة مؤقتة جديدة.",
    "Accounts become active when sign-in is turned on. Sign-in is currently switched off, so everyone uses the built-in administrator.":
        "تُفعَّل الحسابات عند تشغيل تسجيل الدخول. تسجيل الدخول متوقف حاليًا، لذا يستخدم الجميع حساب المسؤول المدمج.",
    "Only administrators see this page.": "هذه الصفحة للمسؤولين فقط.",
    "The new password is temporary: the person must choose their own at next sign-in.": "كلمة المرور الجديدة مؤقتة: على الشخص اختيار كلمته بنفسه عند الدخول التالي.", "Summary": "الملخص", "Collection rate": "نسبة التحصيل", "Average per visit (EGP)": "المتوسط للزيارة (ج.م)",
    "Patients served": "المرضى المخدومون", "Best period": "أفضل فترة", "Share of billed": "النسبة من المفوتر",
    "Share of paid": "النسبة من المسدد", "By clinician (top 15)": "حسب الأخصائي (الأعلى 15)",
    "Top patients by billed amount": "أعلى المرضى حسب المبلغ المفوتر", "By day": "حسب اليوم", "By week": "حسب الأسبوع",
    "By month": "حسب الشهر", "Week starting": "أسبوع يبدأ", "Month": "الشهر", "Day": "اليوم", "Period": "الفترة",
    "Billed over time (EGP)": "المفوتر عبر الزمن (ج.م)", "Value not realised (EGP)": "قيمة غير محققة (ج.م)",
    "Clinician": "الأخصائي", "Not Done": "لم يتم", "Not-done requests": "طلبات لم تتم", "Share of all requests": "نسبة من كل الطلبات",
    "Value not realised (EGP)": "قيمة غير محققة (ج.م)", "Most common reason": "السبب الأكثر شيوعًا",
    "All reason types": "كل أنواع الأسباب", "Search by PIN, name, mobile, reason or request": "ابحث بالرقم الطبي أو الاسم أو الموبايل أو السبب أو الطلب",
    "Requested": "تاريخ الطلب", "Stage": "المرحلة", "Reasons summary": "ملخص الأسباب", "No reasons recorded.": "لا توجد أسباب مسجلة.",
    "No not-done requests for this selection.": "لا توجد طلبات لم تتم لهذا الاختيار.", "Not recorded": "غير مسجل",
    "Not done in period": "لم تتم في الفترة", "Nothing was marked not done in this period.": "لم يُحدَّد شيء كغير مكتمل في هذه الفترة.",
    "Administrative": "إداري", "Clinical": "طبي", "Financial": "مالي", "Operational": "تشغيلي", "Patient-side": "من جهة المريض",
    "Search by PIN, name, mobile, receipt or clinician": "ابحث بالرقم الطبي أو الاسم أو الموبايل أو الإيصال أو الأخصائي",
    "Value (EGP)": "القيمة (ج.م)", "Share": "النسبة", "Type": "النوع", "All departments": "كل الأقسام", "No staff records match.": "لا توجد سجلات مطابقة.", "Type PIN, patient name or mobile": "اكتب الرقم الطبي أو اسم المريض أو رقم الموبايل",
    "Filter by PIN, name or mobile": "تصفية بالرقم الطبي أو الاسم أو الموبايل", "Phone *": "الهاتف *", "Leave empty if the patient has no PIN yet": "اتركه فارغًا إن لم يكن للمريض رقم طبي بعد",
    "A hospital PIN is not needed to register a patient, but it is required before a visit can be marked Done.":
        "لا حاجة للرقم الطبي لتسجيل المريض، لكنه مطلوب قبل تحديد أي زيارة كمكتملة.",
    "Name and phone are required.": "الاسم والهاتف مطلوبان.", "Phone number": "رقم الهاتف",
    "Enter a valid phone number (at least 7 digits).": "أدخل رقم هاتف صحيحًا (7 أرقام على الأقل).", "Not specified": "غير محدد", "Other Alexandria": "الإسكندرية (أخرى)", "East Coast": "الساحل الشرقي", "Back": "رجوع", "Return to the previous range": "العودة إلى النطاق السابق",
    "Click a bar to zoom into that period": "انقر على عمود للتكبير على تلك الفترة",
    "Billed per day (EGP)": "المفوتر يوميًا (ج.م)", "Billed per week (EGP)": "المفوتر أسبوعيًا (ج.م)",
    "Billed per month (EGP)": "المفوتر شهريًا (ج.م)", "Billed (EGP)": "المفوتر (ج.م)",
    "Open Requests": "فتح الطلبات", "Open Arrangement": "فتح الجدولة", "Show the overdue visits": "عرض الزيارات المتأخرة",
    "Open Completed Visits": "فتح الزيارات المكتملة", "Open the revenue report for this period": "فتح تقرير الإيرادات لهذه الفترة",
    "Open unpaid balances": "فتح الأرصدة غير المسددة", "Show every pending request": "عرض كل الطلبات المعلقة",
    "Show only urgent requests (click again to show all)": "عرض الطلبات العاجلة فقط (انقر مرة أخرى لعرض الكل)",
    # reports
    "Visit route plan": "خطة مسار الزيارات", "Planning estimate, not live traffic.": "تقدير تخطيطي وليس حركة مرور مباشرة.",
}

# Pathway descriptions use arrows; they are matched against the JSON so the English text is never retyped here.
_DESCRIPTIONS_AR = {
    "routine_visit": "رحلة التمريض المعتادة: الاستقبال ← المشرف المناوب ← مخزن الطوارئ/العناية المركزة وتصريح الخروج ← رعاية الجروح/المحاليل بجوار المريض ← فوترة المستهلكات والحافز",
    "physiotherapy": "باقات التأهيل: التحويل الداخلي/الخارجي ← زيارة التقييم ← عرض سعر الباقة والجدولة من منسق العلاج الطبيعي ← جلسات العلاج بالمنزل ← صرف الحافز",
    "doctor_visit": "استشارة الطبيب المنزلية: الاستقبال ← موافقة مدير العيادات الخارجية ← استعارة الأجهزة من الهندسة الطبية/الأصول الثابتة ← مخزن الطوارئ/العناية المركزة ← الفحص الإكلينيكي ← الفوترة والحافز",
    "lab_sampling": "سحب الدم والفحوصات بالمنزل: طلب الفحوصات عبر واتساب ← التسعير النقدي أو موافقة مكتب التأمين المسبقة ← اختيار الأنابيب ← سحب الدم بالمنزل ← تسليم المعمل",
    "emergency_transfer": "بديل الفرز عند العلامات الحمراء: اكتشاف الأعراض العاجلة ← التحقق من توفر الإسعاف/السيارة المتنقلة ← بوابة الحالة الحرجة ← تثبيت الحالة والنقل لقسم الطوارئ",
    "all_combined": "المخطط الرئيسي الكامل: كل قنوات الاستقبال، وفروع الطوارئ وإعادة الجدولة والعيادات الخارجية، واستعارة الأجهزة، ومخازن الطوارئ/العناية المركزة، ومكتب موافقات المعمل، وباقات العلاج الطبيعي، والرعاية الإكلينيكية والفوترة",
}


def pathway_descriptions() -> dict[str, str]:
    """English description -> Arabic, read from the pathway data file."""
    from app_paths import BUNDLE_DIR
    out: dict[str, str] = {}
    for base in (os.path.join(BUNDLE_DIR, "native_ui", "assets"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")):
        path = os.path.join(base, "sop_pathways.json")
        if os.path.exists(path) and not out:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            for key, ar in _DESCRIPTIONS_AR.items():
                if key in data and data[key].get("description"):
                    out[data[key]["description"]] = ar
    return out
