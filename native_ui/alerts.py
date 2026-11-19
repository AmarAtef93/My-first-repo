"""Notification bell: what needs attention right now.

Three kinds of alert, each with an action:
  * overdue requests  - in Arrangement with a visit date in the past (opens the request);
  * packages near target - one or two sessions left (opens the patient);
  * old backup        - the newest backup is more than BACKUP_MAX_AGE_H hours old, or there is none (opens Backups).
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Any

import db
import reports_queries

BACKUP_MAX_AGE_H = 48


@dataclass
class Alert:
    kind: str                      # overdue | package | phone | backup
    title: str
    detail: str = ""
    target: dict[str, Any] = field(default_factory=dict)


def overdue_requests(today: datetime.date | None = None) -> list[dict[str, Any]]:
    day = (today or datetime.date.today()).isoformat()
    conn = db.get_connection()
    try:
        return [dict(r) for r in conn.execute(
            "SELECT r.id, r.patient_pin, COALESCE(p.name, '') AS patient_name, r.service_type, "
            "substr(r.scheduled_at, 1, 10) AS day FROM hc_requests r LEFT JOIN clinical_patients p ON p.pin = r.patient_pin "
            "WHERE r.status = 'arranging' AND TRIM(COALESCE(r.scheduled_at, '')) <> '' AND substr(r.scheduled_at, 1, 10) < ? "
            "ORDER BY r.scheduled_at", (day,)).fetchall()]
    finally:
        conn.close()


def backup_age_hours(now: datetime.datetime | None = None) -> float | None:
    """Hours since the newest backup, or None when there is no backup at all."""
    rows = db.list_database_backups()
    if not rows:
        return None
    newest = max(rows, key=lambda b: b["created_at"])
    try:
        made = datetime.datetime.strptime(newest["created_at"], "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None
    return ((now or datetime.datetime.now()) - made).total_seconds() / 3600.0


def collect(today: datetime.date | None = None, now: datetime.datetime | None = None) -> list[Alert]:
    from . import data
    out: list[Alert] = []
    for r in overdue_requests(today):
        out.append(Alert("overdue", f"{r['patient_name'] or r['patient_pin']}  ·  {data.service_name(r['service_type'])}",
                         f"{r['id']}  ·  was due {r['day']}", {"request": r["id"]}))
    for p in reports_queries.get_nearing_target():
        left = int(p.get("package_total") or 0) - int(p.get("completed_sessions") or 0)
        out.append(Alert("package", f"{p['patient_name'] or p['patient_pin']}  ·  {data.service_name(p['service_type'])}",
                         f"{left} session(s) left of {p.get('package_total')}", {"pin": p["patient_pin"]}))
    try:
        from . import mobile_sync
        waiting = mobile_sync.pending_count()
    except Exception:
        waiting = 0
    if waiting:
        out.append(Alert("phone", f"{waiting} phone report(s) waiting", "Review and apply them to the visits", {}))
    age = backup_age_hours(now)
    if age is None:
        out.append(Alert("backup", "No backup yet", "Make a backup now", {}))
    elif age > BACKUP_MAX_AGE_H:
        out.append(Alert("backup", "Backup is out of date", f"Last backup {int(age // 24)} day(s) ago", {}))
    return out
