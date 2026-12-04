"""Eigenen Administrator anlegen (ohne Demo-Daten):  python create_admin.py
Create your own administrator account (without demo data)."""
import getpass
import sys

from patchdesk import create_app
from patchdesk.auth import EMAIL_RE, hash_password
from patchdesk.db import get_db
from patchdesk.timeutil import now_str


def main():
    app = create_app()
    with app.app_context():
        db = get_db()
        name = input("Name / Emri: ").strip()
        email = input("E-Mail: ").strip().lower()
        if not 1 <= len(name) <= 80 or not EMAIL_RE.match(email):
            sys.exit("Ungueltiger Name oder E-Mail / Emri ose email-i nuk eshte i sakte.")
        if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            sys.exit("Diese E-Mail existiert bereits / Ky email ekziston tashme.")
        pw = getpass.getpass("Passwort / Fjalekalimi (min. 8): ")
        if len(pw) < 8 or pw != getpass.getpass("Wiederholen / Perserit: "):
            sys.exit("Passwort zu kurz oder ungleich / Fjalekalimi i shkurter ose i ndryshem.")
        db.execute("INSERT INTO users(email, name, password_hash, role, lang, created_at)"
                   " VALUES (?,?,?,?,?,?)", (email, name, hash_password(pw), "admin", "de", now_str()))
        db.commit()
        print("Administrator angelegt / Administratori u krijua:", email)


if __name__ == "__main__":
    main()
