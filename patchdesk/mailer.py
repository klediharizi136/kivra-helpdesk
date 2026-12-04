"""E-Mail-Postausgang. Jede Mail wird protokolliert (Tabelle `outbox`).
Ist PATCHDESK_SMTP_HOST gesetzt, wird sie zusätzlich per SMTP versendet."""
import smtplib
import sqlite3
import threading
from email.message import EmailMessage

from flask import current_app, g

from . import settings
from .db import get_db
from .timeutil import now_str


def queue(to, subject, body, now=None):
    smtp = bool(settings.mail_config().get("SMTP_HOST")) and not current_app.config.get("TESTING")
    cur = get_db().execute(
        "INSERT INTO outbox(to_email, subject, body, status, created_at) VALUES (?,?,?,?,?)",
        (to, subject, body, "queued" if smtp else "logged", now or now_str()),
    )
    if smtp:
        pending = g.setdefault("pending_mail", [])
        pending.append((cur.lastrowid, to, subject, body))


def flush(app):
    """Nach dem Commit aufrufen: startet den Versand im Hintergrund."""
    pending = g.pop("pending_mail", None)
    if not pending:
        return
    cfg = settings.mail_config()
    cfg["DATABASE"] = app.config["DATABASE"]
    threading.Thread(target=_send_all, args=(cfg, pending), daemon=True).start()


def send_test(to):
    """Sendet sofort eine Testmail mit den aktuellen Einstellungen. → (ok, Fehlertext)."""
    cfg = settings.mail_config()
    if not cfg.get("SMTP_HOST"):
        return False, "SMTP-Server fehlt"
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = cfg["MAIL_FROM"], to, "Test"
        msg.set_content("OK – E-Mail-Versand funktioniert.")
        with smtplib.SMTP(cfg["SMTP_HOST"], int(cfg["SMTP_PORT"] or 25), timeout=10) as s:
            if cfg.get("SMTP_STARTTLS"):
                s.starttls()
            if cfg.get("SMTP_USER"):
                s.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"] or "")
            s.send_message(msg)
        return True, ""
    except Exception as e:  # Fehlertext dem Administrator zeigen
        return False, "%s: %s" % (type(e).__name__, str(e)[:200])


def _send_all(cfg, pending):
    for row_id, to, subject, body in pending:
        status = "sent"
        try:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = cfg["MAIL_FROM"], to, subject
            msg.set_content(body)
            with smtplib.SMTP(cfg["SMTP_HOST"], int(cfg["SMTP_PORT"] or 25), timeout=10) as s:
                if cfg.get("SMTP_STARTTLS"):
                    s.starttls()
                if cfg.get("SMTP_USER"):
                    s.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"] or "")
                s.send_message(msg)
        except Exception:
            status = "failed"
        try:
            conn = sqlite3.connect(cfg["DATABASE"])
            conn.execute("UPDATE outbox SET status=? WHERE id=?", (status, row_id))
            conn.commit()
            conn.close()
        except Exception:
            pass
