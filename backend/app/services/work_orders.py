"""Department work orders, escalations and resolution notices, sent by webhook.

One rule for every caller (API, Action agent, SLA agent, dispute handler, officer):

- routed or transferred  -> WORK_ORDER (ESCALATION if CRITICAL) to the department,
  unless it already has one for this round of work (see `on_routed`);
- resolved or closed     -> RESOLUTION_NOTICE, so the department can close its ticket;
- escalated              -> ESCALATION (SLA agent, citizen dispute).

A send that fails is kept as DISPATCH_FAILED. An officer can retry it, and the SLA
scan retries it once by itself (`retry_failed`).
"""

from fastapi import HTTPException
from sqlmodel import Session, select

from app import audit
from app.db import next_id, utcnow
from app.models import Category, Department, Grievance, GrievanceEvent, WorkOrder
from app.schemas import ActorFields
from app.services import webhooks

TASK_KINDS = ("WORK_ORDER", "ESCALATION")  # kinds a department works on and reports done
AUTO_RETRIES = 1  # automatic re-sends of a failed webhook, on top of the first attempt


def default_instructions(g: Grievance, cat: Category) -> str:
    where = ", ".join(x for x in (g.locality, g.taluka) if x) or "the reported location"
    return (f"{cat.subcategory} reported at {where}. Inspect and fix, then report completion. "
            f"Priority {g.priority}; due {g.due_at:%Y-%m-%d}.")


def create(
    session: Session, g: Grievance, who: ActorFields, *, department_id: str | None = None,
    kind: str = "WORK_ORDER", instructions: str | None = None, extra: dict | None = None,
) -> WorkOrder:
    """Create, dispatch and audit a work order. The caller commits."""
    if g.status == "Closed" and kind != "RESOLUTION_NOTICE":
        raise HTTPException(409, "Grievance is closed; reopen it before creating a work order.")
    dept = session.get(Department, department_id or g.department_id)
    if not dept:
        raise HTTPException(422, f"Unknown department_id {department_id}")
    cat = session.get(Category, g.category_id)

    wo_id = next_id(session, "work_order_seq", "WO")
    # No citizen details in the payload: departments get the case, not the person.
    payload = {
        "work_order_id": wo_id,
        "kind": kind,
        "webhook_id": dept.mock_webhook_id,
        "grievance_id": g.id,
        "grievance_status": g.status,
        "department_id": dept.department_id,
        "department_name": dept.department_name,
        "category_id": g.category_id,
        "category": cat.category,
        "subcategory": cat.subcategory,
        "taluka": g.taluka,
        "locality": g.locality,
        "priority": g.priority,
        "sensitive": g.sensitive,
        "due_at": g.due_at.isoformat(),
        "summary": g.description_en or g.original_text,
        "instructions": instructions,
        **(extra or {}),
        "synthetic_demo": True,
    }
    status, response = webhooks.dispatch(dept.mock_webhook_id, payload)
    wo = WorkOrder(
        id=wo_id, grievance_id=g.id, department_id=dept.department_id, webhook_id=dept.mock_webhook_id,
        kind=kind, payload=payload, status=status, dispatch_response=response, last_attempt_at=utcnow(),
    )
    session.add(wo)
    action = {"ESCALATION": "create_escalation", "RESOLUTION_NOTICE": "send_resolution_notice"}.get(kind, "create_work_order")
    audit.record(session, who, action, g.id,
                 reasoning=who.reasoning or f"{kind} {wo_id} -> {dept.mock_webhook_id} ({status})")
    return wo


def _as_workflow(who: ActorFields, reasoning: str) -> ActorFields:
    """Same actor as the change that caused it, labelled as the workflow step."""
    return who.model_copy(update={"agent_name": "workflow", "reasoning": reasoning})


def on_routed(session: Session, g: Grievance, who: ActorFields) -> WorkOrder | None:
    """The case was routed or transferred: make sure its department has a work order.

    Skipped when the department already got a work order or escalation since the case
    last entered Submitted or Reopened (e.g. the dispute escalation), so one round of
    work never sends two. The caller commits.
    """
    since = session.exec(
        select(GrievanceEvent.created_at).where(GrievanceEvent.grievance_id == g.id,
                                                GrievanceEvent.to_status.in_(("Submitted", "Reopened")))
        .order_by(GrievanceEvent.created_at.desc())
    ).first() or g.submitted_at
    sent = session.exec(
        select(WorkOrder.id).where(WorkOrder.grievance_id == g.id, WorkOrder.department_id == g.department_id,
                                   WorkOrder.kind.in_(TASK_KINDS), WorkOrder.created_at >= since)
    ).first()
    if sent:
        return None
    kind = "ESCALATION" if g.priority == "CRITICAL" else "WORK_ORDER"
    cat = session.get(Category, g.category_id)
    return create(session, g, _as_workflow(who, f"Sent automatically on routing to {g.department_id} ({kind})."),
                  kind=kind, instructions=default_instructions(g, cat))


def on_finished(session: Session, g: Grievance, who: ActorFields, note: str | None) -> WorkOrder:
    """The case was resolved or closed: tell the department. The caller commits."""
    what = "resolved" if g.status == "Resolved" else "closed"
    by = {"CITIZEN": "the citizen confirmed the fix", "HUMAN_OFFICER": "an officer"}.get(who.actor, who.actor)
    return create(
        session, g, _as_workflow(who, f"Case {what} ({by}); department notified to close its ticket."),
        kind="RESOLUTION_NOTICE", instructions=f"Case {what}; close the department ticket. No further work.",
        extra={"resolution_note": note, "finished_by": who.actor},
    )


def retry(session: Session, wo: WorkOrder, who: ActorFields) -> WorkOrder:
    """Send a failed webhook again, same payload. The caller commits."""
    if wo.status != "DISPATCH_FAILED":
        raise HTTPException(409, f"Work order {wo.id} is {wo.status}; only a failed send can be retried.")
    status, response = webhooks.dispatch(wo.webhook_id, wo.payload)
    wo.attempts += 1
    wo.status, wo.dispatch_response, wo.last_attempt_at = status, response, utcnow()
    session.add(wo)
    audit.record(session, who, "retry_dispatch", wo.grievance_id,
                 reasoning=f"{who.reasoning or f'Retry of {wo.id} -> {wo.webhook_id}.'} "
                           f"Attempt {wo.attempts}: {status} ({response}).")
    return wo


def retry_failed(session: Session) -> list[dict]:
    """Automatic retry, run by the SLA scan: each failed send gets AUTO_RETRIES more tries."""
    who = ActorFields(actor="SYSTEM", agent_name="dispatch_retry", model="rules:dispatch_retry")
    out = []
    for wo in session.exec(select(WorkOrder).where(WorkOrder.status == "DISPATCH_FAILED",
                                                   WorkOrder.attempts <= AUTO_RETRIES)).all():
        retry(session, wo, who.model_copy(update={"reasoning": f"Automatic retry of {wo.id} -> {wo.webhook_id}."}))
        out.append({"work_order_id": wo.id, "status": wo.status, "attempts": wo.attempts})
    return out
