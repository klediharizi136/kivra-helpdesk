import io
import json
import re
import zipfile

from patchdesk import auth, gdpr, legal
from patchdesk.db import get_db
from conftest import new_ticket


def _setup(make_browser):
    admin = make_browser()
    admin.register("Admin", "admin@x.de")
    return admin


def test_legal_version_constants_match():
    assert auth.LEGAL_VERSION == legal.LEGAL_VERSION


def test_legal_pages_public_and_languages(app, make_browser):
    b = make_browser()
    for lang in ("de", "en"):
        b.get("/lang/" + lang)
        for p in ("/impressum", "/datenschutz", "/nutzungsbedingungen"):
            r = b.get(p)
            assert r.status_code == 200, p
    html = b.get("/impressum").get_data(as_text=True)
    assert "please fill in" in html            # noch keine Betreiberdaten


def test_admin_fills_legal_and_pages_show_data(app, make_browser):
    admin = _setup(make_browser)
    assert "legal" in admin.get("/").get_data(as_text=True).lower()   # Hinweis-Banner
    r = admin.post("/admin/legal", {"name": "Max Muster", "address": "Musterstr. 1\n12345 Berlin",
                                    "email": "kontakt@example.com", "phone": "", "hosting": "",
                                    "retention": "90"})
    assert r.status_code == 302
    html = make_browser().get("/impressum").get_data(as_text=True)
    assert "Max Muster" in html and "12345 Berlin" in html
    priv = make_browser().get("/datenschutz").get_data(as_text=True)
    assert "90" in priv and "PythonAnywhere" in priv
    sec = make_browser().get("/.well-known/security.txt")
    assert sec.status_code == 200 and b"kontakt@example.com" in sec.data
    bad = admin.post("/admin/legal", {"name": "", "address": "x", "email": "nope", "retention": "5"})
    assert bad.status_code == 200
    # Normale Nutzer dürfen die Seite nicht bearbeiten
    u = make_browser()
    u.register("U", "u@x.de")
    assert u.get("/admin/legal").status_code in (403, 404)


def test_security_txt_404_without_contact(app, make_browser):
    assert make_browser().get("/.well-known/security.txt").status_code == 404


def test_registration_needs_consent_and_stores_it(app, make_browser):
    _setup(make_browser)
    b = make_browser()
    with b.c.session_transaction() as s:
        s["reg_t"] = 0
    data = {"name": "Neu", "email": "neu@x.de", "phone": "+49 170 1234567",
            "password": "secret123x", "password2": "secret123x"}
    r = b.post("/register", data)
    assert r.status_code == 200
    with app.app_context():
        assert get_db().execute("SELECT 1 FROM users WHERE email='neu@x.de'").fetchone() is None
    r = b.post("/register", dict(data, accept="1"))
    with app.app_context():
        u = get_db().execute("SELECT consent_at, consent_version FROM users WHERE email='neu@x.de'").fetchone()
    assert u["consent_at"] and u["consent_version"] == legal.LEGAL_VERSION


def test_spam_honeypot_and_speed_and_rate(app, make_browser):
    _setup(make_browser)
    data = {"name": "Bot", "email": "bot@x.de", "phone": "+49 170 1234567", "accept": "1",
            "password": "secret123x", "password2": "secret123x"}
    b = make_browser()
    with b.c.session_transaction() as s:
        s["reg_t"] = 0
    b.post("/register", dict(data, website="http://spam"))          # Honigtopf
    b2 = make_browser()
    b2.get("/register")
    b2.post("/register", data)                                       # zu schnell
    with app.app_context():
        assert get_db().execute("SELECT 1 FROM users WHERE email='bot@x.de'").fetchone() is None
    # Limit je IP
    app.config["RATE_LIMITS"] = True
    auth._rate_hits.clear()
    for i in range(7):
        c = make_browser()
        with c.c.session_transaction() as s:
            s["reg_t"] = 0
        c.post("/register", dict(data, email="r%d@x.de" % i))
    with app.app_context():
        n = get_db().execute("SELECT COUNT(*) FROM users WHERE email LIKE 'r%@x.de'").fetchone()[0]
    assert n == 5


def test_weak_passwords_rejected(app, make_browser):
    _setup(make_browser)
    assert auth.weak_password("password") and auth.weak_password("aaaaaaaa")
    assert auth.weak_password("neu@x.de", "neu@x.de") and not auth.weak_password("Kx9#vLq2zP")
    b = make_browser()
    with b.c.session_transaction() as s:
        s["reg_t"] = 0
    r = b.post("/register", {"name": "N", "email": "n@x.de", "phone": "+49 170 1234567", "accept": "1",
                             "password": "password", "password2": "password"})
    assert r.status_code == 200
    with app.app_context():
        assert get_db().execute("SELECT 1 FROM users WHERE email='n@x.de'").fetchone() is None


def test_export_own_data(app, make_browser):
    _setup(make_browser)
    u = make_browser()
    u.register("Uli", "uli@x.de")
    new_ticket(u, title="Mein Problem")
    r = u.get("/profile/export")
    assert r.status_code == 200 and r.mimetype == "application/json"
    data = json.loads(r.data)
    assert data["profile"]["email"] == "uli@x.de"
    assert any(t["title"] == "Mein Problem" for t in data["tickets_created"])
    assert "password_hash" not in r.get_data(as_text=True)
    assert make_browser().get("/profile/export").status_code == 302   # nicht angemeldet


def test_delete_account_anonymizes(app, make_browser):
    admin = _setup(make_browser)
    u = make_browser()
    u.register("Uli User", "uli@x.de")
    new_ticket(u, title="Altes Ticket")
    assert u.post("/profile/delete", {"password": "falsch", "confirm": "1"}).status_code == 302
    with app.app_context():
        assert get_db().execute("SELECT active FROM users WHERE email='uli@x.de'").fetchone()[0] == 1
    assert u.post("/profile/delete", {"password": "secret123"}).status_code == 302   # ohne Bestätigung
    with app.app_context():
        assert get_db().execute("SELECT active FROM users WHERE email='uli@x.de'").fetchone()[0] == 1
    assert u.post("/profile/delete", {"password": "secret123", "confirm": "1"}).status_code == 302
    with app.app_context():
        db = get_db()
        row = db.execute("SELECT * FROM users WHERE name=?", (gdpr.DELETED_NAME,)).fetchone()
        assert row and row["email"].endswith("@deleted.invalid") and row["phone"] is None and not row["active"]
        assert db.execute("SELECT 1 FROM users WHERE email='uli@x.de'").fetchone() is None
        assert db.execute("SELECT 1 FROM tickets WHERE title='Altes Ticket'").fetchone()   # bleibt
        assert not db.execute("SELECT 1 FROM audit_log WHERE details LIKE '%uli@x.de%'").fetchone()
    assert make_browser().login("uli@x.de").status_code == 200       # Anmeldung nicht mehr möglich


def test_last_admin_cannot_be_removed(app, make_browser):
    admin = _setup(make_browser)
    r = admin.post("/profile/delete", {"password": "secret123", "confirm": "1"})
    assert r.status_code == 302
    with app.app_context():
        assert get_db().execute("SELECT active FROM users WHERE email='admin@x.de'").fetchone()[0] == 1
    with app.app_context():
        aid = get_db().execute("SELECT id FROM users WHERE email='admin@x.de'").fetchone()[0]
    admin.post("/admin/users/%d/anonymize" % aid)
    with app.app_context():
        assert get_db().execute("SELECT active FROM users WHERE id=?", (aid,)).fetchone()[0] == 1


def test_admin_can_anonymize_user(app, make_browser):
    admin = _setup(make_browser)
    u = make_browser()
    u.register("Uli", "uli@x.de")
    with app.app_context():
        uid = get_db().execute("SELECT id FROM users WHERE email='uli@x.de'").fetchone()[0]
    assert u.post("/admin/users/%d/anonymize" % uid).status_code in (403, 404)
    assert admin.post("/admin/users/%d/anonymize" % uid).status_code == 302
    with app.app_context():  # ohne Verknüpfungen: Konto ist ganz entfernt
        assert get_db().execute("SELECT id FROM users WHERE id=?", (uid,)).fetchone() is None
    assert "uli@x.de" not in admin.get("/admin/users").get_data(as_text=True)


def test_admin_delete_user_with_tickets_keeps_tickets_hidden(app, make_browser):
    admin = _setup(make_browser)
    u = make_browser()
    u.register("Uli", "uli@x.de")
    with app.app_context():
        db = get_db()
        uid = db.execute("SELECT id FROM users WHERE email='uli@x.de'").fetchone()[0]
        db.execute("INSERT INTO tickets(title, description, requester_id, status, priority, created_at,"
                   " updated_at) VALUES ('T','d',?,'open',2,'2026-01-01 00:00:00','2026-01-01 00:00:00')", (uid,))
        db.commit()
    assert admin.post("/admin/users/%d/anonymize" % uid).status_code == 302
    with app.app_context():
        row = get_db().execute("SELECT name, email FROM users WHERE id=?", (uid,)).fetchone()
        assert row["name"] == gdpr.DELETED_NAME and row["email"].endswith("@deleted.invalid")
        assert get_db().execute("SELECT COUNT(*) FROM tickets WHERE requester_id=?", (uid,)).fetchone()[0] == 1
    page = admin.get("/admin/users").get_data(as_text=True)
    assert "deleted.invalid" not in page and "Uli" not in page


def test_cleanup_removes_old_data(app, make_browser):
    _setup(make_browser)
    with app.app_context():
        db = get_db()
        db.execute("INSERT INTO audit_log(user_name, action, created_at) VALUES ('x','old','2000-01-01 00:00:00')")
        db.execute("INSERT INTO outbox(to_email, subject, body, status, created_at)"
                   " VALUES ('a@b.c','s','b','logged','2000-01-01 00:00:00')")
        db.execute("INSERT INTO users(email,name,password_hash,role,lang,email_verified,approved,created_at)"
                   " VALUES ('stale@x.de','S','x','user','de',0,0,'2000-01-01 00:00:00')")
        db.commit()
        n = gdpr.cleanup(force=True)
        assert n["audit"] >= 1 and n["outbox"] >= 1 and n["registrations"] == 1
        assert db.execute("SELECT 1 FROM audit_log WHERE action='old'").fetchone() is None
        assert db.execute("SELECT 1 FROM users WHERE email='stale@x.de'").fetchone() is None
        assert db.execute("SELECT 1 FROM users WHERE email='admin@x.de'").fetchone()


def test_backup_zip_contains_db(app, make_browser):
    admin = _setup(make_browser)
    r = admin.post("/admin/backup")
    assert r.status_code == 200 and r.mimetype == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.data))
    assert "instance/patchdesk.sqlite" in z.namelist()
    assert z.read("instance/patchdesk.sqlite")[:15] == b"SQLite format 3"
    u = make_browser()
    u.register("U", "u@x.de")
    assert u.post("/admin/backup").status_code in (403, 404)


def test_2fa_enforced_for_staff_when_enabled(app, make_browser):
    admin = _setup(make_browser)
    agent = make_browser()
    agent.register("Agnes", "agent@x.de")
    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET role='agent' WHERE email='agent@x.de'")
        db.commit()
    assert agent.get("/tickets").status_code == 200
    from patchdesk import settings
    with app.app_context():
        settings.set_many({"require_2fa_staff": "1"})
    r = agent.get("/tickets")
    assert r.status_code == 302 and "/profile/2fa" in r.headers["Location"]
    assert agent.get("/profile/2fa").status_code == 200
    assert agent.get("/datenschutz").status_code == 200
    u = make_browser()
    u.register("Uli", "uli@x.de")
    assert u.get("/tickets").status_code == 200                    # normale Nutzer nicht betroffen


def test_headers_robots_manifest(app, make_browser):
    b = make_browser()
    assert b"Disallow: /" in b.get("/robots.txt").data
    m = b.get("/manifest.webmanifest").get_json()
    assert m["name"] == "Patchdesk" and len(m["icons"]) == 2
    r = b.get("/login")
    assert "Permissions-Policy" in r.headers
    assert b.get("/static/icon-192.png").status_code == 200
