"""Ctrl+K command palette: one box to find patients, requests, receipts, staff, and to jump to screens."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate, QVBoxLayout,
)

from . import i18n, search

KIND_LABEL = {
    "patient": "Patient", "request": "Request", "receipt": "Receipt", "staff": "Staff", "screen": "Screen",
    "command": "Command",
}


class _ResultDelegate(QStyledItemDelegate):
    """Two-line result: bold title, muted subtitle; selected rows use white text on the accent colour."""

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        text = index.data(Qt.DisplayRole) or ""
        return QSize(option.rect.width(), 46 if "\n" in text else 26)

    def paint(self, painter: QPainter, option, index) -> None:
        hit = index.data(Qt.UserRole)
        if not isinstance(hit, search.Hit):  # section heading or the empty state: default painting
            return super().paint(painter, option, index)
        painter.save()
        selected = bool(option.state & QStyle.State_Selected)
        if selected:
            painter.fillRect(option.rect, QColor("#0B6FA4"))
        elif option.state & QStyle.State_MouseOver:
            painter.fillRect(option.rect, QColor("#eef3fa"))
        text = index.data(Qt.DisplayRole) or ""
        title, _, sub = text.partition("\n")
        r = option.rect.adjusted(12, 4, -12, -4)
        bold = QFont(option.font)
        bold.setBold(True)
        painter.setFont(bold)
        painter.setPen(QColor("#ffffff" if selected else "#1b2638"))
        painter.drawText(QRect(r.left(), r.top(), r.width(), 20), Qt.AlignVCenter | Qt.AlignLeading, title)
        if sub:
            small = QFont(option.font)
            small.setPointSize(max(8, option.font.pointSize() - 1))
            painter.setFont(small)
            painter.setPen(QColor("#dbeafe" if selected else "#52606D"))
            painter.drawText(QRect(r.left(), r.top() + 20, r.width(), 18), Qt.AlignVCenter | Qt.AlignLeading, sub)
        painter.restore()


class Palette(QDialog):
    """Modal search box. Emits `chosen(hit)` and closes when a result is activated."""

    chosen = Signal(object)

    def __init__(self, parent, screens: list[tuple[str, str]], extra_commands: list[search.Hit] | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.FramelessWindowHint, True)
        self.setModal(True)
        self.setMinimumWidth(620)
        self.setStyleSheet("QDialog { background: #ffffff; border: 1px solid #b8c4d6; border-radius: 10px; }")
        self.index = search.Index()
        self.commands = search.commands(screens, extra_commands)
        self.hits: list[search.Hit] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        self.box = QLineEdit()
        self.box.setPlaceholderText("Search patients, requests, receipts, staff, or type a screen name")
        self.box.setClearButtonEnabled(True)
        self.box.textChanged.connect(self._update)
        self.box.installEventFilter(self)
        lay.addWidget(self.box)
        self.list = QListWidget()
        self.list.setMinimumHeight(300)
        self.list.setFrameShape(QListWidget.NoFrame)
        self.list.setItemDelegate(_ResultDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.itemActivated.connect(self._activate_item)
        self.list.itemClicked.connect(self._activate_item)
        lay.addWidget(self.list)
        self.hint = QLabel("↑ ↓ to move   ·   Enter to open   ·   Esc to close")
        self.hint.setObjectName("muted")
        lay.addWidget(self.hint)
        self._show_empty()
        i18n.apply(self)
        self.box.setFocus()

    # ---- content ------------------------------------------------------------------------
    def _show_empty(self) -> None:
        self.list.clear()
        self.hits = list(self.commands)
        self._fill(self.hits, heading="Go to")

    def _fill(self, hits: list[search.Hit], heading: str = "") -> None:
        self.list.clear()
        last_kind = None
        for h in hits:
            if heading and last_kind is None:
                self._heading(heading)
            elif not heading and h.kind != last_kind:
                self._heading(KIND_LABEL.get(h.kind, h.kind.title()) + ("s" if h.kind not in ("staff",) else ""))
            last_kind = h.kind
            sub = " · ".join(i18n.tr(x) for x in h.subtitle.split(" · ")) if h.subtitle else ""
            item = QListWidgetItem(h.title + (f"\n{sub}" if sub else ""))
            item.setData(Qt.UserRole, h)
            self.list.addItem(item)
        first = self._first_selectable()
        if first >= 0:
            self.list.setCurrentRow(first)
        if not hits:
            empty = QListWidgetItem(i18n.tr("No results"))
            empty.setFlags(Qt.NoItemFlags)
            self.list.addItem(empty)

    def _heading(self, text: str) -> None:
        it = QListWidgetItem(i18n.tr(text))
        it.setFlags(Qt.NoItemFlags)
        it.setForeground(QColor("#52606D"))
        f = it.font()
        f.setBold(True)
        f.setPointSize(8)
        it.setFont(f)
        self.list.addItem(it)

    def _update(self, text: str) -> None:
        text = text.strip()
        if not text:
            self._show_empty()
            return
        hits = search.match_commands(self.commands, text) + search.search(self.index, text)
        # commands first only when the text looks like a screen name; otherwise records first
        record_hits = [h for h in hits if h.kind not in ("screen", "command")]
        cmd_hits = [h for h in hits if h.kind in ("screen", "command")]
        self.hits = (cmd_hits[:3] + record_hits) if (cmd_hits and cmd_hits[0].score == 0) else (record_hits + cmd_hits[:3])
        self._fill(self.hits)
        i18n.apply(self)

    # ---- keyboard -----------------------------------------------------------------------
    def _first_selectable(self) -> int:
        for i in range(self.list.count()):
            if self.list.item(i).flags() & Qt.ItemIsSelectable:
                return i
        return -1

    def _move(self, step: int) -> None:
        n = self.list.count()
        if not n:
            return
        row = self.list.currentRow()
        for _ in range(n):
            row = (row + step) % n
            if self.list.item(row).flags() & Qt.ItemIsSelectable:
                self.list.setCurrentRow(row)
                return

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.box and ev.type() == QEvent.KeyPress:
            key = ev.key()
            if key == Qt.Key_Down:
                self._move(1)
                return True
            if key == Qt.Key_Up:
                self._move(-1)
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self._activate_item(self.list.currentItem())
                return True
        return super().eventFilter(obj, ev)

    def _activate_item(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        hit = item.data(Qt.UserRole)
        if isinstance(hit, search.Hit):
            self.accept()
            self.chosen.emit(hit)
