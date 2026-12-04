"""Auditprotokoll: wer hat wann was geändert (Tabelle `audit_log`)."""
from flask import current_app, g, has_request_context, request

from .db import get_db
from .timeutil import now_str


def client_ip():
    if not has_request_context():
        return ""
    if current_app.config.get("TRUST_PROXY"):
        fwd = request.headers.get("X-Forwarded-For", "")
        if fwd:
            return fwd.split(",")[0].strip()[:64]
    return (request.remote_addr or "")[:64]


def log(action, entity="", entity_id=None, details="", user=None):
    """Schreibt einen Eintrag. `user` = handelnde Person (Standard: angemeldeter Benutzer)."""
    u = user if user is not None else (g.get("user") if has_request_context() else None)
    db = get_db()
    db.execute(
        "INSERT INTO audit_log(user_id, user_name, action, entity, entity_id, details, ip,"
        " created_at) VALUES (?,?,?,?,?,?,?,?)",
        (u["id"] if u else None, u["name"] if u else "", action, entity, entity_id,
         str(details)[:500], client_ip(), now_str()))
    db.commit()
