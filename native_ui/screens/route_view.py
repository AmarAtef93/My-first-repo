"""Route map tab: plan a multi-stop home-visit route across Alexandria, with a drawn map.

Offline by default (Alexandria corridor road model). The map is drawn natively from coordinates:
no map tiles, no browser, no internet needed. Choose "Road: OSRM" to ask the public OSRM service
for real driving routes (only leg coordinates are sent); it falls back to the offline model.
"""

from __future__ import annotations

import math
import os

from PySide6.QtCore import QDate, QPointF, QRectF, QTime, Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSplitter,
    QDateEdit, QDialog, QDialogButtonBox, QScrollArea, QTimeEdit, QVBoxLayout, QWidget,
)

import alexandria_router
from .. import data, geo, i18n, reporting, sop, tiles
from ..widgets import Column, DataTable, card, kpi, warn
from .base import Screen
from .reports import export_report

PRIMARY = QColor("#0b6ea8")


class MapCanvas(QWidget):
    """Draws the base, stops and route legs. Click a district dot to add it as a stop."""

    district_clicked = Signal(object)  # geo.Point
    stop_clicked = Signal(int)         # index of the stop (select it in the list)
    stop_removed = Signal(int)         # double-click on a stop removes it
    MAX_ZOOM = 24.0

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(340)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.hub: geo.Point | None = None
        self.stops: list[geo.Point] = []
        self.plan: geo.Plan | None = None
        self.show_labels = True
        self.stop_notes: list[str] = []     # e.g. "08:35 · 30 min" shown next to each stop
        self.leg_notes: list[str] = []      # e.g. "8.3 km · 16 min" at the middle of each leg
        self.stop_names: list[str] = []     # patient names when the stops came from the schedule
        self.late: set[int] = set()         # stops reached after their appointment time
        self._districts = geo.district_points()
        self._hits: list[tuple[QPointF, geo.Point, str]] = []   # screen position, point, kind
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.use_tiles = not tiles.disabled()
        self.tiles = tiles.TileLayer(self)
        self.tiles.updated.connect(self.update)
        self._tiles_shown = False
        self.selected: int | None = None   # index of the highlighted stop
        self._drag_from: QPointF | None = None
        self._dragged = False
        self._hover: tuple | None = None

    # ---- projection ---------------------------------------------------------------------
    def _bounds(self) -> tuple[float, float, float, float]:
        pts = [(p.lat, p.lon) for p in ([self.hub] if self.hub else []) + self.stops]
        if self.plan:
            for l in self.plan.legs:
                pts.extend(l.coords)
        if not self.stops:   # nothing planned yet: show the city around the base, not far outliers (Borg El Arab, Abu Qir...)
            near = [d for d in self._districts if self.hub is None or geo.haversine_m(self.hub, d) <= 22000]
            pts += [(d.lat, d.lon) for d in near]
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
        cx, cy, z, pan = self.width() / 2, self.height() / 2, self.zoom, self.pan

        def project(lat: float, lon: float) -> QPointF:
            bx, by = ox + (lon - lon0) * math.cos(mid) * k, oy + (lat1 - lat) * k
            return QPointF(cx + (bx - cx) * z + pan.x(), cy + (by - cy) * z + pan.y())

        return project, (lat0, lat1, lon0, lon1)

    # ---- view: zoom, pan, fit -----------------------------------------------------------
    def reset_view(self) -> None:
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.update()

    def zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        new = max(1.0, min(self.MAX_ZOOM, self.zoom * factor))
        if new == self.zoom:
            return
        a = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        c = QPointF(self.width() / 2, self.height() / 2)
        ratio = new / self.zoom
        self.pan = QPointF(a.x() - c.x() - (a.x() - c.x() - self.pan.x()) * ratio,
                           a.y() - c.y() - (a.y() - c.y() - self.pan.y()) * ratio)
        self.zoom = new
        if new == 1.0:
            self.pan = QPointF(0, 0)
        self.update()

    # ---- painting -----------------------------------------------------------------------
    def paintEvent(self, _ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#eef4fa"))
        proj, (lat0, lat1, lon0, lon1) = self._projector()
        self._hits = []

        # the part of the world that is on screen (the grid and districts follow zoom and pan, never stop at the fit area)
        a0, a1 = proj(lat0, lon0), proj(lat1, lon1)
        dx, dy = (a1.x() - a0.x()) or 1e-9, (a1.y() - a0.y()) or 1e-9
        px_per_deg = abs(dx) / max(1e-9, lon1 - lon0)
        vis_lon0, vis_lon1 = (lon0 + (x - a0.x()) * (lon1 - lon0) / dx for x in (0, self.width()))
        vis_lat0, vis_lat1 = (lat0 + (y - a0.y()) * (lat1 - lat0) / dy for y in (self.height(), 0))
        lat0, lat1, lon0, lon1 = vis_lat0, vis_lat1, vis_lon0, vis_lon1

        # street map underneath (when switched on and available); the grid is the offline fallback
        self._tiles_shown = False
        if self.use_tiles and self.tiles.enabled:
            z = tiles.zoom_for(px_per_deg)
            x_a, y_a = tiles.tile_xy(lat1, lon0, z)
            x_b, y_b = tiles.tile_xy(lat0, lon1, z)
            if (int(x_b) - int(x_a) + 1) * (int(y_b) - int(y_a) + 1) <= 36:
                for tx in range(int(x_a), int(x_b) + 1):
                    for ty in range(int(y_a), int(y_b) + 1):
                        img = self.tiles.get(z, tx, ty)
                        if img is None:
                            continue
                        n0, n1 = proj(*tiles.tile_corner(tx, ty, z)), proj(*tiles.tile_corner(tx + 1, ty + 1, z))
                        p.drawImage(QRectF(n0, n1), img)
                        self._tiles_shown = True
                if self._tiles_shown:
                    p.fillRect(self.rect(), QColor(255, 255, 255, 60))       # soften the map so the route stands out

        # graticule: 0.05 degrees, finer when zoomed in, always across the whole canvas
        grid = QPen(QColor("#dbe5f0") if not self._tiles_shown else QColor(120, 140, 170, 40), 1)
        p.setPen(grid)
        step = 0.05 if self.zoom < 3 else (0.02 if self.zoom < 8 else 0.005)
        lat = math.floor(lat0 / step) * step
        n = 0
        while lat <= lat1 and n < 200:
            p.drawLine(QPointF(0, proj(lat, lon0).y()), QPointF(self.width(), proj(lat, lon0).y()))
            lat += step
            n += 1
        lon = math.floor(lon0 / step) * step
        n = 0
        while lon <= lon1 and n < 200:
            p.drawLine(QPointF(proj(lat0, lon).x(), 0), QPointF(proj(lat0, lon).x(), self.height()))
            lon += step
            n += 1

        # arterial corridor for context (the street map already shows the real roads)
        if not self._tiles_shown:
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
            if d.key in stop_keys:
                continue
            pt = proj(d.lat, d.lon)
            if not self.rect().adjusted(-8, -8, 8, 8).contains(pt.toPoint()):
                continue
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
                approximate = self._tiles_shown and leg.source != "OSRM road network"
                pen = QPen(QColor("#7fb2d4") if returning else PRIMARY, 3.2,
                           Qt.DashLine if (returning or approximate) else Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                poly = [proj(la, lo) for la, lo in leg.coords] or [proj(leg.start.lat, leg.start.lon),
                                                                  proj(leg.end.lat, leg.end.lon)]
                path = QPainterPath(poly[0])
                for pt in poly[1:]:
                    path.lineTo(pt)
                p.drawPath(path)
                self._arrow(p, poly, pen.color())
                if i < len(self.leg_notes) and self.leg_notes[i] and len(poly) >= 2:
                    mid = poly[len(poly) // 2]
                    f = QFont(self.font())
                    f.setPointSize(7)
                    f.setBold(True)
                    p.setFont(f)
                    w = p.fontMetrics().horizontalAdvance(self.leg_notes[i]) + 10
                    box = QRectF(mid.x() - w / 2, mid.y() - 20, w, 15)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(255, 255, 255, 225))
                    p.drawRoundedRect(box, 7, 7)
                    p.setPen(QColor("#085a8a"))
                    p.drawText(box, Qt.AlignCenter, self.leg_notes[i])
                    p.setBrush(Qt.NoBrush)

        # stops and base
        num_font = QFont(self.font())
        num_font.setBold(True)
        groups: dict[tuple[float, float], list[int]] = {}
        for i, s in enumerate(self.stops):
            groups.setdefault((round(s.lat, 5), round(s.lon, 5)), []).append(i)
        spread: dict[int, QPointF] = {}
        for members in groups.values():
            if len(members) > 1:                               # several patients in one district: fan the markers out
                for k, i in enumerate(members):
                    ang = 2 * math.pi * k / len(members) - math.pi / 2
                    spread[i] = QPointF(17 * math.cos(ang), 17 * math.sin(ang))
        for idx, s in enumerate(self.stops, start=1):
            pt = proj(s.lat, s.lon) + spread.get(idx - 1, QPointF(0, 0))
            sel = self.selected == idx - 1
            hov = self._hover is not None and self._hover[2] == f"stop:{idx - 1}"
            if sel:
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(QColor(11, 110, 168, 70)))
                p.drawEllipse(pt, 17, 17)
            p.setPen(QPen(QColor("#ffffff"), 2))
            fill = QColor("#b91c1c") if (idx - 1) in self.late else (QColor("#085a8a") if (sel or hov) else PRIMARY)
            p.setBrush(QBrush(fill))
            p.drawEllipse(pt, 12 if (sel or hov) else 11, 12 if (sel or hov) else 11)
            p.setFont(num_font)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(pt.x() - 11, pt.y() - 11, 22, 22), Qt.AlignCenter, str(idx))
            p.setFont(small)
            p.setPen(QColor("#1b2638"))
            label = self.stop_names[idx - 1] if idx - 1 < len(self.stop_names) and self.stop_names[idx - 1] else self._name(s)
            p.drawText(pt + QPointF(14, 4), label)
            if idx - 1 < len(self.stop_notes) and self.stop_notes[idx - 1]:
                p.setPen(QColor("#b91c1c") if (idx - 1) in self.late else QColor("#0b6ea8"))
                p.drawText(pt + QPointF(14, 16), self.stop_notes[idx - 1])
            self._hits.append((pt, s, f"stop:{idx - 1}"))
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
        km = 5.0
        px = abs(b.x() - a.x())
        while px > 160 and km > 0.1:
            km, px = km / 2, px / 2
        while px < 40:
            km, px = km * 2, px * 2
        y = self.height() - 14
        p.setPen(QPen(QColor("#475569"), 2))
        p.drawLine(QPointF(14, y), QPointF(14 + px, y))
        p.setFont(small)
        p.drawText(QPointF(14, y - 4), f"{km:g} km")
        if self._tiles_shown and self.plan and self.plan.legs:
            real = all(l.source in ("OSRM road network", "Same place") for l in self.plan.legs)
            legend = i18n.tr("Road route (OSRM)") if real else i18n.tr("Dashed: approximate path. Choose \"Road: OSRM\" for real streets.")
            p.setFont(small)
            w = p.fontMetrics().horizontalAdvance(legend) + 14
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawRoundedRect(QRectF(10, 10, w, 18), 6, 6)
            p.setPen(QColor("#0f1b2d"))
            p.drawText(QRectF(10, 10, w, 18), Qt.AlignCenter, legend)
        if self._tiles_shown:
            attrib = "© OpenStreetMap contributors"
            p.setPen(QColor("#475569"))
            p.drawText(QPointF(self.width() - p.fontMetrics().horizontalAdvance(attrib) - 12, self.height() - 24), attrib)
        hint = i18n.tr("Scroll to zoom, drag to move the map")
        p.setPen(QColor("#94a3b8"))
        p.drawText(QPointF(self.width() - p.fontMetrics().horizontalAdvance(hint) - 12, self.height() - 10), hint)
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

    @staticmethod
    def _stop_index(kind: str) -> int:
        return int(kind.split(":")[1]) if kind.startswith("stop:") else -1

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        from .. import i18n
        if self._drag_from is not None and (ev.buttons() & Qt.LeftButton):
            delta = ev.position() - self._drag_from
            if self._dragged or abs(delta.x()) + abs(delta.y()) > 4:
                self._dragged = True
                self.pan = self.pan + delta
                self._drag_from = ev.position()
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
            return
        hit = self._near(ev.position())
        prev = self._hover
        self._hover = hit
        if hit and hit[2] == "district":
            self.setToolTip(f"{self._name(hit[1])}\n" + i18n.tr("Click to add as a stop"))
            self.setCursor(Qt.PointingHandCursor)
        elif hit and hit[2].startswith("stop"):
            self.setToolTip(f"{self._stop_index(hit[2]) + 1}. {self._name(hit[1])}\n"
                            + i18n.tr("Click to select, double-click to remove"))
            self.setCursor(Qt.PointingHandCursor)
        elif hit:
            self.setToolTip(self._name(hit[1]))
            self.setCursor(Qt.ArrowCursor)
        else:
            self.setToolTip("")
            self.setCursor(Qt.OpenHandCursor)
        if (prev is None) != (hit is None) or (prev and hit and prev[2] != hit[2]):
            self.update()

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self._drag_from, self._dragged = ev.position(), False

    def mouseReleaseEvent(self, ev) -> None:  # noqa: N802
        if ev.button() != Qt.LeftButton:
            return
        was_drag = self._dragged
        self._drag_from, self._dragged = None, False
        self.setCursor(Qt.OpenHandCursor)
        if was_drag:
            return
        hit = self._near(ev.position())
        if not hit:
            return
        if hit[2] == "district":
            self.district_clicked.emit(hit[1])
        elif hit[2].startswith("stop"):
            self.stop_clicked.emit(self._stop_index(hit[2]))

    def mouseDoubleClickEvent(self, ev) -> None:  # noqa: N802
        hit = self._near(ev.position())
        if hit and hit[2].startswith("stop"):
            self.stop_removed.emit(self._stop_index(hit[2]))
        elif not hit and ev.button() == Qt.LeftButton:
            self.zoom_by(2.0, ev.position())

    def wheelEvent(self, ev) -> None:  # noqa: N802
        steps = ev.angleDelta().y() / 120.0
        if steps:
            self.zoom_by(1.25 ** steps, ev.position())
            ev.accept()

    def leaveEvent(self, _ev) -> None:  # noqa: N802
        if self._hover is not None:
            self._hover = None
            self.update()


_SERVICE_PATHWAY = {"nursing": "routine_visit", "physio": "physiotherapy", "doctor": "doctor_visit", "lab": "lab_sampling",
                    "emergency": "emergency_transfer"}


def schedule_stops(day: str, staff_id: str = "") -> tuple[list[tuple[dict, geo.Point, str]], list[dict]]:
    """Visits scheduled on `day` (optionally for one clinician) as route stops, in visiting-time order.

    Returns ([(request, district point, pathway key)], visits left out because their district is not on the map)."""
    import db
    conn = db.get_connection()
    try:
        q = ("SELECT r.id, r.patient_pin, p.name AS patient_name, COALESCE(p.district, '') AS district, r.service_type, "
             "r.scheduled_time, r.assigned_staff_id FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin "
             "WHERE r.status = 'arranging' AND substr(r.scheduled_at, 1, 10) = ?")
        params: list = [day]
        if staff_id:
            q += " AND r.assigned_staff_id = ?"
            params.append(str(staff_id))
        q += " ORDER BY COALESCE(NULLIF(r.scheduled_time, ''), '99:99'), r.id"
        rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    finally:
        conn.close()
    found, missing = [], []
    for r in rows:
        point = geo.match_district(str(r["district"]).split(" (")[0])
        if point is None:
            missing.append(r)
        else:
            found.append((r, point, _SERVICE_PATHWAY.get(r["service_type"], "")))
    return found, missing


class ScheduleLoadDialog(QDialog):
    """Which day (and clinician) to load into the route."""

    def __init__(self, parent) -> None:
        super().__init__(parent)
        from ..dialogs import staff_combo
        from PySide6.QtWidgets import QCheckBox, QFormLayout
        self.setWindowTitle("Load visits from the schedule")
        self.setMinimumWidth(420)
        form = QFormLayout()
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.staff = staff_combo("")
        self.staff.setItemText(0, "All clinicians")
        self.replace = QCheckBox("Replace the current stops")
        self.replace.setChecked(True)
        self.sort = QCheckBox("Then sort for the shortest route")
        form.addRow("Day", self.date)
        form.addRow("Clinician", self.staff)
        form.addRow("", self.replace)
        form.addRow("", self.sort)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        note = QLabel("Each visit becomes a stop at the patient's district, with the procedure of its service. "
                      "Visits are taken in the order of their visit time.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Load")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
        i18n.apply(self)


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
        self.stop_procs: list[str] = []      # per stop: "" (same as the default), "custom" or a pathway key
        self.stop_minutes: list[float] = []  # used when the stop is "custom"
        self.stop_info: list[dict] = []      # per stop: patient, appointment time, request (stops from the schedule)
        self.timetable: dict = {}
        self._load_note = ""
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

        self.load_btn = QPushButton("Load visits from the schedule…")
        self.load_btn.setToolTip("Fill the stops with the patients scheduled on a day (their district), optionally for one clinician")
        self.load_btn.clicked.connect(self.load_from_schedule)
        ll.addWidget(self.load_btn)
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
        self.stop_table = DataTable([Column("n", "#", 34, "right"), Column("label", "Stop", 150, entity=""),
                                     Column("proc", "Procedure", 110), Column("min", "Min", 40, "right")],
                                    "Add stops, or click districts on the map.", sortable=False)
        self.stop_table.setMinimumHeight(170)
        self.stop_table.table.itemSelectionChanged.connect(self._sync_selection)
        self.stop_table.table.installEventFilter(self)          # Delete removes the selected stop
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
        self.appt_btn = QPushButton("Order by appointment time")
        self.appt_btn.setToolTip("Visit patients in the order of their appointment times (stops without a time go last)")
        self.appt_btn.clicked.connect(self.order_by_appointment)
        ll.addWidget(self.appt_btn)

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
        ll.addWidget(self._h("Time at each visit"))
        self.proc = QComboBox()
        self.proc.addItem("Custom minutes", "")
        for key, name, _svc in sop.PATHWAYS:
            if sop.home_minutes(key) > 0:               # procedures with no time at the patient's home are not visits
                self.proc.addItem(name, key)
        self.proc.setProperty("is_data", True)       # labels are rebuilt in the current language by _fill_proc_labels
        self.proc.currentIndexChanged.connect(self._proc_changed)
        ll.addWidget(self.proc)
        mrow = QHBoxLayout()
        mrow.addWidget(QLabel("Minutes per visit"))
        self.minutes = QDoubleSpinBox()
        self.minutes.setRange(1, 600)
        self.minutes.setDecimals(0)
        self.minutes.setValue(30)
        self.minutes.valueChanged.connect(self.recompute)
        mrow.addWidget(self.minutes)
        ll.addLayout(mrow)
        prow = QHBoxLayout()
        self.stop_proc = QComboBox()
        self.stop_proc.addItem("Same as above", "")
        self.stop_proc.addItem("Custom minutes", "custom")
        for key, name, _svc in sop.PATHWAYS:
            if sop.home_minutes(key) > 0:
                self.stop_proc.addItem(name, key)
        self.stop_proc.setProperty("is_data", True)
        apply_stop = QPushButton("Set for selected stop")
        apply_stop.clicked.connect(self._apply_stop_proc)
        prow.addWidget(self.stop_proc, 1)
        prow.addWidget(apply_stop)
        ll.addLayout(prow)
        self.prep = QCheckBox("Add hospital preparation and documentation (once per trip)")
        self.prep.toggled.connect(self.recompute)
        ll.addWidget(self.prep)
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Leave the base at"))
        self.start_time = QTimeEdit(QTime(8, 0))
        self.start_time.setDisplayFormat("HH:mm")
        self.start_time.timeChanged.connect(self.recompute)
        srow.addWidget(self.start_time)
        ll.addLayout(srow)
        clear = QPushButton("Clear stops")
        clear.clicked.connect(self.clear_stops)
        ll.addWidget(clear)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(400)
        left.setMinimumWidth(380)
        scroll.setWidget(left)
        split.addWidget(scroll)

        # ---- map and results ------------------------------------------------------------
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        mapbox = card()
        ml = QVBoxLayout(mapbox)
        ml.setContentsMargins(6, 6, 6, 6)
        self.canvas = MapCanvas()
        self.canvas.district_clicked.connect(self.add_stop)
        self.canvas.stop_clicked.connect(self.select_stop)
        self.canvas.stop_removed.connect(self.remove_stop)
        ml.addWidget(self.canvas, 1)
        lbl_row = QHBoxLayout()
        self.labels = QCheckBox("Show district names")
        self.labels.setChecked(True)
        self.labels.toggled.connect(self._set_labels)
        self.street = QCheckBox("Street map (needs internet)")
        self.street.setChecked(not tiles.disabled())
        self.street.setEnabled(not tiles.disabled())
        self.street.setToolTip("Show real streets behind the route. Only the map tiles for the visible area are requested; "
                               "no patient data is sent. Without internet the plain map is shown.")
        self.street.toggled.connect(self._set_street)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        lbl_row.addWidget(self.labels)
        lbl_row.addWidget(self.street)
        lbl_row.addWidget(self.note, 1)
        self.zoom_in_btn, self.zoom_out_btn = QPushButton("+"), QPushButton("−")
        for b, f in ((self.zoom_out_btn, 0.8), (self.zoom_in_btn, 1.25)):
            b.setFixedWidth(34)
            b.clicked.connect(lambda _=False, f=f: self.canvas.zoom_by(f))
        self.fit_btn = QPushButton("Fit map")
        self.fit_btn.clicked.connect(self.canvas.reset_view)
        for b in (self.zoom_out_btn, self.zoom_in_btn, self.fit_btn):
            lbl_row.addWidget(b)
        ml.addLayout(lbl_row)
        rl.addWidget(mapbox, 3)

        k = QHBoxLayout()
        self.k_km = kpi("0.00", "Total distance (km)")
        self.k_min = kpi("0", "Estimated travel time (min)")
        self.k_stops = kpi("0", "Stops")
        self.k_visit = kpi("0", "Time at visits (min)")
        self.k_total = kpi("0:00", "Whole trip (h:mm)")
        self.k_end = kpi("--:--", "Back at base")
        for w in (self.k_km, self.k_min, self.k_visit, self.k_total, self.k_end, self.k_stops):
            k.addWidget(w)
        rl.addLayout(k)
        self.legs = DataTable([
            Column("index", "Leg", 45, "right"), Column("from", "From", stretch=True), Column("to", "To", stretch=True),
            Column("km", "km", 60, "right"), Column("drive", "Drive (min)", 85, "right"), Column("arrive", "Arrive", 65),
            Column("stay", "Visit (min)", 85, "right"), Column("leave", "Leave", 65),
            Column("appt", "Appointment", 95),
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
        self._fill_proc_labels()
        self.recompute()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop_worker)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if obj is self.stop_table.table and ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.remove_selected()
            return True
        return super().eventFilter(obj, ev)

    def stop_worker(self) -> None:
        """Never leave a network request running when the program closes."""
        w = self._worker
        if w is not None and w.isRunning():
            w.wait(4000)
        self.canvas.tiles.shutdown()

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

    def add_stop(self, point: geo.Point, info: dict | None = None) -> None:
        self.stops.append(point)
        self.stop_procs.append("")
        self.stop_minutes.append(float(self.minutes.value()))
        self.stop_info.append(dict(info or {}))
        self.canvas.reset_view()   # show the whole route again
        self.recompute()

    def clear_stops(self) -> None:
        self.stops = []
        self.stop_procs, self.stop_minutes, self.stop_info = [], [], []
        self._load_note = ""
        self.canvas.selected = None
        self.canvas.reset_view()
        self.recompute()

    def _selected_index(self) -> int | None:
        row = self.stop_table.selected_row()
        return None if row is None else int(row["n"]) - 1

    def move_selected(self, step: int) -> None:
        i = self._selected_index()
        if i is None or not (0 <= i + step < len(self.stops)):
            return
        self.stops[i], self.stops[i + step] = self.stops[i + step], self.stops[i]
        for lst in (self.stop_procs, self.stop_minutes, self.stop_info):
            lst[i], lst[i + step] = lst[i + step], lst[i]
        self.recompute()
        self.stop_table.table.selectRow(i + step)

    def remove_selected(self) -> None:
        i = self._selected_index()
        if i is not None:
            self.remove_stop(i)

    def remove_stop(self, i: int) -> None:
        if 0 <= i < len(self.stops):
            del self.stops[i]
            del self.stop_procs[i]
            del self.stop_minutes[i]
            del self.stop_info[i]
            self.canvas.selected = None
            self.recompute()

    def select_stop(self, i: int) -> None:
        if 0 <= i < len(self.stops):
            self.stop_table.table.selectRow(i)

    def _sync_selection(self) -> None:
        self.canvas.selected = self._selected_index()
        self.canvas.update()

    def sort_shortest(self) -> None:
        if len(self.stops) > 1:
            before = list(self.stops)
            self.stops = geo.shortest_order(self.current_hub(), self.stops, self.model_box.currentData(),
                                            self.round_trip.isChecked())
            used = set()
            procs, mins, infos = [], [], []
            for s in self.stops:          # keep each stop's own procedure and patient with it
                j = next(k for k, b in enumerate(before) if b is s and k not in used)
                used.add(j)
                procs.append(self.stop_procs[j])
                mins.append(self.stop_minutes[j])
                infos.append(self.stop_info[j])
            self.stop_procs, self.stop_minutes, self.stop_info = procs, mins, infos
            self.recompute()

    def _reorder(self, perm: list[int]) -> None:
        self.stops = [self.stops[i] for i in perm]
        self.stop_procs = [self.stop_procs[i] for i in perm]
        self.stop_minutes = [self.stop_minutes[i] for i in perm]
        self.stop_info = [self.stop_info[i] for i in perm]

    def order_by_appointment(self) -> None:
        if len(self.stops) > 1:
            perm = sorted(range(len(self.stops)), key=lambda i: (self.stop_info[i].get("appt") or "99:99", i))
            self._reorder(perm)
            self.recompute()

    def fit_start_to_first_appointment(self) -> None:
        """Leave the base just in time for the first appointment (never before 06:00)."""
        rows = self.timetable.get("rows", [])
        appt = self.stop_info[0].get("appt", "") if self.stop_info else ""
        if not rows or ":" not in appt:
            return
        hh, mm = appt.split(":")[:2]
        prep, _closing = self._prep_minutes()
        start = int(hh) * 60 + int(mm) - int(round(rows[0]["drive_min"])) - int(round(prep))
        start = max(6 * 60, start)
        self.start_time.setTime(QTime(start // 60, start % 60))

    def _set_street(self, on: bool) -> None:
        self.canvas.use_tiles = on
        self.canvas.update()

    def _set_labels(self, on: bool) -> None:
        self.canvas.show_labels = on
        self.canvas.update()

    # ---- load the day's visits ----------------------------------------------------------
    def load_from_schedule(self) -> None:
        dlg = ScheduleLoadDialog(self)
        if not dlg.exec():
            return
        found, missing = schedule_stops(dlg.date.date().toString("yyyy-MM-dd"), dlg.staff.currentData() or "")
        if not found:
            warn(self, "No visits", "No scheduled visit with a known district was found for that day.")
            return
        if dlg.replace.isChecked():
            self.clear_stops()
        for req, point, pathway in found:
            self.add_stop(point, {"patient": req.get("patient_name") or req.get("patient_pin") or "",
                                  "appt": str(req.get("scheduled_time") or "")[:5], "request": req.get("id")})
            self.stop_procs[-1] = pathway
        if dlg.sort.isChecked():
            self.sort_shortest()
        else:
            self.recompute()
        self.fit_start_to_first_appointment()
        self._load_note = i18n.tr(f"{len(found)} stop(s) loaded") + (
            "  ·  " + i18n.tr(f"{len(missing)} visit(s) without a mapped district were left out") if missing else "")
        self.note.setText(self._load_note)

    # ---- time at visits -----------------------------------------------------------------
    def _fill_proc_labels(self) -> None:
        """Procedure names with their minutes at the patient's home, in the current language."""
        tr = i18n.tr
        self.proc.setItemText(0, tr("Custom minutes"))
        self.stop_proc.setItemText(0, tr("Same as above"))
        self.stop_proc.setItemText(1, tr("Custom minutes"))
        visit_paths = [(k, n) for k, n, _s in sop.PATHWAYS if sop.home_minutes(k) > 0]
        for i, (key, name) in enumerate(visit_paths):
            self.proc.setItemText(i + 1, f"{tr(name)} ({sop.home_minutes(key):g} {tr('min')})")
            self.stop_proc.setItemText(i + 2, tr(name))

    def _proc_changed(self, *_: object) -> None:
        key = self.proc.currentData()
        if key:
            self.minutes.blockSignals(True)
            self.minutes.setValue(max(1, round(sop.home_minutes(key))))
            self.minutes.blockSignals(False)
        self.minutes.setEnabled(not key)
        self.recompute()

    def _apply_stop_proc(self) -> None:
        i = self._selected_index()
        if i is None:
            warn(self, "Nothing selected", "Select a stop in the list first.")
            return
        key = self.stop_proc.currentData()
        self.stop_procs[i] = key
        if key == "custom":
            self.stop_minutes[i] = float(self.minutes.value())
        self.recompute()
        self.stop_table.table.selectRow(i)

    def minutes_for_stop(self, i: int) -> float:
        key = self.stop_procs[i] if i < len(self.stop_procs) else ""
        if key == "custom":
            return float(self.stop_minutes[i])
        key = key or self.proc.currentData()
        return float(sop.home_minutes(key)) if key else float(self.minutes.value())

    def _procedure_label(self, i: int) -> str:
        key = self.stop_procs[i] if i < len(self.stop_procs) else ""
        if key == "custom":
            return "Custom"
        key = key or self.proc.currentData()
        return next((n for k, n, _s in sop.PATHWAYS if k == key), "Custom")

    def _stop_label(self, i: int) -> str:
        info = self.stop_info[i] if i < len(self.stop_info) else {}
        district = self.stops[i].label.split(" (")[0]
        return f"{info['patient']} · {district}" if info.get("patient") else district

    def _prep_minutes(self) -> tuple[float, float]:
        if not self.prep.isChecked():
            return 0.0, 0.0
        key = self.proc.currentData() or next((k for k in self.stop_procs if k and k != "custom"), "routine_visit")
        total = sop.hospital_minutes(key)
        return round(total * 0.6, 1), round(total * 0.4, 1)    # preparing before leaving / documenting after returning

    # ---- planning -----------------------------------------------------------------------
    def recompute(self, *_: object) -> None:
        self.stop_table.set_rows([{"n": i, "label": self._stop_label(i - 1), "proc": self._procedure_label(i - 1),
                                   "min": f"{self.minutes_for_stop(i - 1):g}"} for i, s in enumerate(self.stops, start=1)])
        self.canvas.hub, self.canvas.stops = self.current_hub(), list(self.stops)
        cap = self.k_end.findChild(QLabel, "kpiLabel")
        if cap is not None:                      # the last card is the return to base only on a round trip
            cap.setText("Back at base" if self.round_trip.isChecked() else "Last visit ends")
        metric = self.model_box.currentData()
        args = (self.current_hub(), self.stops, metric, self.round_trip.isChecked(), self.speed.value())
        if metric == "osrm" and self.stops and geo.plan_needs_network(*args[:4]):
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
            self._pending = False
            self.canvas.plan = None
            self.canvas.update()
            self.note.setText("")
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
        self.timetable = geo.timetable(plan, [self.minutes_for_stop(i) for i in range(len(self.stops))],
                                       self.start_time.time().hour() * 60 + self.start_time.time().minute(),
                                       *self._prep_minutes()) if self.stops else {}
        trows = {r["stop"]: r for r in self.timetable.get("rows", [])}
        n_stops = len(self.stops)
        late: set[int] = set()
        for r in self.timetable.get("rows", []):
            appt = (self.stop_info[r["stop"] - 1] if r["stop"] - 1 < len(self.stop_info) else {}).get("appt", "")
            if appt and ":" in appt:
                hh, mm = appt.split(":")[:2]
                if r["arrive_min"] > int(hh) * 60 + int(mm) + 15:          # more than 15 minutes after the appointment
                    late.add(r["stop"] - 1)
        legs = []
        for l in plan.legs:
            t = trows.get(l.index) if l.index <= n_stops else None
            info = self.stop_info[l.index - 1] if t and l.index - 1 < len(self.stop_info) else {}
            drive = l.distance_m / 1000.0 / max(1.0, plan.speed_kmh) * 60.0
            legs.append({"index": l.index, "from": l.start.label, "to": l.end.label, "km": f"{l.distance_m / 1000:.2f}",
                         "drive": f"{drive:.0f}", "arrive": t["arrive"] if t else (self.timetable.get("finish", "") if l.index > n_stops else ""),
                         "stay": f"{t['visit_min']:g}" if t else "", "leave": t["leave"] if t else "", "source": l.source,
                         "appt": info.get("appt", ""), "late": bool(t) and (l.index - 1) in late})
        self.legs.set_rows(legs, row_color=lambda r: "#b91c1c" if r.get("late") else None)
        tt = self.timetable
        self.k_visit.value_label.setText(f"{tt.get('visit_min', 0):g}")
        total = int(round(tt.get("total_min", 0)))
        self.k_total.value_label.setText(f"{total // 60}:{total % 60:02d}")
        self.k_end.value_label.setText(tt.get("finish", "--:--") if tt else "--:--")
        self.canvas.late = late
        self.canvas.stop_names = [self._stop_label(i).split(" · ")[0] if self.stop_info[i].get("patient") else ""
                                  for i in range(len(self.stops))]
        self.canvas.stop_notes = [f"{r['arrive']} · {r['visit_min']:g} min" for r in tt.get("rows", [])]
        self.canvas.leg_notes = [f"{l.distance_m / 1000:.1f} km · {l.distance_m / 1000 / max(1.0, plan.speed_kmh) * 60:.0f} min"
                                 for l in plan.legs] if self.stops else []
        fallback = any("fallback" in l.source for l in plan.legs)
        if fallback:
            self.note.setText("OSRM was not reachable: used the offline Alexandria corridor model.")
        elif late:
            self.note.setText(i18n.tr(f"{len(late)} visit(s) arrive more than 15 minutes after the appointment time"))
        else:
            self.note.setText(self._load_note if self.stops else "")
        self.canvas.update()

    def refresh(self) -> None:
        self._fill_proc_labels()
        self.recompute()  # rebuild the tables so their text follows the current language

    # ---- output -------------------------------------------------------------------------
    def _export(self, ext: str) -> None:
        if not self.plan or not self.plan.legs:
            warn(self, "Nothing to export", "Add at least one stop first.")
            return
        path = export_report(self, reporting.route_report(self.plan, self.current_hub().label, self.timetable,
                                                          [self._procedure_label(i) for i in range(len(self.stops))]), ext, "route_plan")
        if path:
            self.owner.status.emit(f"Saved {os.path.basename(path)}")
