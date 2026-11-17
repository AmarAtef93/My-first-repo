"""Design tokens and the single application stylesheet."""

PRIMARY = "#0369a1"
PRIMARY_DARK = "#075985"
SIDEBAR = "#0f172a"
SIDEBAR_HOVER = "#1e293b"
SIDEBAR_ACTIVE = "#0284c7"
BG = "#f4f6f9"
SURFACE = "#ffffff"
BORDER = "#dce3ec"
TEXT = "#0f172a"
MUTED = "#475569"
DANGER = "#c0392b"
WARN = "#b45309"
OK = "#15803d"

QSS = f"""
* {{ font-family: "Segoe UI", "Tahoma", sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#content {{ background: {BG}; }}
QWidget#sidebar {{ background: {SIDEBAR}; }}
QLabel#brand {{ color: #ffffff; font-size: 13pt; font-weight: 700; }}
QLabel#brandSub {{ color: #94a3b8; font-size: 9pt; }}
QPushButton#nav {{ background: transparent; color: #e2e8f0; border: none; text-align: left;
    padding: 0px; border-radius: 8px; margin: 1px 10px; min-height: 38px; }}
QPushButton#nav:hover {{ background: {SIDEBAR_HOVER}; }}
QPushButton#nav:checked {{ background: {SIDEBAR_ACTIVE}; }}
QFrame#logoTile {{ background: #ffffff; border-radius: 10px; }}
QFrame#userCard {{ background: #1e293b; border-radius: 10px; margin: 6px 10px 4px 10px; }}
QLabel#avatar {{ background: {SIDEBAR_ACTIVE}; color: #ffffff; border-radius: 15px; font-weight: 600; }}
QLabel#userName {{ color: #ffffff; font-weight: 600; }}
QLabel#userRole {{ color: #94a3b8; font-size: 9pt; }}
QWidget#topbar {{ background: {SURFACE}; border-bottom: 1px solid {BORDER}; }}
QLabel#pageTitle {{ font-size: 13pt; font-weight: 600; }}
QPushButton#topbtn {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 12px; }}
QPushButton#topbtn:hover {{ background: #f1f5f9; }}
QFrame#kpiCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#kpiTile {{ border-radius: 10px; }}
QLabel#navFoot {{ color: #9fb3cc; font-size: 9pt; padding: 8px 16px; }}
QLabel#title {{ font-size: 15pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#kpiValue {{ font-size: 18pt; font-weight: 600; }}
QLabel#kpiLabel {{ color: {MUTED}; font-size: 9pt; }}
QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 9px;
    selection-background-color: {PRIMARY}; }}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTextEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {PRIMARY}; }}
QPushButton {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ background: #eef3fa; }}
QPushButton:disabled {{ color: #9aa7b8; background: #f1f4f8; }}
QPushButton#primary {{ background: {PRIMARY}; color: #ffffff; border: 1px solid {PRIMARY}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {PRIMARY_DARK}; }}
QPushButton#danger {{ color: {DANGER}; border: 1px solid #e3b4ae; }}
QPushButton#danger:hover {{ background: #fdf0ee; }}
QPushButton#chip {{ border-radius: 12px; padding: 4px 12px; }}
QPushButton#chip:checked {{ background: {PRIMARY}; color: #ffffff; border: 1px solid {PRIMARY}; }}
QTableWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px;
    gridline-color: #edf1f6; alternate-background-color: #f8fafd; selection-background-color: #d6e9f7;
    selection-color: {TEXT}; }}
QTableWidget::item {{ padding: 0 8px; }}
QHeaderView::section {{ background: #eaf0f8; border: none; border-bottom: 1px solid {BORDER};
    padding: 7px 8px; font-weight: 600; color: #33415a; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; border-bottom: 2px solid transparent; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {PRIMARY}; border-bottom: 2px solid {PRIMARY}; font-weight: 600; }}
QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QToolTip {{ background: {SIDEBAR}; color: #ffffff; border: none; padding: 4px 8px; }}
"""


def qss(rtl: bool = False) -> str:
    """Application stylesheet. Identical in both directions on purpose: re-applying a stylesheet re-polishes every
    widget (seconds on a full window), and nothing in it needs to change for right-to-left."""
    return QSS
