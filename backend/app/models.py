"""Database tables.

Reference tables (departments, categories, history_cases) are loaded from the
provided CSVs and keep their column names, so they join exactly as the dataset
guide describes. Operational tables hold the live system's state.
"""

from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.config import get_settings
from app.db import utcnow

# Set by EMBEDDING_DIM (384 for multilingual-e5-small, 1024 for bge-m3). If it changes,
# init_db() rebuilds the embedding columns; re-run scripts.embed_history afterwards.
EMBEDDING_DIM = get_settings().embedding_dim


def _ts(nullable: bool = False, index: bool = False) -> Column:
    return Column(DateTime(timezone=True), nullable=nullable, index=index)


# ---------------------------------------------------------------- reference data


class Department(SQLModel, table=True):
    __tablename__ = "departments"

    department_id: str = Field(primary_key=True)
    department_name: str
    service_scope: str
    jurisdiction_type: str
    jurisdiction_mapping: str
    contact_email_demo: str
    contact_channel: str
    mock_webhook_id: str
    is_real_contact: bool = False
    notes: str = ""


class Category(SQLModel, table=True):
    """Grievance Category Master: the policy source of truth."""

    __tablename__ = "categories"

    category_id: str = Field(primary_key=True)
    category: str
    subcategory: str
    responsible_department_id: str = Field(foreign_key="departments.department_id")
    responsible_department: str
    default_assignee: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    default_priority: str
    auto_resolution_allowed: bool
    policy_note: str = ""


class HistoryCase(SQLModel, table=True):
    """Mock Grievance History: RAG corpus and SLA statistics."""

    __tablename__ = "history_cases"

    grievance_id: str = Field(primary_key=True)
    complaint_text: str
    category_id: str = Field(foreign_key="categories.category_id", index=True)
    category: str
    subcategory: str
    department_id: str = Field(foreign_key="departments.department_id", index=True)
    broad_location_taluka: str = Field(index=True)
    broad_location_locality: str
    submission_date: date
    resolution_date: date | None = None
    status: str
    resolution_text: str = ""
    citizen_feedback: str = ""
    priority: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    resolution_actor: str
    ai_auto_closed: bool
    data_origin: str = "SYNTHETIC_DEMO"
    embedding: list[float] | None = Field(default=None, sa_column=Column(Vector(EMBEDDING_DIM)))


# ---------------------------------------------------------------- operational data


class Citizen(SQLModel, table=True):
    """Personal details live here, separate from grievances, so they can be masked."""

    __tablename__ = "citizens"

    id: str = Field(primary_key=True)
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    preferred_language: str = "mr"
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class Grievance(SQLModel, table=True):
    __tablename__ = "grievances"

    id: str = Field(primary_key=True)
    citizen_id: str | None = Field(default=None, foreign_key="citizens.id")
    original_text: str
    language: str = "en"
    description_en: str | None = None
    category_id: str = Field(foreign_key="categories.category_id", index=True)
    department_id: str = Field(foreign_key="departments.department_id", index=True)
    assignee: str | None = None
    taluka: str | None = Field(default=None, index=True)
    locality: str | None = None
    status: str = Field(default="Submitted", sa_column=Column(String, nullable=False, index=True))
    priority: str
    priority_score: float | None = None
    urgency: str | None = None
    sentiment: str | None = None
    ai_confidence: float | None = None
    policy_decision: str | None = None
    policy_rule: str | None = None
    # Snapshot of the category flags at submission time. Guards also re-read the
    # live category, and the stricter of the two always wins.
    sensitive: bool = False
    identity_hiding: bool = False
    incident_group_id: str | None = Field(default=None, index=True)
    submitted_at: datetime = Field(default_factory=utcnow, sa_column=_ts(index=True))
    due_at: datetime = Field(sa_column=_ts())
    resolved_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    closed_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    resolution_actor: str | None = None
    resolution_text: str | None = None
    reopen_count: int = 0
    # Phase 2: what the agents found, shown to officers as evidence (never as fact).
    ai_summary: str | None = None
    ai_details: dict | None = Field(default=None, sa_column=Column(JSONB, nullable=True))
    # Phase 3: latest SLA breach risk from the predictive agent (0-1).
    breach_risk: float | None = None
    risk_checked_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    embedding: list[float] | None = Field(default=None, sa_column=Column(Vector(EMBEDDING_DIM)))


class GrievanceEvent(SQLModel, table=True):
    """Full status history of each grievance."""

    __tablename__ = "grievance_events"

    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(foreign_key="grievances.id", index=True)
    from_status: str | None = None
    to_status: str
    actor: str
    note: str | None = None
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class WorkOrder(SQLModel, table=True):
    __tablename__ = "work_orders"

    id: str = Field(primary_key=True)
    grievance_id: str = Field(foreign_key="grievances.id", index=True)
    department_id: str = Field(foreign_key="departments.department_id")
    webhook_id: str
    kind: str = "WORK_ORDER"  # WORK_ORDER | ESCALATION | RESOLUTION_NOTICE
    payload: dict = Field(default_factory=dict, sa_column=Column(JSONB, nullable=False))
    status: str = "CREATED"  # LOGGED_ONLY | DISPATCHED | DISPATCH_FAILED | COMPLETED
    dispatch_response: str | None = None
    attempts: int = 1  # sends so far (a failed send is retried once automatically)
    last_attempt_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class AuditLog(SQLModel, table=True):
    """Every action by the AI or a human.

    The first five fields are the official PS format:
    {actor, model, confidence, timestamp, reasoning}.
    """

    __tablename__ = "audit_logs"

    id: int | None = Field(default=None, primary_key=True)
    actor: str = Field(index=True)  # AI_SYSTEM | HUMAN_OFFICER | CITIZEN | SYSTEM
    model: str | None = None
    confidence: float | None = None
    timestamp: datetime = Field(default_factory=utcnow, sa_column=_ts(index=True))
    reasoning: str | None = None
    agent_name: str | None = None
    actor_ref: str | None = None  # e.g. officer id
    action: str
    target_id: str | None = Field(default=None, index=True)
    policy_rule: str | None = None
    outcome: str = "OK"  # OK | BLOCKED
    trace_id: str | None = None


class Notification(SQLModel, table=True):
    """Messages to the citizen. Stored locally (in-app); email/Telegram delivery comes later."""

    __tablename__ = "notifications"

    id: int | None = Field(default=None, primary_key=True)
    grievance_id: str = Field(foreign_key="grievances.id", index=True)
    channel: str = "in_app"
    language: str = "en"
    message: str
    actor: str
    status: str = "STORED"
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class ChatSession(SQLModel, table=True):
    """A citizen's intake conversation, until it becomes a grievance."""

    __tablename__ = "chat_sessions"

    id: str = Field(primary_key=True)
    state: str = "collecting"  # collecting | ready | submitted
    language: str | None = None
    messages: list = Field(default_factory=list, sa_column=Column(JSONB, nullable=False))
    draft: dict | None = Field(default=None, sa_column=Column(JSONB, nullable=True))
    grievance_id: str | None = Field(default=None, foreign_key="grievances.id")
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
    updated_at: datetime = Field(default_factory=utcnow, sa_column=_ts())


class SlaAlert(SQLModel, table=True):
    """⑦ Proactive alerts for supervisors: at risk of breaching, breached, or a recurring problem."""

    __tablename__ = "sla_alerts"

    id: int | None = Field(default=None, primary_key=True)
    key: str = Field(sa_column=Column(String, nullable=False, unique=True))  # one alert per case+kind / cluster
    kind: str = Field(index=True)  # AT_RISK | BREACHED | RECURRENCE
    grievance_id: str = Field(foreign_key="grievances.id", index=True)
    department_id: str = Field(foreign_key="departments.department_id", index=True)
    risk: float | None = None
    message: str
    details: dict = Field(default_factory=dict, sa_column=Column(JSONB, nullable=False))
    status: str = Field(default="OPEN", index=True)  # OPEN | ACKNOWLEDGED | RESOLVED (case finished)
    escalation_work_order_id: str | None = None
    simulated: bool = False  # raised by a demo scan with hours_ahead > 0
    created_at: datetime = Field(default_factory=utcnow, sa_column=_ts(index=True))
    acknowledged_at: datetime | None = Field(default=None, sa_column=_ts(nullable=True))
    acknowledged_by: str | None = None


class WebhookDelivery(SQLModel, table=True):
    """What the built-in mock department receiver got (stands in for n8n / a department system)."""

    __tablename__ = "webhook_deliveries"

    id: int | None = Field(default=None, primary_key=True)
    webhook_id: str = Field(index=True)
    work_order_id: str | None = Field(default=None, index=True)
    payload: dict = Field(default_factory=dict, sa_column=Column(JSONB, nullable=False))
    received_at: datetime = Field(default_factory=utcnow, sa_column=_ts())
