import io
import re
from datetime import timedelta

from conftest import new_ticket

from patchdesk import i18n, services
from patchdesk.db import get_db
from patchdesk.timeutil import now_dt, to_str


# ------------------------------------------------------------ Konten / Rollen
def test_first_user_becomes_admin_second_is_user(world, app):
    with app.app_context():
        rows = get_db().execute("SELECT email, role FROM users ORDER BY id").fetchall()
    assert [(r["email"], r["role"]) for r in rows] == [
        ("admin@x.de", "admin"), ("agent@x.de", "agent"), ("u1@x.de", "user"), ("u2@x.de", "user")]


def test_login_wrong_password_and_lockout(world):
    b = world["u1"]
    b.logout()
    r = b.login("u1@x.de", "wrong")
    assert r.status_code == 200 and b"password is incorrect" in r.data or "stimmt nicht".encode() in r.data
    for _ in range(5):
        r = b.login("u1@x.de", "wrong")
    r = b.login("u1@x.de", "secret123")  # jetzt gesperrt
    assert r.status_code == 200
    assert b.get("/tickets").status_code == 302  # nicht angemeldet


def test_open_redirect_blocked(world):
    b = world["u1"]
    b.logout()
    r = b.post("/login?next=//evil.example", {"email": "u1@x.de", "password": "secret123"})
    assert r.status_code == 302 and "evil" not in r.headers["Location"]


def test_csrf_required(world):
    r = world["u1"].c.post("/tickets/new", data={"title": "x"})
    assert r.status_code == 400


# ------------------------------------------------------------------- Tickets
def test_create_ticket_and_visibility(world):
    r = new_ticket(world["u1"])
    assert r.status_code == 302 and r.headers["Location"].endswith("/tickets/1")
    assert b"PD-0001" in world["u1"].get("/tickets/1").data
    assert world["u2"].get("/tickets/1").status_code == 404      # fremdes Ticket
    assert world["agent"].get("/tickets/1").status_code == 200   # Support sieht alles
    assert b"Drucker kaputt" not in world["u2"].get("/tickets").data


def test_ticket_validation(world):
    r = new_ticket(world["u1"], title="ab", desc="kurz")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Der Titel braucht" in html and "Die Beschreibung braucht" in html


def test_user_cannot_use_staff_endpoints(world):
    new_ticket(world["u1"])
    u = world["u1"]
    assert u.post("/tickets/1/update", {"status": "closed"}).status_code == 403
    assert u.post("/tickets/1/assign-me").status_code == 403
    assert u.get("/tickets/board").status_code == 403
    assert u.get("/admin/users").status_code == 403
    assert u.post("/tickets/1/status", {"status": "in_progress"}).status_code == 403


def test_agent_updates_ticket_and_history(world, app):
    new_ticket(world["u1"], prio="2")
    a = world["agent"]
    r = a.post("/tickets/1/update", {"status": "in_progress", "priority": "4", "category_id": "3",
                                     "assignee_id": "2"})
    assert r.status_code == 302
    with app.app_context():
        t = get_db().execute("SELECT * FROM tickets WHERE id=1").fetchone()
        kinds = [e["kind"] for e in get_db().execute("SELECT kind FROM events WHERE ticket_id=1")]
    assert (t["status"], t["priority"], t["category_id"], t["assignee_id"]) == ("in_progress", 4, 3, 2)
    assert {"created", "status", "priority", "category", "assigned"} <= set(kinds)
    # SLA wurde auf Priorität „kritisch“ (4 h) neu berechnet
    created = t["created_at"]
    assert t["due_at"] == to_str(__import__("patchdesk.timeutil", fromlist=["parse"]).parse(created) + timedelta(hours=4))


def test_internal_notes_hidden_from_requester(world):
    new_ticket(world["u1"])
    world["agent"].post("/tickets/1/comment", {"body": "GEHEIME-NOTIZ", "internal": "1"})
    world["agent"].post("/tickets/1/comment", {"body": "Öffentliche Antwort"})
    page_u = world["u1"].get("/tickets/1").get_data(as_text=True)
    page_a = world["agent"].get("/tickets/1").get_data(as_text=True)
    assert "GEHEIME-NOTIZ" not in page_u and "Öffentliche Antwort" in page_u
    assert "GEHEIME-NOTIZ" in page_a


def test_user_close_reopen_and_reply_reopens_resolved(world, app):
    new_ticket(world["u1"])
    u, a = world["u1"], world["agent"]
    a.post("/tickets/1/update", {"status": "resolved"})
    u.post("/tickets/1/comment", {"body": "Es geht leider immer noch nicht."})
    with app.app_context():
        assert get_db().execute("SELECT status FROM tickets WHERE id=1").fetchone()[0] == "open"
    u.post("/tickets/1/status", {"status": "closed"})
    assert u.post("/tickets/1/comment", {"body": "noch eine Frage"}).status_code == 302
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 1  # abgelehnt
    u.post("/tickets/1/status", {"status": "open"})
    with app.app_context():
        assert get_db().execute("SELECT status FROM tickets WHERE id=1").fetchone()[0] == "open"


def test_rating_only_by_requester_once(world, app):
    new_ticket(world["u1"])
    world["agent"].post("/tickets/1/update", {"status": "resolved"})
    assert world["u1"].post("/tickets/1/rate", {"stars": "5"}).status_code == 302
    world["u1"].post("/tickets/1/rate", {"stars": "1"})
    with app.app_context():
        assert get_db().execute("SELECT rating FROM tickets WHERE id=1").fetchone()[0] == 5
    assert world["u2"].post("/tickets/1/rate", {"stars": "1"}).status_code == 404


def test_search_filter_pagination(world, app):
    for i in range(18):
        new_ticket(world["u1"], title=f"Ticket Nummer {i:02d}", prio=str(1 + i % 4))
    a = world["agent"]
    html = a.get("/tickets?q=Nummer 07").get_data(as_text=True)
    assert "Ticket Nummer 07" in html and "Ticket Nummer 08" not in html
    assert "Ticket Nummer 17" in a.get("/tickets?sort=id").get_data(as_text=True)
    assert "Seite 1 von 2" in a.get("/tickets").get_data(as_text=True)
    assert a.get("/tickets?page=999").status_code == 200
    assert a.get("/tickets?q=%25").status_code == 200  # Wildcards werden escaped
    html = a.get("/tickets?priority=4&per=1").get_data(as_text=True)
    assert html.count("PD-00") >= 1


def test_sla_overdue_alert_once(world, app):
    new_ticket(world["u1"], prio="4")
    with app.app_context():
        later = to_str(now_dt() + timedelta(hours=5))
        assert services.check_sla(now=later) == 1
        assert services.check_sla(now=later) == 0  # nur einmal
        n = get_db().execute("SELECT COUNT(*) FROM notifications WHERE key='sla'").fetchone()[0]
        assert n >= 1


def test_waiting_pauses_sla(app):
    from patchdesk.sla import sla_info
    past = to_str(now_dt() - timedelta(hours=3))
    assert sla_info({"status": "waiting", "due_at": past})["state"] == "paused"
    assert sla_info({"status": "open", "due_at": past})["state"] == "overdue"


# -------------------------------------------------------------------- Anhänge
def test_attachments(world, app):
    u = world["u1"]
    data = {"title": "Mit Anhang", "description": "Siehe Screenshot im Anhang bitte.", "priority": "2",
            "category_id": "1", "files": [(io.BytesIO(b"hello"), "Log Datei.txt"),
                                          (io.BytesIO(b"MZ"), "virus.exe")]}
    with u.c.session_transaction() as s:
        data["_csrf"] = s.setdefault("_csrf", "tok")
    r = u.c.post("/tickets/new", data=data, content_type="multipart/form-data", follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Log_Datei.txt" in html and "Dateityp nicht erlaubt" in html
    dl = u.get("/tickets/attachment/1")
    assert dl.status_code == 200 and dl.data == b"hello"
    assert "attachment" in dl.headers["Content-Disposition"]
    assert world["u2"].get("/tickets/attachment/1").status_code == 404


# ------------------------------------------------------------ Sprache / Export
def test_language_switch_and_defaults(world):
    b = world["u1"]
    de = b.get("/").get_data(as_text=True)
    assert '<html lang="de">' in de and "Neues Ticket" in de
    b.get("/lang/en")
    en = b.get("/").get_data(as_text=True)
    assert '<html lang="en">' in en and "New ticket" in en


def test_accept_language_header(client):
    r = client.get("/login", headers={"Accept-Language": "en-US,en;q=0.9"})
    assert 'lang="en"' in r.get_data(as_text=True)
    r = client.get("/login", headers={"Accept-Language": "sq"})
    assert 'lang="de"' in r.get_data(as_text=True)


def test_i18n_complete_and_templates_covered(app):
    assert set(i18n.T["de"]) == set(i18n.T["en"])
    import patchdesk, pathlib
    root = pathlib.Path(patchdesk.__file__).parent
    used = set()
    for p in list(root.glob("*.py")) + list((root / "templates").glob("*.html")):
        used |= set(re.findall(r"\bt\('([a-z0-9_.]+)'[,)]", p.read_text(encoding="utf8")))
    used |= set(re.findall(r"""\bt\("([a-z0-9_.]+)"[,)]""", "".join(
        p.read_text(encoding="utf8") for p in root.glob("*.py"))))
    missing = {k for k in used if k not in i18n.T["de"]}
    assert not missing, missing


def test_csv_export_escapes_formulas(world):
    new_ticket(world["u1"], title="=HYPERLINK(\"http://x\")")
    a = world["agent"]
    r = a.get("/tickets/export.csv?status=all")
    text = r.get_data(as_text=True)
    assert text.startswith("﻿") and ";" in text.splitlines()[0]
    assert "'=HYPERLINK" in text
    world["agent"].get("/lang/en")
    assert "," in world["agent"].get("/tickets/export.csv").get_data(as_text=True).splitlines()[0]


# ------------------------------------------------------- Verwaltung / API / Misc
def test_admin_can_manage_users_not_self(world, app):
    ad = world["admin"]
    assert ad.get("/admin/users").status_code == 200
    ad.post("/admin/users/3", {"role": "agent", "active": "1"})
    ad.post("/admin/users/1", {"role": "user"})  # Selbst-Herabstufung wird ignoriert
    with app.app_context():
        roles = {r["id"]: (r["role"], r["active"]) for r in get_db().execute("SELECT * FROM users")}
    assert roles[3] == ("agent", 1) and roles[1] == ("admin", 1)
    ad.post("/admin/users/4", {"role": "user"})  # active fehlt -> deaktiviert
    assert world["u2"].get("/tickets").status_code == 302


def test_admin_adds_user_and_category(world, app):
    ad = world["admin"]
    r = ad.post("/admin/users/new", {"name": "Neu", "email": "neu@x.de", "role": "agent", "password": "abcdefgh"})
    assert r.status_code == 302
    ad.post("/admin/categories", {"name_de": "Telefonie", "name_en": "Telephony"})
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM categories WHERE name_en='Telephony'").fetchone()[0] == 1


def test_api_requires_login_and_scopes(world):
    assert world["u1"].c.__class__  # noqa
    anon = world["u1"].c.application.test_client()
    assert anon.get("/api/stats").status_code == 401
    new_ticket(world["u1"])
    new_ticket(world["u2"], title="Anderes Ticket")
    j = world["u1"].get("/api/tickets").get_json()
    assert j["total"] == 1 and j["items"][0]["number"] == "PD-0001"
    assert world["agent"].get("/api/tickets").get_json()["total"] == 2
    assert world["agent"].get("/api/stats").get_json()["total"] == 2


def test_notifications_and_outbox(world, app):
    new_ticket(world["u1"])
    world["agent"].post("/tickets/1/update", {"status": "in_progress"})
    page = world["u1"].get("/notifications").get_data(as_text=True)
    assert "PD-0001" in page
    world["u1"].post("/notifications/read-all")
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM notifications WHERE user_id=3 AND read=0").fetchone()[0] == 0
        assert get_db().execute("SELECT COUNT(*) FROM outbox").fetchone()[0] >= 1
    assert world["admin"].get("/admin/outbox").status_code == 200


def test_board_and_dashboard_render_for_all_roles(world):
    new_ticket(world["u1"])
    for key in ("admin", "agent", "u1"):
        assert world[key].get("/").status_code == 200
    assert world["agent"].get("/tickets/board").status_code == 200
    r = world["agent"].post("/tickets/1/status", {"status": "waiting"},
                            headers={"X-Requested-With": "fetch"})
    assert r.get_json() == {"ok": True, "changed": True, "status": "waiting"}


def test_security_headers_and_error_pages(client):
    r = client.get("/login")
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]
    assert "'unsafe-inline'" not in r.headers["Content-Security-Policy"]
    assert client.get("/gibt-es-nicht").status_code == 404
    assert client.get("/healthz").get_json() == {"status": "ok"}


def test_profile_and_password_change(world):
    u = world["u1"]
    assert u.post("/profile", {"action": "password", "current": "falsch", "new": "neuespasswort",
                               "new2": "neuespasswort"}).status_code == 200
    u.post("/profile", {"action": "password", "current": "secret123", "new": "neuespasswort",
                        "new2": "neuespasswort"})
    u.logout()
    assert u.login("u1@x.de", "neuespasswort").status_code == 302
