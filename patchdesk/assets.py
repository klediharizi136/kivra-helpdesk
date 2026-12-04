"""IT-Inventar: Geräte und Lizenzen, mit Tickets verknüpfbar (nur Agents/Admins)."""
import csv
import io
from datetime import date, timedelta

from flask import (Blueprint, Response, abort, flash, g, redirect, render_template, request,
                   url_for)

from . import audit
from .db import get_db
from .i18n import t
from .security import role_required
from .timeutil import now_str

bp = Blueprint("assets", __name__, url_prefix="/assets")
KINDS = ("laptop", "desktop", "monitor", "phone", "printer", "server", "network",
         "peripheral", "license", "other")
STATUSES = ("in_use", "in_stock", "repair", "retired")
PER_PAGE = 25
SOON_DAYS = 30


def asset_no(aid):
    return "IT-%04d" % aid


def expiry_state(expires_at):
    """'expired', 'soon' (innerhalb 30 Tage) oder ''."""
    if not expires_at:
        return ""
    try:
        d = date.fromisoformat(expires_at)
    except ValueError:
        return ""
    today = date.today()
    if d < today:
        return "expired"
    return "soon" if d <= today + timedelta(days=SOON_DAYS) else ""


def users_list():
    return get_db().execute(
        "SELECT id, name FROM users WHERE active=1 ORDER BY name").fetchall()


def _filters(args):
    where, params = [], {}
    q = args.get("q", "").strip()
    if q:
        params["q"] = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(a.name LIKE :q ESCAPE '\\' OR a.serial LIKE :q ESCAPE '\\'"
                     " OR a.model LIKE :q ESCAPE '\\' OR a.location LIKE :q ESCAPE '\\')")
    if args.get("kind") in KINDS:
        where.append("a.kind = :kind")
        params["kind"] = args["kind"]
    if args.get("status") in STATUSES:
        where.append("a.status = :status")
        params["status"] = args["status"]
    asg = args.get("assigned", "")
    if asg == "none":
        where.append("a.assigned_to IS NULL")
    elif asg.isdigit():
        where.append("a.assigned_to = :asg")
        params["asg"] = int(asg)
    if args.get("expiring") == "1":
        where.append("a.expires_at IS NOT NULL AND a.expires_at != '' AND a.expires_at <= :limit"
                     " AND a.status != 'retired'")
        params["limit"] = str(date.today() + timedelta(days=SOON_DAYS))
    return where, params


_SELECT = ("SELECT a.*, u.name AS user_name FROM assets a"
           " LEFT JOIN users u ON u.id = a.assigned_to")


@bp.route("")
@role_required("agent", "admin")
def index():
    db = get_db()
    where, params = _filters(request.args)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.execute("SELECT COUNT(*) FROM assets a" + clause, params).fetchone()[0]
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    pages = max(1, -(-total // PER_PAGE))
    page = min(page, pages)
    rows = db.execute(_SELECT + clause + " ORDER BY a.name COLLATE NOCASE LIMIT :l OFFSET :o",
                      {**params, "l": PER_PAGE, "o": (page - 1) * PER_PAGE}).fetchall()
    return render_template("assets.html", rows=rows, total=total, page=page, pages=pages,
                           args=request.args, kinds=KINDS, statuses=STATUSES, users=users_list())


@bp.route("/export.csv")
@role_required("agent", "admin")
def export():
    where, params = _filters(request.args)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    rows = get_db().execute(_SELECT + clause + " ORDER BY a.id", params).fetchall()
    out = io.StringIO()
    out.write("﻿")
    w = csv.writer(out, delimiter=";" if g.lang == "de" else ",")
    w.writerow([t(k) for k in ("f.no", "f.name", "asset.kind", "f.status", "asset.serial",
                               "asset.model", "asset.assigned", "asset.location",
                               "asset.purchase", "asset.expires")])

    def safe(v):
        s = "" if v is None else str(v)
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

    for r in rows:
        w.writerow([safe(x) for x in (
            asset_no(r["id"]), r["name"], t("asset.kind." + r["kind"]),
            t("asset.status." + r["status"]), r["serial"], r["model"], r["user_name"],
            r["location"], r["purchase_date"], r["expires_at"])])
    return Response(out.getvalue(), mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": "attachment; filename=patchdesk-assets.csv"})


def _read_form():
    f = request.form
    form = {k: f.get(k, "").strip() for k in (
        "name", "kind", "status", "serial", "model", "assigned_to", "location",
        "purchase_date", "expires_at", "notes")}
    errors = {}
    if not 1 <= len(form["name"]) <= 120:
        errors["name"] = t("val.name")
    if form["kind"] not in KINDS:
        errors["kind"] = t("val.role")
    if form["status"] not in STATUSES:
        errors["status"] = t("val.role")
    for k, n in (("serial", 80), ("model", 80), ("location", 80), ("notes", 2000)):
        if len(form[k]) > n:
            errors[k] = t("asset.val_long")
    for k in ("purchase_date", "expires_at"):
        if form[k]:
            try:
                date.fromisoformat(form[k])
            except ValueError:
                errors[k] = t("asset.val_date")
    assigned = None
    if form["assigned_to"]:
        if form["assigned_to"].isdigit() and get_db().execute(
                "SELECT 1 FROM users WHERE id=? AND active=1", (int(form["assigned_to"]),)).fetchone():
            assigned = int(form["assigned_to"])
        else:
            errors["assigned_to"] = t("asset.val_user")
    return form, errors, assigned


def _save(aid, form, assigned):
    db, now = get_db(), now_str()
    vals = (form["name"], form["kind"], form["status"], form["serial"] or None,
            form["model"] or None, assigned, form["location"] or None,
            form["purchase_date"] or None, form["expires_at"] or None, form["notes"])
    if aid is None:
        cur = db.execute(
            "INSERT INTO assets(name, kind, status, serial, model, assigned_to, location,"
            " purchase_date, expires_at, notes, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", vals + (now, now))
        aid = cur.lastrowid
        audit.log("asset_create", "asset", aid, form["name"])
    else:
        db.execute(
            "UPDATE assets SET name=?, kind=?, status=?, serial=?, model=?, assigned_to=?,"
            " location=?, purchase_date=?, expires_at=?, notes=?, updated_at=? WHERE id=?",
            vals + (now, aid))
        audit.log("asset_update", "asset", aid, form["name"])
    db.commit()
    return aid


@bp.route("/new", methods=("GET", "POST"))
@role_required("agent", "admin")
def new():
    form = {"name": "", "kind": "laptop", "status": "in_use", "serial": "", "model": "",
            "assigned_to": "", "location": "", "purchase_date": "", "expires_at": "", "notes": ""}
    errors = {}
    if request.method == "POST":
        form, errors, assigned = _read_form()
        if not errors:
            aid = _save(None, form, assigned)
            flash(t("flash.saved"), "success")
            return redirect(url_for("assets.detail", aid=aid))
    return render_template("asset_form.html", form=form, errors=errors, asset=None,
                           kinds=KINDS, statuses=STATUSES, users=users_list())


@bp.route("/<int:aid>")
@role_required("agent", "admin")
def detail(aid):
    db = get_db()
    a = db.execute(_SELECT + " WHERE a.id=?", (aid,)).fetchone()
    if a is None:
        abort(404)
    tickets = db.execute(
        "SELECT t.id, t.title, t.status, t.priority, t.updated_at FROM ticket_assets ta"
        " JOIN tickets t ON t.id = ta.ticket_id WHERE ta.asset_id=? ORDER BY t.updated_at DESC",
        (aid,)).fetchall()
    return render_template("asset_detail.html", a=a, tickets=tickets)


@bp.route("/<int:aid>/edit", methods=("GET", "POST"))
@role_required("agent", "admin")
def edit(aid):
    db = get_db()
    a = db.execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone()
    if a is None:
        abort(404)
    form = {k: ("" if a[k] is None else str(a[k])) for k in (
        "name", "kind", "status", "serial", "model", "assigned_to", "location",
        "purchase_date", "expires_at", "notes")}
    errors = {}
    if request.method == "POST":
        form, errors, assigned = _read_form()
        if not errors:
            _save(aid, form, assigned)
            flash(t("flash.saved"), "success")
            return redirect(url_for("assets.detail", aid=aid))
    return render_template("asset_form.html", form=form, errors=errors, asset=a,
                           kinds=KINDS, statuses=STATUSES, users=users_list())


@bp.route("/<int:aid>/delete", methods=("POST",))
@role_required("admin")
def delete(aid):
    db = get_db()
    a = db.execute("SELECT * FROM assets WHERE id=?", (aid,)).fetchone()
    if a is None:
        abort(404)
    db.execute("DELETE FROM assets WHERE id=?", (aid,))
    db.commit()
    audit.log("asset_delete", "asset", aid, a["name"])
    flash(t("asset.deleted"), "success")
    return redirect(url_for("assets.index"))
