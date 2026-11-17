"""Shared widgets: data table, cards, empty state, message helpers."""

from __future__ import annotations

from typing import Any, Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from . import i18n
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QStackedLayout,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)


class Column:
    def __init__(self, key: str, title: str, width: int = 0, align: str = "left",
                 fmt: Callable[[Any, dict], str] | None = None, stretch: bool = False):
        self.key, self.title, self.width, self.align, self.fmt, self.stretch = key, title, width, align, fmt, stretch


class _SortItem(QTableWidgetItem):
    """Sorts numerically when a numeric sort value is given, otherwise case-insensitively."""

    def __init__(self, text: str, sort_value: Any = None):
        super().__init__(text)
        self._sort = sort_value if sort_value is not None else text.casefold()

    def __lt__(self, other: "QTableWidgetItem") -> bool:
        o = getattr(other, "_sort", other.text().casefold())
        try:
            return self._sort < o
        except TypeError:
            return str(self._sort) < str(o)


class DataTable(QWidget):
    """Read-only table with an empty-state message, sorting and multi-row selection."""

    def __init__(self, columns: Sequence[Column], empty_text: str = "Nothing to show.", parent=None,
                 sortable: bool = True):
        super().__init__(parent)
        self.columns = list(columns)
        self.sortable = sortable  # False for lists whose order is meaningful (route stops, legs)
        self.rows: list[dict] = []
        self.table = QTableWidget(0, len(self.columns))
        self.table.setHorizontalHeaderLabels([c.title for c in self.columns])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setSortingEnabled(sortable)
        self.table.setWordWrap(False)
        hdr = self.table.horizontalHeader()
        hdr.setHighlightSections(False)
        # Qt's default indicator (column 0, descending) would silently re-order every list; keep the query's order
        # until the user clicks a header.
        hdr.setSortIndicator(-1, Qt.AscendingOrder)
        for i, c in enumerate(self.columns):
            if c.stretch:
                hdr.setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                hdr.setSectionResizeMode(i, QHeaderView.Interactive)
                self.table.setColumnWidth(i, c.width or 110)
        self.empty = QLabel(empty_text)
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)
        stack = QStackedLayout(self)
        stack.setContentsMargins(0, 0, 0, 0)
        self._stack = stack
        stack.addWidget(self.table)
        stack.addWidget(self.empty)

    def set_rows(self, rows: list[dict], row_color: Callable[[dict], str | None] | None = None) -> None:
        self.rows = rows
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            color = row_color(row) if row_color else None
            for c, col in enumerate(self.columns):
                raw = row.get(col.key)
                text = col.fmt(raw, row) if col.fmt else ("" if raw is None else str(raw))
                text = i18n.tr(text)  # domain words (Cash, Urgent, ...) only; names and numbers pass through
                numeric = raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None
                item = _SortItem(text, numeric)
                if col.align == "right":
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                elif col.align == "center":
                    item.setTextAlignment(Qt.AlignCenter)
                else:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                if c == 0:
                    item.setData(Qt.UserRole, r)  # index into self.rows, stable across sorting
                if color:
                    item.setForeground(QColor(color))
                self.table.setItem(r, c, item)
        self.table.setSortingEnabled(self.sortable)
        self._stack.setCurrentIndex(0 if rows else 1)

    def selected_rows(self) -> list[dict]:
        idx = {i.row() for i in self.table.selectionModel().selectedRows()}
        out = []
        for r in sorted(idx):
            item = self.table.item(r, 0)
            if item is not None:
                out.append(self.rows[item.data(Qt.UserRole)])
        return out

    def selected_row(self) -> dict | None:
        rows = self.selected_rows()
        return rows[0] if rows else None


def card() -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    return f


def kpi(value: str, label: str, accent: str = "", icon: str = "") -> QFrame:
    """Metric card. With `accent`/`icon` it gets the coloured left edge and tinted icon tile of the old design."""
    from . import icons
    f = QFrame()
    f.setObjectName("kpiCard")
    if accent:
        f.setStyleSheet(f"QFrame#kpiCard {{ border-left: 4px solid {accent}; }}")
    row = QHBoxLayout(f)
    row.setContentsMargins(14, 12, 14, 12)
    row.setSpacing(12)
    if icon:
        tile = QLabel()
        tile.setObjectName("kpiTile")
        tile.setFixedSize(42, 42)
        tile.setAlignment(Qt.AlignCenter)
        c = QColor(accent or "#0369a1")
        tile.setStyleSheet(f"QLabel#kpiTile {{ background: rgba({c.red()},{c.green()},{c.blue()},0.13); border-radius: 10px; }}")
        tile.setPixmap(icons.pixmap(icon, 22, accent or "#0369a1"))
        row.addWidget(tile)
    col = QVBoxLayout()
    col.setSpacing(0)
    v = QLabel(value)
    v.setObjectName("kpiValue")
    lab = QLabel(label)
    lab.setObjectName("kpiLabel")
    lab.setWordWrap(True)
    col.addWidget(v)
    col.addWidget(lab)
    row.addLayout(col, 1)
    f.value_label = v  # type: ignore[attr-defined]
    return f


def title_row(text: str, *right_widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    t = QLabel(text)
    t.setObjectName("title")
    row.addWidget(t)
    row.addStretch(1)
    for w in right_widgets:
        row.addWidget(w)
    return row


def info(parent: QWidget, title: str, text: str) -> None:
    QMessageBox.information(parent, i18n.tr(title), i18n.tr(text))


def warn(parent: QWidget, title: str, text: str) -> None:
    QMessageBox.warning(parent, i18n.tr(title), i18n.tr(text))


def confirm(parent: QWidget, title: str, text: str, yes: str = "Confirm") -> bool:
    box = QMessageBox(QMessageBox.Question, i18n.tr(title), i18n.tr(text), QMessageBox.NoButton, parent)
    ok = box.addButton(i18n.tr(yes), QMessageBox.AcceptRole)
    box.addButton(i18n.tr("Cancel"), QMessageBox.RejectRole)
    box.exec()
    return box.clickedButton() is ok


class BarChart(QWidget):
    """Small native bar chart (no libraries): value axis, sparse x labels, hover tooltip."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setMouseTracking(True)
        self.points: list[tuple[str, float, str]] = []   # (axis label, value, tooltip text)
        self.empty_text = "No data for this selection."
        self._geom: list[tuple[float, float]] = []       # x start / width per bar

    def set_points(self, points: list[tuple[str, float, str]]) -> None:
        self.points = points
        self.update()

    @staticmethod
    def _nice_max(v: float) -> float:
        if v <= 0:
            return 1.0
        import math
        mag = 10 ** math.floor(math.log10(v))
        for m in (1, 2, 2.5, 5, 10):
            if v <= m * mag:
                return m * mag
        return 10 * mag

    def paintEvent(self, _ev) -> None:  # noqa: N802
        import math
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QFont, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, right, top, bottom = 38, 8, 8, 22
        area = QRectF(left, top, max(10, self.width() - left - right), max(10, self.height() - top - bottom))
        small = QFont(self.font())
        small.setPointSize(8)
        p.setFont(small)
        self._geom = []
        if not self.points or max(v for _l, v, _t in self.points) <= 0:
            p.setPen(QColor("#64748b"))
            from . import i18n
            p.drawText(self.rect(), Qt.AlignCenter, i18n.tr(self.empty_text))
            p.end()
            return
        peak = self._nice_max(max(v for _l, v, _t in self.points))
        p.setPen(QPen(QColor("#e2e8f0"), 1))
        for i in range(5):
            y = area.bottom() - area.height() * i / 4
            p.drawLine(int(area.left()), int(y), int(area.right()), int(y))
            p.setPen(QColor("#64748b"))
            label = f"{peak * i / 4:g}"
            p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, label)
            p.setPen(QPen(QColor("#e2e8f0"), 1))
        n = len(self.points)
        slot = area.width() / n
        bar_w = max(2.0, min(34.0, slot * 0.7))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0b6ea8"))
        widest = max(p.fontMetrics().horizontalAdvance(lab) for lab, _v, _t in self.points) + 10
        step = max(1, int(math.ceil(widest / max(1.0, slot))))
        for i, (lab, val, _tip) in enumerate(self.points):
            x = area.left() + slot * i + (slot - bar_w) / 2
            h = area.height() * (val / peak)
            self._geom.append((x, bar_w))
            if val > 0:
                p.drawRoundedRect(QRectF(x, area.bottom() - h, bar_w, h), 2, 2)
            if i % step == 0 or i == n - 1:
                p.setPen(QColor("#64748b"))
                p.drawText(QRectF(x + bar_w / 2 - widest / 2, area.bottom() + 3, widest, 16), Qt.AlignCenter, lab)
                p.setPen(Qt.NoPen)
        p.end()

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        x = ev.position().x()
        for (bx, bw), (_l, _v, tip) in zip(self._geom, self.points):
            if bx - 2 <= x <= bx + bw + 2:
                self.setToolTip(tip)
                return
        self.setToolTip("")
