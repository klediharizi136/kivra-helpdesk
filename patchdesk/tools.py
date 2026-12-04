"""Werkzeuge für Agents: Textbausteine (Standardantworten) und Etiketten."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from . import audit
from .db import get_db
from .i18n import t
from .security import role_required
from .timeutil import now_str

bp = Blueprint("tools", __name__, url_prefix="/tools")


def render_placeholders(body, ticket, actor):
    """Ersetzt {name}, {ticket}, {title}, {agent} (einfaches Ersetzen, kein Format-String)."""
    first = (ticket["requester_name"] or "").split(" ")[0]
    return (body.replace("{name}", first).replace("{ticket}", "PD-%04d" % ticket["id"])
            .replace("{title}", ticket["title"]).replace("{agent}", actor["name"]))


def visible_canned():
    return get_db().execute(
        "SELECT c.*, u.name AS owner_name FROM canned_responses c"
        " LEFT JOIN users u ON u.id = c.owner_id"
        " WHERE c.shared = 1 OR c.owner_id = ? ORDER BY c.title COLLATE NOCASE",
        (g.user["id"],)).fetchall()


@bp.route("/canned")
@role_required("agent", "admin")
def canned():
    return render_template("canned.html", rows=visible_canned(), errors={}, form={})


@bp.route("/canned", methods=("POST",))
@role_required("agent", "admin")
def canned_save():
    db = get_db()
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    shared = 1 if request.form.get("shared") == "1" else 0
    cid = request.form.get("id", "")
    errors = {}
    if not 2 <= len(title) <= 80:
        errors["title"] = t("canned.val_title")
    if not 2 <= len(body) <= 4000:
        errors["body"] = t("canned.val_body")
    existing = None
    if cid.isdigit():
        existing = db.execute("SELECT * FROM canned_responses WHERE id=?", (int(cid),)).fetchone()
        if existing is None:
            abort(404)
        if g.user["role"] != "admin" and existing["owner_id"] != g.user["id"]:
            abort(403)
    if errors:
        return render_template("canned.html", rows=visible_canned(), errors=errors,
                               form={"title": title, "body": body, "shared": shared}), 400
    if existing:
        db.execute("UPDATE canned_responses SET title=?, body=?, shared=? WHERE id=?",
                   (title, body, shared, existing["id"]))
        audit.log("canned_update", "canned", existing["id"], title)
    else:
        cur = db.execute(
            "INSERT INTO canned_responses(title, body, shared, owner_id, created_at)"
            " VALUES (?,?,?,?,?)", (title, body, shared, g.user["id"], now_str()))
        audit.log("canned_create", "canned", cur.lastrowid, title)
    db.commit()
    flash(t("flash.saved"), "success")
    return redirect(url_for("tools.canned"))


@bp.route("/canned/<int:cid>/delete", methods=("POST",))
@role_required("agent", "admin")
def canned_delete(cid):
    db = get_db()
    row = db.execute("SELECT * FROM canned_responses WHERE id=?", (cid,)).fetchone()
    if row is None:
        abort(404)
    if g.user["role"] != "admin" and row["owner_id"] != g.user["id"]:
        abort(403)
    db.execute("DELETE FROM canned_responses WHERE id=?", (cid,))
    db.commit()
    audit.log("canned_delete", "canned", cid, row["title"])
    flash(t("canned.deleted"), "success")
    return redirect(url_for("tools.canned"))


@bp.route("/tags")
@role_required("agent", "admin")
def tags():
    rows = get_db().execute(
        "SELECT g.*, (SELECT COUNT(*) FROM ticket_tags tt WHERE tt.tag_id = g.id) AS n"
        " FROM tags g ORDER BY g.name COLLATE NOCASE").fetchall()
    return render_template("tags.html", rows=rows)


@bp.route("/tags/<int:tid>", methods=("POST",))
@role_required("admin")
def tag_save(tid):
    db = get_db()
    row = db.execute("SELECT * FROM tags WHERE id=?", (tid,)).fetchone()
    if row is None:
        abort(404)
    if request.form.get("action") == "delete":
        db.execute("DELETE FROM tags WHERE id=?", (tid,))
        db.commit()
        audit.log("tag_delete", "tag", tid, row["name"])
        flash(t("tags.deleted"), "success")
        return redirect(url_for("tools.tags"))
    name = " ".join(request.form.get("name", "").split())[:30]
    color = request.form.get("color", "")
    color = int(color) if color.isdigit() and 1 <= int(color) <= 6 else row["color"]
    if not name:
        flash(t("tags.val_name"), "error")
    elif db.execute("SELECT 1 FROM tags WHERE name=? AND id != ?", (name, tid)).fetchone():
        flash(t("tags.val_taken"), "error")
    else:
        db.execute("UPDATE tags SET name=?, color=? WHERE id=?", (name, color, tid))
        db.commit()
        audit.log("tag_update", "tag", tid, name)
        flash(t("flash.saved"), "success")
    return redirect(url_for("tools.tags"))
