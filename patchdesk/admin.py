import csv
import io
import re
import sqlite3
from datetime import date, timedelta

from flask import (Blueprint, Response, abort, current_app, flash, g, redirect, render_template,
                   request, url_for)

from . import audit, mailer, services, settings, telegram
from .auth import EMAIL_RE, hash_password
from .db import get_db
from .i18n import t, tl
from .security import role_required
from .timeutil import now_str

bp = Blueprint("admin", __name__, url_prefix="/admin")
ROLES = ("user", "agent", "admin")


@bp.route("/users")
@role_required("admin")
def users():
    rows = get_db().execute(
        "SELECT u.*, (SELECT COUNT(*) FROM tickets WHERE requester_id=u.id) AS n_req,"
        " (SELECT COUNT(*) FROM tickets WHERE assignee_id=u.id AND status IN"
        " ('open','in_progress','waiting')) AS n_open FROM users u"
        " WHERE u.email NOT LIKE '%@deleted.invalid' ORDER BY u.role, u.name"
    ).fetchall()
    return render_template("admin_users.html", rows=rows, roles=ROLES, errors={}, form={})


@bp.route("/users/new", methods=("POST",))
@role_required("admin")
def user_create():
    db = get_db()
    form = {k: request.form.get(k, "").strip() for k in ("name", "email", "role")}
    pw = request.form.get("password", "")
    errors = {}
    if not 1 <= len(form["name"]) <= 80:
        errors["name"] = t("val.name")
    if not EMAIL_RE.match(form["email"]):
        errors["email"] = t("val.email")
    elif db.execute("SELECT 1 FROM users WHERE email=?", (form["email"].lower(),)).fetchone():
        errors["email"] = t("val.email_taken")
    if len(pw) < 8:
        errors["password"] = t("val.password_short")
    if form["role"] not in ROLES:
        errors["role"] = t("val.role")
    if errors:
        rows = db.execute("SELECT u.*, 0 AS n_req, 0 AS n_open FROM users u ORDER BY u.role, u.name").fetchall()
        return render_template("admin_users.html", rows=rows, roles=ROLES, errors=errors, form=form), 400
    db.execute("INSERT INTO users(email, name, password_hash, role, lang, created_at)"
               " VALUES (?,?,?,?,?,?)",
               (form["email"].lower(), form["name"], hash_password(pw), form["role"], g.lang, now_str()))
    db.commit()
    audit.log("user_create", "user", db.execute("SELECT id FROM users WHERE email=?",
              (form["email"].lower(),)).fetchone()["id"], "%s (%s)" % (form["email"], form["role"]))
    flash(t("flash.user_created"), "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>", methods=("POST",))
@role_required("admin")
def user_update(uid):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if user is None:
        return redirect(url_for("admin.users"))
    role = request.form.get("role", user["role"])
    active = 1 if request.form.get("active") == "1" else 0
    if uid == g.user["id"]:  # Selbstaussperrung verhindern
        role, active = "admin", 1
    if role not in ROLES:
        role = user["role"]
    db.execute("UPDATE users SET role=?, active=? WHERE id=?", (role, active, uid))
    if role != user["role"]:
        audit.log("user_role", "user", uid, "%s: %s -> %s" % (user["email"], user["role"], role))
    if active != user["active"]:
        audit.log("user_active", "user", uid, "%s: %s" % (user["email"], "on" if active else "off"))
    new_pw = request.form.get("password", "")
    if new_pw:
        if len(new_pw) < 8:
            flash(t("val.password_short"), "error")
            return redirect(url_for("admin.users"))
        db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new_pw), uid))
        audit.log("password_reset", "user", uid, user["email"])
    db.commit()
    flash(t("flash.saved"), "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/approve", methods=("POST",))
@role_required("admin")
def user_approve(uid):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if user is None:
        abort(404)
    if not user["approved"]:
        db.execute("UPDATE users SET approved=1 WHERE id=?", (uid,))
        audit.log("user_approve", "user", uid, user["email"])
        mailer.queue(user["email"], tl(user["lang"], "mail.approved.subject"),
                     tl(user["lang"], "mail.approved.body", name=user["name"],
                        link=settings.base_url() + url_for("auth.login")))
        db.commit()
    flash(t("users.approved"), "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/reject", methods=("POST",))
@role_required("admin")
def user_reject(uid):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if user is None:
        abort(404)
    if user["approved"]:  # nur offene Anträge können abgelehnt (gelöscht) werden
        abort(400)
    audit.log("user_reject", "user", uid, user["email"])
    mailer.queue(user["email"], tl(user["lang"], "mail.rejected.subject"),
                 tl(user["lang"], "mail.rejected.body", name=user["name"]))
    db.execute("DELETE FROM users WHERE id=?", (uid,))
    db.commit()
    flash(t("users.rejected"), "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/anonymize", methods=("POST",))
@role_required("admin")
def user_anonymize(uid):
    from . import gdpr
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if user is None:
        abort(404)
    if uid == g.user["id"] or not gdpr.can_remove(user):
        flash(t("delete.last_admin"), "error")
        return redirect(url_for("admin.users"))
    audit.log("user_anonymize", "user", uid, "")
    gdpr.anonymize_user(uid)
    try:  # ohne verbleibende Verknüpfungen (Tickets, Protokoll …) ganz entfernen
        db.execute("DELETE FROM users WHERE id=?", (uid,))
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()  # bleibt anonymisiert (Tickets behalten ihren Bezug), wird aber nicht mehr angezeigt
    flash(t("delete.admin_done"), "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/verify", methods=("POST",))
@role_required("admin")
def user_verify(uid):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if user is None:
        abort(404)
    db.execute("UPDATE users SET email_verified=1 WHERE id=?", (uid,))
    db.commit()
    audit.log("user_verify", "user", uid, user["email"])
    flash(t("users.verified"), "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/reset-2fa", methods=("POST",))
@role_required("admin")
def user_reset_2fa(uid):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if user is None:
        abort(404)
    db.execute("UPDATE users SET totp_enabled=0, totp_secret=NULL, recovery_codes=NULL,"
               " totp_last=0 WHERE id=?", (uid,))
    db.commit()
    audit.log("2fa_reset", "user", uid, user["email"])
    flash(t("twofa.reset_done"), "success")
    return redirect(url_for("admin.users"))


@bp.route("/categories")
@role_required("admin")
def categories():
    db = get_db()
    rows = db.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM tickets WHERE category_id=c.id) AS n"
        " FROM categories c ORDER BY c.sort, c.id").fetchall()
    teams = db.execute("SELECT id, name FROM teams WHERE active=1 ORDER BY name").fetchall()
    return render_template("admin_categories.html", rows=rows, teams=teams)


@bp.route("/categories", methods=("POST",))
@role_required("admin")
def category_save():
    db = get_db()
    name_de = request.form.get("name_de", "").strip()
    name_en = request.form.get("name_en", "").strip()
    if not (1 <= len(name_de) <= 60 and 1 <= len(name_en) <= 60):
        flash(t("val.category_name"), "error")
        return redirect(url_for("admin.categories"))
    cid = request.form.get("id", "")
    team = request.form.get("team_id", "")
    team_id = int(team) if team.isdigit() and db.execute(
        "SELECT 1 FROM teams WHERE id=?", (int(team),)).fetchone() else None
    if cid.isdigit():
        db.execute("UPDATE categories SET name_de=?, name_en=?, active=?, team_id=? WHERE id=?",
                   (name_de, name_en, 1 if request.form.get("active") == "1" else 0, team_id,
                    int(cid)))
        audit.log("category_update", "category", int(cid), name_de)
    else:
        nxt = db.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM categories").fetchone()[0]
        cur = db.execute("INSERT INTO categories(name_de, name_en, sort, team_id) VALUES (?,?,?,?)",
                         (name_de, name_en, nxt, team_id))
        audit.log("category_create", "category", cur.lastrowid, name_de)
    db.commit()
    flash(t("flash.saved"), "success")
    return redirect(url_for("admin.categories"))


@bp.route("/outbox")
@role_required("admin")
def outbox():
    rows = get_db().execute("SELECT * FROM outbox ORDER BY id DESC LIMIT 100").fetchall()
    return render_template("admin_outbox.html", rows=rows)


# ------------------------------------------------------------------- Teams
_CHAT_RE = re.compile(r"^-?\d{5,20}$")


def _staff_users():
    return get_db().execute(
        "SELECT id, name, role FROM users WHERE role IN ('agent','admin') AND active=1"
        " ORDER BY name").fetchall()


def _teams_page(errors=None, status=200):
    db = get_db()
    teams = db.execute("SELECT * FROM teams ORDER BY name COLLATE NOCASE").fetchall()
    members = {}
    for r in db.execute("SELECT team_id, user_id FROM team_members"):
        members.setdefault(r["team_id"], set()).add(r["user_id"])
    counts = {r["team_id"]: r["n"] for r in db.execute(
        "SELECT team_id, COUNT(*) n FROM tickets WHERE team_id IS NOT NULL"
        " AND status IN ('open','in_progress','waiting') GROUP BY team_id")}
    return render_template("admin_teams.html", teams=teams, members=members, counts=counts,
                           staff=_staff_users(), errors=errors or {},
                           tg_enabled=telegram.enabled()), status


@bp.route("/teams")
@role_required("admin")
def teams():
    return _teams_page()


@bp.route("/teams", methods=("POST",))
@role_required("admin")
def team_save():
    db = get_db()
    tid = request.form.get("id", "")
    name = " ".join(request.form.get("name", "").split())
    desc = request.form.get("description", "").strip()[:200]
    chat = request.form.get("telegram_chat_id", "").strip()
    errors = {}
    if not 2 <= len(name) <= 60:
        errors["name"] = t("team.val_name")
    elif db.execute("SELECT 1 FROM teams WHERE name=? AND id != ?",
                    (name, int(tid) if tid.isdigit() else -1)).fetchone():
        errors["name"] = t("team.val_taken")
    if chat and not _CHAT_RE.match(chat):
        errors["chat"] = t("tg.val_chat")
    if errors:
        return _teams_page({"id": tid, **errors}, 400)
    active = 1 if request.form.get("active", "1") == "1" else 0
    if tid.isdigit():
        team_id = int(tid)
        db.execute("UPDATE teams SET name=?, description=?, telegram_chat_id=?, active=? WHERE id=?",
                   (name, desc, chat or None, active, team_id))
        audit.log("team_update", "team", team_id, name)
    else:
        cur = db.execute("INSERT INTO teams(name, description, telegram_chat_id) VALUES (?,?,?)",
                         (name, desc, chat or None))
        team_id = cur.lastrowid
        audit.log("team_create", "team", team_id, name)
    if tid.isdigit() or request.form.getlist("members"):
        valid = {r["id"] for r in _staff_users()}
        wanted = {int(x) for x in request.form.getlist("members") if x.isdigit()} & valid
        db.execute("DELETE FROM team_members WHERE team_id=?", (team_id,))
        db.executemany("INSERT INTO team_members(team_id, user_id) VALUES (?,?)",
                       [(team_id, u) for u in wanted])
    db.commit()
    flash(t("flash.saved"), "success")
    return redirect(url_for("admin.teams"))


# ------------------------------------------------------------ Einstellungen
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_TZ_RE = re.compile(r"^[A-Za-z_]+(/[A-Za-z0-9_+-]+){0,2}$")


def _tz_valid(name):
    if not _TZ_RE.match(name):
        return False
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(name)
    except ImportError:
        return True
    except Exception:
        try:  # keine tzdata installiert (Windows): Name nicht prüfbar
            import tzdata  # noqa: F401
        except ImportError:
            return True
        return False
    return True


@bp.route("/settings", methods=("GET", "POST"))
@role_required("admin")
def settings_page():
    cur = {"bh_enabled": settings.get("bh_enabled"), "bh_start": settings.get("bh_start"),
           "bh_end": settings.get("bh_end"), "bh_days": settings.get("bh_days"),
           "tz": settings.get("tz"), "holidays": settings.get("holidays")}
    sla = {p: settings.sla_hours(p) for p in services.PRIORITIES}
    errors = {}
    if request.method == "POST":
        f = request.form
        new_sla = {}
        for p in services.PRIORITIES:
            try:
                v = float(f.get("sla_%d" % p, "").replace(",", "."))
                if not 0.5 <= v <= 2000:
                    raise ValueError
                new_sla[p] = v
            except ValueError:
                errors["sla_%d" % p] = t("settings.val_sla")
        days = sorted({int(x) for x in f.getlist("bh_days") if x.isdigit() and 1 <= int(x) <= 7})
        start, end = f.get("bh_start", "").strip(), f.get("bh_end", "").strip()
        enabled = "1" if f.get("bh_enabled") == "1" else "0"
        if not (_TIME_RE.match(start) and _TIME_RE.match(end)) or end <= start:
            errors["bh_time"] = t("settings.val_time")
        if enabled == "1" and not days:
            errors["bh_days"] = t("settings.val_days")
        tz = f.get("tz", "").strip()
        if not _tz_valid(tz):
            errors["tz"] = t("settings.val_tz")
        hol, bad = [], False
        for line in f.get("holidays", "").replace(",", "\n").splitlines():
            line = line.strip()
            if line:
                try:
                    hol.append(str(date.fromisoformat(line)))
                except ValueError:
                    bad = True
        if bad:
            errors["holidays"] = t("settings.val_holidays")
        cur = {"bh_enabled": enabled, "bh_start": start, "bh_end": end,
               "bh_days": ",".join(map(str, days)), "tz": tz,
               "holidays": "\n".join(sorted(set(hol)))}
        sla = {p: f.get("sla_%d" % p, "") for p in services.PRIORITIES}
        if not errors:
            values = dict(cur)
            values["require_2fa_staff"] = "1" if f.get("require_2fa_staff") == "1" else "0"
            values["allow_registration"] = "1" if f.get("allow_registration") == "1" else "0"
            values.update({"sla_%d" % p: v for p, v in new_sla.items()})
            settings.set_many(values)
            changed = services.recompute_due_all() if f.get("recompute") == "1" else 0
            audit.log("settings_update", "settings", None,
                      "SLA %s; hours=%s %s-%s days=%s" % (
                          "/".join("%g" % new_sla[p] for p in services.PRIORITIES), enabled,
                          start, end, ",".join(map(str, days))))
            flash(t("settings.saved_recomputed", n=changed) if changed else t("flash.saved"),
                  "success")
            return redirect(url_for("admin.settings_page"))
    cur["require_2fa_staff"] = settings.get("require_2fa_staff")
    cur["allow_registration"] = "1" if settings.registration_allowed() else "0"
    return render_template("admin_settings.html", cur=cur, sla=sla, errors=errors,
                           days=set(x for x in cur["bh_days"].split(",") if x),
                           tg_enabled=telegram.enabled())


# ------------------------------------------------------------ Backup
@bp.route("/backup", methods=("POST",))
@role_required("admin")
def backup():
    """Konsistente Kopie der Datenbank (SQLite-Backup-API) plus Uploads als ZIP."""
    import os
    import sqlite3
    import tempfile
    import zipfile
    cfg = current_app.config
    stamp = now_str().replace(" ", "_").replace(":", "-")
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "patchdesk.sqlite")
        src = sqlite3.connect(cfg["DATABASE"])
        dst = sqlite3.connect(copy)
        with dst:
            src.backup(dst)
        dst.close()
        src.close()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "instance/patchdesk.sqlite")
            up = cfg.get("UPLOAD_FOLDER")
            if up and os.path.isdir(up):
                for d, _dirs, files in os.walk(up):
                    for name in files:
                        full = os.path.join(d, name)
                        z.write(full, os.path.join("instance/uploads", os.path.relpath(full, up)))
    audit.log("backup", "settings", None, "%d KB" % (len(buf.getvalue()) // 1024))
    return Response(buf.getvalue(), mimetype="application/zip", headers={
        "Content-Disposition": "attachment; filename=patchdesk-backup-%s.zip" % stamp})


# ------------------------------------------------------------ Audit-Protokoll
AUDIT_PER_PAGE = 50


def _audit_query(args):
    where, params = [], {}
    q = args.get("q", "").strip()
    if q:
        params["q"] = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(user_name LIKE :q ESCAPE '\\' OR details LIKE :q ESCAPE '\\'"
                     " OR ip LIKE :q ESCAPE '\\')")
    if args.get("action"):
        where.append("action = :action")
        params["action"] = args["action"]
    for key, op in (("from", ">="), ("to", "<")):
        v = args.get(key, "")
        try:
            d = date.fromisoformat(v)
        except ValueError:
            continue
        if key == "to":
            d = d + timedelta(days=1)
        where.append("created_at %s :%s" % (op, key))
        params[key] = "%s 00:00:00" % d
    return (" WHERE " + " AND ".join(where)) if where else "", params


@bp.route("/audit")
@role_required("admin")
def audit_page():
    db = get_db()
    clause, params = _audit_query(request.args)
    total = db.execute("SELECT COUNT(*) FROM audit_log" + clause, params).fetchone()[0]
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    pages = max(1, -(-total // AUDIT_PER_PAGE))
    page = min(page, pages)
    rows = db.execute(
        "SELECT * FROM audit_log" + clause + " ORDER BY id DESC LIMIT :l OFFSET :o",
        {**params, "l": AUDIT_PER_PAGE, "o": (page - 1) * AUDIT_PER_PAGE}).fetchall()
    actions = [r[0] for r in db.execute("SELECT DISTINCT action FROM audit_log ORDER BY action")]
    return render_template("admin_audit.html", rows=rows, total=total, page=page, pages=pages,
                           actions=actions, args=request.args)


@bp.route("/audit.csv")
@role_required("admin")
def audit_csv():
    clause, params = _audit_query(request.args)
    rows = get_db().execute("SELECT * FROM audit_log" + clause + " ORDER BY id DESC LIMIT 20000",
                            params).fetchall()
    out = io.StringIO()
    out.write("\ufeff")
    w = csv.writer(out, delimiter=";" if g.lang == "de" else ",")
    w.writerow(["ID", t("audit.time"), t("audit.user"), t("audit.action"), t("audit.entity"),
                t("audit.details"), "IP"])

    def safe(v):
        s = "" if v is None else str(v)
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

    for r in rows:
        w.writerow([safe(x) for x in (r["id"], r["created_at"], r["user_name"], r["action"],
                                      "%s %s" % (r["entity"], r["entity_id"] or "") if r["entity"] else "",
                                      r["details"], r["ip"])])
    return Response(out.getvalue(), mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": "attachment; filename=patchdesk-audit.csv"})
