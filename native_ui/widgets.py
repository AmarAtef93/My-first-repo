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


def kpi(value: str, label: str) -> QFrame:
    f = card()
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 12, 16, 12)
    v = QLabel(value)
    v.setObjectName("kpiValue")
    lab = QLabel(label)
    lab.setObjectName("kpiLabel")
    lay.addWidget(v)
    lay.addWidget(lab)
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
