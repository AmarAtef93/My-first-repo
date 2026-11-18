"""Settings & Tools: backups and restore, receipt cleanup, data quality, staff directory, audit log, about."""

from __future__ import annotations

import csv
import datetime
import os
import re
from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QPushButton, QTabWidget,
    QVBoxLayout, QWidget,
)

import db
import db_core
import security_auth
from app_paths import BACKUPS_DIR, DATA_DIR, DB_PATH
from .. import APP_VERSION, data, i18n, privacy, staff_import
from ..widgets import Column, DataTable, card, confirm, info, title_row, warn
from .base import Screen
from .privacy_tab import PrivacyTab
from .route_view import RouteTab
from .sop_view import SopTab


def _h(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet("font-weight:600; font-size:11pt;")
    return lab


def _open_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def backup_reason(filename: str) -> str:
    m = re.match(r"alexandria_care_\d{8}_\d{6}_(.+?)(?:_\d+)?\.db(?:\.enc)?$", filename)
    return (m.group(1) if m else "").replace("_", " ")


# ---------------------------------------------------------------------------------------------
class BackupsTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        note = QLabel("A backup is made automatically every day the app starts; the newest 30 are kept. "
                      "Backups are encrypted (AES-256). Without a passphrase the key is tied to this Windows "
                      "account, so only this user on this PC can restore them. Choose a passphrase to make a "
                      "backup you can restore anywhere.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)

        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("created_at", "Created", 150),
            Column("reason", "Reason", stretch=True),
            Column("kind", "Type", 90),
            Column("size", "Size", 90, "right"),
            Column("filename", "File", 300),
        ], "No backups yet.")
        bl.addWidget(self.table)
        lay.addWidget(box, 1)

        btns = QHBoxLayout()
        now = QPushButton("Back up now")
        now.setObjectName("primary")
        now.clicked.connect(self._backup_now)
        pw = QPushButton("Back up with passphrase")
        pw.clicked.connect(lambda: self._backup_now(ask_passphrase=True))
        restore = QPushButton("Restore selected")
        restore.setObjectName("danger")
        restore.clicked.connect(self._restore)
        folder = QPushButton("Open backup folder")
        folder.clicked.connect(lambda: _open_folder(BACKUPS_DIR))
        for b in (now, pw, restore):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(folder)
        lay.addLayout(btns)

    def refresh(self) -> None:
        rows = []
        for b in db.list_database_backups():
            rows.append({**b, "reason": backup_reason(b["filename"]), "kind": "Encrypted" if b["encrypted"] else "Legacy",
                         "size": human_size(b["size_bytes"])})
        self.table.set_rows(rows)
        if rows:
            newest = rows[0]
            age = datetime.datetime.now() - datetime.datetime.strptime(newest["created_at"], "%Y-%m-%d %H:%M:%S")
            hours = int(age.total_seconds() // 3600)
            ago = "less than an hour ago" if hours < 1 else (f"{hours} hour(s) ago" if hours < 48 else f"{hours // 24} days ago")
            stale = hours >= 48
            self.status.setText(f"Last backup: {newest['created_at']} ({ago}).  {len(rows)} backup(s) stored."
                                + ("  It has been more than 2 days: back up now." if stale else ""))
            self.status.setStyleSheet("color:#b45309; font-weight:600;" if stale else "color:#15803d; font-weight:600;")
        else:
            self.status.setText("No backup exists yet. Back up now.")
            self.status.setStyleSheet("color:#c0392b; font-weight:600;")

    def _backup_now(self, ask_passphrase: bool = False) -> None:
        passphrase = None
        if ask_passphrase:
            text, ok = QInputDialog.getText(self, i18n.tr("Backup passphrase"),
                                            i18n.tr("Passphrase (remember it, it cannot be recovered):"),
                                            QLineEdit.Password)
            if not ok or not text.strip():
                return
            passphrase = text.strip()
        try:
            res = db.backup_database(reason="manual", max_keep=30, passphrase=passphrase)
        except Exception as exc:
            warn(self, "Backup failed", str(exc))
            return
        self.owner.status.emit(f"Backup created: {res.get('filename', '')}")
        self.refresh()

    def _restore(self) -> None:
        row = self.table.selected_row()
        if not row:
            warn(self, "Nothing selected", "Select a backup first.")
            return
        if not confirm(self, "Restore backup",
                       f"Replace ALL current data with the backup from {row['created_at']}?\n\n"
                       "Everything entered since then will be lost. A safety backup of the current data is made "
                       "first, so this can be undone.", "Restore"):
            return
        res = db.restore_database(row["filename"])
        err = str(res.get("error") or "").lower()
        if not res.get("ok") and row["encrypted"] and any(w in err for w in ("passphrase", "decrypt", "key", "tag")):
            text, ok = QInputDialog.getText(self, i18n.tr("Backup passphrase"), i18n.tr("This backup needs its passphrase:"),
                                            QLineEdit.Password)
            if not ok:
                return
            res = db.restore_database(row["filename"], passphrase=text.strip() or None)
        if not res.get("ok"):
            warn(self, "Restore failed", str(res.get("error") or "Unknown error") +
                 "\n\nYour current data was not changed.")
            return
        info(self, "Restore complete", f"Restored from {res['restored_from']}.\nSafety copy of the previous data: "
                                       f"{res['safety_backup']}")
        self.owner.changed.emit()


# ---------------------------------------------------------------------------------------------
class ReceiptsTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.summary = QLabel("")
        self.summary.setObjectName("muted")
        lay.addWidget(self.summary)
        cols = [
            Column("id", "Visit", 70, "right"),
            Column("visit_date", "Date", 95, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 110, fmt=lambda v, r: data.service_name(v)),
            Column("receipt_number", "Receipt #", 150, fmt=lambda v, r: v or "—"),
            Column("amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
        ]
        self.tabs = QTabWidget()
        self.blank = DataTable(cols, "No visits are missing a receipt number.")
        self.dups = DataTable(cols, "No duplicate receipt numbers.")
        self.tabs.addTab(self.blank, "Missing receipt")
        self.tabs.addTab(self.dups, "Duplicate receipt")
        lay.addWidget(self.tabs, 1)
        btns = QHBoxLayout()
        fix = QPushButton("Set receipt number…")
        fix.setObjectName("primary")
        fix.clicked.connect(self._fix)
        hint = QLabel("Receipt numbers are never invented: enter the real number from the hospital receipt.")
        hint.setObjectName("muted")
        btns.addWidget(fix)
        btns.addWidget(hint, 1)
        lay.addLayout(btns)

    def refresh(self) -> None:
        items = db.get_receipt_cleanup_items()
        self.blank.set_rows(items["blanks"])
        self.dups.set_rows(items["duplicates"])
        self.tabs.setTabText(0, f"Missing receipt ({items['blank_count']})")
        self.tabs.setTabText(1, f"Duplicate receipt ({items['duplicate_group_count']} groups)")
        self.summary.setText(f"{items['blank_count']} visit(s) without a receipt number; "
                             f"{items['duplicate_group_count']} receipt number(s) used on more than one visit "
                             "(one receipt covering several services of the same patient is normal).")

    def _fix(self) -> None:
        table = self.blank if self.tabs.currentIndex() == 0 else self.dups
        row = table.selected_row()
        if not row:
            warn(self, "Nothing selected", "Select a visit first.")
            return
        prompt = i18n.tr(f"{row.get('patient_name', '')}  ·  {str(row.get('visit_date') or '')[:10]}\nReceipt number:")
        text, ok = QInputDialog.getText(self, i18n.tr(f"Receipt for visit #{row['id']}"), prompt,
                                        QLineEdit.Normal, row.get("receipt_number") or "")
        if not ok:
            return
        try:
            db.fix_visit_receipt(int(row["id"]), text)
        except Exception as exc:
            warn(self, "Could not save", str(exc))
            return
        self.owner.status.emit(f"Receipt saved for visit #{row['id']}")
        self.owner.changed.emit()


# ---------------------------------------------------------------------------------------------
class QualityTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.score = QLabel("")
        self.score.setStyleSheet("font-weight:600; font-size:11pt;")
        lay.addWidget(self.score)
        self.table = DataTable([
            Column("category_label", "Issue", 170),
            Column("severity", "Severity", 80),
            Column("date", "Date", 95, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", 220),
            Column("detail", "Detail", stretch=True),
        ], "No data-quality issues found.")
        lay.addWidget(self.table, 1)
        btns = QHBoxLayout()
        exp = QPushButton("Export issues to CSV")
        exp.clicked.connect(self._export)
        note = QLabel("Read-only check. Fix the records on their own screens; nothing here changes data.")
        note.setObjectName("muted")
        btns.addWidget(exp)
        btns.addWidget(note, 1)
        lay.addLayout(btns)
        self._rows: list[dict] = []

    def refresh(self) -> None:
        audit = db.audit_data_quality()
        s = audit["summary"]
        self.score.setText(f"Data health: {s['data_health_score']}%   ·   {s['total_issues']} issue(s) in "
                           f"{s['total_visits_audited']} visits and {s['total_patients_audited']} patients")
        rows = []
        for it in audit.get("all_issues_flat", []):
            rows.append({**it, "detail": it.get("detail") or it.get("message") or it.get("service_name") or ""})
        self._rows = rows
        self.table.set_rows(rows)

    def _export(self) -> None:
        if not self._rows:
            info(self, "Nothing to export", "No issues found.")
            return
        if not privacy.confirm_export(self, "data_quality", len(self._rows)):
            return
        from .reports import export_dir
        path, _ = QFileDialog.getSaveFileName(
            self, i18n.tr("Export issues"), os.path.join(export_dir(), f"data_quality_{datetime.date.today().isoformat()}.csv"),
            i18n.tr("CSV (*.csv)"))
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            heads = ["Issue", "Severity", "Date", "PIN", "Patient", "Detail"]
            if privacy.prefs()["watermark"]:
                w.writerow([privacy.notice()])
            w.writerow(heads)
            for r in self._rows:
                w.writerow(privacy.mask_row_values(heads, [
                    r.get("category_label", ""), r.get("severity", ""), str(r.get("date") or "")[:10],
                    r.get("patient_pin", ""), r.get("patient_name", ""), r.get("detail", "")]))
        privacy.record_export("data_quality", path, len(self._rows), "csv")
        self.owner.status.emit(f"Exported {len(self._rows)} issue(s)")


# ---------------------------------------------------------------------------------------------
class StaffTab(QWidget):
    """Staff directory: search plus department and service filters, with a count per department."""

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        self._all: list[dict] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name, ID, position or department")
        self.search.textChanged.connect(self._filter)
        self.dept = QComboBox()
        self.dept.setProperty("is_data", True)  # department names come from the staff records
        self.dept.currentIndexChanged.connect(self._filter)
        self.service = QComboBox()
        self.service.addItem("All services", "")
        for key, name in data.services():
            self.service.addItem(name, key)
        self.service.currentIndexChanged.connect(self._filter)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.dept)
        bar.addWidget(self.service)
        bar.addWidget(self.count)
        can_edit = security_auth.CURRENT_ROLE.get() in ("Admin", "Coordinator")
        self.import_btn = QPushButton("Import Excel…")
        self.import_btn.setToolTip("Update staff data from an Excel file (ID, Name, Arabic name, Position, Department, Section, Service)")
        self.import_btn.clicked.connect(self._import)
        self.import_btn.setEnabled(can_edit)
        self.template_btn = QPushButton("Export staff to Excel")
        self.template_btn.setToolTip("Save the current staff list as an Excel file in the format the import expects")
        self.template_btn.clicked.connect(self._export)
        self.arabic_btn = QPushButton("Fill missing Arabic names")
        self.arabic_btn.setToolTip("Suggest an Arabic spelling for every staff member who has none (names typed by hand are kept)")
        self.arabic_btn.clicked.connect(self._fill_arabic)
        self.arabic_btn.setEnabled(can_edit)
        bar.addWidget(self.arabic_btn)
        bar.addWidget(self.template_btn)
        bar.addWidget(self.import_btn)
        lay.addLayout(bar)
        self.table = DataTable([
            Column("id", "ID", 90),
            Column("name", "Name", stretch=True, entity="clinician"),
            Column("arabic_name", "Arabic name", 170),
            Column("position", "Position", 200),
            Column("department", "Department", 170),
            Column("service_type", "Service", 130, fmt=lambda v, r: data.service_name(v) if v else "—"),
        ], "No staff records match.")
        self.table.table.verticalHeader().setDefaultSectionSize(34)
        lay.addWidget(self.table, 1)

    def refresh(self) -> None:
        conn = db.get_connection()
        try:
            self._all = [dict(r) for r in conn.execute(
                "SELECT id, name, COALESCE(arabic_name,'') AS arabic_name, COALESCE(position,'') AS position, "
                "COALESCE(department,'') AS department, COALESCE(service_type,'') AS service_type "
                "FROM hc_staff_master ORDER BY name COLLATE NOCASE")]
        finally:
            conn.close()
        known = {r["id"] for r in self._all}                 # people who exist only in the clinical staff table
        self._all += [{**r, "arabic_name": "", "department": ""} for r in data.staff("") if r["id"] not in known]
        self._all.sort(key=lambda r: str(r["name"]).casefold())
        keep = self.dept.currentData()
        self.dept.blockSignals(True)
        self.dept.clear()
        self.dept.addItem("All departments", "")
        counts: dict[str, int] = {}
        for r in self._all:
            counts[r["department"] or "—"] = counts.get(r["department"] or "—", 0) + 1
        for d, n in sorted(counts.items(), key=lambda kv: kv[0].casefold()):
            self.dept.addItem(f"{d}  ({n})", d if d != "—" else "—")
        self.dept.setCurrentIndex(max(0, self.dept.findData(keep)))
        self.dept.blockSignals(False)
        self._filter()

    def _filter(self) -> None:
        needle = self.search.text().strip().casefold()
        dept, svc = self.dept.currentData() or "", self.service.currentData() or ""
        rows = [r for r in self._all
                if (not needle or needle in f"{r['id']} {r['name']} {r['arabic_name']} {r['position']} {r['department']}".casefold())
                and (not dept or (r["department"] or "—") == dept) and (not svc or r["service_type"] == svc)]
        self.table.set_rows(rows)
        self.count.setText(f"{len(rows)} of {len(self._all)}")

    def _fill_arabic(self) -> None:
        missing = sum(1 for r in self._all if not str(r.get("arabic_name") or "").strip())
        if not missing:
            info(self, "Arabic names", "Every staff member already has an Arabic name.")
            return
        if not confirm(self, "Arabic names", f"Fill a suggested Arabic name for {missing} staff member(s)? Names already typed are "
                       "kept, and you can correct any suggestion with the Excel import. A backup is made first.", "Fill names"):
            return
        res = staff_import.fill_missing_arabic_names()
        self.owner.status.emit(f"Arabic names filled for {res['filled']} staff member(s)")
        self.refresh()

    # ---- Excel import / export ---------------------------------------------------------------
    def _export(self) -> None:
        from .reports import export_dir
        path, _ = QFileDialog.getSaveFileName(self, i18n.tr("Export staff to Excel"),
                                              os.path.join(export_dir(), f"staff_{datetime.date.today().isoformat()}.xlsx"),
                                              i18n.tr("Excel workbook (*.xlsx)"))
        if path:
            n = staff_import.export_xlsx(path)
            self.owner.status.emit(f"Exported {n} staff record(s)")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, i18n.tr("Choose the staff Excel file"), "", i18n.tr("Excel workbook (*.xlsx)"))
        if not path:
            return
        try:
            rows, problems = staff_import.read_rows(path)
        except Exception as exc:
            warn(self, "Could not read the file", str(exc))
            return
        if problems:
            warn(self, "Could not read the file", problems[0])
            return
        result = staff_import.plan(rows)
        dlg = StaffImportDialog(self, result, os.path.basename(path))
        if dlg.exec():
            self.owner.status.emit(f"Staff import: {dlg.summary['added']} added, {dlg.summary['updated']} updated")
            self.owner.changed.emit()
            self.refresh()


class StaffImportDialog(QDialog):
    """Preview of an Excel import: what is added, what changes, what is skipped. Nothing is written until Apply."""

    def __init__(self, parent, result: dict, filename: str) -> None:
        super().__init__(parent)
        self.result, self.filename, self.summary = result, filename, {"added": 0, "updated": 0}
        self.setWindowTitle("Import staff from Excel")
        self.setMinimumSize(820, 520)
        lay = QVBoxLayout(self)
        n_new, n_upd, n_bad = len(result["new"]), len(result["updated"]), len(result["invalid"])
        head = QLabel(f"{filename}:  {result['total']} row(s)  ·  {n_new} new  ·  {n_upd} to update  ·  "
                      f"{result['unchanged']} unchanged  ·  {n_bad} skipped")
        head.setStyleSheet("font-weight:700;")
        lay.addWidget(head)
        note = QLabel("A blank cell never erases existing data and nothing is deleted. A backup is made before anything is written.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        rows = []
        for s in result["new"]:
            rows.append({"kind": "New", "id": s["id"], "name": s["name"], "what": ", ".join(f for f in ("position", "department", "service_type") if s[f]) or "—"})
        for u in result["updated"]:
            rows.append({"kind": "Update", "id": u["id"], "name": u["name"],
                         "what": "; ".join(f"{staff_import.LABELS[f]}: {a or '—'} → {b}" for f, (a, b) in u["changes"].items())})
        for b in result["invalid"]:
            rows.append({"kind": "Skipped", "id": b["id"], "name": b["name"], "what": f"Row {b['row']}: {b['reason']}"})
        self.table = DataTable([Column("kind", "Change", 90), Column("id", "ID", 90), Column("name", "Name", 220),
                                Column("what", "Details", stretch=True)], "Nothing to import.", sortable=False)
        self.table.set_rows(rows, row_color=lambda r: "#c0392b" if r["kind"] == "Skipped" else ("#15803d" if r["kind"] == "New" else None))
        lay.addWidget(self.table, 1)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = box.button(QDialogButtonBox.Ok)
        self.ok.setText("Apply import")
        self.ok.setObjectName("primary")
        self.ok.setEnabled(bool(n_new or n_upd))
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        i18n.apply(self)

    def accept(self) -> None:  # noqa: D102
        try:
            self.summary = staff_import.apply(self.result, self.filename)
        except Exception as exc:
            warn(self, "Import failed", f"{exc}\n\nNothing was changed.")
            return
        info(self, "Import complete", f"{self.summary['added']} added, {self.summary['updated']} updated. "
                                      f"Backup made first: {self.summary['backup']}")
        super().accept()


# ---------------------------------------------------------------------------------------------
class AuditTab(QWidget):
    RECORD_TYPES = ["", "request", "visit", "patient", "receipt", "setting", "backup", "export"]

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        bar = QHBoxLayout()
        self.user = QLineEdit()
        self.user.setPlaceholderText("User")
        self.user.setMaximumWidth(140)
        self.d_from = QLineEdit()
        self.d_from.setPlaceholderText("From YYYY-MM-DD")
        self.d_from.setMaximumWidth(140)
        self.d_to = QLineEdit()
        self.d_to.setPlaceholderText("To YYYY-MM-DD")
        self.d_to.setMaximumWidth(140)
        self.rtype = QComboBox()
        for t in self.RECORD_TYPES:
            self.rtype.addItem(t.title() if t else "All records", t)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search record id, note or values")
        for w in (self.user, self.d_from, self.d_to, self.q):
            w.returnPressed.connect(self.refresh)
        self.rtype.currentIndexChanged.connect(self.refresh)
        go = QPushButton("Search")
        go.clicked.connect(self.refresh)
        exp = QPushButton("Export CSV")
        exp.clicked.connect(self._export)
        for w in (self.user, self.d_from, self.d_to, self.rtype):
            bar.addWidget(w)
        bar.addWidget(self.q, 1)
        bar.addWidget(go)
        bar.addWidget(exp)
        lay.addLayout(bar)
        self.table = DataTable([
            Column("created_str", "When", 140),
            Column("user_id", "User", 100),
            Column("record_type", "Record", 80),
            Column("record_id", "ID", 120, fmt=lambda v, r: v or r.get("request_id") or ""),
            Column("action", "Action", 110),
            Column("user_note", "Note", stretch=True),
        ], "No audit events match.")
        lay.addWidget(self.table, 1)
        self._rows: list[dict] = []

    def _filters(self) -> dict[str, Any]:
        return dict(user_id=self.user.text().strip(), date_from=self.d_from.text().strip(),
                    date_to=self.d_to.text().strip(), record_type=self.rtype.currentData() or "",
                    q=self.q.text().strip(), limit=500)

    def refresh(self) -> None:
        for field in (self.d_from, self.d_to):
            t = field.text().strip()
            if t and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
                warn(self, "Date format", "Use dates like 2026-11-17.")
                return
        self._rows = db_core.query_audit_events(**self._filters())
        self.table.set_rows(self._rows)

    def _export(self) -> None:
        if not self._rows:
            info(self, "Nothing to export", "No events match the filters.")
            return
        if not privacy.confirm_export(self, "audit_log", len(self._rows)):
            return
        from .reports import export_dir
        path, _ = QFileDialog.getSaveFileName(
            self, i18n.tr("Export audit log"), os.path.join(export_dir(), f"audit_log_{datetime.date.today().isoformat()}.csv"),
            i18n.tr("CSV (*.csv)"))
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            if privacy.prefs()["watermark"]:
                w.writerow([privacy.notice()])
            w.writerow(["When", "User", "Record type", "Record id", "Action", "Note", "Old value", "New value"])
            for r in self._rows:
                w.writerow([r.get("created_str", ""), r.get("user_id", ""), r.get("record_type", ""),
                            r.get("record_id") or r.get("request_id") or "", r.get("action", ""),
                            r.get("user_note", ""), r.get("old_value_json", ""), r.get("new_value_json", "")])
        privacy.record_export("audit_log", path, len(self._rows), "csv")
        self.owner.status.emit(f"Exported {len(self._rows)} audit event(s)")


# ---------------------------------------------------------------------------------------------
class ImportTab(QWidget):
    """Check an Excel workbook first (dry run), then add only the verified visits."""

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        self.path = ""
        self.result: dict | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)

        top = QHBoxLayout()
        choose = QPushButton("Choose Excel file…")
        choose.setObjectName("primary")
        choose.clicked.connect(self._choose)
        self.file_label = QLabel("No file chosen")
        self.file_label.setObjectName("muted")
        self.file_label.setProperty("is_data", True)  # shows a file name once chosen
        self.add_btn = QPushButton("Add verified visits")
        self.add_btn.setEnabled(False)
        self.add_btn.clicked.connect(self._commit)
        top.addWidget(choose)
        top.addWidget(self.file_label, 1)
        top.addWidget(self.add_btn)
        lay.addLayout(top)

        self.summary = QLabel("Step 1: choose a workbook (.xlsx). It is checked first and nothing is added yet.")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)

        self.issues = DataTable([
            Column("severity", "Severity", 80, fmt=lambda v, r: str(v or "").title()),
            Column("category", "Finding", 230),
            Column("location", "Where", 170),
            Column("detail", "Detail", stretch=True),
            Column("action", "What happens", 260),
        ], "No findings yet.")
        lay.addWidget(self.issues, 3)
        lay.addWidget(_h("Visits that would be added (first 25)"))
        self.preview = DataTable([
            Column("visit_date", "Date", 95),
            Column("patient_pin", "PIN", 100),
            Column("service_name", "Service", stretch=True),
            Column("receipt_number", "Receipt #", 140, fmt=lambda v, r: v or "—"),
            Column("amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
        ], "Nothing new to add.")
        lay.addWidget(self.preview, 2)

    def refresh(self) -> None:
        pass  # keeps the last check on screen

    def _choose(self) -> None:
        start = os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, i18n.tr("Choose Excel workbook"), start,
                                                  i18n.tr("Excel workbook (*.xlsx)"))
        if not path:
            return
        self.path = path
        self.file_label.setText(os.path.basename(path))
        self._check()

    def _run(self, commit: bool) -> dict | None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return db.validate_or_import_excel_file(self.path, original_filename=os.path.basename(self.path),
                                                    commit=commit, service_type="all")
        except Exception as exc:
            warn(self, "Could not read the workbook", str(exc))
            return None
        finally:
            QApplication.restoreOverrideCursor()

    def _check(self) -> None:
        res = self._run(commit=False)
        self.result = res
        if res is None:
            self.add_btn.setEnabled(False)
            return
        sm = res["summary"]
        sev: dict[str, int] = {}
        for it in res["issues"]:
            sev[it.get("severity", "info")] = sev.get(it.get("severity", "info"), 0) + 1
        ready = int(sm.get("new_visits_ready") or 0)
        counts_line = (
            f"{sm.get('total_raw_rows', 0)} row(s) read  ·  {sm.get('clean_visits_ready', 0)} valid  ·  "
            f"{sm.get('already_in_db', 0)} already in the database  ·  "
            f"{sm.get('receipt_conflicts', 0)} receipt conflict(s)  ·  "
            f"{sev.get('error', 0)} error(s), {sev.get('warning', 0)} warning(s)"
        )
        verdict = f"{ready} new visit(s) ready to add." if ready else "Nothing new to add."
        self.summary.setText(counts_line + "\n" + verdict)
        order = {"error": 0, "warning": 1, "info": 2}
        self.issues.set_rows(sorted(res["issues"], key=lambda i: order.get(i.get("severity"), 3)),
                             row_color=lambda r: {"error": "#c0392b", "warning": "#b45309"}.get(r.get("severity")))
        self.preview.set_rows(res.get("preview_visits", []))
        self.add_btn.setText(f"Add {ready} verified visit(s)" if ready else "Add verified visits")
        self.add_btn.setEnabled(ready > 0)

    def _commit(self) -> None:
        if not self.result:
            return
        ready = int(self.result["summary"].get("new_visits_ready") or 0)
        question = (f"Add {ready} verified visit(s) from {os.path.basename(self.path)}?\n\n"
                    "A backup is made first. Rows with errors are left out.")
        if not confirm(self, "Add visits", question, "Add"):
            return
        res = self._run(commit=True)
        if res is None:
            return
        info(self, "Import complete",
             f"{res['committed_count']} visit(s) added.\nBackup made first: {res.get('backup', '')}")
        self.owner.status.emit(f"Imported {res['committed_count']} visit(s) from {os.path.basename(self.path)}")
        self.owner.changed.emit()
        self._check()


# ---------------------------------------------------------------------------------------------
class AboutTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        box = card()
        form = QFormLayout(box)
        form.setContentsMargins(16, 14, 16, 14)
        self.labels: dict[str, QLabel] = {}
        for key, title in (("version", "Version"), ("folder", "Data folder"), ("db", "Database"),
                           ("counts", "Records"), ("login", "Sign-in")):
            lab = QLabel("")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(lab.textInteractionFlags() | lab.textInteractionFlags().TextSelectableByMouse)
            self.labels[key] = lab
            form.addRow(title, lab)
        lay.addWidget(box)
        btns = QHBoxLayout()
        b1 = QPushButton("Open data folder")
        b1.clicked.connect(lambda: _open_folder(DATA_DIR))
        b2 = QPushButton("Open exports folder")
        b2.clicked.connect(lambda: _open_folder(self._exports()))
        btns.addWidget(b1)
        btns.addWidget(b2)
        btns.addStretch(1)
        lay.addLayout(btns)
        lay.addStretch(1)

    @staticmethod
    def _exports() -> str:
        from .reports import export_dir
        return export_dir()

    def refresh(self) -> None:
        import security_auth
        size = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0
        c = data.counts()
        self.labels["version"].setText(f"Home Care Portal {APP_VERSION} (native)")
        self.labels["folder"].setText(DATA_DIR)
        self.labels["db"].setText(f"{DB_PATH}  ({human_size(size)})")
        self.labels["counts"].setText(f"{c['patients']} patients, {c['new']} new, {c['arranging']} in arrangement, "
                                      f"{c['done']} done, {c['not_done']} not done")
        self.labels["login"].setText("Required" if security_auth.LOGIN_REQUIRED else
                                     "Switched off (development build): every action is recorded as 'local-admin'")


class UserDialog(QDialog):
    """Add a user, or edit one (name, role, active; username is fixed)."""

    def __init__(self, parent, user: dict | None = None) -> None:
        super().__init__(parent)
        self.user = user
        self.setWindowTitle("Edit user" if user else "Add user")
        self.setMinimumWidth(440)
        form = QFormLayout()
        self.username = QLineEdit(user["username"] if user else "")
        self.username.setMaxLength(security_auth.USERNAME_MAX_LENGTH)
        self.username.setEnabled(user is None)
        self.full_name = QLineEdit(user["full_name"] if user else "")
        self.full_name.setMaxLength(80)
        self.role = QComboBox()
        for r in security_auth.ROLES:
            self.role.addItem(r, r)
        if user:
            self.role.setCurrentIndex(max(0, self.role.findData(user["role"])))
        else:
            self.role.setCurrentIndex(self.role.findData("Coordinator"))
        self.active = QCheckBox("Account is active")
        self.active.setChecked(bool(user["is_active"]) if user else True)
        form.addRow("Username *", self.username)
        form.addRow("Full name", self.full_name)
        form.addRow("Role", self.role)
        if user is None:
            self.password = QLineEdit()
            self.password.setEchoMode(QLineEdit.Password)
            self.password2 = QLineEdit()
            self.password2.setEchoMode(QLineEdit.Password)
            form.addRow("Temporary password *", self.password)
            form.addRow("Confirm password *", self.password2)
        else:
            form.addRow("", self.active)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        note = QLabel("Passwords need at least 10 characters with letters and numbers. The person chooses their own "
                      "password the first time they sign in." if user is None else
                      "Use “Reset password” in the list to set a new temporary password.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Save")
        box.button(QDialogButtonBox.Ok).setObjectName("primary")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        i18n.apply(self)

    def accept(self) -> None:  # noqa: D102
        try:
            if self.user is None:
                if self.password.text() != self.password2.text():
                    warn(self, "Passwords differ", "The two passwords do not match.")
                    return
                security_auth.create_user(self.username.text(), self.full_name.text(), self.role.currentData(),
                                          self.password.text())
            else:
                security_auth.update_user(self.user["username"], full_name=self.full_name.text(),
                                          role=self.role.currentData(), is_active=self.active.isChecked())
        except (ValueError, PermissionError) as exc:
            warn(self, "Could not save user", str(exc))
            return
        super().accept()


class UsersTab(QWidget):
    """Administrators add and modify accounts here."""

    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable([
            Column("username", "Username", 150),
            Column("full_name", "Full name", stretch=True),
            Column("role", "Role", 120),
            Column("status", "Status", 120),
            Column("must_change_password", "Password", 150, fmt=lambda v, r: "Must change at sign-in" if v else "Set"),
            Column("created_at", "Created", 110,
                   fmt=lambda v, r: datetime.datetime.fromtimestamp(float(v)).strftime("%Y-%m-%d") if v else ""),
        ], "No user accounts yet.")
        self.table.table.doubleClicked.connect(lambda *_: self._edit())
        bl.addWidget(self.table)
        lay.addWidget(box, 1)
        btns = QHBoxLayout()
        add = QPushButton("Add user…")
        add.setObjectName("primary")
        add.clicked.connect(self._add)
        self.edit_btn = QPushButton("Edit user…")
        self.edit_btn.clicked.connect(self._edit)
        self.reset_btn = QPushButton("Reset password…")
        self.reset_btn.clicked.connect(self._reset)
        self.toggle_btn = QPushButton("Deactivate / activate")
        self.toggle_btn.clicked.connect(self._toggle)
        for b in (add, self.edit_btn, self.reset_btn, self.toggle_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)

    def refresh(self) -> None:
        import security_auth as sa
        self.note.setText(
            "Accounts become active when sign-in is turned on. Sign-in is currently switched off, so everyone uses the "
            "built-in administrator." if not sa.LOGIN_REQUIRED else "Only administrators see this page.")
        try:
            users = security_auth.list_users()
        except PermissionError as exc:
            warn(self, "Administrators only", str(exc))
            users = []
        rows = [{**u, "status": "Locked" if u["locked"] else ("Active" if u["is_active"] else "Disabled")} for u in users]
        self.table.set_rows(rows, row_color=lambda r: "#64748b" if not r["is_active"] else None)

    def _selected(self) -> dict | None:
        u = self.table.selected_row()
        if not u:
            warn(self, "Nothing selected", "Select a user first.")
        return u

    def _add(self) -> None:
        if UserDialog(self).exec():
            self.owner.status.emit("User added")
            self.refresh()

    def _edit(self) -> None:
        u = self._selected()
        if u and UserDialog(self, u).exec():
            self.owner.status.emit(f"User {u['username']} updated")
            self.refresh()

    def _reset(self) -> None:
        u = self._selected()
        if not u:
            return
        pw, ok = QInputDialog.getText(self, i18n.tr("Reset password"),
                                      i18n.tr(f"New temporary password for {u['username']}:"), QLineEdit.Password)
        if not ok or not pw:
            return
        try:
            security_auth.update_user(u["username"], new_password=pw)
        except (ValueError, PermissionError) as exc:
            warn(self, "Could not reset the password", str(exc))
            return
        info(self, "Password reset", "The new password is temporary: the person must choose their own at next sign-in.")
        self.refresh()

    def _toggle(self) -> None:
        u = self._selected()
        if not u:
            return
        try:
            security_auth.update_user(u["username"], is_active=not u["is_active"])
        except (ValueError, PermissionError) as exc:
            warn(self, "Could not change the account", str(exc))
            return
        self.owner.status.emit(f"User {u['username']} {'deactivated' if u['is_active'] else 'activated'}")
        self.refresh()


class ToolsScreen(Screen):
    log_session = Signal(str)  # service type, from "Log a session from this SOP"

    def __init__(self) -> None:
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        root.addLayout(title_row("Settings & Tools"))
        self.tabs = QTabWidget()
        self.backups = BackupsTab(self)
        self.receipts = ReceiptsTab(self)
        self.quality = QualityTab(self)
        self.staff = StaffTab(self)
        self.audit = AuditTab(self)
        self.importer = ImportTab(self)
        self.about = AboutTab(self)
        self.users = UsersTab(self)
        self.privacy = PrivacyTab(self)
        self.sop = SopTab(self)
        self.sop.log_session.connect(self.log_session)
        self.route = RouteTab(self)
        for w, name in ((self.backups, "Backup && restore"), (self.receipts, "Receipt cleanup"),
                        (self.importer, "Excel import"), (self.quality, "Data quality"), (self.staff, "Staff directory"), (self.sop, "Clinical SOP"), (self.route, "Route map"),
                        (self.audit, "Audit log"), (self.about, "About")):
            self.tabs.addTab(w, name)
        if security_auth.is_admin():  # user administration is for administrators only
            self.tabs.insertTab(self.tabs.count() - 1, self.users, "Users")
            self.tabs.insertTab(self.tabs.count() - 1, self.privacy, "Privacy")
        self.tabs.currentChanged.connect(lambda *_: self.tabs.currentWidget().refresh())
        root.addWidget(self.tabs, 1)

    def show_staff(self, text: str) -> None:
        self.tabs.setCurrentWidget(self.staff)
        self.staff.search.setText(text)

    def refresh(self) -> None:
        self.tabs.currentWidget().refresh()
