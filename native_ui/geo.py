"""Alexandria geography and route planning (distances, legs, ordering). Pure Python, no Qt.

Distance models
---------------
corridor   Road distance along Alexandria's arterial corridor (Mehwar El Taameer, Mahmoudia, Corniche)
           from alexandria_router's offline model. Works without internet. Default.
osrm       Real driving route from the public OSRM service; sends only the two coordinates of each leg
           (district centres, never patient data). Falls back to the corridor model when offline.
manhattan  Street-grid estimate.   haversine  Straight line on the globe.   euclidean  Flat straight line.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import alexandria_router

METRICS: list[tuple[str, str]] = [
    ("corridor", "Road: Alexandria corridor (offline)"),
    ("osrm", "Road: OSRM (needs internet)"),
    ("manhattan", "Street grid (Manhattan)"),
    ("haversine", "Straight line (Haversine)"),
    ("euclidean", "Straight line (flat)"),
]

DEFAULT_SPEED_KMH = 30.6  # 8.5 m/s, the average urban speed the web build used for time estimates

# (id, label, lat, lon) — the 30 Alexandria districts of the web build, east to west
DISTRICTS: list[tuple[str, str, float, float]] = [
    ("Alex_West", "Alex West (Saudi German Hospital)", 31.0985, 29.7690),
    ("Smouha", "Smouha", 31.2156, 29.9420), ("Sidi_Gaber", "Sidi Gaber", 31.2227, 29.9432),
    ("Kafr_Abdo", "Kafr Abdo", 31.2255, 29.9540), ("Rushdy", "Rushdy", 31.2295, 29.9535),
    ("Stanley", "Stanley", 31.2342, 29.9585), ("Saba_Pasha", "Saba Pasha", 31.2382, 29.9612),
    ("Gleem", "Gleem", 31.2415, 29.9648), ("San_Stefano", "San Stefano", 31.2458, 29.9669),
    ("Louran", "Louran", 31.2481, 29.9735), ("Victoria", "Victoria", 31.2465, 29.9830),
    ("Sidi_Bishr", "Sidi Bishr", 31.2580, 29.9860), ("Miami", "Miami", 31.2645, 29.9945),
    ("Mandara", "Mandara", 31.2735, 30.0075), ("Montaza", "Montaza", 31.2810, 30.0155),
    ("Abu_Qir", "Abu Qir", 31.3210, 30.0615), ("Cleopatra", "Cleopatra", 31.2212, 29.9380),
    ("Sporting", "Sporting", 31.2185, 29.9325), ("Ibrahimia", "Ibrahimia", 31.2155, 29.9265),
    ("Camp_Caesar", "Camp Caesar", 31.2122, 29.9195), ("Shatby", "Shatby", 31.2092, 29.9118),
    ("Azarita", "Azarita", 31.2045, 29.9065), ("Raml_Station", "Raml Station", 31.2001, 29.9007),
    ("Mansheya", "Mansheya", 31.1975, 29.8925), ("Bahary_Anfoushi", "Bahary / Anfoushi", 31.2095, 29.8810),
    ("Moharam_Bek", "Moharam Bek", 31.1925, 29.9210), ("Karmouz", "Karmouz", 31.1860, 29.8990),
    ("Wardian_Mex", "Wardian / Mex", 31.1695, 29.8580), ("Agami", "Agami / Bitash", 31.1160, 29.7720),
    ("Borg_El_Arab", "Borg El Arab", 30.9165, 29.5665),
]

HUBS: list[tuple[str, str, float, float]] = [
    ("Saudi_German_Hospital_Alex_West_Hub", "Saudi German Hospital – Alex West", 31.0985, 29.7690),
    ("Azarita_Medical_Hub", "Azarita Medical Campus Hub", 31.2045, 29.9065),
    ("Shatby_Hospital_Hub", "Shatby Hospital Hub", 31.2092, 29.9118),
    ("Raml_Station_Medical_Hub", "Raml Station Medical Center", 31.2001, 29.9007),
    ("Moharam_Bek_Hospital_Hub", "Moharam Bek Hospital Hub", 31.1925, 29.9210),
    ("Louran_Hospital_Hub", "Louran Hospital Hub", 31.2481, 29.9735),
    ("Miami_Medical_Hub", "Miami East Medical Hub", 31.2645, 29.9945),
    ("Agami_West_Medical_Hub", "Agami West Medical Hub", 31.1160, 29.7720),
]


@dataclass(frozen=True)
class Point:
    key: str
    label: str
    lat: float
    lon: float


def hub_points() -> list[Point]:
    return [Point(k, n, la, lo) for k, n, la, lo in HUBS]


def district_points() -> list[Point]:
    return [Point(k, n, la, lo) for k, n, la, lo in DISTRICTS if k != "Alex_West"]


def haversine_m(a: Point, b: Point) -> float:
    r1, r2 = math.radians(a.lat), math.radians(b.lat)
    dlat, dlon = r2 - r1, math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(r1) * math.cos(r2) * math.sin(dlon / 2) ** 2
    return 6_371_000.0 * 2 * math.asin(math.sqrt(h))


def manhattan_m(a: Point, b: Point) -> float:
    avg = math.radians((a.lat + b.lat) / 2)
    return abs(b.lat - a.lat) * 111_132 + abs(b.lon - a.lon) * 111_320 * math.cos(avg)


def euclidean_m(a: Point, b: Point) -> float:
    avg = math.radians((a.lat + b.lat) / 2)
    return math.hypot((b.lat - a.lat) * 111_132, (b.lon - a.lon) * 111_320 * math.cos(avg))


@dataclass
class Leg:
    index: int
    start: Point
    end: Point
    distance_m: float
    coords: list[tuple[float, float]] = field(default_factory=list)   # (lat, lon) path to draw
    source: str = ""                                                    # what produced the distance


_LEG_CACHE: dict[tuple, tuple[float, list[tuple[float, float]], str]] = {}


def _leg_key(metric: str, a: Point, b: Point) -> tuple:
    return (metric, round(a.lat, 5), round(a.lon, 5), round(b.lat, 5), round(b.lon, 5))


def leg_cached(metric: str, a: Point, b: Point) -> bool:
    same_place = (a.lat, a.lon) == (b.lat, b.lon)
    return same_place or metric not in ("corridor", "osrm") or _leg_key(metric, a, b) in _LEG_CACHE


def plan_needs_network(hub: Point, stops: list[Point], metric: str, round_trip: bool) -> bool:
    """True when building this plan would call OSRM (some road leg is not known yet)."""
    if metric != "osrm" or not stops:
        return False
    seq = [hub, *stops] + ([hub] if round_trip else [])
    return any(not leg_cached(metric, seq[i], seq[i + 1]) for i in range(len(seq) - 1))


def leg(metric: str, a: Point, b: Point) -> Leg:
    """One leg a -> b under the chosen distance model (road legs are remembered for this session)."""
    if (a.lat, a.lon) == (b.lat, b.lon):                     # two visits in the same district: no driving
        return Leg(0, a, b, 0.0, [(a.lat, a.lon), (b.lat, b.lon)], "Same place")
    if metric in ("corridor", "osrm") and _leg_key(metric, a, b) in _LEG_CACHE:
        dist, coords, source = _LEG_CACHE[_leg_key(metric, a, b)]
        return Leg(0, a, b, dist, list(coords), source)
    if metric in ("corridor", "osrm"):
        res: dict[str, Any]
        source = "Alexandria corridor model"
        if metric == "osrm":
            res = alexandria_router.get_road_route_directions(a.lat, a.lon, b.lat, b.lon)
            source = "OSRM road network" if res.get("source") == "osrm_driving_network" else "Alexandria corridor model (offline fallback)"
        else:
            res = alexandria_router.get_offline_alexandria_route(a.lat, a.lon, b.lat, b.lon)
        coords = [(float(c[0]), float(c[1])) for c in res.get("coordinates", [])]
        result = Leg(0, a, b, float(res.get("distance_m") or 0.0), coords, source)
        if "fallback" not in source:                         # an offline fallback is retried next time
            _LEG_CACHE[_leg_key(metric, a, b)] = (result.distance_m, coords, source)
            if len(_LEG_CACHE) > 3000:
                _LEG_CACHE.pop(next(iter(_LEG_CACHE)))
        return result
    fn = {"manhattan": manhattan_m, "haversine": haversine_m, "euclidean": euclidean_m}.get(metric, haversine_m)
    names = {"manhattan": "Street-grid estimate", "haversine": "Straight line (globe)", "euclidean": "Straight line (flat)"}
    return Leg(0, a, b, float(fn(a, b)), [(a.lat, a.lon), (b.lat, b.lon)], names.get(metric, "Straight line"))


@dataclass
class Plan:
    legs: list[Leg]
    metric: str
    round_trip: bool
    speed_kmh: float

    @property
    def total_m(self) -> float:
        return sum(l.distance_m for l in self.legs)

    @property
    def minutes(self) -> float:
        return self.total_m / 1000.0 / max(1.0, self.speed_kmh) * 60.0


def build_plan(hub: Point, stops: list[Point], metric: str, round_trip: bool, speed_kmh: float = DEFAULT_SPEED_KMH) -> Plan:
    seq = [hub, *stops]
    if round_trip and stops:
        seq.append(hub)
    legs = []
    for i in range(len(seq) - 1):
        lg = leg(metric, seq[i], seq[i + 1])
        lg.index = i + 1
        legs.append(lg)
    return Plan(legs, metric, round_trip, speed_kmh)


def route_length(hub: Point, order: list[Point], metric: str, round_trip: bool = False) -> float:
    dist = {"manhattan": manhattan_m, "euclidean": euclidean_m}.get(metric, haversine_m)
    seq = [hub, *order] + ([hub] if round_trip and order else [])
    return sum(dist(seq[i], seq[i + 1]) for i in range(len(seq) - 1))


def shortest_order(hub: Point, stops: list[Point], metric: str, round_trip: bool = False) -> list[Point]:
    """A short visiting order: nearest neighbour from the base, then improved with 2-opt (reversing a stretch of the
    route whenever that makes it shorter). Road models use straight-line distance as a proxy (no network calls)."""
    dist = {"manhattan": manhattan_m, "euclidean": euclidean_m}.get(metric, haversine_m)
    ordered: list[Point] = []
    remaining = list(stops)
    cur = hub
    while remaining:
        best = min(remaining, key=lambda p: dist(cur, p))
        remaining.remove(best)
        ordered.append(best)
        cur = best
    if len(ordered) < 3:
        return ordered
    best_len = route_length(hub, ordered, metric, round_trip)
    improved = True
    rounds = 0
    while improved and rounds < 50:
        improved = False
        rounds += 1
        for i in range(len(ordered) - 1):
            for j in range(i + 1, len(ordered)):
                cand = ordered[:i] + ordered[i:j + 1][::-1] + ordered[j + 1:]
                cand_len = route_length(hub, cand, metric, round_trip)
                if cand_len < best_len - 1e-6:
                    ordered, best_len, improved = cand, cand_len, True
    return ordered


def match_district(text: str) -> Point | None:
    """The map district for a patient's district text ("Agami" finds "Agami / Bitash", "sidi gaber" finds Sidi Gaber)."""
    t = " ".join(str(text or "").replace("_", " ").split()).casefold()
    if not t:
        return None
    pts = district_points()
    for p in pts:
        if p.label.split(" (")[0].casefold() == t or p.key.replace("_", " ").casefold() == t:
            return p
    for p in pts:                                             # one part of a combined name: "Agami / Bitash"
        parts = [x.strip().casefold() for x in p.label.split(" (")[0].split("/")]
        if t in parts:
            return p
    for p in pts:
        name = p.label.split(" (")[0].casefold()
        if len(t) >= 4 and (name.startswith(t) or t.startswith(name)):
            return p
    return None


def nearest_district(lat: float, lon: float) -> tuple[Point, float]:
    pts = [Point(k, n, la, lo) for k, n, la, lo in DISTRICTS]
    probe = Point("probe", "", lat, lon)
    best = min(pts, key=lambda p: haversine_m(probe, p))
    return best, haversine_m(probe, best)


def timetable(plan: "Plan", visit_minutes: list[float], start_minute: int = 8 * 60, prep_min: float = 0.0,
              closing_min: float = 0.0) -> dict[str, Any]:
    """Clock times for a trip: leave the base after `prep_min`, drive each leg, spend `visit_minutes[i]` at stop i.

    Returns {"rows": [...one per stop...], "travel_min", "visit_min", "prep_min", "closing_min", "total_min",
    "start", "finish"}. Times are minutes since midnight (and formatted as HH:MM in the rows).
    """
    def hhmm(m: float) -> str:
        m = int(round(m))
        return f"{(m // 60) % 24:02d}:{m % 60:02d}" + ("+1" if m >= 24 * 60 else "")

    speed = max(1.0, plan.speed_kmh)
    t = start_minute + prep_min
    left_base = t
    rows, travel, visits = [], 0.0, 0.0
    n_stops = len(visit_minutes)
    for i, lg in enumerate(plan.legs):
        drive = lg.distance_m / 1000.0 / speed * 60.0
        travel += drive
        t += drive
        if i < n_stops:                     # a leg that ends at a stop
            stay = float(visit_minutes[i])
            rows.append({"stop": i + 1, "label": lg.end.label, "drive_min": round(drive, 1), "arrive": hhmm(t),
                         "visit_min": round(stay, 1), "leave": hhmm(t + stay), "arrive_min": t, "leave_min": t + stay})
            visits += stay
            t += stay
    finish = t + closing_min
    return {"rows": rows, "travel_min": round(travel, 1), "visit_min": round(visits, 1), "prep_min": round(prep_min, 1),
            "closing_min": round(closing_min, 1), "total_min": round(finish - start_minute, 1),
            "start": hhmm(start_minute), "left_base": hhmm(left_base), "finish": hhmm(finish)}
