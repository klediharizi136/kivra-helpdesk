"""Geschäftslogik: Tickets, Kommentare, Statuswechsel, SLA, Benachrichtigungen."""
import json

from flask import current_app

from . import audit, mailer, settings, sla, telegram
from .db import get_db
from .i18n import localize_params, tl
from .timeutil import now_str

STATUSES = ("open", "in_progress", "waiting", "resolved", "closed")
ACTIVE = ("open", "in_progress", "waiting")
PRIORITIES = (1, 2, 3, 4)
STAFF = ("agent", "admin")


def ticket_no(ticket_id):
    return "PD-%04d" % ticket_id


def sla_hours(priority):
    return settings.sla_hours(priority)


def get_ticket_row(ticket_id):
    return get_db().execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()


def log_event(ticket_id, user_id, kind, detail=None, now=None):
    get_db().execute(
        "INSERT INTO events(ticket_id, user_id, kind, detail, created_at) VALUES (?,?,?,?,?)",
        (ticket_id, user_id, kind, json.dumps(detail or {}), now or now_str()),
    )


def staff_ids(exclude=None):
    rows = get_db().execute(
        "SELECT id FROM users WHERE role IN ('agent','admin') AND active=1"
    ).fetchall()
    return [r["id"] for r in rows if r["id"] != exclude]


def team_staff_ids(team_id, exclude=None):
    """Mitglieder des Teams (aktive Agents/Admins); ohne Team oder ohne Mitglieder: alle."""
    if team_id:
        rows = get_db().execute(
            "SELECT u.id FROM team_members m JOIN users u ON u.id = m.user_id"
            " WHERE m.team_id=? AND u.active=1 AND u.role IN ('agent','admin')", (team_id,)
        ).fetchall()
        ids = [r["id"] for r in rows if r["id"] != exclude]
        if rows:
            return ids
    return staff_ids(exclude)


def notify(user_id, ticket, key, params=None, email=True, inapp=True, now=None):
    db = get_db()
    user = db.execute(
        "SELECT id, email, lang, active, email_notify, telegram_chat_id, telegram_notify"
        " FROM users WHERE id=?", (user_id,)
    ).fetchone()
    if not user or not user["active"]:
        return
    now = now or now_str()
    params = {"number": ticket_no(ticket["id"]), "title": ticket["title"], **(params or {})}
    if inapp:
        db.execute(
            "INSERT INTO notifications(user_id, ticket_id, key, params, created_at) VALUES (?,?,?,?,?)",
            (user_id, ticket["id"], key, json.dumps(params), now),
        )
    if email and user["email_notify"]:
        lang = user["lang"]
        p = localize_params(lang, params)
        base = settings.base_url()
        subject = "[%s] %s" % (p["number"], tl(lang, "mail.subject." + key, **p))
        body = "%s\n\n%s/tickets/%d\n\n%s" % (
            tl(lang, "n." + key, **p), base, ticket["id"], tl(lang, "mail.footer"))
        mailer.queue(user["email"], subject, body, now)
    if user["telegram_chat_id"] and user["telegram_notify"] and telegram.enabled():
        lang = user["lang"]
        p = localize_params(lang, params)
        base = settings.base_url()
        telegram.send(user["telegram_chat_id"], "[%s] %s\n%s/tickets/%d" % (
            p["number"], tl(lang, "n." + key, **p), base, ticket["id"]))


def create_ticket(requester, title, description, category_id, priority, now=None, asset_id=None):
    db = get_db()
    now = now or now_str()
    priority = int(priority)
    cat = db.execute("SELECT team_id FROM categories WHERE id=?", (category_id,)).fetchone()
    team_id = cat["team_id"] if cat else None
    if team_id and not db.execute("SELECT 1 FROM teams WHERE id=? AND active=1", (team_id,)).fetchone():
        team_id = None
    cur = db.execute(
        "INSERT INTO tickets(title, description, category_id, priority, status, requester_id,"
        " created_at, updated_at, due_at, team_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (title, description, category_id, priority, "open", requester["id"], now, now,
         sla.compute_due(now, priority), team_id),
    )
    tid = cur.lastrowid
    log_event(tid, requester["id"], "created", {}, now)
    if asset_id:
        asset = db.execute("SELECT * FROM assets WHERE id=? AND assigned_to=?",
                           (asset_id, requester["id"])).fetchone()
        if asset:
            db.execute("INSERT OR IGNORE INTO ticket_assets(ticket_id, asset_id) VALUES (?,?)",
                       (tid, asset["id"]))
            log_event(tid, requester["id"], "asset_link", {"asset": asset_label(asset)}, now)
    ticket = get_ticket_row(tid)
    notify(requester["id"], ticket, "created", inapp=False, now=now)
    for uid in team_staff_ids(team_id, exclude=requester["id"]):
        notify(uid, ticket, "new", {"actor": requester["name"]}, email=False, now=now)
    if team_id:
        team = db.execute("SELECT name, telegram_chat_id FROM teams WHERE id=?", (team_id,)).fetchone()
        if team and team["telegram_chat_id"]:
            base = settings.base_url()
            telegram.send(team["telegram_chat_id"], "\U0001F3AB %s · %s\n%s\n%s/tickets/%d" % (
                ticket_no(tid), team["name"], title, base, tid))
    db.commit()
    return tid


def asset_label(asset):
    return "%s %s" % ("IT-%04d" % asset["id"], asset["name"])


def add_comment(ticket_id, user, body, internal=False, now=None):
    db = get_db()
    now = now or now_str()
    ticket = get_ticket_row(ticket_id)
    cur = db.execute(
        "INSERT INTO comments(ticket_id, user_id, body, internal, created_at) VALUES (?,?,?,?,?)",
        (ticket_id, user["id"], body, 1 if internal else 0, now),
    )
    db.execute("UPDATE tickets SET updated_at=? WHERE id=?", (now, ticket_id))
    if (not internal and user["role"] in STAFF and user["id"] != ticket["requester_id"]
            and ticket["first_response_at"] is None):
        db.execute("UPDATE tickets SET first_response_at=? WHERE id=?", (now, ticket_id))
    params = {"actor": user["name"]}
    assignee = ticket["assignee_id"]
    if internal:
        if assignee and assignee != user["id"]:
            notify(assignee, ticket, "note", params, now=now)
    elif user["id"] == ticket["requester_id"]:
        targets = [assignee] if assignee else staff_ids(exclude=user["id"])
        for uid in targets:
            notify(uid, ticket, "reply", params, email=bool(assignee), now=now)
    else:
        notify(ticket["requester_id"], ticket, "reply", params, now=now)
        if assignee and assignee != user["id"]:
            notify(assignee, ticket, "reply", params, email=False, now=now)
    db.commit()
    return cur.lastrowid


def assign(ticket_id, actor, assignee_id, now=None):
    """Weist zu (assignee_id=None entfernt die Zuweisung). Gibt True bei Änderung zurück."""
    db = get_db()
    now = now or now_str()
    ticket = get_ticket_row(ticket_id)
    if assignee_id == ticket["assignee_id"]:
        return False
    target = None
    if assignee_id is not None:
        target = db.execute(
            "SELECT id, name FROM users WHERE id=? AND active=1 AND role IN ('agent','admin')",
            (assignee_id,),
        ).fetchone()
        if target is None:
            return False
    db.execute("UPDATE tickets SET assignee_id=?, updated_at=? WHERE id=?",
               (assignee_id, now, ticket_id))
    if target:
        log_event(ticket_id, actor["id"], "assigned", {"to": target["name"]}, now)
        if target["id"] != actor["id"]:
            notify(target["id"], ticket, "assigned", {"actor": actor["name"]}, now=now)
    else:
        log_event(ticket_id, actor["id"], "unassigned", {}, now)
    db.commit()
    return True


def change_priority(ticket_id, actor, priority, now=None):
    db = get_db()
    now = now or now_str()
    priority = int(priority)
    ticket = get_ticket_row(ticket_id)
    if priority == ticket["priority"] or priority not in PRIORITIES:
        return False
    due = sla.compute_due(ticket["created_at"], priority)
    db.execute(
        "UPDATE tickets SET priority=?, due_at=?, sla_alerted=0, updated_at=? WHERE id=?",
        (priority, due, now, ticket_id),
    )
    log_event(ticket_id, actor["id"], "priority", {"from": ticket["priority"], "to": priority}, now)
    db.commit()
    return True


def change_category(ticket_id, actor, category_id, now=None):
    db = get_db()
    now = now or now_str()
    ticket = get_ticket_row(ticket_id)
    if category_id == ticket["category_id"]:
        return False
    db.execute("UPDATE tickets SET category_id=?, updated_at=? WHERE id=?",
               (category_id, now, ticket_id))
    log_event(ticket_id, actor["id"], "category",
              {"from": ticket["category_id"], "to": category_id}, now)
    db.commit()
    return True


def change_status(ticket_id, actor, new_status, now=None):
    db = get_db()
    now = now or now_str()
    ticket = get_ticket_row(ticket_id)
    old = ticket["status"]
    if new_status not in STATUSES or new_status == old:
        return False
    sets = {"status": new_status, "updated_at": now}
    if new_status == "resolved":
        sets.update(resolved_at=now, closed_at=None)
    elif new_status == "closed":
        sets.update(closed_at=now)
    else:  # wieder geöffnet
        sets.update(resolved_at=None, closed_at=None, sla_alerted=0)
    cols = ", ".join("%s=?" % c for c in sets)
    db.execute("UPDATE tickets SET %s WHERE id=?" % cols, (*sets.values(), ticket_id))
    log_event(ticket_id, actor["id"], "status", {"from": old, "to": new_status}, now)
    if (new_status == "in_progress" and ticket["assignee_id"] is None
            and actor["role"] in STAFF):
        db.execute("UPDATE tickets SET assignee_id=? WHERE id=?", (actor["id"], ticket_id))
        log_event(ticket_id, actor["id"], "assigned", {"to": actor["name"]}, now)
    ticket = get_ticket_row(ticket_id)
    params = {"actor": actor["name"], "status": new_status}
    key = "resolved" if new_status == "resolved" else "status"
    if actor["id"] != ticket["requester_id"]:
        notify(ticket["requester_id"], ticket, key, params, now=now)
    elif ticket["assignee_id"] and ticket["assignee_id"] != actor["id"]:
        notify(ticket["assignee_id"], ticket, "status", params, email=False, now=now)
    db.commit()
    return True


def rate(ticket_id, actor, stars, comment="", now=None):
    db = get_db()
    now = now or now_str()
    ticket = get_ticket_row(ticket_id)
    if ticket["rating"] is not None or ticket["status"] not in ("resolved", "closed"):
        return False
    if stars not in (1, 2, 3, 4, 5):
        return False
    db.execute("UPDATE tickets SET rating=?, rating_comment=?, updated_at=? WHERE id=?",
               (stars, comment or None, now, ticket_id))
    log_event(ticket_id, actor["id"], "rated", {"stars": stars}, now)
    if ticket["assignee_id"]:
        notify(ticket["assignee_id"], ticket, "rated",
               {"actor": actor["name"], "stars": stars}, email=False, now=now)
    db.commit()
    return True


def check_sla(now=None):
    """Meldet überfällige Tickets genau einmal (Ereignis + Benachrichtigung)."""
    db = get_db()
    now = now or now_str()
    rows = db.execute(
        "SELECT * FROM tickets WHERE status IN ('open','in_progress') AND due_at < ? AND sla_alerted=0",
        (now,),
    ).fetchall()
    for t in rows:
        db.execute("UPDATE tickets SET sla_alerted=1 WHERE id=?", (t["id"],))
        log_event(t["id"], None, "sla", {}, now)
        if t["assignee_id"]:
            notify(t["assignee_id"], t, "sla", now=now)
        else:
            for uid in staff_ids():
                notify(uid, t, "sla", email=False, now=now)
    if rows:
        db.commit()
    return len(rows)


# ----------------------------------------------------------------- Teams
def change_team(ticket_id, actor, team_id, now=None):
    db = get_db()
    now = now or now_str()
    ticket = get_ticket_row(ticket_id)
    if team_id == ticket["team_id"]:
        return False
    name = None
    if team_id is not None:
        team = db.execute("SELECT name FROM teams WHERE id=? AND active=1", (team_id,)).fetchone()
        if team is None:
            return False
        name = team["name"]
    old = db.execute("SELECT name FROM teams WHERE id=?", (ticket["team_id"],)).fetchone()
    db.execute("UPDATE tickets SET team_id=?, updated_at=? WHERE id=?", (team_id, now, ticket_id))
    log_event(ticket_id, actor["id"], "team",
              {"from": old["name"] if old else "–", "to": name or "–"}, now)
    db.commit()
    return True


# ---------------------------------------------------------------- Etiketten
def clean_tag(name):
    return " ".join((name or "").split())[:30]


def add_tag(ticket_id, actor, name, now=None):
    db = get_db()
    now = now or now_str()
    name = clean_tag(name)
    if not name:
        return False
    row = db.execute("SELECT * FROM tags WHERE name=?", (name,)).fetchone()
    if row is None:
        n = db.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
        cur = db.execute("INSERT INTO tags(name, color) VALUES (?,?)", (name, n % 6 + 1))
        tag_id, name = cur.lastrowid, name
    else:
        tag_id, name = row["id"], row["name"]
    cur = db.execute("INSERT OR IGNORE INTO ticket_tags(ticket_id, tag_id) VALUES (?,?)",
                     (ticket_id, tag_id))
    if cur.rowcount:
        db.execute("UPDATE tickets SET updated_at=? WHERE id=?", (now, ticket_id))
        log_event(ticket_id, actor["id"], "tag_add", {"tag": name}, now)
    db.commit()
    return bool(cur.rowcount)


def remove_tag(ticket_id, actor, tag_id, now=None):
    db = get_db()
    now = now or now_str()
    tag = db.execute("SELECT * FROM tags WHERE id=?", (tag_id,)).fetchone()
    if tag is None:
        return False
    cur = db.execute("DELETE FROM ticket_tags WHERE ticket_id=? AND tag_id=?", (ticket_id, tag_id))
    if cur.rowcount:
        db.execute("UPDATE tickets SET updated_at=? WHERE id=?", (now, ticket_id))
        log_event(ticket_id, actor["id"], "tag_remove", {"tag": tag["name"]}, now)
    db.commit()
    return bool(cur.rowcount)


# ------------------------------------------------------------- Zusammenführen
def merge_error(source_id, target_id):
    """None, wenn zusammenführbar; sonst i18n-Schlüssel des Grundes."""
    if source_id == target_id:
        return "merge.err_same"
    src, dst = get_ticket_row(source_id), get_ticket_row(target_id)
    if src is None or dst is None:
        return "merge.err_missing"
    if src["merged_into"] or dst["merged_into"]:
        return "merge.err_already"
    if src["requester_id"] != dst["requester_id"]:
        return "merge.err_requester"
    if dst["status"] == "closed":
        return "merge.err_closed"
    return None


def merge_tickets(source_id, target_id, actor, now=None):
    """Verschiebt Kommentare, Anhänge, Etiketten und Geräte von `source` nach `target`
    und schließt `source`. Nur für Tickets derselben meldenden Person erlaubt."""
    db = get_db()
    now = now or now_str()
    if merge_error(source_id, target_id):
        return False
    src, dst = get_ticket_row(source_id), get_ticket_row(target_id)
    db.execute("UPDATE comments SET ticket_id=? WHERE ticket_id=?", (target_id, source_id))
    db.execute("UPDATE attachments SET ticket_id=? WHERE ticket_id=?", (target_id, source_id))
    db.execute("INSERT OR IGNORE INTO ticket_tags(ticket_id, tag_id)"
               " SELECT ?, tag_id FROM ticket_tags WHERE ticket_id=?", (target_id, source_id))
    db.execute("INSERT OR IGNORE INTO ticket_assets(ticket_id, asset_id)"
               " SELECT ?, asset_id FROM ticket_assets WHERE ticket_id=?", (target_id, source_id))
    # Die ursprüngliche Beschreibung bleibt als Kommentar erhalten.
    db.execute("INSERT INTO comments(ticket_id, user_id, body, internal, created_at)"
               " VALUES (?,?,?,0,?)",
               (target_id, src["requester_id"], src["description"], src["created_at"]))
    db.execute("UPDATE tickets SET status='closed', closed_at=?, merged_into=?, updated_at=?"
               " WHERE id=?", (now, target_id, now, source_id))
    db.execute("UPDATE tickets SET updated_at=? WHERE id=?", (now, target_id))
    log_event(source_id, actor["id"], "merged", {"number": ticket_no(target_id)}, now)
    log_event(target_id, actor["id"], "merged_in", {"number": ticket_no(source_id)}, now)
    db.commit()
    return True


# ------------------------------------------------------------------ Geräte
def delete_tickets(ids, actor):
    """Löscht Tickets endgültig (samt Kommentaren, Verlauf, Anhängen inkl. Dateien). → Anzahl."""
    import os
    from flask import current_app
    db = get_db()
    n = 0
    for tid in ids:
        row = db.execute("SELECT id, title FROM tickets WHERE id=?", (tid,)).fetchone()
        if row is None:
            continue
        files = [r["stored_name"] for r in db.execute(
            "SELECT stored_name FROM attachments WHERE ticket_id=?", (tid,))]
        db.execute("UPDATE tickets SET merged_into=NULL WHERE merged_into=?", (tid,))
        db.execute("DELETE FROM tickets WHERE id=?", (tid,))  # Kommentare, Verlauf, Anhänge: CASCADE
        db.commit()
        for name in files:
            try:
                os.remove(os.path.join(current_app.config["UPLOAD_FOLDER"], os.path.basename(name)))
            except OSError:
                pass
        audit.log("ticket_delete", "ticket", tid, row["title"][:80])
        n += 1
    return n


def link_asset(ticket_id, actor, asset_id, now=None):
    db = get_db()
    now = now or now_str()
    asset = db.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
    if asset is None:
        return False
    cur = db.execute("INSERT OR IGNORE INTO ticket_assets(ticket_id, asset_id) VALUES (?,?)",
                     (ticket_id, asset_id))
    if cur.rowcount:
        db.execute("UPDATE tickets SET updated_at=? WHERE id=?", (now, ticket_id))
        log_event(ticket_id, actor["id"], "asset_link", {"asset": asset_label(asset)}, now)
    db.commit()
    return bool(cur.rowcount)


def unlink_asset(ticket_id, actor, asset_id, now=None):
    db = get_db()
    now = now or now_str()
    asset = db.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
    cur = db.execute("DELETE FROM ticket_assets WHERE ticket_id=? AND asset_id=?",
                     (ticket_id, asset_id))
    if cur.rowcount and asset:
        db.execute("UPDATE tickets SET updated_at=? WHERE id=?", (now, ticket_id))
        log_event(ticket_id, actor["id"], "asset_unlink", {"asset": asset_label(asset)}, now)
    db.commit()
    return bool(cur.rowcount)


# --------------------------------------------------------------------- SLA
def recompute_due_all():
    """Berechnet die Fristen aller nicht abgeschlossenen Tickets nach den aktuellen Einstellungen."""
    db = get_db()
    rows = db.execute(
        "SELECT id, created_at, priority, due_at FROM tickets"
        " WHERE status IN ('open','in_progress','waiting')").fetchall()
    now = now_str()
    n = 0
    for r in rows:
        due = sla.compute_due(r["created_at"], r["priority"])
        if due != r["due_at"]:
            db.execute("UPDATE tickets SET due_at=?, sla_alerted=? WHERE id=?",
                       (due, 0 if due > now else 1, r["id"]))
            n += 1
    db.commit()
    return n
