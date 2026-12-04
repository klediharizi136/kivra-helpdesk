import csv
import io
import os
import re
import uuid
from collections import defaultdict

from flask import (Blueprint, Response, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, send_from_directory, url_for)
from werkzeug.utils import secure_filename

from . import audit, services, settings, sla, tools
from .db import get_db
from .i18n import cat_name, t
from .security import login_required, role_required, safe_next
from .services import ACTIVE, PRIORITIES, STAFF, STATUSES
from .timeutil import now_str

bp = Blueprint("tickets", __name__, url_prefix="/tickets")

BASE_SELECT = """
SELECT t.*, c.name_de, c.name_en, r.name AS requester_name, r.email AS requester_email,
       a.name AS assignee_name, tm.name AS team_name
FROM tickets t
LEFT JOIN categories c ON c.id = t.category_id
LEFT JOIN teams tm ON tm.id = t.team_id
JOIN users r ON r.id = t.requester_id
LEFT JOIN users a ON a.id = t.assignee_id
"""
SORTS = {
    "updated": "t.updated_at DESC",
    "created": "t.created_at DESC",
    "priority": "t.priority DESC, t.created_at ASC",
    "due": "(t.due_at IS NULL), t.due_at ASC",
    "id": "t.id DESC",
}


def is_staff():
    return g.user["role"] in STAFF


# ---------------------------------------------------------------- Abfragen
def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def build_filters(args):
    where, params = [], {}
    if not is_staff():
        where.append("t.requester_id = :uid")
        params["uid"] = g.user["id"]
    q = args.get("q", "").strip()
    if q:
        m = re.fullmatch(r"(?:pd-?)?#?(\d+)", q, re.I)
        params["q"], params["qid"] = _like(q), int(m.group(1)) if m else -1
        where.append("(t.title LIKE :q ESCAPE '\\' OR t.description LIKE :q ESCAPE '\\'"
                     " OR t.id = :qid)")
    status = args.get("status", "active")
    if status in STATUSES:
        where.append("t.status = :status")
        params["status"] = status
    elif status == "active":
        where.append("t.status IN ('open','in_progress','waiting')")
    if args.get("priority", "").isdigit() and int(args["priority"]) in PRIORITIES:
        where.append("t.priority = :prio")
        params["prio"] = int(args["priority"])
    if args.get("category", "").isdigit():
        where.append("t.category_id = :cat")
        params["cat"] = int(args["category"])
    assignee = args.get("assignee", "")
    if is_staff() and assignee:
        if assignee == "me":
            where.append("t.assignee_id = :me")
            params["me"] = g.user["id"]
        elif assignee == "none":
            where.append("t.assignee_id IS NULL")
        elif assignee.isdigit():
            where.append("t.assignee_id = :asg")
            params["asg"] = int(assignee)
    if is_staff():
        team = args.get("team", "")
        if team == "mine":
            where.append("t.team_id IN (SELECT team_id FROM team_members WHERE user_id = :tm_me)")
            params["tm_me"] = g.user["id"]
        elif team == "none":
            where.append("t.team_id IS NULL")
        elif team.isdigit():
            where.append("t.team_id = :team")
            params["team"] = int(team)
        if args.get("tag", "").isdigit():
            where.append("EXISTS (SELECT 1 FROM ticket_tags tt WHERE tt.ticket_id = t.id"
                         " AND tt.tag_id = :tag)")
            params["tag"] = int(args["tag"])
    if args.get("overdue") == "1":
        where.append("t.status IN ('open','in_progress') AND t.due_at < :now")
        params["now"] = now_str()
    return where, params


def query_tickets(args, page=1, per_page=None):
    db = get_db()
    where, params = build_filters(args)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.execute("SELECT COUNT(*) FROM tickets t" + clause, params).fetchone()[0]
    order = SORTS.get(args.get("sort"), SORTS["updated"])
    sql = BASE_SELECT + clause + " ORDER BY " + order + ", t.id DESC"
    if per_page:
        sql += " LIMIT :limit OFFSET :offset"
        params = {**params, "limit": per_page, "offset": (page - 1) * per_page}
    return db.execute(sql, params).fetchall(), total


def get_ticket(ticket_id):
    row = get_db().execute(BASE_SELECT + " WHERE t.id = ?", (ticket_id,)).fetchone()
    if row is None or (not is_staff() and row["requester_id"] != g.user["id"]):
        abort(404)
    return row


def active_categories():
    return get_db().execute(
        "SELECT * FROM categories WHERE active=1 ORDER BY sort, id").fetchall()


def tags_for(ids):
    """{ticket_id: [Tag-Zeilen]} für die Liste (eine Abfrage)."""
    out = defaultdict(list)
    if not ids:
        return out
    marks = ",".join("?" * len(ids))
    for r in get_db().execute(
            "SELECT tt.ticket_id, g.id, g.name, g.color FROM ticket_tags tt"
            " JOIN tags g ON g.id = tt.tag_id WHERE tt.ticket_id IN (%s)"
            " ORDER BY g.name COLLATE NOCASE" % marks, ids):
        out[r["ticket_id"]].append(r)
    return out


def abs_url(path):
    return settings.base_url() + path


def parse_ref(text, prefix):
    """'PD-0012', '#12', '12' oder 'IT-0003 Laptop' -> 12 / 3 (sonst None)."""
    m = re.match(r"\s*(?:%s-?|#)?0*(\d+)" % prefix, text or "", re.I)
    return int(m.group(1)) if m else None


def staff_users():
    return get_db().execute(
        "SELECT id, name FROM users WHERE role IN ('agent','admin') AND active=1 ORDER BY name"
    ).fetchall()


# --------------------------------------------------------------- Anhänge
def save_uploads(files, ticket_id, comment_id):
    """Speichert Dateien; gibt Liste von Fehlern (i18n-Keys) zurück."""
    problems = []
    cfg = current_app.config
    for f in files:
        if not f or not f.filename:
            continue
        stem, ext = os.path.splitext(f.filename)
        ext = ext.lower().lstrip(".")
        if ext not in cfg["ALLOWED_EXTENSIONS"]:
            problems.append(("att.bad_type", f.filename))
            continue
        data = f.read(cfg["MAX_FILE_BYTES"] + 1)
        if len(data) > cfg["MAX_FILE_BYTES"]:
            problems.append(("att.too_big", f.filename))
            continue
        shown = (secure_filename(stem) or "file") + "." + ext
        stored = uuid.uuid4().hex + "." + ext
        with open(os.path.join(cfg["UPLOAD_FOLDER"], stored), "wb") as out:
            out.write(data)
        get_db().execute(
            "INSERT INTO attachments(ticket_id, comment_id, filename, stored_name, size,"
            " uploaded_by, created_at) VALUES (?,?,?,?,?,?,?)",
            (ticket_id, comment_id, shown, stored, len(data), g.user["id"], now_str()))
    get_db().commit()
    return problems


def flash_problems(problems):
    for key, name in problems:
        flash(t(key, name=name), "warn")


# ---------------------------------------------------------------- Liste
@bp.route("")
@login_required
def index():
    services.check_sla()
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    per_page = current_app.config["PER_PAGE"]
    rows, total = query_tickets(request.args, page, per_page)
    pages = max(1, -(-total // per_page))
    if page > pages:
        page = pages
        rows, total = query_tickets(request.args, page, per_page)
    ctx = {}
    if is_staff():
        db = get_db()
        ctx["teams"] = db.execute("SELECT id, name FROM teams WHERE active=1 ORDER BY name").fetchall()
        ctx["tags"] = db.execute("SELECT * FROM tags ORDER BY name COLLATE NOCASE").fetchall()
        ctx["row_tags"] = tags_for([r["id"] for r in rows])
    return render_template(
        "tickets.html", rows=rows, total=total, page=page, pages=pages,
        categories=active_categories(), staff=staff_users() if is_staff() else [],
        args=request.args, **ctx)


@bp.route("/new", methods=("GET", "POST"))
@login_required
def new():
    cats = active_categories()
    form = {"title": "", "description": "", "category_id": "", "priority": "2", "asset_id": ""}
    errors = {}
    my_assets = get_db().execute(
        "SELECT * FROM assets WHERE assigned_to=? AND status != 'retired' ORDER BY name",
        (g.user["id"],)).fetchall()
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in form}
        if not 3 <= len(form["title"]) <= 140:
            errors["title"] = t("val.title")
        if not 10 <= len(form["description"]) <= 8000:
            errors["description"] = t("val.description")
        valid_cats = {str(c["id"]) for c in cats}
        if form["category_id"] not in valid_cats:
            errors["category_id"] = t("val.category")
        if form["priority"] not in {str(p) for p in PRIORITIES}:
            errors["priority"] = t("val.priority")
        if not errors:
            tid = services.create_ticket(
                g.user, form["title"], form["description"],
                int(form["category_id"]), int(form["priority"]),
                asset_id=int(form["asset_id"]) if form["asset_id"].isdigit() else None)
            flash_problems(save_uploads(request.files.getlist("files"), tid, None))
            flash(t("flash.ticket_created", number=services.ticket_no(tid)), "success")
            return redirect(url_for("tickets.detail", ticket_id=tid))
    return render_template("ticket_new.html", form=form, errors=errors, categories=cats,
                           my_assets=my_assets)


# --------------------------------------------------------------- Detail
@bp.route("/<int:ticket_id>")
@login_required
def detail(ticket_id):
    tk = get_ticket(ticket_id)
    db = get_db()
    staff = is_staff()
    comments = db.execute(
        "SELECT c.*, u.name, u.role FROM comments c JOIN users u ON u.id=c.user_id"
        " WHERE c.ticket_id=?" + ("" if staff else " AND c.internal=0") +
        " ORDER BY c.created_at, c.id", (ticket_id,)).fetchall()
    events = db.execute(
        "SELECT e.*, u.name FROM events e LEFT JOIN users u ON u.id=e.user_id"
        " WHERE e.ticket_id=?" + ("" if staff else
        " AND e.kind NOT IN ('sla','tag_add','tag_remove','team','asset_link','asset_unlink')") +
        " ORDER BY e.created_at, e.id", (ticket_id,)).fetchall()
    atts = defaultdict(list)
    for a in db.execute("SELECT * FROM attachments WHERE ticket_id=? ORDER BY id", (ticket_id,)):
        atts[a["comment_id"]].append(a)
    visible = {c["id"] for c in comments}
    timeline = [{"type": "comment", "at": c["created_at"], "o": 1, "c": c,
                 "atts": atts.get(c["id"], [])} for c in comments]
    timeline += [{"type": "event", "at": e["created_at"], "o": 0, "e": e}
                 for e in events if e["kind"] != "created"]
    timeline.sort(key=lambda x: (x["at"], x["o"]))
    me = g.user["id"]
    extra = {}
    if staff:
        extra.update(staff_context(tk))
    return render_template(
        "ticket.html", tk=tk, timeline=timeline, ticket_atts=atts.get(None, []), **extra,
        categories=active_categories(), staff_list=staff_users() if staff else [],
        can_rate=(tk["requester_id"] == me and tk["status"] in ("resolved", "closed")
                  and tk["rating"] is None),
        can_close=(not staff and tk["status"] != "closed"),
        can_reopen=(not staff and tk["status"] in ("resolved", "closed")),
        can_comment=(staff or tk["status"] != "closed"),
        hidden_attachments=visible)


def staff_context(tk):
    db = get_db()
    tid = tk["id"]
    canned = [{"id": c["id"], "title": c["title"], "body": tools.render_placeholders(c["body"], tk, g.user)}
              for c in tools.visible_canned()]
    kb = [{"title": a["title"], "url": abs_url(url_for("kb.detail", aid=a["id"]))}
          for a in db.execute("SELECT id, title FROM articles WHERE published=1 AND lang=?"
                              " ORDER BY views DESC, title LIMIT 100", (g.lang,))]
    candidates = db.execute(
        "SELECT id, title FROM tickets WHERE requester_id=? AND id != ? AND merged_into IS NULL"
        " AND status != 'closed' ORDER BY id DESC LIMIT 50", (tk["requester_id"], tid)).fetchall()
    return {
        "ticket_tags": db.execute(
            "SELECT g.* FROM ticket_tags tt JOIN tags g ON g.id=tt.tag_id WHERE tt.ticket_id=?"
            " ORDER BY g.name COLLATE NOCASE", (tid,)).fetchall(),
        "all_tags": db.execute("SELECT * FROM tags ORDER BY name COLLATE NOCASE").fetchall(),
        "teams": db.execute("SELECT id, name FROM teams WHERE active=1 ORDER BY name").fetchall(),
        "linked_assets": db.execute(
            "SELECT a.* FROM ticket_assets ta JOIN assets a ON a.id=ta.asset_id"
            " WHERE ta.ticket_id=? ORDER BY a.name", (tid,)).fetchall(),
        "asset_options": db.execute(
            "SELECT id, name FROM assets WHERE id NOT IN (SELECT asset_id FROM ticket_assets"
            " WHERE ticket_id=?) ORDER BY name COLLATE NOCASE LIMIT 300", (tid,)).fetchall(),
        "canned": canned, "kb_articles": kb, "merge_candidates": candidates,
    }


@bp.route("/<int:ticket_id>/comment", methods=("POST",))
@login_required
def comment(ticket_id):
    tk = get_ticket(ticket_id)
    staff = is_staff()
    body = request.form.get("body", "").strip()
    back = redirect(url_for("tickets.detail", ticket_id=ticket_id) + "#reply")
    if tk["status"] == "closed" and not staff:
        flash(t("val.closed"), "error")
        return back
    if not 1 <= len(body) <= 8000:
        flash(t("val.comment"), "error")
        return back
    internal = staff and request.form.get("internal") == "1"
    cid = services.add_comment(ticket_id, g.user, body, internal)
    flash_problems(save_uploads(request.files.getlist("files"), ticket_id, cid))
    new_status = request.form.get("status", "")
    if staff and new_status in STATUSES:
        services.change_status(ticket_id, g.user, new_status)
    elif not staff and tk["status"] == "resolved":
        services.change_status(ticket_id, g.user, "open")
    flash(t("flash.note_added") if internal else t("flash.reply_sent"), "success")
    return redirect(url_for("tickets.detail", ticket_id=ticket_id))


@bp.route("/<int:ticket_id>/update", methods=("POST",))
@role_required("agent", "admin")
def update(ticket_id):
    get_ticket(ticket_id)
    f = request.form
    changed = False
    cat = f.get("category_id", "")
    if cat.isdigit() and get_db().execute(
            "SELECT 1 FROM categories WHERE id=?", (int(cat),)).fetchone():
        changed |= services.change_category(ticket_id, g.user, int(cat))
    if f.get("priority", "").isdigit() and int(f["priority"]) in PRIORITIES:
        changed |= services.change_priority(ticket_id, g.user, int(f["priority"]))
    if "assignee_id" in f:
        raw = f["assignee_id"]
        if raw == "":
            changed |= services.assign(ticket_id, g.user, None)
        elif raw.isdigit():
            changed |= services.assign(ticket_id, g.user, int(raw))
    if "team_id" in f:
        raw = f["team_id"]
        if raw == "":
            changed |= services.change_team(ticket_id, g.user, None)
        elif raw.isdigit():
            changed |= services.change_team(ticket_id, g.user, int(raw))
    if f.get("status") in STATUSES:
        changed |= services.change_status(ticket_id, g.user, f["status"])
    flash(t("flash.saved") if changed else t("flash.nochange"), "success" if changed else "warn")
    return redirect(url_for("tickets.detail", ticket_id=ticket_id))


@bp.route("/<int:ticket_id>/status", methods=("POST",))
@login_required
def set_status(ticket_id):
    tk = get_ticket(ticket_id)
    new = request.form.get("status", "")
    ajax = request.headers.get("X-Requested-With") == "fetch"
    allowed = new in STATUSES
    if allowed and not is_staff():
        allowed = (new == "closed" and tk["status"] != "closed") or (
            new == "open" and tk["status"] in ("resolved", "closed"))
    if not allowed:
        if ajax:
            return jsonify(ok=False), 403
        abort(403)
    changed = services.change_status(ticket_id, g.user, new)
    if ajax:
        return jsonify(ok=True, changed=changed, status=new)
    flash(t("flash.status_set", status=t("status." + new)), "success")
    return redirect(url_for("tickets.detail", ticket_id=ticket_id))


@bp.route("/<int:ticket_id>/assign-me", methods=("POST",))
@role_required("agent", "admin")
def assign_me(ticket_id):
    get_ticket(ticket_id)
    services.assign(ticket_id, g.user, g.user["id"])
    flash(t("flash.assigned_me"), "success")
    return redirect(url_for("tickets.detail", ticket_id=ticket_id))


@bp.route("/<int:ticket_id>/rate", methods=("POST",))
@login_required
def rate(ticket_id):
    tk = get_ticket(ticket_id)
    if tk["requester_id"] != g.user["id"]:
        abort(403)
    stars = request.form.get("stars", "")
    ok = stars.isdigit() and services.rate(
        ticket_id, g.user, int(stars), request.form.get("comment", "").strip()[:500])
    flash(t("flash.rated") if ok else t("val.rating"), "success" if ok else "error")
    return redirect(url_for("tickets.detail", ticket_id=ticket_id))


@bp.route("/<int:ticket_id>/tags", methods=("POST",))
@role_required("agent", "admin")
def tags(ticket_id):
    get_ticket(ticket_id)
    if request.form.get("action") == "remove":
        tag = request.form.get("tag_id", "")
        if tag.isdigit():
            services.remove_tag(ticket_id, g.user, int(tag))
    else:
        for name in request.form.get("name", "").split(","):
            services.add_tag(ticket_id, g.user, name)
    return redirect(url_for("tickets.detail", ticket_id=ticket_id))


@bp.route("/<int:ticket_id>/merge", methods=("POST",))
@role_required("agent", "admin")
def merge(ticket_id):
    get_ticket(ticket_id)
    target = parse_ref(request.form.get("target", ""), "pd")
    err = services.merge_error(ticket_id, target) if target else "merge.err_missing"
    if err:
        flash(t(err), "error")
        return redirect(url_for("tickets.detail", ticket_id=ticket_id))
    services.merge_tickets(ticket_id, target, g.user)
    audit.log("ticket_merge", "ticket", ticket_id,
              "%s -> %s" % (services.ticket_no(ticket_id), services.ticket_no(target)))
    flash(t("merge.done", number=services.ticket_no(target)), "success")
    return redirect(url_for("tickets.detail", ticket_id=target))


@bp.route("/<int:ticket_id>/assets", methods=("POST",))
@role_required("agent", "admin")
def assets(ticket_id):
    get_ticket(ticket_id)
    if request.form.get("action") == "unlink":
        aid = request.form.get("asset_id", "")
        if aid.isdigit():
            services.unlink_asset(ticket_id, g.user, int(aid))
    else:
        aid = parse_ref(request.form.get("asset", ""), "it")
        if aid is None or not services.link_asset(ticket_id, g.user, aid):
            flash(t("asset.not_found"), "warn")
    return redirect(url_for("tickets.detail", ticket_id=ticket_id))


@bp.route("/<int:ticket_id>/delete", methods=("POST",))
@role_required("admin")
def delete(ticket_id):
    if services.get_ticket_row(ticket_id) is None:
        abort(404)
    services.delete_tickets([ticket_id], g.user)
    flash(t("ticket.deleted"), "success")
    return redirect(url_for("tickets.index"))


@bp.route("/bulk", methods=("POST",))
@role_required("agent", "admin")
def bulk():
    ids = []
    for x in request.form.getlist("ids"):
        if x.isdigit() and int(x) not in ids:
            ids.append(int(x))
    ids = ids[:200]
    action, value = request.form.get("action", ""), request.form.get("value", "").strip()
    back = safe_next(request.form.get("next"), url_for("tickets.index"))
    if not ids or action not in ("status", "priority", "assign", "team", "tag", "delete"):
        flash(t("bulk.nothing"), "warn")
        return redirect(back)
    if action == "delete":
        if g.user["role"] != "admin":
            abort(403)
        n = services.delete_tickets(ids, g.user)
        flash(t("ticket.deleted_n", n=n), "success" if n else "warn")
        return redirect(url_for("tickets.index"))
    done = 0
    for tid in ids:
        row = services.get_ticket_row(tid)
        if row is None or row["merged_into"]:
            continue
        if action == "status" and value in STATUSES:
            done += services.change_status(tid, g.user, value)
        elif action == "priority" and value.isdigit() and int(value) in PRIORITIES:
            done += services.change_priority(tid, g.user, int(value))
        elif action == "assign":
            if value in ("", "none"):
                done += services.assign(tid, g.user, None)
            elif value == "me":
                done += services.assign(tid, g.user, g.user["id"])
            elif value.isdigit():
                done += services.assign(tid, g.user, int(value))
        elif action == "team":
            if value in ("", "none"):
                done += services.change_team(tid, g.user, None)
            elif value.isdigit():
                done += services.change_team(tid, g.user, int(value))
        elif action == "tag":
            done += services.add_tag(tid, g.user, value)
    audit.log("bulk_" + action, "ticket", None, "%d/%d: %s" % (done, len(ids), value[:60]))
    flash(t("bulk.done", n=done), "success" if done else "warn")
    return redirect(back)


@bp.route("/attachment/<int:att_id>")
@login_required
def attachment(att_id):
    db = get_db()
    att = db.execute("SELECT * FROM attachments WHERE id=?", (att_id,)).fetchone()
    if att is None:
        abort(404)
    get_ticket(att["ticket_id"])  # Berechtigung prüfen
    if att["comment_id"] and not is_staff():
        c = db.execute("SELECT internal FROM comments WHERE id=?", (att["comment_id"],)).fetchone()
        if c and c["internal"]:
            abort(404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], att["stored_name"],
                               as_attachment=True, download_name=att["filename"])


# ----------------------------------------------------------- Export, Board
def _csv_safe(value):
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@bp.route("/export.csv")
@login_required
def export():
    rows, _ = query_tickets(request.args)
    out = io.StringIO()
    out.write("﻿")  # BOM: Excel erkennt UTF-8 (Umlaute)
    w = csv.writer(out, delimiter=";" if g.lang == "de" else ",")
    w.writerow([t(k) for k in ("f.no", "f.title", "f.status", "f.priority", "f.category",
                               "f.requester", "f.assignee", "f.created", "f.updated", "f.due",
                               "f.team", "f.tags")])
    tag_map = tags_for([r["id"] for r in rows]) if is_staff() else {}
    for r in rows:
        w.writerow([_csv_safe(v) for v in (
            services.ticket_no(r["id"]), r["title"], t("status." + r["status"]),
            t("prio.%d" % r["priority"]), cat_name(r) if r["category_id"] else "",
            r["requester_name"], r["assignee_name"] or "", r["created_at"],
            r["updated_at"], r["due_at"] or "", r["team_name"] or "",
            ", ".join(x["name"] for x in tag_map.get(r["id"], [])))])
    return Response(out.getvalue(), mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": "attachment; filename=patchdesk-tickets.csv"})


@bp.route("/board")
@role_required("agent", "admin")
def board():
    services.check_sla()
    rows = get_db().execute(
        BASE_SELECT + " WHERE t.status != 'closed' ORDER BY t.priority DESC, t.created_at"
    ).fetchall()
    columns = {s: [] for s in ("open", "in_progress", "waiting", "resolved")}
    for r in rows:
        columns[r["status"]].append(r)
    return render_template("board.html", columns=columns)
