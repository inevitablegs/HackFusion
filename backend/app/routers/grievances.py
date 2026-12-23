"""Grievance routes.

Official (guide PDF):  GET /api/grievances/history · POST /api/grievances
                       PATCH /api/grievances/{id}/assign · PATCH /api/grievances/{id}/status
Added:                 GET /api/grievances · GET /api/grievances/{id}
                       POST /api/grievances/{id}/link-incident
"""

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlmodel import Session, select

from app import audit, lifecycle, policy
from app.auth import Role, current_role, require_officer
from app.config import get_settings
from app.db import get_session, next_id, utcnow
from app.models import AuditLog, Category, Citizen, Department, Grievance, GrievanceEvent, HistoryCase
from app.schemas import (
    ActorFields, AssignIn, CitizenOut, EventOut, GrievanceCreate, GrievanceList, GrievanceOut,
    HistoryCaseOut, HistorySearchOut, LinkIncidentIn, SlaOut, StatusIn, TraceOut, TraceStep,
)
from app.services import embeddings, history, notifications, work_orders

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["grievances"])



# ---------------------------------------------------------------- helpers


def get_grievance_or_404(session: Session, id: str) -> Grievance:
    g = session.get(Grievance, id)
    if not g:
        raise HTTPException(404, f"Grievance {id} not found")
    return g


def _mask_phone(p: str | None) -> str | None:
    return None if not p else ("•" * max(len(p) - 4, 0)) + p[-4:]


def _mask_email(e: str | None) -> str | None:
    if not e or "@" not in e:
        return None
    user, domain = e.split("@", 1)
    return f"{user[:1]}•••@{domain}"


def _initials(n: str | None) -> str | None:
    return None if not n else " ".join(part[:1] + "." for part in n.split())


def citizen_view(c: Citizen | None, g: Grievance, role: Role) -> CitizenOut | None:
    """Identity-hiding cases: hidden from everyone except officers. Others: partly masked in public views."""
    if c is None:
        return None
    if role == "officer":
        return CitizenOut(id=c.id, name=c.name, phone=c.phone, email=c.email, masked=False)
    if g.identity_hiding:
        return CitizenOut(id=None, name=None, phone=None, email=None, masked=True)
    return CitizenOut(id=c.id, name=_initials(c.name), phone=_mask_phone(c.phone), email=_mask_email(c.email), masked=True)


def to_out(session: Session, g: Grievance, role: Role, with_events: bool = False) -> GrievanceOut:
    cat = session.get(Category, g.category_id)
    dept = session.get(Department, g.department_id)
    citizen = session.get(Citizen, g.citizen_id) if g.citizen_id else None
    now = utcnow()
    open_case = g.status not in ("Resolved", "Closed")
    end = now if open_case else (g.resolved_at or g.closed_at or now)
    events = []
    if with_events:
        events = [EventOut.model_validate(e) for e in session.exec(
            select(GrievanceEvent).where(GrievanceEvent.grievance_id == g.id).order_by(GrievanceEvent.id)
        ).all()]
    return GrievanceOut(
        id=g.id, status=g.status, original_text=g.original_text, language=g.language,
        description_en=g.description_en, category_id=g.category_id, category=cat.category,
        subcategory=cat.subcategory, department_id=g.department_id, department_name=dept.department_name,
        assignee=g.assignee, taluka=g.taluka, locality=g.locality, priority=g.priority,
        priority_score=g.priority_score, urgency=g.urgency, sentiment=g.sentiment,
        ai_confidence=g.ai_confidence, policy_decision=g.policy_decision, policy_rule=g.policy_rule,
        sensitive=g.sensitive, identity_hiding=g.identity_hiding, incident_group_id=g.incident_group_id,
        submitted_at=g.submitted_at, resolved_at=g.resolved_at, closed_at=g.closed_at,
        resolution_actor=g.resolution_actor, resolution_text=g.resolution_text, reopen_count=g.reopen_count,
        sla=SlaOut(
            sla_days=cat.sla_days, due_at=g.due_at,
            hours_remaining=round((g.due_at - now).total_seconds() / 3600, 1),
            breached=end > g.due_at,
        ),
        citizen=citizen_view(citizen, g, role),
        ai_summary=g.ai_summary,
        breach_risk=g.breach_risk,
        ai_details=g.ai_details if role == "officer" else None,
        events=events,
    )


def _history_out(h: HistoryCase, similarity: float | None = None) -> HistoryCaseOut:
    days = (h.resolution_date - h.submission_date).days if h.resolution_date else None
    return HistoryCaseOut.model_validate(h).model_copy(update={
        "resolution_days": days,
        "sla_breached": (days > h.sla_days) if days is not None else None,
        "similarity": round(similarity, 4) if similarity is not None else None,
    })


ACTION_AGENT_NAMES = ("action", "action_fallback")  # these send their own work order (agents/action.py)


def _add_event(session: Session, g: Grievance, frm: str | None, to: str, actor: str, note: str | None = None) -> None:
    session.add(GrievanceEvent(grievance_id=g.id, from_status=frm, to_status=to, actor=actor, note=note))


# ---------------------------------------------------------------- history (RAG)


@router.get(
    "/grievances/history", response_model=HistorySearchOut,
    summary="Search or retrieve historical cases",
    description="With `q`: semantic top-k search (multilingual). Without `q`: filtered list.",
)
def search_history(
    q: str | None = Query(None, max_length=2000),
    k: int = Query(5, ge=1, le=50),
    category_id: str | None = None,
    taluka: str | None = None,
    status: str | None = None,
    sensitive: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    filters = []
    if category_id:
        filters.append(HistoryCase.category_id == category_id)
    if taluka:
        filters.append(HistoryCase.broad_location_taluka == taluka)
    if status:
        filters.append(HistoryCase.status == status)
    if sensitive is not None:
        filters.append(HistoryCase.sensitive == sensitive)

    if q:
        try:
            hits = history.semantic_search(session, q, k=k, filters=tuple(filters))
        except history.RetrievalUnavailable as e:
            raise HTTPException(503, str(e)) from e
        items = [_history_out(h, sim) for h, sim in hits]
        return HistorySearchOut(mode="semantic", total=len(items), items=items)

    total = session.exec(select(func.count()).select_from(HistoryCase).where(*filters)).one()
    rows = session.exec(
        select(HistoryCase).where(*filters).order_by(HistoryCase.grievance_id).offset(offset).limit(limit)
    ).all()
    return HistorySearchOut(mode="filter", total=total, items=[_history_out(h) for h in rows])


# ---------------------------------------------------------------- grievances


@router.get("/grievances", response_model=GrievanceList, summary="List grievances (officer queue)", dependencies=[Depends(require_officer)])
def list_grievances(
    status: str | None = None,
    department_id: str | None = None,
    policy_decision: str | None = None,
    sensitive: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    x_role: Role = Depends(current_role),
    session: Session = Depends(get_session),
):
    filters = []
    if status:
        filters.append(Grievance.status == status)
    if department_id:
        filters.append(Grievance.department_id == department_id)
    if policy_decision:
        filters.append(Grievance.policy_decision == policy_decision)
    if sensitive is not None:
        filters.append(Grievance.sensitive == sensitive)
    total = session.exec(select(func.count()).select_from(Grievance).where(*filters)).one()
    rows = session.exec(
        select(Grievance).where(*filters).order_by(Grievance.submitted_at.desc()).offset(offset).limit(limit)
    ).all()
    return GrievanceList(total=total, items=[to_out(session, g, x_role) for g in rows])


@router.post("/grievances", response_model=GrievanceOut, status_code=201, summary="Create a new grievance (officer or agent credential)",
             dependencies=[Depends(require_officer)])
def create_grievance(
    body: GrievanceCreate,
    x_role: Role = Depends(current_role),
    session: Session = Depends(get_session),
):
    cat = session.get(Category, body.category_id)
    if not cat:
        raise HTTPException(422, f"Unknown category_id {body.category_id}")
    settings = get_settings()
    gate = policy.evaluate(cat, body.confidence, settings.confidence_threshold, body.review_flags)

    citizen_id = None
    if body.citizen:
        c = Citizen(id=next_id(session, "citizen_seq", "CIT", with_year=False), **body.citizen.model_dump())
        session.add(c)
        citizen_id = c.id

    now = utcnow()
    g = Grievance(
        id=next_id(session, "grievance_seq", "GRV"),
        citizen_id=citizen_id,
        original_text=body.original_text,
        language=body.language,
        description_en=body.description_en,
        category_id=cat.category_id,
        department_id=cat.responsible_department_id,
        taluka=body.taluka,
        locality=body.locality,
        priority=cat.default_priority,
        urgency=body.urgency,
        sentiment=body.sentiment,
        ai_confidence=body.confidence,
        policy_decision=gate.decision,
        policy_rule=gate.rule,
        sensitive=cat.sensitive,
        identity_hiding=cat.identity_hiding,
        submitted_at=now,
        due_at=now + timedelta(days=cat.sla_days),
    )
    if embeddings.available():
        try:
            # "query" kind: grievances are compared with each other (duplicates) and used as search queries.
            g.embedding = embeddings.embed_one(body.description_en or body.original_text, "query")
        except embeddings.EmbeddingsUnavailable:
            log.warning("Embedding skipped for %s: model unavailable", g.id)

    session.add(g)
    _add_event(session, g, None, "Submitted", body.actor)
    audit.record(session, body, "create_grievance", g.id)
    gate_actor = ActorFields.model_construct(
        actor="AI_SYSTEM", model="rules:category_master", confidence=body.confidence,
        reasoning=" ".join(gate.reasons), agent_name="policy_gate", actor_ref=None, trace_id=body.trace_id,
    )
    audit.record(session, gate_actor, f"policy_gate:{gate.decision}", g.id, policy_rule=gate.rule)
    session.commit()
    session.refresh(g)
    return to_out(session, g, x_role, with_events=True)


@router.get("/grievances/{id}", response_model=GrievanceOut, summary="Track a grievance")
def get_grievance(id: str, x_role: Role = Depends(current_role), session: Session = Depends(get_session)):
    return to_out(session, get_grievance_or_404(session, id), x_role, with_events=True)


@router.patch("/grievances/{id}/assign", response_model=GrievanceOut, summary="Update department / assignee", dependencies=[Depends(require_officer)])
def assign_grievance(
    id: str, body: AssignIn, x_role: Role = Depends(current_role), session: Session = Depends(get_session),
):
    g = get_grievance_or_404(session, id)
    if g.status in ("Resolved", "Closed"):
        raise HTTPException(409, f"Cannot reassign a {g.status} grievance; reopen it first.")
    dept = session.get(Department, body.department_id)
    if not dept:
        raise HTTPException(422, f"Unknown department_id {body.department_id}")
    cat = session.get(Category, g.category_id)

    previous = g.department_id
    g.department_id = dept.department_id
    g.assignee = body.assignee or (
        cat.default_assignee if dept.department_id == cat.responsible_department_id
        else f"{dept.department_name} - Duty Officer (Demo)"
    )
    transfer = previous != dept.department_id
    started = g.status in ("Submitted", "Reopened")
    if started:
        _add_event(session, g, g.status, "In Progress", body.actor, f"Assigned to {dept.department_id}")
        g.status = "In Progress"
        if body.actor != "AI_SYSTEM":  # the Action agent sends its own acknowledgement
            notifications.status_changed(session, g, dept.department_name, None)
    audit.record(
        session, body, "transfer_department" if transfer else "assign_department", g.id,
        reasoning=body.reasoning or (f"Transferred {previous} -> {dept.department_id}" if transfer
                                     else f"Assigned to {g.assignee}"),
    )
    if (started or transfer) and body.agent_name not in ACTION_AGENT_NAMES:
        # Workflow: the department gets its work order. The Action agent sends its own.
        work_orders.on_routed(session, g, body)
    session.add(g)
    session.commit()
    session.refresh(g)
    return to_out(session, g, x_role, with_events=True)


@router.patch(
    "/grievances/{id}/status", response_model=GrievanceOut, summary="Update status with an audit record",
    responses={403: {"description": "Blocked by policy (e.g. AI closing a sensitive case)"},
               409: {"description": "Invalid status transition"}},
)
def change_status(
    id: str, body: StatusIn, x_role: Role = Depends(current_role), session: Session = Depends(get_session),
):
    if body.actor != "CITIZEN" and x_role != "officer":
        # Citizens may confirm or dispute without signing in; every other actor needs a credential.
        raise HTTPException(401, "Officer sign-in required for this actor.", headers={"WWW-Authenticate": "Bearer"})
    g = get_grievance_or_404(session, id)
    cat = session.get(Category, g.category_id)
    verdict = lifecycle.check_status_change(
        g, cat, body.status, body.actor, body.confidence, get_settings().confidence_threshold,
    )
    if not verdict.allowed:
        if verdict.http_status == 403:
            audit.record(
                session, body, f"status_change:{g.status}->{body.status}", g.id,
                policy_rule=verdict.rule, outcome="BLOCKED",
                reasoning=f"BLOCKED: {verdict.reason}" + (f" Requested because: {body.reasoning}" if body.reasoning else ""),
            )
            session.commit()
        raise HTTPException(verdict.http_status, detail={"error": verdict.reason, "policy_rule": verdict.rule})

    frm, now = g.status, utcnow()
    g.status = body.status
    if body.status == "Resolved":
        g.resolved_at, g.resolution_actor, g.resolution_text = now, body.actor, body.note
    elif body.status == "Closed":
        g.closed_at = now
    elif body.status == "Reopened":
        g.reopen_count += 1
        g.resolved_at = g.closed_at = g.resolution_actor = None
    _add_event(session, g, frm, body.status, body.actor, body.note)
    audit.record(session, body, f"status_change:{frm}->{body.status}", g.id)
    notifications.status_changed(session, g, session.get(Department, g.department_id).department_name, body.note)
    if body.status in ("Resolved", "Closed") and body.agent_name != "department_callback":
        # Workflow: tell the department, unless its own completion report caused this.
        work_orders.on_finished(session, g, body, body.note)
    session.add(g)
    session.commit()
    if body.status == "Reopened" and body.actor == "CITIZEN":
        from app.agents import resolution  # ⑧ dispute: priority up + escalation work order
        resolution.citizen_disputed(session, g)
    session.refresh(g)
    return to_out(session, g, x_role, with_events=True)


@router.get("/grievances/{id}/trace", response_model=TraceOut, summary="Agent hand-offs for one grievance", dependencies=[Depends(require_officer)])
def grievance_trace(id: str, session: Session = Depends(get_session)):
    """Local chain of decisions: intake turns, policy gate, retrieval, priority, actions, alerts.

    Built from the audit log, so it works without Langfuse. `trace_url` links the Langfuse trace when tracing is on.
    """
    g = get_grievance_or_404(session, id)
    targets = [g.id] + ([g.ai_details["chat_session_id"]] if (g.ai_details or {}).get("chat_session_id") else [])
    rows = session.exec(select(AuditLog).where(AuditLog.target_id.in_(targets)).order_by(AuditLog.id)).all()
    steps = [TraceStep(at=r.timestamp, actor=r.actor, agent=r.agent_name, action=r.action, target=r.target_id,
                       model=r.model, confidence=r.confidence, policy_rule=r.policy_rule, outcome=r.outcome,
                       summary=r.reasoning) for r in rows]
    return TraceOut(grievance_id=g.id, trace_url=(g.ai_details or {}).get("trace_url"), steps=steps)


@router.post("/grievances/{id}/link-incident", response_model=GrievanceOut,
             summary="Confirm that two grievances are the same incident (officer)", dependencies=[Depends(require_officer)])
def link_incident(id: str, body: LinkIncidentIn, x_role: Role = Depends(current_role), session: Session = Depends(get_session)):
    if body.actor != "HUMAN_OFFICER":
        raise HTTPException(403, "Only an officer can confirm an incident link; agents only suggest it.")
    g, other = get_grievance_or_404(session, id), get_grievance_or_404(session, body.other_id)
    if g.id == other.id:
        raise HTTPException(422, "A grievance cannot be linked to itself.")
    group = other.incident_group_id or g.incident_group_id or f"INC-{other.id.removeprefix('GRV-')}"
    # Merge whole groups, so linking never leaves earlier members behind.
    old_groups = {x.incident_group_id for x in (g, other) if x.incident_group_id and x.incident_group_id != group}
    members = {g.id: g, other.id: other}
    if old_groups:
        for x in session.exec(select(Grievance).where(Grievance.incident_group_id.in_(old_groups))).all():
            members[x.id] = x
    newly_linked = [x for x in members.values() if x.incident_group_id != group]
    for x in members.values():
        x.incident_group_id = group
        session.add(x)
    size = len(members) + len(session.exec(select(Grievance.id).where(
        Grievance.incident_group_id == group, Grievance.id.not_in(list(members)))).all())
    for x in newly_linked:  # no silent merge: each citizen hears about it and keeps their own ID
        lang = notifications.language_for(session, x)
        notifications.send(session, x, notifications.render("linked", lang, id=x.id, group=group, n=size - 1),
                           language=lang, action="notify_citizen:linked")
    audit.record(session, body, "link_incident", g.id, reasoning=body.reasoning or f"{g.id} + {other.id} -> {group}")
    session.commit()
    session.refresh(g)
    return to_out(session, g, x_role, with_events=True)
