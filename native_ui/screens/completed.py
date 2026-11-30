"""Completed Visits screen: done visits by specialty, not-done log with reopen, Excel export."""

from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QTabBar, QVBoxLayout,
)

from .. import data, i18n
from ..widgets import Column, DataTable, card, info, title_row, warn
from .base import Screen


def _all_staff(name: object, row: dict) -> str:
    """The clinician plus everyone else on the visit ('Hanan Aly + Sherine Abdelrahman')."""
    return data.all_staff(name, row)


class CompletedScreen(Screen):
    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        self.export_btn = QPushButton("Export to Excel")
        self.export_btn.clicked.connect(self._export)
        self.combine_btn = QPushButton("Combine same-day visits")
        self.combine_btn.setToolTip("Make one visit (one request, every staff member on it) of a patient's visits of the "
                                    "same day and service")
        self.combine_btn.clicked.connect(self.combine_same_day)
        root.addLayout(title_row("Completed Visits", self.combine_btn, self.export_btn))

        self.tabs = QTabBar()
        self.tabs.addTab("All")
        self._tab_keys = [""]
        for key, name in data.services():
            self.tabs.addTab(name.replace("&", "&&"))  # "&" would become a shortcut marker ("Lab _Diagnostics")
            self._tab_keys.append(key)
        self.tabs.currentChanged.connect(self.refresh)
        root.addWidget(self.tabs)

        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by PIN, name, mobile, receipt or clinician")
        self.search.textChanged.connect(self.refresh)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.summary)
        root.addLayout(bar)

        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("id", "Request", 150),
            Column("scheduled_at", "Visit date", 135, fmt=lambda v, r: (str(v or "")[:10] + " " + str(r.get("scheduled_time") or "")).strip() or "—"),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 150, fmt=lambda v, r: data.service_name(v)),
            Column("service_detail", "Sub-category", 190, fmt=lambda v, r: v or "—"),
            Column("staff_name", "Clinician", stretch=True, fmt=lambda v, r: _all_staff(v, r)),
            Column("receipt_number", "Receipt #", 140, fmt=lambda v, r: v or "—"),
            Column("payment_method", "Payment", 80),
            Column("total_amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
        ], "No visits to show.")
        lay.addWidget(self.table)
        btns = QHBoxLayout()
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.setToolTip("Edit the selected visit: patient, clinician and other staff, date, time, receipt, "
                                 "payment, amount, notes")
        self.edit_btn.clicked.connect(self.edit_selected)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setObjectName("danger")
        self.delete_btn.setToolTip("Delete the selected visit and its request (a backup is made first)")
        self.delete_btn.clicked.connect(self.delete_selected)
        btns.addWidget(self.edit_btn)
        btns.addStretch(1)
        btns.addWidget(self.delete_btn)
        lay.addLayout(btns)
        root.addWidget(box, 1)


    def show_search(self, text: str) -> None:
        self.tabs.setCurrentIndex(0)
        self.search.setText(text)

    def refresh(self) -> None:
        key = self._tab_keys[max(0, self.tabs.currentIndex())]
        rows = data.requests("done", key, self.search.text().strip())
        self.table.set_rows(rows)
        total = sum(float(r.get("total_amount") or 0) for r in rows)
        self.summary.setText(f"{len(rows)} visit(s)  ·  {data.money(total)} EGP")
        self._rows = rows

    def edit_selected(self, *_: object) -> bool:
        """Open the request editor on the selected completed visit; True when something was saved."""
        import db
        from ..dialogs import EditRequestDialog
        from ..widgets import BUS
        r = self.table.selected_row()
        if not r:
            info(self, "Edit", "Select a visit first.")
            return False
        full = {**r, **(db.get_request(r["id"]) or {})}
        if not EditRequestDialog(self, full).exec():
            return False
        BUS.data_changed.emit()
        self.refresh()
        self.status.emit(f"{r['id']} saved")
        return True

    def delete_selected(self, *_: object, confirmed: bool = False) -> bool:
        """Delete the selected completed visit and its request, after a backup (the audit log keeps the old rows)."""
        import db
        from ..widgets import BUS, confirm
        r = self.table.selected_row()
        if not r:
            info(self, "Delete", "Select a visit first.")
            return False
        what = (f"{r['id']}  ·  {r.get('patient_name') or r.get('patient_pin')}  ·  {str(r.get('scheduled_at') or '')[:10]}"
                f"  ·  {data.money(r.get('total_amount'))} EGP")
        if not confirmed and not confirm(self, "Delete visit", i18n.tr(
                f"Delete this completed visit and its request?\n\n{what}\n\nA backup is made first and the audit log "
                "keeps the deleted data, but the visit disappears from every list and total."), "Delete"):
            return False
        from .. import undo
        before = undo.mark()
        res = db.delete_done_request(r["id"])
        if not res.get("success"):
            warn(self, "Could not delete", str(res.get("error") or "Unknown error"))
            return False
        BUS.data_changed.emit()
        self.refresh()
        self.status.emit(f"{r['id']} deleted (backup {res.get('backup')})")
        undo.offer(f"Visit {r['id']} deleted", res.get("backup"), before)
        return True

    def combine_same_day(self, *_: object, choice: str | None = None) -> None:
        """Combine the selected patient's visits of the same day (or of every such day) into one visit each."""
        import visit_combine
        from ..dialogs import ask_choice
        from ..widgets import BUS, confirm
        r = self.table.selected_row()
        if not r:
            info(self, "Combine same-day visits", "Select a visit of the patient first.")
            return
        pin, day = str(r.get("patient_pin") or ""), str(r.get("scheduled_at") or "")[:10]
        groups = visit_combine.same_day_groups(pin)
        if not groups:
            info(self, "Combine same-day visits", "This patient has no day with two visits of the same service.")
            return
        today = [g for g in groups if g["visit_date"] == day]
        options = []
        for g in today:
            options.append((i18n.tr(f"This day only: {day} ({len(g['visit_ids'])} visits: {' + '.join(g['staff'])})"), "day"))
        options.append((i18n.tr(f"All {len(groups)} day(s) of this patient with two or more visits"), "all"))
        if choice is None:
            choice = ask_choice(self, "Combine same-day visits", i18n.tr(
                f"{r.get('patient_name') or pin}: the visits of one day become one visit and one request with every "
                "staff member on it. Amounts are added up and package shifts still count. A backup is made first."),
                options)
            if not choice or not confirm(self, "Combine same-day visits",
                                         "Combine these visits now? The extra visit rows are removed (the audit log "
                                         "keeps them).", "Combine"):
                return
        from .. import undo
        before = undo.mark()
        try:
            if choice == "day" and today:
                res = visit_combine.combine_visits(today[0]["visit_ids"])
                msg = f"Combined {len(res['removed_visits']) + 1} visits of {day} into one ({res['units']} shift(s))."
            else:
                res = visit_combine.combine_all_same_day(pin)
                msg = f"Combined the visits of {res['days']} day(s); {res['removed']} extra visit row(s) removed."
        except ValueError as exc:
            warn(self, "Combine same-day visits", str(exc))
            return
        BUS.data_changed.emit()
        self.refresh()
        self.status.emit(msg)
        undo.offer(f"Visits of {r.get('patient_name') or pin} combined", res.get("backup"), before)

    def _export(self) -> None:
        rows = getattr(self, "_rows", [])
        if not rows:
            info(self, "Nothing to export", "There are no visits in the current view.")
            return
        from .reports import export_report
        path = export_report(self, self.export_report_data(), "xlsx", "completed_visits")
        if path:
            self.status.emit(f"Exported {len(rows)} row(s) to {os.path.basename(path)}")

    def export_report_data(self):
        """The current view as a report: every visit with patient, service, type of visit, staff, receipt and amount."""
        from .. import reporting
        rows = getattr(self, "_rows", [])
        out = [{
            "request": r["id"], "date": str(r.get("scheduled_at") or "")[:10], "time": r.get("scheduled_time") or "",
            "pin": r.get("patient_pin") or "", "patient": r.get("patient_name") or "", "name_ar": r.get("patient_name_ar") or "",
            "phone": r.get("patient_phone") or "", "district": r.get("patient_district") or "",
            "service": data.service_name(r.get("service_type", "")), "detail": r.get("service_detail") or "",
            "staff": _all_staff(r.get("staff_name"), r), "receipt": r.get("receipt_number") or "",
            "payment": r.get("payment_method") or "", "amount": float(r.get("total_amount") or 0),
        } for r in rows]
        cols: list[reporting.Col] = [
            ("request", "Request", "text"), ("date", "Visit date", "date"), ("time", "Time", "text"),
            ("pin", "PIN", "text"), ("patient", "Patient", "text"), ("name_ar", "Arabic name", "text"),
            ("phone", "Mobile", "text"), ("district", "District", "text"), ("service", "Service", "text"),
            ("detail", "Sub-category", "text"), ("staff", "Clinician", "text"), ("receipt", "Receipt #", "text"),
            ("payment", "Payment", "text"), ("amount", "Amount (EGP)", "money")]
        total = round(sum(x["amount"] for x in out), 2)
        view = self.tabs.tabText(max(0, self.tabs.currentIndex())).replace("&&", "&")
        meta = [("View", view), ("Visits", str(len(out))), ("Total (EGP)", data.money(total))]
        if self.search.text().strip():
            meta.insert(1, ("Search", self.search.text().strip()))
        dates = sorted(x["date"] for x in out if x["date"])
        sub = f"Visit dates {dates[0]} to {dates[-1]}" if dates else ""
        return reporting.Report("completed_visits", "Completed visits", sub, meta=meta, sections=[
            reporting.Section("", cols, out, {"request": "Total", "amount": total} if out else None)])
