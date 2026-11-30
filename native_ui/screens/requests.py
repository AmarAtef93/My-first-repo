"""Requests screen: log an incoming request (with tariff calculator) and work the queue."""

from __future__ import annotations

from PySide6.QtCore import QDate, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QCompleter, QDateEdit, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

import db
from .. import data, i18n
from ..dialogs import PatientDialog, ask_choice
from ..widgets import Column, DataTable, card, confirm, kpi, title_row, warn
from .base import Screen

_TARIFF_COLS = ["", "Code", "Service", "Price (EGP)", "Qty", "Total"]


class _VerticalScroll(QScrollArea):
    """Scrolls up and down only, and asks for the full width of what it holds, so nothing is clipped at the side."""

    def minimumSizeHint(self):  # noqa: N802
        hint = super().minimumSizeHint()
        w = self.widget()
        if w is not None:
            hint.setWidth(w.minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width() + 4)
        return hint


class RequestsScreen(Screen):
    navigate = Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self.urgent_only = False
        self._tariff: list[dict] = []
        self._building = False

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 12)
        root.addLayout(title_row("Requests"))

        kpis = QHBoxLayout()               # one slim row: the height is for the form, which must fit a laptop screen
        self.k_pending = kpi("0", "Pending intake", "#0B6FA4", "requests", compact=True)
        self.k_urgent = kpi("0", "Urgent", "#C0392B", "bell", compact=True)
        self.k_value = kpi("0.00", "Pending value (EGP)", "#0B7A3B", "coin", compact=True)
        self.k_arr = kpi("0", "In arrangement", "#10A0D8", "calendar", compact=True)
        for k in (self.k_pending, self.k_urgent, self.k_value, self.k_arr):
            kpis.addWidget(k)
        root.addLayout(kpis)
        self.k_pending.set_action(lambda: (self.show_side(1), self.q_search.clear(), self._set_urgent_only(False),
                                           self.queue.table.setFocus()), "Show every pending request")
        self.k_urgent.set_action(lambda: (self.show_side(1), self._set_urgent_only(not self.urgent_only)),
                                 "Show only urgent requests (click again to show all)")
        self.k_arr.set_action(lambda: self.navigate.emit("arrangement", ""), "Open Arrangement")

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_form())
        split.addWidget(self._build_queue())
        split.setStretchFactor(0, 6)              # the form is where the work happens
        split.setStretchFactor(1, 5)
        root.addWidget(split, 1)

        self._reload_patients()
        self._load_tariff()

    # ---- form ---------------------------------------------------------------------------
    def _build_form(self) -> QWidget:
        box = card()
        outer = QVBoxLayout(box)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.addWidget(self._heading("Log incoming request"))
        # The fields and the price list scroll inside the card; the total and the save buttons below stay in view,
        # so a request can be saved on a laptop screen without scrolling the whole page.
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 4, 0)
        scroll = _VerticalScroll()
        scroll.setObjectName("formScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea#formScroll { background: transparent; } "
                             "QScrollArea#formScroll > QWidget > QWidget { background: transparent; }")
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.form_scroll = scroll

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        self.channel = QComboBox()
        self.channel.addItems(data.CHANNELS)
        self.urgent = QPushButton("Urgent / VIP")
        self.urgent.setObjectName("chip")
        self.urgent.setCheckable(True)
        row = QHBoxLayout()
        row.addWidget(self.channel, 1)
        row.addWidget(self.urgent)
        form.addRow("Channel", row)

        self.patient = QComboBox()
        self.patient.setProperty("is_data", True)  # patient list, not interface text
        self.patient.setEditable(True)
        self.patient.setInsertPolicy(QComboBox.NoInsert)
        # sized like a normal field, not to the longest patient in the list (that made the whole form too wide)
        self.patient.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.patient.setMinimumContentsLength(18)
        self.patient.lineEdit().setPlaceholderText("Type PIN, patient name or mobile")
        new_pat = QPushButton("New patient")
        new_pat.clicked.connect(self._new_patient)
        prow = QHBoxLayout()
        prow.addWidget(self.patient, 1)
        prow.addWidget(new_pat)
        form.addRow("Patient *", prow)
        # what the database knows about the PIN / mobile / name that was typed
        self.patient_card = QLabel("")
        self.patient_card.setObjectName("muted")
        self.patient_card.setWordWrap(True)
        self.patient_card.setProperty("is_data", True)
        self.patient_card.setTextFormat(Qt.PlainText)
        self.patient_card.setStyleSheet("background:#f1f6fb; border:1px solid #d6e3f0; border-radius:6px; padding:6px 8px;")
        self.patient_card.hide()
        form.addRow("", self.patient_card)
        self._lookup_timer = QTimer(self)
        self._lookup_timer.setSingleShot(True)
        self._lookup_timer.setInterval(250)
        self._lookup_timer.timeout.connect(self._lookup)
        self.patient.lineEdit().textEdited.connect(lambda *_: self._lookup_timer.start())
        self.patient.currentIndexChanged.connect(lambda *_: self._lookup())
        self.patient.lineEdit().returnPressed.connect(self._lookup)

        self.caller = QLineEdit()
        self.caller.setMaxLength(120)
        self.phone = QLineEdit()
        self.phone.setMaxLength(30)
        crow = QHBoxLayout()                       # caller and phone share a line (height is precious here)
        crow.addWidget(self.caller, 3)
        crow.addWidget(QLabel("Phone"))
        crow.addWidget(self.phone, 2)
        form.addRow("Caller", crow)

        self.service = QComboBox()
        for key, name in data.services():
            self.service.addItem(name, key)
        self.service.currentIndexChanged.connect(self._load_tariff)
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        srow = QHBoxLayout()                       # service and requested date share a line
        srow.addWidget(self.service, 3)
        srow.addWidget(QLabel("Requested date"))
        srow.addWidget(self.date)
        form.addRow("Service *", srow)
        lay.addLayout(form)

        # tariff calculator
        lay.addWidget(self._heading("Services and tariff"))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter services by code or name")
        self.filter.textChanged.connect(self._apply_filter)
        self.category = QComboBox()
        self.category.setToolTip("Price-list sub-category")
        self.category.currentIndexChanged.connect(self._apply_filter)
        frow = QHBoxLayout()
        frow.addWidget(self.filter, 1)
        frow.addWidget(self.category)
        lay.addLayout(frow)
        self.tariff = QTableWidget(0, len(_TARIFF_COLS))
        self.tariff.setHorizontalHeaderLabels(_TARIFF_COLS)
        self.tariff.verticalHeader().setVisible(False)
        self.tariff.setAlternatingRowColors(True)
        self.tariff.setSelectionMode(QAbstractItemView.NoSelection)
        hdr = self.tariff.horizontalHeader()
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        for i, w in ((0, 30), (1, 95), (3, 85), (4, 92), (5, 85)):
            hdr.setSectionResizeMode(i, QHeaderView.Fixed)
            self.tariff.setColumnWidth(i, w)
        self.tariff.itemChanged.connect(self._recalc)
        self.tariff.setMinimumHeight(190)           # about four services; the list grows with the window
        lay.addWidget(self.tariff, 1)

        # ---- pinned footer: discount, total, notes, save
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: #D9E2EC;")
        outer.addWidget(line)
        lay = outer
        tot = QHBoxLayout()
        self.discount = QDoubleSpinBox()
        self.discount.setRange(0, 100)
        self.discount.setSuffix(" %")
        self.discount.valueChanged.connect(self._recalc)
        self.discount_reason = QLineEdit()
        self.discount_reason.setPlaceholderText("Discount reason (required with a discount)")
        self.discount_reason.setMaxLength(200)
        self.total_label = QLabel("Total: 0.00 EGP")
        self.total_label.setObjectName("title")
        tot.addWidget(QLabel("Discount"))
        tot.addWidget(self.discount)
        tot.addWidget(self.discount_reason, 1)
        tot.addWidget(self.total_label)
        lay.addLayout(tot)

        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Notes")
        self.notes.setMaxLength(500)
        lay.addWidget(self.notes)

        btns = QHBoxLayout()
        clear = QPushButton("Clear")
        clear.clicked.connect(self._clear)
        save = QPushButton("Save to queue")
        save.clicked.connect(lambda: self._submit(to_arrangement=False))
        send = QPushButton("Send to arrangement")
        send.setObjectName("primary")
        send.clicked.connect(lambda: self._submit(to_arrangement=True))
        self.form_send_btn = send
        btns.addWidget(clear)
        btns.addStretch(1)
        btns.addWidget(save)
        btns.addWidget(send)
        lay.addLayout(btns)
        return box

    @staticmethod
    def _heading(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet("font-weight:600; font-size:11pt;")
        return lab

    # ---- right side: the patient's past visits and current arrangement, or the queue -----------------------
    def _build_queue(self) -> QWidget:
        box = card()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 12, 14, 12)
        top = QHBoxLayout()
        self.chip_patient = QPushButton("Patient")
        self.chip_queue = QPushButton("Queue")
        group = QButtonGroup(self)
        group.setExclusive(True)
        for i, chip in enumerate((self.chip_patient, self.chip_queue)):
            chip.setObjectName("chip")
            chip.setCheckable(True)
            group.addButton(chip)
            chip.clicked.connect(lambda _=False, n=i: self.show_side(n))
            top.addWidget(chip)
        top.addStretch(1)
        lay.addLayout(top)
        self.side = QStackedWidget()
        self.side.addWidget(self._build_patient_side())
        self.side.addWidget(self._build_queue_page())
        lay.addWidget(self.side, 1)
        self.show_side(0)
        return box

    def show_side(self, index: int) -> None:
        """0: the picked patient's past visits and current arrangement; 1: the queue awaiting arrangement."""
        self.side.setCurrentIndex(index)
        (self.chip_patient if index == 0 else self.chip_queue).setChecked(True)

    def _build_patient_side(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        self.side_title = QLabel("Pick a patient on the left to see their past visits and current arrangement.")
        self.side_title.setObjectName("muted")
        self.side_title.setWordWrap(True)
        lay.addWidget(self.side_title)
        split = QSplitter(Qt.Vertical)
        past = QWidget()
        pl = QVBoxLayout(past)
        pl.setContentsMargins(0, 0, 0, 0)
        self.past_head = self._heading("Past visits")
        pl.addWidget(self.past_head)
        self.past = DataTable([
            Column("visit_date", "Visit date", 90, fmt=lambda v, r: str(v or "")[:10]),
            Column("service_type", "Service", 105, fmt=lambda v, r: data.service_name(v)),
            Column("service_detail", "Sub-category", stretch=True),
            Column("staff_name", "Clinician", 170, fmt=lambda v, r: data.all_staff(v, r)),
            Column("amount", "Amount", 80, "right", fmt=lambda v, r: data.money(v)),
            Column("remaining_amount", "Unpaid", 70, "right", fmt=lambda v, r: data.money(v) if float(v or 0) else "—"),
        ], "No past visits.")
        pl.addWidget(self.past, 1)
        cur = QWidget()
        cl = QVBoxLayout(cur)
        cl.setContentsMargins(0, 0, 0, 0)
        self.open_head = self._heading("Current arrangement")
        cl.addWidget(self.open_head)
        self.open_reqs = DataTable([
            Column("id", "Request", 150),
            Column("status", "Status", 85, fmt=lambda v, r: {"new": "Queue", "received": "Queue",
                                                             "arranging": "Arranging"}.get(str(v), str(v).title())),
            Column("scheduled_at", "Visit date", 115, due=True,
                   fmt=lambda v, r: (str(v or "")[:10] + " " + str(r.get("scheduled_time") or "")).strip() or "—"),
            Column("service_type", "Service", 105, fmt=lambda v, r: data.service_name(v)),
            Column("staff_name", "Clinician", stretch=True, fmt=lambda v, r: data.all_staff(v, r)),
            Column("total_amount", "Amount", 80, "right", fmt=lambda v, r: data.money(v)),
        ], "Nothing in arrangement for this patient.")
        self.open_reqs.table.doubleClicked.connect(self._open_arrangement_row)
        cl.addWidget(self.open_reqs, 1)
        split.addWidget(past)
        split.addWidget(cur)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay.addWidget(split, 1)
        return w

    def load_patient_side(self, pin: str) -> None:
        """Fill the split view for one patient ('' clears it)."""
        if not pin:
            self.side_title.setText("Pick a patient on the left to see their past visits and current arrangement.")
            self.past.set_rows([])
            self.open_reqs.set_rows([])
            self.past_head.setText("Past visits")
            self.open_head.setText("Current arrangement")
            return
        visits = data.patient_visits(pin)
        open_reqs = data.patient_open_requests(pin)
        p = data.patient_row(pin)
        self.side_title.setText(f"{p.get('name') or pin}  ·  {pin}")
        self.past.set_rows(visits)
        self.open_reqs.set_rows(open_reqs)
        self.past_head.setText(f"Past visits ({len(visits)})")
        self.open_head.setText(f"Current arrangement ({len(open_reqs)})")
        self.show_side(0)

    def _open_arrangement_row(self) -> None:
        r = self.open_reqs.selected_row()
        if r:
            self.navigate.emit("arrangement" if r.get("status") == "arranging" else "requests", r["id"])

    def _build_queue_page(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 6, 0, 0)
        top = QHBoxLayout()
        top.addWidget(self._heading("Queue (awaiting arrangement)"))
        top.addStretch(1)
        self.q_search = QLineEdit()
        self.q_search.setPlaceholderText("Filter by PIN, name or mobile")
        self.q_search.setMaximumWidth(220)
        self.q_search.textChanged.connect(self._load_queue)
        top.addWidget(self.q_search)
        lay.addLayout(top)

        self.queue = DataTable([
            Column("id", "Request", 150),
            Column("received_at", "Received", 90, fmt=lambda v, r: str(v or "")[:10]),
            Column("patient_name", "Patient", stretch=True),
            Column("service_type", "Service", 170, fmt=lambda v, r: data.service_name(v)),
            Column("total_amount", "Amount", 90, "right", fmt=lambda v, r: data.money(v)),
            Column("priority", "Priority", 70, fmt=lambda v, r: str(v or "").title()),
        ], "No pending requests.")
        self.queue.table.doubleClicked.connect(lambda *_: self._to_arrangement())
        lay.addWidget(self.queue, 1)

        btns = QHBoxLayout()
        arr = QPushButton("Send to arrangement")
        arr.setObjectName("primary")
        arr.clicked.connect(self._to_arrangement)
        nd = QPushButton("Not done")
        nd.clicked.connect(self._not_done)
        dele = QPushButton("Delete")
        dele.setObjectName("danger")
        dele.clicked.connect(self._delete)
        btns.addWidget(arr)
        btns.addWidget(nd)
        btns.addStretch(1)
        btns.addWidget(dele)
        lay.addLayout(btns)
        return box

    # ---- data ---------------------------------------------------------------------------
    def show_search(self, text: str) -> None:
        self.q_search.setText(text)
        if text:
            self.show_side(1)

    def prefill_service(self, service_type: str) -> None:
        idx = self.service.findData(service_type)
        if idx >= 0:
            self.service.setCurrentIndex(idx)

    def _set_tariff_lang(self) -> None:
        # Arabic price-list names put what tells them apart at the end ("... - ستة جلسات"): cut them in the middle
        self.tariff.setWordWrap(False)                 # (Qt ignores the elide mode while wrapping is on)
        self.tariff.setTextElideMode(Qt.ElideMiddle if i18n.is_rtl() else Qt.ElideRight)
        self._tariff_lang = i18n.LANG

    @staticmethod
    def _tariff_name(s: dict) -> str:
        """The price-list name in the interface language. Arabic: the price list's Arabic name. English: without the
        "Home Care" every name starts with (the tooltip keeps the full name; ticked items save the full name)."""
        if i18n.is_rtl() and s.get("arabic_name"):
            return str(s["arabic_name"])
        full = str(s.get("smart_name") or s.get("name") or "")
        short = full[len("Home Care "):] if full.lower().startswith("home care ") else full
        return short[:1].upper() + short[1:]

    def refresh(self) -> None:
        if getattr(self, "_tariff_lang", i18n.LANG) != i18n.LANG:      # language switched: rename in place, keep ticks
            for r, item in enumerate(self._tariff):
                cell = self.tariff.item(r, 2)
                if cell is not None:
                    cell.setText(self._tariff_name(item))
            self._set_tariff_lang()
        self._reload_patients(keep=True)
        self._load_queue()
        counts = data.counts()
        queue = data.requests("new")
        self.k_pending.value_label.setText(str(len(queue)))
        self.chip_queue.setText(f"Queue ({len(queue)})")
        if self.side.currentIndex() == 0:
            self.load_patient_side(self._patient_pin())
        self.k_urgent.value_label.setText(str(sum(1 for r in queue if r.get("priority") == "urgent")))
        self.k_value.value_label.setText(data.money(sum(float(r.get("total_amount") or 0) for r in queue)))
        self.k_arr.value_label.setText(str(counts["arranging"]))

    def _reload_patients(self, keep: bool = False) -> None:
        """Fill the picker. Each entry shows name, PIN and mobile, so typing any of them finds the patient."""
        current = self.patient.currentText() if keep else ""
        self.patient.blockSignals(True)
        self.patient.clear()
        self._patient_rows = data.patients()
        for p in self._patient_rows:
            bits = [p["name"], p["pin"], p.get("phone") or ""]
            self.patient.addItem("  ·  ".join(b for b in bits if b), p["pin"])
            # searchable text also covers the Arabic name; the completer matches on the display text
            if p.get("name_ar"):
                self.patient.setItemData(self.patient.count() - 1, p["name_ar"], Qt.UserRole + 1)
        comp = QCompleter(self.patient.model(), self.patient)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        comp.activated[str].connect(self._completer_picked)  # type: ignore[index]
        self.patient.setCompleter(comp)
        self.patient.setCurrentIndex(-1)
        self.patient.setEditText(current)
        self.patient.blockSignals(False)

    def _completer_picked(self, text: str) -> None:
        i = self.patient.findText(text)
        if i >= 0:
            self.patient.setCurrentIndex(i)

    def _set_urgent_only(self, on: bool) -> None:
        self.urgent_only = on
        self.k_urgent.setStyleSheet("QFrame#kpiCard { border-left: 4px solid #C0392B; background: #fef2f2; }" if on
                                    else "QFrame#kpiCard { border-left: 4px solid #C0392B; }")
        self._load_queue()

    def _load_queue(self) -> None:
        rows = data.requests("new", search=self.q_search.text().strip())
        if self.urgent_only:
            rows = [r for r in rows if r.get("priority") == "urgent"]
        self.queue.set_rows(rows, row_color=lambda r: "#c0392b" if r.get("priority") == "urgent" else None)

    def _load_tariff(self) -> None:
        svc = self.service.currentData() or "physio"
        self._tariff = data.prelist(svc)
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("All sub-categories", "")
        for key, cat_name in data.categories_for(svc):
            self.category.addItem(cat_name, key)
        self.category.setVisible(self.category.count() > 2)
        self.category.blockSignals(False)
        self._building = True
        self.tariff.setRowCount(len(self._tariff))
        for r, s in enumerate(self._tariff):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            chk.setCheckState(Qt.Unchecked)
            self.tariff.setItem(r, 0, chk)
            code = QTableWidgetItem(str(s["code"]))
            full = str(s.get("smart_name") or s.get("name") or "")
            name = QTableWidgetItem(self._tariff_name(s))
            tip = [full, data.category_of(str(s["code"])), str(s.get("arabic_name") or "")]
            name.setToolTip("\n".join(t for t in tip if t))
            price = QTableWidgetItem(data.money(s.get("cash_26")))
            price.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            for it in (code, name, price):
                it.setFlags(Qt.ItemIsEnabled)
            self.tariff.setItem(r, 1, code)
            self.tariff.setItem(r, 2, name)
            self.tariff.setItem(r, 3, price)
            spin = QSpinBox()
            spin.setObjectName("cellSpin")          # compact, so the number shows inside the table cell
            spin.setRange(1, 99)
            spin.setAlignment(Qt.AlignCenter)
            spin.valueChanged.connect(self._recalc)
            self.tariff.setCellWidget(r, 4, spin)
            tot = QTableWidgetItem("")
            tot.setFlags(Qt.ItemIsEnabled)
            tot.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tariff.setItem(r, 5, tot)
        self._building = False
        self._set_tariff_lang()
        # codes are what tell the packages apart: the column fits the longest one, and the price the largest amount
        fm = self.tariff.fontMetrics()
        for col in (1, 3):
            texts = [self.tariff.item(r, col).text() for r in range(self.tariff.rowCount())]
            if texts:
                self.tariff.setColumnWidth(col, max(85, max(fm.horizontalAdvance(t) for t in texts) + 26))
        self._apply_filter()
        self._recalc()

    def _apply_filter(self) -> None:
        needle = self.filter.text().strip().casefold()
        cat = self.category.currentData() or ""
        for r in range(self.tariff.rowCount()):
            s = self._tariff[r] if r < len(self._tariff) else {}
            hay = (f"{self.tariff.item(r, 1).text()} {s.get('smart_name') or ''} {s.get('name') or ''} "
                   f"{s.get('arabic_name') or ''}").casefold()
            hide = (bool(needle) and needle not in hay) or (bool(cat) and s.get("category") != cat)
            self.tariff.setRowHidden(r, hide)

    def _selected_items(self) -> list[dict]:
        items = []
        for r, s in enumerate(self._tariff):
            if self.tariff.item(r, 0).checkState() == Qt.Checked:
                qty = self.tariff.cellWidget(r, 4).value()
                items.append({"service_code": s["code"], "service_name": s.get("smart_name") or s.get("name"),
                              "qty": qty, "unit_price": float(s.get("cash_26") or 0)})
        return items

    def _recalc(self, *_: object) -> None:
        if self._building:
            return
        self._building = True
        subtotal = 0.0
        for r, s in enumerate(self._tariff):
            qty = self.tariff.cellWidget(r, 4).value()
            line = round(qty * float(s.get("cash_26") or 0), 2)
            checked = self.tariff.item(r, 0).checkState() == Qt.Checked
            self.tariff.item(r, 5).setText(data.money(line) if checked else "")
            if checked:
                subtotal += line
        total = round(subtotal * (1 - self.discount.value() / 100.0), 2)
        self.total_label.setText(f"Total: {data.money(total)} EGP")
        self._building = False

    # ---- actions ------------------------------------------------------------------------
    @staticmethod
    def _norm(text: str) -> str:
        from .. import search as _search
        return _search.normalize(text)

    def find_patient(self, text: str) -> str:
        """PIN for what is typed: a picked entry, or an exact PIN / mobile / full name. '' when ambiguous or unknown."""
        text = (text or "").strip()
        idx = self.patient.currentIndex()
        if idx >= 0 and self.patient.itemText(idx) == text:
            return str(self.patient.itemData(idx))
        if not text:
            return ""
        digits = "".join(ch for ch in text if ch.isdigit())
        needle = self._norm(text)
        hits = []
        for p in getattr(self, "_patient_rows", []):
            phone = "".join(ch for ch in (p.get("phone") or "") if ch.isdigit())
            if text.casefold() == str(p["pin"]).casefold() or (len(digits) >= 7 and digits == phone) \
                    or needle in (self._norm(p["name"]), self._norm(p.get("name_ar", ""))):
                hits.append(p["pin"])
        return hits[0] if len(set(hits)) == 1 else ""

    def _patient_pin(self) -> str:
        return self.find_patient(self.patient.currentText())

    @staticmethod
    def _looks_like(text: str) -> str:
        """What a typed value probably is: "phone" (a mobile), "pin" (a hospital PIN / temporary PIN) or "name"."""
        t = (text or "").strip()
        digits = "".join(ch for ch in t if ch.isdigit())
        if t.upper().startswith("WA-"):
            return "pin"
        if digits and len(digits) >= len(t.replace(" ", "").replace("-", "").replace("+", "")) - 0:
            return "phone" if (len(digits) >= 10 and digits[:2] in ("01", "20") or len(digits) >= 11) else "pin"
        return "name"

    def patient_details(self, pin: str) -> dict:
        """The patient's record and a short history, for the card under the picker."""
        return data.patient_summary(pin)

    def _lookup(self) -> None:
        """Fetch the patient from the database as soon as a PIN, mobile or name that matches is typed or picked."""
        text = self.patient.currentText().strip()
        if not text:
            self.patient_card.hide()
            self.load_patient_side("")
            return
        pin = self.find_patient(text)
        if pin:
            d = self.patient_details(pin)
            if d:
                i = self.patient.findData(pin)
                if i >= 0 and self.patient.currentIndex() != i:
                    self.patient.blockSignals(True)
                    self.patient.setCurrentIndex(i)
                    self.patient.blockSignals(False)
                if d["phone"] and not self.phone.text().strip():
                    self.phone.setText(d["phone"])           # contact number comes from the record
                if d["name"] and not self.caller.text().strip():
                    self.caller.setText(d["name"])
                bits = [d["name"] + (f"  /  {d['name_ar']}" if d["name_ar"] else ""), f"{i18n.tr('Hospital PIN')}: {d['pin']}",
                        f"{i18n.tr('Mobile')}: {d['phone'] or '—'}", f"{i18n.tr('District')}: {d['district'] or '—'}",
                        f"{i18n.tr('Visits')}: {d['visits']}" + (f" ({i18n.tr('Last visit')}: {d['last'][:10]})" if d["last"] else ""),
                        f"{i18n.tr('Open requests')}: {d['open_requests']}"]
                if d["unpaid"]:
                    bits.append(f"{i18n.tr('Unpaid (EGP)')}: {data.money(d['unpaid'])}")
                if str(d["pin"]).upper().startswith("WA-"):
                    bits.append(i18n.tr("Temporary PIN: the hospital PIN is needed before a visit can be marked Done."))
                self.patient_card.setText("\n".join(bits))
                self.patient_card.show()
                self.load_patient_side(pin)
                return
        self.load_patient_side("")
        kind = self._looks_like(text)
        if kind == "phone" or (kind == "pin" and len(text) >= 7):
            self.patient_card.setText(i18n.tr("No registered patient has this PIN or mobile number. Click New patient to register "
                                              "them; what you typed is filled in."))
            self.patient_card.show()
        else:
            self.patient_card.hide()

    def _submit(self, to_arrangement: bool) -> None:
        pin = self._patient_pin()
        if not pin:
            warn(self, "Patient required", "Choose an existing patient, or add a new one first.")
            return
        items = self._selected_items()
        if not items:
            warn(self, "No services", "Tick at least one service.")
            return
        if self.discount.value() > 0 and not self.discount_reason.text().strip():
            warn(self, "Discount reason", "Enter a reason for the discount.")
            return
        try:
            req = db.create_request({
                "patient_pin": pin,
                "service_type": self.service.currentData(),
                "channel": self.channel.currentText(),
                "priority": "urgent" if self.urgent.isChecked() else "routine",
                "caller_name": self.caller.text().strip(),
                "caller_phone": self.phone.text().strip(),
                "requested_at": self.date.date().toString("yyyy-MM-dd"),
                "notes": self.notes.text().strip(),
                "discount_pct": self.discount.value(),
                "discount_reason": self.discount_reason.text().strip(),
                "items": items,
            })
            if to_arrangement:
                db.transition_request_status(req["id"], "arranging", {})
        except Exception as exc:
            warn(self, "Could not save request", str(exc))
            return
        self.status.emit(f"Request {req['id']} saved" + (" and sent to arrangement" if to_arrangement else ""))
        self._clear()
        self.changed.emit()

    def _clear(self) -> None:
        self.patient.setCurrentIndex(-1)
        self.patient.setEditText("")
        for w in (self.caller, self.phone, self.notes, self.discount_reason):
            w.clear()
        self.discount.setValue(0)
        self.patient_card.hide()
        self.load_patient_side("")
        self.urgent.setChecked(False)
        self.date.setDate(QDate.currentDate())
        self._load_tariff()

    def _new_patient(self) -> None:
        typed = self.patient.currentText().strip()
        prefill = {}
        if typed and not self.find_patient(typed):
            kind = self._looks_like(typed)
            prefill = {"phone": typed} if kind == "phone" else ({"pin": typed} if kind == "pin" else {"name": typed})
        dlg = PatientDialog(self, prefill=prefill)
        if dlg.exec():
            self._reload_patients()
            for i in range(self.patient.count()):
                if self.patient.itemData(i) == dlg.saved_pin:
                    self.patient.setCurrentIndex(i)
            self.changed.emit()

    def _selected_ids(self) -> list[str]:
        return [r["id"] for r in self.queue.selected_rows()]

    def _to_arrangement(self) -> None:
        ids = self._selected_ids()
        if not ids:
            warn(self, "Nothing selected", "Select one or more requests in the queue.")
            return
        errors = []
        for rid in ids:
            try:
                db.transition_request_status(rid, "arranging", {})
            except Exception as exc:
                errors.append(f"{rid}: {exc}")
        if errors:
            warn(self, "Some requests were not moved", "\n".join(errors))
        self.status.emit(f"{len(ids) - len(errors)} request(s) sent to arrangement")
        self.changed.emit()

    def _not_done(self) -> None:
        ids = self._selected_ids()
        if not ids:
            warn(self, "Nothing selected", "Select one or more requests in the queue.")
            return
        reasons = data.not_done_reasons()
        reason = ask_choice(self, "Not done", "Reason:", [(r, r) for r in reasons]) if reasons else None
        if not reason:
            return
        for rid in ids:
            try:
                db.transition_request_status(rid, "not_done", {"not_done_reason": reason})
            except Exception as exc:
                warn(self, "Could not update", f"{rid}: {exc}")
        self.changed.emit()

    def _delete(self) -> None:
        ids = self._selected_ids()
        if not ids:
            warn(self, "Nothing selected", "Select one or more requests in the queue.")
            return
        if not confirm(self, "Delete requests", f"Delete {len(ids)} request(s)? A backup is made first, and you can "
                       "undo it right after.", "Delete"):
            return
        from .. import undo
        before = undo.mark()
        res = db.batch_update_requests(ids, {"action": "delete"})
        self.changed.emit()
        undo.offer(f"{res.get('updated_count', 0)} request(s) deleted", res.get("backup"), before)
