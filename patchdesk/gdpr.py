"""Datenschutz: Datenexport, Konto löschen (anonymisieren) und automatische Bereinigung."""
import json
import secrets
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from . import settings
from .db import get_db
from .timeutil import now_dt, now_str, to_str

DELETED_NAME = "Gelöschter Benutzer"


def active_admin_count(exclude_id=None):
    row = get_db().execute(
        "SELECT COUNT(*) FROM users WHERE role='admin' AND active=1 AND approved=1 AND id != ?",
        (exclude_id or -1,)).fetchone()
    return row[0]


def can_remove(user):
    """Der letzte aktive Administrator darf nicht entfernt werden."""
    return not (user["role"] == "admin" and user["active"] and active_admin_count(user["id"]) == 0)


def export_user(uid):
    db = get_db()
    u = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    rows = lambda sql, *a: [dict(r) for r in db.execute(sql, a)]  # noqa: E731
    return {
        "exported_at": now_str() + " UTC",
        "profile": {k: u[k] for k in (
            "email", "name", "phone", "role", "lang", "email_notify", "telegram_chat_id",
            "telegram_notify", "email_verified", "approved", "totp_enabled", "consent_at",
            "consent_version", "created_at")},
        "tickets_created": rows(
            "SELECT id, title, description, status, priority, category_id, created_at, updated_at,"
            " resolved_at, closed_at, rating, rating_comment FROM tickets WHERE requester_id=?"
            " ORDER BY id", uid),
        "comments_written": rows(
            "SELECT ticket_id, body, internal, created_at FROM comments WHERE user_id=?"
            " ORDER BY id", uid),
        "attachments_uploaded": rows(
            "SELECT ticket_id, filename, size, created_at FROM attachments WHERE user_id=?"
            " ORDER BY id", uid) if _has_col(db, "attachments", "user_id") else [],
        "assigned_assets": rows(
            "SELECT id, name, kind, serial, model, location, purchase_date, expires_at FROM assets"
            " WHERE assigned_to=?", uid),
        "notifications": rows(
            "SELECT key, params, created_at FROM notifications WHERE user_id=? ORDER BY id DESC"
            " LIMIT 500", uid),
        "security_log": rows(
            "SELECT action, details, ip, created_at FROM audit_log WHERE user_id=? ORDER BY id DESC"
            " LIMIT 500", uid),
    }


def export_json(uid):
    return json.dumps(export_user(uid), ensure_ascii=False, indent=2, default=str)


def _has_col(db, table, col):
    return any(r["name"] == col for r in db.execute("PRAGMA table_info(%s)" % table))


def anonymize_user(uid):
    """Entfernt alle personenbezogenen Daten des Kontos; Tickets bleiben ohne Namensbezug erhalten."""
    db = get_db()
    u = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if u is None:
        return False
    old_email = u["email"]
    db.execute(
        "UPDATE users SET name=?, email=?, password_hash=?, phone=NULL, telegram_chat_id=NULL,"
        " telegram_notify=0, email_notify=0, totp_secret=NULL, totp_enabled=0, recovery_codes=NULL,"
        " active=0, role='user', consent_at=NULL, consent_version=NULL WHERE id=?",
        (DELETED_NAME, "deleted-%d@deleted.invalid" % uid,
         generate_password_hash(secrets.token_urlsafe(24)), uid))
    db.execute("DELETE FROM notifications WHERE user_id=?", (uid,))
    db.execute("DELETE FROM auth_tokens WHERE user_id=?", (uid,))
    db.execute("DELETE FROM outbox WHERE to_email=?", (old_email,))
    db.execute("DELETE FROM team_members WHERE user_id=?", (uid,))
    db.execute("DELETE FROM canned_responses WHERE owner_id=? AND shared=0", (uid,))
    db.execute("UPDATE canned_responses SET owner_id=NULL WHERE owner_id=?", (uid,))
    db.execute("UPDATE assets SET assigned_to=NULL WHERE assigned_to=?", (uid,))
    db.execute("UPDATE articles SET author_id=NULL WHERE author_id=?", (uid,))
    db.execute("UPDATE tickets SET assignee_id=NULL WHERE assignee_id=? AND status IN"
               " ('open','in_progress','waiting')", (uid,))
    db.execute("UPDATE audit_log SET user_name=?, ip='', details='' WHERE user_id=?"
               " OR (entity='user' AND entity_id=?)", (DELETED_NAME, uid, uid))
    db.commit()
    return True


# ------------------------------------------------------------- Bereinigung
_last_day = {"day": None}


def cleanup(force=False):
    """Einmal täglich: alte Protokolle, Versandliste, Tokens und unbestätigte Registrierungen löschen."""
    today = str(now_dt().date())
    if not force and _last_day["day"] == today:
        return None
    if not force and settings.get("last_cleanup") == today:
        _last_day["day"] = today
        return None
    db = get_db()
    from .legal import retention_days
    cut_audit = to_str(now_dt() - timedelta(days=retention_days()))
    cut_mail = to_str(now_dt() - timedelta(days=30))
    cut_tok = to_str(now_dt() - timedelta(days=7))
    cut_reg = to_str(now_dt() - timedelta(days=30))
    n = {}
    n["audit"] = db.execute("DELETE FROM audit_log WHERE created_at < ?", (cut_audit,)).rowcount
    n["outbox"] = db.execute("DELETE FROM outbox WHERE created_at < ?", (cut_mail,)).rowcount
    n["tokens"] = db.execute("DELETE FROM auth_tokens WHERE used=1 OR expires_at < ?", (cut_tok,)).rowcount
    n["registrations"] = db.execute(
        "DELETE FROM users WHERE approved=0 AND email_verified=0 AND created_at < ?"
        " AND NOT EXISTS (SELECT 1 FROM tickets WHERE requester_id=users.id)", (cut_reg,)).rowcount
    db.commit()
    settings.set_many({"last_cleanup": today})
    _last_day["day"] = today
    return n
