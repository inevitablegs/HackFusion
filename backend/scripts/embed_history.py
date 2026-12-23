"""Embed history complaints (and any live grievances missing a vector) and store them in pgvector.

    python -m scripts.embed_history            # only rows without an embedding
    python -m scripts.embed_history --force    # recompute everything

Runs fully on this machine. The first run downloads the model
(multilingual-e5-small: about 470 MB).
"""

import argparse
import time

from sqlmodel import Session, select

from app.config import get_settings
from app.db import engine, init_db
from app.models import Grievance, HistoryCase
from app.services import embeddings


def _run(session: Session, rows: list, text_of, kind: str, label: str, batch: int) -> None:
    if not rows:
        print(f"{label}: nothing to embed.")
        return
    print(f"{label}: embedding {len(rows)} rows...")
    t0 = time.time()
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        for r, v in zip(chunk, embeddings.embed([text_of(r) for r in chunk], kind, batch_size=batch)):
            r.embedding = v
            session.add(r)
        session.commit()
        print(f"  {min(i + batch, len(rows))}/{len(rows)}  ({time.time() - t0:.0f}s)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="recompute all embeddings")
    ap.add_argument("--batch", type=int, default=32)
    args = ap.parse_args()

    s = get_settings()
    print(f"Model: {s.embedding_model} ({s.embedding_dim} dims)")
    init_db()
    with Session(engine) as session:
        hq = select(HistoryCase).order_by(HistoryCase.grievance_id)
        gq = select(Grievance).order_by(Grievance.id)
        if not args.force:
            hq = hq.where(HistoryCase.embedding.is_(None))
            gq = gq.where(Grievance.embedding.is_(None))
        # History = stored documents ("passage"); grievances = queries / symmetric comparisons.
        _run(session, session.exec(hq).all(), lambda r: r.complaint_text, "passage", "History", args.batch)
        _run(session, session.exec(gq).all(), lambda g: g.description_en or g.original_text, "query",
             "Grievances", args.batch)
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
