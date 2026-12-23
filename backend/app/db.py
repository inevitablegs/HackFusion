"""Database engine, schema setup and session dependency."""

import logging
from collections.abc import Iterator
from datetime import datetime, timezone

from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

log = logging.getLogger(__name__)
engine = create_engine(get_settings().database_url, pool_pre_ping=True)

SEQUENCES = ("grievance_seq", "work_order_seq", "citizen_seq")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def init_db(bind=engine) -> None:
    """Create the pgvector extension, all tables, sequences and vector indexes (idempotent)."""
    with bind.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

    from app import models  # noqa: F401  (registers tables on SQLModel.metadata)

    SQLModel.metadata.create_all(bind)
    dim = get_settings().embedding_dim
    with bind.begin() as conn:
        # create_all() does not add columns to existing tables: add later-phase columns here.
        for column, sql_type in (("ai_summary", "text"), ("ai_details", "jsonb"),
                                 ("breach_risk", "double precision"), ("risk_checked_at", "timestamptz")):
            conn.execute(text(f"ALTER TABLE grievances ADD COLUMN IF NOT EXISTS {column} {sql_type}"))
        for column, sql_type in (("attempts", "integer NOT NULL DEFAULT 1"), ("last_attempt_at", "timestamptz")):
            conn.execute(text(f"ALTER TABLE work_orders ADD COLUMN IF NOT EXISTS {column} {sql_type}"))
        for seq in SEQUENCES:
            conn.execute(text(f"CREATE SEQUENCE IF NOT EXISTS {seq}"))
        for table in ("history_cases", "grievances"):
            # If EMBEDDING_DIM changed (e.g. switching model), rebuild the vector column.
            # Embeddings are derived data: re-create them with scripts.embed_history.
            current = conn.execute(text(
                "SELECT atttypmod FROM pg_attribute "
                "WHERE attrelid = CAST(:t AS regclass) AND attname = 'embedding' AND NOT attisdropped"
            ), {"t": table}).scalar()
            if current is not None and current != dim:
                log.warning("%s.embedding is %s-dim, settings say %s: rebuilding the column "
                            "(run scripts.embed_history)", table, current, dim)
                conn.execute(text(f"DROP INDEX IF EXISTS ix_{table}_embedding"))
                conn.execute(text(f"ALTER TABLE {table} DROP COLUMN embedding"))
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN embedding vector({dim})"))
            conn.execute(text(
                f"CREATE INDEX IF NOT EXISTS ix_{table}_embedding "
                f"ON {table} USING hnsw (embedding vector_cosine_ops)"
            ))


def next_id(session: Session, sequence: str, prefix: str, with_year: bool = True) -> str:
    if sequence not in SEQUENCES:
        raise ValueError(f"unknown sequence {sequence}")
    n = session.execute(text(f"SELECT nextval('{sequence}')")).scalar_one()
    return f"{prefix}-{utcnow().year}-{n:05d}" if with_year else f"{prefix}-{n:05d}"


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
