"""Einmal-Links für E-Mail-Bestätigung und Passwort-Rücksetzung (nur der Hash wird gespeichert)."""
import hashlib
import secrets
from datetime import timedelta

from .db import get_db
from .timeutil import now_dt, now_str, to_str

LIFETIME_HOURS = {"verify": 48, "reset": 1}


def _hash(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create(user_id, kind):
    """Erzeugt einen neuen Token, entwertet ältere gleicher Art und gibt den Klartext zurück."""
    db = get_db()
    db.execute("UPDATE auth_tokens SET used=1 WHERE user_id=? AND kind=? AND used=0", (user_id, kind))
    raw = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO auth_tokens(user_id, kind, token_hash, expires_at, created_at) VALUES (?,?,?,?,?)",
        (user_id, kind, _hash(raw), to_str(now_dt() + timedelta(hours=LIFETIME_HOURS[kind])), now_str()))
    return raw


def peek(raw, kind):
    """Gibt die Zeile zurück, wenn der Token gültig ist (nicht benutzt, nicht abgelaufen)."""
    if not raw or len(raw) > 100:
        return None
    row = get_db().execute(
        "SELECT * FROM auth_tokens WHERE token_hash=? AND kind=? AND used=0", (_hash(raw), kind)).fetchone()
    if row is None or row["expires_at"] < now_str():
        return None
    return row


def consume(raw, kind):
    """Gültigen Token einlösen: gibt user_id zurück und entwertet ihn."""
    row = peek(raw, kind)
    if row is None:
        return None
    cur = get_db().execute("UPDATE auth_tokens SET used=1 WHERE id=? AND used=0", (row["id"],))
    return row["user_id"] if cur.rowcount else None
