from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.chat_roles import ChatRole


class Principal(BaseModel):
    subject: str
    display_name: str
    email: str | None = None
    email_verified: bool = False
    role: str = "Stakeholder"
    is_platform_admin: bool = False


class SessionCreate(BaseModel):
    project_id: str | None = Field(default=None, min_length=1, max_length=36)
    workspace_name: str = Field(min_length=1, max_length=160)
    project_name: str = Field(min_length=1, max_length=180)
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(min_length=1, max_length=12000)


class RequirementUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=12000)


class AcceptanceCriterionUpdate(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class ChatCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    chat_role: ChatRole = "BA / PO"


class GeneralChatCreate(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=36)
    content: str = Field(min_length=1, max_length=4000)
    chat_role: ChatRole
    view: Literal["dashboard", "intelligence", "development", "quality", "release", "insights", "admin", "projectsettings", "projectlibrary"]
    project_name: str | None = Field(default=None, max_length=180)
    card_context: str | None = Field(default=None, max_length=8000)


class ConflictResolution(BaseModel):
    resolution: str = Field(min_length=3, max_length=4000)


class UATSessionCreate(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    due_on: date | None = None
    requirement_id: str | None = Field(default=None, min_length=1, max_length=36)
    assignee_user_ids: list[str] = Field(default_factory=list, max_length=50)


class UATAssignmentCreate(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)


class UATExecutionUpdate(BaseModel):
    execution_status: Literal["in_progress", "passed", "failed", "blocked"]
    notes: str = Field(default="", max_length=4000)


class UATSignOff(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=4000)


class TestReviewDecision(BaseModel):
    evidence_kind: Literal["pipeline_test_run", "junit_report"]
    evidence_id: str = Field(min_length=1, max_length=320)
    evidence_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["approved", "rejected", "needs_changes"]
    comment: str = Field(default="", max_length=2000)


class GeneratedTestCaseReviewInput(BaseModel):
    decision: Literal["approved", "rejected", "needs_changes"]
    comment: str = Field(default="", max_length=2000)


class GeneratedTestCaseArchiveInput(BaseModel):
    source_fingerprint: str = Field(..., pattern=r"^[0-9a-f]{64}$")


class GeneratedTestCaseAssignmentInput(BaseModel):
    assigned_user_id: str | None = Field(..., min_length=1, max_length=36)


class AutomationArtifactCreateInput(BaseModel):
    framework: str = Field(min_length=1, max_length=80)
    language: str = Field(min_length=1, max_length=80)


class AutomationArtifactReviewInput(BaseModel):
    decision: Literal["approved", "rejected", "needs_changes"]
    comment: str = Field(default="", max_length=2000)


class AutomationArtifactAssignmentInput(BaseModel):
    assigned_user_id: str | None = Field(..., min_length=1, max_length=36)


class ExecutiveActionWorkflowInput(BaseModel):
    source_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    assigned_user_id: str | None = Field(..., min_length=1, max_length=36)
    status: Literal["open", "in_progress", "blocked", "done"]


class AutomationExecutionLinkInput(BaseModel):
    evidence_artifact_id: str | None = Field(default=None, min_length=1, max_length=36)
    source_record_id: str | None = Field(default=None, min_length=1, max_length=36)
    case_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    link_reason: str = Field(min_length=12, max_length=1000)


class SessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    status: str
    requirement_id: str
    workspace_id: str
    project_id: str
    created_at: str
    updated_at: str
