"""sql_query tool — read-only SQL SELECT against PostgreSQL.

A single ``SELECT`` statement is allowed; anything else (writes, multiple
statements, DDL) is rejected. A ``LIMIT`` is appended automatically when the
query doesn't supply one, to keep result sizes bounded. The relevant tables
(``customers``, ``products``, ``orders``) are defined and seeded by
``db/schema.sql``.
"""
from __future__ import annotations

import re
from typing import Any

import psycopg2
import psycopg2.extras

from config import settings

_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|COPY|"
    r"MERGE|CALL|DO)\b",
    re.IGNORECASE,
)


def _is_safe_select(sql: str) -> tuple[bool, str]:
    stripped = sql.strip().rstrip(";").strip()
    if not stripped:
        return False, "empty query"
    # Reject multiple statements.
    if ";" in stripped:
        return False, "only a single statement is allowed"
    if not re.match(r"(?is)^\s*(SELECT|WITH)\b", stripped):
        return False, "only SELECT/WITH queries are allowed"
    if _FORBIDDEN.search(stripped):
        return False, "query contains a forbidden (write) keyword"
    return True, stripped


def sql_query(sql: str, limit: int = 50) -> dict[str, Any]:
    """Run a read-only SELECT and return its rows.

    Result shape::

        {"columns": [...], "rows": [{...}, ...], "count": n}
    """
    limit = max(1, min(int(limit), 500))
    ok, normalized = _is_safe_select(sql)
    if not ok:
        return {"error": f"sql_query rejected: {normalized}"}

    # Append a LIMIT if the model didn't provide one.
    if not re.search(r"(?is)\blimit\b\s+\d+\s*$", normalized):
        normalized = f"{normalized} LIMIT {limit}"

    conn = None
    try:
        conn = psycopg2.connect(settings.postgres_dsn, connect_timeout=10)
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(normalized)
            rows = [dict(r) for r in cur.fetchall()]
            columns = [desc.name for desc in cur.description] if cur.description else []
    except Exception as exc:
        return {"error": f"sql_query failed: {exc}"}
    finally:
        if conn is not None:
            conn.close()

    return {"columns": columns, "rows": rows, "count": len(rows)}
