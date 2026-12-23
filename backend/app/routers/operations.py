"""Official routes: POST /api/work-orders and GET /api/audit-logs.

Added: GET /api/work-orders, POST /api/work-orders/{id}/complete (department callback),
POST /api/work-orders/{id}/retry (re-send a failed webhook), POST/GET /api/notifications, GET /api/health.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlmodel import Session, select

from app import auth, llm
from app.auth import officer_or_department, require_officer, signed_in
from app.agents import resolution
from app.config import get_settings
from app.db import get_session
from app.models import AuditLog, Category, Department, Grievance, HistoryCase, Notification, WorkOrder
from app.routers.grievances import get_grievance_or_404
from app.schemas import (
    ActorFields, AuditLogOut, NotificationIn, NotificationOut, WorkOrderComplete, WorkOrderCreate, WorkOrderOut,
)
from app.services import embeddings, notifications, observability, work_orders

router = APIRouter(prefix="/api", tags=["operations"])


@router.post("/work-orders", response_model=WorkOrderOut, status_code=201, summary="Create a mock department work order", dependencies=[Depends(require_officer)])
def create_work_order(body: WorkOrderCreate, session: Session = Depends(get_session)):
    g = get_grievance_or_404(session, body.grievance_id)
    wo = work_orders.create(session, g, body, department_id=body.department_id, kind=body.kind,
                            instructions=body.instructions)
    session.commit()
    session.refresh(wo)
    return wo


@router.post("/work-orders/{id}/complete", summary="Department reports the work done (officer, or n8n with X-Department-Key)")
def complete_work_order(id: str, body: WorkOrderComplete, caller: str = Depends(officer_or_department),
                        session: Session = Depends(get_session)):
    wo = session.get(WorkOrder, id)
    if not wo:
        raise HTTPException(404, f"Work order {id} not found")
    if caller == "department" and not body.actor_ref:
        body = body.model_copy(update={"actor_ref": wo.department_id})
    outcome = resolution.department_completed(session, wo, body)
    return {"work_order_id": wo.id, "grievance_id": wo.grievance_id, "outcome": outcome}


@router.post("/work-orders/{id}/retry", response_model=WorkOrderOut, summary="Send a failed webhook again",
             responses={409: {"description": "Only a failed send can be retried"}}, dependencies=[Depends(require_officer)])
def retry_work_order(id: str, session: Session = Depends(get_session)):
    wo = session.get(WorkOrder, id)
    if not wo:
        raise HTTPException(404, f"Work order {id} not found")
    who = ActorFields(actor="HUMAN_OFFICER", agent_name="dispatch_retry",
                      reasoning=f"Officer {signed_in.get()} retried {wo.id} -> {wo.webhook_id}.")
    work_orders.retry(session, wo, who)
    session.commit()
    session.refresh(wo)
    return wo


@router.get("/work-orders", response_model=list[WorkOrderOut], dependencies=[Depends(require_officer)])
def list_work_orders(grievance_id: str | None = None, session: Session = Depends(get_session)):
    q = select(WorkOrder).order_by(WorkOrder.created_at.desc())
    if grievance_id:
        q = q.where(WorkOrder.grievance_id == grievance_id)
    return session.exec(q).all()


@router.get("/audit-logs", response_model=list[AuditLogOut], summary="View AI_SYSTEM and human actions", dependencies=[Depends(require_officer)])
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


@router.post("/notifications", response_model=NotificationOut, status_code=201, summary="Notify a citizen (stored in-app)", dependencies=[Depends(require_officer)])
def create_notification(body: NotificationIn, session: Session = Depends(get_session)):
    g = get_grievance_or_404(session, body.grievance_id)
    n = notifications.send(session, g, body.message, body, language=body.language)
    session.commit()
    session.refresh(n)
    return n


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(grievance_id: str, session: Session = Depends(get_session)):
    return session.exec(
        select(Notification).where(Notification.grievance_id == grievance_id).order_by(Notification.id)
    ).all()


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
        "webhooks": s.webhook_base_url or "log-only (local)",
        "department_callback_key": bool(s.department_callback_key),
        "failed_webhooks": count(WorkOrder, WorkOrder.status == "DISPATCH_FAILED"),
        "email": f"smtp://{s.smtp_host}:{s.smtp_port}" if s.smtp_host else "in-app only",
        "sla_scan_minutes": s.sla_scan_minutes,
        "llm_providers": [f"{p.name}:{p.model}" for p in llm.configured_providers()],
        "confidence_threshold": s.confidence_threshold,
        "officer_sign_in": "demo account (set OFFICER_ACCOUNTS)" if auth.using_demo_accounts() else "configured",
        "chat_rate_per_minute": s.chat_rate_per_minute,
    }
