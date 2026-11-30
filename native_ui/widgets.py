"""Shared widgets: data table, cards, empty state, message helpers."""

from __future__ import annotations

from typing import Any, Callable, Sequence

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from . import i18n, theme
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QStackedLayout,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)


class _Bus(QObject):
    """Any table anywhere tells the main window "show me details of this patient / clinician / ..."."""
    entity_requested = Signal(str, str, object)   # kind, value, the clicked row
    data_changed = Signal()                       # something was merged or edited outside a screen: refresh everything
    undo_offered = Signal(object)                 # an undoable action just happened (see native_ui/undo.py)


BUS = _Bus()

# column key -> what a click on it opens in the details side panel
ENTITY_BY_KEY = {
    "patient_name": "patient", "patient_pin": "patient", "pin": "patient",
    "staff_name": "clinician", "assigned_staff_id": "clinician", "doctor_id": "clinician",
    "service_type": "service", "service_name": "service",
    "receipt_number": "receipt", "request_id": "request", "id": "request",
}


KEEP_WIDTH_KEYS = {"id", "request_id", "scheduled_at", "visit_date", "received_at", "date",
                   "amount", "total_amount", "visit_amount", "remaining_amount",
                   "pin", "patient_pin", "phone", "mobile", "caller_phone", "receipt_number"}   # read digit by digit


DATE_KEYS = {"scheduled_at", "visit_date", "received_at", "date", "last", "next_visit_date", "last_visit_date"}
_ISO_DAY = __import__("re").compile(r"^(\d{4}-\d{2}-\d{2})(.*)$", __import__("re").S)


def friendly_day(iso: str, today: "Any" = None) -> str:
    """'Today', 'Tomorrow', 'Yesterday', or 'Wed 19 Nov' (with the year when it is not this year), in the interface
    language; the digits stay Western, as on the Dashboard chart. Anything that is not an ISO date is returned as is."""
    import datetime
    try:
        d = datetime.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    today = today or datetime.date.today()
    near = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((d - today).days)
    if near:
        return i18n.tr(near)
    from PySide6.QtCore import QLocale
    loc = QLocale(QLocale.Arabic, QLocale.Egypt) if i18n.is_rtl() else QLocale(QLocale.English, QLocale.UnitedKingdom)
    text = f"{loc.dayName(d.isoweekday(), QLocale.ShortFormat)} {d.day} {loc.monthName(d.month, QLocale.ShortFormat)}"
    return text + (f" {d.year}" if d.year != today.year else "")


class Column:
    def __init__(self, key: str, title: str, width: int = 0, align: str = "left",
                 fmt: Callable[[Any, dict], str] | None = None, stretch: bool = False, entity: str | None = None,
                 keep: bool | None = None, due: bool = False):
        self.key, self.title, self.width, self.align, self.fmt, self.stretch = key, title, width, align, fmt, stretch
        # due: the date of an open visit; today's is marked, a past one is overdue (red)
        self.due = due
        # keep: never narrower than `width` when space is short (request numbers, dates); default for ids and dates
        self.keep = keep if keep is not None else key in KEEP_WIDTH_KEYS
        # entity: "patient" | "clinician" | "service" | "receipt" | "request" | "" (none); None = decide from the key
        self.entity = entity if entity is not None else ENTITY_BY_KEY.get(key, "")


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


_DOTS: dict[str, Any] = {}


def service_dot(service_type: str) -> Any:
    """A small round icon in the service's colour (shown before the service name in every list)."""
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from db_visits import HOMECARE_SERVICES
    color = (HOMECARE_SERVICES.get(service_type) or {}).get("color")
    if not color:
        return None
    if color not in _DOTS:
        pm = QPixmap(12, 12)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(1, 1, 10, 10)
        p.end()
        _DOTS[color] = QIcon(pm)
    return _DOTS[color]


STATUS_KEYS = {"status", "to_status"}
PERSON_KEYS = {"name", "patient_name", "staff_name", "caller_name", "doctor_name", "name_ar", "patient_name_ar",
               "clinician", "clinician_name", "assigned_staff_name"}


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
        # Every column can be resized by hand. Until the user does, the columns share the width in proportion, so a
        # wide name column does not leave the other data squeezed together at the far end of the row.
        self._user_sized = False
        self._fitting = False
        hdr.setStretchLastSection(False)
        for i, c in enumerate(self.columns):
            hdr.setSectionResizeMode(i, QHeaderView.Interactive)
            self.table.setColumnWidth(i, self._base_width(c))
        hdr.sectionResized.connect(self._section_resized)
        hdr.setDefaultAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        for i, c in enumerate(self.columns):  # header text lines up with its column
            hi = self.table.horizontalHeaderItem(i)
            if hi is not None:
                hi.setTextAlignment(self._alignment(c))
        self.table.setMouseTracking(True)
        self.table.cellEntered.connect(self._hover_cell)
        self.table.cellClicked.connect(self._cell_clicked)
        self.empty = QLabel(empty_text)
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignCenter)
        # long lists: the first PAGE_SIZE rows are created, "Show more" adds the next page (creating thousands of
        # cells at once is what made big lists slow); sorting then works on the whole list, not just what is shown
        self._shown = 0
        self._row_color: Callable[[dict], str | None] | None = None
        self._sort_key: tuple[str, bool] | None = None
        self.more_btn = QPushButton("")
        self.more_btn.setFlat(True)
        self.more_btn.setCursor(Qt.PointingHandCursor)
        self.more_btn.clicked.connect(self.show_more)
        self.more_btn.hide()
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(2)
        pl.addWidget(self.table, 1)
        pl.addWidget(self.more_btn)
        hdr.sectionClicked.connect(self._header_clicked)
        stack = QStackedLayout(self)
        stack.setContentsMargins(0, 0, 0, 0)
        self._stack = stack
        stack.addWidget(page)
        # the empty state: the message, and optionally one button that does the obvious next thing
        empty_box = QWidget()
        el = QVBoxLayout(empty_box)
        el.addStretch(1)
        el.addWidget(self.empty)
        self.empty_btn = QPushButton("")
        self.empty_btn.setObjectName("primary")
        self.empty_btn.hide()
        brow = QHBoxLayout()
        brow.addStretch(1)
        brow.addWidget(self.empty_btn)
        brow.addStretch(1)
        el.addLayout(brow)
        el.addStretch(1)
        stack.addWidget(empty_box)

        # remembered layout: widths and sort column the user chose last time for this table
        self.state_key = "|".join(c.key for c in self.columns) + "|" + empty_text
        self._restore_layout()
        hdr.sortIndicatorChanged.connect(self._remember_sort)

    def _restore_layout(self) -> None:
        from . import ui_prefs
        st = ui_prefs.table_state(self.state_key)
        widths = st.get("widths") or {}
        if widths and all(c.key in widths for c in self.columns):
            self._fitting = True
            try:
                for i, c in enumerate(self.columns):
                    self.table.setColumnWidth(i, max(40, int(widths[c.key])))
            finally:
                self._fitting = False
            self._user_sized = True
        self._saved_sort = st.get("sort") if self.sortable else None

    def _save_layout(self) -> None:
        from . import ui_prefs
        try:
            st = ui_prefs.table_state(self.state_key)
            if self._user_sized:
                st["widths"] = {c.key: self.table.columnWidth(i) for i, c in enumerate(self.columns)}
            if self._saved_sort:
                st["sort"] = self._saved_sort
            ui_prefs.set_table_state(self.state_key, st)
        except RuntimeError:                       # the table was already deleted
            pass

    def _remember_sort(self, section: int, order: Any) -> None:
        if self._fitting or not self.sortable or not (0 <= section < len(self.columns)):
            return
        self._saved_sort = {"key": self.columns[section].key, "asc": order == Qt.AscendingOrder}
        self._save_layout()

    def reset_layout(self) -> None:
        """Forget the remembered widths and sort for this table (back to the automatic layout)."""
        from . import ui_prefs
        ui_prefs.set_table_state(self.state_key, {})
        self._user_sized, self._saved_sort = False, None
        self._autofit()

    def set_empty_action(self, text: str, slot: Callable[[], Any]) -> None:
        """Show a button under the empty-state message ("Back up now", "Load today's visits")."""
        self.empty_btn.setText(text)
        self.empty_btn.clicked.connect(lambda *_: slot())
        self.empty_btn.show()

    @staticmethod
    def _base_width(col: "Column") -> int:
        return max(col.width or 0, 170) if col.stretch else (col.width or 110)

    def _section_resized(self, *_: object) -> None:
        if not self._fitting:
            self._user_sized = True          # the user took over: stop adjusting this table
            from PySide6.QtCore import QTimer
            if not getattr(self, "_save_pending", False):
                self._save_pending = True
                QTimer.singleShot(400, self._flush_save)

    def _flush_save(self) -> None:
        self._save_pending = False
        self._save_layout()

    @staticmethod
    def _is_person(col: "Column") -> bool:
        """Columns holding people's names: shown exactly as typed, never translated."""
        return col.entity in ("patient", "clinician") or col.key in PERSON_KEYS

    def _is_fixed(self, col: "Column") -> bool:
        """Columns that must never be cut: request numbers, dates, amounts and other numbers."""
        return col.keep or col.align == "right"

    def _measure(self) -> None:
        """Natural width of each column from what it shows: its heading, and the text of the rows on screen."""
        try:
            hfm = self.table.horizontalHeader().fontMetrics()
            fm = self.table.fontMetrics()
        except RuntimeError:
            return
        sample = min(self.table.rowCount(), 300)
        natural, minimum = [], []
        for i, c in enumerate(self.columns):
            head = hfm.horizontalAdvance(i18n.tr(c.title)) + 30           # padding and the sort arrow
            cells = []
            for r in range(sample):
                it = self.table.item(r, i)
                if it is not None and it.text():
                    cells.append(fm.horizontalAdvance(it.text()) + 34 + (20 if not it.icon().isNull() else 0))   # cell padding, focus frame
            cells.sort()
            if self._is_fixed(c):          # numbers and dates: the widest value, whole
                content = cells[-1] if cells else 0
                nat = min(max(self._base_width(c) if not cells else 0, head, content), 280)
                natural.append(nat)
                minimum.append(nat)
            else:                          # text: room for most values (a few very long notes may be cut, tooltip has all)
                content = cells[int(len(cells) * 0.9)] if cells else 0
                nat = min(max(self._base_width(c) if not cells else 0, head, content, 56), 380)
                natural.append(nat)
                minimum.append(min(nat, max(head, 72)))
        self._natural, self._minimum = natural, minimum

    def _autofit(self) -> None:
        """Size the columns to their content: numbers and dates whole, every heading readable, and the text columns
        sharing what is left in proportion to how much they hold (an almost empty column stays narrow)."""
        if self._user_sized or not self.columns:
            return
        try:
            vbar = self.table.verticalScrollBar()
        except RuntimeError:                  # the table was deleted before this deferred call ran (e.g. a rebuilt panel)
            return
        needs_bar = vbar.maximum() > 0 and not vbar.isVisible()        # the scrollbar is about to take its width
        total_w = self.table.viewport().width() - (vbar.sizeHint().width() if needs_bar else 0) - 4
        if not self.rows or not getattr(self, "_natural", None):
            base = [self._base_width(c) for c in self.columns]      # no data yet: the declared proportions
            scale = max(0.65, total_w / sum(base)) if sum(base) else 1
            widths = [b if (c.keep and scale < 1) else int(b * scale) for b, c in zip(base, self.columns)]
        else:
            nat, mins = self._natural, self._minimum
            text = [i for i, c in enumerate(self.columns) if not self._is_fixed(c)]
            if total_w >= sum(nat):           # room to spare: it goes to the text columns
                widths = list(nat)
                grow = text or list(range(len(nat)))
                share = sum(nat[i] for i in grow) or 1
                spare = total_w - sum(nat)
                for i in grow:
                    widths[i] += int(spare * nat[i] / share)
            else:                             # short of room: text columns give up width, never below their heading
                widths = list(mins)
                spare = max(0, total_w - sum(mins))
                give = sum(nat[i] - mins[i] for i in text) or 1
                for i in text:
                    widths[i] += int(min(nat[i] - mins[i], spare * (nat[i] - mins[i]) / give))
        self._fitting = True
        try:
            for i, w in enumerate(widths):
                self.table.setColumnWidth(i, w)
        except RuntimeError:
            return
        finally:
            self._fitting = False

    def resizeEvent(self, ev) -> None:  # noqa: N802
        super().resizeEvent(ev)
        self._autofit()

    def showEvent(self, ev) -> None:  # noqa: N802
        super().showEvent(ev)
        self._autofit()

    def _entity_of(self, c: int, row: dict | None) -> tuple[str, str]:
        col = self.columns[c]
        kind = col.entity
        if not kind or row is None:
            return "", ""
        raw = row.get(col.key)
        if kind == "clinician" and col.key == "name":
            raw = row.get("id")  # the staff directory lists the person by name; the id is the key
        if kind == "patient" and col.key == "name":
            raw = row.get("pin") or raw
        if raw is None or str(raw).strip() in ("", "—"):
            if kind == "clinician":      # unassigned: nothing to show
                return "", ""
            return "", ""
        if col.key == "id" and not str(raw).startswith("REQ"):
            return "", ""
        return kind, str(raw)

    def _row_at(self, r: int) -> dict | None:
        item = self.table.item(r, 0)
        if item is None:
            return None
        idx = item.data(Qt.UserRole)
        return self.rows[idx] if isinstance(idx, int) and 0 <= idx < len(self.rows) else None

    def _hover_cell(self, r: int, c: int) -> None:
        kind, _v = self._entity_of(c, self._row_at(r))
        self.table.viewport().setCursor(Qt.PointingHandCursor if kind else Qt.ArrowCursor)

    def _cell_clicked(self, r: int, c: int) -> None:
        row = self._row_at(r)
        kind, value = self._entity_of(c, row)
        if kind:
            BUS.entity_requested.emit(kind, value, row)

    @staticmethod
    def _alignment(col: "Column"):
        """Leading/trailing instead of left/right, so Arabic (right-to-left) mirrors automatically."""
        if col.align == "right":
            return Qt.AlignTrailing | Qt.AlignVCenter
        if col.align == "center":
            return Qt.AlignHCenter | Qt.AlignVCenter
        return Qt.AlignLeading | Qt.AlignVCenter

    PAGE_SIZE = 500

    @property
    def paged(self) -> bool:
        return len(self.rows) > self.PAGE_SIZE

    def set_rows(self, rows: list[dict], row_color: Callable[[dict], str | None] | None = None) -> None:
        saved = getattr(self, "_saved_sort", None)
        keys = [c.key for c in self.columns]
        if saved and saved.get("key") in keys:     # the sort the user chose last time for this table
            key, asc = saved["key"], bool(saved.get("asc", True))

            def k(row: dict):
                v = row.get(key)
                return (0, v) if isinstance(v, (int, float)) and not isinstance(v, bool) else (1, str(v or "").casefold())
            rows = sorted(rows, key=k, reverse=not asc)
        self.rows = rows
        self._row_color = row_color
        self._sort_key = (saved["key"], bool(saved.get("asc", True))) if saved and saved.get("key") in keys else None
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self._shown = 0
        self._fill(min(len(rows), self.PAGE_SIZE))
        # a short list sorts itself in the widget; a paged one is sorted as a whole by _header_clicked
        self.table.setSortingEnabled(self.sortable and not self.paged)
        if self._sort_key:
            self._fitting = True                     # showing the remembered sort is not a new choice to save
            try:
                self.table.horizontalHeader().setSortIndicator(
                    keys.index(self._sort_key[0]), Qt.AscendingOrder if self._sort_key[1] else Qt.DescendingOrder)
            finally:
                self._fitting = False
        self._stack.setCurrentIndex(0 if rows else 1)
        self._measure()                          # widths follow the new content
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._autofit)      # the vertical scrollbar may have appeared: refit

    def show_more(self) -> None:
        """Add the next page of rows."""
        self._fill(min(len(self.rows), self._shown + self.PAGE_SIZE))

    def _update_more(self) -> None:
        left = len(self.rows) - self._shown
        self.more_btn.setVisible(left > 0)
        if left > 0:
            self.more_btn.setText(f"Showing {self._shown} of {len(self.rows)}. Show {min(left, self.PAGE_SIZE)} more")

    def _header_clicked(self, section: int) -> None:
        if not (self.sortable and self.paged):
            return
        key = self.columns[section].key
        asc = not (self._sort_key == (key, True))

        def k(row: dict):
            v = row.get(key)
            return (0, v) if isinstance(v, (int, float)) and not isinstance(v, bool) else (1, str(v or "").casefold())
        self.rows = sorted(self.rows, key=k, reverse=not asc)
        self._sort_key = (key, asc)
        shown = max(self._shown, self.PAGE_SIZE)
        self.table.setRowCount(0)
        self._shown = 0
        self._fill(min(len(self.rows), shown))
        self.table.horizontalHeader().setSortIndicator(section, Qt.AscendingOrder if asc else Qt.DescendingOrder)

    def _fill(self, upto: int) -> None:
        """Create table rows for self.rows[self._shown:upto]."""
        rows, row_color = self.rows, self._row_color
        import datetime
        today = datetime.date.today().isoformat()
        start = self._shown
        if upto <= start:
            self._update_more()
            return
        sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(upto)
        for r in range(start, upto):
            row = rows[r]
            color = row_color(row) if row_color else None
            for c, col in enumerate(self.columns):
                raw = row.get(col.key)
                text = col.fmt(raw, row) if col.fmt else ("" if raw is None else str(raw))
                if not self._is_person(col):  # interface words (Cash, Urgent, ...); a name like "Father of Rania" stays
                    text = i18n.tr(text)
                numeric = raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None
                day = _ISO_DAY.match(text) if col.key in DATE_KEYS else None
                if day:                      # "Wed 19 Nov 10:00"; sorts and reads in full on hover as the real date
                    iso = day.group(1)
                    item = _SortItem(friendly_day(iso) + day.group(2), text)
                    item.setToolTip(text)
                else:
                    item = _SortItem(text, numeric)
                item.setTextAlignment(self._alignment(col))
                if c == 0:
                    item.setData(Qt.UserRole, r)  # index into self.rows, stable across sorting
                # hovering shows the whole text when a narrow column cuts it (a long name, a note)
                full = text if (len(text) > 12 and not self._is_fixed(col)) else ""
                if col.entity:
                    item.setToolTip((full + "\n" if full else "") + i18n.tr("Click to see details"))
                elif full:
                    item.setToolTip(full)
                if col.key == "service_type" and raw:
                    dot = service_dot(str(raw))
                    if dot is not None:
                        item.setIcon(dot)
                marked = bool(day and col.due and iso <= today)
                if marked:
                    if iso == today:         # due today: bold, in the primary blue
                        f = item.font()
                        f.setBold(True)
                        item.setFont(f)
                        item.setForeground(QColor(theme.PRIMARY))
                    else:                    # past and still open: overdue
                        item.setForeground(QColor(theme.DANGER))
                        item.setToolTip(text + "  ·  " + i18n.tr("Overdue"))
                if col.key in STATUS_KEYS and str(raw or "") in theme.STATUS_COLORS:
                    bg, fg = theme.STATUS_COLORS[str(raw)]
                    item.setBackground(QColor(bg))
                    item.setForeground(QColor(fg))
                elif color and not marked:
                    item.setForeground(QColor(color))
                self.table.setItem(r, c, item)
        self.table.setUpdatesEnabled(True)
        self.table.setSortingEnabled(sorting)
        self._shown = upto
        self._update_more()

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


class KpiCard(QFrame):
    """Metric card. With `accent`/`icon` it has the coloured edge and tinted tile of the old design.

    Give it a target with `set_action(callback, hint)` and it becomes clickable: hand cursor, hover
    highlight, tooltip, Enter/Space from the keyboard.
    """

    from PySide6.QtCore import Signal as _Signal
    clicked = _Signal()

    def __init__(self, value: str, label: str, accent: str = "", icon: str = "", compact: bool = False) -> None:
        super().__init__()
        from . import icons
        self.accent = accent or "#0B6FA4"
        self.icon_name = icon
        self._action_set = False
        self.setObjectName("kpiCard")
        self.setAttribute(Qt.WA_Hover, True)
        self._restyle(False)
        row = QHBoxLayout(self)
        self.tile = None
        if compact:              # one slim line: icon, number, label (screens that need the height for work)
            row.setContentsMargins(12, 6, 12, 6)
            row.setSpacing(8)
            if icon:
                ic = QLabel()
                ic.setPixmap(icons.pixmap(icon, 18, self.accent))
                ic.setAttribute(Qt.WA_TransparentForMouseEvents)
                row.addWidget(ic)
            self.value_label = QLabel(value)
            self.value_label.setObjectName("kpiValueSmall")
            self.value_label.setAttribute(Qt.WA_TransparentForMouseEvents)
            lab = QLabel(label)
            lab.setObjectName("kpiLabel")
            lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            row.addWidget(self.value_label)
            row.addWidget(lab, 1)
            return
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)
        if icon:
            self.tile = QLabel()
            self.tile.setObjectName("kpiTile")
            self.tile.setFixedSize(42, 42)
            self.tile.setAlignment(Qt.AlignCenter)
            self.tile.setAttribute(Qt.WA_TransparentForMouseEvents)
            self._tile_style(0.13)
            self.tile.setPixmap(icons.pixmap(icon, 22, self.accent))
            row.addWidget(self.tile)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("kpiValue")
        self.value_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        lab = QLabel(label)
        lab.setObjectName("kpiLabel")
        lab.setWordWrap(True)
        lab.setAttribute(Qt.WA_TransparentForMouseEvents)
        col.addWidget(self.value_label)
        col.addWidget(lab)
        row.addLayout(col, 1)

    def _tile_style(self, alpha: float) -> None:
        if self.tile is not None:
            c = QColor(self.accent)
            self.tile.setStyleSheet(f"QLabel#kpiTile {{ background: rgba({c.red()},{c.green()},{c.blue()},{alpha}); border-radius: 10px; }}")

    def _restyle(self, hot: bool) -> None:
        edge = f"border-left: 4px solid {self.accent};"
        if hot and self._action_set:
            self.setStyleSheet(f"QFrame#kpiCard {{ {edge} border-color: {self.accent}; background: #f8fbff; }}")
        else:
            self.setStyleSheet(f"QFrame#kpiCard {{ {edge} }}")

    def set_action(self, callback, hint: str) -> None:
        from . import i18n
        self._action_set = True
        self.clicked.connect(callback)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(i18n.tr(hint))
        self.setFocusPolicy(Qt.StrongFocus)

    def enterEvent(self, ev) -> None:  # noqa: N802
        self._restyle(True)
        self._tile_style(0.26 if self._action_set else 0.13)
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:  # noqa: N802
        self._restyle(False)
        self._tile_style(0.13)
        super().leaveEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if self._action_set and ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev) -> None:  # noqa: N802
        if self._action_set and ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(ev)


def kpi(value: str, label: str, accent: str = "", icon: str = "", compact: bool = False) -> KpiCard:
    return KpiCard(value, label, accent, icon, compact)


def title_row(text: str, *right_widgets: QWidget) -> QHBoxLayout:
    """The page's action buttons, right-aligned. The page name itself is shown once, in the top bar, so the
    in-page title label is kept (for code that looks it up) but hidden."""
    row = QHBoxLayout()
    t = QLabel(text)
    t.setObjectName("title")
    t.hide()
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
    """Native bar chart: hover highlight with value, click to drill down, animated changes.

    Points are (axis label, value, tooltip). `bar_clicked(index)` fires on a click; `selected` marks a bar.
    """

    from PySide6.QtCore import Signal as _Signal
    bar_clicked = _Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from PySide6.QtCore import QVariantAnimation
        self.setMinimumHeight(150)
        self.setMouseTracking(True)
        self.points: list[tuple[str, float, str]] = []   # (axis label, value, tooltip text)
        self.empty_text = "No data for this selection."
        self.value_format = "{:g}"                        # how a bar's value is printed above it
        self.selected: int | None = None
        self.clickable = True
        self._hover: int | None = None
        self._shown: list[float] = []                     # heights currently drawn (animated toward the values)
        self._from: list[float] = []
        self._geom: list[tuple[float, float]] = []        # x start / width per bar
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(380)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._tick)

    # ---- data ---------------------------------------------------------------------------
    def set_points(self, points: list[tuple[str, float, str]], animate: bool = True) -> None:
        old = list(self._shown)
        self.points = points
        self._hover = None
        if self.selected is not None and self.selected >= len(points):
            self.selected = None
        targets = [float(v) for _l, v, _t in points]
        self._from = [old[i] if i < len(old) else 0.0 for i in range(len(targets))]
        if animate and targets:
            self._anim.stop()
            self._anim.start()
        else:
            self._shown = targets
        self._tick(0.0 if animate and targets else 1.0)

    def _tick(self, t) -> None:
        t = float(t)
        targets = [float(v) for _l, v, _tt in self.points]
        ease = 1 - (1 - t) ** 3
        self._shown = [f + (g - f) * ease for f, g in zip(self._from or [0.0] * len(targets), targets)]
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

    # ---- painting -----------------------------------------------------------------------
    def paintEvent(self, _ev) -> None:  # noqa: N802
        import math
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QFont, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, right, top, bottom = 44, 8, 18, 22
        area = QRectF(left, top, max(10, self.width() - left - right), max(10, self.height() - top - bottom))
        small = QFont(self.font())
        small.setPointSize(8)
        p.setFont(small)
        self._geom = []
        if not self.points or max(v for _l, v, _t in self.points) <= 0:
            p.setPen(QColor("#52606D"))
            from . import i18n
            p.drawText(self.rect(), Qt.AlignCenter, i18n.tr(self.empty_text))
            p.end()
            return
        peak = self._nice_max(max(v for _l, v, _t in self.points))
        steps = 4
        if all(float(v).is_integer() for _l, v, _t in self.points):   # counts: whole steps (no "12.5 visits")
            peak = max(peak, 4.0)
            steps = 4 if peak % 4 == 0 else 5 if peak % 5 == 0 else 2
        p.setPen(QPen(QColor("#D6E6F2"), 1))
        for i in range(steps + 1):
            y = area.bottom() - area.height() * i / steps
            p.drawLine(int(area.left()), int(y), int(area.right()), int(y))
            p.setPen(QColor("#52606D"))
            p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{peak * i / steps:g}")
            p.setPen(QPen(QColor("#D6E6F2"), 1))
        n = len(self.points)
        slot = area.width() / n
        bar_w = max(2.0, min(34.0, slot * 0.7))
        widest = max(p.fontMetrics().horizontalAdvance(lab) for lab, _v, _t in self.points) + 10
        step = max(1, int(math.ceil(widest / max(1.0, slot))))
        # every step-th label, and always the last one; the regular label just before the last is dropped when it
        # would collide with it (it overlapped as "16 Nov9 Nov", worst in Arabic)
        last_regular = ((n - 1) // step) * step
        labelled = {i for i in range(0, n, step)} | {n - 1}
        if last_regular != n - 1 and (n - 1 - last_regular) < step:
            labelled.discard(last_regular)
        for i, (lab, val, _tip) in enumerate(self.points):
            x = area.left() + slot * i + (slot - bar_w) / 2
            shown = self._shown[i] if i < len(self._shown) else val
            h = area.height() * (shown / peak)
            self._geom.append((x, bar_w))
            hot = i == self._hover
            chosen = i == self.selected
            if shown > 0 or chosen:
                p.setPen(QPen(QColor("#b45309"), 2) if chosen else Qt.NoPen)
                p.setBrush(QColor("#10A0D8" if hot else ("#b45309" if chosen else "#0B6FA4")))
                p.drawRoundedRect(QRectF(x, area.bottom() - max(h, 2), bar_w, max(h, 2)), 2, 2)
            if hot and val > 0:  # value label above the hovered bar
                p.setPen(QColor("#102A43"))
                text = self.value_format.format(val)
                p.drawText(QRectF(x + bar_w / 2 - 40, area.bottom() - h - 17, 80, 14), Qt.AlignCenter, text)
            if i in labelled:
                p.setPen(QColor("#102A43" if hot or chosen else "#52606D"))
                p.drawText(QRectF(x + bar_w / 2 - widest / 2, area.bottom() + 3, widest, 16), Qt.AlignCenter, lab)
        p.end()

    # ---- mouse --------------------------------------------------------------------------
    def _index_at(self, x: float) -> int | None:
        for i, (bx, bw) in enumerate(self._geom):
            slot_pad = 3
            if bx - slot_pad <= x <= bx + bw + slot_pad:
                return i
        return None

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        i = self._index_at(ev.position().x())
        if i != self._hover:
            self._hover = i
            self.update()
        if i is not None:
            self.setToolTip(self.points[i][2])
            self.setCursor(Qt.PointingHandCursor if self.clickable else Qt.ArrowCursor)
        else:
            self.setToolTip("")
            self.setCursor(Qt.ArrowCursor)

    def leaveEvent(self, _ev) -> None:  # noqa: N802
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if ev.button() != Qt.LeftButton or not self.clickable:
            return
        i = self._index_at(ev.position().x())
        if i is not None:
            self.bar_clicked.emit(i)
