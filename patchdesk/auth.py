import re
import time

from flask import (Blueprint, current_app, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from . import audit, mailer, settings, tokens, totp
from .db import get_db
from .i18n import LANGS, t, tl

LEGAL_VERSION = "2026-12"  # muss mit legal.LEGAL_VERSION übereinstimmen (Test prüft das)
from .security import safe_next
from .timeutil import now_str

bp = Blueprint("auth", __name__)

HASH_METHOD = "pbkdf2:sha256:600000"
_DUMMY_HASH = generate_password_hash("dummy-password", method=HASH_METHOD)
_failures = {}  # (ip, email) -> [count, locked_until]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()/.-]{5,22}$")
COMMON_PASSWORDS = {
    "password", "passwort", "12345678", "123456789", "1234567890", "qwertz123", "qwerty123",
    "password1", "passwort1", "password123", "passwort123", "iloveyou", "letmein123", "welcome123",
    "admin123", "administrator", "11111111", "00000000", "abcd1234", "abc12345", "test1234",
    "patchdesk", "patchdesk1", "patchdesk123", "hallo1234", "hallo12345", "fussball", "sommer2024",
    "sommer2025", "sommer2026", "winter2024", "winter2025", "winter2026", "geheim123",
}


def weak_password(pw, email="", name=""):
    """Einfache Prüfung: häufige Passwörter, E-Mail/Name als Passwort, nur eine Zeichensorte."""
    low = pw.lower()
    if low in COMMON_PASSWORDS or len(set(low)) < 4:
        return True
    if email and low in (email.lower(), email.split("@")[0].lower()):
        return True
    if name and low == name.lower().replace(" ", ""):
        return True
    return False


_rate_hits = {}  # (Art, IP) -> [Zeitstempel]


def rate_limited(kind, limit, window=3600):
    """Zählt Aufrufe je IP; gibt True zurück, wenn das Limit im Zeitfenster überschritten ist."""
    if not current_app.config.get("RATE_LIMITS", True):
        return False
    now = time.time()
    key = (kind, audit.client_ip())
    hits = [x for x in _rate_hits.get(key, []) if now - x < window]
    hits.append(now)
    _rate_hits[key] = hits
    if len(_rate_hits) > 5000:
        for k in [k for k, v in _rate_hits.items() if not v or now - v[-1] > window]:
            _rate_hits.pop(k, None)
    return len(hits) > limit


_mail_throttle = {}  # (art, e-mail) -> Zeitpunkt des letzten Versands
THROTTLE_SECONDS = 60


def _throttled(kind, email):
    now = time.time()
    key = (kind, email)
    if now - _mail_throttle.get(key, 0) < THROTTLE_SECONDS:
        return True
    _mail_throttle[key] = now
    if len(_mail_throttle) > 2000:  # Speicher begrenzen
        for k in [k for k, v in _mail_throttle.items() if now - v > THROTTLE_SECONDS]:
            _mail_throttle.pop(k, None)
    return False


def _link(endpoint, token):
    return settings.base_url() + url_for(endpoint, token=token)


def send_verification(user):
    raw = tokens.create(user["id"], "verify")
    lang = user["lang"]
    mailer.queue(user["email"], tl(lang, "mail.verify.subject"),
                 tl(lang, "mail.verify.body", name=user["name"], link=_link("auth.verify", raw)))


def send_reset(user):
    raw = tokens.create(user["id"], "reset")
    lang = user["lang"]
    mailer.queue(user["email"], tl(lang, "mail.reset.subject"),
                 tl(lang, "mail.reset.body", name=user["name"], link=_link("auth.reset", raw)))


def hash_password(pw):
    return generate_password_hash(pw, method=HASH_METHOD)


def _locked(key):
    entry = _failures.get(key)
    if not entry:
        return False
    if entry[1] and entry[1] > time.time():
        return True
    if entry[1]:
        _failures.pop(key, None)
    return False


def _fail(key):
    cfg = current_app.config
    entry = _failures.setdefault(key, [0, 0])
    entry[0] += 1
    if entry[0] >= cfg["LOGIN_MAX_ATTEMPTS"]:
        entry[1] = time.time() + cfg["LOGIN_LOCK_SECONDS"]
        entry[0] = 0


def _start_session(user):
    session.clear()
    session["user_id"] = user["id"]
    session["lang"] = user["lang"]


@bp.route("/login", methods=("GET", "POST"))
def login():
    if g.user:
        return redirect(url_for("dashboard.index"))
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        key = (request.remote_addr, email)
        if _locked(key):
            audit.log("login_locked", "user", None, email[:120])
            error = t("auth.locked")
        else:
            user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
            if user and ok and user["active"] and not user["email_verified"]:
                audit.log("login_unverified", "user", user["id"], email[:120], user=user)
                return render_template("login.html", error=t("auth.not_verified"), resend=email)
            if user and ok and user["active"] and not user["approved"]:
                audit.log("login_pending", "user", user["id"], email[:120], user=user)
                return render_template("login.html", error=t("auth.pending"))
            if user and ok and user["active"]:
                _failures.pop(key, None)
                if user["totp_enabled"]:
                    session.clear()
                    session["lang"] = user["lang"]
                    session["pre2fa"] = {"uid": user["id"], "at": time.time(),
                                         "next": request.args.get("next", "")}
                    return redirect(url_for("auth.login_2fa"))
                _start_session(user)
                audit.log("login", "user", user["id"], user=user)
                return redirect(safe_next(request.args.get("next"), url_for("dashboard.index")))
            _fail(key)
            audit.log("login_failed", "user", user["id"] if user else None, email[:120])
            error = t("auth.invalid")
    return render_template("login.html", error=error)


@bp.route("/login/2fa", methods=("GET", "POST"))
def login_2fa():
    if g.user:
        return redirect(url_for("dashboard.index"))
    pre = session.get("pre2fa")
    if not pre or time.time() - pre.get("at", 0) > 300:
        session.pop("pre2fa", None)
        return redirect(url_for("auth.login"))
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=? AND active=1 AND totp_enabled=1",
                      (pre["uid"],)).fetchone()
    if user is None:
        session.pop("pre2fa", None)
        return redirect(url_for("auth.login"))
    error = None
    if request.method == "POST":
        key = ("otp", user["id"])
        code = request.form.get("code", "")
        if _locked(key):
            error = t("auth.locked")
        else:
            counter = totp.verify(user["totp_secret"], code)
            used_recovery = False
            if counter is not None and counter > user["totp_last"]:
                db.execute("UPDATE users SET totp_last=? WHERE id=?", (counter, user["id"]))
            else:
                counter = None
                remaining = totp.use_recovery_code(user["recovery_codes"], code)
                if remaining is not None:
                    db.execute("UPDATE users SET recovery_codes=? WHERE id=?",
                               (remaining, user["id"]))
                    used_recovery = True
            if counter is not None or used_recovery:
                db.commit()
                _failures.pop(key, None)
                nxt = pre.get("next", "")
                _start_session(user)
                audit.log("login", "user", user["id"],
                          "2FA (recovery code)" if used_recovery else "2FA", user=user)
                if used_recovery:
                    flash(t("twofa.recovery_used"), "warn")
                return redirect(safe_next(nxt, url_for("dashboard.index")))
            _fail(key)
            audit.log("login_2fa_failed", "user", user["id"], user["email"], user=user)
            error = t("twofa.invalid")
    return render_template("login_2fa.html", error=error)


@bp.route("/logout", methods=("POST",))
def logout():
    if g.user:
        audit.log("logout", "user", g.user["id"])
    lang = session.get("lang")
    session.clear()
    if lang:
        session["lang"] = lang
    return redirect(url_for("auth.login"))


@bp.route("/register", methods=("GET", "POST"))
def register():
    if g.user:
        return redirect(url_for("dashboard.index"))
    db = get_db()
    first = db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    if not first and not settings.registration_allowed():
        return render_template("error.html", code=404), 404
    form = {"name": "", "email": "", "phone": ""}
    errors = {}
    if request.method == "GET":
        session["reg_t"] = time.time()
    if request.method == "POST":
        # Spam-Schutz: Honigtopf-Feld, Mindestdauer, Limit je IP (erster Benutzer ausgenommen)
        if not first:
            started = session.get("reg_t", 0)
            if (request.form.get("website") or time.time() - started < 3
                    or rate_limited("register", 5)):
                audit.log("register_blocked", "user", None, request.form.get("email", "")[:120])
                return render_template("register_done.html", email=request.form.get("email", ""))
        form = {"name": request.form.get("name", "").strip(),
                "email": request.form.get("email", "").strip().lower(),
                "phone": " ".join(request.form.get("phone", "").split())}
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")
        if not 1 <= len(form["name"]) <= 80:
            errors["name"] = t("val.name")
        if not EMAIL_RE.match(form["email"]) or len(form["email"]) > 160:
            errors["email"] = t("val.email")
        elif db.execute("SELECT 1 FROM users WHERE email=?", (form["email"],)).fetchone():
            errors["email"] = t("val.email_taken")
        if not first and not PHONE_RE.match(form["phone"]):
            errors["phone"] = t("val.phone")
        if len(pw) < 8:
            errors["password"] = t("val.password_short")
        elif weak_password(pw, form["email"], form["name"]):
            errors["password"] = t("val.password_weak")
        elif pw != pw2:
            errors["password2"] = t("val.password_match")
        if not first and request.form.get("accept") != "1":
            errors["accept"] = t("val.consent")
        if not errors:
            role = "admin" if first else "user"
            ready = 1 if first else 0  # erster Benutzer = Administrator, sofort aktiv
            cur = db.execute(
                "INSERT INTO users(email, name, password_hash, role, lang, phone, email_verified,"
                " approved, consent_at, consent_version, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (form["email"], form["name"], hash_password(pw), role, g.lang,
                 form["phone"] or None, ready, ready, None if first else now_str(),
                 None if first else LEGAL_VERSION, now_str()))
            user = db.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
            audit.log("register", "user", user["id"], form["email"], user=user)
            if first:
                db.commit()
                _start_session(user)
                flash(t("flash.welcome_admin"), "success")
                return redirect(url_for("dashboard.index"))
            send_verification(user)
            for adm in db.execute("SELECT email, lang FROM users WHERE role='admin' AND active=1"):
                mailer.queue(adm["email"], tl(adm["lang"], "mail.newuser.subject"),
                             tl(adm["lang"], "mail.newuser.body", name=form["name"],
                                email=form["email"], phone=form["phone"],
                                link=settings.base_url()
                                + url_for("admin.users")))
            db.commit()
            return render_template("register_done.html", email=form["email"])
    return render_template("register.html", form=form, errors=errors, first=first)


@bp.route("/verify/<token>")
def verify(token):
    db = get_db()
    uid = tokens.consume(token, "verify")
    if uid is None:
        db.commit()
        return render_template("auth_message.html", title=t("verify.invalid_title"),
                               text=t("verify.invalid_text"), ok=False), 400
    db.execute("UPDATE users SET email_verified=1 WHERE id=?", (uid,))
    user = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    db.commit()
    audit.log("email_verified", "user", uid, user["email"], user=user)
    return render_template("auth_message.html", title=t("verify.ok_title"),
                           text=t("verify.ok_text_approved") if user["approved"] else t("verify.ok_text"),
                           ok=True)


@bp.route("/verify/resend", methods=("POST",))
def verify_resend():
    email = request.form.get("email", "").strip().lower()
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if rate_limited("resend", 10):
        user = None
    if user and user["active"] and not user["email_verified"] and not _throttled("verify", email):
        send_verification(user)
        db.commit()
    flash(t("verify.resent"), "success")  # immer gleiche Antwort (keine Konto-Erkennung)
    return redirect(url_for("auth.login"))


@bp.route("/forgot", methods=("GET", "POST"))
def forgot():
    if g.user:
        return redirect(url_for("dashboard.index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if rate_limited("forgot", 10):
            user = None
        if user and user["active"] and user["approved"] and not _throttled("reset", email):
            send_reset(user)
            audit.log("reset_requested", "user", user["id"], email, user=user)
            db.commit()
        return render_template("auth_message.html", title=t("forgot.sent_title"),
                               text=t("forgot.sent_text"), ok=True)
    return render_template("forgot.html")


@bp.route("/reset/<token>", methods=("GET", "POST"))
def reset(token):
    db = get_db()
    row = tokens.peek(token, "reset")
    if row is None:
        return render_template("auth_message.html", title=t("reset.invalid_title"),
                               text=t("reset.invalid_text"), ok=False), 400
    error = None
    if request.method == "POST":
        pw, pw2 = request.form.get("password", ""), request.form.get("password2", "")
        if len(pw) < 8:
            error = t("val.password_short")
        elif pw != pw2:
            error = t("val.password_match")
        elif weak_password(pw):
            error = t("val.password_weak")
        else:
            uid = tokens.consume(token, "reset")
            if uid is None:
                db.commit()
                return render_template("auth_message.html", title=t("reset.invalid_title"),
                                       text=t("reset.invalid_text"), ok=False), 400
            db.execute("UPDATE users SET password_hash=?, email_verified=1 WHERE id=?",
                       (hash_password(pw), uid))
            db.commit()
            audit.log("password_reset_link", "user", uid)
            flash(t("reset.done"), "success")
            return redirect(url_for("auth.login"))
    return render_template("reset.html", error=error, token=token)


@bp.route("/lang/<code>")
def set_lang(code):
    if code in LANGS:
        session["lang"] = code
        if g.user:
            db = get_db()
            db.execute("UPDATE users SET lang=? WHERE id=?", (code, g.user["id"]))
            db.commit()
    return redirect(safe_next(request.args.get("next"), url_for("dashboard.index")))
