"""rag_search tool — semantic search over an internal document store (ChromaDB).

Uses a persistent on-disk Chroma client. The collection is seeded with a few
sample documents on first use so the tool returns meaningful results out of the
box in the demo. Chroma's default embedding function (all-MiniLM-L6-v2) handles
embedding, so no external embedding API is required.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from config import settings

# Sample corpus used to seed an empty collection so the demo works immediately.
_SEED_DOCS: list[tuple[str, str]] = [
    (
        "policy-refunds",
        "Refund policy: customers may request a full refund within 30 days of "
        "purchase. Refunds are processed to the original payment method within "
        "5-7 business days. Digital goods are non-refundable once downloaded.",
    ),
    (
        "policy-pto",
        "Paid time off: full-time employees accrue 1.5 PTO days per month, up to "
        "a cap of 25 days. Unused PTO rolls over once per year. Requests should "
        "be submitted at least two weeks in advance via the HR portal.",
    ),
    (
        "runbook-deploy",
        "Deployment runbook: merges to main trigger CI. After tests pass, a "
        "release is cut by tagging the commit. Rollbacks are performed by "
        "re-deploying the previous tag; never hotfix directly in production.",
    ),
    (
        "onboarding-guide",
        "Engineering onboarding: new hires get a laptop on day one, complete "
        "security training in week one, and ship a small starter task by the end "
        "of week two with a mentor's review.",
    ),
]


@lru_cache(maxsize=1)
def _collection():
    """Return the (lazily created, seeded) Chroma collection."""
    import chromadb

    client = chromadb.PersistentClient(path=settings.chroma_dir)
    collection = client.get_or_create_collection(name=settings.chroma_collection)

    # Seed once if the collection is empty.
    if collection.count() == 0:
        collection.add(
            ids=[doc_id for doc_id, _ in _SEED_DOCS],
            documents=[text for _, text in _SEED_DOCS],
        )
    return collection


def rag_search(query: str, top_k: int = 4) -> dict[str, Any]:
    """Return the top-``k`` document passages most similar to ``query``.

    Result shape::

        {"query": ..., "results": [{"id", "document", "distance"}, ...]}
    """
    top_k = max(1, min(int(top_k), 10))
    try:
        collection = _collection()
        res = collection.query(query_texts=[query], n_results=top_k)
    except Exception as exc:  # Chroma unavailable / misconfigured
        return {"error": f"rag_search unavailable: {exc}"}

    ids = (res.get("ids") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]
    dists = (res.get("distances") or [[None] * len(ids)])[0]

    results = [
        {"id": doc_id, "document": document, "distance": distance}
        for doc_id, document, distance in zip(ids, docs, dists)
    ]
    return {"query": query, "results": results}
