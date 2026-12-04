"""Zeit-Helfer / Time helpers. Alle Zeiten werden als UTC-Text gespeichert."""
from datetime import datetime, timedelta, timezone

FMT = "%Y-%m-%d %H:%M:%S"


def now_dt():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def to_str(d):
    return d.strftime(FMT)


def now_str():
    return to_str(now_dt())


def parse(s):
    return datetime.strptime(s, FMT) if s else None


def add_hours(s, hours):
    return to_str(parse(s) + timedelta(hours=hours))


def iso(s):
    return s.replace(" ", "T") + "Z" if s else ""
