"""Staff directory: update the staff master from an Excel file.

The first sheet needs a header row. Recognised columns (any order, English or common variants):
    ID | Name | Arabic name | Position | Department | Section | Service
Rules:
  * the ID decides: a known ID is updated, an unknown ID is added (a name is then required);
  * a blank cell never erases what is already stored, only filled cells change data;
  * nothing is deleted;
  * `plan()` only compares (a dry run); `apply()` writes inside one transaction, after a backup, and is audited.
"""

from __future__ import annotations

import re
from typing import Any

import db
import db_core
from . import data

FIELDS = ("name", "arabic_name", "position", "department", "section", "service_type")
LABELS = {"name": "Name", "arabic_name": "Arabic name", "position": "Position", "department": "Department",
          "section": "Section", "service_type": "Service"}

_HEADER_ALIASES = {
    "id": ("id", "staffid", "staff id", "employeeid", "employee id", "empid", "emp id", "emp no", "employee no", "code",
           "staff code", "badge", "رقم الموظف", "الكود", "كود"),
    "name": ("name", "englishname", "english name", "fullname", "full name", "staff name", "employee name", "الاسم"),
    "arabic_name": ("arabicname", "arabic name", "namear", "name ar", "name (arabic)", "الاسم بالعربية", "الاسم العربي"),
    "position": ("position", "jobtitle", "job title", "title", "role", "designation", "الوظيفة", "المسمى الوظيفي"),
    "department": ("department", "dept", "القسم الرئيسي", "الإدارة", "الادارة"),
    "section": ("section", "unit", "ward", "الوحدة", "القسم"),
    "service_type": ("service", "servicetype", "service type", "homecareservice", "home care service", "الخدمة"),
}
_SERVICE_WORDS = {
    "nursing": ("nursing", "nurse", "nurses", "تمريض", "ممرض", "ممرضة"),
    "extended": ("extended", "extended care", "shift nursing", "nurse aid", "رعاية ممتدة", "الرعاية الممتدة"),
    "physio": ("physio", "physiotherapy", "physical therapy", "pt", "علاج طبيعي", "physical"),
    "doctor": ("doctor", "doctors", "physician", "physician visits", "medical", "طبيب", "أطباء"),
    "lab": ("lab", "laboratory", "diagnostics", "lab & diagnostics", "معمل", "تحاليل"),
    "radiology": ("radiology", "imaging", "radiology & imaging", "xray", "أشعة"),
    "emergency": ("emergency", "emergency transfer", "ambulance", "طوارئ", "إسعاف"),
}


def _norm(text: Any) -> str:
    return re.sub(r"[\s_\-\.]+", " ", str(text or "").strip().lower())


def _clean(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():     # Excel stores 100033 as 100033.0
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def service_key(text: str) -> str:
    """'' when blank; the service key for a recognised word; None-like '?' when not recognised."""
    t = _norm(text)
    if not t:
        return ""
    for key, words in _SERVICE_WORDS.items():
        if t == key or t in (_norm(w) for w in words) or t == _norm(data.service_name(key)):
            return key
    return "?"


def read_rows(path: str) -> tuple[list[dict[str, Any]], list[str]]:
    """The staff rows of the first sheet as canonical dicts (with their Excel row number), and header problems."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        header = None
        for row in it:                              # the header may follow a few title rows
            cells = [_norm(c) for c in row]
            mapping: dict[int, str] = {}
            for idx, c in enumerate(cells):
                for field, aliases in _HEADER_ALIASES.items():
                    if c and (c in (_norm(a) for a in aliases)) and field not in mapping.values():
                        mapping[idx] = field
                        break
            if "id" in mapping.values() and len(mapping) >= 2:
                header = mapping
                break
        if header is None:
            return [], ["No header row found: the sheet needs an ID column and at least one more column (for example Name)."]
        rows = []
        rownum = 0
        for row in it:
            rownum += 1
            rec: dict[str, Any] = {field: _clean(row[idx]) if idx < len(row) else "" for idx, field in header.items()}
            if not any(rec.values()):
                continue
            rec["_row"] = rownum
            rows.append(rec)
        return rows, []
    finally:
        wb.close()


def _current() -> dict[str, dict[str, str]]:
    conn = db.get_connection()
    try:
        return {str(r["id"]): {k: str(r[k] or "") for k in ("id",) + FIELDS} for r in conn.execute(
            "SELECT id, name, COALESCE(arabic_name,'') AS arabic_name, COALESCE(position,'') AS position, "
            "COALESCE(department,'') AS department, COALESCE(section,'') AS section, COALESCE(service_type,'') AS service_type "
            "FROM hc_staff_master")}
    finally:
        conn.close()


def plan(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare the file with the database: what would be added, changed, left alone, or is unusable."""
    current = _current()
    new, updated, invalid = [], [], []
    unchanged = 0
    seen: set[str] = set()
    for rec in rows:
        sid = rec.get("id", "")
        line = rec.get("_row", 0)
        if not sid:
            invalid.append({"row": line, "id": "", "name": rec.get("name", ""), "reason": "No ID"})
            continue
        if sid in seen:
            invalid.append({"row": line, "id": sid, "name": rec.get("name", ""), "reason": "The same ID appears twice in the file"})
            continue
        seen.add(sid)
        svc = service_key(rec.get("service_type", ""))
        if svc == "?":
            invalid.append({"row": line, "id": sid, "name": rec.get("name", ""),
                            "reason": f"Unknown service '{rec.get('service_type')}'"})
            continue
        values = {f: rec.get(f, "") for f in FIELDS}
        values["service_type"] = svc
        old = current.get(sid)
        if old is None:
            if not values["name"]:
                invalid.append({"row": line, "id": sid, "name": "", "reason": "A new staff member needs a name"})
                continue
            new.append({"id": sid, **{f: values[f] for f in FIELDS}, "row": line})
            continue
        changes = {f: (old[f], v) for f, v in values.items() if v and v != old[f]}     # blank cells never erase data
        if changes:
            updated.append({"id": sid, "name": old["name"], "changes": changes, "row": line})
        else:
            unchanged += 1
    return {"new": new, "updated": updated, "unchanged": unchanged, "invalid": invalid, "total": len(rows)}


def apply(result: dict[str, Any], filename: str = "") -> dict[str, Any]:
    """Write a plan. A backup is taken first (no backup, no import); everything happens in one transaction."""
    if not result["new"] and not result["updated"]:
        return {"added": 0, "updated": 0, "backup": ""}
    backup = db_core.backup_database(reason="pre_staff_import")["filename"]
    conn = db.get_connection()
    try:
        with conn:
            for s in result["new"]:
                conn.execute(
                    "INSERT INTO hc_staff_master (id, name, position, section, department, service_type, arabic_name) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (s["id"], s["name"], s["position"] or "Staff Member", s["section"], s["department"],
                     s["service_type"] or "nursing", s["arabic_name"]))
            for u in result["updated"]:
                sets = ", ".join(f"{f} = ?" for f in u["changes"])
                conn.execute(f"UPDATE hc_staff_master SET {sets} WHERE id = ?", [v[1] for v in u["changes"].values()] + [u["id"]])
            db_core.log_audit_event(
                conn, "staff", "import", "import",
                new_value={"file": filename, "added": len(result["new"]), "updated": len(result["updated"]),
                           "skipped": len(result["invalid"]), "backup": backup},
                note=f"Staff import from {filename or 'Excel'}: {len(result['new'])} added, {len(result['updated'])} updated")
    finally:
        conn.close()
    return {"added": len(result["new"]), "updated": len(result["updated"]), "backup": backup}


def export_xlsx(path: str) -> int:
    """Write the current staff to Excel with the headers the import understands (a ready-made template)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Staff"
    # the header stays on row 1 so this file is also the import template
    ws.append(["ID", "Name", "Arabic name", "Position", "Department", "Section", "Service"])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B6FA4")
        c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24
    rows = _current()
    band = PatternFill("solid", fgColor="F7FAFC")
    for i, (sid, r) in enumerate(sorted(rows.items(), key=lambda kv: kv[1]["name"].casefold())):
        ws.append([sid, r["name"], r["arabic_name"], r["position"], r["department"], r["section"], r["service_type"]])
        if i % 2:
            for c in ws[ws.max_row]:
                c.fill = band
        ws.cell(row=ws.max_row, column=3).alignment = Alignment(horizontal="right")
    for col, w in zip("ABCDEFG", (12, 34, 30, 26, 22, 20, 12)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:G{max(2, ws.max_row)}"
    ws.sheet_properties.tabColor = "0B6FA4"
    wb.save(path)
    return len(rows)


def fill_missing_arabic_names() -> dict[str, Any]:
    """Give every staff member without an Arabic name a suggested spelling (name dictionary + letter rules).

    Only empty Arabic names are filled; a name someone typed is never changed. Backup first, audited.
    """
    from . import translit
    conn = db.get_connection()
    try:
        todo = [(str(r["id"]), str(r["name"] or "")) for r in conn.execute(
            "SELECT id, name FROM hc_staff_master WHERE TRIM(COALESCE(arabic_name, '')) = ''")]
    finally:
        conn.close()
    todo = [(sid, translit.to_arabic(name)) for sid, name in todo if name.strip()]
    todo = [(sid, ar) for sid, ar in todo if ar]
    if not todo:
        return {"filled": 0, "backup": ""}
    backup = db_core.backup_database(reason="pre_arabic_names")["filename"]
    conn = db.get_connection()
    try:
        with conn:
            conn.executemany("UPDATE hc_staff_master SET arabic_name = ? WHERE id = ? AND TRIM(COALESCE(arabic_name, '')) = ''",
                             [(ar, sid) for sid, ar in todo])
            db_core.log_audit_event(conn, "staff", "arabic_names", "fill", new_value={"filled": len(todo), "backup": backup},
                                    note=f"Suggested Arabic names filled for {len(todo)} staff member(s)")
    finally:
        conn.close()
    return {"filled": len(todo), "backup": backup}
