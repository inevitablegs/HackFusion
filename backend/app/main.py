"""FastAPI entry point: the mock backend ("CMS") the agents use as tools.

Run:  uvicorn app.main:app --reload --port 8010      (from the backend/ folder)
Docs: http://127.0.0.1:8010/docs
"""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import engine, init_db
from app.routers import auth, chat, grievances, operations, reference, supervision
from app.services import observability

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


log = logging.getLogger("app")


def _scan_once() -> None:
    from sqlmodel import Session

    from app.agents import sla

    with Session(engine) as session:
        sla.scan(session)


async def _sla_loop(minutes: float) -> None:
    """⑦ Proactive: re-check open grievances on a timer, so alerts come before deadlines."""
    while True:
        try:
            await asyncio.to_thread(_scan_once)
        except Exception:  # keep the loop alive; the next run retries
            log.exception("SLA scan failed")
        await asyncio.sleep(minutes * 60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    minutes = get_settings().sla_scan_minutes
    task = asyncio.create_task(_sla_loop(minutes)) if minutes > 0 else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    observability.flush()


app = FastAPI(
    title="HackFusion 4.0 · Grievance Redressal Mock API",
    version="0.3.0",
    description=(
        "Mock backend for the agentic grievance system. Serves the Category Master, Department "
        "Directory and Grievance History, and stores live grievances. Every write is audit-logged; "
        "AI_SYSTEM writes must include model, confidence and reasoning.\n\n"
        "**Safety guard:** AI_SYSTEM cannot resolve or close a sensitive, identity-hiding or "
        "non-auto-resolvable case (HTTP 403).\n\n"
        "`X-Role: officer` header shows unmasked citizen details and agent evidence "
        "(placeholder until auth is added).\n\n"
        "**Agents (Phase 2):** `POST /api/chat` talks to the Intake agent; `POST /api/chat/{id}/confirm` "
        "files the grievance and runs Case Memory, Policy Gate, Duplicate, Priority and the Action agent.\n\n"
        "**Phase 3:** the SLA / predictive agent runs every `SLA_SCAN_MINUTES` (or `POST /api/sla/scan`) and "
        "raises alerts and pre-emptive escalations; `/api/insights` and `/api/incidents` serve supervisors."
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
app.include_router(supervision.router)
app.include_router(auth.router)
