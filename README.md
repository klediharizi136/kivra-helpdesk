# Kivra (Patchdesk)

<img src="docs/kivra-logo.png" alt="Kivra" width="160">

> **Live-Demo:** https://kledjan.pythonanywhere.com · Produktname, Logo und Farbe sind pro Installation einstellbar (Branding); „Patchdesk“ ist der interne Projektname.

**Deutsch** · [English](#english)

Patchdesk ist ein vollständiges Helpdesk- und Ticketsystem für die IT: Python (Flask) + SQLite, zweisprachige Oberfläche (Deutsch/Englisch), helles und dunkles Design, SLA-Überwachung, Kanban-Board und Benachrichtigungen. Es läuft ohne Datenbankserver und ohne Build-Schritt.

![Übersicht](docs/dashboard-de.png)

## Funktionen

- **Rollen:** Benutzer (meldet Tickets), Agent (bearbeitet), Administrator (verwaltet Benutzer und Kategorien)
- **Tickets:** Titel, Beschreibung, Kategorie, Priorität (Niedrig bis Kritisch), Status `Offen → In Bearbeitung → Wartet → Gelöst → Geschlossen`, Zuweisung, Anhänge (max. 5 MB pro Datei)
- **Kommentare und interne Notizen:** interne Notizen sind nur für Agents und Administratoren sichtbar
- **SLA:** Fälligkeit je Priorität (Kritisch 4 h, Hoch 8 h, Mittel 24 h, Niedrig 72 h), Anzeige „überfällig / noch X Std.“, Pausierung im Status „Wartet“
- **Dashboard:** Kennzahlen, Verlauf der letzten 14 Tage, Auslastung je Agent, Tickets nach Priorität, durchschnittliche Lösungszeit, Zufriedenheit
- **Kanban-Board:** Tickets per Drag-and-drop in eine andere Spalte ziehen
- **Suche, Filter, Sortierung, Seitenumbruch** und **CSV-Export**
- **Bewertung** gelöster Tickets durch den Melder
- **Benachrichtigungen** in der App und per E-Mail (SMTP optional, sonst Postausgang in der Verwaltung)
- **Zweisprachig (DE/EN)** mit Umschalter; Datum und Uhrzeit in der Zeitzone des Browsers
- **Sicherheit:** PBKDF2-Passwort-Hashes, CSRF-Schutz, Login-Sperre nach 5 Fehlversuchen, Content-Security-Policy, Prüfung von Upload-Typen, Zugriffsprüfung pro Ticket
- **Agenten-Produktivität:** Textbausteine mit Platzhaltern, Etiketten (Tags), Tickets zusammenführen (nur gleicher Melder), Sammelaktionen (Status, Priorität, Zuweisung, Team, Etikett)
- **Berichte:** Zeitraum-, Team-, Kategorie- und Agentenfilter, Kennzahlen (erste Antwort, Lösungszeit, SLA-Quote, Zufriedenheit), Export als CSV und Excel (.xlsx), Druckansicht
- **Wissensdatenbank / FAQ:** Artikel in Deutsch und Englisch mit einfacher Formatierung, Entwürfe, automatische Artikel-Vorschläge beim Erstellen eines Tickets
- **IT-Inventar:** Geräte und Lizenzen mit Status, Zuweisung, Ablaufdatum (Warnung 30 Tage vorher), Verknüpfung mit Tickets, CSV-Export
- **Teams:** Kategorien leiten Tickets automatisch an ein Team weiter; optional Telegram-Gruppe pro Team
- **SLA-Einstellungen:** Fristen je Priorität editierbar, optional nur innerhalb der Arbeitszeiten (Tage, Uhrzeiten, Feiertage, Zeitzone)
- **Mehr Sicherheit:** Zwei-Faktor-Anmeldung (TOTP, Authenticator-App) mit Wiederherstellungscodes, Audit-Protokoll mit Suche und CSV-Export
- **Telegram-Benachrichtigungen** (optional, Bot-Token nötig)
- **Registrierung mit Freigabe:** Selbstregistrierung mit E-Mail und Telefonnummer, Bestätigungslink per E-Mail, danach Freigabe durch einen Administrator (Liste „Offene Anträge“); Passwort-Rücksetzung per E-Mail-Link
- **Datenschutz und Recht:** Impressum, Datenschutzerklärung und Nutzungsbedingungen (DE/EN, Vorlagen mit Betreiberdaten aus der Verwaltung), Zustimmung bei der Registrierung, Datenexport und Konto löschen (Anonymisierung) für Benutzer, automatische Löschung alter Protokolle und unbestätigter Registrierungen
- **Betrieb und Sicherheit:** Backup-Download (Datenbank + Anhänge), Spam-Schutz bei der Registrierung (Honigtopf, Mindestdauer, Limit je IP), Passwort-Prüfung, 2FA-Pflicht für Agents/Administratoren (optional), HSTS, installierbar auf dem Handy (Web-App-Manifest)
- **JSON-API** (nur lesend, Sitzung erforderlich): `/api/tickets`, `/api/tickets/<id>`, `/api/stats`; Health-Check unter `/healthz`

## Schnellstart

### Visual Studio 2022

1. Workload **„Python-Entwicklung“** im Visual Studio Installer aktivieren.
2. `Patchdesk.sln` öffnen.
3. Im Projektmappen-Explorer: **Python-Umgebungen → Rechtsklick → „Aus requirements.txt installieren“** (oder „Virtuelle Umgebung hinzufügen“).
4. Im Terminal (Ansicht → Terminal) einmalig Demo-Daten laden: `python seed.py`
5. **F5** drücken und `http://localhost:5000` öffnen.

### Kommandozeile

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python seed.py                  # Demo-Daten (mit --reset neu anlegen)
python run.py                   # http://localhost:5000
```

### Demo-Zugänge (Passwort: `Patchdesk!2026`)

| E-Mail | Rolle |
|---|---|
| admin@patchdesk.local | Administrator |
| mara@patchdesk.local, jonas@patchdesk.local | Agent |
| lena@patchdesk.local, tom@patchdesk.local, sara@patchdesk.local | Benutzer |

> Die Demo-Zugänge nur zum Ausprobieren verwenden. Für den echten Betrieb ohne `seed.py` starten, den ersten Administrator anlegen und die Selbstregistrierung abschalten (`PATCHDESK_ALLOW_REGISTRATION=0`).

## Konfiguration (Umgebungsvariablen)

| Variable | Standard | Bedeutung |
|---|---|---|
| `PATCHDESK_HOST` / `PATCHDESK_PORT` | `127.0.0.1` / `5000` | Adresse und Port |
| `PATCHDESK_SECRET` | automatisch in `instance/secret.key` | Schlüssel für Sitzungen |
| `PATCHDESK_HTTPS` | `0` | `1` = Cookies nur über HTTPS |
| `PATCHDESK_ALLOW_REGISTRATION` | `1` | `0` = Selbstregistrierung aus |
| `PATCHDESK_BASE_URL` | `http://localhost:5000` | Basis-URL für Links in E-Mails |
| `PATCHDESK_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_STARTTLS` | – | E-Mail-Versand (ohne `SMTP_HOST` nur Postausgang) |
| `PATCHDESK_MAIL_FROM` | `patchdesk@localhost` | Absenderadresse |
| `PATCHDESK_TELEGRAM_TOKEN` | – | Bot-Token für Telegram-Benachrichtigungen |
| `PATCHDESK_TRUST_PROXY` | `0` | `1` = Client-IP aus `X-Forwarded-For` (hinter Reverse-Proxy, z. B. PythonAnywhere) |
| `PATCHDESK_DEBUG` | `0` | `1` = Debug-Modus (nur lokal!) |

## Rechtliches und Datensicherung

- Unter **Verwaltung → Rechtliches** den echten Namen, die Anschrift und die E-Mail-Adresse eintragen (Pflicht für das Impressum). Bis dahin zeigen die Seiten „[bitte ergänzen]“ und Administratoren sehen einen Hinweis. Die Texte sind Vorlagen und keine Rechtsberatung.
- Unter **Verwaltung → Einstellungen → Datensicherung** ein Backup herunterladen (ZIP mit Datenbank und Anhängen; enthält personenbezogene Daten, sicher aufbewahren). Wiederherstellen: ZIP entpacken und den Ordner `instance/` an die Stelle des alten kopieren.
- Auf PythonAnywhere zusätzlich **Force HTTPS** im Tab „Web“ aktivieren.

## E-Mail-Versand einrichten (für Bestätigung und Passwort-Rücksetzung)

Ohne SMTP landen alle Mails nur im **Postausgang** (Verwaltung → E-Mail-Ausgang); der Administrator kann Links dort kopieren oder Adressen unter „Offene Anträge“ manuell bestätigen. Für echten Versand, z. B. mit Gmail (App-Passwort nötig, auch auf PythonAnywhere erlaubt):

| Variable | Beispiel |
|---|---|
| `PATCHDESK_BASE_URL` | `https://kledjan.pythonanywhere.com` (**wichtig**, sonst zeigen Links auf localhost) |
| `PATCHDESK_SMTP_HOST` | `smtp.gmail.com` |
| `PATCHDESK_SMTP_PORT` | `587` |
| `PATCHDESK_SMTP_USER` | `deine.adresse@gmail.com` |
| `PATCHDESK_SMTP_PASSWORD` | Gmail-App-Passwort (16 Zeichen) |
| `PATCHDESK_MAIL_FROM` | `deine.adresse@gmail.com` |
| `PATCHDESK_ALLOW_REGISTRATION` | `1` (Selbstregistrierung an) |

Die Telefonnummer wird gespeichert und ist für Administratoren sichtbar. Eine Bestätigung per SMS ist nicht eingebaut (dafür wäre ein kostenpflichtiger SMS-Dienst nötig).

## Update einer bestehenden Installation

1. Neue Dateien über die alten kopieren – den Ordner `instance/` (Datenbank, Uploads, Schlüssel) **nicht** löschen oder überschreiben.
2. Neu starten bzw. auf PythonAnywhere im Tab **Web** auf **Reload** klicken. Die Datenbank wird beim Start automatisch erweitert; vorhandene Daten bleiben erhalten.

## Tests

```bash
python -m pytest -q
```

## Projektstruktur

```
patchdesk/            Anwendung (Blueprints: auth, tickets, dashboard, admin, account, api, kb, assets, reports, tools)
  templates/          Jinja2-Vorlagen
  static/             CSS und JavaScript (ohne externe Abhängigkeiten)
  schema.sql          Datenbankschema
  i18n.py             Übersetzungen DE/EN
  sla.py              SLA-Berechnung
tests/                Automatisierte Tests
run.py                Startpunkt
seed.py               Demo-Daten
```

Für den produktiven Einsatz hinter einem Reverse-Proxy (nginx, IIS) einen WSGI-Server wie `waitress` oder `gunicorn` verwenden statt `run.py`.

---

<a id="english"></a>

# Patchdesk (English)

Patchdesk is a complete IT helpdesk and ticketing system: Python (Flask) + SQLite, bilingual UI (German/English), light and dark theme, SLA tracking, Kanban board and notifications. It needs no database server and no build step.

![Dashboard](docs/dashboard-en-dark.png)

## Features

- **Roles:** user (reports tickets), agent (works on them), administrator (manages users and categories)
- **Tickets:** title, description, category, priority (Low to Critical), status `Open → In progress → Waiting → Resolved → Closed`, assignment, attachments (max. 5 MB per file)
- **Comments and internal notes:** internal notes are visible to agents and administrators only
- **SLA:** due time per priority (Critical 4 h, High 8 h, Medium 24 h, Low 72 h), shows "overdue / X h left", paused while "Waiting"
- **Dashboard:** key figures, last 14 days, workload per agent, tickets by priority, average resolution time, satisfaction
- **Kanban board:** drag a card to another column to change its status
- **Search, filters, sorting, pagination** and **CSV export**
- **Rating** of resolved tickets by the requester
- **Notifications** in the app and by email (SMTP optional, otherwise an outbox in the admin area)
- **Bilingual (DE/EN)** with a language switch; dates and times shown in the browser's time zone
- **Security:** PBKDF2 password hashes, CSRF protection, login lockout after 5 failed attempts, Content-Security-Policy, upload type checks, per-ticket access control
- **Agent productivity:** canned replies with placeholders, tags, merge tickets (same requester only), bulk actions (status, priority, assignee, team, tag)
- **Reports:** filters by period, team, category and agent; KPIs (first response, resolution time, SLA rate, satisfaction); export to CSV and Excel (.xlsx); print view
- **Knowledge base / FAQ:** German and English articles with simple formatting, drafts, automatic article suggestions while creating a ticket
- **IT inventory:** devices and licences with status, assignment, expiry date (warning 30 days ahead), links to tickets, CSV export
- **Teams:** categories route tickets to a team automatically; optional Telegram group per team
- **SLA settings:** editable deadlines per priority, optionally counted only within business hours (days, times, holidays, time zone)
- **More security:** two-factor sign-in (TOTP, authenticator app) with recovery codes, audit log with search and CSV export
- **Telegram notifications** (optional, bot token required)
- **Registration with approval:** self-registration with email and phone number, confirmation link by email, then approval by an administrator ("Pending registrations" list); password reset by email link
- **Privacy and legal:** legal notice, privacy policy and terms of use (DE/EN, templates filled from operator details in the admin area), consent at registration, data export and account deletion (anonymisation) for users, automatic deletion of old logs and unconfirmed registrations
- **Operations and security:** backup download (database + attachments), registration spam protection (honeypot, minimum time, per-IP limit), password check, optional mandatory 2FA for agents/administrators, HSTS, installable on phones (web app manifest)
- **JSON API** (read-only, session required): `/api/tickets`, `/api/tickets/<id>`, `/api/stats`; health check at `/healthz`

## Quick start

### Visual Studio 2022

1. Enable the **"Python development"** workload in the Visual Studio Installer.
2. Open `Patchdesk.sln`.
3. In Solution Explorer: **Python Environments → right-click → "Install from requirements.txt"** (or "Add virtual environment").
4. Load the demo data once from the terminal (View → Terminal): `python seed.py`
5. Press **F5** and open `http://localhost:5000`.

### Command line

```bash
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python seed.py                  # demo data (use --reset to recreate)
python run.py                   # http://localhost:5000
```

### Demo accounts (password: `Patchdesk!2026`)

| Email | Role |
|---|---|
| admin@patchdesk.local | Administrator |
| mara@patchdesk.local, jonas@patchdesk.local | Agent |
| lena@patchdesk.local, tom@patchdesk.local, sara@patchdesk.local | User |

> Use the demo accounts for trying things out only. For real use, start without `seed.py`, create the first administrator and turn off self-registration (`PATCHDESK_ALLOW_REGISTRATION=0`).

## Configuration (environment variables)

See the table in the German section above; the variable names and defaults are identical.

## Setting up email (for confirmation and password reset)

Without SMTP all mail only lands in the **outbox** (Admin → Email outbox); the administrator can copy links there or confirm addresses manually under "Pending registrations". For real delivery, e.g. with Gmail (app password required, also allowed on PythonAnywhere) set the variables from the table in the German section: `PATCHDESK_BASE_URL` (important, otherwise links point to localhost), `PATCHDESK_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `PATCHDESK_MAIL_FROM` and `PATCHDESK_ALLOW_REGISTRATION=1`.

The phone number is stored and visible to administrators. SMS verification is not built in (it would need a paid SMS provider).

## Legal and backups

Fill in your real name, address and email under **Admin → Legal** (required for the legal notice); until then the pages show "[please fill in]" and administrators see a notice. The texts are templates, not legal advice. Download a backup under **Admin → Settings → Backup** (ZIP with database and attachments, contains personal data). To restore, unpack it and copy the `instance/` folder in place of the old one. On PythonAnywhere also enable **Force HTTPS** in the Web tab.

## Updating an existing installation

Copy the new files over the old ones but keep the `instance/` folder (database, uploads, key). Restart (or press **Reload** on PythonAnywhere); the database is upgraded automatically and your data is kept.

Extra variables: `PATCHDESK_TELEGRAM_TOKEN` (Telegram bot token) and `PATCHDESK_TRUST_PROXY=1` (use client IP from `X-Forwarded-For` behind a reverse proxy).

## Tests

```bash
python -m pytest -q
```

For production behind a reverse proxy (nginx, IIS), run the app with a WSGI server such as `waitress` or `gunicorn` instead of `run.py`.


## Installation beim Kunden (Windows)

Paket entpacken → `windows\install.bat` als Administrator ausführen → im Browser die Ersteinrichtung abschließen
(Einrichtungscode steht im Installationsfenster bzw. in `data\setup-code.txt`).
Ausführliche Anleitungen (PDF, Deutsch): Ordner `dokumentation\`.

| Skript | Zweck |
|---|---|
| `windows\install.bat` / `install.ps1` | Installation, Dienst, Firewall, tägliches Backup |
| `windows\backup.bat` (`backup.py`) | Backup jetzt (täglich 02:00 automatisch) |
| `windows\restore.bat` (`restore.py`) | Backup zurückspielen |
| `windows\update.bat` / `update.ps1` | Update mit Backup und automatischem Rollback |
| `windows\restart-service.bat`, `uninstall.bat` | Neustart, Deinstallation |
| `serve.py` | Produktionsserver (waitress) |

Umgebungsvariablen: `PATCHDESK_DATA` (Datenordner), `PATCHDESK_NO_SETUP=1` (Assistent aus, z. B. Demo/Hosting),
`PATCHDESK_PORT/HOST`, `PATCHDESK_HTTPS`, `PATCHDESK_TRUST_PROXY`.
Firmenname, Logo, Farbe, E-Mail und Adresse werden im Programm unter Verwaltung gepflegt (nicht in Dateien).
