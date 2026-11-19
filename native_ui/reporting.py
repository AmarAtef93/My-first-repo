"""Report building and rendering (Excel, PDF, print) shared by the Reports screen.

Reports are plain data (`Report` / `Section`); the same object renders to a table on screen,
an .xlsx workbook (openpyxl) and a PDF/print page (Qt rich text). Numbers come from the shared
queries in reports_queries.py and the existing patient-statement computation, so every output
agrees with the Dashboard and the other screens.
"""

from __future__ import annotations

import datetime
import html
import os
from dataclasses import dataclass, field
from typing import Any

import hc_report_exporter
import reports_queries
from app_paths import BUNDLE_DIR
from . import data, i18n

# column kinds: text | money | int | date
Col = tuple[str, str, str]  # (key, title, kind)

HOSPITAL = "Saudi German Hospital — Alexandria"
DEPARTMENT = "Home Care Department"


@dataclass
class Section:
    heading: str
    columns: list[Col]
    rows: list[dict[str, Any]]
    totals: dict[str, Any] | None = None  # same keys as columns; shown as the last row


@dataclass
class Report:
    key: str
    title: str
    subtitle: str = ""
    meta: list[tuple[str, str]] = field(default_factory=list)  # label/value block under the title
    sections: list[Section] = field(default_factory=list)
    landscape: bool = True
    footer: str = ""
    chart: list[tuple[str, float, str]] | None = None   # (label, value, tooltip) bars shown above the tables
    confidential: bool = False   # set by privacy.protect(): print the confidentiality banner

    def is_empty(self) -> bool:
        return not any(s.rows for s in self.sections)


def localized(report: Report) -> Report:
    """A copy of the report with its words in the current language (names and numbers pass through unchanged)."""
    tr = i18n.tr

    def cell(v: Any) -> Any:
        return tr(v) if isinstance(v, str) else v

    secs = []
    for sec in report.sections:
        secs.append(Section(tr(sec.heading) if sec.heading else "", [(k, tr(t), kind) for k, t, kind in sec.columns],
                            [{k: cell(v) for k, v in row.items()} for row in sec.rows],
                            {k: cell(v) for k, v in sec.totals.items()} if sec.totals else None))
    return Report(report.key, tr(report.title), tr(report.subtitle) if report.subtitle else "",
                  [(tr(a), tr(str(b))) for a, b in report.meta], secs, report.landscape,
                  tr(report.footer) if report.footer else "", report.chart, report.confidential)


def logo_path() -> str:
    for base in (os.path.join(BUNDLE_DIR, "native_ui", "assets"), os.path.join(os.path.dirname(__file__), "assets")):
        p = os.path.join(base, "sgh_heart.png")
        if os.path.exists(p):
            return p
    return ""


def fmt(value: Any, kind: str) -> str:
    if value is None or value == "":
        return ""
    if kind == "money":
        return data.money(value)
    if kind == "int":
        try:
            return str(int(value))
        except (TypeError, ValueError):
            return str(value)
    if kind == "date":
        return str(value)[:10]
    return str(value)


# ---- report builders ---------------------------------------------------------------------------
def daily_schedule(date_iso: str) -> Report:
    rows = data.with_all_staff(reports_queries.get_daily_schedule(date_str=date_iso))
    out = []
    for r in rows:
        sched = str(r.get("scheduled_at") or "")
        out.append({
            "clinician": r.get("all_staff") or "Unassigned",
            "time": str(r.get("scheduled_time") or "") or (sched[11:16] if len(sched) > 10 else ""),
            "patient": r.get("patient_name") or r.get("patient_pin") or "",
            "district": r.get("district") or "",
            "service": data.service_name(r.get("service_type") or ""),
            "priority": str(r.get("priority") or "").title(),
            "request": r.get("request_id") or "",
        })
    out.sort(key=lambda x: (x["clinician"] == "Unassigned", x["clinician"].casefold(), x["time"]))
    cols: list[Col] = [("clinician", "Clinician", "text"), ("time", "Time", "text"), ("patient", "Patient", "text"),
                       ("district", "District", "text"), ("service", "Service", "text"),
                       ("priority", "Priority", "text"), ("request", "Request", "text")]
    return Report("daily_schedule", "Daily schedule", f"Visits on {date_iso}  ·  {len(out)} scheduled",
                  sections=[Section("", cols, out)])


def revenue(date_from: str, date_to: str, service_type: str = "") -> Report:
    """Rich revenue report: headline numbers, service / payment / clinician / patient breakdowns and the trend."""
    q: dict[str, Any] = {"date_from": date_from, "date_to": date_to, "service_type": service_type}
    rev = reports_queries.get_revenue_summary(**q)
    trend = reports_queries.get_visit_trend(**q)
    clinicians = reports_queries.get_clinician_summary(limit=15, **q)
    patients = reports_queries.get_top_patients(limit=10, **q)
    nd = reports_queries.get_not_done_summary(**q)
    t = rev["totals"]
    visits = int(t.get("total_visits") or 0)
    billed, paid, unpaid_amt = float(t.get("total_amount") or 0), float(t.get("total_paid") or 0), float(t.get("total_remaining") or 0)

    pts = [p for p in trend["points"]]
    busiest = max(pts, key=lambda p: p["amount"]) if pts and any(p["amount"] for p in pts) else None
    names = {"day": "day", "week": "week of", "month": "month"}
    distinct_patients = len(reports_queries.get_top_patients(limit=100000, **q))
    summary_rows = [{
        "visits": visits, "billed": billed, "paid": paid, "unpaid": unpaid_amt,
        "rate": f"{100.0 * paid / billed:.1f}%" if billed else "—",
        "avg": round(billed / visits, 2) if visits else 0,
        "patients": distinct_patients,
        "best": f"{names.get(trend['bucket'], '')} {busiest['key']}  ({data.money(busiest['amount'])})" if busiest else "—",
    }]
    sum_cols: list[Col] = [("visits", "Visits", "int"), ("billed", "Billed (EGP)", "money"), ("paid", "Paid (EGP)", "money"),
                           ("unpaid", "Unpaid (EGP)", "money"), ("rate", "Collection rate", "text"),
                           ("avg", "Average per visit (EGP)", "money"), ("patients", "Patients served", "int"),
                           ("best", "Best period", "text")]

    by_service = [{"service": data.service_name(r["service_type"]), "visits": r["visits"], "billed": r["total_amount"],
                   "paid": r["total_paid"], "unpaid": r["total_remaining"],
                   "avg": round(r["total_amount"] / r["visits"], 2) if r["visits"] else 0,
                   "share": f"{100.0 * (r['total_amount'] or 0) / billed:.1f}%" if billed else "—"}
                  for r in rev["by_service"]]
    svc_cols: list[Col] = [("service", "Service", "text"), ("visits", "Visits", "int"), ("billed", "Billed (EGP)", "money"),
                           ("paid", "Paid (EGP)", "money"), ("unpaid", "Unpaid (EGP)", "money"),
                           ("avg", "Average per visit (EGP)", "money"), ("share", "Share of billed", "text")]
    by_pay = [{"method": r["payment_method"], "visits": r["visits"], "paid": r["total_paid"],
               "share": f"{100.0 * (r['total_paid'] or 0) / paid:.1f}%" if paid else "—"} for r in rev["by_payment_method"]]
    pay_cols: list[Col] = [("method", "Payment method", "text"), ("visits", "Visits", "int"), ("paid", "Paid (EGP)", "money"),
                           ("share", "Share of paid", "text")]
    clin_rows = [{"clinician": r["staff_name"], "visits": r["visits"], "billed": r["amount"],
                  "avg": round(r["amount"] / r["visits"], 2) if r["visits"] else 0} for r in clinicians]
    clin_cols: list[Col] = [("clinician", "Clinician", "text"), ("visits", "Visits", "int"), ("billed", "Billed (EGP)", "money"),
                            ("avg", "Average per visit (EGP)", "money")]
    pat_rows = [{"patient": r["patient_name"], "pin": r["patient_pin"], "visits": r["visits"], "billed": r["amount"],
                 "unpaid": r["remaining"]} for r in patients]
    pat_cols: list[Col] = [("patient", "Patient", "text"), ("pin", "PIN", "text"), ("visits", "Visits", "int"),
                           ("billed", "Billed (EGP)", "money"), ("unpaid", "Unpaid (EGP)", "money")]
    label = {"day": "Day", "week": "Week starting", "month": "Month"}[trend["bucket"]] if trend["points"] else "Period"
    trend_rows = [{"period": p["key"], "visits": p["visits"], "billed": p["amount"]} for p in trend["points"]]
    trend_cols: list[Col] = [("period", label, "text"), ("visits", "Visits", "int"), ("billed", "Billed (EGP)", "money")]
    lost = [{"reason": g["reason"], "count": g["count"], "amount": g["amount"]} for g in nd["by_reason"]]
    lost_cols: list[Col] = [("reason", "Reason", "text"), ("count", "Requests", "int"), ("amount", "Value not realised (EGP)", "money")]

    sections = [
        Section("Summary", sum_cols, summary_rows if visits else []),
        Section("By service", svc_cols, by_service,
                {"service": "Total", "visits": visits, "billed": billed, "paid": paid, "unpaid": unpaid_amt,
                 "avg": round(billed / visits, 2) if visits else 0} if by_service else None),
        Section("By payment method", pay_cols, by_pay, {"method": "Total", "visits": visits, "paid": paid} if by_pay else None),
        Section("By clinician (top 15)", clin_cols, clin_rows),
        Section("Top patients by billed amount", pat_cols, pat_rows),
        Section({"day": "By day", "week": "By week", "month": "By month"}.get(trend["bucket"], "By period"), trend_cols,
                trend_rows, {"period": "Total", "visits": visits, "billed": billed} if trend_rows else None),
    ]
    if lost:
        sections.append(Section(f"Not done in the period: {nd['count']} request(s)", lost_cols, lost,
                                {"reason": "Total", "count": nd["count"], "amount": nd["amount"]}))
    svc_text = f"  ·  {data.service_name(service_type)}" if service_type else ""
    chart = [(p["key"][5:] if trend["bucket"] != "month" else p["key"], float(p["amount"]),
              f"{p['key']}\n{p['visits']} visit(s)  ·  {data.money(p['amount'])} EGP") for p in trend["points"]]
    return Report("revenue", "Revenue summary", f"Visits dated {date_from or 'start'} to {date_to or 'today'}{svc_text}",
                  sections=sections, landscape=False, chart=chart)


def unpaid() -> Report:
    rows = reports_queries.get_unpaid_balances()
    out = [{"patient": r.get("patient_name") or r.get("patient_pin") or "", "pin": r.get("patient_pin"),
            "date": r.get("visit_date"), "service": data.service_name(r.get("service_type") or ""),
            "receipt": r.get("receipt_number") or "", "amount": r.get("amount"),
            "paid": r.get("amount_paid"), "remaining": r.get("remaining_amount")} for r in rows]
    cols: list[Col] = [("patient", "Patient", "text"), ("pin", "PIN", "text"), ("date", "Visit date", "date"),
                       ("service", "Service", "text"), ("receipt", "Receipt #", "text"),
                       ("amount", "Amount (EGP)", "money"), ("paid", "Paid (EGP)", "money"),
                       ("remaining", "Balance (EGP)", "money")]
    total = round(sum(float(r["remaining"] or 0) for r in out), 2)
    return Report("unpaid", "Unpaid balances", f"{len(out)} visit(s) with a remaining balance",
                  sections=[Section("", cols, out, {"patient": "Total", "remaining": total} if out else None)])


def patient_statement(pin: str) -> Report:
    st = hc_report_exporter.compute_patient_statement(pin)
    pat = st.get("patient", {})
    s = st.get("summary", {})
    visits = sorted(st.get("visits", []), key=lambda v: (str(v.get("visit_date") or ""), v.get("id") or 0))
    rows = [{"date": v.get("visit_date"), "service": v.get("smart_name") or v.get("service_name") or "",
             "clinician": v.get("export_performer") or v.get("doctor_name") or "", "receipt": v.get("receipt_number") or "",
             "amount": v.get("amount"),
             "paid": v.get("amount_paid") if v.get("amount_paid") is not None else v.get("amount"),
             "remaining": v.get("remaining_amount") or 0} for v in visits]
    cols: list[Col] = [("date", "Date", "date"), ("service", "Service", "text"), ("clinician", "Clinician", "text"),
                       ("receipt", "Receipt #", "text"), ("amount", "Amount (EGP)", "money"),
                       ("paid", "Paid (EGP)", "money"), ("remaining", "Balance (EGP)", "money")]
    meta = [("Patient", pat.get("name", "")), ("PIN", pat.get("pin", "")), ("Phone", pat.get("phone", "")),
            ("District", pat.get("district", "")), ("Statement date", datetime.date.today().isoformat()),
            ("Status", s.get("payment_status", ""))]
    meta = [(k, v) for k, v in meta if v]
    sections = [Section("Visits", cols, rows,
                        {"service": "Total", "amount": s.get("total_tariff"), "paid": s.get("total_paid"),
                         "remaining": s.get("total_remaining")} if rows else None)]
    pk = (s.get("package_info") or {})
    if pk.get("packages_breakdown"):
        pcols: list[Col] = [("package", "Package", "text"), ("done", "Done", "int"), ("total", "Sessions", "int"),
                            ("left", "Remaining", "int")]
        prow = [{"package": b.get("service_name"), "done": b.get("done"), "total": b.get("total"),
                 "left": b.get("remaining")} for b in pk["packages_breakdown"]]
        sections.append(Section("Packages", pcols, prow))
    return Report("statement", "Patient statement", "", meta=meta, sections=sections, landscape=False,
                  footer="This statement lists visits recorded by the Home Care Department.")


# ---- rendering ---------------------------------------------------------------------------------
def write_xlsx(report: Report, path: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from . import privacy
    report = privacy.protect(report)
    if i18n.is_rtl():
        report = localized(report)
    wb = Workbook()
    ws = wb.active
    ws.sheet_view.rightToLeft = i18n.is_rtl()
    if report.confidential:
        ws.oddFooter.center.text = privacy.notice()
        wb.properties.keywords = "CONFIDENTIAL"
    ws.title = report.title[:31]
    head_fill = PatternFill("solid", fgColor="E6F0F8")
    row = 1
    ws.cell(row=row, column=1, value=f"{HOSPITAL} — {DEPARTMENT}").font = Font(bold=True, size=12, color="0B6FA4")
    row += 1
    ws.cell(row=row, column=1, value=report.title).font = Font(bold=True, size=14)
    row += 1
    if report.confidential:
        ws.cell(row=row, column=1, value=privacy.notice()).font = Font(bold=True, size=9, color="C0392B")
        row += 1
    if report.subtitle:
        ws.cell(row=row, column=1, value=report.subtitle)
        row += 1
    for label, value in report.meta:
        ws.cell(row=row, column=1, value=label).font = Font(bold=True)
        ws.cell(row=row, column=2, value=value)
        row += 1
    row += 1
    widths: dict[int, int] = {}
    for sec in report.sections:
        if sec.heading:
            ws.cell(row=row, column=1, value=sec.heading).font = Font(bold=True, size=11)
            row += 1
        for c, (_k, title, _kind) in enumerate(sec.columns, start=1):
            cell = ws.cell(row=row, column=c, value=title)
            cell.font = Font(bold=True)
            cell.fill = head_fill
            widths[c] = max(widths.get(c, 8), len(title) + 2)
        row += 1
        body = list(sec.rows) + ([sec.totals] if sec.totals else [])
        for i, r in enumerate(body):
            is_total = sec.totals is not None and i == len(body) - 1
            for c, (key, _t, kind) in enumerate(sec.columns, start=1):
                raw = r.get(key)
                if kind == "money" and raw not in (None, ""):
                    value: Any = round(float(raw), 2)  # type: ignore[no-redef]
                elif kind == "int" and raw not in (None, ""):
                    value = int(raw)  # type: ignore[assignment]
                elif kind == "date":
                    value = str(raw or "")[:10]
                else:
                    value = "" if raw is None else str(raw)
                cell = ws.cell(row=row, column=c, value=value)
                if kind == "money":
                    cell.number_format = "#,##0.00"
                    cell.alignment = Alignment(horizontal="right")
                if is_total:
                    cell.font = Font(bold=True)
                widths[c] = max(widths.get(c, 8), min(48, len(str(value)) + 2))
            row += 1
        row += 1
    for c, w in widths.items():
        ws.column_dimensions[ws.cell(row=1, column=c).column_letter].width = w
    ws.sheet_view.showGridLines = True
    wb.save(path)


def _column_widths(columns: list[Col]) -> list[int]:
    """Percent widths: fixed for numbers/dates, the rest shared (descriptive columns get double)."""
    fixed = {"money": 12, "int": 7, "date": 12}
    used = sum(fixed.get(k, 0) for _key, _t, k in columns)
    wide = {"Service", "Patient", "Package"}
    weights = [0 if k in fixed else (2 if t in wide else 1) for _key, t, k in columns]
    total_w = sum(weights) or 1
    left = max(10, 100 - used)
    return [fixed[k] if k in fixed else max(6, round(left * w / total_w)) for (_key, _t, k), w in zip(columns, weights)]


def to_html(report: Report, with_logo: bool = True) -> str:
    esc = html.escape
    rtl = i18n.is_rtl()
    from . import privacy
    report = privacy.protect(report)
    if rtl:
        report = localized(report)
    lead, trail = ("right", "left") if rtl else ("left", "right")
    printed = i18n.tr("Printed")
    parts = [f"<html><body dir='{'rtl' if rtl else 'ltr'}' style='font-family:Segoe UI, Tahoma, sans-serif; font-size:8.5pt; color:#102A43;'>"]
    logo = "<img src='sgh_logo' width='46' height='46'>" if (with_logo and logo_path()) else ""
    parts.append(
        f"<table width='100%'><tr><td width='60'>{logo}</td>"
        f"<td><span style='font-size:13pt; font-weight:600; color:#0B6FA4;'>{esc(i18n.tr(HOSPITAL))}</span><br>"
        f"<span style='color:#52606D;'>{esc(i18n.tr(DEPARTMENT))}</span></td>"
        f"<td align='{trail}' style='color:#52606D;'>{esc(printed)} {datetime.datetime.now():%Y-%m-%d %H:%M}</td></tr></table>")
    # brand rule under the header: logo blue then logo green (the hospital colours on every printout)
    parts.append("<table width='100%' cellspacing='0' cellpadding='0'><tr>"
                 "<td width='70%' height='4' style='background-color:#10A0D8;'></td>"
                 "<td width='30%' height='4' style='background-color:#28A848;'></td></tr></table>")
    if report.confidential:
        parts.append(f"<p style='color:#C0392B; font-size:7.5pt; font-weight:600; margin:0 0 4px 0;'>{esc(privacy.notice())}</p>")
    parts.append(f"<p style='font-size:15pt; font-weight:600; margin:6px 0 2px 0;'>{esc(report.title)}</p>")
    if report.subtitle:
        parts.append(f"<p style='color:#52606D; margin:0 0 8px 0;'>{esc(report.subtitle)}</p>")
    if report.meta:
        parts.append("<table cellspacing='0' cellpadding='3'>")
        for label, value in report.meta:
            parts.append(f"<tr><td style='color:#52606D;'>{esc(label)}</td><td><b>{esc(str(value))}</b></td></tr>")
        parts.append("</table><br>")
    for sec in report.sections:
        if sec.heading:
            parts.append(f"<p style='font-size:11pt; font-weight:600; margin:10px 0 4px 0;'>{esc(sec.heading)}</p>")
        if not sec.rows:
            parts.append(f"<p style='color:#52606D;'>{esc(i18n.tr('No data.'))}</p>")
            continue
        parts.append("<table width='100%' border='1' cellspacing='0' cellpadding='3' "
                     "style='border-color:#DCE3EC; border-collapse:collapse;'>")
        widths = _column_widths(sec.columns)
        parts.append("<tr style='background-color:#E6F0F8; color:#0B5A86;'>" + "".join(
            f"<th width='{w}%' align='{trail if k == 'money' else lead}'>{esc(t)}</th>"
            for (_key, t, k), w in zip(sec.columns, widths)) + "</tr>")
        body = list(sec.rows) + ([sec.totals] if sec.totals else [])
        for i, r in enumerate(body):
            bold = sec.totals is not None and i == len(body) - 1
            cells = "".join(
                f"<td align='{trail if k == 'money' else lead}'{' style=white-space:nowrap;' if k in ('money', 'int') else ''}>"
                f"{'<b>' if bold else ''}{esc(fmt(r.get(key), k))}{'</b>' if bold else ''}</td>"
                for key, _t, k in sec.columns)
            parts.append(f"<tr>{cells}</tr>")
        parts.append("</table>")
    if report.footer:
        parts.append(f"<p style='color:#52606D; margin-top:14px;'>{esc(report.footer)}</p>")
    parts.append("</body></html>")
    return "".join(parts)


def _document(report: Report):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QImage, QTextDocument

    doc = QTextDocument()
    lp = logo_path()
    if lp:
        doc.addResource(QTextDocument.ImageResource, QUrl("sgh_logo"), QImage(lp))
    doc.setHtml(to_html(report))
    return doc


def write_pdf(report: Report, path: str) -> None:
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter

    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageOrientation(QPageLayout.Landscape if report.landscape else QPageLayout.Portrait)
    writer.setPageMargins(QMarginsF(14, 12, 14, 12), QPageLayout.Millimeter)
    writer.setTitle(f"{report.title}")
    doc = _document(report)
    doc.print_(writer)


def print_report(report: Report, parent=None) -> bool:
    from PySide6.QtGui import QPageLayout
    from PySide6.QtPrintSupport import QPrintDialog, QPrinter

    printer = QPrinter(QPrinter.HighResolution)
    printer.setPageOrientation(QPageLayout.Landscape if report.landscape else QPageLayout.Portrait)
    dlg = QPrintDialog(printer, parent)
    if dlg.exec() != QPrintDialog.Accepted:
        return False
    _document(report).print_(printer)
    return True


def sop_report(title: str, description: str, steps: list[dict[str, Any]], metrics: dict[str, Any]) -> Report:
    """Printable SOP: pathway summary line plus the (already filtered) step table."""
    from . import sop as sop_mod
    rows = []
    for i, st in enumerate(steps, start=1):
        rows.append({"n": st.get("step_id") or i, "code": st.get("procedure_code") or "", "task": st.get("name") or "",
                     "role": st.get("role") or "",
                     "setting": sop_mod.SETTING_LABEL.get(str(st.get("setting") or ""), str(st.get("setting") or "")),
                     "min": round(float(st.get("work_duration_sec") or 0) / 60.0, 1),
                     "safety": "Safety goal" if sop_mod.is_safety_critical(st) else ""})
    cols: list[Col] = [("n", "#", "int"), ("code", "Code", "text"), ("task", "Clinical protocol and action", "text"),
                       ("role", "Assigned role", "text"), ("setting", "Care setting", "text"),
                       ("min", "Minutes", "text"), ("safety", "Safety flag", "text")]
    meta = [("Pathway", title), ("Steps", str(metrics.get("steps", len(rows)))),
            ("Outside hospital (min)", str(metrics.get("outside_min", ""))),
            ("Inside hospital (min)", str(metrics.get("inside_min", ""))),
            ("Primary role", str(metrics.get("primary_role", "")))]
    return Report("sop", "Clinical SOP", description, meta=meta, sections=[Section("", cols, rows)], landscape=True)


def route_report(plan: Any, hub_label: str, timetable: dict | None = None, procedures: list[str] | None = None) -> Report:
    """Printable route plan from a geo.Plan, with the clock times and visit minutes when a timetable is given."""
    tt = timetable or {}
    by_stop = {r["stop"]: r for r in tt.get("rows", [])}
    n_stops = len(by_stop)
    rows = []
    for l in plan.legs:
        t = by_stop.get(l.index)
        row = {"leg": l.index, "from": l.start.label, "to": l.end.label, "km": round(l.distance_m / 1000.0, 2),
               "drive": round(l.distance_m / 1000.0 / max(1.0, plan.speed_kmh) * 60.0), "source": l.source}
        if tt:
            row.update({"procedure": (procedures[l.index - 1] if procedures and t else ""),
                        "arrive": t["arrive"] if t else (tt.get("finish", "") if l.index > n_stops else ""),
                        "stay": t["visit_min"] if t else "", "leave": t["leave"] if t else ""})
        rows.append(row)
    cols: list[Col] = [("leg", "Leg", "int"), ("from", "From", "text"), ("to", "To", "text"),
                       ("km", "Distance (km)", "text"), ("drive", "Drive (min)", "text")]
    if tt:
        cols += [("procedure", "Procedure", "text"), ("arrive", "Arrive", "text"), ("stay", "Visit (min)", "text"),
                 ("leave", "Leave", "text")]
    cols.append(("source", "Basis", "text"))
    total = {"leg": "", "from": "Total", "to": "", "km": round(plan.total_m / 1000.0, 2),
             "drive": tt.get("travel_min", round(plan.minutes)), "stay": tt.get("visit_min", ""), "source": ""}
    meta = [("Base", hub_label), ("Stops", str(max(0, len(plan.legs) - (1 if plan.round_trip else 0)))),
            ("Round trip", "Yes" if plan.round_trip else "No"), ("Average speed", f"{plan.speed_kmh:.1f} km/h"),
            ("Estimated travel time", f"{plan.minutes:.0f} min")]
    if tt:
        total_min = int(round(tt["total_min"]))
        meta += [("Time at visits", f"{tt['visit_min']:g} min"), ("Hospital preparation and documentation", f"{tt['prep_min'] + tt['closing_min']:g} min"),
                 ("Leaves the base", tt["left_base"]), ("Whole trip", f"{total_min // 60}:{total_min % 60:02d} h"),
                 ("Back at base", tt["finish"])]
    return Report("route", "Visit route plan", "Planning estimate, not live traffic.", meta=meta,
                  sections=[Section("", cols, rows, total if rows else None)], landscape=bool(tt))
