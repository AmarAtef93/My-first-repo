"""Patient names in both languages, whichever one was entered.

* ``complete(name, name_ar)``: an Arabic name typed into the English field moves to the Arabic field; an empty side is
  filled with a suggested spelling (name dictionary + letter rules, ``native_ui.translit``). A name someone typed is
  never replaced.
* ``fill_missing_patient_names()``: the same for every patient already stored (imports, WhatsApp intake, merges,
  older records); only empty / misplaced names change, after a backup, with one audit event.
"""

from __future__ import annotations

from typing import Any

from native_ui import translit


def _english(text: str) -> str:
    """Every word in English letters (a mixed 'Ahmed محمد' keeps 'Ahmed')."""
    return " ".join(w if not translit.has_arabic(w) else translit.to_english(w) for w in text.split())


def _arabic(text: str) -> str:
    return " ".join(w if translit.has_arabic(w) else translit.to_arabic(w) for w in text.split())


def complete(name: str | None, name_ar: str | None) -> tuple[str, str]:
    en, ar = (name or "").strip(), (name_ar or "").strip()
    if en and translit.has_arabic(en):            # Arabic (or mixed) in the English field
        if not ar:
            ar = _arabic(en)
        en = _english(en)
    if ar and any(not translit.has_arabic(w) for w in ar.split()):   # English words in the Arabic field
        if not en:
            en = _english(ar)
        ar = _arabic(ar)
    if en and not ar:
        ar = translit.to_arabic(en)
    if ar and not en:
        en = translit.to_english(ar)
    return en, ar


def fill_missing_patient_names(backup: bool = True) -> dict[str, Any]:
    import db_core
    conn = db_core.get_connection()
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT pin, COALESCE(name, '') AS name, COALESCE(name_ar, '') AS name_ar FROM clinical_patients")]
    finally:
        conn.close()
    changes = []
    for r in rows:
        en, ar = complete(r["name"], r["name_ar"])
        if (en, ar) != (r["name"].strip(), r["name_ar"].strip()) and en and ar:
            changes.append((r["pin"], r["name"], r["name_ar"], en, ar))
    if not changes:
        return {"filled": 0, "backup": ""}
    name = db_core.backup_database(reason="pre_patient_names")["filename"] if backup else ""
    conn = db_core.get_connection()
    try:
        with conn:
            conn.executemany("UPDATE clinical_patients SET name = ?, name_ar = ? WHERE pin = ?",
                             [(en, ar, pin) for pin, _o, _oa, en, ar in changes])
            db_core.log_audit_event(
                conn, "patient", "names", "fill",
                old_value=[{"pin": p, "name": o, "name_ar": oa} for p, o, oa, _e, _a in changes],
                new_value={"filled": len(changes), "backup": name},
                note=f"Missing English / Arabic patient names suggested for {len(changes)} patient(s)")
    finally:
        conn.close()
    return {"filled": len(changes), "backup": name}
