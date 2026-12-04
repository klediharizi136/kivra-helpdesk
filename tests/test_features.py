import io
import json
import re
import sqlite3
from pathlib import Path

import pytest

from patchdesk import i18n, totp
from patchdesk.db import get_db
from conftest import new_ticket

ROOT = Path(__file__).resolve().parent.parent


def _ids(app):
    with app.app_context():
        db = get_db()
        return {r["email"].split("@")[0]: r["id"] for r in db.execute("SELECT id, email FROM users")}


def _seeded(app):
    from patchdesk.seed import run
    with app.app_context():
        run()


@pytest.fixture()
def demo(app, make_browser):
    _seeded(app)
    out = {}
    for key in ("admin", "mara", "lena"):
        b = make_browser()
        r = b.login(key + "@patchdesk.local", "Patchdesk!2026")
        assert r.status_code == 302
        out[key] = b
    return out


def test_i18n_keys_complete():
    de, en = i18n.T["de"], i18n.T["en"]
    assert set(de) == set(en)
    pat = re.compile(r"""\bt\(\s*['"]([a-z0-9_]+\.[a-z0-9_.]+)['"]""")
    missing = set()
    for f in list((ROOT / "patchdesk").glob("*.py")) + list((ROOT / "patchdesk/templates").glob("*.html")):
        for k in pat.findall(f.read_text(encoding="utf-8")):
            if k not in de and not k.endswith('.') and k != 'tags.c':
                missing.add((f.name, k))
    assert not missing, missing
    # dynamische Schlüssel
    from patchdesk import assets
    for k in assets.KINDS:
        assert "asset.kind." + k in de
    for s in assets.STATUSES:
        assert "asset.status." + s in de
    for i in range(1, 7):
        assert "tags.c%d" % i in de
    for i in range(1, 8):
        assert "day.%d" % i in de
    for k in ("team", "tag_add", "tag_remove", "merged", "merged_in", "asset_link", "asset_unlink"):
        assert "ev." + k in de


@pytest.mark.parametrize("lang", ["de", "en"])
def test_all_pages_render(demo, lang):
    pages_staff = ["/", "/tickets", "/tickets/board", "/kb", "/kb/new", "/kb/1", "/assets", "/assets/new",
                   "/assets/1", "/assets/1/edit", "/reports", "/tools/canned", "/tools/tags",
                   "/profile", "/notifications", "/tickets/1", "/tickets/new",
                   "/tickets?team=mine&tag=1", "/kb/suggest?q=vpn"]
    for role, pages in (("admin", pages_staff + ["/admin/users", "/admin/teams", "/admin/categories",
                                                 "/admin/settings", "/admin/audit", "/admin/outbox",
                                                 "/reports?from=2026-01-01&to=2026-12-31",
                                                 "/admin/audit.csv"]),
                        ("mara", pages_staff), ("lena", ["/", "/tickets", "/kb", "/kb/1", "/profile",
                                                         "/tickets/new", "/notifications"])):
        b = demo[role]
        b.get("/lang/" + lang)
        for p in pages:
            r = b.get(p)
            assert r.status_code == 200, (role, p, r.status_code)


def test_user_cannot_use_staff_pages(demo):
    b = demo["lena"]
    for p in ("/assets", "/reports", "/tools/canned", "/tools/tags", "/admin/teams", "/admin/audit",
              "/admin/settings", "/kb/new", "/assets/new"):
        assert b.get(p).status_code in (403, 404), p
    assert b.post("/tickets/bulk", {"ids": "1", "action": "status", "value": "closed"}).status_code in (403, 404)
    assert b.post("/tickets/1/merge", {"target": "PD-0002"}).status_code in (403, 404)


def test_agent_cannot_use_admin_pages(demo):
    b = demo["mara"]
    for p in ("/admin/teams", "/admin/audit", "/admin/settings", "/admin/users"):
        assert b.get(p).status_code in (403, 404), p


def test_kb_draft_hidden_and_markup_safe(demo, app):
    admin, lena = demo["admin"], demo["lena"]
    r = admin.post("/kb/new", {"title": "XSS Test", "lang": "de", "published": "1",
                               "body": "<script>alert(1)</script> [x](javascript:alert(1)) **fett** [ok](https://example.com)"})
    assert r.status_code == 302
    aid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    html = lena.get("/kb/%d" % aid).get_data(as_text=True)
    assert "<script>alert(1)" not in html
    assert 'href="javascript' not in html
    assert "<strong>fett</strong>" in html
    assert 'href="https://example.com"' in html
    with app.app_context():
        draft = get_db().execute("SELECT id FROM articles WHERE published=0").fetchone()["id"]
    assert lena.get("/kb/%d" % draft).status_code == 404
    assert "Entwurf: WLAN" not in lena.get("/kb?lang=all").get_data(as_text=True)


def test_kb_suggest_json(demo):
    data = demo["lena"].get("/kb/suggest?q=vpn+fehler").get_json()
    assert any("VPN" in a["title"] for a in data)
    assert demo["lena"].get("/kb/suggest?q=ab").get_json() == []


def test_totp_vectors():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
    assert totp.hotp(secret, 1) == "287082"
    assert totp.hotp(secret, 0) == "755224"


def test_2fa_login_flow(demo, app, make_browser):
    b = demo["lena"]
    html = b.get("/profile/2fa").get_data(as_text=True)
    with app.app_context():
        secret = get_db().execute("SELECT totp_secret FROM users WHERE email='lena@patchdesk.local'").fetchone()[0]
    code = totp.totp_now(secret)
    r = b.post("/profile/2fa", {"code": code})
    assert r.status_code == 200
    codes = re.findall(r"<code>([A-Z0-9-]{6,})</code>", r.get_data(as_text=True))
    assert len(codes) >= 8
    b2 = make_browser()
    r = b2.login("lena@patchdesk.local", "Patchdesk!2026")
    assert r.status_code == 302 and "/login/2fa" in r.headers["Location"]
    assert b2.get("/tickets").status_code in (302, 401, 403)   # noch nicht angemeldet
    r = b2.post("/login/2fa", {"code": "000000"})
    assert r.status_code in (200, 400, 401)
    assert b2.get("/tickets").status_code == 302
    # Replay desselben Codes (schon eingelöst) muss scheitern
    r = b2.post("/login/2fa", {"code": code})
    assert b2.get("/tickets").status_code == 302
    # Wiederherstellungscode funktioniert einmal
    r = b2.post("/login/2fa", {"code": codes[0]})
    assert r.status_code == 302
    assert b2.get("/tickets").status_code == 200
    b3 = make_browser()
    b3.login("lena@patchdesk.local", "Patchdesk!2026")
    b3.post("/login/2fa", {"code": codes[0]})
    assert b3.get("/tickets").status_code == 302
    # Admin kann zurücksetzen
    uid = _ids(app)["lena"]
    assert demo["admin"].post("/admin/users/%d/reset-2fa" % uid).status_code == 302
    b4 = make_browser()
    r = b4.login("lena@patchdesk.local", "Patchdesk!2026")
    assert "/login/2fa" not in r.headers["Location"]


def test_audit_entries(demo, app):
    with app.app_context():
        n = get_db().execute("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'login%'").fetchone()[0]
    assert n >= 3
    html = demo["admin"].get("/admin/audit?action=login").get_data(as_text=True)
    assert "audit" in html.lower()
    csv = demo["admin"].get("/admin/audit.csv").get_data(as_text=True)
    assert "login" in csv


def test_tags_bulk_merge_assets(demo, app):
    mara, admin, lena = demo["mara"], demo["admin"], demo["lena"]
    r = mara.post("/tickets/4/tags", {"name": "Neu, Test"})
    assert r.status_code == 302
    with app.app_context():
        names = {x[0] for x in get_db().execute(
            "SELECT g.name FROM tags g JOIN ticket_tags tt ON tt.tag_id=g.id WHERE tt.ticket_id=4")}
    assert {"neu", "test"} <= {n.lower() for n in names}
    # Sammelaktion
    r = mara.post("/tickets/bulk", {"ids": ["4", "7"], "action": "priority", "value": "4"})
    assert r.status_code == 302
    with app.app_context():
        pr = [x[0] for x in get_db().execute("SELECT priority FROM tickets WHERE id IN (4,7)")]
    assert pr == [4, 4]
    # Zusammenführen: Tickets 1 und 4 gehören beide Lena
    r = mara.post("/tickets/4/merge", {"target": "PD-0001"})
    assert r.status_code == 302
    with app.app_context():
        row = get_db().execute("SELECT merged_into, status FROM tickets WHERE id=4").fetchone()
    assert row["merged_into"] == 1 and row["status"] == "closed"
    # anderer Melder -> abgelehnt
    r = mara.post("/tickets/7/merge", {"target": "PD-0001"})
    with app.app_context():
        assert get_db().execute("SELECT merged_into FROM tickets WHERE id=7").fetchone()[0] is None
    # Asset anlegen / ändern / Rechte
    r = mara.post("/assets/new", {"name": "Test-PC", "kind": "desktop", "status": "in_use"})
    assert r.status_code == 302
    aid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    assert mara.post("/assets/%d/delete" % aid).status_code in (403, 404)
    assert admin.post("/assets/%d/delete" % aid).status_code == 302
    bad = mara.post("/assets/new", {"name": "", "kind": "x", "status": "y", "expires_at": "2026-13-45"})
    assert bad.status_code == 200
    csv = mara.get("/assets/export.csv").get_data(as_text=True)
    assert "IT-0001" in csv


def test_canned_permissions(demo):
    mara, admin = demo["mara"], demo["admin"]
    r = mara.post("/tools/canned", {"title": "Privat", "body": "Hallo {name}"})
    assert r.status_code == 302
    r = mara.post("/tools/canned", {"title": "", "body": ""})
    assert r.status_code == 400
    html = demo["mara"].get("/tickets/1").get_data(as_text=True)
    assert "data-text" in html and "Hallo Lena" in html


def test_reports_numbers_and_exports(demo):
    mara = demo["mara"]
    from datetime import date, timedelta
    q = "from=%s&to=%s" % (date.today() - timedelta(days=60), date.today())
    html = mara.get("/reports?" + q).get_data(as_text=True)
    assert "kpis" in html
    csv = mara.get("/reports/export.csv?" + q)
    assert csv.status_code == 200 and b"PD-0001" in csv.data
    head = csv.data.decode("utf-8-sig").splitlines()[0]
    assert "report." not in head
    x = mara.get("/reports/export.xlsx?" + q)
    assert x.status_code == 200 and x.data[:2] == b"PK"
    try:
        import openpyxl
    except ImportError:
        return
    wb = openpyxl.load_workbook(io.BytesIO(x.data))
    assert wb.active.max_row > 1


def test_settings_sla_and_hours(demo, app):
    admin = demo["admin"]
    r = admin.post("/admin/settings", {"sla_1": "100", "sla_2": "30", "sla_3": "10", "sla_4": "2",
                                       "bh_enabled": "1", "bh_start": "08:00", "bh_end": "17:00",
                                       "bh_days": ["1", "2", "3", "4", "5"], "tz": "Europe/Berlin",
                                       "holidays": "2026-12-25", "recompute": "1"})
    assert r.status_code == 302
    with app.app_context():
        from patchdesk import settings
        assert settings.sla_hours(4) == 2
    bad = admin.post("/admin/settings", {"sla_1": "x", "sla_2": "30", "sla_3": "10", "sla_4": "2",
                                         "bh_start": "18:00", "bh_end": "09:00", "tz": "Europe/Berlin"})
    assert bad.status_code == 200


def test_teams_routing_and_telegram(demo, app, make_browser):
    admin = demo["admin"]
    uid = _ids(app)["mara"]
    r = admin.post("/admin/teams", {"name": "Hotline", "telegram_chat_id": "123456789", "members": [str(uid)]})
    assert r.status_code == 302
    bad = admin.post("/admin/teams", {"name": "X", "telegram_chat_id": "abc"})
    assert bad.status_code == 400
    with app.app_context():
        tid = get_db().execute("SELECT id FROM teams WHERE name='Hotline'").fetchone()[0]
        cid = get_db().execute("SELECT id FROM categories LIMIT 1").fetchone()[0]
    admin.post("/admin/categories", {"id": str(cid), "name_de": "Hardware", "name_en": "Hardware",
                                      "active": "1", "team_id": str(tid)})
    app.config["TELEGRAM_TOKEN"] = "x"
    lena = demo["lena"]
    new_ticket(lena, title="Routing Test", cat=str(cid))
    with app.app_context():
        row = get_db().execute("SELECT team_id FROM tickets ORDER BY id DESC LIMIT 1").fetchone()
    assert row["team_id"] == tid
    assert any(m[0] == "123456789" for m in app.config.get("TELEGRAM_OUTBOX", []))


def test_migration_from_v1(tmp_path):
    from patchdesk import create_app
    dbf = tmp_path / "old.sqlite"
    con = sqlite3.connect(dbf)
    con.executescript((ROOT / "tests/fixtures/schema_v1.sql").read_text(encoding="utf-8"))
    con.execute("INSERT INTO users(email,name,password_hash,role,lang,created_at)"
                " VALUES ('a@x.de','A','x','admin','de','2026-01-01 00:00:00')")
    con.commit()
    con.close()
    app = create_app({"TESTING": True, "DATABASE": str(dbf), "UPLOAD_FOLDER": str(tmp_path / "u"),
                      "SECRET_KEY": "t"})
    with app.app_context():
        db = get_db()
        cols = {r[1] for r in db.execute("PRAGMA table_info(tickets)")}
        assert {"team_id", "merged_into", "first_response_at"} <= cols
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        db.execute("SELECT * FROM audit_log").fetchall()
