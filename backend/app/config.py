"""Application settings, read from environment variables or a .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://hackfusion:hackfusion@localhost:5432/hackfusion"
    data_dir: Path = PROJECT_DIR / "problem-statement" / "data"

    embeddings_enabled: bool = True
    # Multilingual (mr/hi/en), about 470 MB, runs on CPU. To switch to BAAI/bge-m3, set
    # EMBEDDING_MODEL=BAAI/bge-m3 and EMBEDDING_DIM=1024, then re-run scripts.embed_history.
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_dim: int = 384

    # Below this combined confidence, a case always goes to human review.
    confidence_threshold: float = 0.80

    # Where department webhooks are POSTed: {base}/webhook/{MOCK-WEBHOOK-Dxxx}, or, if the
    # value contains {webhook_id}, that template filled in (one fixed n8n URL for all
    # departments: http://127.0.0.1:5678/webhook/hackfusion-departments?dept={webhook_id}).
    # Empty = only logged. http://127.0.0.1:8010/api/mock-departments = the built-in local
    # receiver. N8N_BASE_URL is accepted too.
    webhook_base_url: str | None = Field(default=None, validation_alias=AliasChoices("WEBHOOK_BASE_URL", "N8N_BASE_URL"))

    # E-mail copies of citizen notifications. Empty = in-app only. Mailpit (local test
    # inbox, docker compose) listens on 127.0.0.1:1025 and shows mail at http://127.0.0.1:8025.
    smtp_host: str | None = None
    smtp_port: int = 1025
    smtp_from: str = "grievance-demo@example.invalid"

    # ⑦ SLA / predictive agent: background scan interval in minutes (0 = off; run it with POST /api/sla/scan).
    sla_scan_minutes: float = 5.0

    # Empty = tracing stays off (no network call).
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "https://cloud.langfuse.com"

    # LLM providers, tried in this order. Each one is used only if configured, so with
    # nothing set the agents are off and no AI request leaves the machine. All three
    # speak the OpenAI-compatible chat API, so plain httpx is enough (no SDKs).
    llm_order: str = "gemini,groq,ollama"
    gemini_api_key: str | None = None  # free key: https://aistudio.google.com/apikey
    gemini_model: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    groq_api_key: str | None = None  # free key: https://console.groq.com/keys
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ollama_base_url: str | None = None  # local, e.g. http://localhost:11434/v1
    ollama_model: str = "qwen2.5:3b"
    llm_timeout: float = 45.0
    # Max model turns for the Action agent's tool loop.
    action_max_turns: int = 4

    # Officer sign-in. "name:password,name2:password2". The default is a demo account that
    # /api/health reports as such: set your own before showing this to anyone.
    officer_accounts: str = "officer:officer-demo"
    # Signs officer tokens. Empty = a random key per API process (sign-ins end on restart).
    secret_key: str | None = None
    token_hours: float = 12.0
    # Citizen chat: messages per minute per client address (0 = no limit).
    chat_rate_per_minute: int = 20
    # Lets a department system (n8n) report a work order done without an officer sign-in:
    # it sends this value in the X-Department-Key header. Empty = only officers can.
    department_callback_key: str | None = None

    @field_validator(
        "webhook_base_url", "smtp_host", "langfuse_public_key", "langfuse_secret_key",
        "gemini_api_key", "groq_api_key", "ollama_base_url", "secret_key", "department_callback_key", mode="before",
    )
    @classmethod
    def _blank_is_none(cls, v):
        return v or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
