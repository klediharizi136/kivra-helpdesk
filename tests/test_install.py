"""Einrichtungsassistent, Branding, E-Mail-Einstellungen."""
import io
import re

import pytest

from patchdesk import create_app
from patchdesk.db import get_db

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
       b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0"
       b"\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture()
def fresh(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.sqlite"),
                      "UPLOAD_FOLDER": str(tmp_path / "up"), "DATA_DIR": str(tmp_path),
                      "SECRET_KEY": "x", "RATE_LIMITS": False, "SETUP_WIZARD": True})
    from patchdesk import firstrun
    firstrun.ensure_code(app)
    return app


def _tok(c):
    with c.session_transaction() as s:
        return s.setdefault("_csrf", "tok")


def _form(code, **over):
    d = {"code": code, "brand_name": "Muster GmbH", "brand_color": "#2255aa", "name": "Max Chef",
         "email": "chef@muster.de", "password": "Zebra-Tisch-47", "password2": "Zebra-Tisch-47",
         "lang": "de", "legal_address": "Musterstr. 1\n10115 Berlin", "legal_email": "", "allow_registration": "1", "base_url": "http://hd.muster.local:8000",
         "smtp_host": "", "smtp_port": "587", "smtp_user": "", "mail_from": "", "smtp_starttls": "1"}
    d.update(over)
    return d


def test_everything_redirects_to_setup_until_done(fresh, tmp_path):
    c = fresh.test_client()
    for url in ("/", "/login", "/register", "/tickets"):
        r = c.get(url)
        assert r.status_code == 302 and r.headers["Location"].endswith("/setup")
    assert c.get("/healthz").status_code == 200
    assert "Ersteinrichtung" in c.get("/setup", headers={"Accept-Language": "de"}).get_data(as_text=True)
    assert (tmp_path / "setup-code.txt").exists()


def test_setup_needs_correct_code(fresh):
    c = fresh.test_client()
    r = c.post("/setup", data=dict(_form("FALSCH"), _csrf=_tok(c)))
    assert r.status_code == 200
    with fresh.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_setup_creates_admin_brand_and_locks(fresh, tmp_path):
    code = (tmp_path / "setup-code.txt").read_text().strip()
    c = fresh.test_client()
    r = c.post("/setup", data=dict(_form(code), _csrf=_tok(c)))
    assert r.status_code == 302 and r.headers["Location"].endswith("/login")
    assert not (tmp_path / "setup-code.txt").exists()
    with fresh.app_context():
        u = get_db().execute("SELECT * FROM users").fetchall()
        assert len(u) == 1 and u[0]["role"] == "admin" and u[0]["approved"] == 1
        from patchdesk import settings
        assert settings.get("brand_name") == "Muster GmbH"
        assert settings.base_url() == "http://hd.muster.local:8000"
        assert settings.registration_allowed() is True
    assert c.get("/setup").status_code == 302
    imp = c.get("/impressum").get_data(as_text=True)
    assert "Muster GmbH" in imp and "Musterstr. 1" in imp and "chef@muster.de" in imp
    assert "bitte ergänzen" not in imp and "bitte ergänzen" not in c.get("/datenschutz").get_data(as_text=True)
    assert "Eigener Server" in c.get("/datenschutz").get_data(as_text=True)
    assert "außerhalb der EU" not in c.get("/datenschutz").get_data(as_text=True)
    page = c.get("/login").get_data(as_text=True)
    assert "Muster GmbH" in page and "Patchdesk" not in page.split("<body")[1]
    css = c.get("/brand.css").get_data(as_text=True)
    assert "--signal:#2255aa" in css
    assert c.post("/login", data={"email": "chef@muster.de", "password": "Zebra-Tisch-47",
                                  "_csrf": _tok(c)}).status_code == 302


def test_setup_rejects_weak_password_and_bad_url(fresh, tmp_path):
    code = (tmp_path / "setup-code.txt").read_text().strip()
    c = fresh.test_client()
    r = c.post("/setup", data=dict(_form(code, password="12345678", password2="12345678",
                                         base_url="ftp://x"), _csrf=_tok(c)))
    assert r.status_code == 200
    with fresh.app_context():
        assert get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_branding_page_logo_and_color(world):
    a = world["admin"]
    assert a.get("/admin/branding").status_code == 200
    r = a.c.post("/admin/branding", data={"name": "Acme IT", "color": "#aa3322", "_csrf": _tok(a.c),
                                          "logo": (io.BytesIO(PNG), "logo.png")},
                 content_type="multipart/form-data")
    assert r.status_code == 302
    assert a.get("/brand/logo").data.startswith(b"\x89PNG")
    html = a.get("/").get_data(as_text=True)
    assert 'class="brand-logo"' in html and "Acme IT" in html
    css = a.get("/brand.css").get_data(as_text=True)
    assert "#aa3322" in css and "--signal-ink:#ffffff" in css
    a.post("/admin/branding", {"name": "Acme IT", "color": "#aa3322", "remove_logo": "1"})
    assert a.get("/brand/logo").status_code == 404


def test_branding_rejects_fake_image_and_bad_color(world):
    a = world["admin"]
    r = a.c.post("/admin/branding", data={"name": "X", "color": "rot", "_csrf": _tok(a.c),
                                          "logo": (io.BytesIO(b"<svg onload=alert(1)>"), "x.png")},
                 content_type="multipart/form-data")
    assert r.status_code == 200
    assert a.get("/brand/logo").status_code == 404


def test_branding_admin_only(world):
    assert world["u1"].get("/admin/branding").status_code == 403
    assert world["agent"].get("/admin/email").status_code == 403


def test_email_settings_used_for_links_and_password_kept(world, app):
    a = world["admin"]
    r = a.post("/admin/email", {"smtp_host": "mail.muster.de", "smtp_port": "25", "smtp_user": "u",
                                "smtp_password": "geheim", "mail_from": "hd@muster.de",
                                "base_url": "https://hd.muster.de/", "smtp_starttls": "1",
                                "action": "save"})
    assert r.status_code == 302
    a.post("/admin/email", {"smtp_host": "mail.muster.de", "smtp_port": "25", "smtp_user": "u",
                            "smtp_password": "", "mail_from": "hd@muster.de",
                            "base_url": "https://hd.muster.de/", "action": "save"})
    with app.app_context():
        from patchdesk import settings
        cfg = settings.mail_config()
        assert cfg["SMTP_HOST"] == "mail.muster.de" and cfg["SMTP_PASSWORD"] == "geheim"
        assert cfg["SMTP_STARTTLS"] is False and cfg["MAIL_FROM"] == "hd@muster.de"
        assert settings.base_url() == "https://hd.muster.de"
    assert "geheim" not in a.get("/admin/email").get_data(as_text=True)


def test_email_validation(world):
    r = world["admin"].post("/admin/email", {"smtp_host": "bad host!", "smtp_port": "99999",
                                             "base_url": "javascript:x", "action": "save"})
    assert r.status_code == 200


def test_brand_name_in_mail_subject(world, app):
    a = world["admin"]
    a.post("/admin/branding", {"name": "Acme IT", "color": "#f5c518"})
    from patchdesk import i18n
    with app.test_request_context("/"):
        from flask import g
        g.lang = "de"
        assert i18n.t("mail.verify.subject").startswith("Acme IT:")


def test_registration_toggle_from_admin_settings(world, make_browser):
    a = world["admin"]
    page = a.get("/admin/settings").get_data(as_text=True)
    assert 'name="allow_registration"' in page
    assert make_browser().get("/register").status_code == 200
    data = {"sla_1": "72", "sla_2": "24", "sla_3": "8", "sla_4": "4", "bh_start": "08:00",
            "bh_end": "17:00", "tz": "Europe/Berlin"}
    a.post("/admin/settings", data)  # ohne Häkchen → aus
    assert make_browser().get("/register").status_code == 404


def test_privacy_numbering_has_no_gaps(world):
    import re
    for lang in ("de", "en"):
        h = world["admin"].get("/datenschutz?lang=" + lang).get_data(as_text=True)
        nums = [int(x) for x in re.findall(r"<h2>(\d+)\. ", h)]
        assert nums == list(range(1, len(nums) + 1)) and len(nums) >= 12


def test_imprint_company_fields(world):
    a = world["admin"]
    a.post("/admin/legal", {"name": "Muster GmbH", "address": "Musterstr. 1\n10115 Berlin", "email": "a@b.de",
                            "rep": "Max Muster", "register": "AG Berlin HRB 1", "vat": "DE123456789",
                            "hosting": "", "retention": "180"})
    h = a.get("/impressum").get_data(as_text=True)
    assert "Max Muster" in h and "HRB 1" in h and "DE123456789" in h


# ---- Tickets löschen (nur Administrator) ----------------------------------
def _ticket_ids(app):
    from patchdesk.db import get_db
    with app.app_context():
        return [r[0] for r in get_db().execute("SELECT id FROM tickets ORDER BY id")]


def test_admin_can_delete_ticket_with_comments_and_attachment(world, app):
    from conftest import new_ticket
    import io, os
    u1, admin = world["u1"], world["admin"]
    new_ticket(u1, title="Weg damit")
    tid = _ticket_ids(app)[0]
    u1.c.post("/tickets/%d/comment" % tid, data={"body": "Mit Datei", "_csrf": _tok(u1.c),
              "files": (io.BytesIO(b"hallo"), "a.txt")}, content_type="multipart/form-data")
    with app.app_context():
        from patchdesk.db import get_db
        stored = [r[0] for r in get_db().execute("SELECT stored_name FROM attachments WHERE ticket_id=?", (tid,))]
    folder = app.config["UPLOAD_FOLDER"]
    assert all(os.path.exists(os.path.join(folder, n)) for n in stored)
    r = admin.post("/tickets/%d/delete" % tid)
    assert r.status_code == 302
    assert _ticket_ids(app) == []
    assert not any(os.path.exists(os.path.join(folder, n)) for n in stored)
    with app.app_context():
        from patchdesk.db import get_db
        assert get_db().execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 0
        assert get_db().execute("SELECT COUNT(*) FROM audit_log WHERE action='ticket_delete'").fetchone()[0] == 1
    assert admin.get("/tickets/%d" % tid).status_code == 404


def test_only_admin_may_delete_tickets(world, app):
    from conftest import new_ticket
    new_ticket(world["u1"])
    tid = _ticket_ids(app)[0]
    for who in ("u1", "u2", "agent"):
        assert world[who].post("/tickets/%d/delete" % tid).status_code == 403
        assert world[who].post("/tickets/bulk", {"action": "delete", "ids": str(tid)}).status_code in (403, 302)
    assert _ticket_ids(app) == [tid]


def test_delete_button_only_for_admin(world, app):
    from conftest import new_ticket
    new_ticket(world["u1"])
    tid = _ticket_ids(app)[0]
    assert "/delete" in world["admin"].get("/tickets/%d" % tid).get_data(as_text=True)
    assert "/delete" not in world["agent"].get("/tickets/%d" % tid).get_data(as_text=True)


def test_bulk_delete_and_merge_reference_cleared(world, app):
    from conftest import new_ticket
    from patchdesk.db import get_db
    new_ticket(world["u1"], title="Ticket Alpha")
    new_ticket(world["u1"], title="Ticket Beta")
    new_ticket(world["u1"], title="Ticket Gamma")
    a, b, c = _ticket_ids(app)
    with app.app_context():
        get_db().execute("UPDATE tickets SET merged_into=? WHERE id=?", (a, b))
        get_db().commit()
    r = world["admin"].post("/tickets/bulk", {"action": "delete", "ids": [a, c]})
    assert r.status_code == 302
    assert _ticket_ids(app) == [b]
    with app.app_context():
        assert get_db().execute("SELECT merged_into FROM tickets WHERE id=?", (b,)).fetchone()[0] is None


def test_icon_upload_sets_favicon_and_can_be_removed(world):
    a = world["admin"]
    r = a.c.post("/admin/branding", data={"name": "Kivra", "color": "#22c7e8", "_csrf": _tok(a.c),
                                          "icon": (io.BytesIO(PNG), "i.png")},
                 content_type="multipart/form-data")
    assert r.status_code == 302
    assert a.get("/brand/icon").data.startswith(b"\x89PNG")
    assert 'rel="icon" href="/brand/icon' in a.get("/").get_data(as_text=True)
    a.post("/admin/branding", {"name": "Kivra", "color": "#22c7e8", "remove_icon": "1"})
    assert a.get("/brand/icon").status_code == 404
    assert "favicon.svg" in a.get("/").get_data(as_text=True)
    r = a.c.post("/admin/branding", data={"name": "Kivra", "color": "#22c7e8", "_csrf": _tok(a.c),
                                          "icon": (io.BytesIO(b"GIF89a"), "i.gif")},
                 content_type="multipart/form-data")
    assert r.status_code == 200


def test_branding_form_contains_icon_field(world):
    page = world["admin"].get("/admin/branding").get_data(as_text=True)
    assert 'name="icon"' in page and 'name="logo"' in page
