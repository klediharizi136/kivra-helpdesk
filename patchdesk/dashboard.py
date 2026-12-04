from datetime import timedelta

from flask import Blueprint, g, render_template

from . import services
from .db import get_db
from .security import login_required as login_required_view
from .services import ACTIVE, STATUSES
from .timeutil import now_dt, now_str, to_str

bp = Blueprint("dashboard", __name__)


def daily_series(days=14):
    """Geometrie für das SVG-Balkendiagramm (erstellt vs. gelöst pro Tag)."""
    db = get_db()
    today = now_dt().date()
    labels = [today - timedelta(days=i) for i in range(days - 1, -1, -1)]
    since = "%s 00:00:00" % labels[0]
    created = {r["d"]: r["n"] for r in db.execute(
        "SELECT date(created_at) d, COUNT(*) n FROM tickets WHERE created_at>=? GROUP BY d", (since,))}
    resolved = {r["d"]: r["n"] for r in db.execute(
        "SELECT date(COALESCE(resolved_at, closed_at)) d, COUNT(*) n FROM tickets"
        " WHERE COALESCE(resolved_at, closed_at)>=? GROUP BY d", (since,))}
    peak = max([1, 4] + list(created.values()) + list(resolved.values()))
    peak = peak if peak % 2 == 0 else peak + 1
    w, h, left, bottom, top = 640, 200, 30, 24, 10
    plot_h = h - bottom - top
    step = (w - left) / days
    bar = 11
    bars, ticks = [], []
    for i, d in enumerate(labels):
        key = str(d)
        gx = left + i * step + (step - (2 * bar + 3)) / 2
        for j, (cls, val, name) in enumerate((("c", created.get(key, 0), "created"),
                                              ("r", resolved.get(key, 0), "resolved"))):
            bh = plot_h * val / peak
            bars.append({"x": round(gx + j * (bar + 3), 1), "y": round(top + plot_h - bh, 1),
                         "h": round(bh, 1), "w": bar, "cls": cls, "val": val,
                         "day": d.strftime("%d.%m." if g.lang == "de" else "%m/%d"),
                         "name": name})
        if i % 2 == 0 or i == days - 1:
            ticks.append({"x": round(left + i * step + step / 2, 1),
                          "text": d.strftime("%d.%m." if g.lang == "de" else "%m/%d")})
    grid = [{"y": round(top + plot_h - plot_h * k / 2, 1), "v": peak * k // 2} for k in range(3)]
    return {"w": w, "h": h, "left": left, "bars": bars, "ticks": ticks, "grid": grid,
            "base": top + plot_h + 14}


@bp.route("/")
@login_required_view
def index():
    services.check_sla()
    db = get_db()
    now = now_str()
    if g.user["role"] == "user":
        counts = {s: 0 for s in STATUSES}
        for r in db.execute("SELECT status, COUNT(*) n FROM tickets WHERE requester_id=?"
                            " GROUP BY status", (g.user["id"],)):
            counts[r["status"]] = r["n"]
        from .tickets import BASE_SELECT
        recent = db.execute(
            BASE_SELECT + " WHERE t.requester_id=? ORDER BY t.updated_at DESC LIMIT 6",
            (g.user["id"],)).fetchall()
        return render_template("dashboard_user.html", counts=counts, recent=recent)

    counts = {s: 0 for s in STATUSES}
    for r in db.execute("SELECT status, COUNT(*) n FROM tickets GROUP BY status"):
        counts[r["status"]] = r["n"]
    one = lambda sql, *a: db.execute(sql, a).fetchone()[0]
    since = to_str(now_dt() - timedelta(days=30))
    avg_hours = one(
        "SELECT AVG((julianday(COALESCE(resolved_at, closed_at)) - julianday(created_at)) * 24)"
        " FROM tickets WHERE COALESCE(resolved_at, closed_at) >= ?", since)
    rating = db.execute("SELECT AVG(rating) a, COUNT(rating) n FROM tickets").fetchone()
    first_resp = one(
        "SELECT AVG((julianday(first_response_at) - julianday(created_at)) * 24) FROM tickets"
        " WHERE first_response_at IS NOT NULL AND created_at >= ?", since)
    from .assets import SOON_DAYS
    from datetime import date
    expiring = one(
        "SELECT COUNT(*) FROM assets WHERE status != 'retired' AND expires_at IS NOT NULL"
        " AND expires_at != '' AND expires_at <= ?", str(date.today() + timedelta(days=SOON_DAYS)))
    kpis = {
        "overdue": one("SELECT COUNT(*) FROM tickets WHERE status IN ('open','in_progress')"
                       " AND due_at < ?", now),
        "unassigned": one("SELECT COUNT(*) FROM tickets WHERE assignee_id IS NULL"
                          " AND status IN ('open','in_progress','waiting')"),
        "mine": one("SELECT COUNT(*) FROM tickets WHERE assignee_id=? AND status IN"
                    " ('open','in_progress','waiting')", g.user["id"]),
        "avg_hours": avg_hours, "first_response": first_resp, "expiring": expiring,
        "rating": rating["a"], "rating_n": rating["n"],
    }
    workload = db.execute(
        "SELECT u.name, COUNT(*) n FROM tickets t JOIN users u ON u.id=t.assignee_id"
        " WHERE t.status IN ('open','in_progress','waiting') GROUP BY u.id ORDER BY n DESC, u.name"
    ).fetchall()
    by_prio = {p: 0 for p in services.PRIORITIES}
    for r in db.execute("SELECT priority, COUNT(*) n FROM tickets WHERE status IN"
                        " ('open','in_progress','waiting') GROUP BY priority"):
        by_prio[r["priority"]] = r["n"]
    from .tickets import BASE_SELECT
    attention = db.execute(
        BASE_SELECT + " WHERE t.status IN ('open','in_progress') AND (t.due_at < ? OR t.priority = 4)"
        " ORDER BY t.due_at LIMIT 6", (now,)).fetchall()
    activity = db.execute(
        "SELECT e.*, u.name, t.title FROM events e LEFT JOIN users u ON u.id=e.user_id"
        " JOIN tickets t ON t.id=e.ticket_id WHERE e.kind != 'created'"
        " ORDER BY e.created_at DESC, e.id DESC LIMIT 7").fetchall()
    return render_template(
        "dashboard.html", counts=counts, kpis=kpis, chart=daily_series(), workload=workload,
        by_prio=by_prio, attention=attention, activity=activity,
        max_load=max([r["n"] for r in workload] + [1]), max_prio=max(list(by_prio.values()) + [1]))
