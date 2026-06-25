-- Schema for Claude Agent Workspace.
--
-- Two concerns share this database:
--   1. App state: users, chat sessions, messages, feedback.
--   2. Business data the sql_query tool reads: customers, products, orders.
--
-- This file is applied automatically by the postgres container on first boot
-- (mounted into /docker-entrypoint-initdb.d).

-- ─── App state ───────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS users (
    id          SERIAL PRIMARY KEY,
    username    TEXT NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    id          UUID PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS messages (
    id          BIGSERIAL PRIMARY KEY,
    session_id  UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content     TEXT NOT NULL,
    -- Structured tool-call / tool-result metadata, when the message has any.
    metadata    JSONB,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);

CREATE TABLE IF NOT EXISTS feedback (
    id          BIGSERIAL PRIMARY KEY,
    message_id  BIGINT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    rating      SMALLINT NOT NULL CHECK (rating IN (-1, 1)),  -- thumbs down / up
    comment     TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ─── Business data (read by the sql_query tool) ──────────────────────────────

CREATE TABLE IF NOT EXISTS customers (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    country     TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS products (
    id           SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    category     TEXT NOT NULL,
    price_cents  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id           SERIAL PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    product_id   INTEGER NOT NULL REFERENCES products(id),
    quantity     INTEGER NOT NULL DEFAULT 1,
    status       TEXT NOT NULL CHECK (status IN ('pending', 'shipped', 'delivered', 'cancelled')),
    ordered_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ─── Seed business data so the demo has something to query ───────────────────

INSERT INTO customers (name, country) VALUES
    ('Acme Corp', 'US'),
    ('Globex',    'DE'),
    ('Initech',   'GB'),
    ('Umbrella',  'FR')
ON CONFLICT DO NOTHING;

INSERT INTO products (name, category, price_cents) VALUES
    ('Widget Pro',     'hardware', 4999),
    ('Gadget Mini',    'hardware', 2999),
    ('Cloud Plan',     'software', 9900),
    ('Support Bundle', 'service',  19900)
ON CONFLICT DO NOTHING;

INSERT INTO orders (customer_id, product_id, quantity, status, ordered_at) VALUES
    (1, 1, 3, 'delivered', now() - interval '40 days'),
    (1, 3, 1, 'shipped',   now() - interval '10 days'),
    (2, 2, 5, 'delivered', now() - interval '20 days'),
    (3, 4, 1, 'pending',   now() - interval '2 days'),
    (4, 1, 2, 'cancelled', now() - interval '15 days'),
    (2, 3, 1, 'shipped',   now() - interval '5 days')
ON CONFLICT DO NOTHING;

-- A default demo user so /auth has something to bind to.
INSERT INTO users (username) VALUES ('demo') ON CONFLICT DO NOTHING;
