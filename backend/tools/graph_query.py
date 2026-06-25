"""graph_query tool — read-only Cypher queries against Neo4j.

The tool refuses anything that looks like a write (CREATE/MERGE/DELETE/SET/etc.)
so the agent can only read the knowledge graph. On first use, a small sample
graph of people, teams, and projects is seeded if the database is empty.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from config import settings

# Clauses that mutate the graph. Presence of any -> reject the query.
_WRITE_CLAUSES = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|FOREACH|"
    r"LOAD\s+CSV|CALL\s+\{[^}]*\b(CREATE|MERGE|DELETE)\b)",
    re.IGNORECASE,
)

_SEED_CYPHER = """
MERGE (alice:Person {name: 'Alice'})
MERGE (bob:Person {name: 'Bob'})
MERGE (carol:Person {name: 'Carol'})
MERGE (platform:Team {name: 'Platform'})
MERGE (data:Team {name: 'Data'})
MERGE (atlas:Project {name: 'Atlas'})
MERGE (nimbus:Project {name: 'Nimbus'})
MERGE (alice)-[:MEMBER_OF]->(platform)
MERGE (bob)-[:MEMBER_OF]->(platform)
MERGE (carol)-[:MEMBER_OF]->(data)
MERGE (platform)-[:OWNS]->(atlas)
MERGE (data)-[:OWNS]->(nimbus)
MERGE (alice)-[:WORKS_ON]->(atlas)
MERGE (bob)-[:WORKS_ON]->(nimbus)
MERGE (carol)-[:WORKS_ON]->(nimbus)
"""


@lru_cache(maxsize=1)
def _driver():
    from neo4j import GraphDatabase

    drv = GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password),
    )
    _seed_if_empty(drv)
    return drv


def _seed_if_empty(drv) -> None:
    try:
        with drv.session() as session:
            count = session.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            if count == 0:
                session.run(_SEED_CYPHER)
    except Exception:
        # Seeding is best-effort; a failure here will surface on the real query.
        pass


def graph_query(cypher: str, parameters: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute a read-only Cypher query and return its rows.

    Result shape::

        {"columns": [...], "rows": [{...}, ...], "count": n}
    """
    if _WRITE_CLAUSES.search(cypher):
        return {"error": "graph_query is read-only; write clauses are not permitted"}

    try:
        drv = _driver()
        with drv.session(default_access_mode="READ") as session:
            result = session.run(cypher, parameters or {})
            records = [dict(record) for record in result]
            columns = list(records[0].keys()) if records else []
    except Exception as exc:
        return {"error": f"graph_query failed: {exc}"}

    return {"columns": columns, "rows": records, "count": len(records)}
