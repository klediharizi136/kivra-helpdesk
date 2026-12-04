"""Rechtstexte: Impressum, Datenschutzerklärung, Nutzungsbedingungen (aus Vorlagen + Betreiberdaten)."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from . import audit, settings
from .auth import EMAIL_RE
from .db import get_db
from .i18n import t
from .security import role_required
from .timeutil import now_str

bp = Blueprint("legal", __name__)

LEGAL_VERSION = "2026-12"          # bei inhaltlicher Änderung der Texte erhöhen
DEFAULT_HOSTING = "PythonAnywhere (PythonAnywhere LLP, www.pythonanywhere.com)"
DEFAULT_RETENTION = 180

settings.DEFAULTS.update({
    "legal_name": "", "legal_address": "", "legal_email": "", "legal_phone": "",
    "legal_hosting": DEFAULT_HOSTING, "legal_updated": "",
    "legal_rep": "", "legal_register": "", "legal_vat": "",
    "retention_audit_days": str(DEFAULT_RETENTION),
})


def operator():
    return {
        "name": settings.get("legal_name"), "address": settings.get("legal_address"),
        "email": settings.get("legal_email"), "phone": settings.get("legal_phone"),
        "rep": settings.get("legal_rep"), "register": settings.get("legal_register"),
        "vat": settings.get("legal_vat"),
        "hosting": settings.get("legal_hosting") or DEFAULT_HOSTING,
        "updated": settings.get("legal_updated") or LEGAL_VERSION,
        "retention": retention_days(),
    }


def retention_days():
    try:
        return min(730, max(30, int(settings.get("retention_audit_days"))))
    except ValueError:
        return DEFAULT_RETENTION


def incomplete():
    op = operator()
    return not (op["name"] and op["address"] and op["email"])


def _ctx():
    cfg = current_app.config
    return {"op": operator(), "smtp_host": cfg.get("SMTP_HOST") or "",
            "telegram_on": bool(cfg.get("TELEGRAM_TOKEN")), "legal_version": LEGAL_VERSION,
            "default_hosting": DEFAULT_HOSTING}


@bp.route("/impressum")
def impressum():
    return render_template("legal_impressum.html", **_ctx())


@bp.route("/datenschutz")
def privacy():
    return render_template("legal_privacy.html", **_ctx())


@bp.route("/nutzungsbedingungen")
def terms():
    return render_template("legal_terms.html", **_ctx())


@bp.route("/admin/legal", methods=("GET", "POST"))
@role_required("admin")
def admin_page():
    form = operator()
    form.pop("updated")
    errors = {}
    if request.method == "POST":
        f = request.form
        form = {"name": f.get("name", "").strip(), "address": "\n".join(
                    ln.strip() for ln in f.get("address", "").strip().splitlines() if ln.strip()),
                "email": f.get("email", "").strip(), "phone": f.get("phone", "").strip(),
                "hosting": f.get("hosting", "").strip(), "rep": f.get("rep", "").strip(),
                "register": f.get("register", "").strip(), "vat": f.get("vat", "").strip(),
                "retention": f.get("retention", "").strip()}
        if not 2 <= len(form["name"]) <= 120:
            errors["name"] = t("legal.val_name")
        if not 5 <= len(form["address"]) <= 300:
            errors["address"] = t("legal.val_address")
        if not EMAIL_RE.match(form["email"]) or len(form["email"]) > 160:
            errors["email"] = t("val.email")
        if len(form["phone"]) > 40:
            errors["phone"] = t("val.phone")
        for k in ("rep", "register", "vat"):
            if len(form[k]) > 150:
                errors[k] = t("asset.val_long")
        if len(form["hosting"]) > 150:
            errors["hosting"] = t("asset.val_long")
        if not (form["retention"].isdigit() and 30 <= int(form["retention"]) <= 730):
            errors["retention"] = t("legal.val_retention")
        if not errors:
            settings.set_many({
                "legal_name": form["name"], "legal_address": form["address"],
                "legal_email": form["email"], "legal_phone": form["phone"],
                "legal_rep": form["rep"], "legal_register": form["register"], "legal_vat": form["vat"],
                "legal_hosting": form["hosting"] or DEFAULT_HOSTING,
                "retention_audit_days": form["retention"],
                "legal_updated": now_str()[:10]})
            audit.log("legal_update", "settings", None, form["name"])
            flash(t("flash.saved"), "success")
            return redirect(url_for("legal.admin_page"))
    return render_template("admin_legal.html", form=form, errors=errors, default_hosting=DEFAULT_HOSTING)
