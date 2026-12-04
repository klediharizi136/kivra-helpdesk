"""Einstellungen (Tabelle `settings`): SLA-Zeiten, Arbeitszeiten, Zeitzone, Feiertage."""
from datetime import date, datetime, time, timedelta, timezone

from flask import current_app

from .db import get_db

DEFAULTS = {
    "bh_enabled": "0",          # SLA nur innerhalb der Arbeitszeit zählen
    "bh_start": "08:00",
    "bh_end": "17:00",
    "bh_days": "1,2,3,4,5",     # ISO-Wochentage, 1 = Montag
    "tz": "Europe/Berlin",
    "holidays": "",             # ein Datum (JJJJ-MM-TT) pro Zeile
    "base_url": "", "allow_registration": "",
    "smtp_host": "", "smtp_port": "587", "smtp_user": "", "smtp_password": "",
    "smtp_starttls": "1", "mail_from": "",
}


def get(key):
    row = get_db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else DEFAULTS.get(key, "")


def set_many(values):
    db = get_db()
    for k, v in values.items():
        db.execute("INSERT INTO settings(key, value) VALUES (?,?)"
                   " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
    db.commit()


def sla_hours(priority):
    row = get_db().execute("SELECT value FROM settings WHERE key=?",
                           ("sla_%d" % int(priority),)).fetchone()
    if row:
        try:
            return float(row["value"])
        except ValueError:
            pass
    return current_app.config["SLA_HOURS"][int(priority)]


def all_sla_hours():
    return {p: sla_hours(p) for p in (1, 2, 3, 4)}


def parse_time(text, default):
    try:
        h, m = text.split(":")
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        return default


def parse_holidays(text):
    out = set()
    for line in (text or "").replace(",", "\n").splitlines():
        line = line.strip()
        if line:
            try:
                out.add(date.fromisoformat(line))
            except ValueError:
                pass
    return out


def get_tz():
    """Zeitzone der Arbeitszeiten. Ohne tzdata (z. B. Windows) Ersatz: UTC+1."""
    name = get("tz") or DEFAULTS["tz"]
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return timezone(timedelta(hours=1))


def business_config():
    days = {int(x) for x in get("bh_days").split(",") if x.strip().isdigit() and 1 <= int(x) <= 7}
    return {
        "tz": get_tz(),
        "start": parse_time(get("bh_start"), time(8, 0)),
        "end": parse_time(get("bh_end"), time(17, 0)),
        "days": days,
        "holidays": parse_holidays(get("holidays")),
    }


def base_url():
    """Öffentliche Adresse für Links in E-Mails: Einstellung, sonst Umgebungsvariable."""
    return (get("base_url") or current_app.config["BASE_URL"]).strip().rstrip("/")


def registration_allowed():
    v = get("allow_registration")
    if v in ("0", "1"):
        return v == "1"
    return bool(current_app.config["ALLOW_REGISTRATION"])


def mail_config():
    """SMTP-Zugang: Einstellungen der Verwaltung haben Vorrang vor Umgebungsvariablen."""
    cfg = current_app.config
    if get("smtp_host").strip():
        return {"SMTP_HOST": get("smtp_host").strip(), "SMTP_PORT": get("smtp_port") or "587",
                "SMTP_USER": get("smtp_user"), "SMTP_PASSWORD": get("smtp_password"),
                "SMTP_STARTTLS": get("smtp_starttls") != "0",
                "MAIL_FROM": get("mail_from").strip() or get("smtp_user") or "patchdesk@localhost"}
    return {"SMTP_HOST": cfg.get("SMTP_HOST"), "SMTP_PORT": cfg.get("SMTP_PORT"),
            "SMTP_USER": cfg.get("SMTP_USER"), "SMTP_PASSWORD": cfg.get("SMTP_PASSWORD"),
            "SMTP_STARTTLS": cfg.get("SMTP_STARTTLS"), "MAIL_FROM": cfg.get("MAIL_FROM")}
