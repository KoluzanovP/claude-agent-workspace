"""A minimal text-classification inference server (stub).

Stands in for a real model-serving endpoint behind ``MODEL_SERVER_URL``. It
exposes ``POST /classify`` and ``GET /health`` and returns deterministic
lexical-heuristic predictions — enough to exercise the ``classify_text`` tool
end-to-end. Replace it with a real model server by pointing ``MODEL_SERVER_URL``
elsewhere; the wire contract is the JSON body below.

Run standalone::

    python -m tools.model_server
"""
from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

# Reuse the same heuristic the tool falls back to, so behavior is consistent.
from tools.classify_text import _fallback

app = FastAPI(title="caw-model-server", version="1.0.0")


class ClassifyRequest(BaseModel):
    text: str
    task: str = "sentiment"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/classify")
def classify(req: ClassifyRequest) -> dict[str, object]:
    """Return a label + confidence for the requested classification task."""
    result = _fallback(req.text, req.task)
    result["source"] = "model-server"
    return result


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=9000)
