"""Route map tab: plan a multi-stop home-visit route across Alexandria, with a drawn map.

Offline by default (Alexandria corridor road model). The map is drawn natively from coordinates:
no map tiles, no browser, no internet needed. Choose "Road: OSRM" to ask the public OSRM service
for real driving routes (only leg coordinates are sent); it falls back to the offline model.
"""

from __future__ import annotations

import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSplitter,
    QVBoxLayout, QWidget,
)

import alexandria_router
from .. import data, geo, reporting
from ..widgets import Column, DataTable, card, kpi, warn
from .base import Screen
from .reports import export_report

PRIMARY = QColor("#0b6ea8")


class MapCanvas(QWidget):
    """Draws the base, stops and route legs. Click a district dot to add it as a stop."""

    district_clicked = Signal(object)  # geo.Point

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.hub: geo.Point | None = None
        self.stops: list[geo.Point] = []
        self.plan: geo.Plan | None = None
        self.show_labels = True
        self._districts = geo.district_points()
        self._hits: list[tuple[QPointF, geo.Point, str]] = []   # screen position, point, kind

    # ---- projection ---------------------------------------------------------------------
    def _bounds(self) -> tuple[float, float, float, float]:
        pts = [(p.lat, p.lon) for p in ([self.hub] if self.hub else []) + self.stops]
        if self.plan:
            for l in self.plan.legs:
                pts.extend(l.coords)
        if not pts:
            pts = [(31.2, 29.92)]
        lats, lons = [p[0] for p in pts], [p[1] for p in pts]
        lat_span, lon_span = max(lats) - min(lats), max(lons) - min(lons)
        pad_lat, pad_lon = max(0.02, lat_span * 0.15), max(0.03, lon_span * 0.15)
        return min(lats) - pad_lat, max(lats) + pad_lat, min(lons) - pad_lon, max(lons) + pad_lon

    def _projector(self):
        lat0, lat1, lon0, lon1 = self._bounds()
        mid = math.radians((lat0 + lat1) / 2)
        w, h = max(1, self.width() - 24), max(1, self.height() - 24)
        sx = w / max(1e-6, (lon1 - lon0) * math.cos(mid))
        sy = h / max(1e-6, (lat1 - lat0))
        k = min(sx, sy)
        ox = 12 + (w - (lon1 - lon0) * math.cos(mid) * k) / 2
        oy = 12 + (h - (lat1 - lat0) * k) / 2
        return lambda lat, lon: QPointF(ox + (lon - lon0) * math.cos(mid) * k, oy + (lat1 - lat) * k), (lat0, lat1, lon0, lon1)

    # ---- painting -----------------------------------------------------------------------
    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#eef4fa"))
        proj, (lat0, lat1, lon0, lon1) = self._projector()
        self._hits = []

        # graticule every 0.05 degrees
        grid = QPen(QColor("#dbe5f0"), 1)
        p.setPen(grid)
        step = 0.05
        lat = math.floor(lat0 / step) * step
        while lat <= lat1:
            a, b = proj(lat, lon0), proj(lat, lon1)
            p.drawLine(a, b)
            lat += step
        lon = math.floor(lon0 / step) * step
        while lon <= lon1:
            p.drawLine(proj(lat0, lon), proj(lat1, lon))
            lon += step

        # arterial corridor for context
        path = QPainterPath()
        first = True
        for la, lo, _n in alexandria_router.ALEX_CORRIDOR_WAYPOINTS:
            pt = proj(la, lo)
            path.moveTo(pt) if first else path.lineTo(pt)
            first = False
        p.setPen(QPen(QColor("#c3cfdd"), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)

        # districts
        small = QFont(self.font())
        small.setPointSize(7)
        p.setFont(small)
        stop_keys = {s.key for s in self.stops} | ({self.hub.key} if self.hub else set())
        taken: list[QRectF] = []  # label boxes already drawn, so district names never overprint each other
        for d in self._districts:
            if not (lat0 <= d.lat <= lat1 and lon0 <= d.lon <= lon1) or d.key in stop_keys:
                continue
            pt = proj(d.lat, d.lon)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor("#94a3b8")))
            p.drawEllipse(pt, 3.5, 3.5)
            if self.show_labels:
                name = self._name(d)
                box = QRectF(pt.x() + 5, pt.y() - 7, p.fontMetrics().horizontalAdvance(name) + 2, 12)
                if not any(box.intersects(t) for t in taken):
                    taken.append(box)
                    p.setPen(QColor("#64748b"))
                    p.drawText(pt + QPointF(6, 3), name)
            self._hits.append((pt, d, "district"))

        # route legs
        if self.plan:
            for i, leg in enumerate(self.plan.legs):
                returning = self.plan.round_trip and i == len(self.plan.legs) - 1
                pen = QPen(QColor("#7fb2d4") if returning else PRIMARY, 3.2, Qt.DashLine if returning else Qt.SolidLine,
                           Qt.RoundCap, Qt.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                poly = [proj(la, lo) for la, lo in leg.coords] or [proj(leg.start.lat, leg.start.lon),
                                                                  proj(leg.end.lat, leg.end.lon)]
                path = QPainterPath(poly[0])
                for pt in poly[1:]:
                    path.lineTo(pt)
                p.drawPath(path)
                self._arrow(p, poly, pen.color())

        # stops and base
        num_font = QFont(self.font())
        num_font.setBold(True)
        for idx, s in enumerate(self.stops, start=1):
            pt = proj(s.lat, s.lon)
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.setBrush(QBrush(PRIMARY))
            p.drawEllipse(pt, 11, 11)
            p.setFont(num_font)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(pt.x() - 11, pt.y() - 11, 22, 22), Qt.AlignCenter, str(idx))
            p.setFont(small)
            p.setPen(QColor("#1b2638"))
            p.drawText(pt + QPointF(14, 4), self._name(s))
            self._hits.append((pt, s, "stop"))
        if self.hub:
            pt = proj(self.hub.lat, self.hub.lon)
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.setBrush(QBrush(QColor("#0f1b2d")))
            p.drawRect(QRectF(pt.x() - 9, pt.y() - 9, 18, 18))
            p.setFont(small)
            p.setPen(QColor("#0f1b2d"))
            p.drawText(pt + QPointF(14, 4), self._name(self.hub))
            self._hits.append((pt, self.hub, "hub"))

        # scale bar (about 5 km)
        a, b = proj(lat0, lon0), proj(lat0, lon0 + 5000 / (111_320 * math.cos(math.radians((lat0 + lat1) / 2))))
        y = self.height() - 14
        p.setPen(QPen(QColor("#475569"), 2))
        p.drawLine(QPointF(14, y), QPointF(14 + abs(b.x() - a.x()), y))
        p.setFont(small)
        p.drawText(QPointF(14, y - 4), "5 km")
        p.end()

    @staticmethod
    def _name(pt: geo.Point) -> str:
        from .. import i18n
        return i18n.tr(pt.label.split(" (")[0])

    @staticmethod
    def _arrow(p: QPainter, poly: list[QPointF], color: QColor) -> None:
        """A small direction arrow at the middle of the leg."""
        if len(poly) < 2:
            return
        total = sum(math.hypot(poly[i + 1].x() - poly[i].x(), poly[i + 1].y() - poly[i].y()) for i in range(len(poly) - 1))
        if total < 40:
            return
        half, run = total / 2, 0.0
        for i in range(len(poly) - 1):
            seg = math.hypot(poly[i + 1].x() - poly[i].x(), poly[i + 1].y() - poly[i].y())
            if run + seg >= half and seg > 0:
                t = (half - run) / seg
                x = poly[i].x() + (poly[i + 1].x() - poly[i].x()) * t
                y = poly[i].y() + (poly[i + 1].y() - poly[i].y()) * t
                ang = math.atan2(poly[i + 1].y() - poly[i].y(), poly[i + 1].x() - poly[i].x())
                pts = QPolygonF([QPointF(x + 8 * math.cos(ang), y + 8 * math.sin(ang)),
                                 QPointF(x + 8 * math.cos(ang + 2.5), y + 8 * math.sin(ang + 2.5)),
                                 QPointF(x + 8 * math.cos(ang - 2.5), y + 8 * math.sin(ang - 2.5))])
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(color))
                p.drawPolygon(pts)
                return
            run += seg

    # ---- mouse --------------------------------------------------------------------------
    def _near(self, pos: QPointF):
        best = None
        for pt, geo_pt, kind in reversed(self._hits):
            d = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
            if d <= 12 and (best is None or d < best[0]):
                best = (d, geo_pt, kind)
        return best

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        hit = self._near(ev.position())
        if hit and hit[2] == "district":
            self.setToolTip(f"{self._name(hit[1])}\n" + "Click to add as a stop")
            self.setCursor(Qt.PointingHandCursor)
        elif hit:
            self.setToolTip(self._name(hit[1]))
            self.setCursor(Qt.ArrowCursor)
        else:
            self.setToolTip("")
            self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        hit = self._near(ev.position())
        if hit and hit[2] == "district" and ev.button() == Qt.LeftButton:
            self.district_clicked.emit(hit[1])


class _PlanWorker(QThread):
    """Builds a plan off the UI thread (the OSRM option waits on the network)."""

    done = Signal(object)

    def __init__(self, hub, stops, metric, round_trip, speed) -> None:
        super().__init__()
        self.args = (hub, list(stops), metric, round_trip, speed)

    def run(self) -> None:
        try:
            self.done.emit(geo.build_plan(*self.args))
        except Exception as exc:  # shown to the user by the tab
            self.done.emit(exc)


class RouteTab(QWidget):
    def __init__(self, owner: Screen) -> None:
        super().__init__()
        self.owner = owner
        self.hubs = geo.hub_points()
        self.districts = geo.district_points()
        self.stops: list[geo.Point] = []
        self.plan: geo.Plan | None = None
        self._worker: _PlanWorker | None = None
        self._pending = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 10, 0, 0)
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split)

        # ---- controls -------------------------------------------------------------------
        left = card()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.addWidget(self._h("Base (hospital or dispatch hub)"))
        self.hub = QComboBox()
        for h in self.hubs:
            self.hub.addItem(h.label, h.key)
        self.hub.currentIndexChanged.connect(self.recompute)
        ll.addWidget(self.hub)

        ll.addWidget(self._h("Add a visit stop"))
        add_row = QHBoxLayout()
        self.district = QComboBox()
        self.district.setEditable(False)
        for d in self.districts:
            self.district.addItem(d.label, d.key)
        add = QPushButton("Add stop")
        add.setObjectName("primary")
        add.clicked.connect(lambda: self.add_stop(self._selected_district()))
        add_row.addWidget(self.district, 1)
        add_row.addWidget(add)
        ll.addLayout(add_row)

        ll.addWidget(self._h("Stops in visiting order"))
        self.stop_table = DataTable([Column("n", "#", 40, "right"), Column("label", "Stop", stretch=True)],
                                    "Add stops, or click districts on the map.", sortable=False)
        self.stop_table.setMinimumHeight(130)
        ll.addWidget(self.stop_table, 1)
        mv = QHBoxLayout()
        self.up = QPushButton("Move up")
        self.down = QPushButton("Move down")
        self.remove = QPushButton("Remove")
        self.remove.setObjectName("danger")
        self.up.clicked.connect(lambda: self.move_selected(-1))
        self.down.clicked.connect(lambda: self.move_selected(1))
        self.remove.clicked.connect(self.remove_selected)
        for b in (self.up, self.down, self.remove):
            mv.addWidget(b)
        ll.addLayout(mv)

        opt = QHBoxLayout()
        self.round_trip = QCheckBox("Round trip (return to base)")
        self.round_trip.toggled.connect(self.recompute)
        self.sort_btn = QPushButton("Sort shortest route")
        self.sort_btn.clicked.connect(self.sort_shortest)
        opt.addWidget(self.round_trip)
        opt.addStretch(1)
        opt.addWidget(self.sort_btn)
        ll.addLayout(opt)

        ll.addWidget(self._h("Distance model"))
        self.model_box = QComboBox()
        for key, label in geo.METRICS:
            self.model_box.addItem(label, key)
        self.model_box.currentIndexChanged.connect(self.recompute)
        ll.addWidget(self.model_box)
        sp = QHBoxLayout()
        sp.addWidget(QLabel("Average speed (km/h)"))
        self.speed = QDoubleSpinBox()
        self.speed.setRange(5, 120)
        self.speed.setDecimals(1)
        self.speed.setValue(geo.DEFAULT_SPEED_KMH)
        self.speed.valueChanged.connect(self.recompute)
        sp.addWidget(self.speed)
        ll.addLayout(sp)
        clear = QPushButton("Clear stops")
        clear.clicked.connect(self.clear_stops)
        ll.addWidget(clear)
        split.addWidget(left)

        # ---- map and results ------------------------------------------------------------
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        mapbox = card()
        ml = QVBoxLayout(mapbox)
        ml.setContentsMargins(6, 6, 6, 6)
        self.canvas = MapCanvas()
        self.canvas.district_clicked.connect(self.add_stop)
        ml.addWidget(self.canvas, 1)
        lbl_row = QHBoxLayout()
        self.labels = QCheckBox("Show district names")
        self.labels.setChecked(True)
        self.labels.toggled.connect(self._set_labels)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        lbl_row.addWidget(self.labels)
        lbl_row.addWidget(self.note, 1)
        ml.addLayout(lbl_row)
        rl.addWidget(mapbox, 3)

        k = QHBoxLayout()
        self.k_km = kpi("0.00", "Total distance (km)")
        self.k_min = kpi("0", "Estimated travel time (min)")
        self.k_stops = kpi("0", "Stops")
        for w in (self.k_km, self.k_min, self.k_stops):
            k.addWidget(w)
        rl.addLayout(k)
        self.legs = DataTable([
            Column("index", "Leg", 50, "right"), Column("from", "From", stretch=True), Column("to", "To", stretch=True),
            Column("km", "Distance (km)", 110, "right"), Column("source", "Basis", 230),
        ], "Add at least one stop to see the route.", sortable=False)
        self.legs.setMinimumHeight(130)
        rl.addWidget(self.legs, 2)
        out = QHBoxLayout()
        pdf = QPushButton("Export PDF")
        pdf.clicked.connect(lambda: self._export("pdf"))
        xl = QPushButton("Export Excel")
        xl.clicked.connect(lambda: self._export("xlsx"))
        out.addWidget(pdf)
        out.addWidget(xl)
        out.addStretch(1)
        rl.addLayout(out)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 7)
        self.recompute()

    @staticmethod
    def _h(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet("font-weight:600;")
        return lab

    # ---- state --------------------------------------------------------------------------
    def current_hub(self) -> geo.Point:
        return next(h for h in self.hubs if h.key == self.hub.currentData())

    def _selected_district(self) -> geo.Point:
        return next(d for d in self.districts if d.key == self.district.currentData())

    def add_stop(self, point: geo.Point) -> None:
        self.stops.append(point)
        self.recompute()

    def clear_stops(self) -> None:
        self.stops = []
        self.recompute()

    def _selected_index(self) -> int | None:
        row = self.stop_table.selected_row()
        return None if row is None else int(row["n"]) - 1

    def move_selected(self, step: int) -> None:
        i = self._selected_index()
        if i is None or not (0 <= i + step < len(self.stops)):
            return
        self.stops[i], self.stops[i + step] = self.stops[i + step], self.stops[i]
        self.recompute()
        self.stop_table.table.selectRow(i + step)

    def remove_selected(self) -> None:
        i = self._selected_index()
        if i is None:
            return
        del self.stops[i]
        self.recompute()

    def sort_shortest(self) -> None:
        if len(self.stops) > 1:
            self.stops = geo.shortest_order(self.current_hub(), self.stops, self.model_box.currentData())
            self.recompute()

    def _set_labels(self, on: bool) -> None:
        self.canvas.show_labels = on
        self.canvas.update()

    # ---- planning -----------------------------------------------------------------------
    def recompute(self, *_: object) -> None:
        self.stop_table.set_rows([{"n": i, "label": s.label} for i, s in enumerate(self.stops, start=1)])
        self.canvas.hub, self.canvas.stops = self.current_hub(), list(self.stops)
        metric = self.model_box.currentData()
        args = (self.current_hub(), self.stops, metric, self.round_trip.isChecked(), self.speed.value())
        if metric == "osrm" and self.stops:
            if self._worker is not None and self._worker.isRunning():
                self._pending = True  # re-run once the current request finishes
                return
            self.note.setText("Asking OSRM for road routes…")
            QApplication.setOverrideCursor(Qt.BusyCursor)
            self._worker = _PlanWorker(*args)
            self._worker.done.connect(self._worker_done)
            self._worker.start()
            return
        self.note.setText("")
        self._show(geo.build_plan(*args))

    def _worker_done(self, result) -> None:
        QApplication.restoreOverrideCursor()
        self._worker = None
        if isinstance(result, Exception):
            warn(self, "Could not plan the route", str(result))
            return
        if self._pending:
            self._pending = False
            self.recompute()
            return
        self._show(result)

    def _show(self, plan: geo.Plan) -> None:
        self.plan = plan
        self.canvas.plan = plan if self.stops else None
        self.k_km.value_label.setText(f"{plan.total_m / 1000:.2f}")
        self.k_min.value_label.setText(f"{plan.minutes:.0f}")
        self.k_stops.value_label.setText(str(len(self.stops)))
        self.legs.set_rows([{"index": l.index, "from": l.start.label, "to": l.end.label,
                             "km": f"{l.distance_m / 1000:.2f}", "source": l.source} for l in plan.legs])
        fallback = any("fallback" in l.source for l in plan.legs)
        self.note.setText("OSRM was not reachable: used the offline Alexandria corridor model." if fallback else "")
        self.canvas.update()

    def refresh(self) -> None:
        self.recompute()  # rebuild the tables so their text follows the current language

    # ---- output -------------------------------------------------------------------------
    def _export(self, ext: str) -> None:
        if not self.plan or not self.plan.legs:
            warn(self, "Nothing to export", "Add at least one stop first.")
            return
        path = export_report(self, reporting.route_report(self.plan, self.current_hub().label), ext, "route_plan")
        if path:
            self.owner.status.emit(f"Saved {os.path.basename(path)}")
