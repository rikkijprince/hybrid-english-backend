"""SQLite storage for users and bookings (replaces the old JSON file store)."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DATABASE_PATH = os.getenv("DATABASE_PATH", "data.db")


def _connect():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                slot_start TEXT NOT NULL,
                slot_end TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                stripe_session_id TEXT,
                calendar_event_id TEXT,
                amount_eur REAL NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_bookings_slot ON bookings(slot_start, status);
            CREATE INDEX IF NOT EXISTS idx_bookings_session ON bookings(stripe_session_id);
            """
        )


def _now():
    return datetime.now(timezone.utc).isoformat()


def create_user(email, name, password_hash):
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO users (email, name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (email, name, password_hash, _now()),
        )
        return cur.lastrowid


def get_user_by_email(email):
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return dict(row) if row else None


def get_user_by_id(user_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None


def create_booking(user_id, slot_start, slot_end, amount_eur):
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO bookings (user_id, slot_start, slot_end, status, amount_eur, created_at, updated_at)"
            " VALUES (?, ?, ?, 'pending', ?, ?, ?)",
            (user_id, slot_start, slot_end, amount_eur, _now(), _now()),
        )
        return cur.lastrowid


def update_booking(booking_id, **fields):
    if not fields:
        return
    fields["updated_at"] = _now()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with db() as conn:
        conn.execute(f"UPDATE bookings SET {cols} WHERE id = ?", (*fields.values(), booking_id))


def get_booking_by_session(session_id):
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM bookings WHERE stripe_session_id = ?", (session_id,)
        ).fetchone()
        return dict(row) if row else None


def list_bookings(user_id):
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM bookings WHERE user_id = ? ORDER BY slot_start", (user_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def slot_is_taken(slot_start_iso):
    """True if a confirmed booking, or a pending one from the last 30 minutes, holds the slot."""
    from datetime import timedelta

    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    with db() as conn:
        row = conn.execute(
            "SELECT id FROM bookings WHERE slot_start = ? AND (status = 'confirmed'"
            " OR (status = 'pending' AND created_at > ?))",
            (slot_start_iso, cutoff),
        ).fetchone()
        return row is not None
