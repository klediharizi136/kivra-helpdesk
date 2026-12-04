"""Branding je Installation (Firmenname, Logo, Farbe) und E-Mail-Einstellungen der Verwaltung."""
import os
import re

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template, request,
                   send_from_directory, url_for)

from . import audit, mailer, settings
from .db import get_db
from .i18n import t
from .security import role_required

bp = Blueprint("brand", __name__)

DEFAULT_NAME = "Patchdesk"
DEFAULT_COLOR = "#f5c518"
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
LOGO_MAX_BYTES = 1024 * 1024
LOGO_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}

settings.DEFAULTS.update({"brand_name": DEFAULT_NAME, "brand_color": DEFAULT_COLOR,
                          "brand_logo": "", "brand_logo_v": "", "brand_icon": "", "brand_icon_v": ""})


def logo_type(data):
    """Erkennt das Bildformat an den ersten Bytes (nicht am Dateinamen)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _dir():
    return os.path.join(current_app.config["DATA_DIR"], "brand")


def name():
    return (settings.get("brand_name") or DEFAULT_NAME).strip() or DEFAULT_NAME


def tag(text):
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return (text.strip()[:2] or "PD").upper()


def info():
    color = settings.get("brand_color")
    if not COLOR_RE.match(color or ""):
        color = DEFAULT_COLOR
    n = name()
    ext = settings.get("brand_logo")
    logo = None
    if ext in LOGO_TYPES:
        logo = url_for("brand.logo", v=settings.get("brand_logo_v") or "1")
    icon_ext = settings.get("brand_icon")
    icon = url_for("brand.icon", v=settings.get("brand_icon_v") or "1") if icon_ext in LOGO_TYPES else None
    return {"name": n, "tag": tag(n), "color": color, "logo": logo, "icon": icon}


def _shade(hex_color, factor):
    r, g_, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c * factor))) for c in (r, g_, b))


def _ink(hex_color):
    r, g_, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#13202a" if (0.299 * r + 0.587 * g_ + 0.114 * b) > 150 else "#ffffff"


@bp.route("/brand.css")
def css():
    color = info()["color"]
    body = ""
    if color.lower() != DEFAULT_COLOR:
        body = (":root{--signal:%s;--signal-edge:%s;--signal-ink:%s}\n"
                % (color, _shade(color, .82), _ink(color)))
    resp = current_app.response_class(body, mimetype="text/css")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.route("/brand/logo")
def logo():
    ext = settings.get("brand_logo")
    if ext not in LOGO_TYPES:
        abort(404)
    resp = send_from_directory(_dir(), "logo." + ext, mimetype=LOGO_TYPES[ext])
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@bp.route("/brand/icon")
def icon():
    ext = settings.get("brand_icon")
    if ext not in LOGO_TYPES:
        abort(404)
    resp = send_from_directory(_dir(), "icon." + ext, mimetype=LOGO_TYPES[ext])
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


def _remove(stem):
    for old in LOGO_TYPES:
        p = os.path.join(_dir(), stem + "." + old)
        if os.path.exists(p):
            os.remove(p)


def _read_image(field, errors, key):
    """Liest ein hochgeladenes Bild; gibt (Bytes, Endung) oder (None, None) zurück."""
    up = request.files.get(field)
    if not (up and up.filename):
        return None, None
    data = up.read(LOGO_MAX_BYTES + 1)
    ext = logo_type(data)
    if len(data) > LOGO_MAX_BYTES or not ext:
        errors[key] = t("brand.val_logo")
        return None, None
    return data, ext


# ---- Verwaltung: Branding ---------------------------------------------------
@bp.route("/admin/branding", methods=("GET", "POST"))
@role_required("admin")
def branding():
    errors = {}
    form = {"name": name(), "color": info()["color"]}
    if request.method == "POST":
        form = {"name": " ".join(request.form.get("name", "").split()),
                "color": request.form.get("color", "").strip()}
        if not 1 <= len(form["name"]) <= 40:
            errors["name"] = t("brand.val_name")
        if not COLOR_RE.match(form["color"]):
            errors["color"] = t("brand.val_color")
        data, ext = _read_image("logo", errors, "logo")
        idata, iext = _read_image("icon", errors, "icon")
        if not errors:
            from .timeutil import now_str
            values = {"brand_name": form["name"], "brand_color": form["color"].lower()}
            os.makedirs(_dir(), exist_ok=True)
            for stem, blob, e, field in (("logo", data, ext, "logo"), ("icon", idata, iext, "icon")):
                if blob:
                    _remove(stem)
                    with open(os.path.join(_dir(), stem + "." + e), "wb") as fh:
                        fh.write(blob)
                    values.update({"brand_" + field: e, "brand_%s_v" % field: now_str()})
                elif request.form.get("remove_" + field) == "1":
                    _remove(stem)
                    values["brand_" + field] = ""
            settings.set_many(values)
            audit.log("branding_update", "settings", None, form["name"])
            flash(t("flash.saved"), "success")
            return redirect(url_for("brand.branding"))
    return render_template("admin_branding.html", form=form, errors=errors, brand_info=info(),
                           default_color=DEFAULT_COLOR)


# ---- Verwaltung: E-Mail & Adresse --------------------------------------------
def save_mail_form(f, errors):
    """Prüft die Mail-Felder; gibt die zu speichernden Werte zurück (oder None bei Fehlern)."""
    host = f.get("smtp_host", "").strip()
    port = f.get("smtp_port", "").strip() or "587"
    base = f.get("base_url", "").strip().rstrip("/")
    mail_from = f.get("mail_from", "").strip()
    if host and not re.match(r"^[A-Za-z0-9._-]{1,200}$", host):
        errors["smtp_host"] = t("mail.val_host")
    if not (port.isdigit() and 1 <= int(port) <= 65535):
        errors["smtp_port"] = t("mail.val_port")
    if base and not re.match(r"^https?://[^\s/]+(/[^\s]*)?$", base):
        errors["base_url"] = t("mail.val_base")
    if mail_from and "@" not in mail_from:
        errors["mail_from"] = t("val.email")
    if errors:
        return None
    values = {"smtp_host": host, "smtp_port": port, "smtp_user": f.get("smtp_user", "").strip(),
              "smtp_starttls": "1" if f.get("smtp_starttls") == "1" else "0",
              "mail_from": mail_from, "base_url": base}
    if f.get("smtp_password"):  # leer = bisheriges Passwort behalten
        values["smtp_password"] = f.get("smtp_password")
    return values


@bp.route("/admin/email", methods=("GET", "POST"))
@role_required("admin")
def email_page():
    errors, test_result = {}, None
    cfg = settings.mail_config()
    form = {"smtp_host": settings.get("smtp_host"), "smtp_port": settings.get("smtp_port"),
            "smtp_user": settings.get("smtp_user"), "smtp_starttls": settings.get("smtp_starttls"),
            "mail_from": settings.get("mail_from"), "base_url": settings.get("base_url")}
    if request.method == "POST":
        f = request.form
        form = {k: f.get(k, "") for k in form}
        form["smtp_starttls"] = "1" if f.get("smtp_starttls") == "1" else "0"
        values = save_mail_form(f, errors)
        if values is not None:
            settings.set_many(values)
            audit.log("email_settings_update", "settings", None, values["smtp_host"])
            if f.get("action") == "test":
                ok, err = mailer.send_test(g.user["email"])
                test_result = (ok, err)
            else:
                flash(t("flash.saved"), "success")
                return redirect(url_for("brand.email_page"))
    return render_template("admin_email.html", form=form, errors=errors, test_result=test_result,
                           has_password=bool(settings.get("smtp_password")),
                           effective_url=settings.base_url(), smtp_active=bool(cfg.get("SMTP_HOST")))
