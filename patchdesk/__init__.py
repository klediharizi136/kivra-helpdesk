import os
import secrets
from pathlib import Path

from flask import Flask, flash, g, jsonify, redirect, render_template, request, session, url_for
from markupsafe import Markup

from . import db as database
from . import brand as brand_mod
from . import firstrun, gdpr, i18n, mailer, markup, security, services, settings
from .sla import sla_info
from .timeutil import iso, now_dt

BASE_DIR = Path(__file__).resolve().parent.parent
ALLOWED_EXT = {"png", "jpg", "jpeg", "gif", "webp", "pdf", "txt", "log", "csv", "json",
               "zip", "7z", "docx", "xlsx", "pptx", "odt", "ods", "pcap", "cfg", "conf"}


def _secret_key(instance_path):
    env = os.environ.get("PATCHDESK_SECRET")
    if env:
        return env
    path = Path(instance_path) / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


from . import assets as assets_mod  # noqa: E402
from . import kb as kb_mod  # noqa: E402


def create_app(test_config=None):
    instance = os.environ.get("PATCHDESK_DATA") or str(BASE_DIR / "instance")
    app = Flask(__name__, instance_path=instance)
    os.makedirs(instance, exist_ok=True)
    env = os.environ.get
    app.config.update(
        DATA_DIR=instance,
        SETUP_WIZARD=os.environ.get("PATCHDESK_NO_SETUP") != "1",
        DATABASE=os.path.join(instance, "patchdesk.sqlite"),
        UPLOAD_FOLDER=os.path.join(instance, "uploads"),
        MAX_CONTENT_LENGTH=20 * 1024 * 1024,
        MAX_FILE_BYTES=5 * 1024 * 1024,
        ALLOWED_EXTENSIONS=ALLOWED_EXT,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=env("PATCHDESK_HTTPS") == "1",
        ALLOW_REGISTRATION=env("PATCHDESK_ALLOW_REGISTRATION", "1") == "1",
        BASE_URL=env("PATCHDESK_BASE_URL", "http://localhost:5000"),
        PER_PAGE=15,
        SLA_HOURS={1: 72, 2: 24, 3: 8, 4: 4},  # Stunden je Priorität
        LOGIN_MAX_ATTEMPTS=5,
        LOGIN_LOCK_SECONDS=300,
        TRUST_PROXY=env("PATCHDESK_TRUST_PROXY") == "1",
        TELEGRAM_TOKEN=env("PATCHDESK_TELEGRAM_TOKEN"),
        SMTP_HOST=env("PATCHDESK_SMTP_HOST"),
        SMTP_PORT=env("PATCHDESK_SMTP_PORT", "587"),
        SMTP_USER=env("PATCHDESK_SMTP_USER"),
        SMTP_PASSWORD=env("PATCHDESK_SMTP_PASSWORD"),
        SMTP_STARTTLS=env("PATCHDESK_SMTP_STARTTLS", "1") == "1",
        MAIL_FROM=env("PATCHDESK_MAIL_FROM", "patchdesk@localhost"),
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _secret_key(instance)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    database.init_app(app)
    with app.app_context():
        database.init_db()
    firstrun.ensure_code(app)

    # ---- Request-Ablauf -------------------------------------------------
    @app.before_request
    def load_request():
        if request.endpoint == "static":
            return None
        g.user = None
        early = firstrun.redirect_if_needed(request.endpoint)
        if early:
            return early
        uid = session.get("user_id")
        if uid:
            row = database.get_db().execute(
                "SELECT * FROM users WHERE id=? AND active=1 AND approved=1", (uid,)).fetchone()
            if row:
                g.user = row
            else:
                session.pop("user_id", None)
        g.lang = i18n.pick_language(g.user)
        security.verify_csrf()
        if g.user and g.user["role"] != "user" and not g.user["totp_enabled"]:
            allowed = ("account.twofa", "account.profile", "auth.logout", "auth.set_lang",
                       "account.export_data", "account.delete_account")
            if (request.endpoint not in allowed and not (request.endpoint or "").startswith("legal.")
                    and request.endpoint != "healthz" and settings.get("require_2fa_staff") == "1"):
                flash(i18n.t("twofa.required"), "warn")
                return redirect(url_for("account.twofa"))
        try:
            gdpr.cleanup()
        except Exception:  # Bereinigung darf nie eine Anfrage verhindern
            app.logger.exception("cleanup failed")
        return None

    @app.after_request
    def harden(resp):
        mailer.flush(app)
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=(), payment=()"
        if app.config.get("SESSION_COOKIE_SECURE"):
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.endpoint != "static":
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---- Templates --------------------------------------------------------
    app.jinja_env.globals.update(
        t=i18n.t,
        csrf_token=security.csrf_token,
        sla_info=sla_info,
        sla_label=i18n.sla_label,
        cat_name=i18n.cat_name,
        event_text=i18n.event_text,
        notif_text=i18n.notif_text,
        STATUSES=services.STATUSES,
        PRIORITIES=services.PRIORITIES,
        LANGS=i18n.LANGS,
        asset_no=assets_mod.asset_no,
        expiry_state=assets_mod.expiry_state,
    )
    app.jinja_env.filters["markup"] = markup.render
    app.jinja_env.filters["excerpt"] = kb_mod.plain
    app.jinja_env.filters["fmt_no"] = services.ticket_no
    app.jinja_env.filters["initials"] = lambda n: "".join(
        w[0] for w in (n or "?").split()[:2]).upper()

    @app.template_filter("dt")
    def dt_filter(value):
        if not value:
            return ""
        return Markup('<time class="dt" datetime="{}">{} UTC</time>').format(iso(value), value[:16])

    @app.context_processor
    def inject():
        unread = 0
        user = g.get("user")
        if user:
            unread = database.get_db().execute(
                "SELECT COUNT(*) FROM notifications WHERE user_id=? AND read=0",
                (user["id"],)).fetchone()[0]
        pending = 0
        if user and user["role"] == "admin":
            pending = database.get_db().execute(
                "SELECT COUNT(*) FROM users WHERE approved=0").fetchone()[0]
        legal_missing = bool(user and user["role"] == "admin" and legal.incomplete())
        return dict(lang=g.get("lang", "de"), current_user=user, unread=unread,
                    brand=brand_mod.info(),
                    pending_users=pending, legal_missing=legal_missing)

    # ---- Fehlerseiten -----------------------------------------------------
    def error(code):
        def handler(e):
            if request.path.startswith("/api/"):
                return jsonify(error=code), code
            return render_template("error.html", code=code), code
        return handler

    for code in (400, 403, 404, 413, 500):
        app.register_error_handler(code, error(code))

    # ---- Blueprints -------------------------------------------------------
    from . import account, admin, api, auth, dashboard, kb, legal, reports, tickets, tools

    for module in (auth, account, dashboard, tickets, admin, api, kb, assets_mod, reports, tools, legal,
                   brand_mod, firstrun):
        app.register_blueprint(module.bp)

    @app.route("/robots.txt")
    def robots():
        return app.response_class("User-agent: *\nDisallow: /\n", mimetype="text/plain")

    @app.route("/.well-known/security.txt")
    def security_txt():
        email = settings.get("legal_email")
        if not email:
            return render_template("error.html", code=404), 404
        from datetime import timedelta
        expires = (now_dt() + timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return app.response_class(
            "Contact: mailto:%s\nExpires: %s\nPreferred-Languages: de, en\n" % (email, expires),
            mimetype="text/plain")

    @app.route("/manifest.webmanifest")
    def manifest():
        return jsonify({
            "name": brand_mod.name(), "short_name": brand_mod.name()[:12], "start_url": "/", "display": "standalone",
            "background_color": "#16222c", "theme_color": "#16222c",
            "icons": [{"src": url_for("static", filename="icon-192.png"), "sizes": "192x192",
                       "type": "image/png"},
                      {"src": url_for("static", filename="icon-512.png"), "sizes": "512x512",
                       "type": "image/png", "purpose": "any maskable"}]})

    @app.route("/healthz")
    def healthz():
        return jsonify(status="ok")

    return app
