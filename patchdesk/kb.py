"""Wissensdatenbank: Artikel mit Lösungen. Benutzer sehen veröffentlichte Artikel,
Agents/Admins pflegen sie. Vorschläge erscheinen beim Anlegen eines Tickets."""
import re

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from . import audit
from .db import get_db
from .i18n import LANGS, t
from .security import login_required, role_required
from .services import STAFF
from .timeutil import now_str

bp = Blueprint("kb", __name__, url_prefix="/kb")
PER_PAGE = 12


def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def plain(text, n=160):
    s = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    s = re.sub(r"[#*`>\[\]()]|https?://\S+", " ", s)
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " …"


def _categories():
    return get_db().execute("SELECT * FROM categories WHERE active=1 ORDER BY sort, id").fetchall()


@bp.route("")
@login_required
def index():
    db, staff = get_db(), g.user["role"] in STAFF
    q = request.args.get("q", "").strip()
    lang = request.args.get("lang", g.lang)
    cat = request.args.get("category", "")
    where, params = [], {}
    if not staff:
        where.append("a.published = 1")
    elif request.args.get("drafts") == "1":
        where.append("a.published = 0")
    if lang in LANGS:
        where.append("a.lang = :lang")
        params["lang"] = lang
    if q:
        where.append("(a.title LIKE :q ESCAPE '\\' OR a.body LIKE :q ESCAPE '\\')")
        params["q"] = _like(q)
    if cat.isdigit():
        where.append("a.category_id = :cat")
        params["cat"] = int(cat)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = db.execute("SELECT COUNT(*) FROM articles a" + clause, params).fetchone()[0]
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    pages = max(1, -(-total // PER_PAGE))
    page = min(page, pages)
    rows = db.execute(
        "SELECT a.*, c.name_de, c.name_en FROM articles a"
        " LEFT JOIN categories c ON c.id = a.category_id" + clause +
        " ORDER BY a.published DESC, a.views DESC, a.updated_at DESC LIMIT :l OFFSET :o",
        {**params, "l": PER_PAGE, "o": (page - 1) * PER_PAGE}).fetchall()
    return render_template("kb.html", rows=rows, total=total, page=page, pages=pages,
                           categories=_categories(), args=request.args, q=q,
                           lang_filter=lang if lang in LANGS else "all", staff=staff)


@bp.route("/suggest")
@login_required
def suggest():
    q = request.args.get("q", "").strip()
    if len(q) < 3:
        return jsonify([])
    words = [w for w in re.findall(r"\w{3,}", q.lower())][:5]
    if not words:
        return jsonify([])
    where, params = ["a.published = 1"], {}
    ors = []
    for i, w in enumerate(words):
        params["w%d" % i] = _like(w)
        ors.append("a.title LIKE :w%d ESCAPE '\\' OR a.body LIKE :w%d ESCAPE '\\'" % (i, i))
    where.append("(" + " OR ".join(ors) + ")")
    rows = get_db().execute(
        "SELECT a.* FROM articles a WHERE " + " AND ".join(where) +
        " ORDER BY (a.lang = :lang) DESC, a.views DESC LIMIT 5", {**params, "lang": g.lang}
    ).fetchall()
    return jsonify([{"id": r["id"], "title": r["title"], "excerpt": plain(r["body"], 110),
                     "url": url_for("kb.detail", aid=r["id"])} for r in rows])


@bp.route("/<int:aid>")
@login_required
def detail(aid):
    db, staff = get_db(), g.user["role"] in STAFF
    art = db.execute(
        "SELECT a.*, c.name_de, c.name_en, u.name AS author FROM articles a"
        " LEFT JOIN categories c ON c.id = a.category_id"
        " LEFT JOIN users u ON u.id = a.author_id WHERE a.id=?", (aid,)).fetchone()
    if art is None or (not art["published"] and not staff):
        abort(404)
    if not staff:
        db.execute("UPDATE articles SET views = views + 1 WHERE id=?", (aid,))
        db.commit()
    related = db.execute(
        "SELECT id, title FROM articles WHERE published=1 AND id != ? AND (category_id = ?"
        " OR lang = ?) ORDER BY (category_id = ?) DESC, views DESC LIMIT 4",
        (aid, art["category_id"], art["lang"], art["category_id"])).fetchall()
    can_edit = staff
    can_delete = g.user["role"] == "admin" or art["author_id"] == g.user["id"]
    return render_template("kb_article.html", a=art, related=related, can_edit=can_edit,
                           can_delete=can_delete and staff)


def _read_form():
    f = request.form
    form = {"title": f.get("title", "").strip(), "body": f.get("body", "").strip(),
            "lang": f.get("lang", g.lang), "category_id": f.get("category_id", ""),
            "published": "1" if f.get("published") == "1" else ""}
    errors = {}
    if not 3 <= len(form["title"]) <= 140:
        errors["title"] = t("val.title")
    if not 10 <= len(form["body"]) <= 20000:
        errors["body"] = t("kb.val_body")
    if form["lang"] not in LANGS:
        errors["lang"] = t("val.role")
    cat = None
    if form["category_id"]:
        if form["category_id"].isdigit() and get_db().execute(
                "SELECT 1 FROM categories WHERE id=?", (int(form["category_id"]),)).fetchone():
            cat = int(form["category_id"])
        else:
            errors["category_id"] = t("val.category")
    return form, errors, cat


@bp.route("/new", methods=("GET", "POST"))
@role_required("agent", "admin")
def new():
    form, errors = {"title": "", "body": "", "lang": g.lang, "category_id": "", "published": "1"}, {}
    if request.method == "POST":
        form, errors, cat = _read_form()
        if not errors:
            now, db = now_str(), get_db()
            cur = db.execute(
                "INSERT INTO articles(title, body, lang, category_id, published, author_id,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (form["title"], form["body"], form["lang"], cat, 1 if form["published"] else 0,
                 g.user["id"], now, now))
            db.commit()
            audit.log("kb_create", "article", cur.lastrowid, form["title"])
            flash(t("flash.saved"), "success")
            return redirect(url_for("kb.detail", aid=cur.lastrowid))
    return render_template("kb_form.html", form=form, errors=errors, categories=_categories(),
                           article=None)


@bp.route("/<int:aid>/edit", methods=("GET", "POST"))
@role_required("agent", "admin")
def edit(aid):
    db = get_db()
    art = db.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone()
    if art is None:
        abort(404)
    form = {"title": art["title"], "body": art["body"], "lang": art["lang"],
            "category_id": str(art["category_id"] or ""), "published": "1" if art["published"] else ""}
    errors = {}
    if request.method == "POST":
        form, errors, cat = _read_form()
        if not errors:
            db.execute(
                "UPDATE articles SET title=?, body=?, lang=?, category_id=?, published=?,"
                " updated_at=? WHERE id=?",
                (form["title"], form["body"], form["lang"], cat, 1 if form["published"] else 0,
                 now_str(), aid))
            db.commit()
            audit.log("kb_update", "article", aid, form["title"])
            flash(t("flash.saved"), "success")
            return redirect(url_for("kb.detail", aid=aid))
    return render_template("kb_form.html", form=form, errors=errors, categories=_categories(),
                           article=art)


@bp.route("/<int:aid>/delete", methods=("POST",))
@role_required("agent", "admin")
def delete(aid):
    db = get_db()
    art = db.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone()
    if art is None:
        abort(404)
    if g.user["role"] != "admin" and art["author_id"] != g.user["id"]:
        abort(403)
    db.execute("DELETE FROM articles WHERE id=?", (aid,))
    db.commit()
    audit.log("kb_delete", "article", aid, art["title"])
    flash(t("kb.deleted"), "success")
    return redirect(url_for("kb.index"))
