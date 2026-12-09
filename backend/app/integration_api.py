"""Authenticated project, integration, and source-data API routes."""

import json
import hashlib
import logging
import re
import secrets
import httpx
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Annotated, Any, Literal
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, StrictBool, ValidationError
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api import ensure_user, record_audit
from app.artifact_ingestion import EvidenceParseError, MAX_ARTIFACT_BYTES, parse_evidence
from app.auth import current_principal
from app.azure_pr_evidence import AzurePullRequestEvidenceError, read_azure_pull_request_evidence
from app.authorization_policy import (
    ASSIGNEE_MAPPING_MANAGERS,
    CARD_READINESS_ADMINS,
    EVIDENCE_REVIEWERS,
    EVIDENCE_REVIEW_APPROVERS,
    WORKSPACE_PROJECT_MANAGERS,
)
from app.compliance_evidence import clean_compliance_control_mappings
from app.celonis_process import clean_process_mapping
from app.credential_vault import credential_encryption_ready, decrypt_credentials, encrypt_credentials
from app.database import get_db
from app.dependency_license_policy import normalize_license_policy
from app.evidence_review import evidence_link_fingerprint
from app.github_app import GitHubAppError, create_app_jwt, credentials_for_selected_repositories, discover_installation, installation_authorization_url, require_github_app_configuration
from app.github_pr_ci import GitHubPullRequestCIError, read_pull_request_ci
from app.github_user_oauth import _valid_redirect_uri, exchange_user_code, user_authorization_url, verify_user_installation
from app.github_release_semantics import GITHUB_HOTFIX_TASKS_METADATA_KEY, clean_github_hotfix_task_names
from app.github_projects import (
    GITHUB_PROJECT_RESOURCE_TYPE,
    GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY,
    clean_github_project_sprint_mapping,
)
from app.integration_catalog import PROVIDER_BY_ID, connection_unavailable_reason, public_catalog
from app.integration_connectors import ConnectorError, posthog_project_analytics_metadata, verify_and_discover
from app.integration_velocity import VELOCITY_EFFORT_FIELDS
from app.posthog_analytics import (
    POSTHOG_CONTENT_PRIVACY_ACK_KEY,
    POSTHOG_MAPPING_METADATA_KEY,
    clean_posthog_event_mapping,
)
from app.surveymonkey_feedback import (
    SURVEYMONKEY_MAPPING_METADATA_KEY,
    SURVEYMONKEY_RATING_QUESTIONS_KEY,
    clean_surveymonkey_feedback_mapping,
)
from app.teams_collaboration import (
    TEAMS_COLLABORATION_MAPPING_METADATA_KEY,
    clean_teams_collaboration_mapping,
)
from app.prometheus_semantics import (
    PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY,
    PROMETHEUS_P95_OBJECTIVE_MS_METADATA_KEY,
    PROMETHEUS_QUERY_MAPPING_METADATA_KEY,
    PROMETHEUS_SERVICE_LABEL_METADATA_KEY,
    PROMETHEUS_THROUGHPUT_UNIT_METADATA_KEY,
    PROMETHEUS_UTILIZATION_TARGET_PERCENT_METADATA_KEY,
    clean_prometheus_outage_threshold,
    clean_prometheus_p95_objective_ms,
    clean_prometheus_query_mapping,
    clean_prometheus_utilization_target_percent,
    clean_prometheus_service_label_key,
    clean_prometheus_throughput_unit,
    prometheus_metric_supports_availability,
    prometheus_metric_supports_p95_latency,
    configured_prometheus_service_identity,
)
from app.work_item_semantics import (
    DEFECT_LABEL_ALIASES_METADATA_KEY,
    DEFECT_TYPE_ALIASES_METADATA_KEY,
    DEFAULT_DEFECT_TYPES,
    CHANGE_REQUEST_TYPE_ALIASES_METADATA_KEY,
    CHANGE_APPROVAL_STATE_MAPPING_METADATA_KEY,
    RISK_TYPE_ALIASES_METADATA_KEY,
    INCIDENT_LIFECYCLE_STATE_MAPPING_METADATA_KEY,
    INCIDENT_TYPE_ALIASES_METADATA_KEY,
    INCIDENT_SERVICE_FIELD_METADATA_KEY,
    POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY,
    STATUS_ACTIVITY_MAPPING_METADATA_KEY,
    STORY_TYPE_ALIASES_METADATA_KEY,
    TEST_CASE_TYPE_ALIASES_METADATA_KEY,
    CHANGE_APPROVAL_STATE_KEYS,
    WORKFLOW_PHASE_KEYS,
    clean_incident_service_field_key,
    normalize_work_item_label,
    normalize_work_item_type,
)
from app.models import (
    AcceptanceCriterion,
    AutomationExecutionLink,
    EvidenceArtifact,
    EvidenceRequirementLink,
    GitHubAppInstallAttempt,
    GitHubUserIdentity,
    IntegrationOAuthAttempt,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    ProviderEvidenceLink,
    ProviderIdentityMapping,
    Requirement,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.project_card_metrics import (
    CARD_METRIC_RULES,
    KPI_SOURCE_OPTIONS,
    MAX_PROJECT_KPI_DEFINITIONS,
    _current_ado_test_case_inventory,
    _current_azure_devops_pull_request_inventory,
    _current_github_pull_request_inventory,
    _email_identity_hash,
    _github_identity_hash,
    _current_test_case_inventory,
    _current_work_item_inventory,
    _is_open_work_item,
    _trusted_work_item_url,
    _live_source_rows,
    _live_workspace_source_rows,
    _metric_value,
    engineering_performance_trends_metric_value,
    live_card_metrics,
    normalize_title,
)
from app.platform_credentials import effective_group_values, resolve_platform_values
from app.provider_evidence import (
    current_provider_evidence,
    provider_evidence_link_fingerprint,
    provider_evidence_kind,
)
from app.schemas import Principal
from app.automation_frameworks import normalize_test_framework_settings
from app.settings import FRONTEND_PUBLIC_URL, GITHUB_APP_SLUG
from app.provider_oauth import (
    OAUTH_PROVIDERS,
    OAuthProviderError,
    authorization_url as provider_oauth_authorization_url,
    callback_uri as provider_oauth_callback_uri,
    exchange_authorization_code,
    jira_accessible_resources,
    new_pkce_pair,
    provider_context as clean_oauth_context,
    resolve_authorization_context,
    provider_is_configured,
    refresh_credentials,
    revoke_slack_access_token,
)


router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)
_SECRET_NAME = re.compile(r"(key|secret|token|password|credential|connection|private)", re.I)
_SLUG_CLEAN = re.compile(r"[^a-z0-9]+")
PROJECT_INGESTION_MODES = frozenset({"enhance", "forge", "hybrid"})
GITHUB_APP_ATTEMPT_TTL = timedelta(minutes=15)
INTEGRATION_OAUTH_ATTEMPT_TTL = timedelta(minutes=15)


class OnboardingProjectInput(BaseModel):
    workspace_id: str | None = Field(default=None, max_length=36)
    project_id: str | None = Field(default=None, min_length=1, max_length=36)
    workspace_name: str = Field(min_length=1, max_length=160)
    project_name: str = Field(min_length=1, max_length=180)
    description: str = Field(default="", max_length=12000)
    configuration: dict[str, Any] = Field(default_factory=dict)


class ProjectModeInput(BaseModel):
    model_config = {"extra": "forbid"}
    mode: Literal['enhance', 'forge', 'hybrid'] | None
    expected_mode: Literal['enhance', 'forge', 'hybrid'] | None


class IntegrationConnectInput(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    credentials: dict[str, str] = Field(default_factory=dict, max_length=32)


class GitHubAppInstallInput(BaseModel):
    return_hash: str | None = Field(default=None, max_length=1000)
    account_login: str | None = Field(default=None, min_length=1, max_length=39)


class IntegrationOAuthStartInput(BaseModel):
    return_hash: str | None = Field(default=None, max_length=1000)
    context: dict[str, str] = Field(default_factory=dict, max_length=8)


class IntegrationOAuthCancelInput(BaseModel):
    state: str = Field(min_length=16, max_length=200)


class ResourceSelectionInput(BaseModel):
    resource_ids: list[str] = Field(max_length=1000)
    workflow_phase_mappings: dict[str, dict[str, list[str]]] | None = Field(default=None, max_length=1000)
    status_activity_mappings: dict[str, dict[str, list[str]]] | None = Field(default=None, max_length=1000)
    effort_field_mappings: dict[str, str] | None = Field(default=None, max_length=1000)
    allocation_effort_unit_mappings: dict[str, str] | None = Field(default=None, max_length=1000)
    defect_type_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    defect_label_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    test_case_type_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    regression_suite_id_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    regression_pipeline_definition_id_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    smoke_pipeline_definition_id_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    incident_type_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    incident_lifecycle_mappings: dict[str, dict[str, list[str]]] | None = Field(default=None, max_length=1000)
    post_incident_review_type_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    story_type_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    change_request_type_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    risk_type_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    change_approval_state_mappings: dict[str, dict[str, list[str]]] | None = Field(default=None, max_length=1000)
    prometheus_service_label_mappings: dict[str, str] | None = Field(default=None, max_length=1000)
    prometheus_outage_threshold_mappings: dict[str, float | None] | None = Field(default=None, max_length=1000)
    prometheus_p95_objective_ms_mappings: dict[str, float | None] | None = Field(default=None, max_length=1000)
    prometheus_query_mappings: dict[str, dict[str, str]] | None = Field(default=None, max_length=1000)
    prometheus_utilization_target_percent_mappings: dict[str, float | None] | None = Field(default=None, max_length=1000)
    prometheus_throughput_unit_mappings: dict[str, str | None] | None = Field(default=None, max_length=1000)
    incident_service_field_mappings: dict[str, str] | None = Field(default=None, max_length=1000)
    celonis_process_mappings: dict[str, dict[str, Any]] | None = Field(default=None, max_length=1)
    posthog_analytics_mappings: dict[str, dict[str, str | bool | None]] | None = Field(default=None, max_length=1)
    surveymonkey_feedback_mappings: dict[str, dict[str, str | bool]] | None = Field(default=None, max_length=1)
    teams_collaboration_mappings: dict[str, dict[str, StrictBool]] | None = Field(default=None, max_length=1000)
    github_hotfix_task_mappings: dict[str, list[str]] | None = Field(default=None, max_length=1000)
    github_project_sprint_mappings: dict[str, dict[str, Any]] | None = Field(default=None, max_length=1000)


class ProviderIdentityMappingInput(BaseModel):
    source_record_id: str = Field(min_length=1, max_length=36)
    user_id: str = Field(min_length=1, max_length=36)
    identity_index: int = Field(default=0, ge=0, le=1000)


class ProjectKPIDefinitionInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1, max_length=64)
    operator: str = Field(min_length=1, max_length=16)
    target: float = Field(ge=0, le=1_000_000, allow_inf_nan=False)


class ProjectKPIDefinitionsInput(BaseModel):
    definitions: list[ProjectKPIDefinitionInput] = Field(max_length=MAX_PROJECT_KPI_DEFINITIONS)


CardReadinessTitle = Annotated[str, Field(min_length=1, max_length=160)]


class ProjectCardReadinessInput(BaseModel):
    card_titles: list[CardReadinessTitle] = Field(min_length=1, max_length=400)


class EvidenceRequirementLinkInput(BaseModel):
    requirement_id: str = Field(min_length=1, max_length=36)
    acceptance_criterion_id: str | None = Field(default=None, max_length=36)
    relation_type: Literal["supports", "tests", "implements", "references"] = "supports"


class EvidenceLinkReviewInput(BaseModel):
    decision: Literal["approved", "rejected", "needs_changes"]


class LiveCardMetricInstanceInput(BaseModel):
    id: str = Field(min_length=1, max_length=180)
    title: str = Field(min_length=1, max_length=160)


class LiveCardMetricsInput(BaseModel):
    project_id: str | None = Field(default=None, max_length=36)
    workspace_id: str | None = Field(default=None, max_length=36)
    view: str = Field(min_length=1, max_length=40)
    role: str = Field(min_length=1, max_length=64)
    card_titles: list[str] = Field(default_factory=list, max_length=250)
    card_instances: list[LiveCardMetricInstanceInput] = Field(default_factory=list, max_length=250)


class ReviewQueuePageInput(BaseModel):
    project_id: str | None = Field(default=None, max_length=36)
    workspace_id: str | None = Field(default=None, max_length=36)
    title: Literal['Code Review Queue', 'Review Requests', 'My PRs']
    offset: int = Field(default=0, ge=0, le=10000)
    limit: int = Field(default=20, ge=1, le=50)
    revision: str | None = Field(default=None, min_length=64, max_length=64, pattern=r'^[0-9a-f]{64}$')


class AssignedWorkItemPageInput(BaseModel):
    project_id: str | None = Field(default=None, max_length=36)
    workspace_id: str | None = Field(default=None, max_length=36)
    offset: int = Field(default=0, ge=0, le=5000)
    limit: int = Field(default=20, ge=1, le=50)
    revision: str | None = Field(default=None, min_length=64, max_length=64, pattern=r'^[0-9a-f]{64}$')


class StoryInboxDraftInput(BaseModel):
    project_id: str = Field(min_length=1, max_length=36)
    workspace_id: str | None = Field(default=None, max_length=36)
    source_record_id: str = Field(min_length=1, max_length=36)
    revision: str = Field(min_length=64, max_length=64, pattern=r'^[0-9a-f]{64}$')


class GitHubPullRequestCIInput(BaseModel):
    project_id: str = Field(min_length=1, max_length=36)
    source_record_id: str = Field(min_length=1, max_length=36)


class AzurePullRequestEvidenceInput(BaseModel):
    project_id: str = Field(min_length=1, max_length=36)
    source_record_id: str = Field(min_length=1, max_length=36)


CARD_INSTANCE_DATA_REQUIREMENTS: dict[str, str] = {
    "fp-performance-trends": "FlowLine engineering work-item history with a fresh complete snapshot from every selected Jira/Azure DevOps project and at least 3 completed cycles in each of three trailing four-week buckets; this is not an employee-performance metric.",
    "talenthub-performance-trends": "HRIS-backed employee performance and development outcomes with approved cohorts and time windows; engineering delivery data is not employee performance.",
    "release-cycle-time": "Code to Prod uses selected GitHub commits correlated to explicitly provider-marked production deployments by immutable SHA, with complete successful-outcome, committer-timestamp, and terminal-deployment coverage; Hotfix remains unavailable until an exact deployment-task classification is mapped in onboarding. Work-item cycle and deployment runtime are not substitutes.",
}


def _slug(value: str, max_length: int) -> str:
    return _SLUG_CLEAN.sub("-", value.strip().lower()).strip("-")[:max_length] or "project"


_WORKFLOW_PHASE_KEYS = WORKFLOW_PHASE_KEYS


def _clean_workflow_phase_mapping(value: dict[str, list[str]]) -> dict[str, list[str]]:
    unknown_phases = set(value) - set(_WORKFLOW_PHASE_KEYS)
    if unknown_phases:
        raise HTTPException(status_code=422, detail="Workflow mapping contains an unsupported workflow category.")
    cleaned = {phase: [] for phase in _WORKFLOW_PHASE_KEYS}
    seen: set[str] = set()
    for phase, statuses in value.items():
        if not isinstance(statuses, list) or len(statuses) > 25:
            raise HTTPException(status_code=422, detail="Each workflow category can map at most 25 provider statuses.")
        for status_name in statuses:
            if not isinstance(status_name, str) or any(ord(character) < 32 for character in status_name):
                raise HTTPException(status_code=422, detail="Workflow statuses must be plain text names.")
            normalized = re.sub(r"[^a-z0-9]+", " ", status_name.casefold()).strip()
            if not normalized or len(status_name.strip()) > 80:
                raise HTTPException(status_code=422, detail="Workflow statuses must contain 1 to 80 characters.")
            if normalized in seen:
                raise HTTPException(status_code=422, detail="A provider status cannot be assigned to multiple SDLC phases.")
            seen.add(normalized)
            cleaned[phase].append(" ".join(status_name.split()))
    return cleaned


def _clean_status_activity_mapping(value: dict[str, list[str]]) -> dict[str, list[str]]:
    unknown_categories = set(value) - {"active", "waiting"}
    if unknown_categories:
        raise HTTPException(status_code=422, detail="Status activity mapping supports only active and waiting categories.")
    cleaned = {"active": [], "waiting": []}
    seen: set[str] = set()
    for category in ("active", "waiting"):
        statuses = value.get(category, [])
        if not isinstance(statuses, list) or len(statuses) > 25:
            raise HTTPException(status_code=422, detail="Each activity category can map at most 25 provider statuses.")
        for status_name in statuses:
            if not isinstance(status_name, str) or any(ord(character) < 32 for character in status_name):
                raise HTTPException(status_code=422, detail="Activity statuses must be plain text names.")
            normalized = re.sub(r"[^a-z0-9]+", " ", status_name.casefold()).strip()
            if not normalized or len(status_name.strip()) > 80:
                raise HTTPException(status_code=422, detail="Activity statuses must contain 1 to 80 characters.")
            if normalized in seen:
                raise HTTPException(status_code=422, detail="A provider status cannot be assigned to both active and waiting.")
            seen.add(normalized)
            cleaned[category].append(" ".join(status_name.split()))
    return cleaned


def _clean_defect_type_mapping(value: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 25:
        raise HTTPException(status_code=422, detail="A defect-type mapping can contain at most 25 provider issue types.")
    cleaned: list[str] = []
    seen = set(DEFAULT_DEFECT_TYPES)
    for issue_type in value:
        if not isinstance(issue_type, str) or any(ord(character) < 32 for character in issue_type):
            raise HTTPException(status_code=422, detail="Defect issue types must be plain text names.")
        normalized = normalize_work_item_type(issue_type)
        if not normalized or len(issue_type.strip()) > 80:
            raise HTTPException(status_code=422, detail="Defect issue types must contain 1 to 80 characters.")
        if normalized in seen:
            raise HTTPException(status_code=422, detail="Each provider defect issue type can be mapped only once; Bug and Defect are built in.")
        seen.add(normalized)
        cleaned.append(" ".join(issue_type.split()))
    return cleaned


def _clean_defect_label_mapping(value: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 25:
        raise HTTPException(status_code=422, detail="A defect-label mapping can contain at most 25 GitLab labels.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for label in value:
        if not isinstance(label, str) or any(ord(character) < 32 for character in label):
            raise HTTPException(status_code=422, detail="Defect labels must be plain text names.")
        normalized = normalize_work_item_label(label)
        if not normalized or len(label.strip()) > 80:
            raise HTTPException(status_code=422, detail="Defect labels must contain 1 to 80 characters.")
        if normalized in seen:
            raise HTTPException(status_code=422, detail="Each GitLab defect label can be mapped only once.")
        seen.add(normalized)
        cleaned.append(" ".join(label.split()))
    return cleaned


def _clean_regression_suite_ids(value: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 100:
        raise HTTPException(status_code=422, detail="A TestRail regression-suite mapping can contain at most 100 suite IDs.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for suite_id in value:
        normalized = suite_id.strip() if isinstance(suite_id, str) else ""
        if re.fullmatch(r"[1-9][0-9]{0,17}", normalized) is None:
            raise HTTPException(status_code=422, detail="TestRail suite IDs must be positive numeric IDs.")
        if normalized in seen:
            raise HTTPException(status_code=422, detail="Each TestRail suite ID can be mapped only once.")
        seen.add(normalized)
        cleaned.append(normalized)
    return cleaned


def _clean_regression_pipeline_definition_ids(value: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 100:
        raise HTTPException(status_code=422, detail="An Azure regression-pipeline mapping can contain at most 100 definition IDs.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for definition_id in value:
        normalized = definition_id.strip() if isinstance(definition_id, str) else ""
        if re.fullmatch(r"[1-9][0-9]{0,17}", normalized) is None:
            raise HTTPException(status_code=422, detail="Azure pipeline definition IDs must be positive numeric IDs.")
        if normalized in seen:
            raise HTTPException(status_code=422, detail="Each Azure pipeline definition ID can be mapped only once.")
        seen.add(normalized)
        cleaned.append(normalized)
    return cleaned


def _clean_smoke_pipeline_definition_ids(value: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 100:
        raise HTTPException(status_code=422, detail="A smoke-pipeline mapping can contain at most 100 Azure definition IDs.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for definition_id in value:
        normalized = definition_id.strip() if isinstance(definition_id, str) else ""
        if re.fullmatch(r"[1-9][0-9]{0,17}", normalized) is None:
            raise HTTPException(status_code=422, detail="Smoke-pipeline definition IDs must be positive numeric Azure Pipelines IDs.")
        if normalized in seen:
            raise HTTPException(status_code=422, detail="Each Azure smoke-pipeline definition ID can be mapped only once.")
        seen.add(normalized)
        cleaned.append(normalized)
    return cleaned


def _clean_test_case_type_mapping(value: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 25:
        raise HTTPException(status_code=422, detail="A Test Case type mapping can contain at most 25 provider issue types.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for issue_type in value:
        if not isinstance(issue_type, str) or any(ord(character) < 32 for character in issue_type):
            raise HTTPException(status_code=422, detail="Test Case issue types must be plain text names.")
        normalized = normalize_work_item_type(issue_type)
        if not normalized or len(issue_type.strip()) > 80:
            raise HTTPException(status_code=422, detail="Test Case issue types must contain 1 to 80 characters.")
        if normalized in seen or normalized in DEFAULT_DEFECT_TYPES:
            raise HTTPException(status_code=422, detail="Each Jira Test Case issue type can be mapped only once and cannot overlap built-in Bug or Defect types.")
        seen.add(normalized)
        cleaned.append(" ".join(issue_type.split()))
    return cleaned


def _clean_story_type_mapping(value: list[str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 25:
        raise HTTPException(status_code=422, detail="A story-type mapping can contain at most 25 provider issue types.")
    cleaned: list[str] = []
    seen = set(DEFAULT_DEFECT_TYPES)
    for issue_type in value:
        if not isinstance(issue_type, str) or any(ord(character) < 32 for character in issue_type):
            raise HTTPException(status_code=422, detail="Story issue types must be plain text names.")
        normalized = normalize_work_item_type(issue_type)
        if not normalized or len(issue_type.strip()) > 80:
            raise HTTPException(status_code=422, detail="Story issue types must contain 1 to 80 characters.")
        if normalized in seen:
            raise HTTPException(status_code=422, detail="Each story issue type can be mapped only once and cannot overlap built-in Bug or Defect types.")
        seen.add(normalized)
        cleaned.append(" ".join(issue_type.split()))
    return cleaned


def _clean_provider_issue_type_mapping(value: list[str], category: str) -> list[str]:
    if not isinstance(value, list) or len(value) > 25:
        raise HTTPException(status_code=422, detail=f"A {category} type mapping can contain at most 25 provider issue types.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for issue_type in value:
        if not isinstance(issue_type, str) or any(ord(character) < 32 for character in issue_type):
            raise HTTPException(status_code=422, detail=f"{category.title()} issue types must be plain text names.")
        normalized = normalize_work_item_type(issue_type)
        if not normalized or len(issue_type.strip()) > 80:
            raise HTTPException(status_code=422, detail=f"{category.title()} issue types must contain 1 to 80 characters.")
        if normalized in seen:
            raise HTTPException(status_code=422, detail=f"Each provider {category} issue type can be mapped only once.")
        seen.add(normalized)
        cleaned.append(" ".join(issue_type.split()))
    return cleaned


def _clean_incident_lifecycle_mapping(value: dict[str, list[str]]) -> dict[str, list[str]]:
    if set(value) - {"started", "restored"}:
        raise HTTPException(status_code=422, detail="Incident lifecycle mappings support only started and restored provider states.")
    cleaned = {"started": [], "restored": []}
    seen: set[str] = set()
    for category in ("started", "restored"):
        statuses = value.get(category, [])
        if not isinstance(statuses, list) or len(statuses) > 25:
            raise HTTPException(status_code=422, detail="Each incident lifecycle category can map at most 25 provider states.")
        for status in statuses:
            if not isinstance(status, str) or any(ord(character) < 32 for character in status):
                raise HTTPException(status_code=422, detail="Incident lifecycle states must be plain text names.")
            normalized = re.sub(r"[^a-z0-9]+", " ", status.casefold()).strip()
            if not normalized or len(status.strip()) > 80:
                raise HTTPException(status_code=422, detail="Incident lifecycle states must contain 1 to 80 characters.")
            if normalized in seen:
                raise HTTPException(status_code=422, detail="A provider state cannot be mapped as both incident start and restored.")
            seen.add(normalized)
            cleaned[category].append(" ".join(status.split()))
    return cleaned


def _clean_change_approval_state_mapping(value: dict[str, list[str]]) -> dict[str, list[str]]:
    if set(value) - set(CHANGE_APPROVAL_STATE_KEYS):
        raise HTTPException(status_code=422, detail="Change approval mappings support only pending, approved, and rejected provider states.")
    cleaned = {category: [] for category in CHANGE_APPROVAL_STATE_KEYS}
    seen: set[str] = set()
    for category in CHANGE_APPROVAL_STATE_KEYS:
        statuses = value.get(category, [])
        if not isinstance(statuses, list) or len(statuses) > 25:
            raise HTTPException(status_code=422, detail="Each change approval category can map at most 25 provider states.")
        for status_name in statuses:
            if not isinstance(status_name, str) or any(ord(character) < 32 for character in status_name):
                raise HTTPException(status_code=422, detail="Change approval states must be plain text names.")
            normalized = normalize_work_item_type(status_name)
            if not normalized or len(status_name.strip()) > 80:
                raise HTTPException(status_code=422, detail="Change approval states must contain 1 to 80 characters.")
            if normalized in seen:
                raise HTTPException(status_code=422, detail="A provider state can be assigned to only one change approval outcome.")
            seen.add(normalized)
            cleaned[category].append(" ".join(status_name.split()))
    return cleaned


def _clean_configuration(value: Any, depth: int = 0) -> Any:
    if depth > 5:
        raise HTTPException(status_code=422, detail="Project configuration is too deeply nested.")
    if isinstance(value, dict):
        result = {
            str(key)[:80]: _clean_configuration(item, depth + 1)
            for key, item in value.items()
            if not _SECRET_NAME.search(str(key))
        }
    elif isinstance(value, list):
        if len(value) > 200:
            raise HTTPException(status_code=422, detail="Project configuration has too many values.")
        result = [_clean_configuration(item, depth + 1) for item in value]
    elif isinstance(value, str):
        result = value[:2000]
    elif value is None or isinstance(value, (bool, int, float)):
        result = value
    else:
        raise HTTPException(status_code=422, detail="Project configuration contains an unsupported value.")
    if len(json.dumps(result, ensure_ascii=False, separators=(",", ":"))) > 50000:
        raise HTTPException(status_code=413, detail="Project configuration is too large.")
    return result


def _onboarding_configuration(value: dict[str, Any], existing_project: Project | None = None) -> dict[str, Any]:
    configuration = _clean_configuration(value)
    configuration.pop("kpi_definitions", None)
    configuration.pop("release_gate_policies", None)
    existing = existing_project.configuration if existing_project and isinstance(existing_project.configuration, dict) else {}
    try:
        configuration.update(normalize_test_framework_settings(configuration, existing=existing))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if "kpi_definitions" in existing:
        configuration["kpi_definitions"] = existing["kpi_definitions"]
    if "release_gate_policies" in existing:
        configuration["release_gate_policies"] = existing["release_gate_policies"]
    if "complianceControlMappings" not in configuration and isinstance(existing.get("complianceControlMappings"), list):
        if "compliance" not in configuration and isinstance(existing.get("compliance"), list):
            configuration["compliance"] = existing["compliance"]
        selected_frameworks = configuration.get("compliance", existing.get("compliance", []))
        if isinstance(selected_frameworks, list):
            selected = {item.casefold() for item in selected_frameworks if isinstance(item, str)}
            configuration["complianceControlMappings"] = [
                item for item in existing["complianceControlMappings"]
                if isinstance(item, dict)
                and isinstance(item.get("framework"), str)
                and item["framework"].casefold() in selected
            ]
        else:
            configuration["complianceControlMappings"] = []
    try:
        configuration["complianceControlMappings"] = clean_compliance_control_mappings(
            configuration.get("complianceControlMappings", []),
            configuration.get("compliance", []),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if "ingestion_mode" in configuration:
        raw_mode = configuration["ingestion_mode"]
        if raw_mode in (None, ""):
            configuration.pop("ingestion_mode")
        elif not isinstance(raw_mode, str) or raw_mode.strip().casefold() not in PROJECT_INGESTION_MODES:
            raise HTTPException(status_code=422, detail="Project ingestion mode must be Enhance, Forge, or Hybrid.")
        else:
            configuration["ingestion_mode"] = raw_mode.strip().casefold()
    elif existing.get("ingestion_mode") in PROJECT_INGESTION_MODES:
        configuration["ingestion_mode"] = existing["ingestion_mode"]
    if "licensePolicy" in configuration:
        try:
            normalized_policy = normalize_license_policy(configuration["licensePolicy"])
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        if normalized_policy is None:
            configuration.pop("licensePolicy", None)
        else:
            configuration["licensePolicy"] = normalized_policy
    elif "licensePolicy" in existing:
        try:
            normalized_policy = normalize_license_policy(existing["licensePolicy"])
        except ValueError as error:
            raise HTTPException(status_code=409, detail="Saved dependency license policy is invalid; replace or clear it.") from error
        if normalized_policy is not None:
            configuration["licensePolicy"] = normalized_policy
    return configuration


def _validate_project_kpi_definitions(definitions: list[ProjectKPIDefinitionInput]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for definition in definitions:
        name = " ".join(definition.name.split())
        if not name:
            raise HTTPException(status_code=422, detail="KPI names must contain visible text.")
        name_key = name.casefold()
        if name_key in seen_names:
            raise HTTPException(status_code=422, detail="KPI names must be unique within the project.")
        seen_names.add(name_key)
        option = KPI_SOURCE_OPTIONS.get(definition.source)
        if option is None:
            raise HTTPException(status_code=422, detail="The selected KPI source is not supported.")
        if definition.operator not in {"at_least", "at_most"}:
            raise HTTPException(status_code=422, detail="KPI target rule must be at_least or at_most.")
        target = float(definition.target)
        if option["unit"] == "percent" and target > 100:
            raise HTTPException(status_code=422, detail="Percentage KPI targets must be between 0 and 100.")
        if option["unit"] == "count" and not target.is_integer():
            raise HTTPException(status_code=422, detail="Count-based KPI targets must be whole numbers.")
        cleaned.append({
            "name": name,
            "source": definition.source,
            "operator": definition.operator,
            "target": int(target) if option["unit"] == "count" else target,
        })
    return cleaned


def _saved_project_kpi_definitions(project: Project) -> list[dict[str, Any]]:
    configuration = project.configuration if isinstance(project.configuration, dict) else {}
    raw_definitions = configuration.get("kpi_definitions", [])
    if not isinstance(raw_definitions, list):
        raise HTTPException(status_code=409, detail="Saved project KPI configuration is invalid. Replace it with valid targets.")
    try:
        parsed = [ProjectKPIDefinitionInput.model_validate(item) for item in raw_definitions]
    except ValidationError as error:
        raise HTTPException(status_code=409, detail="Saved project KPI configuration is invalid. Replace it with valid targets.") from error
    return _validate_project_kpi_definitions(parsed)


def _member_for_workspace(db: Session, user: User, workspace_id: str) -> WorkspaceMembership:
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    return membership


def _project_access(db: Session, principal: Principal, project_id: str) -> tuple[User, Project, WorkspaceMembership]:
    user = ensure_user(db, principal)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = _member_for_workspace(db, user, project.workspace_id)
    return user, project, membership


def _require_assignee_mapping_access(
    user: User,
    membership: WorkspaceMembership,
    connection: IntegrationConnection,
) -> None:
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to manage provider identity mappings.")
    if user.id == connection.created_by:
        return
    if str(membership.role or "").strip().casefold() not in ASSIGNEE_MAPPING_MANAGERS:
        raise HTTPException(status_code=403, detail="Only the integration owner, a workspace Admin, or a QA Lead can manage provider identity mappings.")


def _current_provider_assignee_records(
    db: Session,
    project: Project,
    connection: IntegrationConnection,
) -> tuple[list[SourceRecord], str | None, str | None]:
    source_rows = _live_source_rows(db, project.id)
    if connection.provider == "testrail":
        test_cases, inventory_error, _ = _current_test_case_inventory(
            db, project, source_rows, connection_id_scope=connection.id,
        )
        if inventory_error:
            return [], inventory_error, inventory_error
        return [row for row in test_cases if str(row.connection_id) == connection.id], None, None
    work_items, error, _ = _current_work_item_inventory(
        db,
        project,
        source_rows,
        connection_id_scope=connection.id,
    )
    if error:
        return [], error, None
    current = [row for row in work_items if str(row.connection_id) == connection.id]
    test_case_error = None
    if connection.provider == "azure_devops":
        selected_resource_ids = {
            str(resource_id)
            for resource_id in db.scalars(select(IntegrationResource.id).where(
                IntegrationResource.connection_id == connection.id,
                IntegrationResource.resource_type == "ado_project",
                IntegrationResource.selected.is_(True),
            )).all()
        }
        scoped_rows = [row for row in source_rows if str(row.connection_id) == connection.id]
        test_markers = [
            row for row in scoped_rows
            if row.object_type == "ado_test_case_sync"
            and isinstance(row.payload, dict)
            and row.payload.get("source") == "azure_devops"
        ]
        latest_sync = db.scalar(select(IntegrationSyncRun).where(
            IntegrationSyncRun.connection_id == connection.id,
        ).order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
        latest_by_resource: dict[str, SourceRecord] = {}
        for marker in test_markers:
            if marker.resource_id is None:
                continue
            resource_id = str(marker.resource_id)
            previous = latest_by_resource.get(resource_id)
            marker_time = marker.source_updated_at or marker.ingested_at
            previous_time = (previous.source_updated_at or previous.ingested_at) if previous else None
            if previous is None or (marker_time and (previous_time is None or marker_time >= previous_time)):
                latest_by_resource[resource_id] = marker
        if not selected_resource_ids:
            test_case_error = "Select an Azure DevOps project resource before mapping Test Case assignees."
        elif set(latest_by_resource) != selected_resource_ids:
            test_case_error = "The latest Azure DevOps sync has no Test Case inventory marker for every selected project."
        elif latest_sync is None or str(latest_sync.status).casefold() != "completed":
            test_case_error = "The latest Azure DevOps sync has not completed; Test Case assignments are not current yet."
        else:
            sync_started = latest_sync.started_at
            if sync_started and (sync_started.tzinfo is None or sync_started.utcoffset() is None):
                sync_started = sync_started.replace(tzinfo=timezone.utc)
            for marker in latest_by_resource.values():
                marker_time = marker.source_updated_at or marker.ingested_at
                if marker_time and (marker_time.tzinfo is None or marker_time.utcoffset() is None):
                    marker_time = marker_time.replace(tzinfo=timezone.utc)
                payload = marker.payload if isinstance(marker.payload, dict) else {}
                if (
                    str(payload.get("status") or "").casefold() != "completed"
                    or payload.get("test_case_inventory_complete") is not True
                    or (sync_started and marker_time and marker_time < sync_started)
                ):
                    test_case_error = "The latest Azure DevOps Test Case inventory is incomplete or predates the latest sync."
                    break
        if test_case_error is None:
            test_cases, inventory_error, _ = _current_ado_test_case_inventory(scoped_rows)
            if inventory_error:
                test_case_error = inventory_error
            else:
                test_case_pairs = {
                    (str(row.resource_id), str(row.external_id))
                    for row in test_cases
                    if str(row.connection_id) == connection.id and str(row.resource_id) in selected_resource_ids
                }
                current = [
                    row for row in current
                    if not (
                        row.object_type == "work_item"
                        and isinstance(row.payload, dict)
                        and row.payload.get("source") == "azure_devops"
                        and (str(row.resource_id), str(row.external_id)) in test_case_pairs
                    )
                ]
                current.extend(
                    row for row in test_cases
                    if str(row.connection_id) == connection.id and str(row.resource_id) in selected_resource_ids
                )
    elif connection.provider == "jira":
        test_cases, inventory_error, _ = _current_test_case_inventory(
            db, project, source_rows, connection_id_scope=connection.id,
        )
        if inventory_error:
            test_case_error = inventory_error
        else:
            test_cases = [row for row in test_cases if str(row.connection_id) == connection.id]
            test_case_pairs = {(str(row.resource_id), str(row.external_id)) for row in test_cases}
            current = [
                row for row in current
                if not (
                    row.object_type == "work_item"
                    and isinstance(row.payload, dict)
                    and row.payload.get("source") == "jira"
                    and (str(row.resource_id), str(row.external_id)) in test_case_pairs
                )
            ]
            current.extend(test_cases)
    return current, None, test_case_error


def _assignee_identity_candidates(
    db: Session,
    connection: IntegrationConnection,
    records: list[SourceRecord],
) -> tuple[list[dict[str, Any]], int, list[dict[str, str]]]:
    member_rows = db.execute(
        select(User, WorkspaceMembership.role)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(WorkspaceMembership.workspace_id == connection.workspace_id, User.is_active.is_(True))
        .order_by(User.display_name, User.id)
    ).all()
    members_by_email: dict[str, set[str]] = {}
    for user, _ in member_rows:
        email_hash = _email_identity_hash(user.email)
        if email_hash:
            members_by_email.setdefault(email_hash, set()).add(str(user.id))
    member_email_hashes = set(members_by_email)
    mappings_by_hash = {
        str(item.provider_identity_hash): item
        for item in db.scalars(select(ProviderIdentityMapping).where(
            ProviderIdentityMapping.connection_id == connection.id,
        )).all()
    }
    matched_provider_hashes = {
        payload.get("assignee_provider_identity_hash")
        for row in records
        if isinstance((payload := row.payload), dict)
        and isinstance(payload.get("assignee_identity_hash"), str)
        and payload.get("assignee_identity_hash") in member_email_hashes
        and isinstance(payload.get("assignee_provider_identity_hash"), str)
    }
    groups: dict[str, dict[str, Any]] = {}
    unmappable = 0
    for row in records:
        payload = row.payload if isinstance(row.payload, dict) else {}
        identity_unavailable = payload.get("assignee_identity_unavailable") is True
        identity_hashes = payload.get("assignee_provider_identity_hashes")
        identity_names = payload.get("assignee_names")
        if isinstance(identity_hashes, list):
            invalid_count = 0
            for identity_index, identity_hash in enumerate(identity_hashes):
                if not isinstance(identity_hash, str) or re.fullmatch(r"[0-9a-f]{64}", identity_hash) is None:
                    invalid_count += 1
                    continue
                if identity_hash in matched_provider_hashes and identity_hash not in mappings_by_hash:
                    continue
                display_name = (
                    identity_names[identity_index]
                    if isinstance(identity_names, list) and identity_index < len(identity_names)
                    else "Provider assignee"
                )
                group = groups.setdefault(identity_hash, {
                    "source_record_id": row.id,
                    "identity_index": identity_index,
                    "display_name": str(display_name or "Provider assignee")[:255],
                    "record_count": 0,
                    "record_types": set(),
                    "_record_ids": set(),
                })
                record_id = str(getattr(row, "id", ""))
                if record_id not in group["_record_ids"]:
                    group["_record_ids"].add(record_id)
                    group["record_count"] += 1
                    group["record_types"].add("Test Case" if row.object_type == "test_case" else "Work item")
            if identity_unavailable and invalid_count == 0:
                invalid_count = 1
            unmappable += invalid_count
            continue

        if not payload.get("assignee"):
            if identity_unavailable:
                unmappable += 1
            continue
        email_hash = payload.get("assignee_identity_hash")
        if isinstance(email_hash, str) and len(members_by_email.get(email_hash, set())) > 1:
            unmappable += 1
        identity_hash = payload.get("assignee_provider_identity_hash")
        if not isinstance(identity_hash, str) or re.fullmatch(r"[0-9a-f]{64}", identity_hash) is None:
            if isinstance(email_hash, str) and email_hash in member_email_hashes:
                continue
            unmappable += 1
            continue
        if identity_hash in matched_provider_hashes and identity_hash not in mappings_by_hash:
            continue
        group = groups.setdefault(identity_hash, {
            "source_record_id": row.id,
            "identity_index": 0,
            "display_name": str(payload.get("assignee") or "Provider assignee")[:255],
            "record_count": 0,
            "record_types": set(),
            "_record_ids": set(),
        })
        record_id = str(getattr(row, "id", ""))
        if record_id not in group["_record_ids"]:
            group["_record_ids"].add(record_id)
            group["record_count"] += 1
            group["record_types"].add("Test Case" if row.object_type == "test_case" else "Work item")
    members_by_id = {user.id: (user, role) for user, role in member_rows}
    candidates = []
    for identity_hash, group in groups.items():
        mapping = mappings_by_hash.get(identity_hash)
        mapped_member = members_by_id.get(mapping.user_id) if mapping else None
        record_types = sorted(group.pop("record_types", set()))
        group.pop("_record_ids", None)
        candidates.append({
            **group,
            "record_types": record_types,
            "mapping_id": mapping.id if mapping else None,
            "mapped_user_id": mapping.user_id if mapping else None,
            "mapped_user_name": mapped_member[0].display_name if mapped_member else ("Inactive or removed member" if mapping else None),
            "automatic_email_match": identity_hash in matched_provider_hashes,
        })
    candidates.sort(key=lambda item: str(item["display_name"]).casefold())
    members = [
        {"id": user.id, "display_name": user.display_name, "role": str(role or "Stakeholder")}
        for user, role in member_rows
    ]
    return candidates, unmappable, members


def _resource_dict(resource: IntegrationResource) -> dict[str, Any]:
    return {
        "id": resource.id,
        "resource_type": resource.resource_type,
        "external_id": resource.external_id,
        "name": resource.name,
        "url": resource.url,
        "selected": resource.selected,
        "metadata": resource.metadata_json or {},
    }


def _connection_dict(db: Session, connection: IntegrationConnection) -> dict[str, Any]:
    resources = db.scalars(select(IntegrationResource).where(
        IntegrationResource.connection_id == connection.id,
    ).order_by(IntegrationResource.resource_type, IntegrationResource.name)).all()
    latest_sync = db.scalar(select(IntegrationSyncRun).where(
        IntegrationSyncRun.connection_id == connection.id,
    ).order_by(IntegrationSyncRun.started_at.desc()).limit(1))
    connection_status = connection.status
    last_error_code = connection.last_error_code
    if connection.status == "connected" and hasattr(connection, "auth_type"):
        unavailable_reason = connection_unavailable_reason(
            connection.provider,
            getattr(connection, "auth_type", None),
            connection.settings if isinstance(connection.settings, dict) else {},
        )
        if unavailable_reason:
            connection_status = "error"
            last_error_code = unavailable_reason
    return {
        "id": connection.id,
        "provider": connection.provider,
        "account_id": connection.external_account_id,
        "account_name": connection.external_account_name,
        "auth_type": connection.auth_type,
        "access_mode": "read_only",
        "settings": connection.settings or {},
        "status": connection_status,
        "last_verified_at": connection.last_verified_at.isoformat() if connection.last_verified_at else None,
        "last_sync_at": connection.last_sync_at.isoformat() if connection.last_sync_at else None,
        "last_error_code": last_error_code,
        "latest_sync": {
            "id": latest_sync.id,
            "status": latest_sync.status,
            "records_seen": latest_sync.records_seen,
            "records_saved": latest_sync.records_saved,
            "error_code": latest_sync.error_code,
            "started_at": latest_sync.started_at.isoformat() if latest_sync.started_at else None,
            "completed_at": latest_sync.completed_at.isoformat() if latest_sync.completed_at else None,
        } if latest_sync else None,
        "resources": [_resource_dict(resource) for resource in resources],
    }


def _require_usable_integration_connection(connection: IntegrationConnection) -> None:
    reason = connection_unavailable_reason(
        connection.provider,
        connection.auth_type,
        connection.settings if isinstance(connection.settings, dict) else {},
    )
    if reason == "integration_auth_method_unsupported":
        raise HTTPException(
            status_code=409,
            detail={
                "code": reason,
                "message": "This saved connection uses an older sign-in method. Disconnect it and reconnect with EngOS-managed sign-in when available.",
            },
        )
    if reason:
        raise HTTPException(
            status_code=503,
            detail={
                "code": reason,
                "message": "EngOS-managed sign-in is not currently available for this integration. No customer credentials are accepted.",
            },
        )


def _evidence_link_dict(
    link: EvidenceRequirementLink,
    artifact: EvidenceArtifact,
    requirement: Requirement,
    criterion: AcceptanceCriterion | None,
    *,
    duplicate: bool = False,
) -> dict[str, Any]:
    result = {
        "id": link.id,
        "requirement_id": requirement.id,
        "requirement_title": requirement.title,
        "acceptance_criterion_id": criterion.id if criterion else None,
        "acceptance_criterion_text": criterion.text if criterion else None,
        "relation_type": link.relation_type,
        "created_at": link.created_at.isoformat() if link.created_at else None,
        "review": None,
    }
    if link.review_decision:
        current_fingerprint = evidence_link_fingerprint(artifact, requirement, criterion, link)
        is_current = link.review_fingerprint == current_fingerprint
        result["review"] = {
            "decision": link.review_decision,
            "is_current": is_current,
            "stale": not is_current,
            "reviewed_at": link.reviewed_at.isoformat() if link.reviewed_at else None,
        }
    if duplicate:
        result["duplicate"] = True
    return result


def _evidence_links_by_artifact_ids(
    db: Session,
    project_id: str,
    artifact_ids: list[str],
) -> dict[str, list[dict[str, Any]]]:
    if not artifact_ids:
        return {}
    rows = db.execute(
        select(EvidenceRequirementLink, EvidenceArtifact, Requirement, AcceptanceCriterion)
        .join(EvidenceArtifact, EvidenceArtifact.id == EvidenceRequirementLink.evidence_artifact_id)
        .join(Requirement, Requirement.id == EvidenceRequirementLink.requirement_id)
        .outerjoin(
            AcceptanceCriterion,
            and_(
                AcceptanceCriterion.id == EvidenceRequirementLink.acceptance_criterion_id,
                AcceptanceCriterion.requirement_id == EvidenceRequirementLink.requirement_id,
            ),
        )
        .where(
            EvidenceRequirementLink.project_id == project_id,
            EvidenceArtifact.project_id == project_id,
            Requirement.project_id == project_id,
            EvidenceRequirementLink.evidence_artifact_id.in_(artifact_ids),
        )
        .order_by(EvidenceRequirementLink.created_at.desc(), EvidenceRequirementLink.id)
    ).all()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for link, artifact, requirement, criterion in rows:
        grouped.setdefault(link.evidence_artifact_id, []).append(
            _evidence_link_dict(link, artifact, requirement, criterion)
        )
    return grouped


def _evidence_dict(
    artifact: EvidenceArtifact,
    *,
    duplicate: bool = False,
    links: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": artifact.id,
        "format": artifact.artifact_format,
        "kind": artifact.kind,
        "filename": artifact.file_name,
        "sha256": artifact.sha256,
        "byte_size": artifact.byte_size,
        "summary": artifact.summary_json or {},
        "created_at": artifact.created_at.isoformat() if artifact.created_at else None,
        "duplicate": duplicate,
        "links": links or [],
    }


def _provider_evidence_link_dict(
    link: ProviderEvidenceLink,
    source_record: SourceRecord,
    requirement: Requirement,
    criterion: AcceptanceCriterion | None,
    *,
    source_current: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": link.id,
        "requirement_id": requirement.id,
        "requirement_title": requirement.title,
        "acceptance_criterion_id": criterion.id if criterion else None,
        "acceptance_criterion_text": criterion.text if criterion else None,
        "relation_type": link.relation_type,
        "created_at": link.created_at.isoformat() if link.created_at else None,
        "source_current": source_current,
        "review": None,
    }
    if link.review_decision:
        current_fingerprint = provider_evidence_link_fingerprint(source_record, requirement, criterion, link)
        is_current = source_current and link.review_fingerprint == current_fingerprint
        result["review"] = {
            "decision": link.review_decision,
            "is_current": is_current,
            "stale": not is_current,
            "reviewed_at": link.reviewed_at.isoformat() if link.reviewed_at else None,
        }
    return result


def _upsert_resources(db: Session, connection: IntegrationConnection, discovered: tuple[Any, ...]) -> None:
    now = datetime.now(timezone.utc)
    for item in discovered:
        resource = db.scalar(select(IntegrationResource).where(
            IntegrationResource.connection_id == connection.id,
            IntegrationResource.resource_type == item.resource_type,
            IntegrationResource.external_id == item.external_id,
        ))
        if resource is None:
            resource = IntegrationResource(
                connection_id=connection.id,
                resource_type=item.resource_type,
                external_id=item.external_id[:255],
                name=item.name[:255],
                url=item.url,
                selected=False,
            )
            db.add(resource)
        else:
            resource.name = item.name[:255]
            resource.url = item.url
        metadata = dict(item.metadata or {})
        existing_metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
        for mapping_key in (
            "_engos_workflow_phase_mapping",
            "_engos_velocity_effort_field",
            "_engos_regression_suite_ids",
            DEFECT_TYPE_ALIASES_METADATA_KEY,
            DEFECT_LABEL_ALIASES_METADATA_KEY,
            TEST_CASE_TYPE_ALIASES_METADATA_KEY,
            INCIDENT_TYPE_ALIASES_METADATA_KEY,
            INCIDENT_LIFECYCLE_STATE_MAPPING_METADATA_KEY,
            INCIDENT_SERVICE_FIELD_METADATA_KEY,
            POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY,
            STORY_TYPE_ALIASES_METADATA_KEY,
            PROMETHEUS_SERVICE_LABEL_METADATA_KEY,
            PROMETHEUS_QUERY_MAPPING_METADATA_KEY,
            PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY,
            PROMETHEUS_UTILIZATION_TARGET_PERCENT_METADATA_KEY,
            GITHUB_HOTFIX_TASKS_METADATA_KEY,
            GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY,
        ):
            existing_mapping = existing_metadata.get(mapping_key)
            if existing_mapping is not None:
                metadata[mapping_key] = existing_mapping
        resource.metadata_json = metadata
        resource.discovered_at = now


@router.get("/integration-catalog")
def get_integration_catalog(
    project_id: str | None = None,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    providers = public_catalog()
    if not project_id:
        return {"providers": providers}

    _project_access(db, principal, project_id)
    connections = db.scalars(select(IntegrationConnection).where(
        IntegrationConnection.project_id == project_id,
        IntegrationConnection.status != "disconnected",
    )).all()
    connections_by_provider: dict[str, list[IntegrationConnection]] = {}
    for connection in connections:
        connections_by_provider.setdefault(connection.provider, []).append(connection)

    for provider in providers:
        provider_id = str(provider["id"])
        matches = connections_by_provider.get(provider_id, [])
        usable_connections = [
            connection
            for connection in matches
            if connection.status == "connected"
            and connection_unavailable_reason(
                provider_id,
                getattr(connection, "auth_type", None),
                getattr(connection, "settings", None) if isinstance(getattr(connection, "settings", None), dict) else {},
            ) is None
        ]
        requires_attention = any(connection.status == "error" for connection in matches) or any(
            connection.status == "connected" and connection not in usable_connections
            for connection in matches
        )
        if provider["connect_available"] and usable_connections:
            provider["status"] = "connected"
        elif provider["connect_available"] and requires_attention:
            provider["status"] = "reconnect_required"
        elif provider["connect_available"]:
            provider["status"] = "ready_to_connect"
        else:
            provider["status"] = "unavailable"
        provider["connection_count"] = len(matches)
    return {"providers": providers}


@router.post('/cards/review-queue')
def review_queue_page(
    payload: ReviewQueuePageInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.project_id:
        user, project, _ = _project_access(db, principal, payload.project_id)
        if payload.workspace_id and payload.workspace_id != project.workspace_id:
            raise HTTPException(status_code=404, detail='Workspace not found.')
        workspace_id = str(project.workspace_id)
        scope_id = None
    elif payload.workspace_id:
        user = ensure_user(db, principal)
        workspace = db.get(Workspace, payload.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail='Workspace not found.')
        _member_for_workspace(db, user, workspace.id)
        workspace_id = str(workspace.id)
        scope_id = workspace_id
        project = SimpleNamespace(id=workspace_id, workspace_id=workspace_id, configuration={})
    else:
        raise HTTPException(status_code=422, detail='Select a project or workspace.')
    card = _metric_value(db, project, payload.title, [], principal_email=principal.email if principal.email_verified else None,
                         workspace_scope_id=scope_id, principal_user_id=user.id,
                         review_page=(payload.offset, payload.limit))
    page = card.get('review_page')
    if page is None:
        return {'available': False, 'project_id': payload.project_id, 'workspace_id': workspace_id,
                'reason': card.get('description') or 'Review inventory unavailable.'}
    if payload.revision and payload.revision != page['revision']:
        raise HTTPException(status_code=409, detail='The review inventory changed. Refresh the queue to start again.')
    return {'available': True, 'project_id': payload.project_id, 'workspace_id': workspace_id,
            **page, 'items': card['review_items']}


@router.post('/cards/my-story-items')
def assigned_work_item_page(
    payload: AssignedWorkItemPageInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.offset and not payload.revision:
        raise HTTPException(status_code=422, detail='Refresh the list before requesting another page.')
    if payload.project_id:
        user, project, _ = _project_access(db, principal, payload.project_id)
        if payload.workspace_id and payload.workspace_id != project.workspace_id:
            raise HTTPException(status_code=404, detail='Workspace not found.')
        workspace_id, scope_id = str(project.workspace_id), None
        rows = _live_source_rows(db, project.id)
    elif payload.workspace_id:
        user = ensure_user(db, principal)
        workspace = db.get(Workspace, payload.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail='Workspace not found.')
        _member_for_workspace(db, user, workspace.id)
        workspace_id = scope_id = str(workspace.id)
        project = SimpleNamespace(id=workspace_id, workspace_id=workspace_id, configuration={})
        rows = _live_workspace_source_rows(db, workspace.id)
    else:
        raise HTTPException(status_code=422, detail='Select a project or workspace.')
    card = _metric_value(db, project, 'My Story', rows,
                         principal_email=principal.email if principal.email_verified else None,
                         workspace_scope_id=scope_id, principal_user_id=user.id,
                         assigned_page=(payload.offset, payload.limit))
    page = card.get('assigned_page')
    if page is None:
        return {'available': False, 'project_id': payload.project_id, 'workspace_id': workspace_id,
                'reason': card.get('description') or 'Assigned work items are unavailable.'}
    if payload.revision and payload.revision != page['revision']:
        raise HTTPException(status_code=409, detail='The assigned work-item inventory changed. Refresh the list to start again.')
    return {'available': True, 'project_id': payload.project_id, 'workspace_id': workspace_id, **page}


def _story_item_url(row: SourceRecord, resource: IntegrationResource, connection: IntegrationConnection) -> str | None:
    """Link only to this item in its selected provider site and project."""
    if str(row.resource_id) != str(resource.id) or str(row.connection_id) != str(connection.id):
        return None
    data = row.payload if isinstance(row.payload, dict) else {}
    if data.get('source') == 'gitlab':
        return _gitlab_story_item_url(row, resource, connection)
    url = _trusted_work_item_url(row)
    if not url:
        return None
    provider = (row.payload or {}).get('source') if isinstance(row.payload, dict) else None
    settings = connection.settings if isinstance(connection.settings, dict) else {}
    metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
    try:
        actual = urlsplit(url)
        base = urlsplit(str(settings.get('base_url' if provider == 'jira' else 'organization_url') or ''))
        if (base.scheme != 'https' or not base.hostname or base.username or base.password or base.query or base.fragment
            or base.port not in (None, 443) or actual.hostname.casefold() != base.hostname.casefold()):
            return None
        base_path = unquote(base.path).rstrip('/')
        actual_path = unquote(actual.path).rstrip('/')
        if '\\' in base_path or '//' in base_path or any(part in {'.', '..'} for part in base_path.split('/')):
            return None
        if provider == 'jira' and connection.provider == 'jira':
            key = str(metadata.get('key') or metadata.get('project_key') or '')
            if base_path or not key or str(row.external_id).split('-', 1)[0].casefold() != key.casefold():
                return None
        elif provider == 'azure_devops' and connection.provider == 'azure_devops':
            project_names = {name.casefold() for name in (str(resource.external_id or ''), str(resource.name or ''))
                             if name and '/' not in name and '\\' not in name and name not in {'.', '..'}}
            expected_paths = {f"{base_path}/{name}/_workitems/edit/{row.external_id}".casefold() for name in project_names if name}
            if actual_path.casefold() not in expected_paths:
                return None
        else:
            return None
    except (ValueError, AttributeError):
        return None
    return url


def _gitlab_story_item_url(row: SourceRecord, resource: IntegrationResource, connection: IntegrationConnection) -> str | None:
    """Only expose a GitLab.com issue URL bound to its selected project and IID."""
    data = row.payload if isinstance(row.payload, dict) else {}
    iid = data.get('issue_iid')
    if (connection.provider != 'gitlab_ci' or resource.resource_type != 'gitlab_project'
        or not isinstance(iid, str) or not re.fullmatch(r'[1-9][0-9]{0,19}', iid)
        or data.get('issue_project_id') != str(resource.external_id)):
        return None
    try:
        settings = connection.settings if isinstance(connection.settings, dict) else {}
        base = urlsplit(str(settings.get('base_url') or 'https://gitlab.com'))
        project = urlsplit(str(resource.url or ''))
        actual = urlsplit(str(row.external_url or ''))
        for parsed in (base, project, actual):
            if (parsed.scheme != 'https' or parsed.hostname != 'gitlab.com' or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.query or parsed.fragment):
                return None
        if base.path not in ('', '/'):
            return None
        project_path = unquote(project.path).rstrip('/')
        name = str(resource.name or '').strip('/')
        parts = name.split('/')
        if (len(parts) < 2 or any(not re.fullmatch(r'[A-Za-z0-9_.-]+', part) or part in {'.', '..'} for part in parts)
            or project_path.casefold() != ('/' + name).casefold()):
            return None
        actual_path = unquote(actual.path).rstrip('/')
        if actual_path.casefold() not in {f'{project_path}/-/issues/{iid}'.casefold(),
                                         f'{project_path}/-/work_items/{iid}'.casefold()}:
            return None
    except (ValueError, AttributeError):
        return None
    return str(row.external_url)


def _story_inbox_inventory(db: Session, project: Project, rows: list[SourceRecord], scope_id: str | None):
    inventory, error, _ = _current_work_item_inventory(db, project, rows, workspace_scope_id=scope_id)
    if error:
        return [], {}, '', error
    classifications = [_is_open_work_item(row) for row in inventory]
    if any(value is None for value in classifications):
        return [], {}, '', 'A current work item has no workflow state, so EngOS cannot determine whether it belongs in this inbox.'
    opened = [row for row, is_open in zip(inventory, classifications) if is_open]
    names = dict(db.execute(select(Project.id, Project.name).where(Project.id.in_({str(row.project_id) for row in opened}))).all()) if opened else {}
    resources = {str(resource.id): (resource, connection) for resource, connection in db.execute(
        select(IntegrationResource, IntegrationConnection).join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(IntegrationResource.id.in_({str(row.resource_id) for row in opened}))
    ).all()} if opened else {}
    items = []
    for row in opened:
        data = row.payload if isinstance(row.payload, dict) else {}
        selected = resources.get(str(row.resource_id))
        url = _story_item_url(row, *selected) if selected else None
        gitlab_link = data.get('source') == 'gitlab' and url is not None
        items.append({'id': str(row.id), 'project_id': str(row.project_id),
                      'project_name': str(names.get(row.project_id) or 'Project')[:160],
                      'key': f"#{data['issue_iid']}" if gitlab_link else str(row.external_id or '')[:80],
                      'title': str(row.title or 'Untitled work item')[:300],
                      'status': str(data.get('status') or data.get('state') or 'N/A')[:100],
                      'provider': str(data.get('source') or 'unknown')[:40],
                      'url': url, 'issue_iid': data['issue_iid'] if gitlab_link else None,
                      'project_url': selected[0].url if gitlab_link else None})
    items.sort(key=lambda item: (item['project_id'], item['key'], item['id']))
    records = {str(row.id): row for row in opened}
    fingerprints = {str(row.id): hashlib.sha256(json.dumps((row.payload or {}).get('description'), sort_keys=True, ensure_ascii=False).encode()).hexdigest() for row in opened}
    revision = hashlib.sha256(json.dumps({'items': items, 'descriptions': fingerprints}, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return items, records, revision, None


@router.post('/cards/story-inbox-items')
def story_inbox_page(
    payload: AssignedWorkItemPageInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Page the same complete, selected open work-item inventory counted by Story Inbox."""
    if payload.offset and not payload.revision:
        raise HTTPException(status_code=422, detail='Refresh the list before requesting another page.')
    if payload.project_id:
        _, project, _ = _project_access(db, principal, payload.project_id)
        if payload.workspace_id and payload.workspace_id != project.workspace_id:
            raise HTTPException(status_code=404, detail='Workspace not found.')
        workspace_id, scope_id = str(project.workspace_id), None
        rows = _live_source_rows(db, project.id)
    elif payload.workspace_id:
        user = ensure_user(db, principal)
        workspace = db.get(Workspace, payload.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail='Workspace not found.')
        _member_for_workspace(db, user, workspace.id)
        workspace_id = scope_id = str(workspace.id)
        project = SimpleNamespace(id=workspace_id, workspace_id=workspace_id, configuration={})
        rows = _live_workspace_source_rows(db, workspace.id)
    else:
        raise HTTPException(status_code=422, detail='Select a project or workspace.')
    items, _, revision, error = _story_inbox_inventory(db, project, rows, scope_id)
    if error:
        return {'available': False, 'project_id': payload.project_id, 'workspace_id': workspace_id, 'reason': error}
    if payload.revision and payload.revision != revision:
        raise HTTPException(status_code=409, detail='The work-item inventory changed. Refresh the list to start again.')
    return {'available': True, 'project_id': payload.project_id, 'workspace_id': workspace_id,
            'offset': payload.offset, 'limit': payload.limit, 'total': len(items), 'revision': revision,
            'items': items[payload.offset:payload.offset + payload.limit]}


@router.post('/cards/story-inbox-item-draft')
def story_inbox_item_draft(payload: StoryInboxDraftInput, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return one current selected item's text for an explicitly reviewed RI copy."""
    _, project, _ = _project_access(db, principal, payload.project_id)
    if payload.workspace_id and payload.workspace_id != project.workspace_id:
        raise HTTPException(status_code=404, detail='Workspace not found.')
    items, records, revision, error = _story_inbox_inventory(db, project, _live_source_rows(db, project.id), None)
    if error:
        raise HTTPException(status_code=409, detail=error)
    if revision != payload.revision:
        raise HTTPException(status_code=409, detail='The work-item inventory changed. Refresh the list before creating a draft.')
    row = records.get(payload.source_record_id)
    if row is None or str(row.project_id) != str(project.id):
        raise HTTPException(status_code=404, detail='The selected work item is not in the current project inventory.')
    description = (row.payload or {}).get('description')
    return {'project_id': str(project.id), 'workspace_id': str(project.workspace_id), 'source_record_id': str(row.id),
            'key': next(item['key'] for item in items if item['id'] == str(row.id)), 'title': str(row.title or '')[:300],
            'description': description[:12000] if isinstance(description, str) else '',
            'description_available': isinstance(description, str) and bool(description.strip()),
            'description_truncated': isinstance(description, str) and len(description) > 12000}


@router.post('/cards/github-pull-request-ci')
def github_pull_request_ci(
    payload: GitHubPullRequestCIInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read current head checks for an authorized, selected GitHub pull request."""
    _, project, _ = _project_access(db, principal, payload.project_id)

    def selected_item() -> tuple[SourceRecord, str]:
        records, reason, _ = _current_github_pull_request_inventory(db, project)
        if reason:
            raise HTTPException(status_code=409, detail=reason)
        matches = [(record, repository) for record, _, repository, _ in records
                   if str(record.id) == payload.source_record_id
                   and isinstance(record.payload, dict)
                   and record.payload.get('state') == 'open' and not record.payload.get('merged_at')]
        if len(matches) != 1:
            raise HTTPException(status_code=404, detail='The pull request is not in the selected current inventory.')
        return matches[0]

    record, repository = selected_item()
    number = record.payload.get('number')
    connection = db.get(IntegrationConnection, record.connection_id)
    if type(number) is not int or number < 1 or connection is None or connection.auth_type != 'github_app':
        raise HTTPException(status_code=409, detail='Reconnect this GitHub App and sync the repository to review its checks.')
    connection_id, resource_id = str(record.connection_id), str(record.resource_id)
    try:
        credentials = json.loads(decrypt_credentials(connection.credential_ciphertext))
        if not isinstance(credentials, dict) or credentials.get('auth_type') != 'github_app':
            raise ValueError('Invalid GitHub App credentials')
        scoped = credentials_for_selected_repositories(credentials, [repository])
        token = scoped.get('personal_access_token')
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False,
                          headers={'User-Agent': 'EngOS-Integration/1.0'}) as client:
            result = read_pull_request_ci(client, repository, number, token)
    except (GitHubAppError, GitHubPullRequestCIError, ValueError, TypeError, KeyError):
        raise HTTPException(status_code=503, detail='GitHub pull-request checks are unavailable or changed. Refresh the queue and retry.') from None

    # Access, selection and inventory may change while the provider request is in flight.
    db.expire_all()
    _project_access(db, principal, payload.project_id)
    current, current_repository = selected_item()
    if (str(current.connection_id) != connection_id or str(current.resource_id) != resource_id
            or current_repository != repository or current.payload.get('number') != number):
        raise HTTPException(status_code=409, detail='The selected pull request changed. Refresh the queue and retry.')
    return {'provider': 'github', 'project_id': payload.project_id, 'source_record_id': payload.source_record_id, **result}


@router.post('/cards/azure-pull-request-evidence')
def azure_pull_request_evidence(
    payload: AzurePullRequestEvidenceInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read selected Azure DevOps PR policies without granting write access."""
    _, project, _ = _project_access(db, principal, payload.project_id)

    def selected_item() -> tuple[SourceRecord, str]:
        records, reason, _ = _current_azure_devops_pull_request_inventory(db, project)
        if reason:
            raise HTTPException(status_code=409, detail=reason)
        matches = [(record, provider_project) for record, _, provider_project, _ in records
                   if str(record.id) == payload.source_record_id and isinstance(record.payload, dict)
                   and record.payload.get('state') == 'active']
        if len(matches) != 1:
            raise HTTPException(status_code=404, detail='The pull request is not in the selected current inventory.')
        return matches[0]

    record, provider_project = selected_item()
    number = record.payload.get('pull_request_id')
    repository_id = record.payload.get('repository_id')
    repository_name = record.payload.get('repository_name')
    connection_id, resource_id = str(record.connection_id), str(record.resource_id)
    connection = db.scalar(select(IntegrationConnection).where(IntegrationConnection.id == connection_id)
                           .with_for_update().execution_options(populate_existing=True))
    if (type(number) is not int or number < 1 or not isinstance(repository_id, str) or not isinstance(repository_name, str)
            or connection is None or connection.status != 'connected' or connection.provider != 'azure_devops'
            or connection.auth_type != 'oauth_authorization_code'):
        raise HTTPException(status_code=409, detail='Reconnect Azure DevOps and sync this project to review pull-request evidence.')
    try:
        credentials = json.loads(decrypt_credentials(connection.credential_ciphertext))
        if not isinstance(credentials, dict):
            raise ValueError('Invalid OAuth credentials')
        refreshed = refresh_credentials('azure_devops', credentials)
        if refreshed != credentials:
            connection.credential_ciphertext = encrypt_credentials(json.dumps(refreshed, separators=(',', ':')))
        db.commit()  # Release the refresh lock before provider reads.
        _project_access(db, principal, payload.project_id)
        current, current_project = selected_item()
        if (str(current.connection_id) != connection_id or str(current.resource_id) != resource_id
                or current_project != provider_project or current.payload.get('repository_id') != repository_id
                or current.payload.get('pull_request_id') != number):
            raise HTTPException(status_code=409, detail='The selected pull request changed. Refresh the queue and retry.')
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0), follow_redirects=False,
                          headers={'User-Agent': 'EngOS-Integration/1.0'}) as client:
            result = read_azure_pull_request_evidence(client, refreshed.get('organization_url', ''), provider_project,
                                                      repository_id, number, refreshed.get('access_token', ''))
    except (OAuthProviderError, AzurePullRequestEvidenceError, ValueError, TypeError, KeyError):
        db.rollback()
        raise HTTPException(status_code=503, detail='Azure DevOps pull-request evidence is unavailable or changed. Reconnect or refresh and retry.') from None
    db.expire_all()
    _project_access(db, principal, payload.project_id)
    current, current_project = selected_item()
    if (str(current.connection_id) != connection_id or str(current.resource_id) != resource_id
            or current_project != provider_project or current.payload.get('repository_id') != repository_id
            or current.payload.get('pull_request_id') != number):
        raise HTTPException(status_code=409, detail='The selected pull request changed. Refresh the queue and retry.')
    return {'provider': 'azure_devops', 'project_id': payload.project_id, 'source_record_id': payload.source_record_id,
            'repository': repository_name, **result}


def _selected_sync_running(db: Session, *, project_id: str | None = None, workspace_id: str | None = None) -> bool:
    if project_id is None and workspace_id is None:
        return False
    scope = IntegrationConnection.project_id == project_id if project_id is not None else IntegrationConnection.workspace_id == workspace_id
    return db.scalar(
        select(IntegrationSyncRun.id)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationSyncRun.connection_id)
        .join(IntegrationResource, IntegrationResource.connection_id == IntegrationConnection.id)
        .where(scope, IntegrationConnection.status == "connected", IntegrationResource.selected.is_(True), IntegrationSyncRun.status.in_(("queued", "running")))
        .limit(1)
    ) is not None


@router.post("/cards/live")
def get_live_card_metrics(
    payload: LiveCardMetricsInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.role != principal.role:
        raise HTTPException(status_code=403, detail="Card role must match the signed-in role.")
    card_instances = [
        {"id": instance.id.strip(), "title": instance.title.strip()}
        for instance in payload.card_instances
    ]
    instance_ids = [instance["id"] for instance in card_instances]
    if len(instance_ids) != len(set(instance_ids)):
        raise HTTPException(status_code=422, detail="Card instance IDs must be unique within the request.")
    if any(
        not instance["id"]
        or any(ord(char) < 32 or ord(char) == 127 for char in instance["id"])
        or not instance["title"]
        or any(ord(char) < 32 or ord(char) == 127 for char in instance["title"])
        for instance in card_instances
    ):
        raise HTTPException(status_code=422, detail="Invalid card instance ID or title.")
    titles = list(dict.fromkeys([
        *(title.strip() for title in payload.card_titles),
        *(instance["title"] for instance in card_instances),
    ]))
    if not titles:
        raise HTTPException(status_code=422, detail="Provide at least one card title or card instance.")
    if len(titles) > 250:
        raise HTTPException(status_code=422, detail="A card-metrics request may contain at most 250 distinct titles.")
    if any(not title or len(title) > 160 or any(ord(char) < 32 or ord(char) == 127 for char in title) for title in titles):
        raise HTTPException(status_code=422, detail="Invalid card title.")
    project = None
    workspace = None
    user = None
    if payload.project_id:
        user, project, _ = _project_access(db, principal, payload.project_id)
        if payload.workspace_id and payload.workspace_id != project.workspace_id:
            raise HTTPException(status_code=404, detail="Workspace not found.")
    elif payload.workspace_id:
        user = ensure_user(db, principal)
        workspace = db.get(Workspace, payload.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail="Workspace not found.")
        _member_for_workspace(db, user, workspace.id)
    sync_scope = {"project_id": project.id if project else None, "workspace_id": workspace.id if workspace else None}
    sync_running_before = _selected_sync_running(db, **sync_scope)
    metric_results = live_card_metrics(
        db,
        project,
        titles,
        workspace,
        principal_email=principal.email if principal.email_verified else None,
        principal_user_id=user.id if user is not None else None,
    )
    metrics_by_title = {card["title"]: card for card in metric_results}
    instance_titles = {instance["title"] for instance in card_instances}
    cards = []
    for instance in card_instances:
        card = {**metrics_by_title[instance["title"]], "card_instance_id": instance["id"]}
        if (
            payload.view == "insights"
            and project is not None
            and instance["id"] == "fp-performance-trends"
            and normalize_title(instance["title"]) == "performance trends"
        ):
            card = engineering_performance_trends_metric_value(db, project, instance["title"])
            card["card_instance_id"] = instance["id"]
        instance_requirement = CARD_INSTANCE_DATA_REQUIREMENTS.get(instance["id"])
        provenance = card.get("provenance")
        expected_instance_title = {
            "fp-performance-trends": "performance trends",
            "talenthub-performance-trends": "performance trends",
            "release-cycle-time": "cycle time",
        }.get(instance["id"])
        if (
            instance_requirement
            and normalize_title(instance["title"]) == expected_instance_title
            and isinstance(provenance, dict)
            and provenance.get("mapping_status") != "mapped"
        ):
            card["provenance"] = {**provenance, "data_requirement": instance_requirement}
            base_description = str(card.get("description") or "").split(" Required data:", 1)[0]
            card["description"] = f"{base_description} Required data: {instance_requirement}".strip()
        if (
            payload.view == "release"
            and instance["id"] == "release-cycle-time"
            and normalize_title(instance["title"]) == "cycle time"
            and not card.get("details")
        ):
            code_to_prod_reason = str(card.get("description") or "No complete selected GitHub production deployment interval is available.")
            card["details"] = [
                {"label": "Code to Prod", "value": f"N/A · {code_to_prod_reason}"},
                {"label": "Hotfix", "value": "N/A · exact deployment task classification is not configured"},
            ]
        cards.append(card)
    cards.extend(card for card in metric_results if card["title"] not in instance_titles)
    authorized_scope = {
        "project_id": project.id if project else None,
        "workspace_id": project.workspace_id if project else workspace.id if workspace else None,
    }
    for card in cards:
        provenance = dict(card.get("provenance") or {})
        if any(provenance.get(field) not in (None, value) for field, value in authorized_scope.items()):
            raise HTTPException(status_code=500, detail="Card evidence did not match the authorized scope.")
        # Unavailable evidence needs the same scope binding as measured evidence.
        card["provenance"] = {**provenance, **authorized_scope}
    unavailable = any(str(card.get("metric", {}).get("value", "N/A")).startswith("N/A") for card in cards)
    retry_after_seconds = 10 if unavailable and (sync_running_before or _selected_sync_running(db, **sync_scope)) else None
    db.commit()
    return {
        "source": "project_live_data",
        "view": payload.view,
        "project_id": project.id if project else None,
        "workspace_id": project.workspace_id if project else workspace.id if workspace else None,
        "retry_after_seconds": retry_after_seconds,
        "cards": cards,
    }


def _validated_card_readiness_titles(titles: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in titles:
        title = value.strip()
        if not title or len(title) > 160 or any(ord(character) < 32 or ord(character) == 127 for character in title):
            raise HTTPException(status_code=422, detail="Card titles must contain 1 to 160 printable characters.")
        key = title
        if key in seen:
            continue
        seen.add(key)
        result.append(title)
    if not result:
        raise HTTPException(status_code=422, detail="At least one unique card title is required.")
    return result


def _card_readiness_report(
    project_id: str,
    titles: list[str],
    response: Response,
    user: User,
    project: Project,
    principal: Principal,
    db: Session,
) -> dict[str, Any]:
    metrics = live_card_metrics(
        db,
        project,
        titles,
        principal_email=principal.email if principal.email_verified else None,
        principal_user_id=user.id,
    )
    cards: list[dict[str, str | None]] = []
    for item in metrics:
        title = str(item.get("title") or "")[:160]
        mapped = normalize_title(title) in CARD_METRIC_RULES
        metric = item.get("metric") if isinstance(item.get("metric"), dict) else {}
        provenance = item.get("provenance") if isinstance(item.get("provenance"), dict) else {}
        raw_requirement = provenance.get("data_requirement")
        data_requirement = str(raw_requirement).strip()[:500] if isinstance(raw_requirement, str) and raw_requirement.strip() else None
        raw_value = metric.get("value")
        value = "N/A" if raw_value is None else str(raw_value).strip()
        measured = mapped and bool(value) and not value.casefold().startswith("n/a")
        reason = provenance.get("reason") or item.get("description")
        if not mapped:
            status_value = "unmapped"
            label = ""
            source = "unmapped"
            formula = ""
            reason = str(reason or "No metric calculation is registered for this UI card yet.")[:500]
        else:
            status_value = "measured" if measured else "needs_data"
            label = str(metric.get("label") or "")[:120]
            source = str(provenance.get("source") or "unmapped")[:160]
            formula = str(provenance.get("formula") or "")[:500]
            if not measured:
                reason = str(reason or "The live metric did not return a value.")[:500]
            else:
                reason = None
        cards.append({
            "title": title,
            "status": status_value,
            "mapping_status": "mapped" if mapped else "unmapped",
            "label": label,
            "source": source,
            "formula": formula,
            "reason": None if reason is None else str(reason)[:500],
            "data_requirement": data_requirement if not mapped else None,
        })

    measured_count = sum(card["status"] == "measured" for card in cards)
    needs_data_count = sum(card["status"] == "needs_data" for card in cards)
    unmapped_count = sum(card["status"] == "unmapped" for card in cards)
    response.headers["Cache-Control"] = "no-store"
    return {
        "project_id": project_id,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
        "total": len(cards),
        "measured": measured_count,
        "needs_data": needs_data_count,
        "mapped": measured_count + needs_data_count,
        "unmapped": unmapped_count,
        "cards": cards,
    }


def _require_card_readiness_admin(db: Session, principal: Principal, project_id: str) -> tuple[User, Project]:
    user, project, membership = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to view card readiness.")
    if str(membership.role or "").strip().casefold() not in CARD_READINESS_ADMINS:
        raise HTTPException(status_code=403, detail="Only a workspace Admin can view readiness for project cards.")
    return user, project


@router.get("/projects/{project_id}/card-readiness")
def get_project_card_readiness(
    project_id: str,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project = _require_card_readiness_admin(db, principal, project_id)
    return _card_readiness_report(project_id, sorted(CARD_METRIC_RULES), response, user, project, principal, db)


@router.post("/projects/{project_id}/card-readiness")
def post_project_card_readiness(
    project_id: str,
    payload: ProjectCardReadinessInput,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project = _require_card_readiness_admin(db, principal, project_id)
    titles = _validated_card_readiness_titles(payload.card_titles)
    return _card_readiness_report(project_id, titles, response, user, project, principal, db)


@router.get("/projects/{project_id}/evidence")
def list_project_evidence(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
    before: str | None = None,
) -> dict[str, Any]:
    _, project, _ = _project_access(db, principal, project_id)
    query = select(EvidenceArtifact).where(EvidenceArtifact.project_id == project.id)
    if before is not None:
        anchor = db.get(EvidenceArtifact, before) if before and len(before) <= 36 else None
        if anchor is None or anchor.project_id != project.id or anchor.workspace_id != project.workspace_id:
            raise HTTPException(status_code=404, detail="Evidence page not found. Refresh the inventory.")
        query = query.where(or_(EvidenceArtifact.created_at < anchor.created_at,
            and_(EvidenceArtifact.created_at == anchor.created_at, EvidenceArtifact.id < anchor.id)))
    artifacts = db.scalars(
        query.order_by(EvidenceArtifact.created_at.desc(), EvidenceArtifact.id.desc())
        .limit(101)
    ).all()
    artifacts_truncated = len(artifacts) > 100
    artifacts = artifacts[:100]
    links_by_artifact = _evidence_links_by_artifact_ids(db, project.id, [item.id for item in artifacts])
    sync_running_before = _selected_sync_running(db, project_id=project.id)
    current_provider_records, provider_inventories = current_provider_evidence(db, [project])
    current_by_id = {item["source_record"].id: item for item in current_provider_records}
    provider_link_rows = db.execute(
        select(ProviderEvidenceLink, SourceRecord, Requirement, AcceptanceCriterion, IntegrationConnection, IntegrationResource)
        .join(SourceRecord, SourceRecord.id == ProviderEvidenceLink.source_record_id)
        .join(Requirement, Requirement.id == ProviderEvidenceLink.requirement_id)
        .outerjoin(
            AcceptanceCriterion,
            and_(
                AcceptanceCriterion.id == ProviderEvidenceLink.acceptance_criterion_id,
                AcceptanceCriterion.requirement_id == ProviderEvidenceLink.requirement_id,
            ),
        )
        .join(IntegrationConnection, IntegrationConnection.id == SourceRecord.connection_id)
        .outerjoin(IntegrationResource, IntegrationResource.id == SourceRecord.resource_id)
        .where(
            ProviderEvidenceLink.project_id == project.id,
            ProviderEvidenceLink.workspace_id == project.workspace_id,
            SourceRecord.project_id == project.id,
            SourceRecord.workspace_id == project.workspace_id,
            Requirement.project_id == project.id,
            Requirement.workspace_id == project.workspace_id,
            SourceRecord.object_type.in_(
                (
                    "test_result", "security_finding", "github_deployment_attempt", "gitlab_deployment_attempt",
                    "pipeline_run", "pipeline_artifact",
                )
            ),
            IntegrationConnection.provider.in_(
                ("azure_pipelines", "testrail", "github", "gitlab", "github_actions", "gitlab_ci")
            ),
        )
        .order_by(ProviderEvidenceLink.created_at.desc(), ProviderEvidenceLink.id)
        .limit(20_001)
    ).all()
    links_by_provider_record: dict[str, list[dict[str, Any]]] = {}
    provider_record_views: dict[str, dict[str, Any]] = {}
    for link, source_record, requirement, criterion, connection, resource in provider_link_rows[:20_000]:
        is_current = source_record.id in current_by_id
        links_by_provider_record.setdefault(source_record.id, []).append(
            _provider_evidence_link_dict(
                link, source_record, requirement, criterion, source_current=is_current,
            )
        )
        provider_record_views[source_record.id] = {
            "id": source_record.id,
            "provider": connection.provider,
            "evidence_kind": provider_evidence_kind(source_record),
            "resource_name": resource.name if resource else connection.external_account_name,
            "title": source_record.title,
            "source_updated_at": source_record.source_updated_at.isoformat() if source_record.source_updated_at else None,
            "status": "current" if is_current else "stale",
            "reason": None if is_current else "This provider record is not present in the latest complete selected provider inventory.",
            "links": links_by_provider_record[source_record.id],
        }
    for item in current_provider_records:
        source_record = item["source_record"]
        provider_record_views[source_record.id] = {
            "id": source_record.id,
            "provider": item["provider"],
            "evidence_kind": item["evidence_kind"],
            "resource_name": item["resource_name"],
            "title": item["title"],
            "source_updated_at": item["source_updated_at"],
            "status": "current",
            "reason": None,
            "links": links_by_provider_record.get(source_record.id, []),
        }
    retry_after_seconds = 10 if any(item["status"] != "current" for item in provider_inventories) and (
        sync_running_before or _selected_sync_running(db, project_id=project.id)
    ) else None
    db.commit()
    return {
        "project_id": project.id,
        "workspace_id": project.workspace_id,
        "artifacts_truncated": artifacts_truncated,
        "artifact_next_cursor": artifacts[-1].id if artifacts_truncated else None,
        "retry_after_seconds": retry_after_seconds,
        "artifacts": [
            _evidence_dict(item, links=links_by_artifact.get(item.id, []))
            for item in artifacts
        ],
        "provider_evidence": sorted(
            provider_record_views.values(),
            key=lambda item: (item["source_updated_at"] or "", item["id"]),
            reverse=True,
        ),
        "provider_inventories": provider_inventories,
    }


@router.get("/projects/{project_id}/requirements")
def list_project_requirement_link_options(
    project_id: str,
    search: str = "",
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _, project, _ = _project_access(db, principal, project_id)
    search_text = search.strip()
    if len(search_text) > 160:
        raise HTTPException(status_code=422, detail="Search text is too long.")
    if any(ord(character) < 32 for character in search_text):
        raise HTTPException(status_code=422, detail="Search text must be printable.")
    query = select(Requirement).where(
        Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id,
    )
    if search_text:
        pattern = f"%{search_text}%"
        query = query.where(
            Requirement.title.ilike(pattern)
            | Requirement.external_key.ilike(pattern)
        )
    requirements = db.scalars(
        query.order_by(Requirement.updated_at.desc(), Requirement.id).limit(201)
    ).all()
    truncated = len(requirements) > 200
    requirements = requirements[:200]
    requirement_ids = [item.id for item in requirements]
    criteria = db.scalars(
        select(AcceptanceCriterion)
        .where(AcceptanceCriterion.requirement_id.in_(requirement_ids))
        .order_by(AcceptanceCriterion.created_at, AcceptanceCriterion.id)
        .limit(2001)
    ).all() if requirement_ids else []
    criteria_truncated = len(criteria) > 2000
    criteria = criteria[:2000]
    criteria_by_requirement: dict[str, list[dict[str, Any]]] = {}
    for item in criteria:
        criteria_by_requirement.setdefault(item.requirement_id, []).append({
            "id": item.id,
            "text": item.text,
            "status": item.status,
        })
    db.commit()
    return {
        "requirements": [
            {
                "id": item.id,
                "title": item.title,
                "external_key": item.external_key,
                "status": item.status,
                "acceptance_criteria": criteria_by_requirement.get(item.id, []),
            }
            for item in requirements
        ],
        "truncated": truncated,
        "acceptance_criteria_truncated": criteria_truncated,
    }


@router.post("/projects/{project_id}/evidence/{artifact_id}/links", status_code=status.HTTP_201_CREATED)
def create_project_evidence_link(
    project_id: str,
    artifact_id: str,
    payload: EvidenceRequirementLinkInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, _ = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to link evidence.")

    artifact = db.scalar(select(EvidenceArtifact).where(
        EvidenceArtifact.id == artifact_id,
        EvidenceArtifact.project_id == project.id,
        EvidenceArtifact.workspace_id == project.workspace_id,
    ))
    if artifact is None:
        raise HTTPException(status_code=404, detail="Evidence artifact not found.")

    requirement = db.scalar(select(Requirement).where(
        Requirement.id == payload.requirement_id,
        Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id,
    ))
    if requirement is None:
        raise HTTPException(status_code=404, detail="Requirement not found in this project.")

    criterion = None
    if payload.acceptance_criterion_id:
        criterion = db.scalar(select(AcceptanceCriterion).where(
            AcceptanceCriterion.id == payload.acceptance_criterion_id,
            AcceptanceCriterion.requirement_id == requirement.id,
        ))
        if criterion is None:
            raise HTTPException(status_code=422, detail="Acceptance criterion must belong to the selected requirement.")

    existing_query = select(EvidenceRequirementLink).where(
        EvidenceRequirementLink.evidence_artifact_id == artifact.id,
        EvidenceRequirementLink.requirement_id == requirement.id,
        EvidenceRequirementLink.relation_type == payload.relation_type,
    )
    if criterion is None:
        existing_query = existing_query.where(EvidenceRequirementLink.acceptance_criterion_id.is_(None))
    else:
        existing_query = existing_query.where(EvidenceRequirementLink.acceptance_criterion_id == criterion.id)
    existing = db.scalar(existing_query)
    if existing is not None:
        result = _evidence_link_dict(existing, artifact, requirement, criterion, duplicate=True)
        db.commit()
        return result

    artifact_link_count = db.scalar(select(func.count()).select_from(EvidenceRequirementLink).where(
        EvidenceRequirementLink.evidence_artifact_id == artifact.id,
        EvidenceRequirementLink.project_id == project.id,
    )) or 0
    if artifact_link_count >= 100:
        raise HTTPException(status_code=409, detail="An evidence artifact can have no more than 100 requirement links.")

    link = EvidenceRequirementLink(
        workspace_id=project.workspace_id,
        project_id=project.id,
        evidence_artifact_id=artifact.id,
        requirement_id=requirement.id,
        acceptance_criterion_id=criterion.id if criterion else None,
        relation_type=payload.relation_type,
        created_by=user.id,
    )
    db.add(link)
    db.flush()
    record_audit(db, user, "project.evidence_link_created", "evidence_requirement_link", link.id, {
        "project_id": project.id,
        "evidence_artifact_id": artifact.id,
        "requirement_id": requirement.id,
        "acceptance_criterion_id": criterion.id if criterion else None,
        "relation_type": link.relation_type,
    })
    db.commit()
    db.refresh(link)
    return _evidence_link_dict(link, artifact, requirement, criterion)


@router.delete("/projects/{project_id}/evidence/{artifact_id}/links/{link_id}")
def delete_project_evidence_link(
    project_id: str,
    artifact_id: str,
    link_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    user, project, _ = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to unlink evidence.")
    link = db.scalar(select(EvidenceRequirementLink).where(
        EvidenceRequirementLink.id == link_id,
        EvidenceRequirementLink.project_id == project.id,
        EvidenceRequirementLink.workspace_id == project.workspace_id,
        EvidenceRequirementLink.evidence_artifact_id == artifact_id,
    ))
    if link is None:
        raise HTTPException(status_code=404, detail="Evidence link not found.")
    record_audit(db, user, "project.evidence_link_deleted", "evidence_requirement_link", link.id, {
        "project_id": project.id,
        "evidence_artifact_id": link.evidence_artifact_id,
        "requirement_id": link.requirement_id,
        "acceptance_criterion_id": link.acceptance_criterion_id,
        "relation_type": link.relation_type,
    })
    db.delete(link)
    db.commit()
    return {"deleted": True}


@router.post("/projects/{project_id}/evidence/{artifact_id}/links/{link_id}/reviews")
def review_project_evidence_link(
    project_id: str,
    artifact_id: str,
    link_id: str,
    payload: EvidenceLinkReviewInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, membership = _project_access(db, principal, project_id)
    role = str(membership.role or "").strip().casefold()
    if not user.is_active or role not in EVIDENCE_REVIEWERS:
        raise HTTPException(status_code=403, detail="Evidence reviews require an active QA Engineer, QA Lead, or Admin workspace member.")
    if payload.decision in {"approved", "rejected"} and role not in EVIDENCE_REVIEW_APPROVERS:
        raise HTTPException(status_code=403, detail="Only a QA Lead or Admin can approve or reject evidence.")

    link = db.scalar(select(EvidenceRequirementLink).where(
        EvidenceRequirementLink.id == link_id,
        EvidenceRequirementLink.project_id == project.id,
        EvidenceRequirementLink.workspace_id == project.workspace_id,
        EvidenceRequirementLink.evidence_artifact_id == artifact_id,
    ))
    if link is None:
        raise HTTPException(status_code=404, detail="Evidence link not found.")
    artifact = db.scalar(select(EvidenceArtifact).where(
        EvidenceArtifact.id == link.evidence_artifact_id,
        EvidenceArtifact.project_id == project.id,
        EvidenceArtifact.workspace_id == project.workspace_id,
    ))
    requirement = db.scalar(select(Requirement).where(
        Requirement.id == link.requirement_id,
        Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id,
    ))
    if artifact is None or requirement is None:
        raise HTTPException(status_code=409, detail="Evidence link source records are no longer available.")
    criterion = None
    if link.acceptance_criterion_id:
        criterion = db.scalar(select(AcceptanceCriterion).where(
            AcceptanceCriterion.id == link.acceptance_criterion_id,
            AcceptanceCriterion.requirement_id == requirement.id,
        ))
        if criterion is None:
            raise HTTPException(status_code=409, detail="The linked acceptance criterion no longer belongs to this requirement.")

    fingerprint = evidence_link_fingerprint(artifact, requirement, criterion, link)
    link.review_decision = payload.decision
    link.review_fingerprint = fingerprint
    link.reviewed_by = user.id
    link.reviewed_at = datetime.now(timezone.utc)
    record_audit(db, user, "project.evidence_link_reviewed", "evidence_requirement_link", link.id, {
        "project_id": project.id,
        "evidence_artifact_id": artifact.id,
        "requirement_id": requirement.id,
        "acceptance_criterion_id": criterion.id if criterion else None,
        "decision": payload.decision,
        "evidence_fingerprint": fingerprint,
    })
    db.commit()
    db.refresh(link)
    return _evidence_link_dict(link, artifact, requirement, criterion)


@router.post("/projects/{project_id}/provider-evidence/{source_record_id}/links", status_code=status.HTTP_201_CREATED)
def create_project_provider_evidence_link(
    project_id: str,
    source_record_id: str,
    payload: EvidenceRequirementLinkInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, _ = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to link provider evidence.")
    source_record = db.scalar(select(SourceRecord).where(
        SourceRecord.id == source_record_id,
        SourceRecord.project_id == project.id,
        SourceRecord.workspace_id == project.workspace_id,
    ))
    if source_record is None:
        raise HTTPException(status_code=404, detail="Provider evidence not found.")
    evidence, _inventories = current_provider_evidence(db, [project])
    if source_record.id not in {item["source_record"].id for item in evidence}:
        raise HTTPException(status_code=409, detail="This provider evidence is no longer in a current, complete selected inventory. Refresh the source and try again.")

    requirement = db.scalar(select(Requirement).where(
        Requirement.id == payload.requirement_id,
        Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id,
    ))
    if requirement is None:
        raise HTTPException(status_code=404, detail="Requirement not found in this project.")
    criterion = None
    if payload.acceptance_criterion_id:
        criterion = db.scalar(select(AcceptanceCriterion).where(
            AcceptanceCriterion.id == payload.acceptance_criterion_id,
            AcceptanceCriterion.requirement_id == requirement.id,
        ))
        if criterion is None:
            raise HTTPException(status_code=422, detail="Acceptance criterion must belong to the selected requirement.")

    duplicate_query = select(ProviderEvidenceLink).where(
        ProviderEvidenceLink.source_record_id == source_record.id,
        ProviderEvidenceLink.requirement_id == requirement.id,
        ProviderEvidenceLink.relation_type == payload.relation_type,
    )
    if criterion is None:
        duplicate_query = duplicate_query.where(ProviderEvidenceLink.acceptance_criterion_id.is_(None))
    else:
        duplicate_query = duplicate_query.where(ProviderEvidenceLink.acceptance_criterion_id == criterion.id)
    duplicate = db.scalar(duplicate_query)
    if duplicate is not None:
        return _provider_evidence_link_dict(duplicate, source_record, requirement, criterion, source_current=True) | {"duplicate": True}

    source_link_count = int(db.scalar(select(func.count()).select_from(ProviderEvidenceLink).where(
        ProviderEvidenceLink.source_record_id == source_record.id,
        ProviderEvidenceLink.project_id == project.id,
    )) or 0)
    if source_link_count >= 100:
        raise HTTPException(status_code=409, detail="This provider run already has the maximum of 100 requirement links.")
    link = ProviderEvidenceLink(
        workspace_id=project.workspace_id,
        project_id=project.id,
        source_record_id=source_record.id,
        requirement_id=requirement.id,
        acceptance_criterion_id=criterion.id if criterion else None,
        relation_type=payload.relation_type,
        created_by=user.id,
    )
    db.add(link)
    db.flush()
    record_audit(db, user, "project.provider_evidence_link_created", "provider_evidence_link", link.id, {
        "project_id": project.id,
        "source_record_id": source_record.id,
        "requirement_id": requirement.id,
        "acceptance_criterion_id": criterion.id if criterion else None,
        "relation_type": payload.relation_type,
    })
    db.commit()
    db.refresh(link)
    return _provider_evidence_link_dict(link, source_record, requirement, criterion, source_current=True)


@router.delete("/projects/{project_id}/provider-evidence/{source_record_id}/links/{link_id}")
def delete_project_provider_evidence_link(
    project_id: str,
    source_record_id: str,
    link_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    user, project, _ = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to unlink provider evidence.")
    link = db.scalar(select(ProviderEvidenceLink).where(
        ProviderEvidenceLink.id == link_id,
        ProviderEvidenceLink.project_id == project.id,
        ProviderEvidenceLink.workspace_id == project.workspace_id,
        ProviderEvidenceLink.source_record_id == source_record_id,
    ))
    if link is None:
        raise HTTPException(status_code=404, detail="Provider evidence link not found.")
    record_audit(db, user, "project.provider_evidence_link_deleted", "provider_evidence_link", link.id, {
        "project_id": project.id,
        "source_record_id": source_record_id,
        "requirement_id": link.requirement_id,
        "acceptance_criterion_id": link.acceptance_criterion_id,
        "relation_type": link.relation_type,
    })
    db.delete(link)
    db.commit()
    return {"deleted": True}


@router.post("/projects/{project_id}/provider-evidence/{source_record_id}/links/{link_id}/reviews")
def review_project_provider_evidence_link(
    project_id: str,
    source_record_id: str,
    link_id: str,
    payload: EvidenceLinkReviewInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, membership = _project_access(db, principal, project_id)
    role = str(membership.role or "").strip().casefold()
    if not user.is_active or role not in EVIDENCE_REVIEWERS:
        raise HTTPException(status_code=403, detail="Evidence reviews require an active QA Engineer, QA Lead, or Admin workspace member.")
    if payload.decision in {"approved", "rejected"} and role not in EVIDENCE_REVIEW_APPROVERS:
        raise HTTPException(status_code=403, detail="Only a QA Lead or Admin can approve or reject evidence.")

    link = db.scalar(select(ProviderEvidenceLink).where(
        ProviderEvidenceLink.id == link_id,
        ProviderEvidenceLink.project_id == project.id,
        ProviderEvidenceLink.workspace_id == project.workspace_id,
        ProviderEvidenceLink.source_record_id == source_record_id,
    ))
    if link is None:
        raise HTTPException(status_code=404, detail="Provider evidence link not found.")
    source_record = db.scalar(select(SourceRecord).where(
        SourceRecord.id == source_record_id,
        SourceRecord.project_id == project.id,
        SourceRecord.workspace_id == project.workspace_id,
    ))
    evidence, _inventories = current_provider_evidence(db, [project])
    if source_record is None or source_record.id not in {item["source_record"].id for item in evidence}:
        raise HTTPException(status_code=409, detail="This provider evidence is no longer current or reviewable. Refresh the inventory first.")
    requirement = db.scalar(select(Requirement).where(
        Requirement.id == link.requirement_id,
        Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id,
    ))
    if requirement is None:
        raise HTTPException(status_code=409, detail="The linked requirement is no longer available.")
    criterion = None
    if link.acceptance_criterion_id:
        criterion = db.scalar(select(AcceptanceCriterion).where(
            AcceptanceCriterion.id == link.acceptance_criterion_id,
            AcceptanceCriterion.requirement_id == requirement.id,
        ))
        if criterion is None:
            raise HTTPException(status_code=409, detail="The linked acceptance criterion no longer belongs to this requirement.")

    fingerprint = provider_evidence_link_fingerprint(source_record, requirement, criterion, link)
    link.review_decision = payload.decision
    link.review_fingerprint = fingerprint
    link.reviewed_by = user.id
    link.reviewed_at = datetime.now(timezone.utc)
    record_audit(db, user, "project.provider_evidence_link_reviewed", "provider_evidence_link", link.id, {
        "project_id": project.id,
        "source_record_id": source_record.id,
        "requirement_id": requirement.id,
        "acceptance_criterion_id": criterion.id if criterion else None,
        "decision": payload.decision,
        "evidence_fingerprint": fingerprint,
    })
    db.commit()
    db.refresh(link)
    return _provider_evidence_link_dict(link, source_record, requirement, criterion, source_current=True)


@router.post("/projects/{project_id}/evidence", status_code=status.HTTP_200_OK)
async def upload_project_evidence(
    project_id: str,
    artifact_format: str = Form(...),
    file: UploadFile = File(...),
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, _ = _project_access(db, principal, project_id)
    try:
        content = await file.read(MAX_ARTIFACT_BYTES + 1)
        if len(content) > MAX_ARTIFACT_BYTES:
            raise HTTPException(status_code=413, detail="The uploaded report exceeds the 10 MiB limit.")
        try:
            parsed = parse_evidence(artifact_format, file.filename, content)
        except EvidenceParseError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
    finally:
        await file.close()

    digest = hashlib.sha256(content).hexdigest()
    existing = db.scalar(select(EvidenceArtifact).where(
        EvidenceArtifact.project_id == project.id,
        EvidenceArtifact.sha256 == digest,
    ))
    if existing is not None:
        if existing.artifact_format != parsed["format"]:
            raise HTTPException(status_code=409, detail="This file was already ingested using a different report format.")
        links_by_artifact = _evidence_links_by_artifact_ids(db, project.id, [existing.id])
        return _evidence_dict(existing, duplicate=True, links=links_by_artifact.get(existing.id, []))

    artifact_count = db.scalar(select(func.count()).select_from(EvidenceArtifact).where(
        EvidenceArtifact.project_id == project.id,
    )) or 0
    if artifact_count >= 1000:
        raise HTTPException(status_code=409, detail="This project has reached the 1,000-report evidence limit.")

    artifact = EvidenceArtifact(
        workspace_id=project.workspace_id,
        project_id=project.id,
        uploaded_by=user.id,
        artifact_format=parsed["format"],
        kind=parsed["kind"],
        file_name=parsed["filename"],
        sha256=digest,
        byte_size=parsed["byte_size"],
        summary_json=parsed["summary"],
    )
    db.add(artifact)
    db.flush()
    record_audit(db, user, "project.evidence_ingested", "evidence_artifact", artifact.id, {
        "project_id": project.id,
        "format": artifact.artifact_format,
        "kind": artifact.kind,
        "sha256": digest,
    })
    db.commit()
    db.refresh(artifact)
    return _evidence_dict(artifact)


@router.get("/onboarding/workspaces")
def list_onboarding_workspaces(
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = ensure_user(db, principal)
    rows = db.execute(
        select(Workspace, WorkspaceMembership)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
        .where(WorkspaceMembership.user_id == user.id)
        .order_by(Workspace.name)
    ).all()
    workspace_ids = [workspace.id for workspace, _ in rows]
    projects = db.scalars(
        select(Project)
        .where(Project.workspace_id.in_(workspace_ids))
        .order_by(Project.name, Project.slug)
    ).all() if workspace_ids else []
    projects_by_workspace: dict[str, list[dict[str, str]]] = {workspace_id: [] for workspace_id in workspace_ids}
    for project in projects:
        projects_by_workspace[project.workspace_id].append({
            "id": project.id,
            "name": project.name,
            "slug": project.slug,
        })
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"workspaces": [{
        "id": workspace.id,
        "name": workspace.name,
        "can_manage_projects": user.is_active and str(membership.role).strip().casefold() in WORKSPACE_PROJECT_MANAGERS,
        "projects": projects_by_workspace[workspace.id],
    } for workspace, membership in rows]}


def _configured_project_mode(project: Project) -> str | None:
    value = (project.configuration or {}).get('ingestion_mode')
    return value if isinstance(value, str) and value in PROJECT_INGESTION_MODES else None


@router.get('/workspaces/{workspace_id}/project-modes')
def get_workspace_project_modes(workspace_id: str, response: Response,
        principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user = ensure_user(db, principal)
    membership = _member_for_workspace(db, user, workspace_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail='An active workspace account is required.')
    projects = db.scalars(select(Project).where(Project.workspace_id == workspace_id).order_by(Project.name, Project.id)).all()
    response.headers['Cache-Control'] = 'no-store, private'
    return {'workspace_id': workspace_id,
        'can_manage': str(membership.role).strip().casefold() in WORKSPACE_PROJECT_MANAGERS,
        'projects': [{'id':p.id, 'name':p.name, 'slug':p.slug, 'mode':_configured_project_mode(p)} for p in projects]}


@router.patch('/projects/{project_id}/ingestion-mode')
def update_project_mode(project_id: str, payload: ProjectModeInput, response: Response,
        principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_access(db, principal, project_id)
    if not user.is_active or str(membership.role).strip().casefold() not in WORKSPACE_PROJECT_MANAGERS:
        raise HTTPException(status_code=403, detail='Only an active workspace Admin can configure project modes.')
    project = db.scalar(select(Project).where(Project.id == project.id).with_for_update().execution_options(populate_existing=True))
    previous = _configured_project_mode(project)
    if previous != payload.expected_mode:
        raise HTTPException(status_code=409, detail='The project mode changed. Refresh and review before saving again.')
    changed = previous != payload.mode
    if changed:
        configuration = dict(project.configuration or {})
        if payload.mode is None:
            configuration.pop('ingestion_mode', None)
        else:
            configuration['ingestion_mode'] = payload.mode
        project.configuration = configuration
        record_audit(db, user, 'project.ingestion_mode.updated', 'project', project.id,
            {'previous_mode':previous, 'mode':payload.mode})
        db.commit()
    response.headers['Cache-Control'] = 'no-store, private'
    return {'project_id':project.id, 'workspace_id':project.workspace_id, 'mode':payload.mode, 'updated':changed}


@router.post("/onboarding/project")
def save_onboarding_project(
    payload: OnboardingProjectInput,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = ensure_user(db, principal)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to manage projects.")
    if not payload.project_name.strip() or (not payload.workspace_id and not payload.workspace_name.strip()):
        raise HTTPException(status_code=422, detail="Workspace and project names must not be blank.")
    if payload.project_id and not payload.workspace_id:
        raise HTTPException(status_code=422, detail="An exact workspace ID is required when updating a project.")
    if payload.workspace_id:
        workspace = db.get(Workspace, payload.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail="Workspace not found.")
        membership = _member_for_workspace(db, user, workspace.id)
    else:
        workspace_slug = _slug(payload.workspace_name, 180)
        workspace = db.scalar(select(Workspace).where(Workspace.slug == workspace_slug))
        if workspace is not None:
            _member_for_workspace(db, user, workspace.id)
            raise HTTPException(status_code=409, detail="This workspace already exists. Select it by its authorized workspace ID instead of creating it by name.")
        else:
            workspace = Workspace(name=payload.workspace_name.strip(), slug=workspace_slug)
            db.add(workspace)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                raise HTTPException(status_code=409, detail="Workspace creation conflicted with another request. Refresh your workspace list before retrying.") from None
            membership = WorkspaceMembership(workspace_id=workspace.id, user_id=user.id, role='Admin')
            db.add(membership)
            record_audit(db, user, "workspace.created", "workspace", workspace.id, {"owner_role": "Admin"})
    if str(membership.role).strip().casefold() not in WORKSPACE_PROJECT_MANAGERS:
        raise HTTPException(status_code=403, detail="Only a workspace Admin can create or configure projects.")
    # Serialize project identity changes, including creates with colliding normalized names.
    db.scalar(select(Workspace).where(Workspace.id == workspace.id).with_for_update())
    project_slug = _slug(payload.project_name, 200)
    project = None
    if payload.project_id:
        project = db.scalar(select(Project).where(Project.id == payload.project_id,
            Project.workspace_id == workspace.id).with_for_update().execution_options(populate_existing=True))
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found in the selected workspace.")
    collision = db.scalar(select(Project.id).where(Project.workspace_id == workspace.id,
        (Project.slug == project_slug) | (func.lower(Project.name) == payload.project_name.strip().lower()),
        Project.id != (payload.project_id or '')).limit(1))
    if collision is not None:
        raise HTTPException(status_code=409, detail="A project with this name or route already exists. Open its settings to edit it, or choose a different name.")
    created = project is None
    if project is None:
        project = Project(
            workspace_id=workspace.id,
            name=payload.project_name.strip(),
            slug=project_slug,
            description=payload.description,
            configuration=_onboarding_configuration(payload.configuration),
        )
        db.add(project)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="Project creation conflicted with another request. Refresh your project list before retrying.") from None
        record_audit(db, user, "project.created", "project", project.id, {"workspace_id": workspace.id})
    else:
        project.name = payload.project_name.strip()
        project.description = payload.description
        project.configuration = _onboarding_configuration(payload.configuration, project)
        record_audit(db, user, "project.onboarding_updated", "project", project.id)
    db.commit()
    response.headers['Cache-Control'] = 'no-store, private'
    return {
        "created": created,
        "workspace": {"id": workspace.id, "name": workspace.name},
        "project": {"id": project.id, "name": project.name, "slug": project.slug, "description": project.description, "configuration": project.configuration},
    }


@router.get("/projects/{project_id}/kpis")
def get_project_kpis(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, _ = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to view project KPI targets.")
    return {
        "definitions": _saved_project_kpi_definitions(project),
        "sources": [
            {"id": source_id, **option}
            for source_id, option in KPI_SOURCE_OPTIONS.items()
        ],
    }


@router.put("/projects/{project_id}/kpis")
def save_project_kpis(
    project_id: str,
    payload: ProjectKPIDefinitionsInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, _ = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to manage project KPI targets.")
    definitions = _validate_project_kpi_definitions(payload.definitions)
    configuration = dict(project.configuration) if isinstance(project.configuration, dict) else {}
    configuration["kpi_definitions"] = definitions
    project.configuration = configuration
    record_audit(db, user, "project.kpi_targets_updated", "project", project.id, {
        "definition_count": len(definitions),
        "source_count": len({item["source"] for item in definitions}),
    })
    db.commit()
    return {"definitions": definitions}


def _github_return_hash(value: str | None) -> str:
    candidate = value or "#/dashboard"
    route, has_query, raw_query = candidate.partition("?")
    if (
        not route.startswith("#/")
        or route.startswith("#//")
        or len(route) > 500
        or re.search(r"[\x00-\x20\\]", route) is not None
    ):
        raise HTTPException(status_code=422, detail="The return page is invalid.")
    if has_query:
        query = parse_qs(raw_query, keep_blank_values=True)
        nonce_key = next((key for key in ("github_app_popup_nonce", "integration_oauth_nonce") if key in query), None)
        popup_nonces = query.get(nonce_key, []) if nonce_key else []
        if nonce_key:
            if (
                set(query) != {nonce_key}
                or len(popup_nonces) != 1
                or re.fullmatch(r"[A-Za-z0-9-]{16,80}", popup_nonces[0]) is None
            ):
                raise HTTPException(status_code=422, detail="The return page is invalid.")
            return f"{route}?{urlencode({nonce_key: popup_nonces[0]})}"
    return route


def _github_app_result_redirect(
    return_hash: str | None,
    result: str,
    *,
    project_id: str | None = None,
    connection_id: str | None = None,
    reason: str | None = None,
) -> RedirectResponse:
    try:
        route = _github_return_hash(return_hash)
    except HTTPException:
        route = "#/dashboard"
    query: dict[str, str] = {"github_app_status": result}
    if project_id:
        query["github_app_project_id"] = project_id
    if connection_id:
        query["github_app_connection_id"] = connection_id
    if reason:
        query["github_app_reason"] = reason
    separator = "&" if "?" in route else "?"
    return RedirectResponse(
        f"{FRONTEND_PUBLIC_URL}/{route}{separator}{urlencode(query)}",
        status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def _integration_oauth_result_redirect(
    return_hash: str | None,
    provider: str,
    result: str,
    *,
    project_id: str | None = None,
    connection_id: str | None = None,
    reason: str | None = None,
) -> RedirectResponse:
    try:
        route = _github_return_hash(return_hash)
    except HTTPException:
        route = "#/dashboard"
    query: dict[str, str] = {
        "integration_oauth_provider": provider,
        "integration_oauth_status": result,
    }
    if project_id:
        query["integration_oauth_project_id"] = project_id
    if connection_id:
        query["integration_oauth_connection_id"] = connection_id
    if reason:
        query["integration_oauth_reason"] = reason
    separator = "&" if "?" in route else "?"
    # Popup callbacks must not mount a second EngOS application. The lightweight
    # completion page relays the nonce-bound result to the original window and closes.
    popup_nonce = parse_qs(route.partition("?")[2]).get("integration_oauth_nonce")
    callback_page = "integration-oauth-complete.html" if popup_nonce else ""
    return RedirectResponse(
        f"{FRONTEND_PUBLIC_URL}/{callback_page}{route}{separator}{urlencode(query)}",
        status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def _github_app_failure_reason(error: GitHubAppError) -> str:
    return {
        "github_app_not_configured": "not_configured",
        "github_app_permissions": "permissions",
        "github_installation_not_found": "installation_unavailable",
        "github_unavailable": "unavailable",
        "github_invalid_response": "invalid_response",
        "github_repository_scope_invalid": "invalid_repository_scope",
    }.get(error.code, "failed")


@router.post("/projects/{project_id}/integrations/github-app/install")
def start_github_app_install(
    project_id: str,
    payload: GitHubAppInstallInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user, project, _ = _project_access(db, principal, project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to connect GitHub.")
    try:
        require_github_app_configuration(require_slug=True)
        create_app_jwt()
        return_hash = _github_return_hash(payload.return_hash)
    except GitHubAppError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    if not credential_encryption_ready():
        raise HTTPException(
            status_code=503,
            detail="Integration credential storage is not configured on the server.",
        )

    now = datetime.now(timezone.utc)
    state = secrets.token_urlsafe(32)
    app_slug = resolve_platform_values("github_app", {"slug": GITHUB_APP_SLUG}, db).get("slug", "")
    try:
        authorization_url = installation_authorization_url(app_slug, state, payload.account_login)
    except GitHubAppError as error:
        raise HTTPException(status_code=422 if error.code == "github_account_not_found" else 503, detail=str(error)) from None
    db.execute(delete(GitHubAppInstallAttempt).where(
        GitHubAppInstallAttempt.expires_at <= now,
    ))
    attempt = GitHubAppInstallAttempt(
        workspace_id=project.workspace_id,
        project_id=project.id,
        user_id=user.id,
        state_hash=hashlib.sha256(state.encode("utf-8")).hexdigest(),
        return_hash=return_hash,
        status="pending",
        created_at=now,
        expires_at=now + GITHUB_APP_ATTEMPT_TTL,
    )
    db.add(attempt)
    db.commit()
    return {
        "authorization_url": authorization_url,
    }


@router.post("/projects/{project_id}/integrations/github-app/cancel")
def cancel_github_app_install(
    project_id: str,
    payload: IntegrationOAuthCancelInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user, project, _ = _project_access(db, principal, project_id)
    attempt = db.scalar(select(GitHubAppInstallAttempt).where(
        GitHubAppInstallAttempt.state_hash == hashlib.sha256(payload.state.encode("utf-8")).hexdigest(),
    ).with_for_update())
    if (attempt is not None and attempt.project_id == project.id
        and attempt.workspace_id == project.workspace_id and attempt.user_id == user.id
        ):
        if attempt.status in {"pending", "processing"}:
            attempt.status = "cancelled"
            attempt.consumed_at = datetime.now(timezone.utc)
            db.commit()
        if attempt.status == "connected":
            return {"status": "connected"}
    return {"status": "cancelled"}


@router.get("/integrations/github-app/setup")
def complete_github_app_install(
    state: str | None = None,
    installation_id: str | None = None,
    setup_action: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    if not state or len(state) > 200:
        return _github_app_result_redirect(None, "error", reason="invalid_state")
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    attempt = db.scalar(select(GitHubAppInstallAttempt).where(
        GitHubAppInstallAttempt.state_hash == state_hash,
    ).with_for_update())
    now = datetime.now(timezone.utc)
    if attempt is None:
        return _github_app_result_redirect(None, "error", reason="invalid_state")
    expires_at = attempt.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if attempt.status != "pending" or attempt.consumed_at is not None:
        return _github_app_result_redirect(attempt.return_hash, "error", project_id=attempt.project_id, reason="state_used")
    if expires_at <= now:
        attempt.status = "expired"
        attempt.consumed_at = now
        db.commit()
        return _github_app_result_redirect(attempt.return_hash, "error", project_id=attempt.project_id, reason="expired")

    attempt.consumed_at = now
    attempt.status = "processing"
    db.commit()

    if setup_action == "request":
        attempt.status = "requested"
        db.commit()
        return _github_app_result_redirect(
            attempt.return_hash,
            "pending",
            project_id=attempt.project_id,
            reason="owner_approval",
        )
    if setup_action not in {"install", "update"} or not installation_id:
        attempt.status = "cancelled"
        db.commit()
        return _github_app_result_redirect(
            attempt.return_hash,
            "cancelled",
            project_id=attempt.project_id,
            reason="cancelled",
        )

    user = db.get(User, attempt.user_id)
    project = db.get(Project, attempt.project_id)
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == attempt.workspace_id,
        WorkspaceMembership.user_id == attempt.user_id,
    ))
    if (
        user is None
        or not user.is_active
        or project is None
        or project.workspace_id != attempt.workspace_id
        or membership is None
    ):
        attempt.status = "cancelled"
        db.commit()
        return _github_app_result_redirect(
            attempt.return_hash,
            "error",
            project_id=attempt.project_id,
            reason="workspace_access_changed",
        )

    try:
        require_github_app_configuration()
        verified = discover_installation(installation_id)
    except GitHubAppError as error:
        attempt.status = "failed"
        db.commit()
        return _github_app_result_redirect(
            attempt.return_hash,
            "error",
            project_id=attempt.project_id,
            reason=_github_app_failure_reason(error),
        )

    # Cancellation may arrive while GitHub discovery is in progress.
    # Mutations use project -> attempt/connection order to avoid reset/finalize deadlocks.
    db.refresh(project, with_for_update={"key_share": True})
    db.refresh(attempt, with_for_update=True)
    if attempt.status != "processing":
        return _github_app_result_redirect(attempt.return_hash, "cancelled", project_id=attempt.project_id, reason="cancelled")
    credentials = {"auth_type": "github_app", "installation_id": verified.external_id}
    encrypted_credentials = encrypt_credentials(json.dumps(credentials, separators=(",", ":")))
    now = datetime.now(timezone.utc)
    connection = db.scalar(select(IntegrationConnection).where(
        IntegrationConnection.project_id == project.id,
        IntegrationConnection.provider == "github",
        IntegrationConnection.external_account_id == verified.external_id,
    ))
    if connection is None:
        connection = IntegrationConnection(
            workspace_id=project.workspace_id,
            project_id=project.id,
            created_by=user.id,
            provider="github",
            external_account_id=verified.external_id,
            external_account_name=verified.name[:255],
            auth_type="github_app",
            credential_ciphertext=encrypted_credentials,
            settings=verified.safe_settings,
            status="connected",
            last_verified_at=now,
        )
        db.add(connection)
        db.flush()
        action = "integration.connected"
    else:
        connection.created_by = user.id
        connection.external_account_name = verified.name[:255]
        connection.auth_type = "github_app"
        connection.credential_ciphertext = encrypted_credentials
        connection.settings = verified.safe_settings
        connection.status = "connected"
        connection.last_verified_at = now
        connection.last_error_code = None
        action = "integration.reconnected"
    _upsert_resources(db, connection, verified.resources)
    record_audit(db, user, action, "integration", connection.id, {
        "provider": "github",
        "auth_type": "github_app",
        "repository_count": len(verified.resources),
    })
    attempt.status = "connected"
    db.commit()
    return _github_app_result_redirect(
        attempt.return_hash,
        "connected",
        project_id=project.id,
        connection_id=connection.id,
    )


@router.get("/projects/{project_id}/github-user-identities")
def list_github_user_identities(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, _ = _project_access(db, principal, project_id)
    connections = db.scalars(select(IntegrationConnection).where(
        IntegrationConnection.project_id == project.id,
        IntegrationConnection.provider == "github",
        IntegrationConnection.auth_type == "github_app",
        IntegrationConnection.status == "connected",
    ).order_by(IntegrationConnection.external_account_name, IntegrationConnection.id)).all()
    identities = db.scalars(select(GitHubUserIdentity).where(
        GitHubUserIdentity.user_id == user.id,
        GitHubUserIdentity.connection_id.in_([connection.id for connection in connections]),
    )).all() if connections else []
    linked = {identity.connection_id: identity for identity in identities}
    values = effective_group_values("github_app", db)
    callback = f"{FRONTEND_PUBLIC_URL}/api/integrations/github-user-oauth/callback"
    return {"configured": bool(re.fullmatch(r"[A-Za-z0-9._-]{1,128}", values.get("user_client_id", ""))
                               and values.get("user_client_secret") and credential_encryption_ready() and _valid_redirect_uri(callback)),
            "connections": [{"id": connection.id, "name": connection.external_account_name,
                             "verified": connection.id in linked,
                             "verified_at": linked[connection.id].verified_at.isoformat() if connection.id in linked else None}
                            for connection in connections]}


@router.post("/integrations/{connection_id}/github-user-oauth/start")
def start_github_user_oauth(
    connection_id: str,
    payload: GitHubAppInstallInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None or connection.provider != "github" or connection.auth_type != "github_app" or connection.status != "connected":
        raise HTTPException(status_code=404, detail="Connected GitHub App installation not found.")
    user, project, _ = _project_access(db, principal, connection.project_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required.")
    values = effective_group_values("github_app", db)
    if not values.get("user_client_id") or not values.get("user_client_secret") or not credential_encryption_ready():
        raise HTTPException(status_code=503, detail="GitHub user sign-in is not configured on this EngOS server.")
    return_hash = _github_return_hash(payload.return_hash)
    callback = f"{FRONTEND_PUBLIC_URL}/api/integrations/github-user-oauth/callback"
    verifier, challenge = new_pkce_pair()
    state = secrets.token_urlsafe(32)
    try:
        authorization_url = user_authorization_url(values["user_client_id"], callback, state, challenge)
        verifier_ciphertext = encrypt_credentials(verifier)
    except Exception:
        raise HTTPException(status_code=503, detail="GitHub user sign-in is unavailable on this EngOS server.") from None
    now = datetime.now(timezone.utc)
    db.execute(delete(IntegrationOAuthAttempt).where(
        IntegrationOAuthAttempt.provider == "github_user_identity", IntegrationOAuthAttempt.expires_at <= now,
    ))
    db.add(IntegrationOAuthAttempt(workspace_id=project.workspace_id, project_id=project.id, user_id=user.id,
        provider="github_user_identity", state_hash=hashlib.sha256(state.encode("utf-8")).hexdigest(),
        return_hash=return_hash, context_json={"connection_id": connection.id, "installation_id": connection.external_account_id},
        code_verifier_ciphertext=verifier_ciphertext, status="pending", created_at=now,
        expires_at=now + INTEGRATION_OAUTH_ATTEMPT_TTL))
    db.commit()
    return {"authorization_url": authorization_url}


@router.delete("/integrations/{connection_id}/github-user-identity")
def disconnect_github_user_identity(
    connection_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None or connection.provider != "github" or connection.status != "connected":
        raise HTTPException(status_code=404, detail="Connected GitHub App installation not found.")
    user, project, _ = _project_access(db, principal, connection.project_id)
    attempts = db.scalars(select(IntegrationOAuthAttempt).where(
        IntegrationOAuthAttempt.project_id == project.id, IntegrationOAuthAttempt.user_id == user.id,
        IntegrationOAuthAttempt.provider == "github_user_identity",
        IntegrationOAuthAttempt.status.in_(("pending", "processing")),
    )).all()
    for attempt in attempts:
        if isinstance(attempt.context_json, dict) and attempt.context_json.get("connection_id") == connection.id:
            attempt.status = "cancelled"
            attempt.consumed_at = datetime.now(timezone.utc)
            attempt.code_verifier_ciphertext = None
    db.execute(delete(GitHubUserIdentity).where(GitHubUserIdentity.connection_id == connection.id, GitHubUserIdentity.user_id == user.id))
    record_audit(db, user, "github.user_identity_disconnected", "integration", connection.id, {})
    db.commit()
    return {"status": "disconnected"}


@router.get("/integrations/github-user-oauth/callback")
def complete_github_user_oauth(
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    provider = "github_user_identity"
    if not state or len(state) > 200:
        return _integration_oauth_result_redirect(None, provider, "error", reason="invalid_state")
    attempt = db.scalar(select(IntegrationOAuthAttempt).where(
        IntegrationOAuthAttempt.state_hash == hashlib.sha256(state.encode("utf-8")).hexdigest(),
        IntegrationOAuthAttempt.provider == provider,
    ).with_for_update())
    if attempt is None:
        return _integration_oauth_result_redirect(None, provider, "error", reason="invalid_state")
    now = datetime.now(timezone.utc)
    expires_at = attempt.expires_at if attempt.expires_at.tzinfo else attempt.expires_at.replace(tzinfo=timezone.utc)
    if attempt.status != "pending" or attempt.consumed_at is not None:
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="state_used")
    if expires_at <= now or error or not code or len(code) > 8192:
        attempt.status = "expired" if expires_at <= now else "cancelled" if error else "failed"
        attempt.consumed_at = now
        attempt.code_verifier_ciphertext = None
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "cancelled" if error else "error",
            project_id=attempt.project_id, reason="expired" if expires_at <= now else "user_denied" if error else "missing_code")
    attempt.status = "processing"
    attempt.consumed_at = now
    db.commit()
    context = attempt.context_json if isinstance(attempt.context_json, dict) else {}
    try:
        values = effective_group_values("github_app", db)
        verifier = decrypt_credentials(attempt.code_verifier_ciphertext or "")
        callback = f"{FRONTEND_PUBLIC_URL}/api/integrations/github-user-oauth/callback"
        token = exchange_user_code(values.get("user_client_id", ""), values.get("user_client_secret", ""), code, callback, verifier)
        github_user_id, authorized_repository_ids = verify_user_installation(token, context.get("installation_id", ""))
        identity_hash = _github_identity_hash(github_user_id)
        if identity_hash is None:
            raise ValueError("Invalid provider identity")
    except Exception:
        logger.warning("GitHub user authorization failed during provider verification")
        attempt = db.scalar(select(IntegrationOAuthAttempt).where(IntegrationOAuthAttempt.id == attempt.id).with_for_update().execution_options(populate_existing=True))
        if attempt is None or attempt.status != "processing":
            return _integration_oauth_result_redirect(None if attempt is None else attempt.return_hash, provider, "cancelled", reason="cancelled")
        attempt.status = "failed"
        attempt.code_verifier_ciphertext = None
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="verification_failed")
    project = db.scalar(select(Project).where(Project.id == attempt.project_id).with_for_update(key_share=True).execution_options(populate_existing=True))
    connection = db.scalar(select(IntegrationConnection).where(IntegrationConnection.id == context.get("connection_id")).with_for_update().execution_options(populate_existing=True))
    attempt = db.scalar(select(IntegrationOAuthAttempt).where(IntegrationOAuthAttempt.id == attempt.id).with_for_update().execution_options(populate_existing=True))
    if attempt is None or attempt.status != "processing":
        return _integration_oauth_result_redirect(None if attempt is None else attempt.return_hash, provider, "cancelled", reason="cancelled")
    user = db.scalar(select(User).where(User.id == attempt.user_id).with_for_update().execution_options(populate_existing=True))
    membership = db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.workspace_id == attempt.workspace_id, WorkspaceMembership.user_id == attempt.user_id).with_for_update().execution_options(populate_existing=True))
    if (connection is None or connection.project_id != attempt.project_id or connection.workspace_id != attempt.workspace_id
            or connection.provider != "github" or connection.auth_type != "github_app" or connection.status != "connected"
            or connection.external_account_id != context.get("installation_id") or user is None or not user.is_active
            or project is None or project.workspace_id != attempt.workspace_id or membership is None):
        attempt.status = "cancelled"
        attempt.code_verifier_ciphertext = None
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="workspace_access_changed")
    identity = db.scalar(select(GitHubUserIdentity).where(GitHubUserIdentity.connection_id == connection.id, GitHubUserIdentity.user_id == user.id))
    if identity is None:
        identity = GitHubUserIdentity(connection_id=connection.id, user_id=user.id, provider_identity_hash=identity_hash,
                                      authorized_repository_ids=authorized_repository_ids, verified_at=now)
        db.add(identity)
    else:
        identity.provider_identity_hash = identity_hash
        identity.authorized_repository_ids = authorized_repository_ids
        identity.verified_at = now
    attempt.status = "connected"
    attempt.code_verifier_ciphertext = None
    record_audit(db, user, "github.user_identity_verified", "integration", connection.id, {})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        attempt = db.get(IntegrationOAuthAttempt, attempt.id)
        if attempt is not None:
            attempt.status = "failed"
            attempt.code_verifier_ciphertext = None
            db.commit()
        return _integration_oauth_result_redirect(None if attempt is None else attempt.return_hash, provider, "error", reason="identity_already_linked")
    return _integration_oauth_result_redirect(attempt.return_hash, provider, "connected", project_id=project.id, connection_id=connection.id)


@router.post("/projects/{project_id}/integrations/{provider}/oauth/start")
def start_integration_oauth(
    project_id: str,
    provider: str,
    payload: IntegrationOAuthStartInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user, project, _ = _project_access(db, principal, project_id)
    spec = PROVIDER_BY_ID.get(provider)
    if provider not in OAUTH_PROVIDERS or spec is None or spec.auth_type != "oauth_authorization_code":
        raise HTTPException(status_code=422, detail="This provider does not support the EngOS sign-in flow.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required to connect this provider.")
    if not credential_encryption_ready():
        raise HTTPException(status_code=503, detail="Integration credential storage is not configured on this server.")
    if sum(len(key) + len(value) for key, value in payload.context.items()) > 4096:
        raise HTTPException(status_code=413, detail="Integration connection settings exceed the allowed size.")
    allowed_fields = {field.key for field in spec.fields}
    if set(payload.context) - allowed_fields:
        raise HTTPException(status_code=422, detail="The connection contains unsupported settings.")
    missing = [field.label for field in spec.fields if field.required and not payload.context.get(field.key, "").strip()]
    if missing:
        raise HTTPException(status_code=422, detail="Complete all required connection settings.")
    try:
        context = clean_oauth_context(provider, payload.context)
        if not provider_is_configured(provider, context):
            raise OAuthProviderError("not_configured")
        return_hash = _github_return_hash(payload.return_hash)
        provider_oauth_callback_uri(provider)
        context = resolve_authorization_context(provider, context)
    except HTTPException:
        raise
    except OAuthProviderError as error:
        raise HTTPException(status_code=422 if error.code == "invalid_context" else 503, detail=(
            "The connection settings are invalid." if error.code == "invalid_context"
            else "This provider's OAuth setup is unavailable on the EngOS server."
        )) from None

    now = datetime.now(timezone.utc)
    db.execute(delete(IntegrationOAuthAttempt).where(IntegrationOAuthAttempt.expires_at <= now))
    state = secrets.token_urlsafe(32)
    verifier = None
    challenge = None
    if provider in {"microsoft_teams", "outlook", "azure_devops", "gmail", "google_meet", "figma", "posthog"}:
        verifier, challenge = new_pkce_pair()
    attempt = IntegrationOAuthAttempt(
        workspace_id=project.workspace_id,
        project_id=project.id,
        user_id=user.id,
        provider=provider,
        state_hash=hashlib.sha256(state.encode("utf-8")).hexdigest(),
        return_hash=return_hash,
        context_json=context,
        code_verifier_ciphertext=encrypt_credentials(verifier) if verifier else None,
        status="pending",
        created_at=now,
        expires_at=now + INTEGRATION_OAUTH_ATTEMPT_TTL,
    )
    try:
        authorization = provider_oauth_authorization_url(provider, state, context, challenge)
    except OAuthProviderError as error:
        raise HTTPException(status_code=422 if error.code == "invalid_context" else 503, detail="EngOS could not start provider sign-in.") from None
    db.add(attempt)
    db.commit()
    return {"authorization_url": authorization}


@router.post("/projects/{project_id}/integrations/oauth/cancel")
def cancel_integration_oauth(
    project_id: str,
    payload: IntegrationOAuthCancelInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user, project, _ = _project_access(db, principal, project_id)
    state_hash = hashlib.sha256(payload.state.encode("utf-8")).hexdigest()
    attempt = db.scalar(select(IntegrationOAuthAttempt).where(
        IntegrationOAuthAttempt.state_hash == state_hash,
    ).with_for_update())
    if (
        attempt is not None
        and attempt.project_id == project.id
        and attempt.workspace_id == project.workspace_id
        and attempt.user_id == user.id
        and attempt.status in {"pending", "processing"}
    ):
        attempt.status = "cancelled"
        attempt.consumed_at = datetime.now(timezone.utc)
        db.commit()
    return {"status": "cancelled"}


@router.get("/integrations/oauth/{provider}/callback")
def complete_integration_oauth(
    provider: str,
    state: str | None = None,
    code: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    if provider not in OAUTH_PROVIDERS or not state or len(state) > 200:
        return _integration_oauth_result_redirect(None, provider, "error", reason="invalid_state")
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    attempt = db.scalar(select(IntegrationOAuthAttempt).where(
        IntegrationOAuthAttempt.state_hash == state_hash,
    ).with_for_update())
    now = datetime.now(timezone.utc)
    if attempt is None:
        return _integration_oauth_result_redirect(None, provider, "error", reason="invalid_state")
    expires_at = attempt.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if attempt.status != "pending" or attempt.consumed_at is not None:
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="state_used")
    if expires_at <= now:
        attempt.status = "expired"
        attempt.consumed_at = now
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="expired")
    if attempt.provider != provider:
        attempt.status = "failed"
        attempt.consumed_at = now
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, attempt.provider, "error", project_id=attempt.project_id, reason="provider_mismatch")

    attempt.status = "processing"
    attempt.consumed_at = now
    db.commit()
    if error:
        attempt.status = "cancelled"
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "cancelled", project_id=attempt.project_id, reason="user_denied")
    if not code or len(code) > 8192:
        attempt.status = "failed"
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="missing_code")

    user = db.get(User, attempt.user_id)
    project = db.get(Project, attempt.project_id)
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == attempt.workspace_id,
        WorkspaceMembership.user_id == attempt.user_id,
    ))
    if (
        user is None
        or not user.is_active
        or project is None
        or project.workspace_id != attempt.workspace_id
        or membership is None
    ):
        attempt.status = "cancelled"
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="workspace_access_changed")

    oauth_stage = "authorization_code_exchange"
    try:
        verifier = decrypt_credentials(attempt.code_verifier_ciphertext) if attempt.code_verifier_ciphertext else None
        credentials = exchange_authorization_code(provider, code, attempt.context_json or {}, verifier)
        if provider == "jira":
            oauth_stage = "accessible_resource_lookup"
            sites = jira_accessible_resources(credentials.get("access_token", ""))
            if len(sites) != 1:
                raise OAuthProviderError("select_one_jira_site")
            credentials.update({
                "cloud_id": sites[0]["cloud_id"],
                "base_url": sites[0]["base_url"],
                "jira_site_name": sites[0]["name"],
            })
        oauth_stage = "provider_verification"
        verified = verify_and_discover(provider, credentials)
    except OAuthProviderError as exc:
        logger.warning(
            "Integration OAuth failed: provider=%s stage=%s reason=%s provider_error=%s category=%s response_type=%s http_status=%s",
            provider,
            oauth_stage,
            exc.code,
            exc.provider_error or "unknown",
            exc.provider_error_category or "unknown",
            exc.response_type or "unknown",
            exc.http_status or 0,
        )
        attempt.status = "failed"
        db.commit()
        return _integration_oauth_result_redirect(
            attempt.return_hash, provider, "error", project_id=attempt.project_id,
            reason=exc.code,
        )
    except ConnectorError:
        logger.warning(
            "Integration OAuth failed: provider=%s stage=%s reason=verification_failed",
            provider,
            oauth_stage,
        )
        attempt.status = "failed"
        db.commit()
        return _integration_oauth_result_redirect(
            attempt.return_hash, provider, "error", project_id=attempt.project_id,
            reason="verification_failed",
        )
    except Exception:
        logger.error(
            "Integration OAuth failed: provider=%s stage=%s reason=unexpected_failure",
            provider,
            oauth_stage,
        )
        attempt.status = "failed"
        db.commit()
        return _integration_oauth_result_redirect(
            attempt.return_hash, provider, "error", project_id=attempt.project_id,
            reason="connection_failed",
        )

    db.refresh(project, with_for_update={"key_share": True})
    attempt = db.scalar(select(IntegrationOAuthAttempt).where(
        IntegrationOAuthAttempt.id == attempt.id,
    ).with_for_update().execution_options(populate_existing=True))
    if attempt is None or attempt.status != "processing":
        return _integration_oauth_result_redirect(
            None if attempt is None else attempt.return_hash,
            provider,
            "cancelled",
            project_id=None if attempt is None else attempt.project_id,
            reason="cancelled",
        )

    if not credential_encryption_ready():
        attempt.status = "failed"
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="storage_unavailable")
    try:
        ciphertext = encrypt_credentials(json.dumps(credentials, separators=(",", ":")))
    except Exception:
        attempt.status = "failed"
        db.commit()
        return _integration_oauth_result_redirect(attempt.return_hash, provider, "error", project_id=attempt.project_id, reason="storage_unavailable")

    external_id = (credentials.get("cloud_id") or verified.external_id)[:255]
    external_name = (credentials.get("jira_site_name") or verified.name)[:255]
    connection = db.scalar(select(IntegrationConnection).where(
        IntegrationConnection.project_id == project.id,
        IntegrationConnection.provider == provider,
        IntegrationConnection.external_account_id == external_id,
    ))
    now = datetime.now(timezone.utc)
    if connection is None:
        connection = IntegrationConnection(
            workspace_id=project.workspace_id,
            project_id=project.id,
            created_by=user.id,
            provider=provider,
            external_account_id=external_id,
            external_account_name=external_name,
            auth_type="oauth_authorization_code",
            credential_ciphertext=ciphertext,
            settings=verified.safe_settings,
            status="connected",
            last_verified_at=now,
        )
        db.add(connection)
        db.flush()
        action = "integration.connected"
    else:
        connection.created_by = user.id
        connection.external_account_name = external_name
        connection.auth_type = "oauth_authorization_code"
        connection.credential_ciphertext = ciphertext
        connection.settings = verified.safe_settings
        connection.status = "connected"
        connection.last_verified_at = now
        connection.last_error_code = None
        action = "integration.reconnected"
    _upsert_resources(db, connection, verified.resources)
    record_audit(db, user, action, "integration", connection.id, {
        "provider": provider,
        "access_mode": "read_only",
        "resource_count": len(verified.resources),
    })
    attempt.status = "connected"
    db.commit()
    return _integration_oauth_result_redirect(
        attempt.return_hash, provider, "connected", project_id=project.id,
        connection_id=connection.id,
    )


@router.post("/integrations/{connection_id}/resources/{resource_id}/discover")
def discover_integration_resource(
    connection_id: str,
    resource_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None or connection.provider != "posthog" or connection.auth_type != "oauth_authorization_code":
        raise HTTPException(status_code=404, detail="The selected integration resource was not found.")
    _project_access(db, principal, connection.project_id)
    if connection.status != "connected":
        raise HTTPException(status_code=409, detail="Reconnect PostHog before discovering project events.")
    resource = db.scalar(select(IntegrationResource).where(
        IntegrationResource.id == resource_id,
        IntegrationResource.connection_id == connection.id,
        IntegrationResource.resource_type == "posthog_project",
    ))
    if resource is None:
        raise HTTPException(status_code=404, detail="The selected PostHog project was not found.")
    metadata = dict(resource.metadata_json) if isinstance(resource.metadata_json, dict) else {}
    if metadata.get("event_inventory_status") in {"complete", "incomplete"}:
        return {"connection": _connection_dict(db, connection)}
    try:
        credentials = json.loads(decrypt_credentials(connection.credential_ciphertext))
        if not isinstance(credentials, dict):
            raise OAuthProviderError("invalid_credentials")
        refreshed = refresh_credentials(connection.provider, {str(key): str(value) for key, value in credentials.items()})
        if refreshed != credentials:
            connection.credential_ciphertext = encrypt_credentials(json.dumps(refreshed, separators=(",", ":")))
        settings = connection.settings if isinstance(connection.settings, dict) else {}
        base_url = str(refreshed.get("base_url") or settings.get("base_url") or "")
        access_token = refreshed.get("access_token")
        if not isinstance(access_token, str) or not access_token.strip():
            raise OAuthProviderError("invalid_credentials")
        event_metadata = posthog_project_analytics_metadata(
            base_url,
            resource.external_id,
            access_token.strip(),
        )
    except OAuthProviderError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="PostHog authorization needs attention. Reconnect the integration and try again.") from error
    except ConnectorError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail={"code": error.code, "message": str(error)}) from None
    except Exception:
        db.rollback()
        raise HTTPException(status_code=502, detail="EngOS could not load the PostHog event inventory. Try again.") from None
    resource.metadata_json = {**metadata, **event_metadata}
    db.commit()
    return {"connection": _connection_dict(db, connection)}


@router.get("/projects/{project_id}/integrations")
def list_project_integrations(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _, _, _ = _project_access(db, principal, project_id)
    connections = db.scalars(select(IntegrationConnection).where(
        IntegrationConnection.project_id == project_id,
        IntegrationConnection.status != "disconnected",
    ).order_by(IntegrationConnection.provider, IntegrationConnection.external_account_name)).all()
    db.commit()
    return {"connections": [_connection_dict(db, connection) for connection in connections]}


@router.post("/projects/{project_id}/integrations")
def connect_project_integration(
    project_id: str,
    payload: IntegrationConnectInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user, project, _ = _project_access(db, principal, project_id)
    provider_id = payload.provider
    spec = PROVIDER_BY_ID.get(provider_id)
    if spec is None:
        raise HTTPException(status_code=422, detail="Select a supported integration provider.")
    if provider_id == "github":
        raise HTTPException(
            status_code=422,
            detail="Connect GitHub with the EngOS GitHub App sign-in flow. Personal access tokens are not accepted for new connections.",
        )
    if spec.auth_type not in {"oauth_authorization_code", "private_url"}:
        raise HTTPException(
            status_code=503,
            detail="This integration is unavailable until EngOS provides a secure sign-in and approval flow. Customer-created credentials are not accepted.",
        )
    if spec.auth_type == "oauth_authorization_code":
        raise HTTPException(
            status_code=422,
            detail="Connect this provider through its sign-in and approval flow. Provider tokens are not accepted from the browser.",
        )
    credentials = payload.credentials
    if sum(len(key) + len(value) for key, value in credentials.items()) > 64000:
        raise HTTPException(status_code=413, detail="Integration credentials exceed the allowed size.")
    allowed_fields = {field.key for field in spec.fields}
    if set(credentials) - allowed_fields:
        raise HTTPException(status_code=422, detail="The connection contains unsupported fields.")
    missing = [field.label for field in spec.fields if field.required and not credentials.get(field.key, "").strip()]
    if missing:
        raise HTTPException(status_code=422, detail="Complete all required connection fields.")
    try:
        verified = verify_and_discover(provider_id, credentials)
    except ConnectorError as exc:
        raise HTTPException(status_code=400, detail={"code": exc.code, "message": str(exc)}) from None
    ciphertext = encrypt_credentials(json.dumps(credentials, separators=(",", ":")))
    connection = db.scalar(select(IntegrationConnection).where(
        IntegrationConnection.project_id == project.id,
        IntegrationConnection.provider == provider_id,
        IntegrationConnection.external_account_id == verified.external_id[:255],
    ))
    now = datetime.now(timezone.utc)
    if connection is None:
        connection = IntegrationConnection(
            workspace_id=project.workspace_id,
            project_id=project.id,
            created_by=user.id,
            provider=provider_id,
            external_account_id=verified.external_id[:255],
            external_account_name=verified.name[:255],
            auth_type=spec.auth_type,
            credential_ciphertext=ciphertext,
            settings=verified.safe_settings,
            status="connected",
            last_verified_at=now,
        )
        db.add(connection)
        db.flush()
        action = "integration.connected"
    else:
        connection.external_account_name = verified.name[:255]
        connection.auth_type = spec.auth_type
        connection.credential_ciphertext = ciphertext
        connection.settings = verified.safe_settings
        connection.status = "connected"
        connection.last_verified_at = now
        connection.last_error_code = None
        action = "integration.reconnected"
    _upsert_resources(db, connection, verified.resources)
    record_audit(db, user, action, "integration", connection.id, {"provider": provider_id, "access_mode": "read_only"})
    db.commit()
    return {"connection": _connection_dict(db, connection)}


@router.patch("/integrations/{connection_id}/resources")
def select_integration_resources(
    connection_id: str,
    payload: ResourceSelectionInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None:
        raise HTTPException(status_code=404, detail="Integration not found.")
    user, _, _ = _project_access(db, principal, connection.project_id)
    if len(set(payload.resource_ids)) != len(payload.resource_ids):
        raise HTTPException(status_code=422, detail="Resource selection contains duplicates.")
    resources = db.scalars(select(IntegrationResource).where(IntegrationResource.connection_id == connection.id)).all()
    known = {resource.id for resource in resources}
    if not set(payload.resource_ids).issubset(known):
        raise HTTPException(status_code=422, detail="One or more selected resources do not belong to this integration.")
    selected = set(payload.resource_ids)
    configured_mappings: dict[str, dict[str, list[str]]] = {}
    requested_mappings = payload.workflow_phase_mappings or {}
    requested_activity_mappings = payload.status_activity_mappings or {}
    requested_effort_mappings = payload.effort_field_mappings or {}
    requested_allocation_effort_unit_mappings = payload.allocation_effort_unit_mappings or {}
    requested_defect_mappings = payload.defect_type_mappings or {}
    requested_defect_label_mappings = payload.defect_label_mappings or {}
    requested_test_case_mappings = payload.test_case_type_mappings or {}
    requested_regression_suite_mappings = payload.regression_suite_id_mappings or {}
    requested_regression_pipeline_mappings = payload.regression_pipeline_definition_id_mappings or {}
    requested_smoke_pipeline_mappings = payload.smoke_pipeline_definition_id_mappings or {}
    requested_incident_mappings = payload.incident_type_mappings or {}
    requested_incident_lifecycle_mappings = payload.incident_lifecycle_mappings or {}
    requested_post_incident_review_mappings = payload.post_incident_review_type_mappings or {}
    requested_story_mappings = payload.story_type_mappings or {}
    requested_change_request_mappings = payload.change_request_type_mappings or {}
    requested_risk_mappings = payload.risk_type_mappings or {}
    requested_change_approval_mappings = payload.change_approval_state_mappings or {}
    requested_prometheus_service_label_mappings = payload.prometheus_service_label_mappings or {}
    requested_prometheus_outage_threshold_mappings = payload.prometheus_outage_threshold_mappings or {}
    requested_prometheus_p95_objective_ms_mappings = payload.prometheus_p95_objective_ms_mappings or {}
    requested_prometheus_query_mappings = payload.prometheus_query_mappings or {}
    requested_prometheus_utilization_target_mappings = payload.prometheus_utilization_target_percent_mappings or {}
    requested_prometheus_throughput_unit_mappings = payload.prometheus_throughput_unit_mappings or {}
    requested_incident_service_field_mappings = payload.incident_service_field_mappings or {}
    requested_celonis_process_mappings = payload.celonis_process_mappings or {}
    requested_posthog_analytics_mappings = payload.posthog_analytics_mappings or {}
    requested_surveymonkey_feedback_mappings = payload.surveymonkey_feedback_mappings or {}
    requested_teams_collaboration_mappings = payload.teams_collaboration_mappings or {}
    requested_github_hotfix_task_mappings = payload.github_hotfix_task_mappings or {}
    requested_github_project_sprint_mappings = payload.github_project_sprint_mappings or {}
    if not set(requested_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Workflow mappings can only be saved for selected resources.")
    if not set(requested_activity_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Status activity mappings can only be saved for selected resources.")
    if not set(requested_effort_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Effort-field mappings can only be saved for selected resources.")
    if not set(requested_allocation_effort_unit_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Allocation effort units can only be saved for selected resources.")
    if not set(requested_defect_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Defect-type mappings can only be saved for selected resources.")
    if not set(requested_defect_label_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Defect-label mappings can only be saved for selected resources.")
    if not set(requested_test_case_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Test Case type mappings can only be saved for selected resources.")
    if not set(requested_regression_suite_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Regression-suite mappings can only be saved for selected resources.")
    if not set(requested_regression_pipeline_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Regression-pipeline mappings can only be saved for selected resources.")
    if not set(requested_incident_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Incident type mappings can only be saved for selected resources.")
    if not set(requested_incident_lifecycle_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Incident lifecycle mappings can only be saved for selected resources.")
    if not set(requested_post_incident_review_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Post-incident review type mappings can only be saved for selected resources.")
    if not set(requested_story_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Story type mappings can only be saved for selected resources.")
    if not set(requested_change_request_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Change-request type mappings can only be saved for selected resources.")
    if not set(requested_risk_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Risk type mappings can only be saved for selected resources.")
    if not set(requested_change_approval_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Change approval mappings can only be saved for selected resources.")
    if not set(requested_prometheus_service_label_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Prometheus service label mappings can only be saved for selected resources.")
    if not set(requested_prometheus_outage_threshold_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Prometheus outage thresholds can only be saved for selected resources.")
    if not set(requested_prometheus_p95_objective_ms_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Prometheus p95 objectives can only be saved for selected resources.")
    if not set(requested_prometheus_query_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Prometheus query mappings can only be saved for selected resources.")
    if not set(requested_prometheus_utilization_target_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Prometheus utilization targets can only be saved for selected resources.")
    if not set(requested_prometheus_throughput_unit_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Prometheus throughput mappings can only be saved for selected resources.")
    if not set(requested_incident_service_field_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Incident service field mappings can only be saved for selected resources.")
    if not set(requested_celonis_process_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Celonis process mappings can only be saved for selected resources.")
    if not set(requested_posthog_analytics_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="PostHog analytics mappings can only be saved for selected resources.")
    if not set(requested_surveymonkey_feedback_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="SurveyMonkey feedback mappings can only be saved for selected resources.")
    if not set(requested_teams_collaboration_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="Teams collaboration mappings can only be saved for selected resources.")
    if not set(requested_github_hotfix_task_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="GitHub hotfix task mappings can only be saved for selected resources.")
    if requested_celonis_process_mappings and connection.provider != "celonis":
        raise HTTPException(status_code=422, detail="Celonis process mappings require a Celonis connection.")
    if connection.provider == "celonis" and len(selected) > 1:
        raise HTTPException(status_code=422, detail="Select one Celonis process record per project so potentially overlapping case cohorts are not combined.")
    if requested_posthog_analytics_mappings and connection.provider != "posthog":
        raise HTTPException(status_code=422, detail="PostHog event mappings require a PostHog connection.")
    if requested_github_hotfix_task_mappings and connection.provider != "github":
        raise HTTPException(status_code=422, detail="Hotfix task mappings require a GitHub connection.")
    if not set(requested_github_project_sprint_mappings).issubset(selected):
        raise HTTPException(status_code=422, detail="GitHub Project sprint mappings can only be saved for selected resources.")
    if requested_github_project_sprint_mappings and connection.provider != "github":
        raise HTTPException(status_code=422, detail="GitHub Project sprint mappings require a GitHub connection.")
    if connection.provider == "posthog" and len(selected) > 1:
        raise HTTPException(status_code=422, detail="Select only one PostHog project per EngOS project.")
    if requested_surveymonkey_feedback_mappings and connection.provider != "surveymonkey":
        raise HTTPException(status_code=422, detail="SurveyMonkey rating mappings require a SurveyMonkey connection.")
    if requested_teams_collaboration_mappings and connection.provider != "microsoft_teams":
        raise HTTPException(status_code=422, detail="Teams participation mappings require a Microsoft Teams connection.")
    if connection.provider == "surveymonkey" and len(selected) > 1:
        raise HTTPException(status_code=422, detail="Select one SurveyMonkey survey per EngOS project so feedback is not double-counted.")
    if requested_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Workflow mappings are only supported for Jira and Azure DevOps resources.")
    if requested_activity_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Status activity mappings are only supported for Jira and Azure DevOps resources.")
    if requested_effort_mappings and connection.provider != "azure_devops":
        raise HTTPException(status_code=422, detail="Velocity estimate fields are only supported for Azure DevOps teams.")
    if requested_defect_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Custom defect types are only supported for Jira and Azure DevOps project resources.")
    if requested_defect_label_mappings and connection.provider != "gitlab_ci":
        raise HTTPException(status_code=422, detail="Custom defect labels are only supported for GitLab project resources.")
    if requested_test_case_mappings and connection.provider != "jira":
        raise HTTPException(status_code=422, detail="Custom Test Case types are currently supported for Jira project resources only.")
    if requested_regression_suite_mappings and connection.provider != "testrail":
        raise HTTPException(status_code=422, detail="Regression-suite identity mappings are supported for TestRail projects only.")
    if requested_regression_pipeline_mappings and connection.provider != "azure_pipelines":
        raise HTTPException(status_code=422, detail="Regression-pipeline mappings are supported for Azure Pipelines projects only.")
    if (requested_incident_mappings or requested_incident_lifecycle_mappings or requested_post_incident_review_mappings) and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Incident type mappings are only supported for Jira and Azure DevOps project resources.")
    if requested_story_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Story type mappings are only supported for Jira and Azure DevOps project resources.")
    if requested_change_request_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Change-request type mappings are only supported for Jira and Azure DevOps project resources.")
    if requested_risk_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Risk type mappings are only supported for Jira and Azure DevOps project resources.")
    if requested_change_approval_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Change approval state mappings are only supported for Jira and Azure DevOps project resources.")
    if requested_prometheus_service_label_mappings and connection.provider != "prometheus":
        raise HTTPException(status_code=422, detail="Service label mappings are only supported for Prometheus resources.")
    if requested_prometheus_outage_threshold_mappings and connection.provider != "prometheus":
        raise HTTPException(status_code=422, detail="Outage threshold mappings are only supported for Prometheus resources.")
    if requested_prometheus_p95_objective_ms_mappings and connection.provider != "prometheus":
        raise HTTPException(status_code=422, detail="p95 objective mappings are only supported for Prometheus resources.")
    if requested_prometheus_query_mappings and connection.provider != "prometheus":
        raise HTTPException(status_code=422, detail="Query identity mappings are only supported for Prometheus resources.")
    if requested_prometheus_utilization_target_mappings and connection.provider != "prometheus":
        raise HTTPException(status_code=422, detail="Utilization targets are only supported for Prometheus resources.")
    if requested_prometheus_throughput_unit_mappings and connection.provider != "prometheus":
        raise HTTPException(status_code=422, detail="Throughput mappings are only supported for Prometheus resources.")
    if requested_incident_service_field_mappings and connection.provider not in {"jira", "azure_devops"}:
        raise HTTPException(status_code=422, detail="Incident service field mappings are only supported for Jira and Azure DevOps resources.")
    resource_by_id = {resource.id: resource for resource in resources}
    for resource_id, mapping in requested_mappings.items():
        resource = resource_by_id[resource_id]
        supported_types = {"board_project"} if connection.provider == "jira" else {"ado_project", "ado_team"}
        if resource.resource_type not in supported_types:
            raise HTTPException(status_code=422, detail="Workflow mappings require a selected Jira project or Azure DevOps project/team resource.")
        configured_mappings[resource_id] = _clean_workflow_phase_mapping(mapping)
    configured_activity_mappings: dict[str, dict[str, list[str]]] = {}
    for resource_id, mapping in requested_activity_mappings.items():
        resource = resource_by_id[resource_id]
        supported_types = {"board_project"} if connection.provider == "jira" else {"ado_project"}
        if resource.resource_type not in supported_types:
            raise HTTPException(status_code=422, detail="Status activity mappings require a selected Jira or Azure DevOps project resource.")
        configured_activity_mappings[resource_id] = _clean_status_activity_mapping(mapping)
    configured_effort_mappings: dict[str, str] = {}
    for resource_id, field_id in requested_effort_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "ado_team":
            raise HTTPException(status_code=422, detail="Velocity estimate fields require a selected Azure DevOps team resource.")
        cleaned_field = field_id.strip()
        if cleaned_field and cleaned_field not in VELOCITY_EFFORT_FIELDS:
            raise HTTPException(status_code=422, detail="Choose a supported Azure DevOps Story Points, Effort, or Size field.")
        configured_effort_mappings[resource_id] = cleaned_field
    configured_allocation_effort_unit_mappings: dict[str, str] = {}
    for resource_id, unit in requested_allocation_effort_unit_mappings.items():
        resource = resource_by_id[resource_id]
        if connection.provider != "azure_devops" or resource.resource_type != "ado_team":
            raise HTTPException(status_code=422, detail="Allocation effort units require a selected Azure DevOps team resource.")
        cleaned_unit = unit.strip().casefold()
        if cleaned_unit and cleaned_unit not in {"hours", "days"}:
            raise HTTPException(status_code=422, detail="Choose hours or days for Azure DevOps allocation effort units.")
        configured_allocation_effort_unit_mappings[resource_id] = cleaned_unit
    configured_defect_mappings: dict[str, list[str]] = {}
    for resource_id, issue_types in requested_defect_mappings.items():
        resource = resource_by_id[resource_id]
        supported_types = {"board_project"} if connection.provider == "jira" else {"ado_project"}
        if resource.resource_type not in supported_types:
            raise HTTPException(status_code=422, detail="Custom defect types require a selected Jira or Azure DevOps project resource.")
        configured_defect_mappings[resource_id] = _clean_defect_type_mapping(issue_types)
    configured_defect_label_mappings: dict[str, list[str]] = {}
    for resource_id, labels in requested_defect_label_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "gitlab_project":
            raise HTTPException(status_code=422, detail="Defect-label mappings require a selected GitLab project resource.")
        configured_defect_label_mappings[resource_id] = _clean_defect_label_mapping(labels)
    configured_test_case_mappings: dict[str, list[str]] = {}
    for resource_id, issue_types in requested_test_case_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "board_project":
            raise HTTPException(status_code=422, detail="Test Case type mappings require a selected Jira project resource.")
        configured_test_case_mappings[resource_id] = _clean_test_case_type_mapping(issue_types)
    configured_incident_mappings: dict[str, list[str]] = {}
    for resource_id, issue_types in requested_incident_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type not in {"board_project", "ado_project"}:
            raise HTTPException(status_code=422, detail="Incident type mappings require a selected Jira or Azure DevOps project resource.")
        configured_incident_mappings[resource_id] = _clean_provider_issue_type_mapping(issue_types, "incident")
    configured_incident_lifecycle_mappings: dict[str, dict[str, list[str]]] = {}
    for resource_id, mapping in requested_incident_lifecycle_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type not in {"board_project", "ado_project"}:
            raise HTTPException(status_code=422, detail="Incident lifecycle mappings require a selected Jira or Azure DevOps project resource.")
        configured_incident_lifecycle_mappings[resource_id] = _clean_incident_lifecycle_mapping(mapping)
    configured_incident_service_field_mappings: dict[str, str] = {}
    for resource_id, field_key in requested_incident_service_field_mappings.items():
        resource = resource_by_id[resource_id]
        supported_resource_type = "board_project" if connection.provider == "jira" else "ado_project"
        if resource.resource_type != supported_resource_type:
            raise HTTPException(status_code=422, detail="Incident service field mappings require a selected Jira or Azure DevOps project resource.")
        try:
            configured_incident_service_field_mappings[resource_id] = clean_incident_service_field_key(field_key)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
    configured_post_incident_review_mappings: dict[str, list[str]] = {}
    for resource_id, issue_types in requested_post_incident_review_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type not in {"board_project", "ado_project"}:
            raise HTTPException(status_code=422, detail="Post-incident review mappings require a selected Jira or Azure DevOps project resource.")
        configured_post_incident_review_mappings[resource_id] = _clean_provider_issue_type_mapping(issue_types, "post-incident review")
    configured_story_mappings: dict[str, list[str]] = {}
    for resource_id, issue_types in requested_story_mappings.items():
        resource = resource_by_id[resource_id]
        supported_types = {"board_project"} if connection.provider == "jira" else {"ado_project"}
        if resource.resource_type not in supported_types:
            raise HTTPException(status_code=422, detail="Story type mappings require a selected Jira or Azure DevOps project resource.")
        configured_story_mappings[resource_id] = _clean_story_type_mapping(issue_types)
    configured_change_request_mappings: dict[str, list[str]] = {}
    for resource_id, issue_types in requested_change_request_mappings.items():
        resource = resource_by_id[resource_id]
        supported_types = {"board_project"} if connection.provider == "jira" else {"ado_project"}
        if resource.resource_type not in supported_types:
            raise HTTPException(status_code=422, detail="Change-request type mappings require a selected Jira or Azure DevOps project resource.")
        configured_change_request_mappings[resource_id] = _clean_provider_issue_type_mapping(issue_types, "change request")
    configured_risk_mappings: dict[str, list[str]] = {}
    for resource_id, issue_types in requested_risk_mappings.items():
        resource = resource_by_id[resource_id]
        supported_types = {"board_project"} if connection.provider == "jira" else {"ado_project"}
        if resource.resource_type not in supported_types:
            raise HTTPException(status_code=422, detail="Risk type mappings require a selected Jira or Azure DevOps project resource.")
        configured_risk_mappings[resource_id] = _clean_provider_issue_type_mapping(issue_types, "risk")
    configured_change_approval_mappings: dict[str, dict[str, list[str]]] = {}
    for resource_id, mapping in requested_change_approval_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type not in {"board_project", "ado_project"}:
            raise HTTPException(status_code=422, detail="Change approval state mappings require a selected Jira or Azure DevOps project resource.")
        configured_change_approval_mappings[resource_id] = _clean_change_approval_state_mapping(mapping)
    configured_regression_suite_mappings: dict[str, list[str]] = {}
    for resource_id, suite_ids in requested_regression_suite_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "testrail_project":
            raise HTTPException(status_code=422, detail="Regression-suite identity mappings require a selected TestRail project resource.")
        configured_regression_suite_mappings[resource_id] = _clean_regression_suite_ids(suite_ids)
    configured_regression_pipeline_mappings: dict[str, list[str]] = {}
    for resource_id, definition_ids in requested_regression_pipeline_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "ado_project":
            raise HTTPException(status_code=422, detail="Regression-pipeline mappings require a selected Azure Pipelines project resource.")
        configured_regression_pipeline_mappings[resource_id] = _clean_regression_pipeline_definition_ids(definition_ids)
    configured_smoke_pipeline_mappings: dict[str, list[str]] = {}
    for resource_id, definition_ids in requested_smoke_pipeline_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "ado_project":
            raise HTTPException(status_code=422, detail="Smoke-pipeline mappings require a selected Azure Pipelines project resource.")
        configured_smoke_pipeline_mappings[resource_id] = _clean_smoke_pipeline_definition_ids(definition_ids)
    if connection.provider == "jira":
        for resource in resources:
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            defect_types = configured_defect_mappings.get(
                resource.id, metadata.get(DEFECT_TYPE_ALIASES_METADATA_KEY, []),
            )
            test_types = configured_test_case_mappings.get(
                resource.id, metadata.get(TEST_CASE_TYPE_ALIASES_METADATA_KEY, []),
            )
            defect_names = {
                normalize_work_item_type(value) for value in defect_types if isinstance(value, str)
            } if isinstance(defect_types, list) else set()
            test_names = {
                normalize_work_item_type(value) for value in test_types if isinstance(value, str)
            } if isinstance(test_types, list) else set()
            if defect_names & test_names:
                raise HTTPException(status_code=422, detail="A Jira issue type cannot be mapped as both a defect and a Test Case.")
            incident_types = configured_incident_mappings.get(
                resource.id, metadata.get(INCIDENT_TYPE_ALIASES_METADATA_KEY, []),
            )
            review_types = configured_post_incident_review_mappings.get(
                resource.id, metadata.get(POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY, []),
            )
            incident_names = {
                normalize_work_item_type(value) for value in incident_types if isinstance(value, str)
            } if isinstance(incident_types, list) else set()
            review_names = {
                normalize_work_item_type(value) for value in review_types if isinstance(value, str)
            } if isinstance(review_types, list) else set()
            if incident_names & review_names:
                raise HTTPException(status_code=422, detail="A Jira issue type cannot be mapped as both an incident and a post-incident review.")
            if (incident_names | review_names) & test_names:
                raise HTTPException(status_code=422, detail="A Jira issue type cannot be mapped as both a Test Case and an incident/review record.")
            story_types = configured_story_mappings.get(
                resource.id, metadata.get(STORY_TYPE_ALIASES_METADATA_KEY, []),
            )
            story_names = {
                normalize_work_item_type(value) for value in story_types if isinstance(value, str)
            } if isinstance(story_types, list) else set()
            change_request_types = configured_change_request_mappings.get(
                resource.id, metadata.get(CHANGE_REQUEST_TYPE_ALIASES_METADATA_KEY, []),
            )
            change_request_names = {
                normalize_work_item_type(value) for value in change_request_types if isinstance(value, str)
            } if isinstance(change_request_types, list) else set()
            risk_types = configured_risk_mappings.get(
                resource.id, metadata.get(RISK_TYPE_ALIASES_METADATA_KEY, []),
            )
            risk_names = {
                normalize_work_item_type(value) for value in risk_types if isinstance(value, str)
            } if isinstance(risk_types, list) else set()
            if risk_names & (defect_names | set(DEFAULT_DEFECT_TYPES) | test_names | incident_names | review_names | story_names | change_request_names):
                raise HTTPException(status_code=422, detail="A Jira issue type cannot be mapped as both a risk and another work-item category.")
            if story_names & (defect_names | set(DEFAULT_DEFECT_TYPES) | test_names | incident_names | review_names | risk_names):
                raise HTTPException(status_code=422, detail="A Jira issue type cannot be mapped as both a story and a defect, Test Case, incident, or post-incident review.")
            if change_request_names & (defect_names | set(DEFAULT_DEFECT_TYPES) | test_names | incident_names | review_names | story_names | risk_names):
                raise HTTPException(status_code=422, detail="A Jira issue type cannot be mapped as both a change request and another work-item category.")
    elif connection.provider == "azure_devops":
        for resource in resources:
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            incident_types = configured_incident_mappings.get(
                resource.id, metadata.get(INCIDENT_TYPE_ALIASES_METADATA_KEY, []),
            )
            review_types = configured_post_incident_review_mappings.get(
                resource.id, metadata.get(POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY, []),
            )
            incident_names = {
                normalize_work_item_type(value) for value in incident_types if isinstance(value, str)
            } if isinstance(incident_types, list) else set()
            review_names = {
                normalize_work_item_type(value) for value in review_types if isinstance(value, str)
            } if isinstance(review_types, list) else set()
            if incident_names & review_names:
                raise HTTPException(status_code=422, detail="An Azure DevOps work-item type cannot be mapped as both an incident and a post-incident review.")
            defect_types = configured_defect_mappings.get(
                resource.id, metadata.get(DEFECT_TYPE_ALIASES_METADATA_KEY, []),
            )
            defect_names = {
                normalize_work_item_type(value) for value in defect_types if isinstance(value, str)
            } if isinstance(defect_types, list) else set()
            story_types = configured_story_mappings.get(
                resource.id, metadata.get(STORY_TYPE_ALIASES_METADATA_KEY, []),
            )
            story_names = {
                normalize_work_item_type(value) for value in story_types if isinstance(value, str)
            } if isinstance(story_types, list) else set()
            change_request_types = configured_change_request_mappings.get(
                resource.id, metadata.get(CHANGE_REQUEST_TYPE_ALIASES_METADATA_KEY, []),
            )
            change_request_names = {
                normalize_work_item_type(value) for value in change_request_types if isinstance(value, str)
            } if isinstance(change_request_types, list) else set()
            risk_types = configured_risk_mappings.get(
                resource.id, metadata.get(RISK_TYPE_ALIASES_METADATA_KEY, []),
            )
            risk_names = {
                normalize_work_item_type(value) for value in risk_types if isinstance(value, str)
            } if isinstance(risk_types, list) else set()
            if risk_names & (defect_names | set(DEFAULT_DEFECT_TYPES) | incident_names | review_names | story_names | change_request_names | {"test case"}):
                raise HTTPException(status_code=422, detail="An Azure DevOps work-item type cannot be mapped as both a risk and another work-item category.")
            if story_names & (defect_names | set(DEFAULT_DEFECT_TYPES) | incident_names | review_names | risk_names | {"test case"}):
                raise HTTPException(status_code=422, detail="An Azure DevOps work-item type cannot be mapped as both a story, defect, Test Case, incident, or post-incident review.")
            if change_request_names & (defect_names | set(DEFAULT_DEFECT_TYPES) | incident_names | review_names | story_names | risk_names | {"test case"}):
                raise HTTPException(status_code=422, detail="An Azure DevOps work-item type cannot be mapped as both a change request and another work-item category.")
    configured_celonis_process_mappings: dict[str, dict[str, Any]] = {}
    if connection.provider == "celonis":
        for resource in resources:
            if resource.id not in selected:
                continue
            if resource.resource_type != "celonis_process_record":
                raise HTTPException(status_code=422, detail="Celonis process mappings require a discovered Knowledge Model record.")
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            raw_mapping = requested_celonis_process_mappings.get(
                resource.id,
                metadata.get("_engos_celonis_process_mapping"),
            )
            try:
                configured_celonis_process_mappings[resource.id] = clean_process_mapping(
                    raw_mapping,
                    metadata.get("fields"),
                )
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error

    configured_posthog_analytics_mappings: dict[str, dict[str, str | bool]] = {}
    if connection.provider == "posthog":
        for resource in resources:
            if resource.id not in selected:
                continue
            if resource.resource_type != "posthog_project":
                raise HTTPException(status_code=422, detail="PostHog event mappings require a discovered PostHog project.")
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            raw_mapping = requested_posthog_analytics_mappings.get(
                resource.id,
                metadata.get(POSTHOG_MAPPING_METADATA_KEY),
            )
            try:
                configured_posthog_analytics_mappings[resource.id] = clean_posthog_event_mapping(
                    raw_mapping,
                    metadata.get("event_names"),
                    metadata.get("event_property_names"),
                )
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error

    configured_surveymonkey_feedback_mappings: dict[str, dict[str, Any] | None] = {}
    if connection.provider == "surveymonkey":
        for resource in resources:
            if resource.id not in selected:
                continue
            if resource.resource_type != "surveymonkey_survey":
                raise HTTPException(status_code=422, detail="SurveyMonkey rating mappings require a discovered SurveyMonkey survey.")
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            raw_mapping = requested_surveymonkey_feedback_mappings.get(resource.id, {})
            try:
                configured_surveymonkey_feedback_mappings[resource.id] = clean_surveymonkey_feedback_mapping(
                    raw_mapping,
                    metadata.get(SURVEYMONKEY_RATING_QUESTIONS_KEY),
                )
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error

    configured_teams_collaboration_mappings: dict[str, dict[str, bool] | None] = {}
    if connection.provider == "microsoft_teams":
        for resource in resources:
            if resource.id not in selected:
                continue
            if resource.resource_type != "team":
                raise HTTPException(status_code=422, detail="Teams participation mappings require a discovered Team resource.")
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            raw_mapping = requested_teams_collaboration_mappings.get(
                resource.id,
                metadata.get(TEAMS_COLLABORATION_MAPPING_METADATA_KEY),
            )
            try:
                configured_teams_collaboration_mappings[resource.id] = clean_teams_collaboration_mapping(raw_mapping)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error

    configured_github_hotfix_task_mappings: dict[str, list[str]] = {}
    if connection.provider == "github":
        for resource in resources:
            if resource.id not in selected:
                continue
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            if resource.id not in requested_github_hotfix_task_mappings and GITHUB_HOTFIX_TASKS_METADATA_KEY not in metadata:
                continue
            if resource.resource_type != "repository":
                raise HTTPException(status_code=422, detail="Hotfix task mappings require selected GitHub repositories.")
            raw_mapping = requested_github_hotfix_task_mappings.get(
                resource.id,
                metadata.get(GITHUB_HOTFIX_TASKS_METADATA_KEY, []),
            )
            try:
                configured_github_hotfix_task_mappings[resource.id] = clean_github_hotfix_task_names(raw_mapping)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error

    configured_github_project_sprint_mappings: dict[str, dict[str, Any]] = {}
    if connection.provider == "github":
        for resource in resources:
            if resource.id not in selected:
                continue
            metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
            if resource.resource_type != GITHUB_PROJECT_RESOURCE_TYPE:
                if resource.id in requested_github_project_sprint_mappings:
                    raise HTTPException(status_code=422, detail="Sprint mappings require a selected GitHub Project.")
                continue
            raw_mapping = requested_github_project_sprint_mappings.get(
                resource.id,
                metadata.get(GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY),
            )
            try:
                cleaned_mapping = clean_github_project_sprint_mapping(raw_mapping, metadata)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
            if not cleaned_mapping:
                raise HTTPException(
                    status_code=422,
                    detail="Map the Iteration field, Status field, and done statuses for each selected GitHub Project before saving.",
                )
            configured_github_project_sprint_mappings[resource.id] = cleaned_mapping

    for resource in resources:
        resource.selected = resource.id in selected
        if resource.id in configured_github_project_sprint_mappings:
            metadata = dict(resource.metadata_json or {})
            metadata[GITHUB_PROJECT_SPRINT_MAPPING_METADATA_KEY] = configured_github_project_sprint_mappings[resource.id]
            resource.metadata_json = metadata
        if resource.id in configured_mappings:
            metadata = dict(resource.metadata_json or {})
            mapping = configured_mappings[resource.id]
            if any(mapping.values()):
                metadata["_engos_workflow_phase_mapping"] = mapping
            else:
                metadata.pop("_engos_workflow_phase_mapping", None)
            resource.metadata_json = metadata
        if resource.id in configured_activity_mappings:
            metadata = dict(resource.metadata_json or {})
            mapping = configured_activity_mappings[resource.id]
            if any(mapping.values()):
                metadata[STATUS_ACTIVITY_MAPPING_METADATA_KEY] = mapping
            else:
                metadata.pop(STATUS_ACTIVITY_MAPPING_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_effort_mappings:
            metadata = dict(resource.metadata_json or {})
            effort_field = configured_effort_mappings[resource.id]
            if effort_field:
                metadata["_engos_velocity_effort_field"] = effort_field
            else:
                metadata.pop("_engos_velocity_effort_field", None)
            resource.metadata_json = metadata
        if resource.id in configured_allocation_effort_unit_mappings:
            metadata = dict(resource.metadata_json or {})
            allocation_unit = configured_allocation_effort_unit_mappings[resource.id]
            if allocation_unit:
                metadata["_engos_allocation_effort_unit"] = allocation_unit
            else:
                metadata.pop("_engos_allocation_effort_unit", None)
            resource.metadata_json = metadata
        if resource.id in configured_defect_mappings:
            metadata = dict(resource.metadata_json or {})
            issue_types = configured_defect_mappings[resource.id]
            if issue_types:
                metadata[DEFECT_TYPE_ALIASES_METADATA_KEY] = issue_types
            else:
                metadata.pop(DEFECT_TYPE_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_defect_label_mappings:
            metadata = dict(resource.metadata_json or {})
            labels = configured_defect_label_mappings[resource.id]
            if labels:
                metadata[DEFECT_LABEL_ALIASES_METADATA_KEY] = labels
            else:
                metadata.pop(DEFECT_LABEL_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_test_case_mappings:
            metadata = dict(resource.metadata_json or {})
            issue_types = configured_test_case_mappings[resource.id]
            if issue_types:
                metadata[TEST_CASE_TYPE_ALIASES_METADATA_KEY] = issue_types
            else:
                metadata.pop(TEST_CASE_TYPE_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_incident_mappings:
            metadata = dict(resource.metadata_json or {})
            issue_types = configured_incident_mappings[resource.id]
            if issue_types:
                metadata[INCIDENT_TYPE_ALIASES_METADATA_KEY] = issue_types
            else:
                metadata.pop(INCIDENT_TYPE_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_incident_lifecycle_mappings:
            metadata = dict(resource.metadata_json or {})
            mapping = configured_incident_lifecycle_mappings[resource.id]
            if any(mapping.values()):
                metadata[INCIDENT_LIFECYCLE_STATE_MAPPING_METADATA_KEY] = mapping
            else:
                metadata.pop(INCIDENT_LIFECYCLE_STATE_MAPPING_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_incident_service_field_mappings:
            metadata = dict(resource.metadata_json or {})
            field_key = configured_incident_service_field_mappings[resource.id]
            if field_key:
                metadata[INCIDENT_SERVICE_FIELD_METADATA_KEY] = field_key
            else:
                metadata.pop(INCIDENT_SERVICE_FIELD_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_post_incident_review_mappings:
            metadata = dict(resource.metadata_json or {})
            issue_types = configured_post_incident_review_mappings[resource.id]
            if issue_types:
                metadata[POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY] = issue_types
            else:
                metadata.pop(POST_INCIDENT_REVIEW_TYPE_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_story_mappings:
            metadata = dict(resource.metadata_json or {})
            issue_types = configured_story_mappings[resource.id]
            if issue_types:
                metadata[STORY_TYPE_ALIASES_METADATA_KEY] = issue_types
            else:
                metadata.pop(STORY_TYPE_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_change_request_mappings:
            metadata = dict(resource.metadata_json or {})
            issue_types = configured_change_request_mappings[resource.id]
            if issue_types:
                metadata[CHANGE_REQUEST_TYPE_ALIASES_METADATA_KEY] = issue_types
            else:
                metadata.pop(CHANGE_REQUEST_TYPE_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_risk_mappings:
            metadata = dict(resource.metadata_json or {})
            issue_types = configured_risk_mappings[resource.id]
            if issue_types:
                metadata[RISK_TYPE_ALIASES_METADATA_KEY] = issue_types
            else:
                metadata.pop(RISK_TYPE_ALIASES_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_change_approval_mappings:
            metadata = dict(resource.metadata_json or {})
            mapping = configured_change_approval_mappings[resource.id]
            if any(mapping.values()):
                metadata[CHANGE_APPROVAL_STATE_MAPPING_METADATA_KEY] = mapping
            else:
                metadata.pop(CHANGE_APPROVAL_STATE_MAPPING_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_regression_suite_mappings:
            metadata = dict(resource.metadata_json or {})
            suite_ids = configured_regression_suite_mappings[resource.id]
            if suite_ids:
                metadata["_engos_regression_suite_ids"] = suite_ids
            else:
                metadata.pop("_engos_regression_suite_ids", None)
            resource.metadata_json = metadata
        if resource.id in configured_regression_pipeline_mappings:
            metadata = dict(resource.metadata_json or {})
            definition_ids = configured_regression_pipeline_mappings[resource.id]
            if definition_ids:
                metadata["_engos_regression_pipeline_definition_ids"] = definition_ids
            else:
                metadata.pop("_engos_regression_pipeline_definition_ids", None)
            resource.metadata_json = metadata
        if resource.id in configured_smoke_pipeline_mappings:
            metadata = dict(resource.metadata_json or {})
            definition_ids = configured_smoke_pipeline_mappings[resource.id]
            if definition_ids:
                metadata["_engos_smoke_pipeline_definition_ids"] = definition_ids
            else:
                metadata.pop("_engos_smoke_pipeline_definition_ids", None)
            resource.metadata_json = metadata
        if resource.id in configured_celonis_process_mappings:
            metadata = dict(resource.metadata_json or {})
            metadata["_engos_celonis_process_mapping"] = configured_celonis_process_mappings[resource.id]
            resource.metadata_json = metadata
        if resource.id in configured_posthog_analytics_mappings:
            metadata = dict(resource.metadata_json or {})
            mapping = configured_posthog_analytics_mappings[resource.id]
            if any(mapping.values()):
                metadata[POSTHOG_MAPPING_METADATA_KEY] = mapping
            else:
                metadata.pop(POSTHOG_MAPPING_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_surveymonkey_feedback_mappings:
            metadata = dict(resource.metadata_json or {})
            mapping = configured_surveymonkey_feedback_mappings[resource.id]
            if mapping is not None:
                metadata[SURVEYMONKEY_MAPPING_METADATA_KEY] = mapping
            else:
                metadata.pop(SURVEYMONKEY_MAPPING_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_teams_collaboration_mappings:
            metadata = dict(resource.metadata_json or {})
            mapping = configured_teams_collaboration_mappings[resource.id]
            if mapping is not None:
                metadata[TEAMS_COLLABORATION_MAPPING_METADATA_KEY] = mapping
            else:
                metadata.pop(TEAMS_COLLABORATION_MAPPING_METADATA_KEY, None)
            resource.metadata_json = metadata
        if resource.id in configured_github_hotfix_task_mappings:
            metadata = dict(resource.metadata_json or {})
            task_names = configured_github_hotfix_task_mappings[resource.id]
            if task_names:
                metadata[GITHUB_HOTFIX_TASKS_METADATA_KEY] = task_names
            else:
                metadata.pop(GITHUB_HOTFIX_TASKS_METADATA_KEY, None)
            resource.metadata_json = metadata
    configured_prometheus_service_label_mappings: dict[str, str] = {}
    for resource_id, label_key in requested_prometheus_service_label_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "prometheus_metric":
            raise HTTPException(status_code=422, detail="Service label mappings require a selected Prometheus metric resource.")
        try:
            cleaned_label_key = clean_prometheus_service_label_key(label_key)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        configured_prometheus_service_label_mappings[resource_id] = cleaned_label_key
        metadata = dict(resource.metadata_json or {})
        if cleaned_label_key:
            metadata[PROMETHEUS_SERVICE_LABEL_METADATA_KEY] = cleaned_label_key
        else:
            metadata.pop(PROMETHEUS_SERVICE_LABEL_METADATA_KEY, None)
        resource.metadata_json = metadata
    configured_prometheus_outage_threshold_mappings: dict[str, float | None] = {}
    for resource_id, threshold in requested_prometheus_outage_threshold_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "prometheus_metric":
            raise HTTPException(status_code=422, detail="Outage thresholds require a selected Prometheus metric resource.")
        metadata = dict(resource.metadata_json or {})
        if threshold is None:
            metadata.pop(PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY, None)
            configured_prometheus_outage_threshold_mappings[resource_id] = None
            resource.metadata_json = metadata
            continue
        raw_label_key = metadata.get(PROMETHEUS_SERVICE_LABEL_METADATA_KEY)
        try:
            label_key = clean_prometheus_service_label_key(raw_label_key)
            if not label_key:
                raise ValueError("Configure an exact Prometheus service label before setting an outage threshold.")
            if not prometheus_metric_supports_availability(resource.external_id):
                raise ValueError("Outage thresholds are supported only for explicitly named availability metrics.")
            cleaned_threshold = clean_prometheus_outage_threshold(threshold, resource.external_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        metadata[PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY] = cleaned_threshold
        resource.metadata_json = metadata
        configured_prometheus_outage_threshold_mappings[resource_id] = cleaned_threshold
    configured_prometheus_p95_objective_ms_mappings: dict[str, float | None] = {}
    for resource_id, objective_ms in requested_prometheus_p95_objective_ms_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "prometheus_metric":
            raise HTTPException(status_code=422, detail="p95 objectives require a selected Prometheus metric resource.")
        metadata = dict(resource.metadata_json or {})
        if objective_ms is None:
            metadata.pop(PROMETHEUS_P95_OBJECTIVE_MS_METADATA_KEY, None)
            configured_prometheus_p95_objective_ms_mappings[resource_id] = None
            resource.metadata_json = metadata
            continue
        raw_label_key = metadata.get(PROMETHEUS_SERVICE_LABEL_METADATA_KEY)
        try:
            label_key = clean_prometheus_service_label_key(raw_label_key)
            if not label_key:
                raise ValueError("Configure an exact Prometheus service label before setting a p95 objective.")
            if not prometheus_metric_supports_p95_latency(resource.external_id):
                raise ValueError("p95 objectives require an explicitly named latency or duration metric with seconds or milliseconds units.")
            cleaned_objective_ms = clean_prometheus_p95_objective_ms(objective_ms, resource.external_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        metadata[PROMETHEUS_P95_OBJECTIVE_MS_METADATA_KEY] = cleaned_objective_ms
        resource.metadata_json = metadata
        configured_prometheus_p95_objective_ms_mappings[resource_id] = cleaned_objective_ms
    configured_prometheus_query_mappings: dict[str, dict[str, str] | None] = {}
    for resource_id, raw_mapping in requested_prometheus_query_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "prometheus_metric":
            raise HTTPException(status_code=422, detail="Query identity mappings require a selected Prometheus metric resource.")
        try:
            cleaned_mapping = clean_prometheus_query_mapping(raw_mapping, resource.external_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        metadata = dict(resource.metadata_json or {})
        if cleaned_mapping is None:
            metadata.pop(PROMETHEUS_QUERY_MAPPING_METADATA_KEY, None)
        else:
            metadata[PROMETHEUS_QUERY_MAPPING_METADATA_KEY] = cleaned_mapping
        resource.metadata_json = metadata
        configured_prometheus_query_mappings[resource_id] = cleaned_mapping
    configured_prometheus_utilization_target_mappings: dict[str, float | None] = {}
    for resource_id, target_percent in requested_prometheus_utilization_target_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "prometheus_metric":
            raise HTTPException(status_code=422, detail="Utilization targets require a selected Prometheus metric resource.")
        metadata = dict(resource.metadata_json or {})
        if target_percent is None:
            metadata.pop(PROMETHEUS_UTILIZATION_TARGET_PERCENT_METADATA_KEY, None)
            configured_prometheus_utilization_target_mappings[resource_id] = None
            resource.metadata_json = metadata
            continue
        service_label_key, service_mapping_error = configured_prometheus_service_identity(metadata)
        if service_mapping_error or not service_label_key:
            raise HTTPException(status_code=422, detail="Prometheus utilization targets require an exact service label key mapping.")
        try:
            cleaned_target_percent = clean_prometheus_utilization_target_percent(target_percent, resource.external_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        metadata[PROMETHEUS_UTILIZATION_TARGET_PERCENT_METADATA_KEY] = cleaned_target_percent
        resource.metadata_json = metadata
        configured_prometheus_utilization_target_mappings[resource_id] = cleaned_target_percent
    configured_prometheus_throughput_unit_mappings: dict[str, str | None] = {}
    for resource_id, unit in requested_prometheus_throughput_unit_mappings.items():
        resource = resource_by_id[resource_id]
        if resource.resource_type != "prometheus_metric":
            raise HTTPException(status_code=422, detail="Throughput mappings require a selected Prometheus metric resource.")
        metadata = dict(resource.metadata_json or {})
        if unit is None:
            metadata.pop(PROMETHEUS_THROUGHPUT_UNIT_METADATA_KEY, None)
            resource.metadata_json = metadata
            configured_prometheus_throughput_unit_mappings[resource_id] = None
            continue
        raw_label_key = metadata.get(PROMETHEUS_SERVICE_LABEL_METADATA_KEY)
        try:
            label_key = clean_prometheus_service_label_key(raw_label_key)
            if not label_key:
                raise ValueError("Configure an exact Prometheus service label before mapping throughput.")
            cleaned_unit = clean_prometheus_throughput_unit(unit, resource.external_id)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        metadata[PROMETHEUS_THROUGHPUT_UNIT_METADATA_KEY] = cleaned_unit
        resource.metadata_json = metadata
        configured_prometheus_throughput_unit_mappings[resource_id] = cleaned_unit
    record_audit(db, user, "integration.resources_selected", "integration", connection.id, {
        "selected_count": len(selected),
        "workflow_mapping_count": sum(bool(any(mapping.values())) for mapping in configured_mappings.values()),
        "status_activity_mapping_count": sum(bool(any(mapping.values())) for mapping in configured_activity_mappings.values()),
        "velocity_effort_mapping_count": sum(bool(field_id) for field_id in configured_effort_mappings.values()),
        "allocation_effort_unit_mapping_count": sum(bool(unit) for unit in configured_allocation_effort_unit_mappings.values()),
        "defect_type_mapping_count": sum(bool(issue_types) for issue_types in configured_defect_mappings.values()),
        "defect_label_mapping_count": sum(bool(labels) for labels in configured_defect_label_mappings.values()),
        "test_case_type_mapping_count": sum(bool(issue_types) for issue_types in configured_test_case_mappings.values()),
        "regression_suite_mapping_count": sum(bool(suite_ids) for suite_ids in configured_regression_suite_mappings.values()),
        "regression_pipeline_definition_mapping_count": sum(bool(definition_ids) for definition_ids in configured_regression_pipeline_mappings.values()),
        "smoke_pipeline_definition_mapping_count": sum(bool(definition_ids) for definition_ids in configured_smoke_pipeline_mappings.values()),
        "incident_type_mapping_count": sum(bool(issue_types) for issue_types in configured_incident_mappings.values()),
        "incident_lifecycle_mapping_count": sum(bool(any(mapping.values())) for mapping in configured_incident_lifecycle_mappings.values()),
        "incident_service_field_mapping_count": sum(bool(field_key) for field_key in configured_incident_service_field_mappings.values()),
        "post_incident_review_type_mapping_count": sum(bool(issue_types) for issue_types in configured_post_incident_review_mappings.values()),
        "story_type_mapping_count": sum(bool(issue_types) for issue_types in configured_story_mappings.values()),
        "change_request_type_mapping_count": sum(bool(issue_types) for issue_types in configured_change_request_mappings.values()),
        "risk_type_mapping_count": sum(bool(issue_types) for issue_types in configured_risk_mappings.values()),
        "change_approval_state_mapping_count": sum(bool(any(mapping.values())) for mapping in configured_change_approval_mappings.values()),
        "prometheus_service_label_mapping_count": sum(bool(label_key) for label_key in configured_prometheus_service_label_mappings.values()),
        "prometheus_outage_threshold_mapping_count": sum(threshold is not None for threshold in configured_prometheus_outage_threshold_mappings.values()),
        "prometheus_p95_objective_mapping_count": sum(objective is not None for objective in configured_prometheus_p95_objective_ms_mappings.values()),
        "prometheus_query_mapping_count": sum(mapping is not None for mapping in configured_prometheus_query_mappings.values()),
        "prometheus_utilization_target_mapping_count": sum(target is not None for target in configured_prometheus_utilization_target_mappings.values()),
        "prometheus_throughput_unit_mapping_count": sum(unit is not None for unit in configured_prometheus_throughput_unit_mappings.values()),
        "celonis_process_mapping_count": len(configured_celonis_process_mappings),
        "posthog_analytics_mapping_count": sum(
            sum(bool(value) for key, value in mapping.items() if key != POSTHOG_CONTENT_PRIVACY_ACK_KEY)
            for mapping in configured_posthog_analytics_mappings.values()
        ),
        "surveymonkey_feedback_mapping_count": sum(mapping is not None for mapping in configured_surveymonkey_feedback_mappings.values()),
        "github_hotfix_task_mapping_count": sum(len(task_names) for task_names in configured_github_hotfix_task_mappings.values()),
        "github_project_sprint_mapping_count": len(configured_github_project_sprint_mappings),
    })
    db.commit()
    return {"connection": _connection_dict(db, connection)}


@router.get("/integrations/{connection_id}/assignee-identities")
def list_provider_assignee_identities(
    connection_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None or connection.status == "disconnected":
        raise HTTPException(status_code=404, detail="Integration not found.")
    user, project, membership = _project_access(db, principal, connection.project_id)
    _require_assignee_mapping_access(user, membership, connection)
    if connection.provider not in {"jira", "azure_devops", "gitlab_ci", "testrail"}:
        raise HTTPException(status_code=422, detail="Provider assignee mapping is supported for Jira, Azure DevOps, GitLab, and TestRail only.")
    records, inventory_error, test_case_error = _current_provider_assignee_records(db, project, connection)
    identities, unmappable, members = _assignee_identity_candidates(db, connection, records if not inventory_error else [])
    db.commit()
    return {
        "status": "unavailable" if inventory_error else "ready",
        "reason": inventory_error,
        "test_case_status": "unavailable" if test_case_error else "ready",
        "test_case_reason": test_case_error,
        "identities": identities,
        "unmappable_assignment_count": unmappable,
        "members": members,
    }


@router.put("/integrations/{connection_id}/assignee-identities")
def map_provider_assignee_identity(
    connection_id: str,
    payload: ProviderIdentityMappingInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None or connection.status != "connected":
        raise HTTPException(status_code=404, detail="Connected integration not found.")
    user, project, membership = _project_access(db, principal, connection.project_id)
    _require_assignee_mapping_access(user, membership, connection)
    if connection.provider not in {"jira", "azure_devops", "gitlab_ci", "testrail"}:
        raise HTTPException(status_code=422, detail="Provider assignee mapping is supported for Jira, Azure DevOps, GitLab, and TestRail only.")
    records, inventory_error, _ = _current_provider_assignee_records(db, project, connection)
    if inventory_error:
        raise HTTPException(status_code=409, detail="A current complete selected provider inventory is required before mapping assignees.")
    candidate = next((row for row in records if str(row.id) == payload.source_record_id), None)
    candidate_payload = candidate.payload if candidate and isinstance(candidate.payload, dict) else {}
    provider_hashes = candidate_payload.get("assignee_provider_identity_hashes")
    if isinstance(provider_hashes, list):
        provider_hash = (
            provider_hashes[payload.identity_index]
            if payload.identity_index < len(provider_hashes)
            else None
        )
    else:
        provider_hash = candidate_payload.get("assignee_provider_identity_hash") if payload.identity_index == 0 else None
    candidates, _, _ = _assignee_identity_candidates(db, connection, records)
    if (
        candidate is None
        or not candidate_payload.get("assignee")
        or not isinstance(provider_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", provider_hash) is None
        or not any(item["source_record_id"] == payload.source_record_id and item["identity_index"] == payload.identity_index and not item["automatic_email_match"] for item in candidates)
    ):
        raise HTTPException(status_code=409, detail="The selected provider identity is no longer a current unmapped assignee candidate. Refresh the inventory and try again.")
    target = db.scalar(
        select(User)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(
            User.id == payload.user_id,
            User.is_active.is_(True),
            WorkspaceMembership.workspace_id == connection.workspace_id,
        )
    )
    if target is None:
        raise HTTPException(status_code=422, detail="Choose an active member of this integration's workspace.")
    mapping = db.scalar(select(ProviderIdentityMapping).where(
        ProviderIdentityMapping.connection_id == connection.id,
        ProviderIdentityMapping.provider_identity_hash == provider_hash,
    ))
    now = datetime.now(timezone.utc)
    if mapping is None:
        mapping = ProviderIdentityMapping(
            workspace_id=connection.workspace_id,
            project_id=project.id,
            connection_id=connection.id,
            provider_identity_hash=provider_hash,
            user_id=target.id,
            mapped_by=user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(mapping)
        db.flush()
        action = "integration.assignee_identity_mapped"
    else:
        mapping.user_id = target.id
        mapping.mapped_by = user.id
        mapping.updated_at = now
        action = "integration.assignee_identity_remapped"
    record_audit(db, user, action, "provider_identity_mapping", mapping.id, {
        "project_id": project.id,
        "connection_id": connection.id,
        "provider": connection.provider,
        "target_user_id": target.id,
    })
    db.commit()
    return {"mapping": {
        "id": mapping.id,
        "source_record_id": candidate.id,
        "user_id": target.id,
        "display_name": target.display_name,
        "provider": connection.provider,
    }}


@router.delete("/integrations/{connection_id}/assignee-identities/{mapping_id}")
def unmap_provider_assignee_identity(
    connection_id: str,
    mapping_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None:
        raise HTTPException(status_code=404, detail="Integration not found.")
    user, project, membership = _project_access(db, principal, connection.project_id)
    _require_assignee_mapping_access(user, membership, connection)
    mapping = db.scalar(select(ProviderIdentityMapping).where(
        ProviderIdentityMapping.id == mapping_id,
        ProviderIdentityMapping.connection_id == connection.id,
        ProviderIdentityMapping.project_id == project.id,
    ))
    if mapping is None:
        raise HTTPException(status_code=404, detail="Provider identity mapping not found.")
    record_audit(db, user, "integration.assignee_identity_unmapped", "provider_identity_mapping", mapping.id, {
        "project_id": project.id,
        "connection_id": connection.id,
        "provider": connection.provider,
    })
    db.delete(mapping)
    db.commit()
    return {"status": "unmapped"}


@router.post("/integrations/{connection_id}/verify")
def verify_project_integration(
    connection_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None or connection.status == "disconnected":
        raise HTTPException(status_code=404, detail="Integration not found.")
    user, _, _ = _project_access(db, principal, connection.project_id)
    _require_usable_integration_connection(connection)
    try:
        credentials = json.loads(decrypt_credentials(connection.credential_ciphertext))
        if connection.provider == "github" and connection.auth_type == "github_app":
            verified = discover_installation(str(credentials.get("installation_id", "")))
        else:
            verified = verify_and_discover(connection.provider, credentials)
    except ConnectorError as exc:
        current = db.execute(select(IntegrationConnection).where(
            IntegrationConnection.id == connection.id,
        ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
        if current is None or current.status == "disconnected":
            raise HTTPException(status_code=409, detail="This integration was disconnected while verification was running.") from None
        current.status = "error"
        current.last_error_code = exc.code
        db.commit()
        raise HTTPException(status_code=400, detail={"code": exc.code, "message": str(exc)}) from None
    connection = db.execute(select(IntegrationConnection).where(
        IntegrationConnection.id == connection.id,
    ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
    if connection is None or connection.status == "disconnected":
        raise HTTPException(status_code=409, detail="This integration was disconnected while verification was running.")
    connection.status = "connected"
    connection.external_account_name = verified.name[:255]
    connection.settings = verified.safe_settings
    connection.last_verified_at = datetime.now(timezone.utc)
    connection.last_error_code = None
    _upsert_resources(db, connection, verified.resources)
    record_audit(db, user, "integration.verified", "integration", connection.id, {"provider": connection.provider})
    db.commit()
    return {"connection": _connection_dict(db, connection)}


@router.delete("/integrations/{connection_id}")
def disconnect_project_integration(
    connection_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None:
        raise HTTPException(status_code=404, detail="Integration not found.")
    user, project, _ = _project_access(db, principal, connection.project_id)
    # NO KEY UPDATE serializes resets/consent but allows imported rows' FK key-share locks.
    db.refresh(project, with_for_update={"key_share": True})
    # Wait for a final worker write before deleting its records/resources.
    db.refresh(connection, with_for_update=True)
    now = datetime.now(timezone.utc)
    provider_revocation = "not_available"
    if connection.provider == "slack":
        previous_account_id = connection.external_account_id
        shared_installation = db.scalar(select(IntegrationConnection.id).where(
            IntegrationConnection.id != connection.id,
            IntegrationConnection.provider == "slack",
            IntegrationConnection.external_account_id == previous_account_id,
            IntegrationConnection.status != "disconnected",
        ).limit(1)) if previous_account_id else None
        if not previous_account_id:
            # Without a stable Slack workspace identity, do not risk revoking a
            # token that may still be used by another project.
            provider_revocation = "not_confirmed"
        elif shared_installation is not None:
            provider_revocation = "retained"
        elif connection.credential_ciphertext:
            try:
                credentials = json.loads(decrypt_credentials(connection.credential_ciphertext))
                token = credentials.get("bot_token") or credentials.get("access_token")
                if token:
                    try:
                        provider_revocation = (
                            "revoked" if revoke_slack_access_token(token) else "already_inactive"
                        )
                    except OAuthProviderError:
                        provider_revocation = "not_confirmed"
                else:
                    provider_revocation = "not_available"
            except Exception:
                provider_revocation = "not_confirmed"
        else:
            provider_revocation = "not_available"
    elif connection.provider == "gitlab_ci":
        previous_account_id = connection.external_account_id
        shared_installation = db.scalar(select(IntegrationConnection.id).where(
            IntegrationConnection.id != connection.id,
            IntegrationConnection.provider == "gitlab_ci",
            IntegrationConnection.external_account_id == previous_account_id,
            IntegrationConnection.status != "disconnected",
        ).limit(1)) if previous_account_id else None
        if not previous_account_id:
            provider_revocation = "not_confirmed"
        elif shared_installation is not None:
            provider_revocation = "retained"
        elif connection.credential_ciphertext:
            try:
                from app.provider_oauth import revoke_gitlab_access_token

                credentials = json.loads(decrypt_credentials(connection.credential_ciphertext))
                token = credentials.get("access_token", "")
                if token:
                    try:
                        provider_revocation = "revoked" if revoke_gitlab_access_token(
                            token, credentials.get("refresh_token", ""),
                        ) else "not_confirmed"
                    except OAuthProviderError:
                        provider_revocation = "not_confirmed"
            except Exception:
                provider_revocation = "not_confirmed"

    connection.credential_ciphertext = ""
    connection.status = "disconnected"
    connection.last_error_code = None
    # Keep a unique tombstone so a later authorization for the same provider
    # account creates a fresh connection rather than reviving old settings.
    connection.external_account_id = f"reset:{connection.id}"[:255]
    connection.external_account_name = ""
    connection.auth_type = ""
    connection.settings = {}
    connection.last_verified_at = None
    connection.last_sync_at = None
    pending_attempts = db.scalars(select(IntegrationOAuthAttempt).where(
        IntegrationOAuthAttempt.project_id == connection.project_id,
        IntegrationOAuthAttempt.provider == connection.provider,
        IntegrationOAuthAttempt.status.in_(("pending", "processing")),
    )).all()
    for attempt in pending_attempts:
        attempt.status = "cancelled"
        attempt.consumed_at = now
        attempt.context_json = {}
        attempt.code_verifier_ciphertext = None
    if connection.provider == "github":
        github_user_attempts = db.scalars(select(IntegrationOAuthAttempt).where(
            IntegrationOAuthAttempt.project_id == connection.project_id,
            IntegrationOAuthAttempt.provider == "github_user_identity",
            IntegrationOAuthAttempt.status.in_(("pending", "processing")),
        )).all()
        for attempt in github_user_attempts:
            if isinstance(attempt.context_json, dict) and attempt.context_json.get("connection_id") == connection.id:
                attempt.status = "cancelled"
                attempt.consumed_at = now
                attempt.context_json = {}
                attempt.code_verifier_ciphertext = None
        db.execute(delete(GitHubUserIdentity).where(GitHubUserIdentity.connection_id == connection.id))
        pending_github_attempts = db.scalars(select(GitHubAppInstallAttempt).where(
            GitHubAppInstallAttempt.project_id == connection.project_id,
            GitHubAppInstallAttempt.status.in_(("pending", "processing")),
        )).all()
        for attempt in pending_github_attempts:
            attempt.status = "cancelled"
            attempt.consumed_at = now
            attempt.return_hash = ""

    # Remove all connection-owned imports, mappings, selected resources and
    # cursors. User-authored requirements and uploaded evidence are untouched.
    source_record_ids = select(SourceRecord.id).where(SourceRecord.connection_id == connection.id)
    db.execute(delete(ProviderEvidenceLink).where(
        ProviderEvidenceLink.source_record_id.in_(source_record_ids),
    ))
    db.execute(delete(AutomationExecutionLink).where(
        AutomationExecutionLink.source_record_id.in_(source_record_ids),
    ))
    db.execute(delete(SourceRecord).where(SourceRecord.connection_id == connection.id))
    db.execute(delete(ProviderIdentityMapping).where(ProviderIdentityMapping.connection_id == connection.id))
    db.execute(delete(IntegrationSyncRun).where(IntegrationSyncRun.connection_id == connection.id))
    db.execute(delete(IntegrationResource).where(IntegrationResource.connection_id == connection.id))
    record_audit(db, user, "integration.disconnected", "integration", connection.id, {
        "provider": connection.provider,
        "provider_revocation": provider_revocation,
    })
    db.commit()
    return {"status": "disconnected", "provider_revocation": provider_revocation}


@router.post("/integrations/{connection_id}/sync")
def queue_integration_sync(
    connection_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    connection = db.get(IntegrationConnection, connection_id)
    if connection is None or connection.status != "connected":
        raise HTTPException(status_code=404, detail="Connected integration not found.")
    user, _, _ = _project_access(db, principal, connection.project_id)
    _require_usable_integration_connection(connection)
    selected_count = db.scalar(select(IntegrationResource.id).where(
        IntegrationResource.connection_id == connection.id,
        IntegrationResource.selected.is_(True),
    ).limit(1))
    if selected_count is None:
        raise HTTPException(status_code=409, detail="Select at least one provider resource before syncing.")
    active_run = db.scalar(select(IntegrationSyncRun).where(
        IntegrationSyncRun.connection_id == connection.id,
        IntegrationSyncRun.status.in_(("queued", "running")),
    ).order_by(IntegrationSyncRun.started_at.desc()))
    if active_run is not None:
        db.commit()
        return {"run": {"id": active_run.id, "status": active_run.status}}
    run = IntegrationSyncRun(connection_id=connection.id, status="queued")
    db.add(run)
    db.flush()
    record_audit(db, user, "integration.sync_queued", "integration", connection.id, {"sync_run_id": run.id})
    db.commit()
    try:
        from app.worker import sync_integration

        sync_integration.delay(run.id)
    except Exception:
        run.status = "failed"
        run.error_code = "sync_queue_unavailable"
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=503, detail="The source sync queue is unavailable. Try again shortly.") from None
    return {"run": {"id": run.id, "status": run.status}}


@router.get("/projects/{project_id}/source-records")
def list_project_source_records(
    project_id: str,
    object_type: str | None = None,
    limit: int = 200,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _project_access(db, principal, project_id)
    query = select(SourceRecord).where(SourceRecord.project_id == project_id)
    if object_type:
        query = query.where(SourceRecord.object_type == object_type[:80])
    rows = db.scalars(query.order_by(SourceRecord.source_updated_at.desc().nullslast(), SourceRecord.ingested_at.desc()).limit(max(1, min(limit, 500)))).all()
    db.commit()
    return {"records": [{
        "id": row.id,
        "connection_id": row.connection_id,
        "resource_id": row.resource_id,
        "object_type": row.object_type,
        "external_id": row.external_id,
        "title": row.title,
        "url": row.external_url,
        "payload": row.payload,
        "source_created_at": row.source_created_at.isoformat() if row.source_created_at else None,
        "source_updated_at": row.source_updated_at.isoformat() if row.source_updated_at else None,
        "ingested_at": row.ingested_at.isoformat() if row.ingested_at else None,
    } for row in rows]}


@router.get("/projects/{project_id}/sync-runs")
def list_project_sync_runs(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _, _, _ = _project_access(db, principal, project_id)
    rows = db.execute(
        select(IntegrationSyncRun, IntegrationConnection.provider)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationSyncRun.connection_id)
        .where(IntegrationConnection.project_id == project_id)
        .order_by(IntegrationSyncRun.started_at.desc())
        .limit(100)
    ).all()
    db.commit()
    return {"runs": [{
        "id": run.id,
        "connection_id": run.connection_id,
        "provider": provider,
        "status": run.status,
        "records_seen": run.records_seen,
        "records_saved": run.records_saved,
        "error_code": run.error_code,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    } for run, provider in rows]}
