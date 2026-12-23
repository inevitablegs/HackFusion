"""Supervisor routes: proactive SLA alerts, bottleneck insights and incident groups.
Also the built-in mock department webhook receiver.

POST  /api/sla/scan                       run the predictive agent now (?hours_ahead= for a demo)
GET   /api/alerts                         SLA / recurrence alerts
PATCH /api/alerts/{id}/ack                officer acknowledges an alert
GET   /api/insights                       department bottlenecks + chronic locations
GET   /api/hotspots                       grievance counts per taluka (map; no precise locations)
GET   /api/incidents                      confirmed incident groups + suggested duplicates
POST  /api/incidents/{group_id}/resolve   officer resolves every open grievance of an incident
POST  /api/mock-departments/webhook/{id}  receiver standing in for a department system / n8n
GET   /api/mock-departments/deliveries    what the receiver got
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from app import audit
from app.auth import require_officer, signed_in
from app.agents import sla
from app.db import get_session, utcnow
from app.models import Category, Department, Grievance, HistoryCase, SlaAlert, WebhookDelivery
from app.schemas import AlertOut, AssignIn, OfficerAction, StatusIn, WebhookDeliveryOut

router = APIRouter(prefix="/api", tags=["supervision"])


@router.post("/sla/scan", summary="Run the SLA / predictive agent now", dependencies=[Depends(require_officer)])
def run_scan(
    hours_ahead: float = Query(0, ge=0, le=24 * 30, description="Demo only: evaluate as if this many hours had passed"),
    session: Session = Depends(get_session),
):
    return sla.scan(session, hours_ahead=hours_ahead)


@router.get("/alerts", response_model=list[AlertOut], summary="Proactive SLA and recurrence alerts", dependencies=[Depends(require_officer)])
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


@router.patch("/alerts/{id}/ack", response_model=AlertOut, summary="Officer acknowledges an alert", dependencies=[Depends(require_officer)])
def ack_alert(id: int, body: OfficerAction, session: Session = Depends(get_session)):
    a = session.get(SlaAlert, id)
    if not a:
        raise HTTPException(404, f"Alert {id} not found")
    if a.status != "OPEN":
        raise HTTPException(409, f"Alert {id} is already {a.status}")
    a.status, a.acknowledged_at = "ACKNOWLEDGED", utcnow()
    a.acknowledged_by = f"officer:{signed_in.get()}" if signed_in.get() else (body.actor_ref or body.actor)
    session.add(a)
    audit.record(session, body, f"ack_alert:{a.kind}", a.grievance_id, reasoning=body.note or f"Acknowledged alert {id}")
    session.commit()
    session.refresh(a)
    return a


@router.get("/insights", summary="Bottlenecks by department and chronic problem locations", dependencies=[Depends(require_officer)])
def insights(session: Session = Depends(get_session)):
    return sla.bottlenecks(session)


@router.get("/hotspots", summary="Grievance counts per taluka for the hotspot map (no precise locations)",
            dependencies=[Depends(require_officer)])
def hotspots(
    source: Literal["live", "history"] = "live",
    category_id: str | None = None,
    include_sensitive: bool = Query(False, description="Sensitive categories are left out by default: small "
                                                       "counts in a small taluka can point to a person"),
    session: Session = Depends(get_session),
):
    from collections import Counter, defaultdict

    from app.services.geo import TALUKA_POSITIONS

    cats = {c.category_id: c for c in session.exec(select(Category)).all()}
    hidden = {k for k, c in cats.items() if c.sensitive or c.identity_hiding} if not include_sensitive else set()
    if source == "live":
        rows = [(g.taluka, g.category_id, g.status not in ("Resolved", "Closed"))
                for g in session.exec(select(Grievance)).all()]
    else:
        rows = [(h.broad_location_taluka, h.category_id, h.status not in ("Resolved", "Closed"))
                for h in session.exec(select(HistoryCase)).all()]
    per: dict[str, Counter] = defaultdict(Counter)
    open_: Counter = Counter()
    for taluka, cat, is_open in rows:
        if not taluka or cat in hidden or (category_id and cat != category_id):
            continue
        per[taluka][cat] += 1
        open_[taluka] += is_open
    talukas = []
    for name, (lat, lon) in TALUKA_POSITIONS.items():
        c = per.get(name, Counter())
        talukas.append({
            "taluka": name, "lat": lat, "lon": lon, "count": sum(c.values()), "open": open_[name],
            "top": [{"category_id": k, "subcategory": cats[k].subcategory, "n": n} for k, n in c.most_common(3)],
        })
    return {
        "source": source, "category_id": category_id, "total": sum(t["count"] for t in talukas),
        "sensitive_excluded": bool(hidden), "talukas": talukas,
        "note": "Taluka level only, approximate positions. Synthetic demo data.",
    }


# ---------------------------------------------------------------- incidents (④ duplicate groups)


def _member(g: Grievance, cat: Category) -> dict:
    return {"id": g.id, "status": g.status, "category_id": g.category_id, "subcategory": cat.subcategory,
            "taluka": g.taluka, "locality": g.locality, "priority": g.priority, "submitted_at": g.submitted_at,
            "sensitive": g.sensitive}


@router.get("/incidents", summary="Incident groups (officer-confirmed) and suggested duplicates", dependencies=[Depends(require_officer)])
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


@router.post("/incidents/{group_id}/resolve", summary="Resolve every open grievance of an incident (officer)", dependencies=[Depends(require_officer)])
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
    action = {"WORK_ORDER": "queued for the field team", "ESCALATION": "sent to the department supervisor",
              "RESOLUTION_NOTICE": "department ticket closed"}.get(payload.get("kind"), "logged")
    return {"received": True, "delivery_id": d.id, "department_ticket": f"{webhook_id}-T{d.id:05d}", "action": action}


@router.get("/mock-departments/deliveries", response_model=list[WebhookDeliveryOut], tags=["mock departments"], dependencies=[Depends(require_officer)])
def list_deliveries(webhook_id: str | None = None, work_order_id: str | None = None,
                    session: Session = Depends(get_session)):
    q = select(WebhookDelivery)
    if webhook_id:
        q = q.where(WebhookDelivery.webhook_id == webhook_id)
    if work_order_id:
        q = q.where(WebhookDelivery.work_order_id == work_order_id)
    return session.exec(q.order_by(WebhookDelivery.id.desc()).limit(200)).all()
