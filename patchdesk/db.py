import sqlite3

import click
from flask import current_app, g

DEFAULT_CATEGORIES = [
    ("Hardware", "Hardware"),
    ("Software", "Software"),
    ("Netzwerk & VPN", "Network & VPN"),
    ("Konto & Zugriff", "Account & access"),
    ("E-Mail", "Email"),
    ("Drucker", "Printers"),
    ("Sonstiges", "Other"),
]


def get_db():
    if "db" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE"])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


# Spalten, die nach Version 1 dazugekommen sind. Bestehende Datenbanken werden beim Start
# automatisch erweitert (ALTER TABLE), vorhandene Daten bleiben unverändert.
NEW_COLUMNS = {
    "users": [
        ("totp_secret", "TEXT"),
        ("totp_enabled", "INTEGER NOT NULL DEFAULT 0"),
        ("totp_last", "INTEGER NOT NULL DEFAULT 0"),
        ("recovery_codes", "TEXT"),
        ("telegram_chat_id", "TEXT"),
        ("telegram_notify", "INTEGER NOT NULL DEFAULT 1"),
        ("phone", "TEXT"),
        # Bestehende Konten gelten als bestätigt und freigegeben (Standard 1)
        ("email_verified", "INTEGER NOT NULL DEFAULT 1"),
        ("approved", "INTEGER NOT NULL DEFAULT 1"),
        ("consent_at", "TEXT"),
        ("consent_version", "TEXT"),
    ],
    "tickets": [
        ("team_id", "INTEGER"),
        ("merged_into", "INTEGER"),
        ("first_response_at", "TEXT"),
    ],
    "categories": [("team_id", "INTEGER")],
}


def migrate(conn):
    added = set()
    for table, cols in NEW_COLUMNS.items():
        have = {r["name"] for r in conn.execute("PRAGMA table_info(%s)" % table)}
        for name, decl in cols:
            if name not in have:
                conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, name, decl))
                added.add((table, name))
    if ("tickets", "first_response_at") in added:  # bestehende Tickets nachtragen
        conn.execute(
            "UPDATE tickets SET first_response_at = (SELECT MIN(c.created_at) FROM comments c"
            " JOIN users u ON u.id = c.user_id WHERE c.ticket_id = tickets.id"
            " AND c.internal = 0 AND u.role IN ('agent','admin'))")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_tickets_team ON tickets(team_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_tickets_merged ON tickets(merged_into)")


def init_db():
    """Legt Tabellen an (idempotent), migriert ältere Datenbanken und füllt Standard-Kategorien."""
    conn = get_db()
    conn.execute("PRAGMA journal_mode = WAL")
    with current_app.open_resource("schema.sql") as f:
        conn.executescript(f.read().decode("utf-8"))
    migrate(conn)
    if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
        for i, (de, en) in enumerate(DEFAULT_CATEGORIES):
            conn.execute(
                "INSERT INTO categories(name_de, name_en, sort) VALUES (?,?,?)",
                (de, en, i),
            )
    conn.commit()


def init_app(app):
    app.teardown_appcontext(close_db)

    @app.cli.command("init-db")
    def init_db_command():
        init_db()
        click.echo("Datenbank bereit / database ready.")

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Datenbank vorher löschen / wipe first")
    def seed_command(reset):
        from .seed import run

        run(reset=reset)
