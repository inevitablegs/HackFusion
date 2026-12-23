"""Grievance status rules and the safety guard on status changes.

This is the second layer of protection: even if an agent misbehaves, the API
refuses (HTTP 403) to let AI_SYSTEM, or the SYSTEM actor used by automated
callbacks, resolve or close a human-only case.
"""

from dataclasses import dataclass

from app.models import Category, Grievance
from app import policy

TRANSITIONS: dict[str, set[str]] = {
    "Submitted": {"In Progress"},
    "In Progress": {"Resolved"},
    "Resolved": {"Closed", "Reopened"},
    "Closed": {"Reopened"},
    "Reopened": {"In Progress"},
}

# Moves that end a case. Only these are guarded for automated actors.
FINALISING = {"Resolved", "Closed"}

# A citizen can only confirm (Resolved -> Closed) or dispute (-> Reopened).
CITIZEN_ALLOWED = {("Resolved", "Closed"), ("Resolved", "Reopened"), ("Closed", "Reopened")}


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    http_status: int = 200
    reason: str = ""
    rule: str | None = None


def check_status_change(
    grievance: Grievance, category: Category, to_status: str, actor: str,
    confidence: float | None, threshold: float,
) -> Verdict:
    frm = grievance.status
    if to_status not in TRANSITIONS.get(frm, set()):
        allowed = ", ".join(sorted(TRANSITIONS.get(frm, set()))) or "none"
        return Verdict(False, 409, f"Cannot move from '{frm}' to '{to_status}'. Allowed next: {allowed}.")

    if actor == "CITIZEN" and (frm, to_status) not in CITIZEN_ALLOWED:
        return Verdict(False, 403, "Citizens can only confirm a resolution or dispute it.")

    # Automated actors: the AI, and SYSTEM (e.g. a department webhook reporting work done).
    if actor in ("AI_SYSTEM", "SYSTEM") and to_status in FINALISING:
        if policy.is_human_only(category, grievance.sensitive, grievance.identity_hiding):
            rule = " | ".join(
                r for r, on in (
                    (f"{category.category_id}.sensitive=True", category.sensitive or grievance.sensitive),
                    (f"{category.category_id}.identity_hiding=True", category.identity_hiding or grievance.identity_hiding),
                    (f"{category.category_id}.auto_resolution_allowed=False", not category.auto_resolution_allowed),
                ) if on
            )
            return Verdict(False, 403, f"{actor} may not resolve or close a human-only case.", rule)
        if actor == "AI_SYSTEM" and (confidence is None or confidence < threshold):
            return Verdict(
                False, 403, "AI_SYSTEM confidence is below the threshold; a human must decide.",
                f"confidence {confidence if confidence is not None else 'missing'} < {threshold:.2f}",
            )

    return Verdict(True)
