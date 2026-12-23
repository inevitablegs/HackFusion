"""Agent orchestrator: a code-controlled pipeline, so the order and the guards never depend on an LLM.

Chat turn:   ① Intake (LLM, multi-turn) -> draft + follow-up question
Confirm:     safety scan -> ③ Case Memory + confidence blend -> ② Policy Gate (inside
             POST /api/grievances) -> ④ Duplicate -> ⑤ Priority
             -> AUTO_ALLOWED: ⑥ Action agent (tool calls)
             -> HUMAN_REVIEW: acknowledge only; an officer takes it from the queue
"""

from __future__ import annotations

import json
import uuid

from fastapi import HTTPException
from sqlmodel import Session

from app import audit, policy
from app.config import get_settings
from app.agents import action, duplicate, intake, rag, safety, triage
from app.db import utcnow
from app.llm import LLM
from app.models import Category, ChatSession, Department, Grievance
from app.schemas import (
    ActorFields, AgentAction, ChatMessageOut, ChatOut, CitizenIn, ConfirmIn, ConfirmOut, DraftOut, GrievanceCreate,
)
from app.services import notifications, observability


# ---------------------------------------------------------------- chat


def _draft_out(session: Session, draft: dict | None) -> DraftOut | None:
    if not draft:
        return None
    out = DraftOut(**{k: draft.get(k) for k in DraftOut.model_fields if k in draft})
    cat = session.get(Category, draft["category_id"]) if draft.get("category_id") else None
    if cat:
        dept = session.get(Department, cat.responsible_department_id)
        out = out.model_copy(update={
            "category": cat.category, "subcategory": cat.subcategory, "department_id": dept.department_id,
            "department_name": dept.department_name, "sla_days": cat.sla_days, "sensitive": cat.sensitive,
        })
    return out


def chat_out(session: Session, chat: ChatSession, reply: str | None = None) -> ChatOut:
    draft = chat.draft or {}
    last = next((m["content"] for m in reversed(chat.messages) if m["role"] == "assistant"), "")
    return ChatOut(
        session_id=chat.id, state=chat.state, language=chat.language, reply=reply if reply is not None else last,
        missing_fields=draft.get("missing", []) if chat.state == "collecting" else [],
        draft=_draft_out(session, draft), grievance_id=chat.grievance_id,
        messages=[ChatMessageOut(role=m["role"], content=m["content"], at=m["at"]) for m in chat.messages],
    )


def get_chat_or_404(session: Session, chat_id: str) -> ChatSession:
    chat = session.get(ChatSession, chat_id)
    if not chat:
        raise HTTPException(404, f"Chat session {chat_id} not found")
    return chat


def chat_turn(session: Session, llm: LLM | None, chat_id: str | None, message: str) -> ChatOut:
    """One citizen message. Every turn of a conversation shares one Langfuse session."""
    if chat_id:
        chat = get_chat_or_404(session, chat_id)
        if chat.state == "submitted":
            raise HTTPException(409, f"This conversation was already submitted as {chat.grievance_id}.")
    else:
        chat = ChatSession(id=f"CHAT-{uuid.uuid4().hex[:12]}")
    with observability.trace_attributes(name="intake.turn", session_id=chat.id, tags=["intake"]):
        return _chat_turn(session, llm, chat, message)


@observability.observe(name="chat.turn", as_type="chain", record=lambda out: {
    "state": out.state, "reply": out.reply, "missing": out.missing_fields,
    "draft": out.draft.model_dump() if out.draft else None})
def _chat_turn(session: Session, llm: LLM | None, chat: ChatSession, message: str) -> ChatOut:
    observability.update(input={"citizen_message": message})

    now = utcnow().isoformat()
    messages = list(chat.messages) + [{"role": "citizen", "content": message, "at": now}]
    citizen_turns = sum(1 for m in messages if m["role"] == "citizen")

    if citizen_turns > intake.MAX_CITIZEN_TURNS:
        lang = chat.language or intake.detect_language(message)
        reply = intake.FOLLOW_UPS["too_long"][lang]
        chat.messages = messages + [{"role": "assistant", "content": reply, "at": now}]
        session.add(chat)
        session.commit()
        return chat_out(session, chat)

    try:
        result = intake.run(llm, session, messages)
    except intake.IntakeUnavailable as e:
        raise HTTPException(503, str(e)) from e

    raw = json.dumps({"language": result.language, "reply": result.reply,
                      "draft": {k: v for k, v in result.draft.items()}}, ensure_ascii=False)
    chat.messages = messages + [{"role": "assistant", "content": result.reply, "raw": raw, "at": now}]
    chat.draft = {**result.draft, "language": result.language, "source": result.source, "model": result.model,
                  "attempts": result.attempts, "missing": result.missing}
    chat.language = result.language
    chat.state = "collecting" if result.missing else "ready"
    chat.updated_at = utcnow()
    session.add(chat)
    audit.record(session, ActorFields(
        actor="AI_SYSTEM", model=result.model, confidence=result.draft.get("confidence") or 0.0,
        reasoning=result.draft.get("reasoning") or "Intake turn.", agent_name="intake",
    ), "intake_turn", chat.id, reasoning=f"{result.draft.get('reasoning') or 'Intake turn.'} "
                                         f"Missing: {', '.join(result.missing) or 'none'}. Attempts: {'; '.join(result.attempts)}")
    session.commit()
    return chat_out(session, chat)


# ---------------------------------------------------------------- confirm -> grievance


def _summary(cat: Category, g: Grievance, retrieval: rag.Retrieval | None, dup: dict | None) -> str:
    where = ", ".join(x for x in (g.locality, g.taluka) if x) or "location not given"
    parts = [f"{cat.category} / {cat.subcategory} in {where}."]
    if retrieval and retrieval.cases:
        agree = round((retrieval.agreement or 0) * len(retrieval.cases))
        parts.append(f"{agree} of {len(retrieval.cases)} similar past cases share this category.")
        p = retrieval.precedents
        if p.get("median_resolution_days") is not None:
            parts.append(f"Past cases in this category took a median of {p['median_resolution_days']} days "
                         f"(SLA {cat.sla_days}).")
        if p.get("sla_breach_rate") is not None:
            parts.append(f"{p['sla_breach_rate']:.0%} of them breached the SLA.")
    else:
        parts.append("Similar-case search was unavailable.")
    if dup:
        parts.append(f"Possible duplicate of {dup['grievance_id']} (officer to confirm).")
    parts.append(f"Priority {g.priority} ({g.priority_score}). Policy: {g.policy_decision}.")
    return " ".join(parts)


def _acknowledge_for_review(session: Session, g: Grievance) -> list[AgentAction]:
    lang = notifications.language_for(session, g)
    key = "ack_review_private" if g.identity_hiding else "ack_review"
    text = notifications.render(key, lang, id=g.id)
    notifications.send(session, g, text)
    session.commit()
    return [
        AgentAction(tool="request_human_review", by="policy", ok=True, detail=g.policy_rule or "HUMAN_REVIEW"),
        AgentAction(tool="notify_citizen", by="policy", ok=True, detail=f"Citizen notified: {text}"),
    ]


def confirm(session: Session, llm: LLM | None, chat_id: str, body: ConfirmIn) -> ConfirmOut:
    """Citizen confirmed the draft card: one trace for the whole pipeline, in the chat's session."""
    with observability.trace_attributes(name="grievance.pipeline", session_id=chat_id, tags=["pipeline"]):
        return _confirm(session, llm, chat_id, body)


@observability.observe(name="grievance.pipeline", as_type="chain", record=lambda out: {
    "grievance_id": out.grievance.id, "policy_decision": out.grievance.policy_decision,
    "policy_rule": out.grievance.policy_rule, "confidence": out.grievance.ai_confidence,
    "priority": out.grievance.priority, "actions": [a.model_dump() for a in out.actions]})
def _confirm(session: Session, llm: LLM | None, chat_id: str, body: ConfirmIn) -> ConfirmOut:
    from app.routers.grievances import create_grievance, to_out  # in-process: same gate and audit as the API

    chat = get_chat_or_404(session, chat_id)
    if chat.state == "submitted":
        raise HTTPException(409, f"Already submitted as {chat.grievance_id}.")
    draft = dict(chat.draft or {})
    if body.taluka is not None:
        name = intake.canonical_taluka(body.taluka)
        if not name:
            raise HTTPException(422, f"Unknown taluka '{body.taluka}'. Choose one of: {', '.join(intake.TALUKAS)}")
        draft["taluka"] = name
    if body.locality is not None:
        draft["locality"] = body.locality.strip() or None
    missing = intake.missing_fields(draft, draft.get("source", "llm"))
    if missing:
        raise HTTPException(409, f"The draft is not complete yet; missing: {', '.join(missing)}")

    original = "\n".join(m["content"] for m in chat.messages if m["role"] == "citizen")
    lang = draft.get("language") or "en"
    category_id = draft["category_id"]

    scan = safety.scan(original, draft.get("description_en"))
    retrieval = rag.retrieve(session, draft.get("description_en") or intake.problem_text(chat.messages), category_id)
    final_conf, how, blend_flags = rag.blend(float(draft.get("confidence") or 0.0), retrieval, draft.get("source", "llm"))

    citizen = body.citizen or CitizenIn()
    citizen = citizen.model_copy(update={"preferred_language": lang})
    created = create_grievance(GrievanceCreate(
        actor="AI_SYSTEM", model=draft.get("model") or "unknown", confidence=final_conf, agent_name="intake",
        reasoning=f"{draft.get('reasoning') or 'Classified by the Intake agent.'} Confidence: {how}",
        citizen=citizen if any((citizen.name, citizen.phone, citizen.email)) else None,
        original_text=original, language=lang, description_en=draft.get("description_en"),
        category_id=category_id, taluka=draft.get("taluka"), locality=draft.get("locality"),
        urgency=draft.get("urgency"), sentiment=draft.get("sentiment"),
        review_flags=scan["flags"] + blend_flags,
    ), x_role="officer", session=session)

    g = session.get(Grievance, created.id)
    cat = session.get(Category, g.category_id)
    dup = duplicate.find_candidate(session, g)
    g.priority_score, g.priority, factors = triage.score(session, g, cat)
    trace_url = observability.publish_current_trace()
    g.ai_details = {
        "chat_session_id": chat.id,
        "trace_url": trace_url,
        "intake": {"model": draft.get("model"), "source": draft.get("source"), "llm_confidence": draft.get("confidence"),
                   "reasoning": draft.get("reasoning"), "attempts": draft.get("attempts")},
        "confidence": {"final": final_conf, "method": how},
        "safety_scan": scan["matches"],
        "policy_flags": scan["flags"] + blend_flags,
        "retrieval": None if retrieval is None else {
            "agreement": retrieval.agreement, "cases": retrieval.cases, "precedents": retrieval.precedents},
        "duplicate_candidate": dup,
        "priority": factors,
    }
    g.ai_summary = _summary(cat, g, retrieval, dup)
    session.add(g)

    ai = lambda name, model, reasoning: ActorFields(  # noqa: E731
        actor="AI_SYSTEM", model=model, confidence=final_conf, reasoning=reasoning, agent_name=name)
    if retrieval is not None:
        audit.record(session, ai("case_memory", f"embeddings:{get_settings().embedding_model}",
                                 f"Top-{len(retrieval.cases)} similar cases: "
                                 + ", ".join(f"{c['grievance_id']}({c['category_id']},{c['similarity']})" for c in retrieval.cases)),
                     "retrieve_similar_cases", g.id)
    if dup:
        audit.record(session, ai("duplicate", "rules:duplicate_v1",
                                 f"Possible duplicate of {dup['grievance_id']} ({dup['method']}); officer to confirm."),
                     "suggest_incident_link", g.id)
    why = ", ".join(f"{k} {factors[k]}" for k in ("severity", "urgency", "affected", "vulnerability"))
    audit.record(session, ai("triage", "rules:triage_v1",
                             f"Priority {g.priority} (score {g.priority_score}; category default {cat.default_priority}): "
                             f"{why}; {factors['open_similar_nearby']} open similar cases nearby."),
                 "set_priority", g.id)
    chat.state, chat.grievance_id, chat.updated_at = "submitted", g.id, utcnow()
    session.add(chat)
    session.commit()
    session.refresh(g)

    if g.policy_decision == policy.AUTO_ALLOWED:
        extra = {"similar_cases_median_days": (retrieval.precedents.get("median_resolution_days") if retrieval else None),
                 "possible_duplicate_of": dup["grievance_id"] if dup else None}
        actions = action.run(llm, session, g, extra)
    else:
        actions = _acknowledge_for_review(session, g)

    session.refresh(g)
    notes = [a.detail.removeprefix("Citizen notified: ") for a in actions if a.tool == "notify_citizen" and a.ok]
    reply = notes[-1] if notes else notifications.render("ack_review", lang, id=g.id)
    return ConfirmOut(session_id=chat.id, reply=reply, grievance=to_out(session, g, "public", with_events=True),
                      actions=actions)
