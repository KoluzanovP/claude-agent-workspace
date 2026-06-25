"""classify_text tool — calls the model inference server.

POSTs to ``{MODEL_SERVER_URL}/classify``. If the server is unreachable, it falls
back to a lightweight lexical heuristic so the demo still functions offline. The
companion server lives in :mod:`tools.model_server`.
"""
from __future__ import annotations

from typing import Any

import httpx

from config import settings

# Tiny keyword lexicons for the offline fallback classifier.
_POSITIVE = {"great", "love", "excellent", "good", "happy", "amazing", "awesome", "thanks"}
_NEGATIVE = {"bad", "terrible", "hate", "awful", "broken", "slow", "angry", "refund"}
_TOPICS = {
    "billing": {"invoice", "charge", "payment", "refund", "price", "billing"},
    "technical": {"error", "bug", "crash", "deploy", "server", "api", "broken"},
    "account": {"login", "password", "account", "signup", "profile"},
}


def _fallback(text: str, task: str) -> dict[str, Any]:
    tokens = {t.strip(".,!?").lower() for t in text.split()}
    if task == "sentiment":
        pos, neg = len(tokens & _POSITIVE), len(tokens & _NEGATIVE)
        label = "positive" if pos > neg else "negative" if neg > pos else "neutral"
        confidence = 0.5 + 0.1 * abs(pos - neg)
    elif task == "topic":
        scores = {topic: len(tokens & kws) for topic, kws in _TOPICS.items()}
        label = max(scores, key=scores.get) if any(scores.values()) else "general"
        confidence = 0.55
    else:  # intent
        label = "question" if text.strip().endswith("?") else "statement"
        confidence = 0.6
    return {
        "task": task,
        "label": label,
        "confidence": round(min(confidence, 0.95), 2),
        "source": "fallback-heuristic",
    }


def classify_text(text: str, task: str = "sentiment") -> dict[str, Any]:
    """Classify ``text`` for ``task`` (sentiment | topic | intent).

    Result shape::

        {"task", "label", "confidence", "source"}
    """
    if task not in ("sentiment", "topic", "intent"):
        return {"error": f"unsupported task '{task}'"}

    try:
        resp = httpx.post(
            f"{settings.model_server_url.rstrip('/')}/classify",
            json={"text": text, "task": task},
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json()
        data.setdefault("source", "model-server")
        return data
    except Exception:
        # Server down or erroring — degrade gracefully to the heuristic.
        return _fallback(text, task)
