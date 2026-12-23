"""FastAPI entry point: the mock backend ("CMS") the agents use as tools.

Run:  uvicorn app.main:app --reload --port 8010      (from the backend/ folder)
Docs: http://127.0.0.1:8010/docs
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db import init_db
from app.routers import chat, grievances, operations, reference
from app.services import observability

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield
    observability.flush()


app = FastAPI(
    title="HackFusion 4.0 · Grievance Redressal Mock API",
    version="0.2.0",
    description=(
        "Mock backend for the agentic grievance system. Serves the Category Master, Department "
        "Directory and Grievance History, and stores live grievances. Every write is audit-logged; "
        "AI_SYSTEM writes must include model, confidence and reasoning.\n\n"
        "**Safety guard:** AI_SYSTEM cannot resolve or close a sensitive, identity-hiding or "
        "non-auto-resolvable case (HTTP 403).\n\n"
        "`X-Role: officer` header shows unmasked citizen details and agent evidence "
        "(placeholder until auth is added).\n\n"
        "**Agents (Phase 2):** `POST /api/chat` talks to the Intake agent; `POST /api/chat/{id}/confirm` "
        "files the grievance and runs Case Memory, Policy Gate, Duplicate, Priority and the Action agent."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(reference.router)
app.include_router(grievances.router)
app.include_router(operations.router)
app.include_router(chat.router)
