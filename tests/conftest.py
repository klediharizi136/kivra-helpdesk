import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from patchdesk import create_app  # noqa: E402
from patchdesk import auth  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.sqlite"),
        "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        "SECRET_KEY": "test",
        "DATA_DIR": str(tmp_path),
        "SETUP_WIZARD": False,
        "RATE_LIMITS": False,
    })
    auth._failures.clear()
    return app


@pytest.fixture()
def client(app):
    return app.test_client()


class Browser:
    """Kleiner Helfer: Formular-POST mit gültigem CSRF-Token."""

    def __init__(self, app):
        self.c = app.test_client()
        self.app = app

    def token(self):
        html = self.c.get("/login").get_data(as_text=True)
        return re.search(r'name="_csrf" value="([^"]+)"', html).group(1) if '_csrf' in html else None

    def post(self, url, data=None, **kw):
        with self.c.session_transaction() as s:
            tok = s.setdefault("_csrf", "tok")
        data = dict(data or {})
        data["_csrf"] = tok
        return self.c.post(url, data=data, **kw)

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def register(self, name, email, pw="secret123", lang=None, approve=True, phone="+49 170 1234567"):
        """Registriert ein Konto. Mit approve=True (Standard) wird es sofort bestätigt/freigegeben
        und angemeldet, damit bestehende Tests unverändert funktionieren."""
        if lang:
            self.c.get("/lang/" + lang)
        with self.c.session_transaction() as s:
            s["reg_t"] = 0  # Mindestdauer-Prüfung (Spam-Schutz) gilt als erfüllt
        r = self.post("/register", {"name": name, "email": email, "phone": phone, "accept": "1",
                                    "password": pw, "password2": pw})
        if approve:
            from patchdesk.db import get_db
            with self.app.app_context():
                db = get_db()
                db.execute("UPDATE users SET email_verified=1, approved=1 WHERE email=?", (email,))
                db.commit()
            if r.status_code == 200:  # Konto wartete → jetzt anmelden
                r = self.login(email, pw)
        return r

    def login(self, email, pw="secret123"):
        return self.post("/login", {"email": email, "password": pw})

    def logout(self):
        return self.post("/logout")


@pytest.fixture()
def make_browser(app):
    return lambda: Browser(app)


@pytest.fixture()
def world(app, make_browser):
    """admin (erster Benutzer), agent, zwei normale Benutzer – jeder mit eigenem Browser."""
    admin = make_browser()
    admin.register("Admin", "admin@x.de")
    # Rollen vergeben
    from patchdesk.db import get_db
    users = {}
    for key, name, role in (("agent", "Agnes Agent", "agent"), ("u1", "Uli User", "user"),
                            ("u2", "Uwe User", "user")):
        b = make_browser()
        b.register(name, key + "@x.de")
        users[key] = b
    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET role='agent' WHERE email='agent@x.de'")
        db.commit()
    users["admin"] = admin
    return users


def new_ticket(b, title="Drucker kaputt", desc="Der Drucker druckt nichts mehr aus.", prio="2", cat="1", **extra):
    data = {"title": title, "description": desc, "priority": prio, "category_id": cat}
    data.update(extra)
    return b.post("/tickets/new", data)
