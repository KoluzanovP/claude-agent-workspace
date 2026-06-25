"""Thin persistence layer over PostgreSQL.

Persistence is *best-effort*: every function swallows connection errors and
returns a sentinel rather than raising, so a database outage degrades the app
(no history saved) instead of breaking a chat turn. The agent loop and the API
remain functional even if Postgres is down.
"""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from typing import Any, Iterator, Optional

import psycopg2
import psycopg2.extras

from config import settings


@contextmanager
def _connect() -> Iterator[Optional["psycopg2.extensions.connection"]]:
    """Yield a connection, or ``None`` if the database is unreachable."""
    conn = None
    try:
        conn = psycopg2.connect(settings.postgres_dsn, connect_timeout=5)
        conn.autocommit = True
        yield conn
    except Exception:
        yield None
    finally:
        if conn is not None:
            conn.close()


def ensure_user(username: str) -> Optional[int]:
    """Return the id of ``username``, creating the row if needed."""
    with _connect() as conn:
        if conn is None:
            return None
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (username) VALUES (%s)
                ON CONFLICT (username) DO UPDATE SET username = EXCLUDED.username
                RETURNING id
                """,
                (username,),
            )
            return cur.fetchone()[0]


def create_session(user_id: int, title: str | None = None) -> str:
    """Create a chat session and return its UUID (always returns an id)."""
    session_id = str(uuid.uuid4())
    with _connect() as conn:
        if conn is not None:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO sessions (id, user_id, title) VALUES (%s, %s, %s)",
                    (session_id, user_id, title),
                )
    return session_id


def save_message(
    session_id: str,
    role: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> Optional[int]:
    """Persist a single message. Returns its id, or ``None`` on failure."""
    with _connect() as conn:
        if conn is None:
            return None
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO messages (session_id, role, content, metadata)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (session_id, role, content, json.dumps(metadata) if metadata else None),
            )
            return cur.fetchone()[0]


def list_messages(session_id: str) -> list[dict[str, Any]]:
    """Return all messages for a session in chronological order."""
    with _connect() as conn:
        if conn is None:
            return []
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, role, content, metadata, created_at
                FROM messages WHERE session_id = %s ORDER BY created_at
                """,
                (session_id,),
            )
            return [dict(r) for r in cur.fetchall()]


def save_feedback(message_id: int, rating: int, comment: str | None = None) -> bool:
    """Record thumbs up/down (+1/-1) feedback on a message."""
    if rating not in (-1, 1):
        return False
    with _connect() as conn:
        if conn is None:
            return False
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO feedback (message_id, rating, comment) VALUES (%s, %s, %s)",
                (message_id, rating, comment),
            )
    return True


def healthcheck() -> bool:
    """Return ``True`` if the database is reachable."""
    with _connect() as conn:
        if conn is None:
            return False
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            return cur.fetchone() is not None
