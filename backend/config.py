"""Centralized configuration for the backend.

All environment access is funneled through the :data:`settings` singleton so the
rest of the codebase never reads ``os.environ`` directly. Values are loaded from
a ``.env`` file (if present) plus the process environment.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load .env once at import time. In Docker the values come from the environment
# directly; load_dotenv is a no-op when there is no file.
load_dotenv()


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    """Immutable view over the application configuration."""

    # Claude API
    anthropic_api_key: str = _env("ANTHROPIC_API_KEY", "")
    claude_model: str = _env("CLAUDE_MODEL", "claude-opus-4-8")

    # ChromaDB
    chroma_dir: str = _env("CHROMA_DIR", "/data/chroma")
    chroma_collection: str = _env("CHROMA_COLLECTION", "workspace_docs")

    # Neo4j
    neo4j_uri: str = _env("NEO4J_URI", "bolt://neo4j:7687")
    neo4j_user: str = _env("NEO4J_USER", "neo4j")
    neo4j_password: str = _env("NEO4J_PASSWORD", "test_password")

    # PostgreSQL
    postgres_host: str = _env("POSTGRES_HOST", "postgres")
    postgres_port: int = int(_env("POSTGRES_PORT", "5432"))
    postgres_db: str = _env("POSTGRES_DB", "workspace")
    postgres_user: str = _env("POSTGRES_USER", "workspace")
    postgres_password: str = _env("POSTGRES_PASSWORD", "workspace_password")

    # Model inference server (classify_text)
    model_server_url: str = _env("MODEL_SERVER_URL", "http://model-server:9000")

    # Demo auth
    auth_secret: str = _env("AUTH_SECRET", "dev-secret-change-me")

    @property
    def postgres_dsn(self) -> str:
        """libpq-style connection string for psycopg2."""
        return (
            f"host={self.postgres_host} port={self.postgres_port} "
            f"dbname={self.postgres_db} user={self.postgres_user} "
            f"password={self.postgres_password}"
        )


settings = Settings()
