import re

from patchdesk import auth
from patchdesk.db import get_db


def _reg(b, data):
    """Registrierung mit erfüllter Mindestdauer und Zustimmung."""
    with b.c.session_transaction() as s:
        s["reg_t"] = 0
    data = dict(data)
    data.setdefault("accept", "1")
    return b.post("/register", data)


def _outbox(app):
    with app.app_context():
        return [dict(r) for r in get_db().execute("SELECT * FROM outbox ORDER BY id")]


def _link(app, subject_part, path):
    for m in reversed(_outbox(app)):
        if subject_part in m["subject"]:
            return re.search(r"https?://[^\s]*(%s/[\w-]+)" % path, m["body"]).group(1)
    raise AssertionError("keine Mail mit " + subject_part)


def _setup(app, make_browser):
    admin = make_browser()
    admin.register("Admin", "admin@x.de")
    auth._mail_throttle.clear()
    return admin


def test_register_requires_phone_and_waits(app, make_browser):
    admin = _setup(app, make_browser)
    b = make_browser()
    r = b.post("/register", {"name": "Neu", "email": "neu@x.de", "phone": "abc",
                             "password": "secret123", "password2": "secret123"})
    assert r.status_code == 200 and b"phone" in r.data
    r = _reg(b, {"name": "Neu", "email": "neu@x.de", "phone": "+49 170 1234567",
                             "password": "secret123", "password2": "secret123"})
    assert r.status_code == 200
    assert b.get("/tickets").status_code == 302          # nicht angemeldet
    with app.app_context():
        u = get_db().execute("SELECT * FROM users WHERE email='neu@x.de'").fetchone()
        assert (u["email_verified"], u["approved"], u["phone"]) == (0, 0, "+49 170 1234567")
    subjects = [m["subject"] for m in _outbox(app)]
    assert any("bestätigen" in s or "confirm" in s for s in subjects)
    assert any("Freigabe" in s or "approval" in s for s in subjects)   # Admin-Info


def test_full_flow_verify_then_approve_then_login(app, make_browser):
    admin = _setup(app, make_browser)
    b = make_browser()
    _reg(b, {"name": "Neu", "email": "neu@x.de", "phone": "+49 170 1234567",
                         "password": "secret123", "password2": "secret123"})
    # Anmeldung vor Bestätigung -> Hinweis, kein Zugang
    r = b.login("neu@x.de", "secret123")
    assert r.status_code == 200 and b.get("/tickets").status_code == 302
    # Link bestätigen
    link = _link(app, "bestätigen", "/verify")
    assert b.get(link).status_code == 200
    assert b.get(link).status_code == 400                 # nur einmal gültig
    # noch nicht freigegeben
    r = b.login("neu@x.de", "secret123")
    assert r.status_code == 200 and b.get("/tickets").status_code == 302
    # Admin sieht den Antrag und gibt frei
    html = admin.get("/admin/users").get_data(as_text=True)
    assert "neu@x.de" in html and "+49 170 1234567" in html
    with app.app_context():
        uid = get_db().execute("SELECT id FROM users WHERE email='neu@x.de'").fetchone()[0]
    assert admin.post("/admin/users/%d/approve" % uid).status_code == 302
    assert any("freigegeben" in m["subject"] or "approved" in m["subject"] for m in _outbox(app))
    r = b.login("neu@x.de", "secret123")
    assert r.status_code == 302
    assert b.get("/tickets").status_code == 200


def test_reject_deletes_and_only_pending(app, make_browser):
    admin = _setup(app, make_browser)
    b = make_browser()
    _reg(b, {"name": "Neu", "email": "neu@x.de", "phone": "+49 170 1234567",
                         "password": "secret123", "password2": "secret123"})
    with app.app_context():
        uid = get_db().execute("SELECT id FROM users WHERE email='neu@x.de'").fetchone()[0]
        aid = get_db().execute("SELECT id FROM users WHERE email='admin@x.de'").fetchone()[0]
    assert admin.post("/admin/users/%d/reject" % aid).status_code == 400   # aktives Konto
    assert admin.post("/admin/users/%d/reject" % uid).status_code == 302
    with app.app_context():
        assert get_db().execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone() is None


def test_manual_verify_by_admin(app, make_browser):
    admin = _setup(app, make_browser)
    b = make_browser()
    _reg(b, {"name": "Neu", "email": "neu@x.de", "phone": "+49 170 1234567",
                         "password": "secret123", "password2": "secret123"})
    with app.app_context():
        uid = get_db().execute("SELECT id FROM users WHERE email='neu@x.de'").fetchone()[0]
    admin.post("/admin/users/%d/verify" % uid)
    with app.app_context():
        assert get_db().execute("SELECT email_verified FROM users WHERE id=?", (uid,)).fetchone()[0] == 1


def test_normal_user_cannot_approve(app, make_browser):
    admin = _setup(app, make_browser)
    u = make_browser()
    u.register("Uli", "uli@x.de")
    pend = make_browser()
    pend.register("P", "p@x.de", approve=False)
    with app.app_context():
        pid = get_db().execute("SELECT id FROM users WHERE email='p@x.de'").fetchone()[0]
    assert u.post("/admin/users/%d/approve" % pid).status_code in (403, 404)


def test_resend_verification_generic_and_throttled(app, make_browser):
    _setup(app, make_browser)
    b = make_browser()
    _reg(b, {"name": "Neu", "email": "neu@x.de", "phone": "+49 170 1234567",
                         "password": "secret123", "password2": "secret123"})
    n = len(_outbox(app))
    b.post("/verify/resend", {"email": "neu@x.de"})
    assert len(_outbox(app)) == n + 1
    b.post("/verify/resend", {"email": "neu@x.de"})       # gedrosselt
    assert len(_outbox(app)) == n + 1
    b.post("/verify/resend", {"email": "gibtsnicht@x.de"})  # keine Konto-Erkennung
    assert len(_outbox(app)) == n + 1


def test_password_reset_flow(app, make_browser):
    _setup(app, make_browser)
    u = make_browser()
    u.register("Uli", "uli@x.de")
    b = make_browser()
    # unbekannte Adresse: gleiche Antwort, keine Mail
    n = len(_outbox(app))
    r = b.post("/forgot", {"email": "nobody@x.de"})
    assert r.status_code == 200 and len(_outbox(app)) == n
    r = b.post("/forgot", {"email": "uli@x.de"})
    assert r.status_code == 200 and len(_outbox(app)) == n + 1
    link = _link(app, "Passwort", "/reset")
    assert b.get(link).status_code == 200
    r = b.post(link, {"password": "kurz", "password2": "kurz"})
    assert r.status_code == 200                           # zu kurz
    r = b.post(link, {"password": "neuespasswort1", "password2": "neuespasswort1"})
    assert r.status_code == 302
    assert b.get(link).status_code == 400                 # Link nur einmal gültig
    assert b.login("uli@x.de", "secret123").status_code == 200   # altes Passwort ungültig
    assert b.login("uli@x.de", "neuespasswort1").status_code == 302


def test_reset_not_for_unapproved(app, make_browser):
    _setup(app, make_browser)
    p = make_browser()
    p.register("P", "p@x.de", approve=False)
    n = len(_outbox(app))
    make_browser().post("/forgot", {"email": "p@x.de"})
    assert len(_outbox(app)) == n


def test_expired_and_garbage_tokens(app, make_browser):
    _setup(app, make_browser)
    u = make_browser()
    u.register("Uli", "uli@x.de")
    b = make_browser()
    b.post("/forgot", {"email": "uli@x.de"})
    link = _link(app, "Passwort", "/reset")
    with app.app_context():
        db = get_db()
        db.execute("UPDATE auth_tokens SET expires_at='2000-01-01 00:00:00'")
        db.commit()
    assert b.get(link).status_code == 400
    assert b.get("/reset/" + "x" * 300).status_code == 400
    assert b.get("/verify/nonsense").status_code == 400


def test_existing_users_stay_approved_after_migration(tmp_path):
    import sqlite3
    from pathlib import Path
    from patchdesk import create_app
    root = Path(__file__).resolve().parent.parent
    dbf = tmp_path / "old.sqlite"
    con = sqlite3.connect(dbf)
    con.executescript((root / "tests/fixtures/schema_v1.sql").read_text(encoding="utf-8"))
    con.execute("INSERT INTO users(email,name,password_hash,role,lang,created_at)"
                " VALUES ('a@x.de','A','x','admin','de','2026-01-01 00:00:00')")
    con.commit()
    con.close()
    app = create_app({"TESTING": True, "DATABASE": str(dbf), "UPLOAD_FOLDER": str(tmp_path / "u"),
                      "SECRET_KEY": "t"})
    with app.app_context():
        u = get_db().execute("SELECT email_verified, approved FROM users").fetchone()
        assert (u[0], u[1]) == (1, 1)


def test_pages_render_both_languages(app, make_browser):
    _setup(app, make_browser)
    b = make_browser()
    for lang in ("de", "en"):
        b.get("/lang/" + lang)
        for p in ("/register", "/forgot", "/login"):
            assert b.get(p).status_code == 200
    # Admin-Seite mit offenem Antrag
    p = make_browser()
    p.register("P", "p@x.de", approve=False)
    a = make_browser()
    a.login("admin@x.de")
    for lang in ("de", "en"):
        a.get("/lang/" + lang)
        assert a.get("/admin/users").status_code == 200
