"""④ Duplicate / incident detection.

Finds an open grievance that is probably the same real-world incident: same taluka,
filed in the last 7 days, and very similar text (cosine >= 0.92). Without
embeddings it falls back to same category + taluka + locality. The match is only
a *suggestion*: an officer confirms it with POST /api/grievances/{id}/link-incident.
"""

from datetime import timedelta

from sqlalchemy import func
from sqlmodel import Session, select

from app.db import utcnow
from app.models import Grievance
from app.services import observability

WINDOW = timedelta(days=7)
# multilingual-e5 scores are compressed: unrelated history pairs have a median of 0.80
# and a 99th percentile of 0.886, so 0.82 (the original design value) would match
# almost everything. At 0.92 only 0.03% of different-category pairs pass.
MIN_SIMILARITY = 0.92


@observability.observe(name="agent.duplicate", record=lambda r: r or {"duplicate": None})
def find_candidate(session: Session, g: Grievance) -> dict | None:
    if not g.taluka:
        return None
    base = [
        Grievance.id != g.id,
        Grievance.taluka == g.taluka,
        Grievance.submitted_at >= utcnow() - WINDOW,
        Grievance.status != "Closed",
    ]
    if g.embedding is not None:
        dist = Grievance.embedding.cosine_distance(g.embedding).label("dist")
        row = session.exec(
            select(Grievance, dist).where(*base, Grievance.embedding.is_not(None))
            .order_by(dist).limit(1)
        ).first()
        if row and 1 - row[1] >= MIN_SIMILARITY:
            other, d = row
            return {"grievance_id": other.id, "similarity": round(1 - d, 3), "method": "embedding",
                    "incident_group_id": other.incident_group_id, "category_id": other.category_id}
        return None
    if not g.locality:
        return None
    other = session.exec(
        select(Grievance).where(
            *base, Grievance.category_id == g.category_id,
            func.lower(Grievance.locality) == g.locality.lower(),
        ).order_by(Grievance.submitted_at.desc()).limit(1)
    ).first()
    if other:
        return {"grievance_id": other.id, "similarity": None, "method": "same category+taluka+locality",
                "incident_group_id": other.incident_group_id, "category_id": other.category_id}
    return None
