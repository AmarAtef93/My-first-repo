"""Excel output for every report and list export: one consistent, print-ready layout.

Each workbook gets
  * a header block on every sheet: logo, hospital and department, report title, period / filters, who printed it and
    when, a blue-green brand line, and the confidentiality notice when it is switched on;
  * tables with a coloured header row, banded rows, thin borders, real dates and numbers (so Excel can sort, filter
    and sum them), thousands separators for money, a bold totals row, frozen headers and filters;
  * one sheet per section when a report has several (Summary, By service, By clinician, ...), so each can be
    filtered on its own;
  * print settings: landscape or portrait as the report wants, fit to one page wide, repeated header rows, page
    numbers and the hospital name in the footer;
  * right-to-left sheets in Arabic.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

from . import i18n

NAVY, PRIMARY, BLUE, GREEN = "0B2540", "0B6FA4", "10A0D8", "28A848"
HEADER_TEXT, BAND, BORDER, TOTAL_FILL, MUTED, RED = "FFFFFF", "F7FAFC", "DCE3EC", "E6F0F8", "52606D", "C0392B"
MONEY_FMT, INT_FMT, DATE_FMT = "#,##0.00", "#,##0", "yyyy-mm-dd"


def _safe_title(text: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", " ", str(text or "Sheet")).strip()[:31] or "Sheet"
    name, n = base, 2
    while name.casefold() in used:
        suffix = f" ({n})"
        name = base[:31 - len(suffix)] + suffix
        n += 1
    used.add(name.casefold())
    return name


def _value(raw: Any, kind: str) -> Any:
    if raw in (None, ""):
        return None if kind in ("money", "int", "date") else ""
    if kind == "money":
        try:
            return round(float(str(raw).replace(",", "")), 2)
        except ValueError:
            return str(raw)
    if kind == "int":
        try:
            return int(float(str(raw).replace(",", "")))
        except ValueError:
            return str(raw)
    if kind == "date":
        try:
            return datetime.date.fromisoformat(str(raw)[:10])
        except ValueError:
            return str(raw)
    return str(raw)


def _header_block(ws: Any, report: Any, ncols: int, sheet_heading: str = "") -> int:
    """Logo, hospital, title, subtitle, printed line, brand line, notice and meta. Returns the next free row."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from . import reporting
    ncols = max(ncols, 4)
    logo = reporting.logo_path()
    first_col = 1
    if logo:
        try:
            from openpyxl.drawing.image import Image as XLImage
            img = XLImage(logo)
            img.width = img.height = 54
            ws.add_image(img, "A1")
            first_col = 2
            ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, 10)
        except Exception:          # no image support: the text header is enough
            first_col = 1
    ws.cell(row=1, column=first_col, value=i18n.tr(reporting.HOSPITAL)).font = Font(bold=True, size=14, color=PRIMARY)
    ws.cell(row=2, column=first_col, value=i18n.tr(reporting.DEPARTMENT)).font = Font(size=10, color=MUTED)
    ws.cell(row=3, column=first_col, value=report.title).font = Font(bold=True, size=16, color=NAVY)
    row = 4
    if sheet_heading and sheet_heading != report.title:      # the part of the report this sheet holds
        ws.cell(row=row, column=first_col, value=sheet_heading).font = Font(bold=True, size=12, color=PRIMARY)
        row += 1
    if report.subtitle:
        ws.cell(row=row, column=first_col, value=report.subtitle).font = Font(size=10, color=MUTED)
        row += 1
    try:
        import security_auth
        who = security_auth.CURRENT_ACTOR.get() or ""
        who = "" if who == "system" else who
    except Exception:
        who = ""
    printed = f"{i18n.tr('Printed')} {datetime.datetime.now():%Y-%m-%d %H:%M}" + (f"  ·  {who}" if who else "")
    ws.cell(row=row, column=first_col, value=printed).font = Font(size=9, italic=True, color=MUTED)
    row += 1
    split = max(1, round(ncols * 0.7))                   # brand line: logo blue, then logo green
    for c in range(1, ncols + 1):
        ws.cell(row=row, column=c).fill = PatternFill("solid", fgColor=BLUE if c <= split else GREEN)
    ws.row_dimensions[row].height = 4
    row += 1
    if report.confidential:
        from . import privacy
        cell = ws.cell(row=row, column=1, value=privacy.notice())
        cell.font = Font(bold=True, size=9, color=RED)
        cell.alignment = Alignment(wrap_text=False)
        row += 1
    if report.meta:
        row += 1
        for label, value in report.meta:
            ws.cell(row=row, column=1, value=label).font = Font(bold=True, color=MUTED)
            ws.cell(row=row, column=2, value=value).font = Font(bold=True)
            row += 1
    return row + 1


def _table(ws: Any, sec: Any, row: int, widths: dict[int, float], filter_and_freeze: bool,
           show_heading: bool = True) -> int:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    thin = Side(style="thin", color=BORDER)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    rtl = i18n.is_rtl()
    start = "right" if rtl else "left"
    if sec.heading and show_heading:
        h = ws.cell(row=row, column=1, value=sec.heading)
        h.font = Font(bold=True, size=12, color=NAVY)
        row += 1
    head_row = row
    for c, (_k, title, kind) in enumerate(sec.columns, start=1):
        cell = ws.cell(row=row, column=c, value=title)
        cell.font = Font(bold=True, color=HEADER_TEXT)
        cell.fill = PatternFill("solid", fgColor=PRIMARY)
        cell.border = box
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        widths[c] = max(widths.get(c, 0), min(28, len(str(title)) + 3))
    ws.row_dimensions[row].height = 30
    row += 1
    body = list(sec.rows)
    for i, r in enumerate(body):
        fill = PatternFill("solid", fgColor=BAND) if i % 2 else None
        for c, (key, _t, kind) in enumerate(sec.columns, start=1):
            v = _value(r.get(key), kind)
            cell = ws.cell(row=row, column=c, value=v)
            cell.border = box
            if fill:
                cell.fill = fill
            if kind == "money":
                cell.number_format = MONEY_FMT
                cell.alignment = Alignment(horizontal="right", vertical="top")
            elif kind == "int":
                cell.number_format = INT_FMT
                cell.alignment = Alignment(horizontal="right", vertical="top")
            elif kind == "date":
                cell.number_format = DATE_FMT
                cell.alignment = Alignment(horizontal="center", vertical="top")
            else:
                cell.alignment = Alignment(horizontal=start, vertical="top", wrap_text=len(str(v)) > 45)
            shown = 12 if kind in ("money", "date") else len(str(v if v is not None else ""))
            widths[c] = max(widths.get(c, 0), min(46, shown + 2))
        row += 1
    last_data = row - 1
    if sec.totals:
        top = Border(left=thin, right=thin, top=Side(style="double", color=NAVY), bottom=thin)
        for c, (key, _t, kind) in enumerate(sec.columns, start=1):
            v = _value(sec.totals.get(key), kind)
            cell = ws.cell(row=row, column=c, value=v)
            cell.font = Font(bold=True, color=NAVY)
            cell.fill = PatternFill("solid", fgColor=TOTAL_FILL)
            cell.border = top
            if kind == "money":
                cell.number_format = MONEY_FMT
            elif kind == "int":
                cell.number_format = INT_FMT
        row += 1
    if filter_and_freeze and body:
        from openpyxl.utils import get_column_letter
        ws.auto_filter.ref = f"A{head_row}:{get_column_letter(len(sec.columns))}{last_data}"
        ws.freeze_panes = ws.cell(row=head_row + 1, column=1)
        ws.print_title_rows = f"{head_row}:{head_row}"
    return row + 1


def _page_setup(ws: Any, report: Any) -> None:
    ws.page_setup.orientation = "landscape" if report.landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top = ws.page_margins.bottom = 0.5
    from . import reporting
    ws.oddFooter.left.text = i18n.tr(reporting.HOSPITAL)
    ws.oddFooter.left.size = 8
    ws.oddFooter.right.text = "&P / &N"
    ws.oddFooter.right.size = 8
    if report.confidential:
        from . import privacy
        ws.oddFooter.center.text = privacy.notice()
        ws.oddFooter.center.size = 7
    ws.sheet_view.rightToLeft = i18n.is_rtl()
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = PRIMARY


def write_report(report: Any, path: str) -> None:
    """Write a reporting.Report (already protected / localized by the caller) to `path`."""
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    used: set[str] = set()
    sections = [s for s in report.sections] or []
    groups = [sections] if len(sections) <= 1 else [[s] for s in sections]
    for group in groups:
        heading = group[0].heading if (group and len(groups) > 1) else ""
        ws = wb.create_sheet(_safe_title(heading or report.title, used))
        ncols = max([len(s.columns) for s in group] + [4])
        row = _header_block(ws, report, ncols, heading)
        widths: dict[int, float] = {}
        for s in group:
            if not s.rows and len(groups) > 1:
                ws.cell(row=row, column=1, value=i18n.tr("No data."))
                row += 2
                continue
            row = _table(ws, s, row, widths, filter_and_freeze=len(group) == 1, show_heading=not heading)
        if report.footer:
            from openpyxl.styles import Font
            ws.cell(row=row, column=1, value=report.footer).font = Font(italic=True, size=9, color=MUTED)
        from openpyxl.utils import get_column_letter
        for c, w in widths.items():
            letter = get_column_letter(c)
            ws.column_dimensions[letter].width = max(ws.column_dimensions[letter].width or 0, w)
        _page_setup(ws, report)
    if not wb.worksheets:
        ws = wb.create_sheet(_safe_title(report.title, used))
        _header_block(ws, report, 4)
        _page_setup(ws, report)
    wb.properties.title = report.title
    wb.properties.creator = "SGH Home Care Portal"
    if report.confidential:
        wb.properties.keywords = "CONFIDENTIAL"
    wb.save(path)
