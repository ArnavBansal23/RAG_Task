import os
import sqlite3
import uuid
from datetime import datetime, timezone

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "memory.db")

os.makedirs(DATA_DIR, exist_ok=True)


def get_connection():
    return sqlite3.connect(DB_PATH)


def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions (id)
            )
        """)


def create_session():
    session_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        conn.execute(
            "INSERT INTO sessions (id, created_at) VALUES (?, ?)",
            (session_id, created_at)
        )

    return session_id


def session_exists(session_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM sessions WHERE id = ?",
            (session_id,)
        ).fetchone()

    return row is not None


def add_message(session_id, role, message):
    created_at = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO conversations (session_id, role, message, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, role, message, created_at)
        )


def get_recent_messages(session_id, limit=3):
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT role, message
            FROM conversations
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit)
        ).fetchall()

    rows.reverse()

    return [
        {
            "role": role,
            "content": message
        }
        for role, message in rows
    ]
