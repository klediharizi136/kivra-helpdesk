"""Einrichtungsassistent: läuft nur, solange noch kein Benutzer existiert.
Schutz: Der Installer erzeugt einen Einrichtungscode (Datei `setup-code.txt` im Datenordner),
den nur kennt, wer Zugriff auf den Server hat."""
import hmac
import os
import secrets

from flask import (Blueprint, current_app, flash, redirect, render_template, request, session,
                   url_for)

from . import audit, brand, settings
from .auth import EMAIL_RE, hash_password, rate_limited, weak_password
from .db import get_db
from .i18n import LANGS, t
from .timeutil import now_str

bp = Blueprint("firstrun", __name__)

ALLOWED_ENDPOINTS = {"firstrun.setup", "static", "healthz", "brand.css", "brand.logo", "set_lang_noop"}


def _code_path():
    return os.path.join(current_app.config["DATA_DIR"], "setup-code.txt")


def needs_setup():
    if current_app.config.get("_SETUP_DONE"):
        return False
    if get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        current_app.config["_SETUP_DONE"] = True
        return False
    return True


def ensure_code(app):
    """Legt (falls nötig) den Einrichtungscode an. Wird beim Start aufgerufen."""
    if not app.config.get("SETUP_WIZARD"):
        return
    path = os.path.join(app.config["DATA_DIR"], "setup-code.txt")
    with app.app_context():
        if not needs_setup() or os.path.exists(path):
            return
    raw = secrets.token_hex(4).upper()
    with open(path, "w") as fh:
        fh.write(raw[:4] + "-" + raw[4:] + "\n")


def _read_code():
    try:
        with open(_code_path()) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def redirect_if_needed(endpoint):
    """Für before_request: vor der Einrichtung alles zum Assistenten leiten."""
    if not current_app.config.get("SETUP_WIZARD") or endpoint in ALLOWED_ENDPOINTS:
        return None
    if endpoint and endpoint.startswith("auth.set_lang"):
        return None
    if needs_setup():
        return redirect(url_for("firstrun.setup"))
    return None


@bp.route("/setup", methods=("GET", "POST"))
def setup():
    if not needs_setup():
        return redirect(url_for("auth.login"))
    ensure_code(current_app._get_current_object())
    db = get_db()
    form = {"code": "", "brand_name": "", "brand_color": brand.DEFAULT_COLOR, "name": "",
            "email": "", "legal_address": "", "legal_email": "", "lang": "de", "allow_registration": "0",
            "base_url": request.host_url.rstrip("/"), "smtp_host": "", "smtp_port": "587",
            "smtp_user": "", "smtp_starttls": "1", "mail_from": ""}
    errors = {}
    if request.method == "POST":
        f = request.form
        form.update({k: f.get(k, "").strip() for k in form if k not in ("allow_registration", "smtp_starttls")})
        form["allow_registration"] = "1" if f.get("allow_registration") == "1" else "0"
        form["smtp_starttls"] = "1" if f.get("smtp_starttls") == "1" else "0"
        pw, pw2 = f.get("password", ""), f.get("password2", "")
        expected = _read_code()
        if rate_limited("setup", 10, 600):
            errors["code"] = t("setup.val_rate")
        elif not expected or not hmac.compare_digest(form["code"].upper(), expected.upper()):
            errors["code"] = t("setup.val_code")
        if not 1 <= len(form["brand_name"]) <= 40:
            errors["brand_name"] = t("brand.val_name")
        if not brand.COLOR_RE.match(form["brand_color"]):
            errors["brand_color"] = t("brand.val_color")
        if not 1 <= len(form["name"]) <= 80:
            errors["name"] = t("val.name")
        if not EMAIL_RE.match(form["email"]) or len(form["email"]) > 160:
            errors["email"] = t("val.email")
        form["legal_address"] = "\n".join(
            ln.strip() for ln in f.get("legal_address", "").strip().splitlines() if ln.strip())
        if not 5 <= len(form["legal_address"]) <= 300:
            errors["legal_address"] = t("legal.val_address")
        if form["legal_email"] and (not EMAIL_RE.match(form["legal_email"]) or len(form["legal_email"]) > 160):
            errors["legal_email"] = t("val.email")
        if len(pw) < 8:
            errors["password"] = t("val.password_short")
        elif weak_password(pw, form["email"], form["name"]):
            errors["password"] = t("val.password_weak")
        elif pw != pw2:
            errors["password2"] = t("val.password_match")
        if form["lang"] not in LANGS:
            form["lang"] = "de"
        mail_values = brand.save_mail_form(form, errors)
        if not errors:
            settings.set_many({
                "brand_name": form["brand_name"], "brand_color": form["brand_color"].lower(),
                "allow_registration": form["allow_registration"],
                "legal_name": form["brand_name"], "legal_address": form["legal_address"],
                "legal_email": (form["legal_email"] or form["email"]).lower(), "legal_hosting": t("setup.hosting_default"),
                **mail_values})
            db.execute(
                "INSERT INTO users(email, name, password_hash, role, lang, email_verified, approved,"
                " created_at) VALUES (?,?,?,?,?,1,1,?)",
                (form["email"].lower(), form["name"], hash_password(pw), "admin", form["lang"], now_str()))
            db.commit()
            audit.log("setup_completed", "settings", None, form["brand_name"])
            current_app.config["_SETUP_DONE"] = True
            try:
                os.remove(_code_path())
            except OSError:
                pass
            session["lang"] = form["lang"]
            flash(t("setup.done"), "success")
            return redirect(url_for("auth.login"))
    return render_template("setup.html", form=form, errors=errors, languages=LANGS)
