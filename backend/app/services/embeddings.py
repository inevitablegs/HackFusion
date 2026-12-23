"""Local multilingual embeddings (default: intfloat/multilingual-e5-small).

Marathi, Hindi and English text share one vector space, so a Marathi complaint
can match English history cases. The model loads lazily on first use and runs
fully on this machine.

E5 models expect a prefix: "passage: " for stored documents and "query: " for
searches and for symmetric comparisons (grievance vs grievance, used for
duplicates). Other models get no prefix.
"""

import logging
import threading
from typing import Literal

from app.config import get_settings

log = logging.getLogger(__name__)

Kind = Literal["query", "passage"]

_model = None
_lock = threading.Lock()


class EmbeddingsUnavailable(RuntimeError):
    pass


def available() -> bool:
    return get_settings().embeddings_enabled


def _prefix(kind: Kind) -> str:
    return f"{kind}: " if "e5" in get_settings().embedding_model.lower() else ""


def _load():
    global _model
    if _model is not None:
        return _model
    with _lock:
        if _model is None:
            if not available():
                raise EmbeddingsUnavailable("Embeddings are disabled (EMBEDDINGS_ENABLED=false).")
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as e:
                raise EmbeddingsUnavailable(
                    "sentence-transformers is not installed: pip install -r requirements-ml.txt"
                ) from e
            s = get_settings()
            log.info("Loading embedding model %s (first run downloads it)...", s.embedding_model)
            model = SentenceTransformer(s.embedding_model)
            dim = model.get_sentence_embedding_dimension()
            if dim != s.embedding_dim:
                raise EmbeddingsUnavailable(
                    f"{s.embedding_model} outputs {dim}-dim vectors but EMBEDDING_DIM={s.embedding_dim}."
                )
            _model = model
    return _model


def embed(texts: list[str], kind: Kind, batch_size: int = 32) -> list[list[float]]:
    model = _load()
    prefix = _prefix(kind)
    vectors = model.encode(
        [prefix + t for t in texts], batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False,
    )
    return vectors.tolist()


def embed_one(text: str, kind: Kind) -> list[float]:
    return embed([text], kind)[0]
