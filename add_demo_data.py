"""Zusätzliche Demo-Tickets zu einer BESTEHENDEN Datenbank hinzufügen (löscht nichts).
    python add_demo_data.py
Legt Demo-Benutzer (Zufallspasswort, nur zur Anzeige) an, falls sie fehlen, und ergänzt Tickets in
allen Status/Prioritäten/Kategorien sowie Teams, Tags, Textbausteine, Wissensartikel und Inventar,
sofern diese Bereiche noch leer sind. Mehrfaches Ausführen erzeugt keine Dubletten."""
import secrets
from datetime import timedelta

from patchdesk import create_app, services
from patchdesk import seed as S
from patchdesk.auth import hash_password
from patchdesk.db import get_db
from patchdesk.timeutil import now_dt, to_str

EXTRA = [  # wie S.TICKETS
    ("Server-Raum: Klimaanlage meldet Fehler",
     "Die Klimaanlage im Serverraum zeigt Fehlercode E4 und die Temperatur steigt langsam an.",
     6, 4, "tom", "open", 0.1, None, None, None, None, None),
    ("Drucker-Warteschlange hängt bei allen",
     "Seit dem Morgen bleiben alle Druckaufträge in der Warteschlange stehen. Neustart des Spoolers half nur kurz.",
     5, 1, "lena", "in_progress", 0.5, "jonas", None, None,
     "Wir haben den Druckserver neu gestartet und beobachten die Warteschlange. Bitte melden, falls es wieder auftritt.", None),
    ("Neue Firewall-Regel für Cloud-Dienst",
     "Für das neue CRM muss ausgehender Verkehr zu mehreren Domains freigegeben werden. Liste im Anhang folgt.",
     2, 2, "sara", "waiting", 6, "mara", None, None,
     "Bitte schicken Sie uns die vollständige Domainliste, dann können wir die Regel prüfen und einrichten.", None),
    ("Internet im Gästenetz extrem langsam",
     "Besucher berichten, dass das Gäste-WLAN kaum nutzbar ist. Heute Nachmittag ist ein Kundentermin.",
     2, 4, "tom", "waiting", 2, "jonas", None, None,
     "Wir haben die Bandbreite begrenzt getestet. Ist ein Kundentermin mit vielen Geräten geplant? Dann erweitern wir den Zugang.", None),
    ("Schulung: Zwei-Faktor-Anmeldung erklären",
     "Mehrere Kollegen wissen nicht, wie die neue Zwei-Faktor-Anmeldung funktioniert. Bitte eine kurze Einweisung.",
     3, 3, "sara", "closed", 18, "mara", 12, 5,
     "Die Einweisung hat stattgefunden, die Anleitung liegt in der Wissensdatenbank.", None),
    ("Ausfall des Ticketsystems bei Wartung",
     "Während der geplanten Wartung am Wochenende war die Anwendung zeitweise nicht erreichbar.",
     6, 4, "lena", "closed", 25, "jonas", 6, 4,
     "Die Wartung wurde abgeschlossen. Künftig kündigen wir Wartungsfenster früher an.", "Danke für die Info."),
    ("Maus funktioniert nur sporadisch",
     "Die kabellose Maus reagiert manchmal nicht. Batterien wurden bereits gewechselt.",
     0, 2, "tom", "waiting", 3, "mara", None, None,
     "Bitte testen Sie die Maus an einem anderen USB-Anschluss, wir senden Ihnen sonst Ersatz.", None),
    ("Bitte Telefon-Weiterleitung einrichten",
     "Für die Urlaubswoche soll mein Telefon auf die Kollegin Klein weitergeleitet werden.",
     6, 1, "lena", "resolved", 4, "jonas", 2, 5,
     "Die Weiterleitung ist eingerichtet und endet automatisch am Freitag.", "Perfekt, danke!"),
]


def main():
    app = create_app()
    with app.app_context():
        db = get_db()
        now = now_dt()
        ts = to_str(now)
        by_key = {}
        for email, name, role, lang in S.USERS:
            key = email.split("@")[0]
            if role == "admin":  # kein Demo-Administrator auf einer echten Installation
                continue
            row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not row:
                db.execute("INSERT INTO users(email, name, password_hash, role, lang, created_at) VALUES (?,?,?,?,?,?)",
                           (email, name, hash_password(secrets.token_urlsafe(18)), role, lang, ts))
                row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            by_key[key] = row
        db.commit()
        cats = db.execute("SELECT id FROM categories ORDER BY sort, id").fetchall()
        admin = db.execute("SELECT * FROM users WHERE role='admin' AND active=1 ORDER BY id LIMIT 1").fetchone()

        if not db.execute("SELECT 1 FROM teams").fetchone():
            for name, desc, members, cat_idx in S.TEAMS:
                cur = db.execute("INSERT INTO teams(name, description) VALUES (?,?)", (name, desc))
                for m in members:
                    db.execute("INSERT INTO team_members(team_id, user_id) VALUES (?,?)", (cur.lastrowid, by_key[m]["id"]))
                for i in cat_idx:
                    db.execute("UPDATE categories SET team_id=? WHERE id=?", (cur.lastrowid, cats[i]["id"]))
        if not db.execute("SELECT 1 FROM tags").fetchone():
            for n, c in S.TAGS:
                db.execute("INSERT INTO tags(name, color) VALUES (?,?)", (n, c))
        if not db.execute("SELECT 1 FROM canned_responses").fetchone():
            for t, b in S.CANNED:
                db.execute("INSERT INTO canned_responses(title, body, shared, owner_id, created_at) VALUES (?,?,1,?,?)",
                           (t, b, (admin or by_key["mara"])["id"], ts))
        if not db.execute("SELECT 1 FROM articles").fetchone():
            for lang, title, ci, body in S.ARTICLES:
                db.execute("INSERT INTO articles(title, body, lang, category_id, published, author_id, views,"
                           " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                           (title, body, lang, cats[ci]["id"], 0 if title.startswith("Entwurf") else 1,
                            (admin or by_key["mara"])["id"], 3 * len(title) % 40, ts, ts))
        if not db.execute("SELECT 1 FROM assets").fetchone():
            today = now.date()
            for name, kind, st, serial, model, owner, loc, buy, exp in S.ASSETS:
                db.execute("INSERT INTO assets(name, kind, status, serial, model, assigned_to, location, purchase_date,"
                           " expires_at, notes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (name, kind, st, serial, model, by_key[owner]["id"] if owner else None, loc,
                            str(today + timedelta(days=buy)), str(today + timedelta(days=exp)) if exp is not None else None,
                            "", ts, ts))
        db.commit()

        def stamp(base, minutes):
            return to_str(min(base + timedelta(minutes=minutes), now))

        existing = {r["title"] for r in db.execute("SELECT title FROM tickets")}
        added = 0
        for (title, desc, cat, prio, req, status, days, agent, hours, rating, a_msg, u_msg) in S.TICKETS + EXTRA:
            if title in existing:
                continue
            requester = by_key[req]
            created = now - timedelta(days=days)
            tid = services.create_ticket(requester, title, desc, cats[cat]["id"], prio, now=to_str(created))
            added += 1
            if status == "open":
                continue
            worker = by_key[agent]
            services.assign(tid, worker, worker["id"], now=stamp(created, 20))
            services.change_status(tid, worker, "in_progress", now=stamp(created, 25))
            if a_msg:
                services.add_comment(tid, worker, a_msg, now=stamp(created, 40))
            if u_msg:
                services.add_comment(tid, requester, u_msg, now=stamp(created, 90))
            if status == "waiting":
                services.change_status(tid, worker, "waiting", now=stamp(created, 100))
            if status in ("resolved", "closed"):
                resolved_at = created + timedelta(hours=hours)
                services.change_status(tid, worker, "resolved", now=stamp(resolved_at, 0))
                if rating:
                    services.rate(tid, requester, rating, "", now=stamp(resolved_at, 30))
            if status == "closed":
                services.change_status(tid, requester, "closed", now=stamp(created + timedelta(hours=hours), 60 * 24))
        services.check_sla()
        db.commit()
        print("%d Tickets hinzugefügt / tickets added." % added)


if __name__ == "__main__":
    main()
