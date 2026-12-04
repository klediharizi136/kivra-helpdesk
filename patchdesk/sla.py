"""SLA-Logik: Frist pro Priorität (optional nur in Arbeitszeit). Die Uhr pausiert im Status „Wartet“."""
from datetime import datetime, time, timedelta, timezone

from . import settings
from .timeutil import add_hours, now_dt, parse, to_str


def add_business_hours(start_str, hours):
    """Addiert `hours` Arbeitsstunden (Arbeitstage, Zeiten, Feiertage laut Einstellungen)."""
    cfg = settings.business_config()
    tz, start, end = cfg["tz"], cfg["start"], cfg["end"]
    if not cfg["days"] or end <= start:
        return add_hours(start_str, hours)
    cur = parse(start_str).replace(tzinfo=timezone.utc).astimezone(tz)
    remaining = timedelta(hours=float(hours))
    for _ in range(4000):  # Schutz vor Endlosschleife
        day = cur.date()
        if day.isoweekday() in cfg["days"] and day not in cfg["holidays"]:
            opens = datetime.combine(day, start, tzinfo=tz)
            closes = datetime.combine(day, end, tzinfo=tz)
            if cur < opens:
                cur = opens
            if cur < closes:
                free = closes - cur
                if remaining <= free:
                    cur += remaining
                    remaining = timedelta(0)
                    break
                remaining -= free
        cur = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=tz)
    return to_str(cur.astimezone(timezone.utc).replace(tzinfo=None))


def compute_due(start_str, priority):
    hours = settings.sla_hours(priority)
    if settings.get("bh_enabled") == "1":
        return add_business_hours(start_str, hours)
    return add_hours(start_str, hours)


def sla_info(t):
    status = t["status"]
    if status in ("resolved", "closed"):
        return {"state": "done", "hours": None}
    if status == "waiting":
        return {"state": "paused", "hours": None}
    due = parse(t["due_at"])
    if due is None:
        return {"state": "ok", "hours": None}
    hours = (due - now_dt()).total_seconds() / 3600
    if hours < 0:
        return {"state": "overdue", "hours": -hours}
    return {"state": "soon" if hours < 2 else "ok", "hours": hours}
