# CLAUDE.md — Architecture & Conventions

This file orients Claude Code (and any human) working in this repository. Read it
before making changes.

## What this project is

A full-stack demo of an **agentic chat application**. A React SPA talks to a
FastAPI backend; the backend runs a Claude tool-use loop on `claude-opus-4-8`
that can call four tools (RAG over ChromaDB, Cypher over Neo4j, a text classifier,
and read-only SQL over PostgreSQL).

There are two distinct Claude roles — keep them straight:

- **Development time:** you, Claude Code, edit files and run commands here.
- **Runtime:** the deployed app calls the Claude API inside `backend/agent/loop.py`.

Code you write must never blur these. The runtime agent is restricted to the four
declared tools and must not gain shell or filesystem access.

## Repository map

```
backend/
  agent/
    loop.py      # the agentic loop — owns all client.messages.stream(...) calls
    tools.py     # TOOL_SCHEMAS (sent to Claude) + dispatch(name, input)
    prompts.py   # SYSTEM_PROMPT and the cache_control wrapper
  tools/
    rag_search.py     # ChromaDB semantic search
    graph_query.py    # Neo4j Cypher (read-only)
    classify_text.py  # calls MODEL_SERVER_URL, falls back to a heuristic stub
    sql_query.py      # PostgreSQL (read-only, SELECT-guarded)
  api/
    main.py      # FastAPI: POST /chat (SSE), GET /health, POST /auth
  db/
    schema.sql   # users, sessions, messages, feedback
    store.py     # thin psycopg2 persistence layer
frontend/
  src/
    api.ts       # fetch + SSE parsing for /chat and /auth
    App.tsx      # chat UI, stream consumption, tool-call rendering
    main.tsx     # React entrypoint
```

## Claude API conventions (non-negotiable)

These reflect the **current** `claude-opus-4-8` request surface. Do not regress them:

- Use the Anthropic Python SDK: `client = anthropic.Anthropic()` then
  `client.messages.create(...)` / `client.messages.stream(...)`.
- Model id is always read from `CLAUDE_MODEL` (default `claude-opus-4-8`).
- Enable thinking with `thinking={"type": "adaptive"}`. **Never** pass
  `budget_tokens`, `temperature`, or `top_p` with this model — they 400.
- Stream long turns with `client.messages.stream(...)` and recover the final
  message via `stream.get_final_message()`. Keep `max_tokens` generous
  (16000–64000).
- Tool loop: continue while `response.stop_reason == "tool_use"`. Append the
  assistant `response.content` verbatim, execute every `tool_use` block, then
  send **all** `tool_result` blocks (matched by `tool_use_id`) in a single user
  message. Stop on `end_turn`.
- Put `cache_control={"type": "ephemeral"}` on the stable system prompt. Keep the
  system prompt byte-stable across requests — do not interpolate timestamps,
  per-request IDs, or unsorted JSON into it, or the cache silently misses.

## Tool authoring conventions

- A tool is defined in two places: a JSON schema in `agent/tools.py:TOOL_SCHEMAS`
  and an implementation function in `backend/tools/<name>.py`.
- Every tool returns a JSON-serializable dict. On failure, return
  `{"error": "..."}` and let the dispatcher mark the `tool_result` with
  `is_error=True` — never raise out of a tool into the loop.
- Tools must be side-effect-free with respect to the host. `sql_query` and
  `graph_query` are read-only and reject anything that isn't a plain read.

## Backend conventions

- FastAPI with Pydantic models for all request/response bodies.
- Configuration lives in `backend/config.py` (`Settings`), populated from env via
  `python-dotenv`. Import `settings` from there; do not read `os.environ`
  scattered across modules.
- The SSE event protocol on `/chat` is: `token`, `tool_use`, `tool_result`,
  `done`, `error`. Each is a `data: <json>\n\n` line with a `type` field.
- Persistence is best-effort: a DB outage must not break a chat turn.

## Frontend conventions

- TypeScript strict mode. No `any` in component props.
- All network access goes through `src/api.ts`. Components never call `fetch`
  directly.
- The chat transcript is the single source of truth in React state; tool calls
  render inline within the assistant message they belong to.

## Running and testing

- `docker compose up --build` brings up the whole stack.
- Backend only: `uvicorn api.main:app --reload` from `backend/`.
- Frontend only: `npm run dev` from `frontend/`.
- There are graceful fallbacks: if a datastore is unreachable, the corresponding
  tool returns an `error` result rather than crashing, so the agent loop keeps
  working and the failure is visible in the chat.

## When adding a feature

1. If it is a new agent capability, add a tool (schema + impl + dispatch entry).
2. If it touches the API contract, update the Pydantic models and the SSE
   protocol section above.
3. Keep `README.md`'s env table and this file in sync.
