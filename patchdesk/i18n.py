"""Zweisprachige Oberfläche (Deutsch / English).

Alle Texte stehen in EINER Tabelle (key, de, en) – so kann keine Übersetzung fehlen
(ein Test prüft das zusätzlich)."""
import json

from flask import g, request, session

LANGS = ("de", "en")
DEFAULT = "de"

_ROWS = [
    # --- Navigation -------------------------------------------------------
    ("nav.dashboard", "Übersicht", "Dashboard"),
    ("nav.tickets_all", "Alle Tickets", "All tickets"),
    ("nav.tickets_mine", "Meine Tickets", "My tickets"),
    ("nav.new", "Neues Ticket", "New ticket"),
    ("nav.board", "Board", "Board"),
    ("nav.notifications", "Benachrichtigungen", "Notifications"),
    ("nav.admin", "Verwaltung", "Administration"),
    ("nav.users", "Benutzer", "Users"),
    ("nav.categories", "Kategorien", "Categories"),
    ("nav.outbox", "E-Mail-Ausgang", "Email outbox"),
    ("nav.logout", "Abmelden", "Sign out"),
    ("nav.profile", "Profil", "Profile"),
    ("a11y.skip", "Zum Inhalt springen", "Skip to content"),
    # --- Status, Priorität, Rollen ---------------------------------------
    ("status.open", "Offen", "Open"),
    ("status.in_progress", "In Bearbeitung", "In progress"),
    ("status.waiting", "Wartet", "Waiting"),
    ("status.resolved", "Gelöst", "Resolved"),
    ("status.closed", "Geschlossen", "Closed"),
    ("prio.1", "Niedrig", "Low"),
    ("prio.2", "Mittel", "Medium"),
    ("prio.3", "Hoch", "High"),
    ("prio.4", "Kritisch", "Critical"),
    ("prio.hint.1", "Frage oder Wunsch, kein Zeitdruck", "Question or request, no rush"),
    ("prio.hint.2", "Stört die Arbeit, Umgehung möglich", "Slows work down, workaround exists"),
    ("prio.hint.3", "Arbeit stark eingeschränkt", "Work is seriously blocked"),
    ("prio.hint.4", "Ausfall, mehrere Personen betroffen", "Outage affecting several people"),
    ("role.user", "Benutzer", "User"),
    ("role.agent", "Support", "Support agent"),
    ("role.admin", "Administrator", "Administrator"),
    ("lang.de", "Deutsch", "German"),
    ("lang.en", "Englisch", "English"),
    # --- Felder -----------------------------------------------------------
    ("f.no", "Nr.", "No."),
    ("f.title", "Titel", "Title"),
    ("f.status", "Status", "Status"),
    ("f.priority", "Priorität", "Priority"),
    ("f.category", "Kategorie", "Category"),
    ("f.requester", "Gemeldet von", "Requester"),
    ("f.assignee", "Zugewiesen an", "Assignee"),
    ("f.unassigned", "Nicht zugewiesen", "Unassigned"),
    ("f.created", "Erstellt", "Created"),
    ("f.updated", "Aktualisiert", "Updated"),
    ("f.due", "Fällig", "Due"),
    ("f.resolved", "Gelöst am", "Resolved"),
    ("f.sla", "SLA", "SLA"),
    ("f.email", "E-Mail-Adresse", "Email address"),
    ("f.name", "Name", "Name"),
    ("f.password", "Passwort", "Password"),
    ("f.password2", "Passwort wiederholen", "Repeat password"),
    ("f.password_current", "Aktuelles Passwort", "Current password"),
    ("f.password_new", "Neues Passwort", "New password"),
    ("f.description", "Beschreibung", "Description"),
    ("f.attachments", "Anhänge", "Attachments"),
    ("f.message", "Nachricht", "Message"),
    ("f.role", "Rolle", "Role"),
    ("f.active", "Aktiv", "Active"),
    ("f.sort", "Sortierung", "Sort by"),
    # --- Oberfläche -------------------------------------------------------
    ("ui.apply", "Filtern", "Apply"),
    ("ui.reset", "Zurücksetzen", "Reset"),
    ("ui.save", "Speichern", "Save"),
    ("ui.cancel", "Abbrechen", "Cancel"),
    ("ui.choose", "Bitte wählen", "Choose…"),
    ("ui.search", "Suchen", "Search"),
    ("ui.search_hint", "Titel, Text oder Nummer", "Title, text or number"),
    ("ui.export", "CSV-Export", "Export CSV"),
    ("ui.filters", "Filter", "Filters"),
    ("ui.language", "Sprache", "Language"),
    ("ui.theme", "Hell/Dunkel wechseln", "Switch light/dark"),
    ("ui.navigation", "Navigation", "Navigation"),
    ("ui.prev", "Zurück", "Previous"),
    ("ui.next", "Weiter", "Next"),
    ("ui.page_of", "Seite {page} von {pages}", "Page {page} of {pages}"),
    ("ui.pages", "Seiten", "Pages"),
    ("ui.mark_read", "Alle als gelesen markieren", "Mark all as read"),
    ("ui.create_ticket", "Ticket erstellen", "Create ticket"),
    ("ui.send", "Senden", "Send"),
    ("ui.send_rating", "Bewertung senden", "Send rating"),
    ("ui.reopen", "Wieder öffnen", "Reopen"),
    ("ui.close_ticket", "Ticket schließen", "Close ticket"),
    ("ui.assign_me", "Mir zuweisen", "Assign to me"),
    ("unit.h", "Std.", "h"),
    ("unit.min", "Min.", "min"),
    ("unit.d", "Tg.", "d"),
    # --- Filter / Sortierung ---------------------------------------------
    ("filter.active", "Aktive Tickets", "Active tickets"),
    ("filter.all", "Alle Status", "All statuses"),
    ("filter.any", "Alle", "Any"),
    ("filter.me", "Mir zugewiesen", "Assigned to me"),
    ("filter.overdue", "Nur überfällige", "Overdue only"),
    ("sort.updated", "Zuletzt aktualisiert", "Recently updated"),
    ("sort.created", "Neueste zuerst", "Newest first"),
    ("sort.priority", "Priorität", "Priority"),
    ("sort.due", "Fälligkeit", "Due date"),
    ("sort.id", "Ticketnummer", "Ticket number"),
    # --- Hinweise ---------------------------------------------------------
    ("hint.password", "Mindestens 8 Zeichen.", "At least 8 characters."),
    ("hint.title", "z. B. „VPN verbindet nicht“", "e.g. “VPN will not connect”"),
    ("hint.description", "Was ist passiert? Seit wann? Welche Fehlermeldung erscheint?",
     "What happened? Since when? Which error message do you see?"),
    ("hint.priority", "Der Support kann die Priorität anpassen.",
     "Support may adjust the priority."),
    ("hint.attachments", "Max. 5 MB pro Datei. Erlaubt: Bilder, PDF, Text, Logs, Office-Dateien, ZIP.",
     "Max. 5 MB per file. Allowed: images, PDF, text, logs, Office files, ZIP."),
    ("hint.reply", "Antwort schreiben …", "Write a reply…"),
    # --- Anmeldung --------------------------------------------------------
    ("auth.login", "Anmelden", "Sign in"),
    ("auth.login_lead", "Melden Sie sich an, um Tickets zu erstellen und zu verfolgen.",
     "Sign in to create and follow your tickets."),
    ("auth.register", "Konto erstellen", "Create account"),
    ("auth.register_lead", "Mit einem Konto verfolgen Sie Ihre Anfragen an einem Ort.",
     "With an account you can follow your requests in one place."),
    ("auth.register_first", "Das erste Konto wird automatisch Administrator.",
     "The first account automatically becomes administrator."),
    ("auth.no_account", "Noch kein Konto?", "No account yet?"),
    ("auth.have_account", "Schon registriert?", "Already registered?"),
    ("auth.invalid", "E-Mail-Adresse oder Passwort stimmt nicht.",
     "Email address or password is incorrect."),
    ("auth.locked", "Zu viele Fehlversuche. Bitte warten Sie einige Minuten.",
     "Too many failed attempts. Please wait a few minutes."),
    ("auth.tagline", "Jede Anfrage im Blick – von der Meldung bis zur Lösung.",
     "Every request in view, from report to resolution."),
    # --- Validierung ------------------------------------------------------
    ("val.name", "Bitte geben Sie einen Namen ein (max. 80 Zeichen).",
     "Please enter a name (max. 80 characters)."),
    ("val.email", "Bitte geben Sie eine gültige E-Mail-Adresse ein.",
     "Please enter a valid email address."),
    ("val.email_taken", "Diese E-Mail-Adresse ist bereits registriert.",
     "This email address is already registered."),
    ("val.password_short", "Das Passwort braucht mindestens 8 Zeichen.",
     "The password needs at least 8 characters."),
    ("val.password_match", "Die Passwörter stimmen nicht überein.", "The passwords do not match."),
    ("val.password_wrong", "Das aktuelle Passwort stimmt nicht.",
     "The current password is incorrect."),
    ("val.title", "Der Titel braucht 3 bis 140 Zeichen.", "The title needs 3 to 140 characters."),
    ("val.description", "Die Beschreibung braucht 10 bis 8000 Zeichen.",
     "The description needs 10 to 8000 characters."),
    ("val.category", "Bitte wählen Sie eine Kategorie.", "Please choose a category."),
    ("val.priority", "Bitte wählen Sie eine Priorität.", "Please choose a priority."),
    ("val.closed", "Dieses Ticket ist geschlossen. Öffnen Sie es wieder, um zu antworten.",
     "This ticket is closed. Reopen it to reply."),
    ("val.comment", "Bitte schreiben Sie eine Nachricht (max. 8000 Zeichen).",
     "Please write a message (max. 8000 characters)."),
    ("val.rating", "Bitte wählen Sie 1 bis 5 Sterne.", "Please choose 1 to 5 stars."),
    ("val.role", "Bitte wählen Sie eine Rolle.", "Please choose a role."),
    ("val.category_name", "Beide Namen (Deutsch und Englisch) sind nötig, max. 60 Zeichen.",
     "Both names (German and English) are required, max. 60 characters."),
    ("att.bad_type", "„{name}“ wurde nicht hochgeladen: Dateityp nicht erlaubt.",
     "“{name}” was not uploaded: file type not allowed."),
    ("att.too_big", "„{name}“ wurde nicht hochgeladen: größer als 5 MB.",
     "“{name}” was not uploaded: larger than 5 MB."),
    # --- Meldungen --------------------------------------------------------
    ("flash.welcome", "Willkommen bei Patchdesk!", "Welcome to Patchdesk!"),
    ("flash.welcome_admin", "Willkommen! Sie sind der erste Benutzer und damit Administrator.",
     "Welcome! You are the first user and therefore the administrator."),
    ("flash.saved", "Änderungen gespeichert.", "Changes saved."),
    ("flash.nochange", "Keine Änderungen vorgenommen.", "No changes made."),
    ("flash.password_changed", "Passwort geändert.", "Password changed."),
    ("flash.ticket_created", "Ticket {number} wurde erstellt.", "Ticket {number} was created."),
    ("flash.note_added", "Interne Notiz gespeichert.", "Internal note saved."),
    ("flash.reply_sent", "Antwort gesendet.", "Reply sent."),
    ("flash.status_set", "Status: {status}.", "Status: {status}."),
    ("flash.assigned_me", "Das Ticket ist Ihnen zugewiesen.", "The ticket is assigned to you."),
    ("flash.rated", "Danke für Ihre Bewertung!", "Thank you for your rating!"),
    ("flash.user_created", "Benutzer angelegt.", "User created."),
    ("confirm.close", "Ticket wirklich schließen?", "Really close this ticket?"),
    # --- Dashboard --------------------------------------------------------
    ("dash.by_status", "Tickets nach Status", "Tickets by status"),
    ("dash.overdue", "Überfällig", "Overdue"),
    ("dash.unassigned", "Nicht zugewiesen", "Unassigned"),
    ("dash.mine", "Meine offenen", "My open tickets"),
    ("dash.avg_time", "Ø Lösungszeit (30 Tage)", "Avg. resolution time (30 days)"),
    ("dash.rating", "Zufriedenheit", "Satisfaction"),
    ("dash.last14", "Letzte 14 Tage", "Last 14 days"),
    ("dash.created", "Erstellt", "Created"),
    ("dash.resolved", "Gelöst", "Resolved"),
    ("dash.workload", "Auslastung", "Workload"),
    ("dash.no_workload", "Keine aktiven zugewiesenen Tickets.", "No active assigned tickets."),
    ("dash.by_priority", "Aktive nach Priorität", "Active by priority"),
    ("dash.attention", "Braucht Aufmerksamkeit", "Needs attention"),
    ("dash.all_clear", "Nichts überfällig und keine kritischen Tickets offen.",
     "Nothing overdue and no critical tickets open."),
    ("dash.activity", "Letzte Aktivität", "Recent activity"),
    ("dash.no_activity", "Noch keine Aktivität.", "No activity yet."),
    ("dash.hello", "Hallo {name}", "Hello {name}"),
    ("dash.recent", "Zuletzt bearbeitet", "Recently updated"),
    ("dash.empty_user", "Sie haben noch kein Ticket erstellt. Beschreiben Sie Ihr Problem, wir kümmern uns darum.",
     "You have not created a ticket yet. Describe your problem and we will take care of it."),
    ("tickets.empty", "Keine Tickets gefunden. Passen Sie die Filter an oder erstellen Sie ein neues Ticket.",
     "No tickets found. Adjust the filters or create a new ticket."),
    # --- Ticket-Detail ----------------------------------------------------
    ("ticket.history", "Verlauf", "History"),
    ("ticket.internal", "Interne Notiz", "Internal note"),
    ("ticket.rated", "Bewertung", "Rating"),
    ("ticket.rate_prompt", "Wie zufrieden sind Sie mit der Lösung?", "How satisfied are you with the solution?"),
    ("ticket.rate_comment", "Kommentar (optional)", "Comment (optional)"),
    ("ticket.reply", "Antworten", "Reply"),
    ("ticket.internal_note", "Interne Notiz (für Benutzer nicht sichtbar)",
     "Internal note (not visible to the requester)"),
    ("ticket.then_status", "Danach Status", "Then set status"),
    ("ticket.keep_status", "Unverändert", "Unchanged"),
    ("ticket.reply_reopens", "Eine Antwort öffnet das Ticket wieder.", "A reply reopens the ticket."),
    ("ticket.closed_note", "Dieses Ticket ist geschlossen. Öffnen Sie es wieder, wenn das Problem erneut auftritt.",
     "This ticket is closed. Reopen it if the problem comes back."),
    ("ticket.details", "Ticketdetails", "Ticket details"),
    ("ticket.manage", "Bearbeiten", "Manage"),
    ("board.hint", "Karten in eine andere Spalte ziehen, um den Status zu ändern.",
     "Drag cards to another column to change the status."),
    ("notif.empty", "Keine Benachrichtigungen.", "No notifications."),
    # --- Profil / Verwaltung ---------------------------------------------
    ("profile.data", "Persönliche Daten", "Personal details"),
    ("profile.email_notify", "Per E-Mail benachrichtigen", "Notify me by email"),
    ("profile.password", "Passwort ändern", "Change password"),
    ("profile.change_password", "Passwort ändern", "Change password"),
    ("admin.add_user", "Benutzer anlegen", "Add user"),
    ("admin.new_password", "Neues Passwort", "New password"),
    ("admin.tickets", "Tickets", "Tickets"),
    ("admin.tickets_hint",
     "Spalte „Tickets“: selbst gemeldet / aktuell offen zugewiesen. Das eigene Konto kann nicht herabgestuft oder deaktiviert werden.",
     "“Tickets” column: reported by the user / currently open and assigned. Your own account cannot be demoted or deactivated."),
    ("admin.add_category", "Kategorie hinzufügen", "Add category"),
    ("admin.outbox_hint",
     "Alle E-Mails werden hier protokolliert. Echter Versand erfolgt nur, wenn ein SMTP-Server konfiguriert ist (siehe README).",
     "All emails are logged here. They are only sent if an SMTP server is configured (see README)."),
    ("admin.outbox_empty", "Noch keine E-Mails.", "No emails yet."),
    ("admin.to", "An", "To"),
    ("admin.subject", "Betreff", "Subject"),
    ("mail.status.sent", "Gesendet", "Sent"),
    ("mail.status.failed", "Fehlgeschlagen", "Failed"),
    ("mail.status.queued", "In Warteschlange", "Queued"),
    ("mail.status.logged", "Nur protokolliert", "Logged only"),
    ("mail.footer", "Diese Nachricht wurde automatisch von Patchdesk gesendet.",
     "This message was sent automatically by Patchdesk."),
    # --- Fehlerseiten -----------------------------------------------------
    ("err.400.title", "Anfrage ungültig", "Invalid request"),
    ("err.400.text", "Die Sitzung ist abgelaufen oder die Anfrage war fehlerhaft. Laden Sie die Seite neu und versuchen Sie es erneut.",
     "Your session expired or the request was malformed. Reload the page and try again."),
    ("err.403.title", "Kein Zugriff", "Access denied"),
    ("err.403.text", "Dafür fehlt Ihnen die Berechtigung.", "You do not have permission to do this."),
    ("err.404.title", "Nicht gefunden", "Not found"),
    ("err.404.text", "Diese Seite oder dieses Ticket gibt es nicht – oder Sie dürfen es nicht sehen.",
     "This page or ticket does not exist, or you are not allowed to see it."),
    ("err.413.title", "Datei zu groß", "File too large"),
    ("err.413.text", "Der Upload ist zu groß. Insgesamt sind maximal 20 MB erlaubt.",
     "The upload is too large. A maximum of 20 MB in total is allowed."),
    ("err.500.title", "Serverfehler", "Server error"),
    ("err.500.text", "Etwas ist schiefgelaufen. Bitte versuchen Sie es später erneut.",
     "Something went wrong. Please try again later."),
    ("err.home", "Zur Übersicht", "Back to dashboard"),
    # --- SLA --------------------------------------------------------------
    ("sla.left", "noch {d}", "{d} left"),
    ("sla.overdue", "{d} überfällig", "{d} overdue"),
    ("sla.paused", "Pausiert", "Paused"),
    ("sla.done", "–", "–"),
    # --- Verlauf-Ereignisse ----------------------------------------------
    ("ev.system", "System", "System"),
    ("ev.created", "{who} hat das Ticket erstellt", "{who} created the ticket"),
    ("ev.status", "{who} hat den Status von „{from}“ auf „{to}“ geändert",
     "{who} changed the status from “{from}” to “{to}”"),
    ("ev.assigned", "{who} hat das Ticket {to} zugewiesen", "{who} assigned the ticket to {to}"),
    ("ev.unassigned", "{who} hat die Zuweisung entfernt", "{who} removed the assignment"),
    ("ev.priority", "{who} hat die Priorität von „{from}“ auf „{to}“ geändert",
     "{who} changed the priority from “{from}” to “{to}”"),
    ("ev.category", "{who} hat die Kategorie von „{from}“ auf „{to}“ geändert",
     "{who} changed the category from “{from}” to “{to}”"),
    ("ev.rated", "{who} hat die Lösung mit {stars} von 5 Sternen bewertet",
     "{who} rated the solution {stars} out of 5 stars"),
    ("ev.sla", "Die SLA-Frist wurde überschritten", "The SLA deadline was exceeded"),
    # --- Benachrichtigungen / E-Mails ------------------------------------
    ("n.created", "Ihr Ticket {number} wurde erfasst: {title}", "Your ticket {number} was received: {title}"),
    ("n.new", "{actor} hat {number} erstellt: {title}", "{actor} created {number}: {title}"),
    ("n.assigned", "{actor} hat Ihnen {number} zugewiesen: {title}", "{actor} assigned {number} to you: {title}"),
    ("n.status", "{actor} hat {number} auf „{status}“ gesetzt", "{actor} set {number} to “{status}”"),
    ("n.resolved", "{number} wurde gelöst: {title}. Bitte bewerten Sie die Lösung im Ticket.",
     "{number} was resolved: {title}. Please rate the solution in the ticket."),
    ("n.reply", "{actor} hat auf {number} geantwortet", "{actor} replied to {number}"),
    ("n.note", "{actor} hat eine interne Notiz zu {number} hinzugefügt", "{actor} added an internal note to {number}"),
    ("n.sla", "SLA-Frist überschritten: {number} {title}", "SLA deadline exceeded: {number} {title}"),
    ("n.rated", "{actor} hat {number} mit {stars}/5 bewertet", "{actor} rated {number} {stars}/5"),
    ("mail.subject.created", "Ticket erfasst", "Ticket received"),
    ("mail.subject.new", "Neues Ticket", "New ticket"),
    ("mail.subject.assigned", "Ticket zugewiesen", "Ticket assigned"),
    ("mail.subject.status", "Statusänderung", "Status change"),
    ("mail.subject.resolved", "Ticket gelöst", "Ticket resolved"),
    ("mail.subject.reply", "Neue Antwort", "New reply"),
    ("mail.subject.note", "Neue interne Notiz", "New internal note"),
    ("mail.subject.sla", "SLA-Frist überschritten", "SLA deadline exceeded"),
    ("mail.subject.rated", "Neue Bewertung", "New rating"),
]

from .i18n_extra import ROWS as _EXTRA  # noqa: E402

_ROWS = _ROWS + _EXTRA
T = {
    "de": {k: de for k, de, _ in _ROWS},
    "en": {k: en for k, _, en in _ROWS},
}


def _brand_name():
    """Firmenname der Installation (je Anfrage zwischengespeichert); sonst „Patchdesk“."""
    try:
        if "_brand" not in g:
            from . import settings
            g._brand = (settings.get("brand_name") or "Patchdesk").strip() or "Patchdesk"
        return g._brand
    except Exception:  # ohne App-/Anfragekontext (z. B. Tests von tl())
        return "Patchdesk"


def tl(lang, key, **kw):
    s = T.get(lang, T[DEFAULT]).get(key) or T["en"].get(key) or key
    if kw:
        try:
            s = s.format(**kw)
        except (KeyError, IndexError):
            pass
    if "Patchdesk" in s:
        b = _brand_name()
        if b != "Patchdesk":
            s = s.replace("Patchdesk", b)
    return s


def t(key, **kw):
    return tl(g.get("lang", DEFAULT), key, **kw)


def pick_language(user):
    chosen = session.get("lang")
    if chosen in LANGS:
        return chosen
    if user and user["lang"] in LANGS:
        return user["lang"]
    return request.accept_languages.best_match(LANGS) or DEFAULT


def cat_name(row):
    if row is None:
        return "–"
    name = row["name_de"] if g.get("lang", DEFAULT) == "de" else row["name_en"]
    return name or "–"


def fmt_hours(hours, lang=None):
    lang = lang or g.get("lang", DEFAULT)
    if hours < 1:
        return "%d %s" % (max(1, int(hours * 60)), tl(lang, "unit.min"))
    if hours < 48:
        return "%d %s" % (round(hours), tl(lang, "unit.h"))
    return "%d %s" % (int(hours // 24), tl(lang, "unit.d"))


def sla_label(info):
    state = info["state"]
    if state in ("ok", "soon"):
        return t("sla.left", d=fmt_hours(info["hours"])) if info["hours"] is not None else "–"
    if state == "overdue":
        return t("sla.overdue", d=fmt_hours(info["hours"]))
    return t("sla." + state)


def localize_params(lang, params):
    p = dict(params)
    if "status" in p:
        p["status"] = tl(lang, "status." + str(p["status"]))
    if "priority" in p:
        p["priority"] = tl(lang, "prio.%s" % p["priority"])
    return p


def _category_name(cid):
    from .db import get_db

    if cid is None:
        return "–"
    row = get_db().execute("SELECT * FROM categories WHERE id=?", (cid,)).fetchone()
    return cat_name(row)


def event_text(ev):
    lang = g.get("lang", DEFAULT)
    d = json.loads(ev["detail"] or "{}")
    kind = ev["kind"]
    p = {"who": ev["name"] or tl(lang, "ev.system")}
    if kind == "status":
        p.update({"from": tl(lang, "status." + d["from"]), "to": tl(lang, "status." + d["to"])})
    elif kind == "priority":
        p.update({"from": tl(lang, "prio.%s" % d["from"]), "to": tl(lang, "prio.%s" % d["to"])})
    elif kind == "category":
        p.update({"from": _category_name(d.get("from")), "to": _category_name(d.get("to"))})
    elif kind == "assigned":
        p["to"] = d.get("to", "")
    elif kind == "rated":
        p["stars"] = d.get("stars", "")
    elif kind == "team":
        p["to"] = d.get("to") or tl(lang, "f.no_team")
    elif kind in ("tag_add", "tag_remove"):
        p["tag"] = d.get("tag", "")
    elif kind in ("merged", "merged_in"):
        p["number"] = d.get("number", "")
    elif kind in ("asset_link", "asset_unlink"):
        p["asset"] = d.get("asset", "")
    return tl(lang, "ev." + kind, **p)


def notif_text(n):
    lang = g.get("lang", DEFAULT)
    params = localize_params(lang, json.loads(n["params"] or "{}"))
    params.setdefault("actor", "")
    return tl(lang, "n." + n["key"], **params)
