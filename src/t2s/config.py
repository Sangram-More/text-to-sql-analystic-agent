"""All settings in one place, read from environment variables or a `.env` file.

Nothing here holds a secret by default. API keys are read by each provider's
SDK from its usual environment variable (ANTHROPIC_API_KEY, OPENAI_API_KEY, ...).
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# The project folder (where data/, golden/ and config/ live). T2S_HOME overrides it,
# e.g. when the package is installed normally rather than with `pip install -e .`.
PROJECT_ROOT = Path(os.environ.get("T2S_HOME") or Path(__file__).resolve().parents[2])


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_prefix="", extra="ignore"
    )

    # ---- LLM provider layer -------------------------------------------------
    llm_provider: str = "anthropic"  # anthropic | openai | gemini | ollama | litellm
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"  # Anthropic effort: low | medium | high | xhigh | max
    llm_max_tokens: int = 16000
    llm_base_url: str | None = None  # for OpenAI-compatible servers (Ollama, vLLM, ...)
    anthropic_fallbacks: str = "default"  # server-side refusal fallback; "" turns it off
    ollama_num_ctx: int = 16384  # context window for local models; raise it for big schemas

    # ---- Data ---------------------------------------------------------------
    data_dir: Path = PROJECT_ROOT / "data"
    tpch_path: Path = PROJECT_ROOT / "data" / "tpch.duckdb"
    bird_dir: Path = PROJECT_ROOT / "data" / "bird" / "dev_20240627"
    default_db: str = "tpch"
    postgres_dsn: str | None = None  # optional extra database, registered as "postgres"

    # ---- Safety -------------------------------------------------------------
    max_rows: int = 1000  # LIMIT added to every query that has none
    query_timeout_s: float = 30.0

    # ---- Agent --------------------------------------------------------------
    max_sql_attempts: int = 3  # first try + error-fix retries
    num_examples: int = 3  # similar trusted queries put in the prompt
    verify_match_threshold: float = 0.85  # how close a question must be to a trusted one

    # ---- Stores and paths ---------------------------------------------------
    golden_path: Path = PROJECT_ROOT / "golden" / "queries.yaml"
    schema_notes_path: Path = PROJECT_ROOT / "golden" / "schema_notes.yaml"
    prices_path: Path = PROJECT_ROOT / "config" / "model_prices.yaml"
    metrics_db: Path = PROJECT_ROOT / "metrics" / "metrics.sqlite"
    reports_dir: Path = PROJECT_ROOT / "reports"

    # ---- Interfaces ---------------------------------------------------------
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_key: str | None = None  # if set, FastAPI requires header X-API-Key
    rate_limit_per_minute: int = 0  # /ask and /sql requests per client per minute; 0 = no limit
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8765
    mcp_api_key: str | None = None  # if set, HTTP MCP requires "Authorization: Bearer <key>"
    ui_api_url: str | None = "http://127.0.0.1:8000"  # Streamlit talks to FastAPI here


@lru_cache
def get_settings() -> Settings:
    return Settings()
