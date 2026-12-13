import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tracking.db")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _columns(conn, table):
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def init_db():
    with connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute('''
            CREATE TABLE IF NOT EXISTS seen_items (
                id TEXT PRIMARY KEY,
                source_name TEXT,
                title TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Columns added after the first release: link, kind, published_at.
        cols = _columns(conn, "seen_items")
        for name, decl in (("link", "TEXT"), ("kind", "TEXT"), ("published_at", "TEXT")):
            if name not in cols:
                conn.execute(f"ALTER TABLE seen_items ADD COLUMN {name} {decl}")
        conn.execute('''
            CREATE TABLE IF NOT EXISTS recipients (
                email TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                daily INTEGER NOT NULL DEFAULT 1,
                instant INTEGER NOT NULL DEFAULT 1,
                added_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS email_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                kind TEXT,
                recipients TEXT,
                items INTEGER,
                status TEXT
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                endpoint TEXT PRIMARY KEY,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                added_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Seed the first recipient from TO_EMAIL so reports go somewhere.
        to = os.getenv("TO_EMAIL")
        if to and not conn.execute("SELECT 1 FROM recipients LIMIT 1").fetchone():
            conn.execute("INSERT OR IGNORE INTO recipients (email) VALUES (?)", (to.strip().lower(),))


def is_seen(item_id):
    with connect() as conn:
        return conn.execute('SELECT 1 FROM seen_items WHERE id = ?', (item_id,)).fetchone() is not None


def mark_as_seen(item_id, source_name, title, link=None, kind=None, published_at=None):
    with connect() as conn:
        conn.execute('INSERT OR IGNORE INTO seen_items (id, source_name, title, link, kind, published_at) '
                     'VALUES (?, ?, ?, ?, ?, ?)',
                     (item_id, source_name, title, link, kind, published_at))
        # Fill in details on rows created before these columns existed.
        conn.execute('UPDATE seen_items SET link = COALESCE(link, ?), kind = COALESCE(kind, ?), '
                     'published_at = COALESCE(published_at, ?) WHERE id = ?',
                     (link, kind, published_at, item_id))


def log_email(kind, recipients, items, status):
    with connect() as conn:
        conn.execute("INSERT INTO email_log (kind, recipients, items, status) VALUES (?, ?, ?, ?)",
                     (kind, ", ".join(recipients), items, status))


def get_recipients(field):
    assert field in ("daily", "instant")
    with connect() as conn:
        return [r["email"] for r in conn.execute(
            f"SELECT email FROM recipients WHERE enabled = 1 AND {field} = 1 ORDER BY email")]
