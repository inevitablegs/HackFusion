"""Supervisor routes: proactive SLA alerts, bottleneck insights and incident groups.
Also the built-in mock department webhook receiver.

POST  /api/sla/scan                       run the predictive agent now (?hours_ahead= for a demo)
GET   /api/alerts                         SLA / recurrence alerts
PATCH /api/alerts/{id}/ack                officer acknowledges an alert
GET   /api/insights                       department bottlenecks + chronic locations
GET   /api/incidents                      confirmed incident groups + suggested duplicates
POST  /api/incidents/{group_id}/resolve   officer resolves every open grievance of an incident
POST  /api/mock-departments/webhook/{id}  receiver standing in for a department system / n8n
GET   /api/mock-departments/deliveries    what the receiver got
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from app import audit
from app.agents import sla
from app.db import get_session, utcnow
from app.models import Category, Department, Grievance, SlaAlert, WebhookDelivery
from app.schemas import AlertOut, AssignIn, OfficerAction, StatusIn, WebhookDeliveryOut

router = APIRouter(prefix="/api", tags=["supervision"])


@router.post("/sla/scan", summary="Run the SLA / predictive agent now")
def run_scan(
    hours_ahead: float = Query(0, ge=0, le=24 * 30, description="Demo only: evaluate as if this many hours had passed"),
    session: Session = Depends(get_session),
):
    return sla.scan(session, hours_ahead=hours_ahead)


@router.get("/alerts", response_model=list[AlertOut], summary="Proactive SLA and recurrence alerts")
def list_alerts(
    status: str | None = Query("OPEN", description="OPEN | ACKNOWLEDGED | empty for all"),
    kind: str | None = None,
    department_id: str | None = None,
    grievance_id: str | None = None,
    session: Session = Depends(get_session),
):
    q = select(SlaAlert)
    if status:
        q = q.where(SlaAlert.status == status)
    if kind:
        q = q.where(SlaAlert.kind == kind)
    if department_id:
        q = q.where(SlaAlert.department_id == department_id)
    if grievance_id:
        q = q.where(SlaAlert.grievance_id == grievance_id)
    return session.exec(q.order_by(SlaAlert.created_at.desc()).limit(500)).all()


@router.patch("/alerts/{id}/ack", response_model=AlertOut, summary="Officer acknowledges an alert")
def ack_alert(id: int, body: OfficerAction, session: Session = Depends(get_session)):
    a = session.get(SlaAlert, id)
    if not a:
        raise HTTPException(404, f"Alert {id} not found")
    if a.status != "OPEN":
        raise HTTPException(409, f"Alert {id} is already {a.status}")
    a.status, a.acknowledged_at, a.acknowledged_by = "ACKNOWLEDGED", utcnow(), body.actor_ref or body.actor
    session.add(a)
    audit.record(session, body, f"ack_alert:{a.kind}", a.grievance_id, reasoning=body.note or f"Acknowledged alert {id}")
    session.commit()
    session.refresh(a)
    return a


@router.get("/insights", summary="Bottlenecks by department and chronic problem locations")
def insights(session: Session = Depends(get_session)):
    return sla.bottlenecks(session)


# ---------------------------------------------------------------- incidents (④ duplicate groups)


def _member(g: Grievance, cat: Category) -> dict:
    return {"id": g.id, "status": g.status, "category_id": g.category_id, "subcategory": cat.subcategory,
            "taluka": g.taluka, "locality": g.locality, "priority": g.priority, "submitted_at": g.submitted_at,
            "sensitive": g.sensitive}


@router.get("/incidents", summary="Incident groups (officer-confirmed) and suggested duplicates")
def list_incidents(session: Session = Depends(get_session)):
    cats = {c.category_id: c for c in session.exec(select(Category)).all()}
    grouped: dict[str, list[dict]] = {}
    for g in session.exec(select(Grievance).where(Grievance.incident_group_id.is_not(None))
                          .order_by(Grievance.submitted_at)).all():
        grouped.setdefault(g.incident_group_id, []).append(_member(g, cats[g.category_id]))
    suggestions = []
    for g in session.exec(select(Grievance).where(Grievance.status != "Closed")).all():
        cand = (g.ai_details or {}).get("duplicate_candidate")
        if not cand:
            continue
        other = session.get(Grievance, cand["grievance_id"])
        if other and not (g.incident_group_id and g.incident_group_id == other.incident_group_id):
            suggestions.append({"grievance_id": g.id, "candidate_id": other.id, "similarity": cand.get("similarity"),
                                "method": cand.get("method"), "subcategory": cats[g.category_id].subcategory,
                                "taluka": g.taluka})
    groups = [{"incident_group_id": k, "size": len(v), "open": sum(m["status"] != "Closed" for m in v), "members": v}
              for k, v in grouped.items()]
    groups.sort(key=lambda x: (-x["open"], -x["size"]))
    return {"groups": groups, "suggestions": suggestions}


@router.post("/incidents/{group_id}/resolve", summary="Resolve every open grievance of an incident (officer)")
def resolve_incident(group_id: str, body: OfficerAction, session: Session = Depends(get_session)):
    """Each grievance keeps its own ID: each gets its own status change, audit row and citizen message."""
    from app.routers.grievances import assign_grievance, change_status

    members = session.exec(select(Grievance).where(Grievance.incident_group_id == group_id)).all()
    if not members:
        raise HTTPException(404, f"Incident {group_id} not found")
    note = body.note or f"Resolved as part of incident {group_id}."
    who = body.model_dump(exclude={"note"})
    results = []
    for g in members:
        if g.status in ("Submitted", "Reopened"):
            assign_grievance(g.id, AssignIn(**who, department_id=g.department_id), x_role="officer", session=session)
            session.refresh(g)
        if g.status == "In Progress":
            change_status(g.id, StatusIn(**who, status="Resolved", note=note), x_role="officer", session=session)
            results.append({"id": g.id, "result": "Resolved"})
        else:
            results.append({"id": g.id, "result": f"unchanged ({g.status})"})
    return {"incident_group_id": group_id, "members": results}


# ---------------------------------------------------------------- mock department receiver


@router.post("/mock-departments/webhook/{webhook_id}", tags=["mock departments"],
             summary="Built-in receiver for work-order webhooks (stands in for n8n / a department)")
def receive_webhook(webhook_id: str, payload: dict, session: Session = Depends(get_session)):
    if not session.exec(select(Department.department_id).where(Department.mock_webhook_id == webhook_id)).first():
        raise HTTPException(404, f"Unknown webhook {webhook_id}")
    d = WebhookDelivery(webhook_id=webhook_id, work_order_id=payload.get("work_order_id"), payload=payload)
    session.add(d)
    session.commit()
    session.refresh(d)
    return {"received": True, "delivery_id": d.id, "department_ticket": f"{webhook_id}-T{d.id:05d}"}


@router.get("/mock-departments/deliveries", response_model=list[WebhookDeliveryOut], tags=["mock departments"])
def list_deliveries(webhook_id: str | None = None, work_order_id: str | None = None,
                    session: Session = Depends(get_session)):
    q = select(WebhookDelivery)
    if webhook_id:
        q = q.where(WebhookDelivery.webhook_id == webhook_id)
    if work_order_id:
        q = q.where(WebhookDelivery.work_order_id == work_order_id)
    return session.exec(q.order_by(WebhookDelivery.id.desc()).limit(200)).all()
