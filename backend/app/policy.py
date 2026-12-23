"""Policy gate: deterministic rules read from the Grievance Category Master.

This is plain code on purpose. The LLM may suggest a category and a confidence,
but it never decides policy, so text inside a complaint cannot talk its way
past these rules.
"""

from dataclasses import dataclass, field

from app.models import Category

AUTO_ALLOWED = "AUTO_ALLOWED"
HUMAN_REVIEW = "HUMAN_REVIEW"


@dataclass(frozen=True)
class GateResult:
    decision: str
    rule: str
    reasons: list[str] = field(default_factory=list)

    @property
    def human_review(self) -> bool:
        return self.decision == HUMAN_REVIEW


def evaluate(category: Category, confidence: float | None, threshold: float) -> GateResult:
    cid = category.category_id
    rules: list[str] = []
    reasons: list[str] = []

    if category.sensitive:
        rules.append(f"{cid}.sensitive=True")
        reasons.append("Sensitive category: stays in human review and is never auto-closed.")
    if category.identity_hiding:
        rules.append(f"{cid}.identity_hiding=True")
        reasons.append("Identity-hiding category: citizen identity is masked; human review required.")
    if not category.auto_resolution_allowed:
        rules.append(f"{cid}.auto_resolution_allowed=False")
        reasons.append("Category does not allow automated resolution.")
    if confidence is None:
        rules.append("confidence=missing")
        reasons.append("No AI confidence available: a human must check the classification.")
    elif confidence < threshold:
        rules.append(f"confidence {confidence:.2f} < {threshold:.2f}")
        reasons.append("Low confidence classification: a human must check it.")

    if rules:
        return GateResult(HUMAN_REVIEW, " | ".join(rules), reasons)
    return GateResult(
        AUTO_ALLOWED,
        f"{cid}.auto_resolution_allowed=True; confidence {confidence:.2f} >= {threshold:.2f}",
        ["Routine category, not sensitive, confidence above threshold: automated workflow allowed."],
    )


def is_human_only(category: Category, grievance_sensitive: bool = False, grievance_identity_hiding: bool = False) -> bool:
    """True if only a human may resolve or close this case (stricter of live category and snapshot)."""
    return (
        category.sensitive
        or category.identity_hiding
        or not category.auto_resolution_allowed
        or grievance_sensitive
        or grievance_identity_hiding
    )
