"""Settings & Tools: backups and restore, receipt cleanup, data quality, staff directory, audit log, about."""

from __future__ import annotations


from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QTabWidget, QVBoxLayout,
)

import security_auth
from ..widgets import title_row
from .base import Screen
from .privacy_tab import PrivacyTab
from .route_view import RouteTab
from .mobile_tab import MobileTab
from .sop_view import SopTab


from .tools_common import _h, _open_folder, human_size, backup_reason  # noqa: F401  (re-exported)
from .backups_tab import BackupsTab  # noqa: F401  (re-exported)
from .receipts_tab import ReceiptsTab  # noqa: F401  (re-exported)
from .quality_tab import QualityTab  # noqa: F401  (re-exported)
from .staff_tab import StaffTab, StaffImportDialog  # noqa: F401  (re-exported)
from .audit_tab import AuditTab  # noqa: F401  (re-exported)
from .import_tab import ImportTab  # noqa: F401  (re-exported)
from .about_tab import AboutTab  # noqa: F401  (re-exported)
from .users_tab import UserDialog, UsersTab  # noqa: F401  (re-exported)


__all__ = ["ToolsScreen", "BackupsTab", "ReceiptsTab", "QualityTab", "StaffTab", "StaffImportDialog", "AuditTab", "ImportTab",
           "AboutTab", "UserDialog", "UsersTab", "_h", "_open_folder", "human_size", "backup_reason"]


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
        self.mobile = MobileTab(self)
        for w, name in ((self.backups, "Backup && restore"), (self.receipts, "Receipt cleanup"),
                        (self.importer, "Excel import"), (self.quality, "Data quality"), (self.staff, "Staff directory"), (self.sop, "Clinical SOP"), (self.route, "Route map"), (self.mobile, "Mobile app"),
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
