"""Semantic search over the Grievance History (used by the API and by the agents)."""

from sqlalchemy import func
from sqlmodel import Session, select

from app.models import HistoryCase
from app.services import embeddings


class RetrievalUnavailable(Exception):
    pass


def semantic_search(session: Session, text: str, k: int = 5, filters: tuple = ()) -> list[tuple[HistoryCase, float]]:
    """Top-k history cases by cosine similarity. Returns (case, similarity) pairs."""
    embedded = session.exec(
        select(func.count()).select_from(HistoryCase).where(HistoryCase.embedding.is_not(None))
    ).one()
    if not embedded:
        raise RetrievalUnavailable("History is not embedded yet. Run: python -m scripts.embed_history")
    try:
        vec = embeddings.embed_one(text, "query")
    except embeddings.EmbeddingsUnavailable as e:
        raise RetrievalUnavailable(str(e)) from e
    dist = HistoryCase.embedding.cosine_distance(vec).label("dist")
    rows = session.exec(
        select(HistoryCase, dist).where(HistoryCase.embedding.is_not(None), *filters).order_by(dist).limit(k)
    ).all()
    return [(h, 1 - d) for h, d in rows]
