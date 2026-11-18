"""Search index behind the Ctrl+K command palette.

A small in-memory snapshot (patients, requests, staff) is read when the palette opens and
filtered as you type. Matching ignores case, Arabic diacritics and common Arabic letter
variants (أ إ آ -> ا, ى -> ي, ة -> ه), and every word you type must match.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import db
from . import data

_DIACRITICS = re.compile("[ً-ٰٟـ]")
_TABLE = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})


def normalize(text: Any) -> str:
    s = str(text or "").casefold()
    s = _DIACRITICS.sub("", s).translate(_TABLE)
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class Hit:
    kind: str            # screen | patient | request | receipt | staff | command
    title: str
    subtitle: str = ""
    target: dict[str, Any] = field(default_factory=dict)
    score: int = 9


class Index:
    """Snapshot of searchable records. Build once per palette opening."""

    def __init__(self) -> None:
        conn = db.get_connection()
        try:
            self.patients = [dict(r) for r in conn.execute(
                "SELECT pin, name, COALESCE(name_ar,'') AS name_ar, COALESCE(phone,'') AS phone FROM clinical_patients")]
            self.requests = [dict(r) for r in conn.execute(
                """SELECT r.id, r.status, r.patient_pin, COALESCE(p.name,'') AS patient_name,
                          COALESCE(r.receipt_number,'') AS receipt, r.service_type,
                          COALESCE(r.scheduled_at,'') AS scheduled_at
                   FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin""")]
            self.staff = [dict(r) for r in conn.execute(
                "SELECT id, name, COALESCE(position,'') AS position, COALESCE(arabic_name,'') AS arabic_name "
                "FROM hc_staff_master "
                "UNION ALL SELECT s.id, s.name, COALESCE(s.role_title,''), '' FROM clinical_staff s "
                "WHERE NOT EXISTS (SELECT 1 FROM hc_staff_master m WHERE m.id = s.id)")
                if "UNASSIGNED" not in str(r["id"]).upper()]
        finally:
            conn.close()
        for p in self.patients:
            p["_h"] = normalize(f"{p['pin']} {p['name']} {p['name_ar']} {p['phone']}")
        for r in self.requests:
            r["_h"] = normalize(f"{r['id']} {r['patient_pin']} {r['patient_name']} {r['receipt']}")
            r["_id"] = normalize(r["id"])
            r["_rc"] = normalize(r["receipt"])
        for s in self.staff:
            s["_h"] = normalize(f"{s['id']} {s['name']} {s['arabic_name']} {s['position']}")


def _score(tokens: list[str], hay: str, exact_keys: list[str]) -> int | None:
    """None when a token is missing; lower is better (exact id < prefix < contains)."""
    if not all(t in hay for t in tokens):
        return None
    full = " ".join(tokens)
    if any(k == full for k in exact_keys):
        return 0
    if any(k.startswith(full) for k in exact_keys):
        return 1
    return 2


def search(index: Index, text: str, per_kind: int = 6) -> list[Hit]:
    tokens = normalize(text).split(" ")
    tokens = [t for t in tokens if t]
    if not tokens:
        return []
    hits: list[Hit] = []

    for p in index.patients:
        sc = _score(tokens, p["_h"], [normalize(p["pin"]), normalize(p["name"]), normalize(p["name_ar"])])
        if sc is not None:
            sub = " · ".join(x for x in (p["pin"], p["name_ar"], p["phone"]) if x)
            hits.append(Hit("patient", p["name"], sub, {"pin": p["pin"]}, sc))

    for r in index.requests:
        sc = _score(tokens, r["_h"], [r["_id"], r["_rc"]])
        if sc is None:
            continue
        by_receipt = bool(r["receipt"]) and all(t in r["_rc"] for t in tokens) and not all(t in r["_id"] for t in tokens)
        sub_bits = [r["patient_name"], data.service_name(r["service_type"]), r["status"].replace("_", " ")]
        if by_receipt:
            hits.append(Hit("receipt", r["receipt"], " · ".join(b for b in [r["patient_name"], r["id"]] if b),
                            {"request": r["id"], "status": r["status"]}, sc))
        else:
            hits.append(Hit("request", r["id"], " · ".join(b for b in sub_bits if b),
                            {"request": r["id"], "status": r["status"]}, sc))

    for s in index.staff:
        sc = _score(tokens, s["_h"], [normalize(s["id"]), normalize(s["name"])])
        if sc is not None:
            hits.append(Hit("staff", s["name"], " · ".join(x for x in (s["id"], s["position"]) if x),
                            {"id": s["id"], "name": s["name"]}, sc))

    out: list[Hit] = []
    order = ["patient", "request", "receipt", "staff"]
    for kind in order:
        group = sorted((h for h in hits if h.kind == kind), key=lambda h: (h.score, h.title.casefold()))
        out.extend(group[:per_kind])
    return out


def commands(screens: list[tuple[str, str]], extra: list[Hit] | None = None) -> list[Hit]:
    """Navigation commands: one per screen, plus any extra commands."""
    out = [Hit("screen", label, "", {"screen": key}, 2) for key, label in screens]
    return out + list(extra or [])


def match_commands(cmds: list[Hit], text: str) -> list[Hit]:
    tokens = [t for t in normalize(text).split(" ") if t]
    if not tokens:
        return []
    out = []
    for c in cmds:
        hay = normalize(c.title + " " + str(c.target.get("alt", "")))  # shown name plus its English name
        if all(t in hay for t in tokens):
            out.append(Hit(c.kind, c.title, c.subtitle, c.target, 0 if hay.startswith(tokens[0]) else 2))
    return sorted(out, key=lambda h: (h.score, h.title))
