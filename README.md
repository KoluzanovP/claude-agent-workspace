# Claude Agent Workspace

A full-stack web application where a user chats with an AI agent powered by the
**Claude API** (`claude-opus-4-8`). The backend runs an **agentic tool-use loop**:
Claude decides which tools to call, the backend executes them, and the results are
fed back to Claude until it produces a final answer. The agent has four tools at
its disposal:

| Tool            | Backed by      | Purpose                                         |
| --------------- | -------------- | ----------------------------------------------- |
| `rag_search`    | ChromaDB       | Semantic search over an internal document store |
| `graph_query`   | Neo4j (Cypher) | Query a knowledge graph of entities/relations   |
| `classify_text` | Model server   | Classify free text via an inference endpoint    |
| `sql_query`     | PostgreSQL     | Read-only structured queries over business data |

The frontend is a React + Vite + TypeScript single-page app with a **streaming**
chat UI that renders the assistant's text token-by-token and visualizes each
tool call as it happens.

---

## The two roles of Claude in this project

This project deliberately separates the two distinct ways Claude shows up in a
modern engineering workflow:

1. **Claude Code (development time).** The repository was scaffolded and is
   maintained with the help of Claude Code — the agentic CLI that reads/edits
   files, runs commands, and follows the conventions documented in
   [`CLAUDE.md`](./CLAUDE.md). This is Claude *building* the software.

2. **Claude API (runtime).** When the app is running, every chat turn is served
   by the Anthropic Python SDK calling `claude-opus-4-8` inside an agentic
   tool-use loop (see [`backend/agent/loop.py`](./backend/agent/loop.py)). This
   is Claude *running inside* the software.

Keeping these separate matters: the development-time agent has broad filesystem
and shell access, while the runtime agent is sandboxed to exactly the four tools
above and never touches the host.

---

## Architecture

```
                ┌───────────────────────────────────────────────┐
                │                  Browser (SPA)                  │
                │   React + Vite + TS  —  streaming chat UI       │
                └───────────────┬───────────────────────────────┘
                                │  POST /chat  (SSE: text + tool events)
                                ▼
                ┌───────────────────────────────────────────────┐
                │                 FastAPI backend                 │
                │                                                 │
                │   api/main.py   ── /chat /health /auth          │
                │        │                                        │
                │        ▼                                        │
                │   agent/loop.py  ── agentic tool-use loop       │
                │        │   (claude-opus-4-8, adaptive thinking) │
                │        ▼                                        │
                │   agent/tools.py ── schemas + dispatch          │
                │        │                                        │
                │   ┌────┴───────┬────────────┬──────────────┐    │
                │   ▼            ▼            ▼              ▼     │
                │ rag_search  graph_query  classify_text  sql_query
                └───┬────────────┬────────────┬──────────────┬───┘
                    ▼            ▼            ▼              ▼
                ┌───────┐    ┌───────┐   ┌──────────┐   ┌──────────┐
                │Chroma │    │ Neo4j │   │  Model   │   │ Postgres │
                │  DB   │    │       │   │  server  │   │          │
                └───────┘    └───────┘   └──────────┘   └──────────┘
                                                              ▲
                                                   db/store.py persists
                                                   users/sessions/messages
```

### Request lifecycle (one chat turn)

1. The browser POSTs the user message to `/chat` and opens an SSE stream.
2. `agent/loop.py` calls `client.messages.stream(...)` on `claude-opus-4-8` with
   the system prompt (prompt-cached), the conversation history, and the four
   tool definitions.
3. Text deltas are forwarded to the browser as `token` SSE events in real time.
4. If Claude requests tools (`stop_reason == "tool_use"`), the backend emits a
   `tool_use` event, executes each tool via `agent/tools.py`, emits a
   `tool_result` event, appends the results, and loops.
5. When Claude finishes (`stop_reason == "end_turn"`), the backend emits `done`
   and the assistant message is persisted to PostgreSQL.

---

## Claude API correctness notes

This codebase uses the current `claude-opus-4-8` request surface:

- **Model id:** `claude-opus-4-8`.
- **Adaptive thinking:** `thinking={"type": "adaptive"}`. We do **not** send
  `budget_tokens`, `temperature`, or `top_p` — those return a 400 on this model.
- **Streaming:** long outputs use `client.messages.stream(...)` with a generous
  `max_tokens` and `stream.get_final_message()` to recover the full message.
- **Tool use:** tools are defined with `name` / `description` / `input_schema`;
  the loop continues while `response.stop_reason == "tool_use"`, executing tools
  and appending `tool_result` blocks (matched by `tool_use_id`) in a single user
  message, until `end_turn`.
- **Prompt caching:** the stable system prompt carries
  `cache_control={"type": "ephemeral"}`.

---

## Setup

### Prerequisites

- Docker + Docker Compose (recommended), or Python 3.11 and Node 20+ for local dev.
- An Anthropic API key.

### 1. Configure environment

```bash
git clone https://github.com/KoluzanovP/claude-agent-workspace.git
cd claude-agent-workspace
cp .env.example .env
# edit .env and set ANTHROPIC_API_KEY plus any DB credentials you want to change
```

### 2. Run with Docker Compose

```bash
docker compose up --build
```

This starts six services: `backend`, `frontend`, `chroma`, `neo4j`, `postgres`,
and a small `model-server` stub. Once healthy:

- Frontend: <http://localhost:5173>
- Backend API + docs: <http://localhost:8000/docs>
- Neo4j browser: <http://localhost:7474>

The PostgreSQL schema in [`backend/db/schema.sql`](./backend/db/schema.sql) is
applied automatically on first boot.

### 3. Local development (without Docker)

```bash
# backend
cd backend
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn api.main:app --reload --port 8000

# frontend (separate terminal)
cd frontend
npm install
npm run dev
```

---

## Environment variables

| Variable             | Description                                          | Default (compose)                |
| -------------------- | ---------------------------------------------------- | -------------------------------- |
| `ANTHROPIC_API_KEY`  | Anthropic API key used by the runtime agent          | _(required, no default)_         |
| `CLAUDE_MODEL`       | Model id for the agent loop                          | `claude-opus-4-8`                |
| `CHROMA_DIR`         | On-disk path for the ChromaDB persistent client      | `/data/chroma`                   |
| `CHROMA_COLLECTION`  | ChromaDB collection name for RAG documents           | `workspace_docs`                 |
| `NEO4J_URI`          | Bolt URI for Neo4j                                   | `bolt://neo4j:7687`              |
| `NEO4J_USER`         | Neo4j username                                       | `neo4j`                          |
| `NEO4J_PASSWORD`     | Neo4j password                                       | `test_password`                  |
| `POSTGRES_HOST`      | PostgreSQL host                                      | `postgres`                       |
| `POSTGRES_PORT`      | PostgreSQL port                                      | `5432`                           |
| `POSTGRES_DB`        | PostgreSQL database name                             | `workspace`                      |
| `POSTGRES_USER`      | PostgreSQL user                                      | `workspace`                      |
| `POSTGRES_PASSWORD`  | PostgreSQL password                                  | `workspace_password`             |
| `MODEL_SERVER_URL`   | Base URL for the text-classification inference server| `http://model-server:9000`       |
| `AUTH_SECRET`        | Secret used to sign the demo session tokens          | `dev-secret-change-me`           |
| `VITE_API_BASE`      | Backend base URL the frontend talks to               | `http://localhost:8000`          |

---

## Project layout

```
claude-agent-workspace/
├── backend/
│   ├── agent/      # the agentic loop, tool schemas, system prompt
│   ├── tools/      # the four tool implementations
│   ├── api/        # FastAPI app (SSE /chat, /health, /auth)
│   └── db/         # SQL schema + persistence helpers
├── frontend/       # React + Vite + TS streaming chat UI
└── notebooks/      # demo notebook (one agent turn with a tool call)
```

---

## License

MIT. Demonstration project — not production-hardened.
