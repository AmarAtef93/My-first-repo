"""Design tokens and the single application stylesheet."""

PRIMARY = "#0b6ea8"
PRIMARY_DARK = "#08577f"
SIDEBAR = "#0f1b2d"
SIDEBAR_HOVER = "#1a2b45"
BG = "#f4f7fb"
SURFACE = "#ffffff"
BORDER = "#d9e1ec"
TEXT = "#1b2638"
MUTED = "#64748b"
DANGER = "#c0392b"
WARN = "#b45309"
OK = "#15803d"

QSS = f"""
* {{ font-family: "Segoe UI", "Tahoma", sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#content {{ background: {BG}; }}
QWidget#sidebar {{ background: {SIDEBAR}; }}
QLabel#brand {{ color: #ffffff; font-size: 13pt; font-weight: 600; }}
QLabel#brandSub {{ color: #9fb3cc; font-size: 9pt; }}
QPushButton#nav {{ background: transparent; color: #cfd9e8; border: none; text-align: left;
    padding: 10px 16px; border-radius: 6px; margin: 1px 10px; }}
QPushButton#nav:hover {{ background: {SIDEBAR_HOVER}; }}
QPushButton#nav:checked {{ background: {PRIMARY}; color: #ffffff; font-weight: 600; }}
QLabel#navFoot {{ color: #9fb3cc; font-size: 9pt; padding: 8px 16px; }}
QLabel#title {{ font-size: 15pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
QLabel#kpiValue {{ font-size: 18pt; font-weight: 600; }}
QLabel#kpiLabel {{ color: {MUTED}; font-size: 9pt; }}
QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 5px; padding: 5px 8px;
    selection-background-color: {PRIMARY}; }}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTextEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {PRIMARY}; }}
QPushButton {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 5px; padding: 6px 14px; }}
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
QHeaderView::section {{ background: #eaf0f8; border: none; border-bottom: 1px solid {BORDER};
    padding: 7px 8px; font-weight: 600; color: #33415a; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; border-bottom: 2px solid transparent; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {PRIMARY}; border-bottom: 2px solid {PRIMARY}; font-weight: 600; }}
QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QToolTip {{ background: {SIDEBAR}; color: #ffffff; border: none; padding: 4px 8px; }}
"""


def qss(rtl: bool = False) -> str:
    """Application stylesheet; sidebar text aligns to the right in right-to-left mode."""
    return QSS.replace("text-align: left;", "text-align: right;") if rtl else QSS
