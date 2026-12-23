"""Request and response bodies for the mock API."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Actor = Literal["AI_SYSTEM", "HUMAN_OFFICER", "CITIZEN", "SYSTEM"]
Status = Literal["Submitted", "In Progress", "Resolved", "Closed", "Reopened"]


class ActorFields(BaseModel):
    """Who is performing a write. AI_SYSTEM writes must carry the official audit fields."""

    actor: Actor
    model: str | None = Field(default=None, description="LLM/model or component name (required for AI_SYSTEM)")
    confidence: float | None = Field(default=None, ge=0, le=1, description="Required for AI_SYSTEM")
    reasoning: str | None = Field(default=None, max_length=4000, description="Required for AI_SYSTEM")
    agent_name: str | None = None
    actor_ref: str | None = Field(default=None, description="Officer or citizen id, if known")
    trace_id: str | None = Field(default=None, description="Langfuse trace id of this action")

    @model_validator(mode="after")
    def _ai_needs_audit_fields(self):
        if self.actor == "AI_SYSTEM":
            missing = [f for f in ("model", "confidence", "reasoning") if getattr(self, f) in (None, "")]
            if missing:
                raise ValueError(f"AI_SYSTEM actions must include: {', '.join(missing)}")
        return self


# ---------------------------------------------------------------- reference data


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_id: str
    department_name: str
    service_scope: str
    jurisdiction_type: str
    jurisdiction_mapping: str
    contact_email_demo: str
    contact_channel: str
    mock_webhook_id: str
    is_real_contact: bool
    notes: str


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category_id: str
    category: str
    subcategory: str
    responsible_department_id: str
    responsible_department: str
    default_assignee: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    default_priority: str
    auto_resolution_allowed: bool
    policy_note: str


class HistoryCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    grievance_id: str
    complaint_text: str
    category_id: str
    category: str
    subcategory: str
    department_id: str
    broad_location_taluka: str
    broad_location_locality: str
    submission_date: date
    resolution_date: date | None
    status: str
    resolution_text: str
    citizen_feedback: str
    priority: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    resolution_actor: str
    ai_auto_closed: bool
    resolution_days: int | None = None
    sla_breached: bool | None = None
    similarity: float | None = Field(default=None, description="Cosine similarity, only for semantic search")


class HistorySearchOut(BaseModel):
    mode: Literal["semantic", "filter"]
    total: int
    items: list[HistoryCaseOut]


# ---------------------------------------------------------------- grievances


class CitizenIn(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    preferred_language: str = "mr"


class GrievanceCreate(ActorFields):
    citizen: CitizenIn | None = None
    original_text: str = Field(min_length=3, max_length=5000)
    language: str = Field(default="en", description="mr | hi | en")
    description_en: str | None = Field(default=None, max_length=5000)
    category_id: str
    taluka: str | None = None
    locality: str | None = None
    urgency: Literal["low", "medium", "high", "critical"] | None = None
    sentiment: str | None = None


class AssignIn(ActorFields):
    department_id: str
    assignee: str | None = Field(default=None, description="Defaults to the category's default assignee")
    note: str | None = None


class StatusIn(ActorFields):
    status: Status
    note: str | None = Field(default=None, description="Resolution text when moving to Resolved")


class CitizenOut(BaseModel):
    id: str | None
    name: str | None
    phone: str | None
    email: str | None
    masked: bool


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None
    to_status: str
    actor: str
    note: str | None
    created_at: datetime


class SlaOut(BaseModel):
    sla_days: int
    due_at: datetime
    hours_remaining: float
    breached: bool


class GrievanceOut(BaseModel):
    id: str
    status: str
    original_text: str
    language: str
    description_en: str | None
    category_id: str
    category: str
    subcategory: str
    department_id: str
    department_name: str
    assignee: str | None
    taluka: str | None
    locality: str | None
    priority: str
    priority_score: float | None
    urgency: str | None
    sentiment: str | None
    ai_confidence: float | None
    policy_decision: str | None
    policy_rule: str | None
    sensitive: bool
    identity_hiding: bool
    incident_group_id: str | None
    submitted_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    resolution_actor: str | None
    resolution_text: str | None
    reopen_count: int
    sla: SlaOut
    citizen: CitizenOut | None
    events: list[EventOut] = []


class GrievanceList(BaseModel):
    total: int
    items: list[GrievanceOut]


# ---------------------------------------------------------------- work orders & audit


class WorkOrderCreate(ActorFields):
    grievance_id: str
    department_id: str | None = Field(default=None, description="Defaults to the grievance's department")
    kind: Literal["WORK_ORDER", "ESCALATION"] = "WORK_ORDER"
    instructions: str | None = Field(default=None, max_length=4000)


class WorkOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    grievance_id: str
    department_id: str
    webhook_id: str
    kind: str
    payload: dict
    status: str
    dispatch_response: str | None
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor: str
    model: str | None
    confidence: float | None
    timestamp: datetime
    reasoning: str | None
    agent_name: str | None
    actor_ref: str | None
    action: str
    target_id: str | None
    policy_rule: str | None
    outcome: str
    trace_id: str | None
