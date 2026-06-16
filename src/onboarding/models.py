"""Domain models — the shapes that flow through the onboarding workflow.

These are deliberately connector-agnostic. A provisioning step targets a *capability*
(via the connector name + a generic action) rather than vendor-specific payloads, so
new systems (e.g. WhatsApp for messaging) slot in without changing these models.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- Enums -------------------------------------------------------------------
class Sensitivity(str, Enum):
    normal = "normal"
    elevated = "elevated"
    high = "high"


class Actor(str, Enum):
    """Who performed an action — critical for auditability."""
    system = "system"      # the workflow engine itself
    agent = "agent"        # the Claude orchestration agent
    human = "human"        # a person (e.g. approver)


class StepStatus(str, Enum):
    pending = "pending"
    awaiting_approval = "awaiting_approval"
    in_progress = "in_progress"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"
    escalated = "escalated"   # handed to a human via FreshService ticket


class WorkflowStatus(str, Enum):
    received = "received"
    planning = "planning"
    awaiting_approval = "awaiting_approval"
    provisioning = "provisioning"
    completed = "completed"
    completed_with_exceptions = "completed_with_exceptions"
    failed = "failed"


# --- Inbound: Workday event --------------------------------------------------
class Worker(BaseModel):
    employee_id: str
    legal_first_name: str
    legal_last_name: str
    preferred_name: str | None = None
    work_email_suggested: str | None = None
    personal_email: str | None = None
    department: str
    job_title: str
    manager_employee_id: str | None = None
    manager_email: str | None = None
    location: str | None = None
    employment_type: str = "full_time"
    start_date: str | None = None
    cost_center: str | None = None

    @property
    def full_name(self) -> str:
        first = self.preferred_name or self.legal_first_name
        return f"{first} {self.legal_last_name}"


class WorkdayEvent(BaseModel):
    event_type: str
    event_id: str
    occurred_at: datetime | None = None
    worker: Worker


# --- Provisioning plan (produced by the agent) -------------------------------
class ProvisioningStep(BaseModel):
    """One governed action against one connector."""
    step_id: str
    connector: str                       # e.g. "okta", "slack"
    action: str                          # e.g. "create_user", "add_to_groups"
    params: dict[str, Any] = Field(default_factory=dict)
    sensitivity: Sensitivity = Sensitivity.normal
    requires_approval: bool = False
    rationale: str = ""                  # why the agent included this step

    status: StepStatus = StepStatus.pending
    attempts: int = 0
    result: dict[str, Any] | None = None
    error: str | None = None
    approved_by: str | None = None


class GeneratedContent(BaseModel):
    """Human-facing content the agent writes."""
    welcome_dm: str = ""
    manager_summary: str = ""
    it_ticket_body: str = ""


class ProvisioningPlan(BaseModel):
    steps: list[ProvisioningStep] = Field(default_factory=list)
    summary_rationale: str = ""          # agent's overall reasoning
    content: GeneratedContent = Field(default_factory=GeneratedContent)
    confidence: float = 1.0              # agent's self-reported confidence
    needs_human_review: bool = False
    review_reason: str | None = None


# --- Workflow state (persisted, resumable) -----------------------------------
class Explainability(BaseModel):
    technical_trace: list[str] = Field(default_factory=list)
    plain_language_summary: str = ""


class WorkflowState(BaseModel):
    correlation_id: str
    event: WorkdayEvent
    status: WorkflowStatus = WorkflowStatus.received
    plan: ProvisioningPlan | None = None
    current_step_index: int = 0
    explainability: Explainability = Field(default_factory=Explainability)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)

    def touch(self) -> None:
        self.updated_at = _now()

    @property
    def is_terminal(self) -> bool:
        return self.status in {
            WorkflowStatus.completed,
            WorkflowStatus.completed_with_exceptions,
            WorkflowStatus.failed,
        }
