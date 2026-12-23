"""Official routes: POST /api/work-orders and GET /api/audit-logs, plus GET /api/health."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlmodel import Session, select

from app import audit
from app.config import get_settings
from app.db import get_session, next_id
from app.models import AuditLog, Category, Department, Grievance, HistoryCase, WorkOrder
from app.routers.grievances import get_grievance_or_404
from app.schemas import AuditLogOut, WorkOrderCreate, WorkOrderOut
from app.services import embeddings, observability, webhooks

router = APIRouter(prefix="/api", tags=["operations"])


@router.post("/work-orders", response_model=WorkOrderOut, status_code=201, summary="Create a mock department work order")
def create_work_order(body: WorkOrderCreate, session: Session = Depends(get_session)):
    g = get_grievance_or_404(session, body.grievance_id)
    if g.status == "Closed":
        raise HTTPException(409, "Grievance is closed; reopen it before creating a work order.")
    dept = session.get(Department, body.department_id or g.department_id)
    if not dept:
        raise HTTPException(422, f"Unknown department_id {body.department_id}")
    cat = session.get(Category, g.category_id)

    wo_id = next_id(session, "work_order_seq", "WO")
    # No citizen details in the payload: departments get the case, not the person.
    payload = {
        "work_order_id": wo_id,
        "kind": body.kind,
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
        "instructions": body.instructions,
        "synthetic_demo": True,
    }
    status, response = webhooks.dispatch(dept.mock_webhook_id, payload)
    wo = WorkOrder(
        id=wo_id, grievance_id=g.id, department_id=dept.department_id, webhook_id=dept.mock_webhook_id,
        kind=body.kind, payload=payload, status=status, dispatch_response=response,
    )
    session.add(wo)
    audit.record(
        session, body, "create_escalation" if body.kind == "ESCALATION" else "create_work_order", g.id,
        reasoning=body.reasoning or f"{body.kind} {wo_id} -> {dept.mock_webhook_id} ({status})",
    )
    session.commit()
    session.refresh(wo)
    return wo


@router.get("/work-orders", response_model=list[WorkOrderOut])
def list_work_orders(grievance_id: str | None = None, session: Session = Depends(get_session)):
    q = select(WorkOrder).order_by(WorkOrder.created_at.desc())
    if grievance_id:
        q = q.where(WorkOrder.grievance_id == grievance_id)
    return session.exec(q).all()


@router.get("/audit-logs", response_model=list[AuditLogOut], summary="View AI_SYSTEM and human actions")
def list_audit_logs(
    grievance_id: str | None = None,
    actor: str | None = None,
    action: str | None = None,
    outcome: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    q = select(AuditLog)
    if grievance_id:
        q = q.where(AuditLog.target_id == grievance_id)
    if actor:
        q = q.where(AuditLog.actor == actor)
    if action:
        q = q.where(AuditLog.action.startswith(action))
    if outcome:
        q = q.where(AuditLog.outcome == outcome)
    return session.exec(q.order_by(AuditLog.id.desc()).offset(offset).limit(limit)).all()


@router.get("/health", tags=["meta"])
def health(session: Session = Depends(get_session)):
    count = lambda model, *w: session.exec(select(func.count()).select_from(model).where(*w)).one()  # noqa: E731
    s = get_settings()
    return {
        "status": "ok",
        "counts": {
            "categories": count(Category),
            "departments": count(Department),
            "history_cases": count(HistoryCase),
            "history_embedded": count(HistoryCase, HistoryCase.embedding.is_not(None)),
            "grievances": count(Grievance),
            "audit_logs": count(AuditLog),
        },
        "embeddings": {"enabled": embeddings.available(), "model": s.embedding_model},
        "langfuse_tracing": observability.enabled(),
        "webhooks": "n8n" if s.n8n_base_url else "log-only (local)",
        "confidence_threshold": s.confidence_threshold,
    }
