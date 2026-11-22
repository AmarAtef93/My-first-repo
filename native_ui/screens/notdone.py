"""Not Done screen: every request that did not become a visit, with the reason, a reasons summary and Reopen."""

from __future__ import annotations

import datetime
import os

from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTabBar, QTabWidget, QVBoxLayout,
)

import db
from .. import data, i18n
from ..widgets import Column, DataTable, card, info, kpi, title_row, warn
from .base import Screen

# the stage a case stopped at; "arranging" and "arrangement" were both stored for the same step
STAGES = {"new": "Intake", "received": "Intake", "arranging": "Arrangement", "arrangement": "Arrangement"}


def stage_label(value: object) -> str:
    v = str(value or "").strip().lower()
    return STAGES.get(v, v.replace("_", " ").title())


PERIODS = [("all", "All time"), ("30", "Last 30 days"), ("90", "Last 90 days"), ("year", "This year")]


def _since(key: str, today: datetime.date | None = None) -> str:
    t = today or datetime.date.today()
    return {"30": (t - datetime.timedelta(days=29)).isoformat(), "90": (t - datetime.timedelta(days=89)).isoformat(),
            "year": t.replace(month=1, day=1).isoformat()}.get(key, "")


class NotDoneScreen(Screen):
    def __init__(self) -> None:
        super().__init__()
        self._rows: list[dict] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        self.export_btn = QPushButton("Export to Excel")
        self.export_btn.clicked.connect(self._export)
        root.addLayout(title_row("Not Done", self.export_btn))

        row = QHBoxLayout()
        self.k_total = kpi("0", "Not-done requests", "#C0392B", "alert")
        self.k_share = kpi("0%", "Share of all requests", "#b45309", "chart")
        self.k_value = kpi("0.00", "Value not realised (EGP)", "#0B6FA4", "coin")
        self.k_top = kpi("—", "Most common reason", "#52606D", "report")
        for k in (self.k_total, self.k_share, self.k_value, self.k_top):
            row.addWidget(k)
        root.addLayout(row)

        self.tabs = QTabBar()
        self.tabs.addTab("All")
        self._tab_keys = [""]
        for key, name in data.services():
            self.tabs.addTab(name.replace("&", "&&"))  # "&" would become a shortcut marker ("Lab _Diagnostics")
            self._tab_keys.append(key)
        self.tabs.currentChanged.connect(self.refresh)
        root.addWidget(self.tabs)

        bar = QHBoxLayout()
        self.period = QComboBox()
        for key, label in PERIODS:
            self.period.addItem(label, key)
        self.category = QComboBox()
        self.category.addItem("All reason types", "")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by PIN, name, mobile, reason or request")
        for w in (self.period, self.category):
            w.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        bar.addWidget(self.period)
        bar.addWidget(self.category)
        bar.addWidget(self.search, 1)
        root.addLayout(bar)

        self.views = QTabWidget()
        self.table = DataTable([
            Column("id", "Request", 150),
            Column("received_at", "Requested", 90, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 170, fmt=lambda v, r: data.service_name(v)),
            Column("not_done_reason", "Reason", 230, fmt=lambda v, r: v or "—"),
            Column("visit_amount", "Visit amount (EGP)", 140, "right",
                   fmt=lambda v, r: ("≈ " if r.get("amount_estimated") else "") + data.money(v)),
            Column("category", "Type", 110, fmt=lambda v, r: v or "—"),
            Column("not_done_stage", "Stage", 100, fmt=lambda v, r: stage_label(v)),
            Column("not_done_note", "Note", 200, fmt=lambda v, r: v or ""),
        ], "No not-done requests for this selection.")
        self.reasons = DataTable([
            Column("reason", "Reason", stretch=True),
            Column("category", "Type", 130),
            Column("count", "Requests", 90, "right"),
            Column("share", "Share", 80, "right", fmt=lambda v, r: f"{v:.0f}%"),
            Column("amount", "Value (EGP)", 120, "right", fmt=lambda v, r: data.money(v)),
        ], "No reasons recorded.")
        self.views.addTab(self.table, "Requests")
        self.views.addTab(self.reasons, "Reasons summary")
        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        bl.addWidget(self.views)
        root.addWidget(box, 1)

        btns = QHBoxLayout()
        self.reopen = QPushButton("Reopen to arrangement")
        self.reopen.setObjectName("primary")
        self.reopen.clicked.connect(self._reopen)
        btns.addWidget(self.reopen)
        self.amount_btn = QPushButton("Set amount…")
        self.amount_btn.setToolTip("Record the services and amount of the selected not-done case")
        self.amount_btn.clicked.connect(self.set_amount)
        btns.addWidget(self.amount_btn)
        self.amount_note = QLabel("")
        self.amount_note.setObjectName("muted")
        btns.addWidget(self.amount_note)
        btns.addStretch(1)
        root.addLayout(btns)

    # ---- data ---------------------------------------------------------------------------
    def show_search(self, text: str) -> None:
        self.tabs.setCurrentIndex(0)
        self.period.setCurrentIndex(0)
        self.category.setCurrentIndex(0)
        self.search.setText(text)

    def _categories(self) -> dict[str, str]:
        return {r["reason_text"]: r["category"] for r in db.get_not_done_reasons()}

    def refresh(self) -> None:
        cats = self._categories()
        keep = self.category.currentData()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("All reason types", "")
        for c in sorted(set(cats.values())):
            self.category.addItem(c, c)
        self.category.setCurrentIndex(max(0, self.category.findData(keep)))
        self.category.blockSignals(False)

        svc = self._tab_keys[max(0, self.tabs.currentIndex())]
        rows = data.requests("not_done", svc, self.search.text().strip())
        since = _since(self.period.currentData())
        cat = self.category.currentData() or ""
        out = []
        for r in rows:
            r["category"] = cats.get(r.get("not_done_reason") or "", "")
            r["visit_amount"], r["amount_estimated"] = data.visit_amount(r)
            if since and str(r.get("received_at") or "")[:10] < since:
                continue
            if cat and r["category"] != cat:
                continue
            out.append(r)
        self._rows = out
        self.table.set_rows(out)

        total_all = data.request_total() or 1
        value = sum(float(r["visit_amount"]) for r in out)
        estimated = sum(1 for r in out if r["amount_estimated"])
        by_reason: dict[str, dict] = {}
        for r in out:
            key = r.get("not_done_reason") or "Not recorded"
            g = by_reason.setdefault(key, {"reason": key, "category": r["category"], "count": 0, "amount": 0.0})
            g["count"] += 1
            g["amount"] += float(r["visit_amount"])
        summary = sorted(by_reason.values(), key=lambda g: (-g["count"], g["reason"]))
        for g in summary:
            g["share"] = 100.0 * g["count"] / max(1, len(out))
        self.reasons.set_rows(summary)
        self.k_total.value_label.setText(str(len(out)))
        self.k_share.value_label.setText(f"{100.0 * len(out) / total_all:.1f}%")
        self.k_value.value_label.setText(data.money(value))
        self.k_value.setToolTip((
            f"{estimated} of {len(out)} case(s) have no recorded amount; for those the standard price of one visit "
            "of the service is used (marked ≈). Use Set amount to record the real one.") if estimated else "")
        self.amount_note.setText((
            f"≈ estimated from the standard visit price of the service ({estimated} case(s) without a recorded amount)")
            if estimated else "")
        top = summary[0]["reason"] if summary else "—"
        self.k_top.value_label.setText(top)  # the setter translates it
        self.k_top.value_label.setStyleSheet("font-size:11pt; font-weight:600;")
        self.views.setTabText(0, f"Requests ({len(out)})")

    # ---- actions ------------------------------------------------------------------------
    def _reopen(self) -> None:
        rows = self.table.selected_rows()
        if not rows:
            warn(self, "Nothing selected", "Select one or more rows first.")
            return
        for r in rows:
            try:
                db.transition_request_status(r["id"], "reopen", {})
            except Exception as exc:
                warn(self, "Could not reopen", f"{r['id']}: {exc}")
        self.status.emit(f"{len(rows)} request(s) reopened to arrangement")
        self.changed.emit()

    def set_amount(self, *_: object, choice: object = None, amount: float | None = None) -> bool:
        """Give the selected not-done case its service (price list) or a typed amount."""
        from PySide6.QtWidgets import QInputDialog
        from ..dialogs import ask_choice
        r = self.table.selected_row()
        if not r:
            warn(self, "Nothing selected", "Select one or more rows first.")
            return False
        if choice is None:
            options: list[tuple[str, object]] = [(i18n.tr("Type an amount…"), "custom")]
            for s in data.prelist(r.get("service_type") or ""):
                options.append((f"{data.visit_type(s['code'])}  ·  {s['code']}  ·  {data.money(s.get('cash_26'))}", s))
            choice = ask_choice(self, "Set amount", i18n.tr(
                f"{r['id']}  ·  {r.get('patient_name') or r.get('patient_pin')}: service that was not done"), options)
            if not choice:
                return False
        if choice == "custom":
            if amount is None:
                val, ok = QInputDialog.getDouble(self, i18n.tr("Set amount"), i18n.tr("Amount (EGP):"),
                                                 float(r.get("visit_amount") or 0), 0, 10_000_000, 2)
                if not ok:
                    return False
                amount = val
            res = db.set_request_amount(r["id"], amount=amount)
        else:
            s = dict(choice)  # type: ignore[call-overload]
            res = db.set_request_amount(r["id"], items=[{"service_code": s["code"], "qty": 1, "unit_price": s.get("cash_26"),
                                                         "service_name": s.get("smart_name") or s.get("name")}])
        if not res.get("success"):
            warn(self, "Could not save", str(res.get("error") or "Unknown error"))
            return False
        self.status.emit(f"{r['id']}: amount {data.money(res['total_amount'])} EGP")
        self.changed.emit()
        self.refresh()
        return True

    def _export(self) -> None:
        rows = self._rows
        if not rows:
            info(self, "Nothing to export", "There are no requests in the current view.")
            return
        from .reports import export_report
        path = export_report(self, self.export_report_data(), "xlsx", "not_done")
        if not path:
            return
        self.status.emit(f"Exported {len(rows)} row(s) to {os.path.basename(path)}")

    def export_report_data(self):
        """The current view as a report: one sheet of cases, one sheet with the reasons summary."""
        from .. import reporting
        rows = self._rows
        cases = [{
            "request": r["id"], "date": str(r.get("received_at") or "")[:10], "pin": r.get("patient_pin") or "",
            "patient": r.get("patient_name") or "", "phone": r.get("patient_phone") or "",
            "service": data.service_name(r.get("service_type", "")), "reason": r.get("not_done_reason") or "",
            "type": r.get("category") or "", "stage": stage_label(r.get("not_done_stage")),
            "amount": float(r.get("visit_amount") or 0), "basis": "Estimated" if r.get("amount_estimated") else "Recorded",
            "note": r.get("not_done_note") or "",
        } for r in rows]
        cols: list[reporting.Col] = [
            ("request", "Request", "text"), ("date", "Requested", "date"), ("pin", "PIN", "text"),
            ("patient", "Patient", "text"), ("phone", "Mobile", "text"), ("service", "Service", "text"),
            ("reason", "Reason", "text"), ("type", "Type", "text"), ("stage", "Stage", "text"),
            ("amount", "Visit amount (EGP)", "money"), ("basis", "Amount basis", "text"), ("note", "Note", "text")]
        total = round(sum(c["amount"] for c in cases), 2)
        summary = [{"reason": g["reason"], "type": g["category"], "count": g["count"], "share": f"{g['share']:.0f}%",
                    "amount": round(g["amount"], 2)} for g in self.reasons.rows]
        scols: list[reporting.Col] = [("reason", "Reason", "text"), ("type", "Type", "text"), ("count", "Requests", "int"),
                                      ("share", "Share", "text"), ("amount", "Value (EGP)", "money")]
        estimated = sum(1 for c in cases if c["basis"] == "Estimated")
        meta = [("View", self.tabs.tabText(max(0, self.tabs.currentIndex())).replace("&&", "&")),
                ("Period", self.period.currentText()), ("Reason type", self.category.currentText()),
                ("Requests", str(len(cases))), ("Value not realised (EGP)", data.money(total))]
        if estimated:
            meta.append(("Estimated amounts", f"{estimated} (standard visit price of the service)"))
        return reporting.Report("not_done", "Not done requests", "", meta=meta, sections=[
            reporting.Section("Requests", cols, cases, {"request": "Total", "amount": total} if cases else None),
            reporting.Section("Reasons summary", scols, summary,
                              {"reason": "Total", "count": len(cases), "amount": total} if summary else None)])
