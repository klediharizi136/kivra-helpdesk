"""Kleine JSON-API (nur lesend, Sitzung nötig)."""
from flask import Blueprint, g, jsonify, request

from . import services
from .db import get_db
from .i18n import cat_name
from .sla import sla_info
from .tickets import get_ticket, query_tickets
from .timeutil import iso, now_str

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.before_request
def require_login():
    if g.user is None:
        return jsonify(error=401), 401
    return None


def serialize(r):
    return {
        "id": r["id"], "number": services.ticket_no(r["id"]), "title": r["title"],
        "status": r["status"], "priority": r["priority"],
        "category": cat_name(r) if r["category_id"] else None,
        "requester": r["requester_name"], "assignee": r["assignee_name"],
        "created_at": iso(r["created_at"]), "updated_at": iso(r["updated_at"]),
        "due_at": iso(r["due_at"]), "sla": sla_info(r)["state"],
    }


@bp.route("/tickets")
def tickets():
    try:
        page = max(1, int(request.args.get("page", 1)))
        per = min(100, max(1, int(request.args.get("per_page", 25))))
    except ValueError:
        return jsonify(error=400), 400
    rows, total = query_tickets(request.args, page, per)
    return jsonify(total=total, page=page, per_page=per, items=[serialize(r) for r in rows])


@bp.route("/tickets/<int:ticket_id>")
def ticket(ticket_id):
    return jsonify(serialize(get_ticket(ticket_id)))


@bp.route("/stats")
def stats():
    db = get_db()
    where, params = "", ()
    if g.user["role"] == "user":
        where, params = " WHERE requester_id=?", (g.user["id"],)
    by_status = {s: 0 for s in services.STATUSES}
    for r in db.execute("SELECT status, COUNT(*) n FROM tickets" + where + " GROUP BY status", params):
        by_status[r["status"]] = r["n"]
    clause = " AND requester_id=?" if where else ""
    overdue = db.execute(
        "SELECT COUNT(*) FROM tickets WHERE status IN ('open','in_progress') AND due_at < ?" + clause,
        (now_str(), *params)).fetchone()[0]
    return jsonify(by_status=by_status, overdue=overdue, total=sum(by_status.values()))
