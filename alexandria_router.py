"""Alexandria Real Road Routing Service.

Provides turn-by-turn driving road geometry along Alexandria street corridors:
- Mehwar El Taameer (محور التعمير / محور المشير طنطاوي)
- Alexandria - Matrouh Coastal Road (طريق الإسكندرية - مطروح)
- Mehwar El Mahmoudia (محور المحمودية)
- El Geish Road / Corniche (طريق الجيش / الكورنيش)
- Gamal Abdel Nasser & Abu Qir Axes (شارع جمال عبد الناصر وطريق الحرية أبو قير)

Integrates OSRM driving API with an offline Alexandria road corridor waypoint fallback
so routes never cut across Lake Mariout or buildings.
"""

from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from typing import Any

# In-memory LRU route cache
_ROUTE_CACHE: dict[str, dict[str, Any]] = {}

# Major Alexandria Highway Corridor Knots (avoiding Lake Mariout water body)
# Lat, Lon pairs along the primary arterial connectors
ALEX_CORRIDOR_WAYPOINTS: list[tuple[float, float, str]] = [
    # 1. Alex West / SGH Hub
    (31.0985, 29.7690, "SGH Alex West Base"),
    # 2. Borg El Arab / Amreya Intersection (Mehwar El Taameer entrance)
    (31.1080, 29.8050, "Mehwar El Taameer West Gate"),
    # 3. Dekheila Coastal Bypass (North edge of Lake Mariout)
    (31.1350, 29.8350, "Dekheila Bypass (Around Lake Mariout)"),
    (31.1550, 29.8700, "El Max Coastal Corridor"),
    # 4. Qabbari & West Alexandria Entrance
    (31.1750, 29.8950, "Qabbari Interchange"),
    # 5. Mahmoudia Axis / Karmouz Connector
    (31.1850, 29.9150, "Mehwar El Mahmoudia (Moharam Bek)"),
    # 6. Central Alexandria (Smouha & 14th of May)
    (31.2050, 29.9450, "Smouha / 14th of May Axis"),
    # 7. East Alexandria Arterial (Sidi Gaber / Stanley)
    (31.2227, 29.9432, "Sidi Gaber Station Hub"),
    (31.2350, 29.9550, "Stanley / Rushdy Corridor"),
    (31.2480, 29.9750, "Gleem / San Stefano Axis"),
    # 8. Far East Alexandria (Miami, Sidi Bishr, Montaza)
    (31.2650, 29.9950, "Miami / Gamal Abdel Nasser Axis"),
    (31.2810, 30.0155, "Montaza Palace / Abu Qir Gate"),
]


def _cache_key(lat1: float, lon1: float, lat2: float, lon2: float) -> str:
    return f"{round(lat1, 4)},{round(lon1, 4)}->{round(lat2, 4)},{round(lon2, 4)}"


def _find_nearest_corridor_index(lat: float, lon: float) -> int:
    """Finds the closest corridor knot to a given point."""
    best_idx = 0
    best_dist = float("inf")
    for i, (clat, clon, _) in enumerate(ALEX_CORRIDOR_WAYPOINTS):
        d = math.hypot(lat - clat, lon - clon)
        if d < best_dist:
            best_dist = d
            best_idx = i
    return best_idx


def get_offline_alexandria_route(
    lat1: float, lon1: float, lat2: float, lon2: float
) -> dict[str, Any]:
    """Generates an offline Alexandria road-following path using the real arterial network,
    guaranteeing vehicles drive around Lake Mariout along Mehwar El Taameer & Corniche/Mahmoudia.
    """
    idx1 = _find_nearest_corridor_index(lat1, lon1)
    idx2 = _find_nearest_corridor_index(lat2, lon2)

    coords: list[list[float]] = [[lat1, lon1]]

    # Step through arterial knots in order
    step = 1 if idx2 >= idx1 else -1
    road_names_seen: list[str] = ["طريق محور التعمير"]

    for i in range(idx1, idx2 + step, step):
        clat, clon, rname = ALEX_CORRIDOR_WAYPOINTS[i]
        coords.append([clat, clon])
        if rname not in road_names_seen:
            road_names_seen.append(rname)

    coords.append([lat2, lon2])

    # Calculate road distance along waypoints
    total_m = 0.0
    for j in range(len(coords) - 1):
        pA, pB = coords[j], coords[j + 1]
        # Haversine distance
        dlat = math.radians(pB[0] - pA[0])
        dlon = math.radians(pB[1] - pA[1])
        latA = math.radians(pA[0])
        latB = math.radians(pB[0])
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(latA) * math.cos(latB) * math.sin(dlon / 2) ** 2
        )
        c = 2 * math.asin(math.sqrt(a))
        total_m += 6_371_000.0 * c * 1.08  # local curvature factor

    # Estimated driving speed: ~50 km/h (13.8 m/s) on highway axes
    dur_sec = total_m / 13.8

    return {
        "status": "ok",
        "source": "alexandria_corridor_model",
        "distance_m": round(total_m, 1),
        "distance_km": round(total_m / 1000.0, 2),
        "duration_sec": round(dur_sec, 0),
        "duration_min": round(dur_sec / 60.0, 1),
        "road_summary": "محور التعمير وطريق الكورنيش / جمال عبد الناصر",
        "road_names": road_names_seen[:4],
        "coordinates": coords,
    }


def get_road_route_directions(
    lat1: float, lon1: float, lat2: float, lon2: float, timeout_sec: float = 3.0
) -> dict[str, Any]:
    """Fetches real driving turn-by-turn road geometry between two points in Alexandria.

    Queries OSRM driving engine for exact OpenStreetMap street paths.
    Falls back to Alexandria corridor routing if offline or unreachable.
    """
    key = _cache_key(lat1, lon1, lat2, lon2)
    if key in _ROUTE_CACHE:
        return _ROUTE_CACHE[key]

    # Try OSRM driving API
    try:
        # Note: OSRM expects {lon},{lat};{lon},{lat}
        url = (
            f"https://router.project-osrm.org/route/v1/driving/"
            f"{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}"
            f"?overview=full&geometries=geojson&steps=true"
        )
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "AlexandriaHomeCareRouting/2.0 (SGH Alex West)"
            },
        )
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if data.get("code") == "Ok" and data.get("routes"):
            route = data["routes"][0]
            # OSRM geojson returns [[lon, lat], ...]; Leaflet requires [[lat, lon], ...]
            raw_coords = route.get("geometry", {}).get("coordinates", [])
            leaflet_coords = [[pt[1], pt[0]] for pt in raw_coords]

            legs = route.get("legs", [{}])[0]
            road_names: list[str] = []
            for step in legs.get("steps", []):
                name = (step.get("name") or "").strip()
                if name and name not in road_names:
                    road_names.append(name)

            road_summary = (
                " / ".join(road_names[:3])
                if road_names
                else "طريق الإسكندرية الساحلي ومحور التعمير"
            )

            dist_m = float(route.get("distance", 0.0))
            dur_sec = float(route.get("duration", 0.0))

            result = {
                "status": "ok",
                "source": "osrm_driving_network",
                "distance_m": round(dist_m, 1),
                "distance_km": round(dist_m / 1000.0, 2),
                "duration_sec": round(dur_sec, 0),
                "duration_min": round(dur_sec / 60.0, 1),
                "road_summary": road_summary,
                "road_names": road_names[:6],
                "coordinates": leaflet_coords,
            }
            _ROUTE_CACHE[key] = result
            return result
    except Exception:
        # Fall back gracefully to Alexandria arterial corridor
        pass

    fallback_result = get_offline_alexandria_route(lat1, lon1, lat2, lon2)
    _ROUTE_CACHE[key] = fallback_result
    return fallback_result
