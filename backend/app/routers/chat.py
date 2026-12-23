"""Citizen chat with the Intake agent, then confirmation into a grievance.

POST /api/chat                 one citizen message -> agent reply + current draft
GET  /api/chat/{id}            the conversation so far
POST /api/chat/{id}/confirm    citizen confirms the draft card -> full agent pipeline
"""

from fastapi import APIRouter, Depends
from sqlmodel import Session

from app import orchestrator
from app.auth import chat_rate_limit
from app.db import get_session
from app.llm import LLM, get_llm
from app.schemas import ChatIn, ChatOut, ConfirmIn, ConfirmOut

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("", response_model=ChatOut, summary="Send a citizen message to the Intake agent",
             responses={503: {"description": "No LLM configured and similar-case search unavailable"},
                        429: {"description": "Too many messages from this address"}},
             dependencies=[Depends(chat_rate_limit)])
def chat(body: ChatIn, session: Session = Depends(get_session), llm: LLM | None = Depends(get_llm)):
    return orchestrator.chat_turn(session, llm, body.session_id, body.message)


@router.get("/{id}", response_model=ChatOut, summary="Get a conversation")
def get_chat(id: str, session: Session = Depends(get_session)):
    return orchestrator.chat_out(session, orchestrator.get_chat_or_404(session, id))


@router.post("/{id}/confirm", response_model=ConfirmOut, status_code=201,
             summary="Confirm the draft: file the grievance and run the agents",
             dependencies=[Depends(chat_rate_limit)])
def confirm(id: str, body: ConfirmIn, session: Session = Depends(get_session), llm: LLM | None = Depends(get_llm)):
    return orchestrator.confirm(session, llm, id, body)
