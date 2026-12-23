"""Test setup: a separate database (hackfusion_test), embeddings off, no LLM, no network."""

import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://hackfusion:hackfusion@localhost:5432/hackfusion_test"
)
os.environ["EMBEDDINGS_ENABLED"] = "false"
os.environ["N8N_BASE_URL"] = ""
os.environ["WEBHOOK_BASE_URL"] = ""
os.environ["SMTP_HOST"] = ""
os.environ["SLA_SCAN_MINUTES"] = "0"
os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["CONFIDENCE_THRESHOLD"] = "0.80"
os.environ["CHAT_RATE_PER_MINUTE"] = "0"
os.environ["OFFICER_ACCOUNTS"] = "officer:officer-demo,second:second-pass"
os.environ["SECRET_KEY"] = "test-secret"
# Keys from the developer's own environment must never reach tests: agents use a fake LLM.
for _key in ("GEMINI_API_KEY", "GROQ_API_KEY", "OLLAMA_BASE_URL"):
    os.environ[_key] = ""

import psycopg  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402


def _ensure_test_database() -> None:
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    base, dbname = url.rsplit("/", 1)
    with psycopg.connect(f"{base}/postgres", autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone():
            conn.execute(f'CREATE DATABASE "{dbname}"')


@pytest.fixture(scope="session")
def engine():
    _ensure_test_database()
    from app.config import get_settings
    from app.db import engine, init_db
    from scripts.seed import load

    SQLModel.metadata.drop_all(engine)
    init_db(engine)
    with Session(engine) as s:
        load(get_settings().data_dir, s, history_limit=80)
    return engine


@pytest.fixture(autouse=True)
def clean_operational_tables(engine):
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE audit_logs, grievance_events, work_orders, notifications, chat_sessions, sla_alerts, "
            "webhook_deliveries, grievances, citizens RESTART IDENTITY CASCADE"
        ))
    yield


def officer_token(name: str = "officer") -> str:
    from app.auth import issue_token
    return issue_token(name)[0]


@pytest.fixture
def client(engine):
    """Signed in as an officer (most tests act as an officer or as the agents' credential)."""
    from app.main import app
    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {officer_token()}"
        yield c


@pytest.fixture
def anon(engine):
    """Not signed in: the citizen / public view."""
    from app.main import app
    with TestClient(app) as c:
        yield c
