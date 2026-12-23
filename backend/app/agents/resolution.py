"""⑧ Resolution and dispute handling (code, no LLM).

- A department reports a work order done (simulated webhook callback):
  routine case -> Resolved by SYSTEM, and the citizen is asked to confirm or dispute;
  human-only case -> stays open and waits for an officer (the API would refuse
  SYSTEM anyway, with a 403).
- The citizen disputes a resolution (-> Reopened): priority goes up one level and
  an ESCALATION work order goes to the department.
Closing is never automatic: the citizen confirms, or an officer closes.
"""

from fastapi import HTTPException
from sqlmodel import Session

from app import audit, policy
from app.agents import triage
from app.db import utcnow
from app.models import Category, Grievance, GrievanceEvent, WorkOrder
from app.schemas import ActorFields, StatusIn, WorkOrderComplete
from app.services import work_orders


def department_completed(session: Session, wo: WorkOrder, body: WorkOrderComplete) -> str:
    """Returns what happened, for the API response."""
    from app.routers.grievances import change_status  # in-process: same guard as the public route

    if wo.kind not in work_orders.TASK_KINDS:
        raise HTTPException(422, f"{wo.id} is a {wo.kind}: there is no work to report done.")
    if wo.status == "COMPLETED":
        raise HTTPException(409, f"Work order {wo.id} is already completed.")
    g = session.get(Grievance, wo.grievance_id)
    cat = session.get(Category, g.category_id)
    wo.status = "COMPLETED"
    wo.dispatch_response = f"{wo.dispatch_response or ''} | completed {utcnow():%Y-%m-%d %H:%M}".strip(" |")
    session.add(wo)
    audit.record(session, body, "work_order_completed", g.id, reasoning=f"{wo.id}: {body.note}")

    if g.status != "In Progress":
        session.commit()
        return f"Work order completed; grievance stays {g.status}."
    if policy.is_human_only(cat, g.sensitive, g.identity_hiding):
        session.add(GrievanceEvent(grievance_id=g.id, from_status=g.status, to_status=g.status, actor=body.actor,
                                   note=f"Department reported completion ({wo.id}); waiting for officer review."))
        session.commit()
        return "Work order completed; human-only case, so it waits for an officer to resolve."
    session.commit()
    change_status(g.id, StatusIn(actor=body.actor, status="Resolved", note=body.note,
                                 agent_name="department_callback", actor_ref=wo.department_id,
                                 reasoning=f"Department reported {wo.id} done; routine case, so it is Resolved "
                                           "and the citizen is asked to confirm."),
                  x_role="officer", session=session)
    return "Work order completed; grievance Resolved and the citizen was asked to confirm."


def citizen_disputed(session: Session, g: Grievance) -> None:
    """After a citizen moves a case to Reopened. The caller has committed the status change."""
    before = g.priority
    g.priority = triage.raise_level(g.priority)
    g.priority_score = min((g.priority_score or 50) + 10, 100)
    session.add(g)
    who = ActorFields.model_construct(
        actor="SYSTEM", model=None, confidence=None, agent_name="dispute_handler", actor_ref=None, trace_id=None,
        reasoning=f"Citizen disputed the resolution (reopen #{g.reopen_count}); priority {before} -> {g.priority}.",
    )
    audit.record(session, who, "dispute_escalation", g.id)
    work_orders.create(session, g, who, kind="ESCALATION",
                       instructions=f"Citizen reports the problem is not fixed (reopen #{g.reopen_count}). "
                                    "Supervisor to re-inspect and confirm the fix.")
    session.commit()
