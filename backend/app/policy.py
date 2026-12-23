"""Policy gate: deterministic rules read from the Grievance Category Master.

This is plain code on purpose. The LLM may suggest a category and a confidence,
but it never decides policy, so text inside a complaint cannot talk its way
past these rules.
"""

from dataclasses import dataclass, field

from app.models import Category
from app.services import observability

AUTO_ALLOWED = "AUTO_ALLOWED"
HUMAN_REVIEW = "HUMAN_REVIEW"

FLAG_REASONS = {
    "signal:women_safety": "Text mentions harassment or a women-safety concern: a human must review it.",
    "signal:child_safety": "Text mentions a child-safety concern: a human must review it.",
    "signal:electrical_hazard": "Text mentions an electrical hazard: a human must review it.",
    "signal:threat": "Text mentions a threat or violence: a human must review it.",
    "signal:confidential_medical": "Text mentions a confidential medical matter: a human must review it.",
    "signal:instruction_like_text": "Complaint contains instruction-like text aimed at the system: a human must review it.",
    "intake:fallback_classifier": "No LLM was available; the category came from similar past cases only.",
    "retrieval:low_agreement": "Similar past cases mostly belong to a different category.",
}


@dataclass(frozen=True)
class GateResult:
    decision: str
    rule: str
    reasons: list[str] = field(default_factory=list)

    @property
    def human_review(self) -> bool:
        return self.decision == HUMAN_REVIEW


@observability.observe(name="agent.policy_gate", as_type="guardrail", record=lambda r: {
    "decision": r.decision, "rule": r.rule, "reasons": r.reasons})
def evaluate(
    category: Category, confidence: float | None, threshold: float, flags: list[str] | None = None,
) -> GateResult:
    """`flags` are extra review triggers (e.g. sensitive words found). They can only add rules."""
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
    for flag in flags or []:
        rules.append(flag)
        reasons.append(FLAG_REASONS.get(flag, f"Flagged for human review ({flag})."))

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
