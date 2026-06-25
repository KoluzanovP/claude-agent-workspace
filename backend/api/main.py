"""FastAPI app: streaming chat, health, and a simple auth endpoint.

Endpoints
---------
POST /auth   — exchange a username for a signed session token + a session id.
POST /chat   — run one agent turn; responds with an SSE stream of events.
GET  /health — liveness + datastore reachability.

The SSE event protocol mirrors :mod:`agent.loop`: each event is a single
``data: <json>\\n\\n`` frame whose JSON ``type`` is one of ``token``,
``tool_use``, ``tool_result``, ``done``, or ``error``.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Iterator

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agent.loop import run_agent
from config import settings
from db import store

app = FastAPI(title="Claude Agent Workspace", version="1.0.0")

# The SPA runs on a different origin in dev; allow it to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Auth (deliberately simple — demo only) ───────────────────────────────────

def _sign(username: str) -> str:
    """Return ``username.timestamp.hmac`` signed with the app secret."""
    issued = str(int(time.time()))
    payload = f"{username}.{issued}"
    sig = hmac.new(settings.auth_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify(token: str) -> str:
    """Validate a token and return the username, or raise 401."""
    try:
        username, issued, sig = token.rsplit(".", 2)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "malformed token")
    payload = f"{username}.{issued}"
    expected = hmac.new(settings.auth_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token signature")
    return username


# ── Request/response models ──────────────────────────────────────────────────

class AuthRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)


class AuthResponse(BaseModel):
    token: str
    username: str
    session_id: str


class Turn(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    token: str
    session_id: str
    message: str = Field(min_length=1)
    # The frontend keeps the transcript and replays it each turn (stateless API).
    history: list[Turn] = Field(default_factory=list)


# ── Endpoints ────────────────────────────────────────────────────────────────

@app.get("/health")
def health() -> dict[str, Any]:
    """Liveness probe plus datastore reachability flags."""
    return {
        "status": "ok",
        "model": settings.claude_model,
        "database": store.healthcheck(),
    }


@app.post("/auth", response_model=AuthResponse)
def auth(req: AuthRequest) -> AuthResponse:
    """Register/lookup the user, open a session, and mint a token."""
    user_id = store.ensure_user(req.username)
    # If the DB is down we still issue a token and a synthetic session id so the
    # chat experience keeps working; persistence simply no-ops.
    session_id = store.create_session(user_id, title="New chat") if user_id else _sign("session")[:36]
    return AuthResponse(token=_sign(req.username), username=req.username, session_id=session_id)


@app.post("/chat")
def chat(req: ChatRequest):
    """Run one agent turn and stream the result as Server-Sent Events."""
    _verify(req.token)

    # Build the Anthropic-format message list from replayed history + new turn.
    messages: list[dict[str, Any]] = [
        {"role": t.role, "content": t.content} for t in req.history
    ]
    messages.append({"role": "user", "content": req.message})

    # Persist the user's message (best-effort).
    store.save_message(req.session_id, "user", req.message)

    def event_stream() -> Iterator[bytes]:
        final_text = ""
        tool_calls: list[dict[str, Any]] = []
        for event in run_agent(messages):
            if event["type"] == "done":
                final_text = event.get("text", "")
            elif event["type"] in ("tool_use", "tool_result"):
                tool_calls.append(event)
            yield f"data: {json.dumps(event)}\n\n".encode("utf-8")

        # Persist the assistant message + tool-call metadata once the turn ends.
        if final_text:
            store.save_message(
                req.session_id,
                "assistant",
                final_text,
                metadata={"tool_calls": tool_calls} if tool_calls else None,
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # disable proxy buffering so tokens flush
        },
    )


class FeedbackRequest(BaseModel):
    token: str
    message_id: int
    rating: int  # +1 / -1
    comment: str | None = None


@app.post("/feedback")
def feedback(req: FeedbackRequest) -> dict[str, bool]:
    """Record thumbs up/down on a persisted assistant message."""
    _verify(req.token)
    ok = store.save_feedback(req.message_id, req.rating, req.comment)
    return {"ok": ok}
