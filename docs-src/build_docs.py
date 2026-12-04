"""Erzeugt die drei PDF-Dokumente in ../dokumentation (benötigt Playwright/Chromium).
Texte bearbeiten und erneut ausführen:  python docs-src/build_docs.py"""
import base64
import html
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dokumentation"
VERSION = (ROOT / "VERSION").read_text().strip()
PRODUCT = "Patchdesk"

CSS = """
@page { size: A4; margin: 20mm 18mm 20mm 18mm; }
body { font: 10.5pt/1.5 "Segoe UI", "DejaVu Sans", Arial, sans-serif; color: #13202a; }
h1 { font-size: 24pt; margin: 0 0 4pt; } h2 { font-size: 15pt; margin: 22pt 0 6pt; border-bottom: 2px solid #f5c518; padding-bottom: 3pt; page-break-after: avoid; }
h3 { font-size: 12pt; margin: 14pt 0 4pt; page-break-after: avoid; }
.cover { height: 235mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always; }
.cover .tag { display: inline-block; background: #f5c518; padding: 6pt 10pt; font: 700 16pt monospace; width: 36pt; margin-bottom: 18pt; }
.cover .sub { font-size: 14pt; color: #51606c; } .cover .meta { margin-top: 40pt; color: #51606c; }
code, pre { font-family: Consolas, "DejaVu Sans Mono", monospace; font-size: 9.5pt; }
pre { background: #eef1f3; padding: 8pt 10pt; border-left: 3px solid #51606c; white-space: pre-wrap; }
code { background: #eef1f3; padding: 0 3pt; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0; } th, td { border: 1px solid #c9d1d7; padding: 5pt 7pt; text-align: left; vertical-align: top; } th { background: #eef1f3; }
.note { background: #fdf3dc; border-left: 4px solid #e8a317; padding: 7pt 10pt; margin: 10pt 0; }
.tip { background: #e5f5ec; border-left: 4px solid #1fa463; padding: 7pt 10pt; margin: 10pt 0; }
img.shot { max-width: 100%; border: 1px solid #c9d1d7; margin: 6pt 0; }
ol li, ul li { margin-bottom: 3pt; } .toc li { margin: 2pt 0; }
"""


def page(title, subtitle, body):
    return """<!doctype html><html lang="de"><head><meta charset="utf-8"><title>%s</title><style>%s</style></head><body>
<section class="cover"><div class="tag">PD</div><h1>%s</h1><div class="sub">%s</div>
<div class="meta">%s · Version %s<br>Stand: Dezember 2026</div></section>%s</body></html>""" % (
        html.escape(title), CSS, html.escape(title), html.escape(subtitle), PRODUCT, VERSION, body)


def shot(name):
    p = ROOT / "docs" / name
    if not p.exists():
        return ""
    return '<img class="shot" alt="%s" src="data:image/png;base64,%s">' % (
        name, base64.b64encode(p.read_bytes()).decode())


INSTALL = """
<h2>1. Überblick</h2>
<p>%(p)s ist ein Ticketsystem (Helpdesk) für Ihre IT. Es läuft als Webanwendung auf einem Rechner in Ihrem Netzwerk. Mitarbeiter öffnen es im Browser, der Support bearbeitet Anfragen, der Administrator verwaltet Benutzer und Einstellungen. Es wird nichts auf den Arbeitsplatz-PCs installiert.</p>
<table><tr><th>Ordner</th><th>Inhalt</th></tr>
<tr><td><code>C:\\Patchdesk\\app</code></td><td>Programm (wird bei Updates ausgetauscht)</td></tr>
<tr><td><code>C:\\Patchdesk\\data</code></td><td>Ihre Daten: Datenbank, Anhänge, Logo, Schlüssel – <b>nie löschen</b></td></tr>
<tr><td><code>C:\\Patchdesk\\backups</code></td><td>Automatische Sicherungen (ZIP)</td></tr>
<tr><td><code>C:\\Patchdesk\\logs</code></td><td>Protokolle (server.log, backup.log)</td></tr>
<tr><td><code>C:\\Patchdesk\\venv</code></td><td>Python-Umgebung</td></tr>
<tr><td><code>C:\\Patchdesk\\config.bat</code></td><td>Port, Backup-Ziel, HTTPS-Schalter</td></tr></table>

<h2>2. Voraussetzungen</h2>
<ul><li>Windows Server 2016 oder neuer, oder Windows 10/11 (der Rechner muss dauerhaft laufen)</li>
<li>Python 3.10 oder neuer, installiert mit gesetztem Haken <b>„Add python.exe to PATH“</b> (python.org/downloads)</li>
<li>Administratorrechte auf dem Rechner</li>
<li>Internetzugang <b>während der Installation</b> (Pakete werden geladen); im Betrieb nur für E-Mail-Versand nötig</li>
<li>Ein freier TCP-Port (Standard 8000)</li>
<li>Ca. 1 GB freier Speicher plus Platz für Anhänge und Backups</li></ul>

<h2>3. Installation</h2>
<ol><li>Das Installationspaket (ZIP) auf dem Server entpacken, z. B. nach <code>C:\\Temp\\Patchdesk</code>.</li>
<li>Im Ordner <code>windows</code> die Datei <b>install.bat</b> mit Rechtsklick → <b>„Als Administrator ausführen“</b> starten.</li>
<li>Das Skript legt die Ordner an, installiert die Pakete, richtet die Firewall-Regel ein, erstellt die Windows-Aufgaben <i>Patchdesk</i> (startet mit Windows, startet sich bei Fehlern neu) und <i>Patchdesk Backup</i> (täglich 02:00 Uhr) und startet das System.</li>
<li>Am Ende zeigt das Fenster die Adresse und den <b>Einrichtungscode</b> (z. B. <code>A1B2-C3D4</code>). Der Browser öffnet sich automatisch.</li></ol>
<div class="tip">Anderer Ort oder Port: <code>powershell -ExecutionPolicy Bypass -File install.ps1 -Root D:\\Patchdesk -Port 8080</code></div>

<h2>4. Ersteinrichtung im Browser</h2>
<p>Beim ersten Aufruf erscheint die Seite <b>„Ersteinrichtung“</b>. Dort tragen Sie ein:</p>
<ol><li><b>Einrichtungscode</b> – aus dem Installationsfenster oder aus der Datei <code>C:\\Patchdesk\\data\\setup-code.txt</code>. Er verhindert, dass Unbefugte im Netzwerk die Einrichtung übernehmen.</li>
<li><b>Firmenname und Farbe</b> – erscheinen überall im System und in E-Mails. Das Logo laden Sie danach unter <i>Erscheinungsbild</i> hoch.</li>
<li><b>Betreiberdaten</b> – Anschrift und Kontakt-E-Mail der Firma; sie erscheinen im Impressum und in der Datenschutzerklärung. Vertretungsberechtigte, Handelsregister und USt-IdNr. ergänzen Sie danach unter <i>Rechtliches</i>.</li>
<li><b>Administrator</b> – Name, E-Mail, Passwort (mindestens 8 Zeichen, kein einfaches Passwort).</li>
<li><b>Zugang</b> – ob sich Mitarbeiter selbst registrieren dürfen (Freigabe durch den Administrator bleibt nötig) und die <b>Adresse dieser Installation</b>, die in E-Mail-Links verwendet wird.</li>
<li><b>E-Mail-Versand</b> – optional, kann später ergänzt werden (siehe Abschnitt 6).</li></ol>
<p>Nach „Einrichtung abschließen“ ist die Seite gesperrt und der Einrichtungscode gelöscht. Anschließend melden Sie sich mit dem neuen Administratorkonto an.</p>
<div class="note">Der Administrator sollte sofort die Zwei-Faktor-Anmeldung aktivieren (<i>Profil</i>) und unter <i>Rechtliches</i> die Betreiberdaten eintragen.</div>

<h2>5. Zugriff im Netzwerk und HTTPS</h2>
<p>Die Installation ist über <code>http://SERVERNAME:8000</code> erreichbar. Die Firewall-Regel gilt für Domänen- und Privatnetz. Empfehlung: einen DNS-Eintrag (z. B. <code>helpdesk.firma.local</code>) anlegen und diese Adresse unter <i>E-Mail &amp; Adresse</i> als „Adresse dieser Installation“ eintragen.</p>
<p><b>Im internen Netz</b> ist http üblich. <b>Für den Zugriff über das Internet</b> oder wenn Passwörter nicht im Klartext übers Netz gehen sollen, setzen Sie einen Reverse-Proxy mit Zertifikat davor (z. B. IIS mit URL Rewrite/ARR, Caddy oder nginx) und stellen in <code>C:\\Patchdesk\\config.bat</code> um:</p>
<pre>set PATCHDESK_HTTPS=1
set PATCHDESK_TRUST_PROXY=1</pre>
<p>Danach Dienst neu starten (<code>windows\\restart-service.bat</code> als Administrator) und die Adresse in den Einstellungen auf <code>https://…</code> ändern. Der Port 8000 sollte dann nur noch lokal erreichbar sein.</p>

<h2>6. E-Mail-Versand einrichten</h2>
<p>Unter <b>Verwaltung → E-Mail &amp; Adresse</b> tragen Sie die Zugangsdaten Ihres Mailservers ein und prüfen sie mit <b>„Speichern und Testmail an mich senden“</b>. Fehler werden im Klartext angezeigt.</p>
<table><tr><th>Anbieter</th><th>Server</th><th>Port</th><th>Hinweis</th></tr>
<tr><td>Eigener Exchange/Mailserver</td><td>laut IT</td><td>587 oder 25</td><td>Konto bzw. Relay-Berechtigung für den Server nötig</td></tr>
<tr><td>Microsoft 365</td><td>smtp.office365.com</td><td>587</td><td>SMTP-Authentifizierung für das Postfach muss freigeschaltet sein</td></tr>
<tr><td>Gmail / Google Workspace</td><td>smtp.gmail.com</td><td>587</td><td>„App-Passwort“ verwenden (2-Schritt-Bestätigung erforderlich)</td></tr></table>
<p>Das Passwort wird in der Datenbank gespeichert; der Ordner <code>data</code> sollte daher nur für Administratoren zugänglich sein. Ohne E-Mail-Server funktioniert alles außer Mail-Zustellung; Mails sind unter <i>E-Mail-Ausgang</i> einsehbar.</p>

<h2>7. Datensicherung</h2>
<ul><li><b>Automatisch:</b> täglich um 02:00 Uhr erstellt die Aufgabe <i>Patchdesk Backup</i> ein ZIP in <code>C:\\Patchdesk\\backups</code> (Datenbank, Anhänge, Logo, Schlüssel). Backups werden 14 Tage aufbewahrt, die letzten 3 bleiben immer.</li>
<li><b>Zweites Ziel (dringend empfohlen):</b> In <code>config.bat</code> die Zeile <code>set PATCHDESK_BACKUP_COPY=\\\\NAS\\Sicherungen\\Patchdesk</code> aktivieren. Backups auf demselben Laufwerk schützen nicht vor Festplattendefekt.</li>
<li><b>Manuell:</b> <code>windows\\backup.bat</code> ausführen. Ergebnis steht in <code>logs\\backup.log</code>.</li>
<li><b>Kontrolle:</b> Prüfen Sie regelmäßig, ob neue Dateien im Backup-Ordner liegen.</li></ul>
<h3>Wiederherstellung</h3>
<p>Als Administrator in einer Eingabeaufforderung: <code>C:\\Patchdesk\\app\\windows\\restore.bat C:\\Patchdesk\\backups\\patchdesk-backup-…zip</code>. Das System wird gestoppt, die Daten werden zurückgespielt und das System wird neu gestartet. Der bisherige Datenstand bleibt als Ordner <code>data.vor-restore-…</code> erhalten.</p>
<div class="note">Testen Sie die Wiederherstellung einmal nach der Einrichtung – ein ungetestetes Backup ist keine Garantie.</div>

<h2>8. Update auf eine neue Version</h2>
<ol><li>Update-ZIP vom Anbieter auf den Server kopieren.</li>
<li>Als Administrator ausführen: <code>C:\\Patchdesk\\app\\windows\\update.bat C:\\Pfad\\patchdesk-update.zip</code></li></ol>
<p>Das Skript sichert zuerst die Daten, stoppt das System, tauscht nur das Programm aus (<code>data</code> bleibt unberührt), aktualisiert Pakete, startet neu und prüft den Betrieb. Bei einem Fehler wird <b>automatisch der alte Stand wiederhergestellt</b>. Der vorherige Programmstand bleibt als <code>app.alt-…</code> erhalten. Planen Sie Updates außerhalb der Arbeitszeit; die Unterbrechung dauert ca. 1–2 Minuten.</p>

<h2>9. Betrieb und Fehlersuche</h2>
<table><tr><th>Problem</th><th>Lösung</th></tr>
<tr><td>Seite nicht erreichbar</td><td>Läuft die Aufgabe <i>Patchdesk</i> (Aufgabenplanung)? Dann <code>restart-service.bat</code>. Log: <code>logs\\server.log</code>. Firewall/Port prüfen.</td></tr>
<tr><td>„Python nicht gefunden“ bei der Installation</td><td>Python 3.10+ von python.org installieren, Haken „Add python.exe to PATH“, Installation erneut starten. Den Microsoft-Store-Platzhalter nicht verwenden.</td></tr>
<tr><td>Pakete lassen sich nicht installieren</td><td>Internet/Proxy des Servers prüfen. Hinter einem Proxy vorher <code>set HTTPS_PROXY=http://proxy:port</code> setzen.</td></tr>
<tr><td>Port bereits belegt</td><td>Anderen Port wählen: in <code>config.bat</code> <code>PATCHDESK_PORT</code> ändern, Firewall-Regel anpassen, Dienst neu starten.</td></tr>
<tr><td>Links in E-Mails führen ins Leere</td><td>Unter <i>E-Mail &amp; Adresse</i> die „Adresse dieser Installation“ korrekt eintragen.</td></tr>
<tr><td>Einrichtungscode verloren</td><td>Datei <code>data\\setup-code.txt</code> öffnen. Fehlt sie, ist die Einrichtung bereits abgeschlossen.</td></tr>
<tr><td>Administrator-Passwort vergessen</td><td>Auf der Anmeldeseite „Passwort vergessen“ nutzen (E-Mail muss eingerichtet sein) oder neuen Administrator per <code>venv\\Scripts\\python.exe app\\create_admin.py</code> anlegen.</td></tr></table>

<h2>10. Deinstallation</h2>
<p><code>windows\\uninstall.bat</code> als Administrator entfernt Aufgaben und Firewall-Regel. Der Ordner <code>C:\\Patchdesk</code> mit Daten und Backups bleibt erhalten und kann bei Bedarf von Hand gelöscht werden. Beachten Sie Aufbewahrungs- und Löschpflichten für personenbezogene Daten.</p>
""" % {"p": PRODUCT}

ADMIN = """
<h2>1. Anmelden und Navigation</h2>
<p>Als Administrator sehen Sie in der linken Leiste zusätzlich zum Support-Bereich den Block <b>Verwaltung</b>: Benutzer, Teams, Kategorien, Einstellungen, Erscheinungsbild, E-Mail &amp; Adresse, Rechtliches, Audit-Protokoll und E-Mail-Ausgang.</p>
%(dash)s
<h2>2. Rollen</h2>
<table><tr><th>Rolle</th><th>Darf</th></tr>
<tr><td>Benutzer</td><td>Eigene Tickets erstellen, ansehen, beantworten, Lösung bewerten, Wissensdatenbank lesen</td></tr>
<tr><td>Support</td><td>Alle Tickets bearbeiten, zuweisen, interne Notizen, Board, Inventar, Berichte, Textbausteine, Etiketten</td></tr>
<tr><td>Administrator</td><td>Alles von Support plus Verwaltung (Benutzer, Einstellungen, Backup, Rechtliches)</td></tr></table>

<h2>3. Benutzer verwalten</h2>
<p><b>Verwaltung → Benutzer.</b> Neue Selbstregistrierungen erscheinen mit einem Zähler. Pro Benutzer können Sie:</p>
<ul><li><b>Freigeben / Ablehnen</b> – neue Konten sind erst nach Ihrer Freigabe nutzbar. Der Benutzer erhält eine E-Mail.</li>
<li><b>E-Mail manuell bestätigen</b> – falls die Bestätigungsmail nicht ankommt.</li>
<li><b>Rolle ändern</b> sowie <b>deaktivieren/aktivieren</b>.</li>
<li><b>Löschen</b> – entfernt das Konto und alle persönlichen Daten (z. B. nach Austritt oder auf Wunsch nach DSGVO). Hat der Benutzer Tickets, bleiben diese ohne Namensbezug erhalten; das Konto verschwindet aus der Liste. Nicht rückgängig zu machen; der letzte Administrator kann nicht gelöscht werden.</li></ul>
<p>Ob sich Mitarbeiter selbst registrieren dürfen, stellen Sie unter <i>Einstellungen → Sicherheit</i> ein. Ohne Selbstregistrierung legen Sie Konten über die Benutzerverwaltung an bzw. weisen Mitarbeiter auf die Einladung hin.</p>

<h2>4. Kategorien und Teams</h2>
<p><b>Kategorien</b> (z. B. Hardware, Software, Netzwerk) werden in Deutsch und Englisch gepflegt und beim Erstellen eines Tickets gewählt. <b>Teams</b> (z. B. 1st-Level, Netzwerk) gruppieren Support-Mitarbeiter; Tickets lassen sich einem Team zuweisen, Mitglieder können nach „Meine Teams“ filtern. Optional kann ein Telegram-Chat je Team Benachrichtigungen erhalten.</p>

<h3>Tickets löschen</h3>
<p>Nur Administratoren können Tickets endgültig löschen: im Ticket rechts unten <b>„Ticket löschen“</b>, oder in der Ticketliste mehrere Tickets markieren, die Aktion <b>„Ticket löschen“</b> wählen und <i>Ausführen</i>. Kommentare, Verlauf und Anhänge werden mit entfernt. Das kann nicht rückgängig gemacht werden; die Löschung wird im Audit-Protokoll vermerkt. Zum bloßen Abschließen ist der Status <i>Geschlossen</i> besser geeignet.</p>
<h2>5. SLA und Arbeitszeiten</h2>
<p><b>Verwaltung → Einstellungen.</b> Je Priorität (Niedrig, Mittel, Hoch, Kritisch) legen Sie die Lösungsfrist in Stunden fest. Mit <b>„SLA nur innerhalb der Arbeitszeit zählen“</b> laufen Fristen nur zu den eingestellten Zeiten (Wochentage, Beginn/Ende, Zeitzone, Feiertage). Mit dem Haken <i>Fristen offener Tickets neu berechnen</i> gelten Änderungen auch für bestehende Tickets.</p>

<h2>6. Sicherheit</h2>
<ul><li><b>Zwei-Faktor-Anmeldung (2FA):</b> Jeder Benutzer kann sie im Profil mit einer Authenticator-App aktivieren (inkl. Wiederherstellungscodes). Unter <i>Einstellungen → Sicherheit</i> können Sie 2FA für Support und Administratoren verpflichtend machen – empfohlen.</li>
<li><b>Anmeldeschutz:</b> Nach mehreren Fehlversuchen wird die Anmeldung kurz gesperrt. Einfache Passwörter werden abgelehnt.</li>
<li><b>Audit-Protokoll:</b> zeigt, wer wann was geändert hat (Anmeldungen, Rollen, Einstellungen, Backups …). Einträge werden nach der eingestellten Aufbewahrungsdauer gelöscht (Standard 180 Tage, unter <i>Rechtliches</i>).</li></ul>

<h2>7. Erscheinungsbild (Branding)</h2>
<p><b>Verwaltung → Erscheinungsbild:</b> Firmenname, Akzentfarbe und Logo (PNG, JPG oder WebP, bis 1 MB, am besten Querformat mit weißem oder transparentem Hintergrund). Name und Farbe erscheinen in der Navigation, auf der Anmeldeseite, im Browser-Tab, in E-Mails und in den Rechtstexten.</p>

<h2>8. E-Mail und Adresse</h2>
<p>Siehe Installationsanleitung, Abschnitt 6. Prüfen Sie nach jeder Änderung mit der Testmail. Die „Adresse dieser Installation“ bestimmt die Links in E-Mails.</p>

<h2>9. Rechtliches und Datenschutz</h2>
<p><b>Verwaltung → Rechtliches:</b> Tragen Sie Betreiber (Firma, Anschrift, Kontakt), bei Firmen Vertretungsberechtigte, Handelsregister und USt-IdNr., die Hosting-Beschreibung und die Aufbewahrungsdauer ein. Daraus werden Impressum, Datenschutzerklärung und Nutzungsbedingungen erzeugt. Bis die Pflichtangaben ausgefüllt sind, zeigt das System einen Hinweis.</p>
<div class="note">Die Texte sind <b>Vorlagen</b> und ersetzen keine Rechtsberatung. Lassen Sie sie von Ihrem Datenschutzbeauftragten bzw. Rechtsberater prüfen und an Ihre Verhältnisse anpassen. Bei Nutzung durch Mitarbeiter einer Firma ist in der Regel ein Eintrag im Verzeichnis der Verarbeitungstätigkeiten nötig.</div>
<ul><li><b>Auskunft:</b> Jeder Benutzer kann seine Daten im Profil als Datei exportieren.</li>
<li><b>Löschung:</b> Benutzer können ihr Konto im Profil löschen; es wird anonymisiert. Als Administrator können Sie das ebenfalls tun.</li>
<li><b>Automatische Bereinigung:</b> alte Audit-Einträge, versandte E-Mails (30 Tage), abgelaufene Tokens und nie bestätigte Registrierungen (30 Tage) werden täglich gelöscht.</li></ul>

<h2>10. Wissensdatenbank, Inventar, Berichte</h2>
<ul><li><b>Wissensdatenbank:</b> Support legt Artikel an (Markdown-ähnliche Formatierung, Kategorie, veröffentlicht oder als Entwurf). Beim Anlegen eines Tickets werden passende Artikel vorgeschlagen – das spart Tickets.</li>
<li><b>Inventar:</b> Geräte und Lizenzen mit Seriennummer, Standort, Zuordnung und Garantie-/Ablaufdatum; Tickets lassen sich mit Geräten verknüpfen.</li>
<li><b>Berichte:</b> Zeitraum wählen; Kennzahlen wie Ticketvolumen, Erstreaktions- und Lösungszeit, SLA-Quote, Bewertungen, Leistung je Mitarbeiter. Export als Excel-Datei.</li></ul>

<h2>11. Datensicherung im Browser</h2>
<p><b>Einstellungen → Backup herunterladen</b> erzeugt sofort ein ZIP mit Datenbank und Anhängen. Zusätzlich läuft jede Nacht die automatische Sicherung auf dem Server (siehe Installationsanleitung, Abschnitt 7).</p>

<h2>12. Checkliste nach der Einrichtung</h2>
<ol><li>Testmail erfolgreich gesendet</li><li>Logo/Farbe gesetzt</li><li>Rechtliches ausgefüllt und geprüft</li><li>2FA für Administrator aktiv, für Support verpflichtend</li><li>Kategorien und Teams angelegt</li><li>SLA-Zeiten und Arbeitszeiten angepasst</li><li>Zweites Backup-Ziel eingerichtet und Wiederherstellung getestet</li><li>Support-Mitarbeiter angelegt bzw. Registrierung freigegeben</li></ol>
""" % {"dash": shot("dashboard-de.png")}

USER = """
<h2>1. Anmelden</h2>
<p>Öffnen Sie die Adresse des Helpdesks im Browser. Melden Sie sich mit E-Mail und Passwort an. Haben Sie noch kein Konto (und ist Registrierung erlaubt), wählen Sie <b>Registrieren</b>, geben Name, E-Mail, Telefonnummer und Passwort ein und bestätigen die Datenschutzhinweise. Sie erhalten eine E-Mail mit einem <b>Bestätigungslink</b>; danach muss der Administrator Ihr Konto <b>freigeben</b>. Sie bekommen Bescheid per E-Mail.</p>
<p><b>Passwort vergessen?</b> Auf der Anmeldeseite „Passwort vergessen“ wählen – Sie erhalten einen Link zum Zurücksetzen (1 Stunde gültig).</p>
%(login)s
<h2>2. Ein Ticket erstellen</h2>
<ol><li>Links <b>Neues Ticket</b> wählen.</li><li><b>Titel</b> kurz und konkret („Drucker im 2. OG druckt nicht“).</li>
<li><b>Beschreibung:</b> Was ist passiert, seit wann, welche Fehlermeldung, was haben Sie bereits versucht?</li>
<li><b>Kategorie</b> und <b>Priorität</b> wählen. Kritisch nur, wenn Sie oder viele Kollegen gar nicht arbeiten können.</li>
<li>Optional Screenshot oder Datei anhängen (bis 5 MB).</li><li><b>Absenden.</b></li></ol>
<div class="tip">Während Sie den Titel tippen, schlägt das System passende Artikel aus der Wissensdatenbank vor – vielleicht löst sich Ihr Problem sofort.</div>
<table><tr><th>Priorität</th><th>Wann wählen</th></tr><tr><td>Niedrig</td><td>Frage oder Wunsch ohne Zeitdruck</td></tr><tr><td>Mittel</td><td>Störung, Sie können aber weiterarbeiten</td></tr><tr><td>Hoch</td><td>Wichtige Arbeit ist deutlich behindert</td></tr><tr><td>Kritisch</td><td>Totalausfall oder viele Personen betroffen</td></tr></table>

<h2>3. Tickets verfolgen</h2>
<p>Unter <b>Meine Tickets</b> sehen Sie alle Ihre Anfragen mit Status:</p>
<table><tr><th>Status</th><th>Bedeutung</th></tr><tr><td>Offen</td><td>Eingegangen, noch nicht in Arbeit</td></tr><tr><td>In Bearbeitung</td><td>Ein Support-Mitarbeiter arbeitet daran</td></tr><tr><td>Wartet</td><td>Es wird eine Rückmeldung oder ein Ersatzteil erwartet</td></tr><tr><td>Gelöst</td><td>Lösung liegt vor – bitte prüfen und bewerten</td></tr><tr><td>Geschlossen</td><td>Abgeschlossen</td></tr></table>
<p>Im Ticket sehen Sie den Verlauf, können antworten und Dateien nachreichen. Bei Antworten, Statusänderungen und Lösungen erhalten Sie eine Benachrichtigung (Glocke links, bei eingerichteter E-Mail auch per Mail).</p>
%(ticket)s
<h2>4. Lösung bewerten, Ticket wieder öffnen</h2>
<p>Ist das Ticket <b>Gelöst</b>, vergeben Sie 1–5 Sterne. Besteht das Problem weiter, antworten Sie einfach im Ticket – es wird wieder geöffnet.</p>

<h2>5. Profil und Datenschutz</h2>
<ul><li><b>Profil:</b> Name, Telefon, Passwort, Sprache (Deutsch/Englisch) und Benachrichtigungen ändern. Hell-/Dunkelmodus über das Symbol oben.</li>
<li><b>Zwei-Faktor-Anmeldung:</b> zusätzlicher Schutz mit Authenticator-App (empfohlen).</li>
<li><b>Meine Daten:</b> Export aller gespeicherten Daten als Datei; Konto löschen (Daten werden anonymisiert).</li></ul>

<h2>6. Für Support-Mitarbeiter</h2>
%(tickets)s
<h3>Tickets bearbeiten</h3>
<ul><li><b>Alle Tickets</b> filtern nach Status, Priorität, Kategorie, Team, Etikett, Mitarbeiter; Suche über Titel und Beschreibung. Überfällige SLA-Fristen sind markiert.</li>
<li>Im Ticket: <b>Zuweisen</b>, Status/Priorität/Team ändern, <b>Antworten</b> (sichtbar für den Benutzer) oder <b>Interne Notiz</b> (nur Support).</li>
<li><b>Textbausteine</b> fügen häufige Antworten mit einem Klick ein; <b>Etiketten</b> kennzeichnen Tickets frei.</li>
<li><b>Zusammenführen:</b> doppelte Tickets desselben Benutzers werden in ein Ticket überführt.</li>
<li><b>Mehrfachauswahl:</b> in der Ticketliste mehrere Tickets markieren und gemeinsam ändern.</li>
<li><b>Inventar:</b> Gerät mit Ticket verknüpfen – so sehen Sie die Historie je Gerät.</li>
<li><b>Wissensdatenbank:</b> nach einer Lösung einen Artikel schreiben, damit sie nächstes Mal selbst gefunden wird.</li></ul>
%(board)s
<h3>Board</h3>
<p>Das <b>Board</b> zeigt Tickets als Spalten nach Status. Ziehen Sie Karten zwischen den Spalten, um den Status zu ändern.</p>
<h3>Übersicht (Dashboard)</h3>
<p>Offene Tickets, überfällige Fristen, „Meine Aufgaben“ und aktuelle Entwicklung auf einen Blick.</p>
<h3>Telegram (optional)</h3>
<p>Im Profil können Sie Benachrichtigungen per Telegram verbinden, sofern der Administrator die Funktion eingerichtet hat.</p>
""" % {"login": shot("login-de.png"), "ticket": shot("ticket-de.png"), "tickets": shot("tickets-de.png"),
       "board": shot("board-de.png")}


def main():
    from playwright.sync_api import sync_playwright
    docs = [("Installationsanleitung", "Windows Server / Windows 10/11", INSTALL, "01-Installationsanleitung.pdf"),
            ("Administrator-Handbuch", "Einrichtung und Verwaltung", ADMIN, "02-Administrator-Handbuch.pdf"),
            ("Benutzerhandbuch", "Tickets erstellen und bearbeiten", USER, "03-Benutzerhandbuch.pdf")]
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for title, sub, body, fname in docs:
            pg = browser.new_page()
            pg.set_content(page(title, sub, body))
            pg.pdf(path=str(OUT / fname), format="A4", print_background=True, prefer_css_page_size=True,
                   display_header_footer=True, header_template="<span></span>",
                   footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#666">'
                                   + PRODUCT + " – " + title + ' – Seite <span class="pageNumber"></span> von <span class="totalPages"></span></div>')
            pg.close()
        browser.close()
    print("PDFs in", OUT)


if __name__ == "__main__":
    main()
