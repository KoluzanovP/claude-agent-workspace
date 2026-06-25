"""Tool schemas (sent to Claude) and the dispatch table (executed by us).

Each tool has exactly two halves:

1. An entry in :data:`TOOL_SCHEMAS` — the ``name`` / ``description`` /
   ``input_schema`` that Claude sees and uses to decide when and how to call it.
2. An implementation in ``backend/tools/<name>.py``, wired into :data:`_DISPATCH`.

Implementations always return a JSON-serializable ``dict``. They never raise out
of :func:`dispatch`; failures come back as ``{"error": ...}`` and the loop marks
the corresponding ``tool_result`` as an error block.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from tools.classify_text import classify_text
from tools.graph_query import graph_query
from tools.rag_search import rag_search
from tools.sql_query import sql_query

# ── Tool schemas exposed to the model ────────────────────────────────────────
# Keep this list deterministic and stable: it renders before the system prompt,
# so reordering or mutating it invalidates the prompt cache.
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "rag_search",
        "description": (
            "Semantic search over the internal document store (ChromaDB). "
            "Use for unstructured knowledge questions about policies, docs, "
            "wikis, and notes. Returns the top matching passages with scores."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural-language search query.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "How many passages to return (default 4).",
                    "minimum": 1,
                    "maximum": 10,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "graph_query",
        "description": (
            "Run a read-only Cypher query against the Neo4j knowledge graph of "
            "people, teams, and projects. Use for relationship/connection "
            "questions. Only MATCH/RETURN-style reads are allowed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "cypher": {
                    "type": "string",
                    "description": "A read-only Cypher query (no writes).",
                },
                "parameters": {
                    "type": "object",
                    "description": "Optional Cypher query parameters.",
                },
            },
            "required": ["cypher"],
        },
    },
    {
        "name": "classify_text",
        "description": (
            "Classify a piece of free text via the model inference server. "
            "Supports tasks like 'sentiment', 'topic', or 'intent'. Returns the "
            "predicted label and a confidence score."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "The text to classify.",
                },
                "task": {
                    "type": "string",
                    "description": "Classification task.",
                    "enum": ["sentiment", "topic", "intent"],
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "sql_query",
        "description": (
            "Run a read-only SQL SELECT against the PostgreSQL business "
            "database. Available tables: customers(id, name, country, "
            "created_at), products(id, name, category, price_cents), "
            "orders(id, customer_id, product_id, quantity, status, "
            "ordered_at). Only a single SELECT statement is allowed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "A single read-only SQL SELECT statement.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max rows to return (default 50).",
                    "minimum": 1,
                    "maximum": 500,
                },
            },
            "required": ["sql"],
        },
    },
]

# ── Dispatch table: tool name -> implementation ──────────────────────────────
_DISPATCH: dict[str, Callable[..., dict[str, Any]]] = {
    "rag_search": rag_search,
    "graph_query": graph_query,
    "classify_text": classify_text,
    "sql_query": sql_query,
}


def dispatch(name: str, tool_input: dict[str, Any]) -> tuple[str, bool]:
    """Execute a tool by name and return ``(result_text, is_error)``.

    ``result_text`` is a JSON string suitable for a ``tool_result`` content
    block. ``is_error`` is ``True`` when the tool reported a failure, so the
    caller can flag the ``tool_result`` accordingly.
    """
    impl = _DISPATCH.get(name)
    if impl is None:
        return json.dumps({"error": f"unknown tool: {name}"}), True

    try:
        result = impl(**tool_input)
    except TypeError as exc:
        # Bad arguments from the model — surface as a recoverable tool error.
        return json.dumps({"error": f"invalid arguments: {exc}"}), True
    except Exception as exc:  # defensive: tools shouldn't raise, but never crash the loop
        return json.dumps({"error": f"tool execution failed: {exc}"}), True

    is_error = isinstance(result, dict) and "error" in result
    return json.dumps(result, default=str), is_error
