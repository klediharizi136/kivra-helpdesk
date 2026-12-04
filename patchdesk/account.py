import re

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash

from . import audit, gdpr, telegram, totp
from . import brand as brand_mod
from .auth import PHONE_RE, hash_password, weak_password
from .db import get_db
from .i18n import LANGS, t
from .security import login_required

bp = Blueprint("account", __name__)


@bp.route("/profile", methods=("GET", "POST"))
@login_required
def profile():
    db = get_db()
    errors = {}
    if request.method == "POST":
        action = request.form.get("action")
        if action == "profile":
            name = request.form.get("name", "").strip()
            lang = request.form.get("lang")
            if not 1 <= len(name) <= 80:
                errors["name"] = t("val.name")
            elif not _chat_ok(request.form.get("telegram_chat_id", "")):
                errors["telegram_chat_id"] = t("tg.val_chat")
            elif request.form.get("phone", "").strip() and not PHONE_RE.match(
                    " ".join(request.form.get("phone", "").split())):
                errors["phone"] = t("val.phone")
            elif lang in LANGS:
                db.execute("UPDATE users SET name=?, lang=?, email_notify=?, telegram_chat_id=?,"
                           " telegram_notify=?, phone=? WHERE id=?",
                           (name, lang, 1 if request.form.get("email_notify") else 0,
                            request.form.get("telegram_chat_id", "").strip() or None,
                            1 if request.form.get("telegram_notify") else 0,
                            " ".join(request.form.get("phone", "").split()) or None, g.user["id"]))
                db.commit()
                audit.log("profile_update", "user", g.user["id"])
                from flask import session
                session["lang"] = lang
                flash(t("flash.saved"), "success")
                return redirect(url_for("account.profile"))
        elif action == "password":
            current = request.form.get("current", "")
            new, new2 = request.form.get("new", ""), request.form.get("new2", "")
            if not check_password_hash(g.user["password_hash"], current):
                errors["current"] = t("val.password_wrong")
            elif len(new) < 8:
                errors["new"] = t("val.password_short")
            elif weak_password(new, g.user["email"], g.user["name"]):
                errors["new"] = t("val.password_weak")
            elif new != new2:
                errors["new2"] = t("val.password_match")
            else:
                db.execute("UPDATE users SET password_hash=? WHERE id=?",
                           (hash_password(new), g.user["id"]))
                db.commit()
                audit.log("password_change", "user", g.user["id"])
                flash(t("flash.password_changed"), "success")
                return redirect(url_for("account.profile"))
    devices = db.execute(
        "SELECT * FROM assets WHERE assigned_to=? AND status != 'retired' ORDER BY name",
        (g.user["id"],)).fetchall()
    return render_template("profile.html", errors=errors, devices=devices,
                           tg_enabled=telegram.enabled())


_CHAT_RE = re.compile(r"^-?\d{5,20}$")


def _chat_ok(value):
    value = value.strip()
    return value == "" or bool(_CHAT_RE.match(value))


@bp.route("/profile/export")
@login_required
def export_data():
    audit.log("data_export", "user", g.user["id"])
    return Response(gdpr.export_json(g.user["id"]), mimetype="application/json", headers={
        "Content-Disposition": "attachment; filename=patchdesk-meine-daten.json"})


@bp.route("/profile/delete", methods=("POST",))
@login_required
def delete_account():
    user = g.user
    if not check_password_hash(user["password_hash"], request.form.get("password", "")):
        flash(t("val.password_wrong"), "error")
        return redirect(url_for("account.profile"))
    if request.form.get("confirm") != "1":
        flash(t("delete.need_confirm"), "error")
        return redirect(url_for("account.profile"))
    if not gdpr.can_remove(user):
        flash(t("delete.last_admin"), "error")
        return redirect(url_for("account.profile"))
    uid = user["id"]
    audit.log("account_delete", "user", uid, "self")
    gdpr.anonymize_user(uid)
    from flask import session
    lang = session.get("lang")
    session.clear()
    if lang:
        session["lang"] = lang
    flash(t("delete.done"), "success")
    return redirect(url_for("auth.login"))


@bp.route("/profile/telegram-test", methods=("POST",))
@login_required
def telegram_test():
    chat = g.user["telegram_chat_id"]
    if not chat:
        flash(t("tg.no_chat"), "warn")
    else:
        ok, err = telegram.send_sync(chat, "Patchdesk \u2713 " + t("tg.test_text"))
        flash(t("tg.test_ok") if ok else t("tg.test_fail", err=err), "success" if ok else "error")
    return redirect(url_for("account.profile"))


# ------------------------------------------------------- Zwei-Faktor (TOTP)
def _codes_page(user_id):
    shown, stored = totp.new_recovery_codes()
    db = get_db()
    db.execute("UPDATE users SET recovery_codes=? WHERE id=?", (stored, user_id))
    db.commit()
    return render_template("twofa_codes.html", codes=shown)


@bp.route("/profile/2fa", methods=("GET", "POST"))
@login_required
def twofa():
    db, user = get_db(), g.user
    if user["totp_enabled"]:
        return redirect(url_for("account.profile"))
    secret = user["totp_secret"]
    error = None
    if request.method == "POST":
        if request.form.get("action") == "restart":
            secret = None
        else:
            counter = totp.verify(secret, request.form.get("code", ""))
            if counter is None:
                error = t("twofa.invalid")
            else:
                db.execute("UPDATE users SET totp_enabled=1, totp_last=? WHERE id=?",
                           (counter, user["id"]))
                db.commit()
                audit.log("2fa_enable", "user", user["id"])
                return _codes_page(user["id"])
    if not secret:
        secret = totp.new_secret()
        db.execute("UPDATE users SET totp_secret=?, totp_enabled=0 WHERE id=?",
                   (secret, user["id"]))
        db.commit()
    return render_template("twofa_setup.html", secret=totp.group(secret), uri=totp.uri(secret, user["email"], brand_mod.name()),
                           error=error)


@bp.route("/profile/2fa/disable", methods=("POST",))
@login_required
def twofa_disable():
    db, user = get_db(), g.user
    if not check_password_hash(user["password_hash"], request.form.get("password", "")):
        flash(t("val.password_wrong"), "error")
        return redirect(url_for("account.profile"))
    code = request.form.get("code", "")
    ok = totp.verify(user["totp_secret"], code) is not None or \
        totp.use_recovery_code(user["recovery_codes"], code) is not None
    if not ok:
        flash(t("twofa.invalid"), "error")
        return redirect(url_for("account.profile"))
    db.execute("UPDATE users SET totp_enabled=0, totp_secret=NULL, recovery_codes=NULL,"
               " totp_last=0 WHERE id=?", (user["id"],))
    db.commit()
    audit.log("2fa_disable", "user", user["id"])
    flash(t("twofa.disabled"), "success")
    return redirect(url_for("account.profile"))


@bp.route("/profile/2fa/recovery", methods=("POST",))
@login_required
def twofa_recovery():
    if not g.user["totp_enabled"]:
        return redirect(url_for("account.profile"))
    if not check_password_hash(g.user["password_hash"], request.form.get("password", "")):
        flash(t("val.password_wrong"), "error")
        return redirect(url_for("account.profile"))
    audit.log("2fa_recovery_codes", "user", g.user["id"])
    return _codes_page(g.user["id"])


@bp.route("/notifications")
@login_required
def notifications():
    rows = get_db().execute(
        "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC, id DESC LIMIT 100",
        (g.user["id"],)).fetchall()
    return render_template("notifications.html", rows=rows)


@bp.route("/notifications/read-all", methods=("POST",))
@login_required
def read_all():
    db = get_db()
    db.execute("UPDATE notifications SET read=1 WHERE user_id=?", (g.user["id"],))
    db.commit()
    return redirect(url_for("account.notifications"))


@bp.route("/notifications/<int:nid>/open")
@login_required
def open_notification(nid):
    db = get_db()
    row = db.execute("SELECT * FROM notifications WHERE id=? AND user_id=?",
                     (nid, g.user["id"])).fetchone()
    if row is None:
        return redirect(url_for("account.notifications"))
    db.execute("UPDATE notifications SET read=1 WHERE id=?", (nid,))
    db.commit()
    if row["ticket_id"]:
        return redirect(url_for("tickets.detail", ticket_id=row["ticket_id"]))
    return redirect(url_for("account.notifications"))
