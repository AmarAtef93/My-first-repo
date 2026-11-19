"""Small per-user interface preferences kept in `ui_prefs.json` in the data folder.

* table layouts: the column widths and the sort column a user chose, per table (remembered between sessions);
* text size: 100 / 115 / 130 % of the normal font.
Nothing here is patient data; a missing or damaged file simply means the defaults.
"""

from __future__ import annotations

import json
import os
from typing import Any

import app_paths

TEXT_SIZES = (100, 115, 130)
_cache: dict[str, Any] | None = None


def _path() -> str:
    return os.path.join(app_paths.DATA_DIR, "ui_prefs.json")


def load() -> dict[str, Any]:
    global _cache
    if _cache is None:
        try:
            with open(_path(), encoding="utf-8") as fh:
                val = json.load(fh)
            _cache = val if isinstance(val, dict) else {}
        except (OSError, ValueError):
            _cache = {}
    return _cache


def save() -> None:
    try:
        tmp = _path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(load(), fh, ensure_ascii=False, indent=1)
        os.replace(tmp, _path())
    except OSError:
        pass                                   # preferences are a convenience; never fail an action over them


def table_state(key: str) -> dict[str, Any]:
    return dict((load().get("tables") or {}).get(key) or {})


def set_table_state(key: str, state: dict[str, Any]) -> None:
    load().setdefault("tables", {})[key] = state
    save()


def text_size() -> int:
    v = load().get("text_size", 100)
    return v if v in TEXT_SIZES else 100


def set_text_size(percent: int) -> None:
    load()["text_size"] = percent if percent in TEXT_SIZES else 100
    save()
