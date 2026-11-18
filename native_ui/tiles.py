"""Street-map background for the route map (optional, needs internet).

Standard OpenStreetMap raster tiles are fetched in a background thread, kept in a disk cache
(<data folder>/map_cache) and drawn behind the route. Only tile numbers (which part of the map is on screen) are
sent; no patient, PIN or address data ever leaves the app. Offline, or if a tile cannot be fetched, the plain grid
map is shown instead. Tiles are copyright OpenStreetMap contributors (ODbL), shown as an attribution on the map.
Set SGH_NO_MAP_TILES=1 to switch the feature off completely.
"""

from __future__ import annotations

import math
import os
import queue
import time
import urllib.request

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage

import app_paths

TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
USER_AGENT = "SGH-HomeCare-Portal/2.1 (hospital desktop application; map tiles are cached locally)"
MIN_ZOOM, MAX_ZOOM = 8, 17
RETRY_AFTER_S = 90


def disabled() -> bool:
    return os.environ.get("SGH_NO_MAP_TILES", "") == "1"


def tile_xy(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Fractional tile coordinates of a point (Web Mercator)."""
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(max(-85.0511, min(85.0511, lat)))
    y = (1.0 - math.log(math.tan(lat_r) + 1.0 / math.cos(lat_r)) / math.pi) / 2.0 * n
    return x, y


def tile_corner(x: int, y: int, z: int) -> tuple[float, float]:
    """(lat, lon) of the north-west corner of a tile."""
    n = 2 ** z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    return lat, lon


def zoom_for(px_per_degree_lon: float) -> int:
    """The tile zoom whose tiles come out near 256-512 screen pixels wide."""
    if px_per_degree_lon <= 0:
        return MIN_ZOOM
    z = round(math.log2(360.0 * px_per_degree_lon / 320.0))
    return max(MIN_ZOOM, min(MAX_ZOOM, int(z)))


def cache_path(z: int, x: int, y: int) -> str:
    return os.path.join(app_paths.DATA_DIR, "map_cache", str(z), str(x), f"{y}.png")


def fetch(z: int, x: int, y: int, timeout: float = 6.0) -> bytes:
    """One tile from the server (blocking). Raises on any failure."""
    req = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URL
        return resp.read()


class _Worker(QThread):
    ready = Signal(int, int, int)

    def __init__(self, jobs: "queue.Queue[tuple[int, int, int]]", failed: dict) -> None:
        super().__init__()
        self.jobs, self.failed, self._stop = jobs, failed, False

    def run(self) -> None:
        while not self._stop:
            try:
                z, x, y = self.jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            path = cache_path(z, x, y)
            try:
                if not os.path.exists(path):
                    blob = fetch(z, x, y)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    tmp = path + ".part"
                    with open(tmp, "wb") as fh:
                        fh.write(blob)
                    os.replace(tmp, path)
                self.ready.emit(z, x, y)
            except Exception:
                self.failed[(z, x, y)] = time.monotonic()

    def stop(self) -> None:
        self._stop = True


class TileLayer(QObject):
    """Memory + disk cache of tiles with a small background fetcher. `updated` fires when a tile arrives."""

    updated = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.enabled = not disabled()
        self._mem: dict[tuple[int, int, int], QImage] = {}
        self._queued: set[tuple[int, int, int]] = set()
        self._failed: dict[tuple[int, int, int], float] = {}
        self._jobs: "queue.Queue[tuple[int, int, int]]" = queue.Queue()
        self._workers: list[_Worker] = []

    def get(self, z: int, x: int, y: int) -> QImage | None:
        """The tile if it is already available (memory or disk); otherwise queue it and return None."""
        key = (z, x, y)
        img = self._mem.get(key)
        if img is not None:
            return img
        path = cache_path(z, x, y)
        if os.path.exists(path):
            img = QImage(path)
            if not img.isNull():
                self._mem[key] = img
                if len(self._mem) > 400:
                    self._mem.pop(next(iter(self._mem)))
                return img
        failed_at = self._failed.get(key)
        if failed_at is not None and time.monotonic() - failed_at > RETRY_AFTER_S:      # try again after a while
            self._failed.pop(key, None)
            self._queued.discard(key)
        if self.enabled and key not in self._queued and key not in self._failed:
            self._queued.add(key)
            self._ensure_workers()
            self._jobs.put(key)
        return None

    def _ensure_workers(self) -> None:
        if self._workers:
            return
        for _ in range(2):                      # two connections at most: polite to the tile server
            w = _Worker(self._jobs, self._failed)
            w.ready.connect(self._arrived)
            w.start()
            self._workers.append(w)

    def _arrived(self, z: int, x: int, y: int) -> None:
        self._queued.discard((z, x, y))
        self.updated.emit()

    def shutdown(self) -> None:
        for w in self._workers:
            w.stop()
        for w in self._workers:
            w.wait(1500)
        self._workers = []
