"""Arabic / English interface language (with right-to-left layout).

Design
------
Screens are written with plain English strings. `tr()` looks a string up in an exact-match
dictionary first, then in a list of templates for text built from counts and names
(e.g. "Overdue ({})"). Strings with no entry (patient names, receipt numbers, staff names,
anything that is data) are returned unchanged.

Widgets remember the English source of every text they show, so switching the language back
and forth is lossless. `install_hooks()` patches the common Qt setters (setText, setPlaceholderText,
setTabText, showMessage ...) so dynamic text is translated as it is set, and `apply(root)`
re-translates a whole widget tree after a language switch or when a dialog is created.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

LANG = "en"
SUPPORTED = ("en", "ar")

# ---------------------------------------------------------------------------------------------
# Exact strings
# ---------------------------------------------------------------------------------------------
AR: dict[str, str] = {
    # shell
    "Home Care Portal": "بوابة الرعاية المنزلية",
    "Home Care Portal — Saudi German Hospital": "بوابة الرعاية المنزلية — المستشفى السعودي الألماني",
    "Saudi German Hospital Alexandria": "المستشفى السعودي الألماني بالإسكندرية",
    "Saudi German Hospital — Alexandria": "المستشفى السعودي الألماني — الإسكندرية",
    "Home Care Department": "قسم الرعاية المنزلية",
    "Local administrator": "المسؤول المحلي",
    "Ready": "جاهز",
    "Dashboard": "لوحة المعلومات",
    "Requests": "الطلبات",
    "Arrangement": "الجدولة",
    "Completed Visits": "الزيارات المكتملة",
    "Patients": "المرضى",
    "Reports": "التقارير",
    "Settings && Tools": "الإعدادات والأدوات",
    "Settings & Tools": "الإعدادات والأدوات",
    "Language": "اللغة",
    # domain vocabulary
    "Cash": "نقدي", "Visa": "فيزا", "Insurance": "تأمين", "Company": "شركة", "Transfer": "تحويل",
    "OFFLINE-VERIFIED": "موثّق خارج النظام",
    "Call Center": "مركز الاتصال", "Phone": "الهاتف", "Walk-in": "حضور مباشر", "WhatsApp": "واتساب",
    "Doctor Referral": "تحويل من طبيب", "Email": "البريد الإلكتروني",
    "Physical Therapy": "العلاج الطبيعي", "Nursing Services": "الخدمات التمريضية",
    "Physician Visits": "زيارات الأطباء", "Lab & Diagnostics": "المعمل والتشخيص",
    "Radiology & Imaging": "الأشعة والتصوير", "Emergency Transfer": "نقل الطوارئ",
    "Routine": "عادي", "Urgent": "عاجل", "Unassigned": "غير مُسنَد", "— Unassigned —": "— غير مُسنَد —",
    "Settled (Paid in Full)": "مسدَّد بالكامل",
    "Duplicate request": "طلب مكرر", "Wrong / incomplete data": "بيانات خاطئة أو ناقصة",
    "Requested service not offered": "الخدمة المطلوبة غير متاحة", "Other (note required)": "أخرى (الملاحظة مطلوبة)",
    "Patient admitted to hospital": "تم تنويم المريض بالمستشفى",
    "Patient condition changed (needs ER)": "تغيّرت حالة المريض (يحتاج الطوارئ)",
    "Patient deceased": "وفاة المريض",
    "Not clinically indicated / doctor declined": "غير مطلوب طبيًا / رفض الطبيب",
    "Price not accepted": "السعر غير مقبول", "Insurance / approval rejected": "رفض التأمين أو الموافقة",
    "Outstanding unpaid balance": "رصيد غير مسدد",
    "No staff available": "لا يوجد كادر متاح", "Out of coverage area": "خارج نطاق التغطية",
    "Transport unavailable": "المواصلات غير متاحة", "Consumables / equipment unavailable": "المستلزمات أو الأجهزة غير متاحة",
    "Weather or traffic delay": "تأخير بسبب الطقس أو المرور",
    "Patient cancelled": "ألغى المريض", "Patient unreachable (no answer)": "تعذر الوصول للمريض (لا يرد)",
    "Patient not at home": "المريض ليس في المنزل", "Patient refused service": "رفض المريض الخدمة",
    "Family postponed": "أجّلت الأسرة",
    # common words / columns
    "Save": "حفظ", "Cancel": "إلغاء", "OK": "موافق", "Confirm": "تأكيد", "Delete": "حذف", "Edit": "تعديل",
    "Clear": "مسح", "Refresh": "تحديث", "Search": "بحث", "Print": "طباعة", "Add": "إضافة", "Restore": "استعادة",
    "All": "الكل", "Total": "الإجمالي", "Done": "تم", "Date": "التاريخ", "Time": "الوقت", "Status": "الحالة",
    "Name": "الاسم", "PIN": "الرقم الطبي", "Patient": "المريض", "Patient *": "المريض *", "Service": "الخدمة",
    "Service *": "الخدمة *", "Clinician": "الأخصائي", "Visit date": "تاريخ الزيارة", "Receipt #": "رقم الإيصال",
    "Payment": "الدفع", "Notes": "ملاحظات", "Amount": "المبلغ", "Request": "الطلب", "Received": "تاريخ الاستلام",
    "Priority": "الأولوية", "Channel": "قناة الاستلام", "Caller": "المتصل", "Visits": "الزيارات",
    "Sessions": "الجلسات", "Remaining": "المتبقي", "Package": "الباقة", "Packages": "الباقات",
    "District": "المنطقة", "Position": "الوظيفة", "Department": "القسم", "Created": "تاريخ الإنشاء",
    "Reason": "السبب", "Type": "النوع", "Size": "الحجم", "File": "الملف", "Issue": "المشكلة",
    "Severity": "الخطورة", "Detail": "التفاصيل", "When": "الوقت", "Record": "السجل", "Action": "الإجراء",
    "Note": "ملاحظة", "User": "المستخدم", "Visit": "الزيارة", "Left": "المتبقي", "Code": "الكود",
    "Qty": "الكمية", "Finding": "الملاحظة", "Where": "الموضع", "What happens": "ما سيحدث",
    "Record type": "نوع السجل", "Record id": "رقم السجل", "Old value": "القيمة القديمة", "New value": "القيمة الجديدة",
    "Version": "الإصدار", "Data folder": "مجلد البيانات", "Database": "قاعدة البيانات", "Records": "السجلات",
    "Sign-in": "تسجيل الدخول", "Required": "مطلوب", "Encrypted": "مشفّر", "Legacy": "قديم",
    "Unpaid": "غير مسدد", "Overdue": "متأخرة", "Revenue": "الإيرادات", "Billed": "المفوتر",
    "Was due": "كان مستحقًا", "Visits this month": "زيارات هذا الشهر", "Choose a patient": "اختر مريضًا",
    "From": "من", "Updated": "تم التحديث", "Unknown error": "خطأ غير معروف",
    # requests screen
    "Log incoming request": "تسجيل طلب وارد", "Services and tariff": "الخدمات والتسعير",
    "Queue (awaiting arrangement)": "قائمة الانتظار (بانتظار الجدولة)", "Urgent / VIP": "عاجل / كبار الشخصيات",
    "Type PIN or patient name": "اكتب الرقم الطبي أو اسم المريض", "New patient": "مريض جديد",
    "Requested date": "التاريخ المطلوب", "Filter services by code or name": "تصفية الخدمات بالكود أو الاسم",
    "Price (EGP)": "السعر (ج.م)", "Discount": "الخصم", "Discount reason (required with a discount)": "سبب الخصم (مطلوب عند وجود خصم)",
    "Save to queue": "حفظ في القائمة", "Send to arrangement": "إرسال للجدولة", "Filter queue": "تصفية القائمة",
    "No pending requests.": "لا توجد طلبات معلقة.", "Pending intake": "طلبات بانتظار المعالجة",
    "Pending value (EGP)": "القيمة المعلقة (ج.م)", "In arrangement": "قيد الجدولة", "Urgent": "عاجل",
    "Patient required": "المريض مطلوب", "Choose an existing patient, or add a new one first.": "اختر مريضًا موجودًا أو أضف مريضًا جديدًا أولًا.",
    "No services": "لا توجد خدمات", "Tick at least one service.": "اختر خدمة واحدة على الأقل.",
    "Discount reason": "سبب الخصم", "Enter a reason for the discount.": "أدخل سبب الخصم.",
    "Could not save request": "تعذّر حفظ الطلب", "Select one or more requests in the queue.": "اختر طلبًا واحدًا أو أكثر من القائمة.",
    "Some requests were not moved": "لم يتم نقل بعض الطلبات",
    # arrangement
    "No clinician": "بدون أخصائي", "Missing receipt": "بدون إيصال", "Ready for Done": "جاهز للإنجاز", "Legacy rows": "سجلات قديمة",
    "All services": "كل الخدمات", "Search patient, PIN, receipt, clinician": "ابحث بالمريض أو الرقم الطبي أو الإيصال أو الأخصائي",
    "No requests in arrangement.": "لا توجد طلبات قيد الجدولة.", "Mark done": "تحديد كمكتمل", "Not done": "لم يتم",
    "Assign clinician": "تعيين أخصائي", "Set date": "تحديد التاريخ", "Set payment": "تحديد الدفع",
    "Delete requests": "حذف الطلبات", "Nothing selected": "لم يتم اختيار شيء", "Select one or more rows first.": "اختر صفًا واحدًا أو أكثر أولًا.",
    "Select a row first.": "اختر صفًا أولًا.", "Not everything could be completed": "لم يكتمل كل شيء",
    "Update failed": "فشل التحديث", "Could not update": "تعذّر التحديث", "  (duplicate)": "  (مكرر)",
    "Payment method": "طريقة الدفع", "Total (EGP)": "الإجمالي (ج.م)", "Could not save": "تعذّر الحفظ",
    # completed
    "Export to Excel": "تصدير إلى إكسل", "Done visits": "الزيارات المكتملة", "No visits to show.": "لا توجد زيارات للعرض.",
    "Reopen to arrangement": "إعادة فتح للجدولة", "Excel workbook (*.xlsx)": "ملف إكسل (*.xlsx)",
    "Nothing to export": "لا يوجد ما يُصدَّر", "There are no visits in the current view.": "لا توجد زيارات في العرض الحالي.",
    "Not-done reason": "سبب عدم الإتمام", "Export failed": "فشل التصدير", "Could not reopen": "تعذّرت إعادة الفتح",
    # patients
    "Search by name, Arabic name, PIN or phone": "ابحث بالاسم أو الاسم العربي أو الرقم الطبي أو الهاتف",
    "No patients yet. Use “New patient”.": "لا يوجد مرضى بعد. استخدم «مريض جديد».", "Select a patient first.": "اختر مريضًا أولًا.",
    "Billed (EGP)": "المفوتر (ج.م)", "Arabic name": "الاسم بالعربية", "PIN *": "الرقم الطبي *", "Name *": "الاسم *",
    "Target sessions": "عدد الجلسات المستهدف", "Edit patient": "تعديل مريض", "Missing data": "بيانات ناقصة",
    "PIN and name are required.": "الرقم الطبي والاسم مطلوبان.", "Could not save patient": "تعذّر حفظ المريض",
    # dashboard
    "Overdue visits": "زيارات متأخرة", "Billed this month (EGP)": "المفوتر هذا الشهر (ج.م)",
    "Outstanding (EGP)": "المستحق (ج.م)", "No overdue visits.": "لا توجد زيارات متأخرة.",
    "No packages close to their session target.": "لا توجد باقات قريبة من عدد جلساتها المستهدف.",
    "No unpaid balances.": "لا توجد أرصدة غير مسددة.", "Nearing target": "تقترب من الهدف",
    "Today's schedule": "جدول اليوم", "Nothing scheduled for today.": "لا شيء مجدول اليوم.",
    "This month by service": "هذا الشهر حسب الخدمة", "No visits this month.": "لا توجد زيارات هذا الشهر.",
    "Needs attention": "يحتاج إلى متابعة", "Remaining (EGP)": "المتبقي (ج.م)",
    # reports
    "Daily schedule": "الجدول اليومي", "Revenue summary": "ملخص الإيرادات", "Unpaid balances": "الأرصدة غير المسددة",
    "Patient statement": "كشف حساب مريض", "Export Excel": "تصدير إكسل", "Export PDF": "تصدير PDF",
    "PDF document (*.pdf)": "مستند PDF (*.pdf)", "No data for this selection.": "لا توجد بيانات لهذا الاختيار.",
    "Choose a patient to see their statement.": "اختر مريضًا لعرض كشف حسابه.", "Print failed": "فشلت الطباعة",
    "To": "إلى", "By service": "حسب الخدمة", "By payment method": "حسب طريقة الدفع", "Paid (EGP)": "المسدد (ج.م)",
    "Unpaid (EGP)": "غير المسدد (ج.م)", "Amount (EGP)": "المبلغ (ج.م)", "Balance (EGP)": "الرصيد (ج.م)",
    "Statement date": "تاريخ الكشف", "Statement": "كشف الحساب",
    "This statement lists visits recorded by the Home Care Department.": "يعرض هذا الكشف الزيارات المسجلة بقسم الرعاية المنزلية.",
    "Choose a patient": "اختر مريضًا",
    # tools
    "Backup && restore": "النسخ الاحتياطي والاستعادة", "Backup & restore": "النسخ الاحتياطي والاستعادة",
    "Receipt cleanup": "تصحيح الإيصالات", "Excel import": "استيراد إكسل", "Data quality": "جودة البيانات",
    "Staff directory": "دليل الكادر", "Audit log": "سجل المراجعة", "About": "حول البرنامج",
    "No backups yet.": "لا توجد نسخ احتياطية بعد.", "Back up now": "نسخ احتياطي الآن",
    "Back up with passphrase": "نسخ احتياطي بعبارة مرور", "Restore selected": "استعادة المحدد",
    "Open backup folder": "فتح مجلد النسخ الاحتياطية", "Restore complete": "اكتملت الاستعادة",
    "Backup passphrase": "عبارة مرور النسخة", "Passphrase (remember it, it cannot be recovered):": "عبارة المرور (احفظها، لا يمكن استرجاعها):",
    "This backup needs its passphrase:": "هذه النسخة تحتاج إلى عبارة المرور:", "Backup failed": "فشل النسخ الاحتياطي",
    "Select a backup first.": "اختر نسخة احتياطية أولًا.", "Restore backup": "استعادة نسخة احتياطية",
    "Restore failed": "فشلت الاستعادة", "No backup exists yet. Back up now.": "لا توجد نسخة احتياطية بعد. خذ نسخة الآن.",
    "less than an hour ago": "منذ أقل من ساعة", "  It has been more than 2 days: back up now.": "  مرّ أكثر من يومين: خذ نسخة الآن.",
    "A backup is made automatically every day the app starts; the newest 30 are kept. Backups are encrypted (AES-256). Without a passphrase the key is tied to this Windows account, so only this user on this PC can restore them. Choose a passphrase to make a backup you can restore anywhere.":
        "تُؤخذ نسخة احتياطية تلقائيًا كل يوم يُفتح فيه البرنامج ويُحتفظ بآخر 30 نسخة. النسخ مشفّرة (AES-256). بدون عبارة مرور يرتبط المفتاح بحساب ويندوز هذا، فلا يستطيع الاستعادة إلا هذا المستخدم على هذا الجهاز. اختر عبارة مرور لتحصل على نسخة يمكن استعادتها في أي مكان.",
    "No visits are missing a receipt number.": "لا توجد زيارات بدون رقم إيصال.", "No duplicate receipt numbers.": "لا توجد أرقام إيصالات مكررة.",
    "Duplicate receipt": "إيصال مكرر", "Set receipt number…": "تحديد رقم الإيصال…",
    "Receipt numbers are never invented: enter the real number from the hospital receipt.": "لا تُختلق أرقام الإيصالات أبدًا: أدخل الرقم الحقيقي من إيصال المستشفى.",
    "Select a visit first.": "اختر زيارة أولًا.", "No data-quality issues found.": "لا توجد مشكلات في جودة البيانات.",
    "Export issues to CSV": "تصدير المشكلات إلى CSV", "Export issues": "تصدير المشكلات", "CSV (*.csv)": "ملف CSV (*.csv)",
    "Read-only check. Fix the records on their own screens; nothing here changes data.": "فحص للقراءة فقط. صحّح السجلات من شاشاتها؛ لا يغيّر شيء هنا البيانات.",
    "No issues found.": "لا توجد مشكلات.", "Search by name, ID, position or department": "ابحث بالاسم أو الرقم أو الوظيفة أو القسم",
    "No staff records.": "لا توجد سجلات للكادر.", "From YYYY-MM-DD": "من YYYY-MM-DD", "To YYYY-MM-DD": "إلى YYYY-MM-DD",
    "Search record id, note or values": "ابحث برقم السجل أو الملاحظة أو القيم", "Export CSV": "تصدير CSV",
    "No audit events match.": "لا توجد أحداث مراجعة مطابقة.", "Export audit log": "تصدير سجل المراجعة",
    "All records": "كل السجلات", "Date format": "صيغة التاريخ", "Use dates like 2026-11-17.": "استخدم تواريخ بهذا الشكل 2026-11-17.",
    "No events match the filters.": "لا توجد أحداث مطابقة للتصفية.",
    "Choose Excel file…": "اختيار ملف إكسل…", "No file chosen": "لم يتم اختيار ملف", "Add verified visits": "إضافة الزيارات المعتمدة",
    "Step 1: choose a workbook (.xlsx). It is checked first and nothing is added yet.": "الخطوة 1: اختر ملف إكسل (.xlsx). يُفحص أولًا ولا يُضاف شيء بعد.",
    "No findings yet.": "لا توجد ملاحظات بعد.", "Nothing new to add.": "لا يوجد جديد للإضافة.",
    "Choose Excel workbook": "اختيار ملف إكسل", "Could not read the workbook": "تعذّرت قراءة الملف",
    "Visits that would be added (first 25)": "الزيارات التي ستُضاف (أول 25)", "Nothing new to add.": "لا يوجد جديد للإضافة.",
    "Add visits": "إضافة زيارات", "Import complete": "اكتمل الاستيراد", "Open data folder": "فتح مجلد البيانات",
    "Open exports folder": "فتح مجلد التصدير",
    "Switched off (development build): every action is recorded as 'local-admin'": "متوقف (نسخة تطوير): تُسجَّل كل الإجراءات باسم 'local-admin'",
    "Unknown": "غير معروف",
    "Backup": "نسخة احتياطية", "Export": "تصدير", "Receipt": "إيصال", "Setting": "إعداد",
    "Request": "الطلب", "Visit": "الزيارة", "Patient": "المريض",
    # search palette
    "Search   Ctrl+K": "بحث   Ctrl+K", "Switch language": "تبديل اللغة", "Go to": "انتقال إلى",
    "No results": "لا توجد نتائج", "Receipts": "الإيصالات", "Staff": "الكادر", "Command": "أمر", "Screen": "شاشة",
    "Screens": "الشاشات", "Commands": "الأوامر",
    "Search patients, requests, receipts, staff, or type a screen name": "ابحث عن مريض أو طلب أو إيصال أو موظف، أو اكتب اسم شاشة",
    "↑ ↓ to move   ·   Enter to open   ·   Esc to close": "↑ ↓ للتنقل   ·   Enter للفتح   ·   Esc للإغلاق",
    "new": "جديد", "arranging": "قيد الجدولة", "done": "مكتمل", "not done": "لم يتم",
}

# Strings for the SOP and route-map tabs live in i18n_extra.py.
from .i18n_extra import EXTRA as _EXTRA, pathway_descriptions as _pathway_descriptions  # noqa: E402

AR.update(_EXTRA)
AR.update(_pathway_descriptions())

# ---------------------------------------------------------------------------------------------
# Templates for text built at run time. "{}" marks a variable part (numbers, names, dates).
# ---------------------------------------------------------------------------------------------
TEMPLATES: list[tuple[str, str]] = [
    ("Requests  ({})", "الطلبات  ({})"),
    ("Arrangement  ({})", "الجدولة  ({})"),
    ("Patients  ({})", "المرضى  ({})"),
    ("Overdue ({})", "متأخرة ({})"),
    ("Nearing target ({})", "تقترب من الهدف ({})"),
    ("Unpaid ({})", "غير مسددة ({})"),
    ("Today's schedule  ·  {}", "جدول اليوم  ·  {}"),
    ("{} by service", "{} حسب الخدمة"),
    ("Updated {}", "آخر تحديث {}"),
    ("{} request(s)", "{} طلب"),
    ("{} visit(s)  ·  {} EGP", "{} زيارة  ·  {} ج.م"),
    ("{} of {}", "{} من {}"),
    ("Edit {}", "تعديل {}"),
    ("Request {} saved", "تم حفظ الطلب {}"),
    ("Request {} saved and sent to arrangement", "تم حفظ الطلب {} وإرساله للجدولة"),
    ("{} request(s) sent to arrangement", "تم إرسال {} طلب للجدولة"),
    ("{} visit(s) marked done", "تم إكمال {} زيارة"),
    ("Updated {} request(s)", "تم تحديث {} طلب"),
    ("Clinician for {} request(s):", "الأخصائي لعدد {} طلب:"),
    ("Visit date for {} request(s)", "تاريخ الزيارة لعدد {} طلب"),
    ("Payment for {} request(s):", "الدفع لعدد {} طلب:"),
    ("Permanently delete {} request(s)? This cannot be undone.", "حذف {} طلب نهائيًا؟ لا يمكن التراجع عن ذلك."),
    ("{}\n\n…and {} more", "{}\n\n…و{} أخرى"),
    ("Exported {} row(s) to {}", "تم تصدير {} صف إلى {}"),
    ("Exported {} issue(s)", "تم تصدير {} مشكلة"),
    ("Exported {} audit event(s)", "تم تصدير {} حدث مراجعة"),
    ("Imported {} visit(s) from {}", "تم استيراد {} زيارة من {}"),
    ("Export {}", "تصدير {}"),
    ("Saved {}", "تم حفظ {}"),
    ("Could not build report: {}", "تعذّر إنشاء التقرير: {}"),
    ("Visits on {}  ·  {} scheduled", "زيارات يوم {}  ·  {} مجدولة"),
    ("Visits dated {} to {}", "زيارات بتاريخ {} إلى {}"),
    ("{} visit(s) with a remaining balance", "{} زيارة بها رصيد متبقٍ"),
    ("Backup created: {}", "تم إنشاء النسخة الاحتياطية: {}"),
    ("Restored from {}.\nSafety copy of the previous data: {}", "تمت الاستعادة من {}.\nنسخة أمان من البيانات السابقة: {}"),
    ("Replace ALL current data with the backup from {}?\n\nEverything entered since then will be lost. A safety backup of the current data is made first, so this can be undone.",
     "استبدال كل البيانات الحالية بالنسخة المأخوذة في {}؟\n\nسيضيع كل ما أُدخل بعد ذلك التاريخ. تُؤخذ نسخة أمان من البيانات الحالية أولًا فيمكن التراجع."),
    ("{}\n\nYour current data was not changed.", "{}\n\nلم تتغير بياناتك الحالية."),
    ("CONFIDENTIAL — contains patient information. Exported by {} on {}. Do not share outside the hospital.", "سري — يحتوي على بيانات مرضى. صدّره {} بتاريخ {}. لا يجوز مشاركته خارج المستشفى."),
    ("This PIN belongs to a registered patient: {}. Saving will offer to merge.", "هذا الرقم يخص مريضًا مسجّلًا: {}. سيُعرض الدمج عند الحفظ."),
    ("Merge {} into {}? Their visits and requests move to {}, and {} is deleted. A backup is made first.", "دمج {} في {}؟ تنتقل زياراته وطلباته إلى {} ويُحذف {}. تؤخذ نسخة احتياطية أولًا."),
    ("The request now belongs to {} ({}).", "أصبح الطلب يخص {} ({})."),
    ("{} visit(s) scheduled", "تمت جدولة {} زيارة"), ("visit {} of {}", "الزيارة {} من {}"),
    ("The visit belongs to {} ({}). Merge {} into {} first? A backup is made first.", "الزيارة تخص {} ({}). هل تدمج {} في {} أولًا؟ تؤخذ نسخة احتياطية أولًا."),
    ("Merge {} with the visit of {} (receipt {})?", "دمج {} مع زيارة {} (الإيصال {})؟"),
    ("Request {} no longer exists.", "الطلب {} لم يعد موجودًا."),
    ("Duplicate alert cleared for {} patient(s)", "تم مسح تنبيه التكرار لـ {} مريض"), ("Duplicate alert restored for {} patient(s)", "تمت إعادة تنبيه التكرار لـ {} مريض"),
    ("{} added, {} updated. Backup made first: {}", "تمت إضافة {} وتحديث {}. النسخة الاحتياطية: {}"),
    ("Staff import: {} added, {} updated", "استيراد الموظفين: {} مضاف، {} محدّث"), ("Exported {} staff record(s)", "تم تصدير {} موظف"),
    ("{}:  {} row(s)  ·  {} new  ·  {} to update  ·  {} unchanged  ·  {} skipped", "{}:  {} صف  ·  {} جديد  ·  {} للتحديث  ·  {} دون تغيير  ·  {} متخطى"),
    ("{} stop(s) loaded", "تم تحميل {} محطة"), ("{} visit(s) without a mapped district were left out", "تم استبعاد {} زيارة بلا منطقة على الخريطة"),
    ("{} visit(s) arrive more than 15 minutes after the appointment time", "{} زيارة تصل بعد موعدها بأكثر من 15 دقيقة"),
    ("Fill a suggested Arabic name for {} staff member(s)? Names already typed are kept, and you can correct any suggestion with the Excel import. A backup is made first.", "إكمال اسم عربي مقترح لـ {} موظف؟ تبقى الأسماء المكتوبة، ويمكن تصحيح أي اقتراح عبر استيراد إكسل. تؤخذ نسخة احتياطية أولًا."),
    ("Arabic names filled for {} staff member(s)", "تم إكمال الأسماء العربية لـ {} موظف"),
    ("week of {}  ({})", "أسبوع {}  ({})"), ("day {}  ({})", "يوم {}  ({})"), ("month {}  ({})", "شهر {}  ({})"),
    ("Last backup: {} ({}).  {} backup(s) stored.  It has been more than 2 days: back up now.", "آخر نسخة احتياطية: {} ({}).  عدد النسخ المحفوظة: {}.  مرّ أكثر من يومين: خذ نسخة الآن."),
    ("Last backup: {} ({}).  {} backup(s) stored.", "آخر نسخة احتياطية: {} ({}).  عدد النسخ المحفوظة: {}."),
    ("{} hour(s) ago", "منذ {} ساعة"),
    ("{} days ago", "منذ {} يومًا"),
    ("Missing receipt ({})", "بدون إيصال ({})"),
    ("Duplicate receipt ({} groups)", "إيصال مكرر ({} مجموعة)"),
    ("Receipt for visit #{}", "إيصال الزيارة رقم {}"),
    ("{}  ·  {}\nReceipt number:", "{}  ·  {}\nرقم الإيصال:"),
    ("Receipt saved for visit #{}", "تم حفظ إيصال الزيارة رقم {}"),
    ("{} visit(s) without a receipt number; {} receipt number(s) used on more than one visit (one receipt covering several services of the same patient is normal).",
     "{} زيارة بدون رقم إيصال؛ و{} رقم إيصال مستخدم في أكثر من زيارة (من الطبيعي أن يغطي إيصال واحد عدة خدمات لنفس المريض)."),
    ("Data health: {}%   ·   {} issue(s) in {} visits and {} patients", "سلامة البيانات: {}%   ·   {} مشكلة في {} زيارة و{} مريض"),
    ("{} row(s) read  ·  {} valid  ·  {} already in the database  ·  {} receipt conflict(s)  ·  {} error(s), {} warning(s)",
     "تمت قراءة {} صف  ·  {} صالح  ·  {} موجود مسبقًا  ·  {} تعارض إيصالات  ·  {} خطأ، {} تحذير"),
    ("{} new visit(s) ready to add.", "{} زيارة جديدة جاهزة للإضافة."),
    ("Add {} verified visit(s)", "إضافة {} زيارة معتمدة"),
    ("Add {} verified visit(s) from {}?\n\nA backup is made first. Rows with errors are left out.",
     "إضافة {} زيارة معتمدة من {}؟\n\nتُؤخذ نسخة احتياطية أولًا. تُستبعد الصفوف التي بها أخطاء."),
    ("{} visit(s) added.\nBackup made first: {}", "تمت إضافة {} زيارة.\nالنسخة الاحتياطية المأخوذة أولًا: {}"),
    ("Home Care Portal {} (native)", "بوابة الرعاية المنزلية {} (نسخة أصلية)"),
    ("{} patients, {} new, {} in arrangement, {} done, {} not done", "{} مريض، {} جديد، {} قيد الجدولة، {} مكتمل، {} لم يتم"),
    ("Daily schedule — {}", "الجدول اليومي — {}"),
    ("Total: {} EGP", "الإجمالي: {} ج.م"),
    ("Breakdown  ·  {} visit(s)", "التفاصيل  ·  {} زيارة"),
    ("{}\n{} visit(s)  ·  {} EGP", "{}\n{} زيارة  ·  {} ج.م"),
    ("{} New", "{} جديد"), ("Home Care Portal — {}", "بوابة الرعاية المنزلية — {}"),
    ("Requests ({})", "الطلبات ({})"),
    ("New temporary password for {}:", "كلمة مرور مؤقتة جديدة للمستخدم {}:"),
    ("User {} updated", "تم تحديث المستخدم {}"), ("User {} deactivated", "تم إيقاف المستخدم {}"),
    ("User {} activated", "تم تفعيل المستخدم {}"), ("User added", "تمت إضافة المستخدم"),
    ("Total patients: {}", "إجمالي المرضى: {}"), ("Clinical PINs: {}", "الأرقام الطبية: {}"),
    ("WhatsApp / temporary PINs: {}", "أرقام واتساب / المؤقتة: {}"), ("Possible duplicates: {}", "تكرار محتمل: {}"),
    ("{}  ·  {}  ·  {} visit(s), {} request(s)", "{}  ·  {}  ·  {} زيارة، {} طلب"),
    ("{} record(s) will be merged: {} visit(s) and {} request(s) move to {}.",
     "سيتم دمج {} سجل: تنتقل {} زيارة و{} طلب إلى {}."),
    ("Merge {} record(s) into {} and delete them? A backup is made first.", "دمج {} سجل في {} وحذفها؟ تُؤخذ نسخة احتياطية أولًا."),
    ("{} record(s) merged into {}: {} visit(s) and {} request(s) moved.\nBackup made first: {}",
     "تم دمج {} سجل في {}: انتقلت {} زيارة و{} طلب.\nالنسخة الاحتياطية المأخوذة أولًا: {}"),
    ("Merged {} patient record(s) into {}", "تم دمج {} سجل مريض في {}"),
    ("{}\n\nNothing was changed.", "{}\n\nلم يتغير شيء."),
]


def _compile(templates: list[tuple[str, str]]) -> list[tuple[re.Pattern, str]]:
    out = []
    for en, ar in templates:
        pattern = "^" + re.escape(en).replace(r"\{\}", "(.+?)") + "$"
        out.append((re.compile(pattern, re.S), ar))
    return out


_COMPILED = _compile(TEMPLATES)


def _fill(ar: str, groups: tuple[str, ...]) -> str:
    """Fills '{}' in an Arabic template with the captured parts (translating each when it is known)."""
    parts = iter(groups)
    return re.sub(r"\{\}", lambda _m: _lookup(next(parts, "")), ar)


def _lookup(s: str) -> str:
    return AR.get(s, s)


def translate(text: str, lang: str) -> str:
    if lang != "ar" or not text or not isinstance(text, str):
        return text
    if "&&" in text:  # button texts escape the shortcut marker
        return translate(text.replace("&&", "&"), lang).replace("&", "&&")
    hit = AR.get(text)
    if hit is not None:
        return hit
    for rx, ar in _COMPILED:
        m = rx.match(text)
        if m:
            return _fill(ar, m.groups())
    if "\n" in text:  # multi-line labels: translate each line on its own
        lines = text.split("\n")
        done = [translate(line, lang) for line in lines]
        if done != lines:
            return "\n".join(done)
    return text


def tr(text: str) -> str:
    return translate(text, LANG)


def is_rtl() -> bool:
    return LANG == "ar"


# ---------------------------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------------------------
def load_pref(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lang = json.load(fh).get("language", "en")
    except (OSError, ValueError, AttributeError):
        lang = "en"
    return lang if lang in SUPPORTED else "en"


def save_pref(path: str, lang: str) -> None:
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"language": lang}, fh)
    except OSError:
        pass


def set_language(lang: str) -> None:
    global LANG
    LANG = lang if lang in SUPPORTED else "en"


# ---------------------------------------------------------------------------------------------
# Qt integration
# ---------------------------------------------------------------------------------------------
_SRC = "i18n_src"
_LAST = "i18n_last"
_ITEM_SRC = 0x0100 + 90   # Qt.UserRole + 90
_ITEM_LAST = 0x0100 + 91
_hooks_installed = False


def _set_tracked(w: Any, setter, text: str) -> None:
    """Calls a Qt text setter with the translated text and remembers the English source."""
    new = tr(text)
    try:
        w.setProperty(_SRC, text)
        w.setProperty(_LAST, new)
    except RuntimeError:
        pass
    setter(w, new)


def install_hooks() -> None:
    """Patch the common Qt text setters so dynamic text is translated as it is set."""
    global _hooks_installed
    if _hooks_installed:
        return
    _hooks_installed = True
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QLineEdit, QStatusBar, QTabBar, QWidget

    orig_label = QLabel.setText
    QLabel.setText = lambda self, t: _set_tracked(self, orig_label, t)  # type: ignore[method-assign]
    orig_btn = QAbstractButton.setText
    QAbstractButton.setText = lambda self, t: _set_tracked(self, orig_btn, t)  # type: ignore[method-assign]
    orig_ph = QLineEdit.setPlaceholderText
    QLineEdit.setPlaceholderText = lambda self, t: _set_tracked(self, orig_ph, t)  # type: ignore[method-assign]
    orig_group = QGroupBox.setTitle
    QGroupBox.setTitle = lambda self, t: _set_tracked(self, orig_group, t)  # type: ignore[method-assign]
    orig_title = QWidget.setWindowTitle
    QWidget.setWindowTitle = lambda self, t: _set_tracked(self, orig_title, t)  # type: ignore[method-assign]
    orig_status = QStatusBar.showMessage
    QStatusBar.showMessage = lambda self, t, ms=0: orig_status(self, tr(t), ms)  # type: ignore[method-assign]

    orig_tab = QTabBar.setTabText

    def set_tab_text(self, index: int, text: str) -> None:
        new = tr(text)
        self.setTabData(index, json.dumps({"src": text, "last": new}))
        orig_tab(self, index, new)

    QTabBar.setTabText = set_tab_text  # type: ignore[method-assign]
    orig_add = QTabBar.addTab

    def add_tab(self, *args):
        # addTab(text) / addTab(icon, text)
        text = args[-1]
        idx = orig_add(self, *args[:-1], tr(text))
        self.setTabData(idx, json.dumps({"src": text, "last": tr(text)}))
        return idx

    QTabBar.addTab = add_tab  # type: ignore[method-assign]

    # Pages in a QTabWidget set their titles through the widget, not the bar: track those as well.
    from PySide6.QtWidgets import QTabWidget
    orig_tw_add = QTabWidget.addTab

    def tw_add_tab(self, widget, *args):
        text = args[-1]
        idx = orig_tw_add(self, widget, *args[:-1], tr(text))
        self.tabBar().setTabData(idx, json.dumps({"src": text, "last": tr(text)}))
        return idx

    QTabWidget.addTab = tw_add_tab  # type: ignore[method-assign]
    QTabWidget.setTabText = lambda self, index, text: self.tabBar().setTabText(index, text)  # type: ignore[method-assign]


def _retranslate_attr(w: Any, getter, setter) -> None:
    cur = getter(w)
    if not cur:
        return
    last, src = w.property(_LAST), w.property(_SRC)
    if last is None or src is None or cur != last:
        src = cur  # text was set by a path we did not track (constructor argument, Qt itself)
    new = tr(src)
    if new != cur:
        setter(w, new)
    w.setProperty(_SRC, src)
    w.setProperty(_LAST, new)


def apply(root: Any) -> None:
    """Re-translate every piece of UI text under `root` for the current language."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QAbstractButton, QComboBox, QGroupBox, QLabel, QLineEdit, QTabBar, QTableWidget, QWidget,
    )

    if root is None:
        return
    widgets = [root] + list(root.findChildren(QWidget))
    top = root.window() if hasattr(root, "window") else None
    if top is not None and top not in widgets:
        widgets.append(top)
    for w in widgets:
        if isinstance(w, QLabel):
            _retranslate_attr(w, QLabel.text, _raw(QLabel, "setText"))
        elif isinstance(w, QAbstractButton):
            _retranslate_attr(w, QAbstractButton.text, _raw(QAbstractButton, "setText"))
        elif isinstance(w, QGroupBox):
            _retranslate_attr(w, QGroupBox.title, _raw(QGroupBox, "setTitle"))
        if isinstance(w, QLineEdit):
            ph = w.placeholderText()
            if ph:
                src = w.property("i18n_ph_src")
                last = w.property("i18n_ph_last")
                if src is None or last is None or ph != last:
                    src = ph
                new = tr(src)
                if new != ph:
                    _raw(QLineEdit, "setPlaceholderText")(w, new)
                w.setProperty("i18n_ph_src", src)
                w.setProperty("i18n_ph_last", new)
        if isinstance(w, QTabBar):
            for i in range(w.count()):
                try:
                    meta = json.loads(w.tabData(i) or "{}")
                except (TypeError, ValueError):
                    meta = {}
                cur = w.tabText(i)
                src = meta.get("src") if meta.get("last") == cur else cur
                new = tr(src)
                if new != cur:
                    _raw(QTabBar, "setTabText")(w, i, new)
                w.setTabData(i, json.dumps({"src": src, "last": new}))
        if isinstance(w, QTableWidget):
            for c in range(w.columnCount()):
                item = w.horizontalHeaderItem(c)
                if item is None:
                    continue
                cur = item.text()
                src, last = item.data(_ITEM_SRC), item.data(_ITEM_LAST)
                if src is None or last != cur:
                    src = cur
                new = tr(src)
                if new != cur:
                    item.setText(new)
                item.setData(_ITEM_SRC, src)
                item.setData(_ITEM_LAST, new)
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                cur = w.itemText(i)
                src, last = w.itemData(i, _ITEM_SRC), w.itemData(i, _ITEM_LAST)
                if src is None or last != cur:
                    src = cur
                new = tr(src)
                if new != cur:
                    w.setItemText(i, new)
                w.setItemData(i, src, _ITEM_SRC)
                w.setItemData(i, new, _ITEM_LAST)
    if top is not None:
        title = top.windowTitle()
        if title:
            src = top.property(_SRC)
            if src is None or top.property(_LAST) != title:
                src = title
            new = tr(src)
            if new != title:
                _raw(QWidget, "setWindowTitle")(top, new)
            top.setProperty(_SRC, src)
            top.setProperty(_LAST, new)


_RAW: dict[tuple[str, str], Any] = {}


def _raw(cls: Any, name: str):
    """The original (unpatched) Qt setter, so apply() does not re-enter the tracking wrapper."""
    key = (cls.__name__, name)
    if key not in _RAW:
        _RAW[key] = _ORIG[key]
    return _RAW[key]


def _capture_originals() -> dict[tuple[str, str], Any]:
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QLineEdit, QTabBar, QWidget
    return {
        ("QLabel", "setText"): QLabel.setText, ("QAbstractButton", "setText"): QAbstractButton.setText,
        ("QGroupBox", "setTitle"): QGroupBox.setTitle, ("QLineEdit", "setPlaceholderText"): QLineEdit.setPlaceholderText,
        ("QTabBar", "setTabText"): QTabBar.setTabText, ("QWidget", "setWindowTitle"): QWidget.setWindowTitle,
    }


_ORIG = _capture_originals()
