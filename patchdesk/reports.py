"""Berichte und Statistiken (Agents/Admins): Kennzahlen, Diagramme, Export als CSV/Excel."""
import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, g, render_template, request

from . import xlsx
from .db import get_db
from .i18n import cat_name, t
from .security import role_required
from .services import PRIORITIES, ticket_no
from .timeutil import now_dt

bp = Blueprint("reports", __name__, url_prefix="/reports")
MAX_DAYS = 366


def parse_args(args):
    today = now_dt().date()
    try:
        end = date.fromisoformat(args.get("to", ""))
    except ValueError:
        end = today
    try:
        start = date.fromisoformat(args.get("from", ""))
    except ValueError:
        start = end - timedelta(days=29)
    if start > end:
        start, end = end, start
    if (end - start).days >= MAX_DAYS:
        start = end - timedelta(days=MAX_DAYS - 1)
    ids = {}
    for k in ("team", "category", "agent"):
        v = args.get(k, "")
        ids[k] = int(v) if v.isdigit() else None
    return start, end, ids


def _ts(d):
    return "%s 00:00:00" % d


def _hours(a, b):
    try:
        return (datetime.strptime(b, "%Y-%m-%d %H:%M:%S")
                - datetime.strptime(a, "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def _avg(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def load(start, end, ids):
    """Alle Tickets, die im Zeitraum erstellt ODER abgeschlossen wurden (mit Filtern)."""
    s, e = _ts(start), _ts(end + timedelta(days=1))
    where, params = [], {"s": s, "e": e}
    for key, col in (("team", "t.team_id"), ("category", "t.category_id"), ("agent", "t.assignee_id")):
        if ids[key] is not None:
            where.append("%s = :%s" % (col, key))
            params[key] = ids[key]
    extra = (" AND " + " AND ".join(where)) if where else ""
    rows = get_db().execute(
        "SELECT t.*, c.name_de, c.name_en, tm.name AS team_name, a.name AS assignee_name,"
        " r.name AS requester_name,"
        " COALESCE(t.resolved_at, t.closed_at) AS done_at,"
        " (SELECT GROUP_CONCAT(g.name, ', ') FROM ticket_tags tt JOIN tags g ON g.id=tt.tag_id"
        "  WHERE tt.ticket_id = t.id) AS tag_names"
        " FROM tickets t LEFT JOIN categories c ON c.id=t.category_id"
        " LEFT JOIN teams tm ON tm.id=t.team_id LEFT JOIN users a ON a.id=t.assignee_id"
        " JOIN users r ON r.id=t.requester_id"
        " WHERE ((t.created_at >= :s AND t.created_at < :e)"
        "  OR (COALESCE(t.resolved_at, t.closed_at) >= :s AND COALESCE(t.resolved_at, t.closed_at) < :e))"
        " AND t.merged_into IS NULL" + extra + " ORDER BY t.created_at", params).fetchall()
    return rows, s, e


def sla_met(r):
    if not r["done_at"] or not r["due_at"]:
        return None
    return r["done_at"] <= r["due_at"]


def summarize(rows, s, e):
    created = [r for r in rows if s <= r["created_at"] < e]
    done = [r for r in rows if r["done_at"] and s <= r["done_at"] < e]
    res_h = [_hours(r["created_at"], r["done_at"]) for r in done]
    fr_h = [_hours(r["created_at"], r["first_response_at"]) for r in created
            if r["first_response_at"]]
    met = [sla_met(r) for r in done if sla_met(r) is not None]
    ratings = [r["rating"] for r in done if r["rating"]]
    return {
        "created": len(created), "resolved": len(done),
        "avg_resolution": _avg(res_h), "avg_first_response": _avg(fr_h),
        "sla_pct": (100.0 * sum(met) / len(met)) if met else None, "sla_n": len(met),
        "rating": _avg(ratings), "rating_n": len(ratings),
    }, created, done


def group_rows(created, done, keyfunc):
    groups = defaultdict(lambda: {"created": 0, "resolved": 0, "res": [], "met": [], "rate": []})
    for r in created:
        groups[keyfunc(r)]["created"] += 1
    for r in done:
        g_ = groups[keyfunc(r)]
        g_["resolved"] += 1
        g_["res"].append(_hours(r["created_at"], r["done_at"]))
        if sla_met(r) is not None:
            g_["met"].append(sla_met(r))
        if r["rating"]:
            g_["rate"].append(r["rating"])
    out = []
    for key, v in groups.items():
        out.append({"key": key, "created": v["created"], "resolved": v["resolved"],
                    "avg_resolution": _avg(v["res"]),
                    "sla_pct": (100.0 * sum(v["met"]) / len(v["met"])) if v["met"] else None,
                    "rating": _avg(v["rate"])})
    out.sort(key=lambda x: (-x["created"], -x["resolved"], str(x["key"])))
    return out


def series(start, end, created, done):
    """Balkendiagramm: täglich (bis 45 Tage) oder wöchentlich; gibt SVG-Geometrie zurück."""
    days = (end - start).days + 1
    step_days = 1 if days <= 45 else 7
    buckets = []
    d = start
    while d <= end:
        buckets.append(d)
        d += timedelta(days=step_days)
    index = {}
    for b in buckets:
        for k in range(step_days):
            index[b + timedelta(days=k)] = b
    cnt_c, cnt_r = defaultdict(int), defaultdict(int)
    for r in created:
        cnt_c[index.get(date.fromisoformat(r["created_at"][:10]))] += 1
    for r in done:
        cnt_r[index.get(date.fromisoformat(r["done_at"][:10]))] += 1
    peak = max([4] + list(cnt_c.values()) + list(cnt_r.values()))
    peak = peak if peak % 2 == 0 else peak + 1
    w, h, left, bottom, top = 760, 220, 30, 26, 10
    plot_h = h - bottom - top
    step = (w - left) / len(buckets)
    bar = max(2, min(14, (step - 4) / 2))
    fmt = "%d.%m." if g.lang == "de" else "%m/%d"
    bars, ticks = [], []
    every = max(1, len(buckets) // 12)
    for i, b in enumerate(buckets):
        gx = left + i * step + (step - (2 * bar + 2)) / 2
        for j, (cls, val, name) in enumerate((("c", cnt_c.get(b, 0), "created"),
                                              ("r", cnt_r.get(b, 0), "resolved"))):
            bh = plot_h * val / peak
            bars.append({"x": round(gx + j * (bar + 2), 1), "y": round(top + plot_h - bh, 1),
                         "h": round(bh, 1), "w": round(bar, 1), "cls": cls, "val": val,
                         "day": b.strftime(fmt), "name": name})
        if i % every == 0:
            ticks.append({"x": round(left + i * step + step / 2, 1), "text": b.strftime(fmt)})
    grid = [{"y": round(top + plot_h - plot_h * k / 2, 1), "v": peak * k // 2} for k in range(3)]
    return {"w": w, "h": h, "left": left, "bars": bars, "ticks": ticks, "grid": grid,
            "base": top + plot_h + 15, "weekly": step_days == 7}


def filter_options():
    db = get_db()
    return {
        "teams": db.execute("SELECT id, name FROM teams WHERE active=1 ORDER BY name").fetchall(),
        "categories": db.execute("SELECT * FROM categories ORDER BY sort, id").fetchall(),
        "agents": db.execute("SELECT id, name FROM users WHERE role IN ('agent','admin')"
                             " AND active=1 ORDER BY name").fetchall(),
    }


@bp.route("")
@role_required("agent", "admin")
def index():
    start, end, ids = parse_args(request.args)
    rows, s, e = load(start, end, ids)
    kpi, created, done = summarize(rows, s, e)
    by_cat = group_rows(created, done, lambda r: cat_name(r) if r["category_id"] else "–")
    by_agent = group_rows([r for r in created if r["assignee_name"]],
                          [r for r in done if r["assignee_name"]], lambda r: r["assignee_name"])
    by_team = group_rows([r for r in created if r["team_name"]],
                         [r for r in done if r["team_name"]], lambda r: r["team_name"])
    by_prio = {p: {"created": 0, "resolved": 0, "res": []} for p in PRIORITIES}
    for r in created:
        by_prio[r["priority"]]["created"] += 1
    for r in done:
        by_prio[r["priority"]]["resolved"] += 1
        by_prio[r["priority"]]["res"].append(_hours(r["created_at"], r["done_at"]))
    for v in by_prio.values():
        v["avg_resolution"] = _avg(v["res"])
    open_now = get_db().execute(
        "SELECT COUNT(*) FROM tickets WHERE status IN ('open','in_progress','waiting')"
        " AND merged_into IS NULL").fetchone()[0]
    max_cat = max([c["created"] for c in by_cat] + [1])
    max_prio = max([v["created"] for v in by_prio.values()] + [1])
    qs = {k: v for k, v in request.args.items() if k in ("from", "to", "team", "category", "agent") and v}
    qs.setdefault("from", str(start))
    qs.setdefault("to", str(end))
    return render_template(
        "reports.html", start=start, end=end, ids=ids, kpi=kpi, chart=series(start, end, created, done),
        by_cat=by_cat[:10], by_agent=by_agent, by_team=by_team, by_prio=by_prio, open_now=open_now,
        max_cat=max_cat, max_prio=max_prio, qs=qs, **filter_options())


def export_rows(start, end, ids):
    rows, s, e = load(start, end, ids)
    header = [t(k) for k in ("f.no", "f.title", "f.status", "f.priority", "f.category", "f.team",
                             "f.requester", "f.assignee", "f.created", "report.first_response_h",
                             "f.resolved", "report.resolution_h", "f.due", "report.sla_met",
                             "report.rating", "f.tags")]
    out = []
    for r in rows:
        if not (s <= r["created_at"] < e):
            continue
        res = _hours(r["created_at"], r["done_at"]) if r["done_at"] else None
        fr = _hours(r["created_at"], r["first_response_at"]) if r["first_response_at"] else None
        met = sla_met(r)
        out.append([
            ticket_no(r["id"]), r["title"], t("status." + r["status"]), t("prio.%d" % r["priority"]),
            cat_name(r) if r["category_id"] else "", r["team_name"] or "", r["requester_name"],
            r["assignee_name"] or "", r["created_at"],
            round(fr, 2) if fr is not None else "", r["done_at"] or "",
            round(res, 2) if res is not None else "", r["due_at"] or "",
            "" if met is None else (t("ui.yes") if met else t("ui.no")),
            r["rating"] or "", r["tag_names"] or ""])
    return header, out


def _safe(v):
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@bp.route("/export.csv")
@role_required("agent", "admin")
def export_csv():
    start, end, ids = parse_args(request.args)
    header, rows = export_rows(start, end, ids)
    out = io.StringIO()
    out.write("﻿")
    w = csv.writer(out, delimiter=";" if g.lang == "de" else ",")
    w.writerow(header)
    for r in rows:
        w.writerow([_safe(x) for x in r])
    return Response(out.getvalue(), mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": "attachment; filename=patchdesk-report-%s_%s.csv" % (start, end)})


@bp.route("/export.xlsx")
@role_required("agent", "admin")
def export_xlsx():
    start, end, ids = parse_args(request.args)
    header, rows = export_rows(start, end, ids)
    data = xlsx.build(header, [[_safe(x) for x in r] for r in rows], sheet="Patchdesk")
    return Response(
        data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":
                 "attachment; filename=patchdesk-report-%s_%s.xlsx" % (start, end)})
