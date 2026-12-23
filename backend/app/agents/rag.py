"""③ Case Memory: similar past cases as evidence, plus the confidence blend.

Retrieved cases are evidence for the officer and a second opinion on the
category; they never decide anything alone. The final confidence blends the
LLM's own confidence with how many of the top-5 neighbours share its category,
so a weak or confused model cannot push a case into the automated path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

from sqlmodel import Session, select

from app.models import HistoryCase
from app.services import history, observability

K = 5
LLM_WEIGHT, RETRIEVAL_WEIGHT = 0.6, 0.4
NO_RETRIEVAL_FACTOR = 0.9  # without a second opinion, the LLM's confidence is discounted
FALLBACK_CAP = 0.79        # no LLM at all: always below the 0.80 threshold
LOW_AGREEMENT = 0.2        # at most 1 of 5 neighbours agree


@dataclass
class Retrieval:
    cases: list[dict]
    agreement: float | None  # share of the top-k with the predicted category
    precedents: dict = field(default_factory=dict)  # stats for the predicted category


def _case(h: HistoryCase, sim: float) -> dict:
    days = (h.resolution_date - h.submission_date).days if h.resolution_date else None
    return {
        "grievance_id": h.grievance_id, "category_id": h.category_id, "subcategory": h.subcategory,
        "taluka": h.broad_location_taluka, "status": h.status, "similarity": round(sim, 3),
        "resolution_days": days, "sla_days": h.sla_days,
        "resolution_text": (h.resolution_text or "")[:200],
        "complaint_text": h.complaint_text[:240],
    }


def precedents(session: Session, category_id: str) -> dict:
    rows = session.exec(select(HistoryCase).where(HistoryCase.category_id == category_id)).all()
    resolved = [h for h in rows if h.resolution_date]
    durations = [(h.resolution_date - h.submission_date).days for h in resolved]
    breached = sum(1 for d, h in zip(durations, resolved) if d > h.sla_days)
    return {
        "category_id": category_id,
        "past_cases": len(rows),
        "resolved": len(durations),
        "median_resolution_days": median(durations) if durations else None,
        "sla_breach_rate": round(breached / len(durations), 2) if durations else None,
        "still_open": sum(1 for h in rows if h.status in ("Submitted", "In Progress")),
    }


@observability.observe(name="agent.case_memory", as_type="retriever", record=lambda r: None if r is None else {
    "agreement": r.agreement, "precedents": r.precedents,
    "cases": [{k: c[k] for k in ("grievance_id", "category_id", "similarity")} for c in r.cases]})
def retrieve(session: Session, text: str, category_id: str | None) -> Retrieval | None:
    """None when search is unavailable (no embeddings): the blend then discounts the LLM."""
    try:
        hits = history.semantic_search(session, text, k=K)
    except history.RetrievalUnavailable:
        return None
    cases = [_case(h, s) for h, s in hits]
    agreement = (sum(1 for c in cases if c["category_id"] == category_id) / len(cases)) if cases and category_id else None
    return Retrieval(cases, agreement, precedents(session, category_id) if category_id else {})


def blend(llm_confidence: float, retrieval: Retrieval | None, source: str) -> tuple[float, str, list[str]]:
    """Returns (final confidence, explanation, extra review flags)."""
    flags: list[str] = []
    if source != "llm":
        flags.append("intake:fallback_classifier")
        final = min(llm_confidence, FALLBACK_CAP)
        how = f"No LLM: similar-case vote {llm_confidence:.2f}, capped at {FALLBACK_CAP}."
    elif retrieval is None or retrieval.agreement is None:
        final = llm_confidence * NO_RETRIEVAL_FACTOR
        how = f"LLM {llm_confidence:.2f} x {NO_RETRIEVAL_FACTOR} (similar-case search unavailable)."
    else:
        final = LLM_WEIGHT * llm_confidence + RETRIEVAL_WEIGHT * retrieval.agreement
        agree = round(retrieval.agreement * len(retrieval.cases))
        how = (f"{LLM_WEIGHT} x LLM {llm_confidence:.2f} + {RETRIEVAL_WEIGHT} x agreement {retrieval.agreement:.2f} "
               f"({agree}/{len(retrieval.cases)} similar past cases share the category).")
        if retrieval.agreement <= LOW_AGREEMENT:
            flags.append("retrieval:low_agreement")
    return round(final, 3), how, flags
