"""Demo-Daten: Benutzer, Tickets, Kommentare, Bewertungen.  python seed.py [--reset]"""
from datetime import timedelta

from . import services
from .auth import hash_password
from .db import DEFAULT_CATEGORIES, get_db
from .timeutil import now_dt, to_str

DEMO_PASSWORD = "Patchdesk!2026"

TEAMS = [  # (Name, Beschreibung, Mitglieder, Kategorie-Indizes)
    ("Service Desk", "Erste Anlaufstelle für alle Anfragen", ("mara", "jonas"), (0, 1, 3, 4, 5, 6)),
    ("Netzwerk & Server", "Netzwerk, VPN, Server und WLAN", ("jonas",), (2,)),
]
TAGS = [("vpn", 1), ("homeoffice", 2), ("hardware-tausch", 3), ("dringend", 4), ("neuer-mitarbeiter", 5)]
TICKET_TAGS = {1: ("vpn", "homeoffice"), 5: ("hardware-tausch",), 3: ("neuer-mitarbeiter",),
               7: ("dringend",)}
CANNED = [
    ("Rückfrage: Details", "Hallo {name},\n\nvielen Dank für Ihre Meldung {ticket}. Damit wir schnell helfen können: "
     "Seit wann tritt das Problem auf, und erscheint eine Fehlermeldung (bitte Screenshot anhängen)?\n\nViele Grüße\n{agent}"),
    ("Gelöst – bitte bestätigen", "Hallo {name},\n\nwir haben das Problem „{title}“ behoben. "
     "Bitte prüfen Sie kurz, ob alles funktioniert. Falls nicht, antworten Sie einfach auf diese Nachricht.\n\nViele Grüße\n{agent}"),
    ("Neustart durchführen", "Hallo {name},\n\nbitte starten Sie das Gerät einmal vollständig neu (nicht nur Ruhezustand) "
     "und melden Sie sich anschließend zurück.\n\nViele Grüße\n{agent}"),
]
ARTICLES = [  # (Sprache, Titel, Kategorie-Index, Text)
    ("de", "VPN-Fehler 809 beheben", 2,
     "## Problem\nDer VPN-Client bricht mit **Fehler 809** ab.\n\n## Lösung\n- Router neu starten\n"
     "- UDP-Ports 500 und 4500 freigeben\n- Client neu installieren\n\nWenn das nicht hilft, erstellen Sie ein Ticket."),
    ("en", "Fix VPN error 809", 2,
     "## Problem\nThe VPN client stops with **error 809**.\n\n## Solution\n- Restart the router\n"
     "- Allow UDP ports 500 and 4500\n- Reinstall the client\n\nIf that does not help, create a ticket."),
    ("de", "Passwort zurücksetzen", 3,
     "## Schritte\n1. Auf der Anmeldeseite „Passwort vergessen“ wählen\n2. Anweisungen folgen\n\n"
     "Bei Sperrung des Kontos melden Sie sich beim Service Desk."),
    ("de", "Drucker druckt leere Seiten", 5,
     "- Tonerkartusche prüfen und neu einsetzen\n- Testseite am Gerät drucken\n- Druckertreiber neu installieren"),
    ("en", "Outlook does not start", 4,
     "- Start Outlook in safe mode: `outlook.exe /safe`\n- Disable add-ins\n- Repair the Office installation"),
    ("de", "Entwurf: WLAN-Richtlinie", 2, "Noch in Arbeit."),
]
ASSETS = [  # (Name, Art, Status, Seriennr., Modell, Benutzer, Standort, Kauf, Ablauf)
    ("Dienstlaptop Lena", "laptop", "in_use", "LT-48213", "ThinkPad T14", "lena", "Büro 2.04", -900, 200),
    ("Dienstlaptop Tom", "laptop", "in_use", "LT-48307", "ThinkPad T14", "tom", "Büro 2.11", -1100, 12),
    ("Drucker 2. OG", "printer", "in_use", "PR-1182", "HP LaserJet M507", None, "Flur 2. OG", -700, -5),
    ("Core-Switch", "network", "in_use", "SW-0042", "Cisco Catalyst 9300", None, "Serverraum", -1500, 400),
    ("Microsoft 365 Lizenzen", "license", "in_use", None, "Business Premium (25)", None, "–", -300, 25),
    ("Ersatz-Monitor 27 Zoll", "monitor", "in_stock", "MN-7781", "Dell P2723D", None, "Lager", -200, None),
]

USERS = [  # (email, name, role, lang)
    ("admin@patchdesk.local", "Alex Admin", "admin", "de"),
    ("mara@patchdesk.local", "Mara Support", "agent", "de"),
    ("jonas@patchdesk.local", "Jonas Weber", "agent", "en"),
    ("lena@patchdesk.local", "Lena Fischer", "user", "de"),
    ("tom@patchdesk.local", "Tom Becker", "user", "en"),
    ("sara@patchdesk.local", "Sara Klein", "user", "de"),
]

# (Titel, Beschreibung, Kategorie, Priorität, Melder, Status, Tage her, Bearbeiter, Std. bis gelöst,
#  Bewertung, Antwort Support, Antwort Benutzer)
TICKETS = [
    ("VPN verbindet nicht seit dem Update",
     "Seit dem Windows-Update von gestern bricht der VPN-Client nach der Anmeldung mit Fehler 809 ab. Zugriff auf den Dateiserver ist so nicht möglich.",
     2, 3, "lena", "in_progress", 1.2, "mara", None, None,
     "Fehler 809 deutet auf blockierte UDP-Ports (500/4500) hin. Wir testen parallel eine Regel auf der Firewall. Sind Sie im Homeoffice?",
     "Ja, Homeoffice mit Fritzbox. Vorher ging es ohne Probleme."),
    ("Drucker im 2. OG druckt nur leere Seiten",
     "Seit heute Morgen kommen aus dem Drucker im zweiten Stock nur leere Blätter, obwohl die Testseite am Gerät normal druckt.",
     5, 2, "tom", "resolved", 6, "jonas", 5, 5,
     "Die Tonerkartusche war nicht richtig eingesetzt. Sie wurde neu eingelegt, die Testseite druckt korrekt.",
     "Danke, läuft wieder!"),
    ("Neuer Mitarbeiter: Konto und Postfach einrichten",
     "Am Montag startet Herr Berisha in der Buchhaltung. Bitte Benutzerkonto, Postfach und Zugriff auf die Buchhaltungs-Freigabe einrichten.",
     3, 2, "sara", "closed", 12, "mara", 20, 4,
     "Konto, Postfach und Gruppenmitgliedschaften sind angelegt. Das Startpasswort liegt im versiegelten Umschlag bei Ihnen.",
     None),
    ("Outlook friert beim Start ein",
     "Outlook zeigt nach dem Start nur „Wird geladen“ und reagiert nicht mehr. Ein Neustart des PCs hat nichts geändert.",
     4, 3, "lena", "open", 0.4, None, None, None, None, None),
    ("Laptop-Akku hält nur noch 30 Minuten",
     "Der Akku meines Dienstlaptops (ca. 3 Jahre alt) ist nach einer halben Stunde leer. Windows zeigt „Akku ersetzen“ an.",
     0, 1, "tom", "waiting", 4, "jonas", None, None,
     "Bitte nennen Sie uns die Seriennummer von der Unterseite, dann prüfen wir die Garantie und bestellen einen Ersatzakku.",
     None),
    ("Zugriff auf Projektlaufwerk P: fehlt",
     "Ich habe seit dem Projektwechsel keinen Zugriff mehr auf das Laufwerk P:. Fehlermeldung: „Zugriff verweigert“.",
     3, 2, "sara", "in_progress", 2, "mara", None, None,
     "Wir haben die Freigabe beim Projektleiter angefragt. Sobald er bestätigt, setzen wir die Gruppenmitgliedschaft.",
     None),
    ("WLAN im Besprechungsraum bricht ständig ab",
     "Im großen Besprechungsraum verlieren alle Laptops mehrmals pro Stunde die WLAN-Verbindung. Videokonferenzen sind kaum möglich.",
     2, 3, "tom", "open", 1.5, None, None, None, None, None),
    ("Excel-Lizenz abgelaufen",
     "Excel meldet „Nicht lizenziertes Produkt“ und öffnet Dateien nur noch schreibgeschützt.",
     1, 2, "lena", "resolved", 9, "jonas", 3, 5,
     "Die Lizenz war dem falschen Benutzerkonto zugeordnet. Sie ist korrigiert, bitte Excel einmal neu starten.",
     "Funktioniert, vielen Dank."),
    ("Dateiserver nicht erreichbar",
     "Seit 08:15 Uhr ist der Dateiserver für die ganze Abteilung nicht erreichbar. Niemand kann Dokumente öffnen.",
     2, 4, "sara", "resolved", 3, "mara", 2.5, 5,
     "Der Dienst auf dem Server war nach einem Patch hängen geblieben. Dienst neu gestartet, Zugriff funktioniert wieder. Ursachenanalyse folgt.",
     "Bestätigt, alles wieder erreichbar."),
    ("Monitor flackert am Arbeitsplatz 14",
     "Der linke Monitor flackert in unregelmäßigen Abständen, besonders bei hellem Hintergrund.",
     0, 1, "tom", "closed", 15, "jonas", 30, 3,
     "Das Kabel war defekt und wurde getauscht. Bitte melden Sie sich, falls das Flackern wiederkommt.",
     None),
    ("Konto gesperrt – Passwort zurücksetzen",
     "Nach dem Urlaub kann ich mich nicht mehr anmelden, das Konto ist laut Meldung gesperrt.",
     3, 3, "lena", "resolved", 0.8, "mara", 0.7, 5,
     "Das Konto war nach zu vielen Fehlversuchen gesperrt. Es ist entsperrt, Sie erhalten ein temporäres Passwort per SMS.",
     None),
    ("Teams erkennt die Kamera nicht",
     "In Teams steht „Keine Kamera gefunden“, im Windows-Kamera-Programm funktioniert sie aber.",
     1, 2, "sara", "in_progress", 0.9, "jonas", None, None,
     "Wahrscheinlich blockiert eine Datenschutzeinstellung den Zugriff. Wir schauen per Fernwartung drauf, wann passt es Ihnen?",
     "Heute ab 14 Uhr wäre gut."),
    ("Second monitor for home office",
     "I work from home three days a week and would like a second monitor, preferably 24 inch with HDMI.",
     0, 1, "tom", "open", 5, None, None, None, None, None),
    ("Phishing-Mail erhalten – bitte prüfen",
     "Ich habe eine Mail angeblich von der Bank mit einem Link zur „Kontoverifizierung“ erhalten und ihn leider angeklickt. Es wurden keine Daten eingegeben.",
     4, 4, "lena", "in_progress", 0.15, "mara", None, None,
     "Danke für die schnelle Meldung! Bitte trennen Sie den Laptop vom Netzwerk, wir melden uns in wenigen Minuten telefonisch.",
     None),
    ("Installation von Visual Studio Code",
     "Für ein internes Projekt benötige ich Visual Studio Code mit der Python-Erweiterung auf meinem Arbeitsplatz-PC.",
     1, 1, "sara", "resolved", 7, "jonas", 26, 5,
     "Installiert und über die Softwareverwaltung freigegeben. Die Python-Erweiterung ist vorinstalliert.",
     "Super, danke!"),
    ("Nächtlicher Backup-Job schlägt fehl",
     "Die Monitoring-Mail meldet seit drei Nächten „Backup failed: snapshot timeout“ für den Datenbankserver.",
     6, 3, "tom", "waiting", 3, "mara", None, None,
     "Wir haben das Zeitfenster verlängert. Bitte bestätigen Sie, ob nachts ein Batch-Job auf dem Server läuft.",
     None),
    ("Docking-Station erkennt Tastatur nicht",
     "Nach dem Anstecken an die Docking-Station bleiben USB-Tastatur und Maus tot, bis ich den Laptop neu starte.",
     0, 2, "lena", "closed", 20, "jonas", 48, 4,
     "Mit dem aktuellen Firmware-Update der Dockingstation tritt das Problem nicht mehr auf.",
     None),
    ("Mailbox ist voll – Archivierung einrichten",
     "Mein Postfach ist zu 98 % voll. Ich brauche die alten Mails noch, kann aber keine neuen mehr empfangen.",
     4, 2, "sara", "resolved", 11, "mara", 8, 5,
     "Ein Online-Archiv wurde eingerichtet, Mails älter als zwei Jahre wandern automatisch dorthin.",
     "Perfekt, danke."),
    ("VPN token expired",
     "My VPN token shows “expired” since this morning and I cannot connect from the train.",
     3, 3, "tom", "resolved", 2, "jonas", 4, 4,
     "The token was re-issued. Please scan the new QR code in the authenticator app.",
     "Works now, thanks."),
    ("Beamer in Raum A zeigt kein Bild",
     "Der Beamer in Raum A bleibt schwarz, obwohl das Laptop-Bild erkannt wird. Die Präsentation beginnt um 15 Uhr.",
     0, 2, "lena", "open", 0.05, None, None, None, None, None),
]


def _wipe(db):
    for table in ("ticket_assets", "ticket_tags", "team_members", "audit_log", "articles",
                  "canned_responses", "assets", "tags", "teams", "settings",
                  "notifications", "outbox", "attachments", "events", "comments",
                  "tickets", "users", "categories"):
        db.execute("DELETE FROM " + table)
    db.execute("DELETE FROM sqlite_sequence")
    for i, (de, en) in enumerate(DEFAULT_CATEGORIES):
        db.execute("INSERT INTO categories(name_de, name_en, sort) VALUES (?,?,?)", (de, en, i))
    db.commit()


def run(reset=False):
    db = get_db()
    if reset:
        _wipe(db)
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
        print("Datenbank enthält schon Benutzer. Mit --reset neu aufsetzen / DB not empty, use --reset.")
        return
    now = now_dt()
    created_at = to_str(now - timedelta(days=30))
    for email, name, role, lang in USERS:
        db.execute(
            "INSERT INTO users(email, name, password_hash, role, lang, created_at) VALUES (?,?,?,?,?,?)",
            (email, name, hash_password(DEMO_PASSWORD), role, lang, created_at))
    db.commit()
    by_key = {e.split("@")[0]: db.execute("SELECT * FROM users WHERE email=?", (e,)).fetchone()
              for e, *_ in USERS}
    cats = db.execute("SELECT id FROM categories ORDER BY sort, id").fetchall()
    for name, desc, members, cat_idx in TEAMS:
        cur = db.execute("INSERT INTO teams(name, description) VALUES (?,?)", (name, desc))
        for m in members:
            db.execute("INSERT INTO team_members(team_id, user_id) VALUES (?,?)", (cur.lastrowid, by_key[m]["id"]))
        for i in cat_idx:
            db.execute("UPDATE categories SET team_id=? WHERE id=?", (cur.lastrowid, cats[i]["id"]))
    for name, color in TAGS:
        db.execute("INSERT INTO tags(name, color) VALUES (?,?)", (name, color))
    ts = to_str(now)
    for title, body in CANNED:
        db.execute("INSERT INTO canned_responses(title, body, shared, owner_id, created_at) VALUES (?,?,1,?,?)",
                   (title, body, by_key["mara"]["id"], ts))
    for lang, title, ci, body in ARTICLES:
        db.execute("INSERT INTO articles(title, body, lang, category_id, published, author_id, views,"
                   " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (title, body, lang, cats[ci]["id"], 0 if title.startswith("Entwurf") else 1,
                    by_key["mara"]["id"], 3 * len(title) % 40, ts, ts))
    today = now.date()
    for name, kind, st, serial, model, owner, loc, buy, exp in ASSETS:
        db.execute(
            "INSERT INTO assets(name, kind, status, serial, model, assigned_to, location, purchase_date,"
            " expires_at, notes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (name, kind, st, serial, model, by_key[owner]["id"] if owner else None, loc,
             str(today + timedelta(days=buy)), str(today + timedelta(days=exp)) if exp is not None else None,
             "", ts, ts))
    db.commit()

    def stamp(base, minutes):
        return to_str(min(base + timedelta(minutes=minutes), now))

    for (title, desc, cat, prio, req, status, days, agent, hours, rating, a_msg, u_msg) in TICKETS:
        requester = by_key[req]
        created = now - timedelta(days=days)
        tid = services.create_ticket(requester, title, desc, cats[cat]["id"], prio, now=to_str(created))
        if status == "open":
            continue
        worker = by_key[agent]
        services.assign(tid, worker, worker["id"], now=stamp(created, 20))
        services.change_status(tid, worker, "in_progress", now=stamp(created, 25))
        if a_msg:
            services.add_comment(tid, worker, a_msg, now=stamp(created, 40))
        if tid == 1:
            services.add_comment(
                tid, worker, "Firewall-Regel 7 prüfen; falls kein Erfolg, an das Netzwerkteam eskalieren.",
                internal=True, now=stamp(created, 45))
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
            services.change_status(tid, requester, "closed",
                                   now=stamp(created + timedelta(hours=hours), 60 * 24))
    tag_ids = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM tags")}
    for tid, names in TICKET_TAGS.items():
        for n in names:
            services.add_tag(tid, by_key["mara"], n)
    services.link_asset(1, by_key["mara"], 1)
    services.link_asset(2, by_key["jonas"], 3)
    services.link_asset(5, by_key["jonas"], 2)
    services.check_sla()
    print("Demo-Daten angelegt / demo data created.")
    print("Anmeldung / sign in (Passwort / password: %s):" % DEMO_PASSWORD)
    for email, name, role, _ in USERS:
        print("  %-24s %-14s %s" % (email, role, name))
