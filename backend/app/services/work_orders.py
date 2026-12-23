"""Work orders to departments (used by the API and by the Action agent)."""

from fastapi import HTTPException
from sqlmodel import Session

from app import audit
from app.db import next_id
from app.models import Category, Department, Grievance, WorkOrder
from app.schemas import ActorFields
from app.services import webhooks


def create(
    session: Session, g: Grievance, who: ActorFields, *, department_id: str | None = None,
    kind: str = "WORK_ORDER", instructions: str | None = None,
) -> WorkOrder:
    """Create, dispatch and audit a work order. The caller commits."""
    if g.status == "Closed":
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
        "grievance_id": g.id,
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
        "synthetic_demo": True,
    }
    status, response = webhooks.dispatch(dept.mock_webhook_id, payload)
    wo = WorkOrder(
        id=wo_id, grievance_id=g.id, department_id=dept.department_id, webhook_id=dept.mock_webhook_id,
        kind=kind, payload=payload, status=status, dispatch_response=response,
    )
    session.add(wo)
    audit.record(
        session, who, "create_escalation" if kind == "ESCALATION" else "create_work_order", g.id,
        reasoning=who.reasoning or f"{kind} {wo_id} -> {dept.mock_webhook_id} ({status})",
    )
    return wo
