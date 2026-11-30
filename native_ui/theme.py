"""Design tokens and the single application stylesheet."""

import re

# Palette taken from the SGH heart logo: blue #10A0D8 and green #28A848 (see docs/UI_REVIEW_2026-11-19.md).
BRAND_BLUE = "#10A0D8"
BRAND_GREEN = "#28A848"
PRIMARY = "#0B6FA4"          # buttons and links: the logo blue darkened so white text stays readable
PRIMARY_DARK = "#095A86"
SIDEBAR = "#0B2540"          # navy tinted with the brand blue
SIDEBAR_HOVER = "#12355A"
SIDEBAR_ACTIVE = BRAND_BLUE
BG = "#F4F7FA"
SURFACE = "#ffffff"
BORDER = "#DCE3EC"
TEXT = "#102A43"
MUTED = "#52606D"
DANGER = "#C0392B"           # the only red
WARN = "#B45309"
OK = "#0B7A3B"
SELECTION = "#D8ECF8"
HEADER = "#E6F0F8"

# status cells in every list: (background, text)
STATUS_COLORS = {
    "done": ("#E3F4E8", OK), "arranging": ("#E3F1FA", "#0B5A86"), "new": ("#EEF1F4", MUTED),
    "received": ("#EEF1F4", MUTED), "not_done": ("#FBEAEA", "#9B2C22"),
}

QSS = f"""
* {{ font-family: "Segoe UI", "Tahoma", sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#content {{ background: {BG}; }}
QWidget#sidebar {{ background: {SIDEBAR}; }}
QLabel#brand {{ color: #ffffff; font-size: 13pt; font-weight: 700; }}
QLabel#brandSub {{ color: #9FC3DD; font-size: 9pt; }}
QPushButton#nav {{ background: transparent; color: #D6E6F2; border: none; text-align: left;
    padding: 0px; border-radius: 8px; margin: 1px 10px; min-height: 38px; }}
QPushButton#nav:hover {{ background: {SIDEBAR_HOVER}; }}
QPushButton#nav:checked {{ background: {SIDEBAR_ACTIVE}; }}
QFrame#logoTile {{ background: #ffffff; border-radius: 10px; }}
QFrame#userCard {{ background: {SIDEBAR_HOVER}; border-radius: 10px; margin: 6px 10px 4px 10px; }}
QLabel#avatar {{ background: {SIDEBAR_ACTIVE}; color: #ffffff; border-radius: 15px; font-weight: 600; }}
QLabel#userName {{ color: #ffffff; font-weight: 600; }}
QLabel#userRole {{ color: #9FC3DD; font-size: 9pt; }}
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
QLabel#kpiValueSmall {{ font-size: 13pt; font-weight: 600; }}
QLabel#kpiLabel {{ color: {MUTED}; font-size: 9pt; }}
QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 9px;
    selection-background-color: {PRIMARY}; }}
QSpinBox#cellSpin {{ padding: 0px 2px; margin: 2px; border-radius: 4px; }}
QDateEdit {{ min-width: 96px; }}
QFrame#sectionList {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; }}
QLabel#sectionHead {{ color: {MUTED}; font-size: 8.5pt; font-weight: 600; padding: 10px 10px 4px 10px; }}
QPushButton#sectionNav {{ background: transparent; border: none; border-radius: 6px; padding: 7px 10px; text-align: left; }}
QPushButton#sectionNav:hover {{ background: #EAF4FB; }}
QPushButton#sectionNav:checked {{ background: #E1F1FA; color: {PRIMARY}; font-weight: 600; }}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTextEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {PRIMARY}; }}
QPushButton {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ background: #EAF4FB; }}
QPushButton:disabled {{ color: #9aa7b8; background: #f1f4f8; }}
QPushButton#primary {{ background: {PRIMARY}; color: #ffffff; border: 1px solid {PRIMARY}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {PRIMARY_DARK}; }}
QPushButton#danger {{ color: {DANGER}; border: 1px solid #e3b4ae; }}
QPushButton#danger:hover {{ background: #fdf0ee; }}
QPushButton#chip {{ border-radius: 12px; padding: 4px 12px; }}
QPushButton#chip:checked {{ background: {PRIMARY}; color: #ffffff; border: 1px solid {PRIMARY}; }}
QTableWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px;
    gridline-color: #edf1f6; alternate-background-color: #F7FAFC; selection-background-color: {SELECTION};
    selection-color: {TEXT}; }}
QTableWidget::item {{ padding: 0 8px; }}
QHeaderView::section {{ background: {HEADER}; border: none; border-bottom: 1px solid {BORDER};
    padding: 7px 8px; font-weight: 600; color: #243B53; }}
QTabBar::tab {{ background: transparent; padding: 8px 14px; border-bottom: 2px solid transparent; color: {MUTED}; }}
QTabBar::tab:selected {{ color: {PRIMARY}; border-bottom: 2px solid {PRIMARY}; font-weight: 600; }}
QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QToolTip {{ background: {SIDEBAR}; color: #ffffff; border: none; padding: 4px 8px; }}
"""


def qss(rtl: bool = False, scale: int | None = None) -> str:
    """Application stylesheet. Identical in both directions on purpose: re-applying a stylesheet re-polishes every
    widget (seconds on a full window), and nothing in it needs to change for right-to-left.

    `scale` is the text size in percent (100 / 115 / 130, Settings & Tools > About); every point size grows with it.
    """
    if scale is None:
        from . import ui_prefs
        scale = ui_prefs.text_size()
    if scale == 100:
        return QSS
    return _PT.sub(lambda m: f"{float(m.group(1)) * scale / 100:.1f}pt", QSS)


_PT = re.compile(r"(\d+(?:\.\d+)?)pt")
