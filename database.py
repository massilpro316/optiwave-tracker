import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "tracking.db")

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS seen_items (
            id TEXT PRIMARY KEY,
            source_name TEXT,
            title TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()

def is_seen(item_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM seen_items WHERE id = ?', (item_id,))
    result = cursor.fetchone()
    conn.close()
    return result is not None

def mark_as_seen(item_id, source_name, title):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('INSERT OR IGNORE INTO seen_items (id, source_name, title) VALUES (?, ?, ?)',
                   (item_id, source_name, title))
    conn.commit()
    conn.close()
