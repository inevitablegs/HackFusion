"""⑤ Priority / triage: an explainable score from 0 to 100.

score = 100 x (0.35 severity + 0.25 urgency + 0.25 affected population + 0.15 vulnerability)

- severity: the category's default priority (Category Master)
- urgency: from the Intake agent (falls back to severity)
- affected population: open complaints about the same problem nearby (same category
  and taluka, last 14 days), so a cluster rises without one loud complaint dominating
- vulnerability: sensitive categories and distressed citizens

The label can rise above the category default, never fall below it.
"""

from datetime import timedelta

from sqlalchemy import func
from sqlmodel import Session, select

from app.db import utcnow
from app.models import Category, Grievance
from app.services import observability

LEVELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
SEVERITY = {"LOW": 0.25, "MEDIUM": 0.5, "HIGH": 0.75, "CRITICAL": 1.0}
URGENCY = {"low": 0.25, "medium": 0.5, "high": 0.75, "critical": 1.0}
WEIGHTS = {"severity": 0.35, "urgency": 0.25, "affected": 0.25, "vulnerability": 0.15}


def label_for(score: float) -> str:
    return "CRITICAL" if score >= 80 else "HIGH" if score >= 60 else "MEDIUM" if score >= 40 else "LOW"


def raise_level(level: str, steps: int = 1) -> str:
    return LEVELS[min(LEVELS.index(level) + steps, len(LEVELS) - 1)] if level in LEVELS else level


@observability.observe(name="agent.priority", record=lambda r: {"score": r[0], "label": r[1], "factors": r[2]})
def score(session: Session, g: Grievance, cat: Category) -> tuple[float, str, dict]:
    severity = SEVERITY.get(cat.default_priority, 0.5)
    urgency = URGENCY.get(g.urgency or "", severity)
    nearby = 0
    if g.taluka:
        nearby = session.exec(
            select(func.count()).select_from(Grievance).where(
                Grievance.id != g.id, Grievance.category_id == g.category_id, Grievance.taluka == g.taluka,
                Grievance.status.in_(("Submitted", "In Progress", "Reopened")),
                Grievance.submitted_at >= utcnow() - timedelta(days=14),
            )
        ).one()
    affected = min(0.2 + 0.2 * nearby, 1.0)
    vulnerability = 1.0 if cat.sensitive else 0.6 if g.sentiment == "distressed" else 0.2
    parts = {"severity": severity, "urgency": urgency, "affected": affected, "vulnerability": vulnerability}
    value = round(100 * sum(WEIGHTS[k] * v for k, v in parts.items()), 1)
    computed = label_for(value)
    label = max(cat.default_priority, computed, key=lambda lvl: LEVELS.index(lvl) if lvl in LEVELS else 0)
    factors = {**{k: round(v, 2) for k, v in parts.items()}, "weights": WEIGHTS,
               "open_similar_nearby": nearby, "category_default": cat.default_priority, "score_label": computed}
    return value, label, factors
