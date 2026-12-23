"""Audit logging: one row per action, by the AI or a human."""

from sqlmodel import Session

from app.auth import signed_in
from app.models import AuditLog
from app.schemas import ActorFields
from app.services import observability


def record(
    session: Session,
    who: ActorFields,
    action: str,
    target_id: str | None,
    *,
    policy_rule: str | None = None,
    outcome: str = "OK",
    reasoning: str | None = None,
    agent_name: str | None = None,
    model: str | None = None,
    confidence: float | None = None,
) -> AuditLog:
    """Add an audit row to the session. The caller commits."""
    row = AuditLog(
        actor=who.actor,
        model=model or who.model,
        confidence=confidence if confidence is not None else who.confidence,
        reasoning=reasoning or who.reasoning,
        agent_name=agent_name or who.agent_name,
        # A signed-in officer is recorded by their account name, whatever the client claimed.
        actor_ref=f"officer:{signed_in.get()}" if who.actor == "HUMAN_OFFICER" and signed_in.get() else who.actor_ref,
        action=action,
        target_id=target_id,
        policy_rule=policy_rule,
        outcome=outcome,
        trace_id=who.trace_id or observability.current_trace_id(),
    )
    session.add(row)
    return row
