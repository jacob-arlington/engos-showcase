"""Bounded, read-only provider ingestion into normalized project source records."""

import hashlib
import json
import math
import os
import re
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlunparse

import httpx

from app.artifact_ingestion import EvidenceParseError, MAX_ARTIFACT_BYTES, MAX_JUNIT_CASES, MAX_JUNIT_TIMING_CASES, parse_evidence
from app.github_junit import read_junit_artifact, read_sarif_artifact, read_coverage_artifact
from app.github_sbom_attestation import (
    GITHUB_SBOM_ATTESTATION_SYNC_BUDGET_SECONDS,
    MAX_GITHUB_RELEASE_ASSET_INVENTORY,
    MAX_GITHUB_SBOM_ASSETS_PER_REPOSITORY,
    SBOM_ASSET_NAMING_POLICY,
    download_sbom_release_asset,
    is_declared_sbom_asset_name,
    verify_sbom_release_asset,
)
from app.bamboohr_workforce import (
    BAMBOOHR_WORKFORCE_FIELDS,
    BAMBOOHR_WORKFORCE_MAX_EMPLOYEES,
    BAMBOOHR_WORKFORCE_MAX_PAGES,
    BAMBOOHR_WORKFORCE_PAGE_SIZE,
    BAMBOOHR_WORKFORCE_SNAPSHOT,
    BAMBOOHR_WORKFORCE_SYNC,
    aggregate_employee_roster,
    clean_bamboohr_company_domain,
)
from app.integration_connectors import (
    ConnectorError,
    _aws_signed_request,
    _azure_token,
    _basic,
    _bearer,
    _bamboohr_base,
    _celonis_base,
    _celonis_page_items,
    _celonis_token,
    _custom_url,
    _prometheus_private_url,
    _posthog_base,
    _gcp_token,
    _ado_auth,
    _jira_api_base,
    _jira_auth,
    _jira_web_base,
    _google_token,
    _json,
    _json_with_response,
    _require,
    _surveymonkey_base,
    _testrail_api_url,
)
from app.celonis_process import aggregate_process_events, clean_process_mapping, process_mapping_fingerprint
from app.posthog_analytics import (
    POSTHOG_CONTENT_PRIVACY_ACK_KEY,
    POSTHOG_CONTENT_PROPERTY_MAPPING_KEY,
    POSTHOG_MAPPING_METADATA_KEY,
    clean_posthog_event_mapping,
    posthog_content_property_sql_expression,
    posthog_event_sql_literal,
    posthog_mapping_fingerprint,
)
from app.surveymonkey_feedback import (
    SURVEYMONKEY_FEEDBACK_WINDOW_DAYS,
    SURVEYMONKEY_MAPPING_METADATA_KEY,
    SURVEYMONKEY_RATING_QUESTIONS_KEY,
    aggregate_surveymonkey_rating_rollup,
    clean_surveymonkey_feedback_mapping,
    discover_numeric_rating_questions,
    surveymonkey_mapping_fingerprint,
)
from app.teams_collaboration import (
    TEAMS_COLLABORATION_MAPPING_METADATA_KEY,
    TEAMS_COLLABORATION_OBJECT_TYPE,
    TEAMS_COLLABORATION_WINDOW_DAYS,
    aggregate_teams_participation,
    clean_teams_collaboration_mapping,
    teams_collaboration_mapping_fingerprint,
)
from app.integration_velocity import VELOCITY_EFFORT_FIELDS
from app.github_projects import (
    GITHUB_PROJECT_RESOURCE_TYPE,
    MAX_GITHUB_PROJECT_COMPLETED_ITERATIONS,
    MAX_GITHUB_PROJECT_CURRENT_ITERATIONS,
    MAX_GITHUB_PROJECT_ITEMS,
    MAX_GITHUB_PROJECT_STATUS_EVENTS,
    github_project_sprint_records,
)
from app.models import IntegrationConnection, IntegrationResource
from app.prometheus_semantics import (
    PROMETHEUS_HISTORY_EXPECTED_SAMPLES,
    PROMETHEUS_HISTORY_MAX_SERIES,
    PROMETHEUS_HISTORY_STEP_SECONDS,
    PROMETHEUS_HISTORY_WINDOW_SECONDS,
    PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY,
    PROMETHEUS_SERVICE_LABEL_METADATA_KEY,
    clean_prometheus_service_label_key,
    configured_prometheus_outage_threshold,
    configured_prometheus_query_mapping,
    configured_prometheus_throughput_unit,
    configured_prometheus_utilization_target_percent,
    prometheus_availability_value_limit,
    prometheus_history_mapping_fingerprint,
    prometheus_query_mapping_fingerprint,
    prometheus_service_identity,
    prometheus_utilization_mapping_fingerprint,
)
from app.work_item_semantics import (
    change_request_classification_fingerprint,
    clean_incident_service_identity,
    configured_test_case_types,
    configured_incident_service_field,
    defect_type_classification_fingerprint,
    incident_type_classification_fingerprint,
    incident_lifecycle_classification_fingerprint,
    incident_service_field_classification_fingerprint,
    risk_type_classification_fingerprint,
    is_defect_work_item,
    is_incident_work_item,
    is_test_case_work_item,
    story_classification_fingerprint,
    test_case_type_classification_fingerprint,
)


MAX_RECORDS_PER_RESOURCE = 100
MAX_GITHUB_RERUN_ATTEMPT_CHECKS = 50
MAX_AZURE_PIPELINE_TEST_RUNS = 1000
MAX_TEAMS_COLLABORATION_MEMBERS = 10_000
MAX_TEAMS_COLLABORATION_MEMBER_PAGES = 20
MAX_TEAMS_COLLABORATION_CHANNELS = 1_000
MAX_TEAMS_COLLABORATION_CHANNEL_PAGES = 20
MAX_TEAMS_COLLABORATION_MESSAGES_PER_CHANNEL = 5_000
MAX_TEAMS_COLLABORATION_MESSAGE_PAGES_PER_CHANNEL = 100
MAX_TEAMS_COLLABORATION_TOTAL_MESSAGES = 25_000
MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE = 5000
STATUS_HISTORY_PAGE_SIZE = 1000
MAX_STATUS_HISTORY_PAGES = 5
MAX_ADO_HISTORY_ISSUES_PER_RESOURCE = 25
MAX_ADO_HISTORY_UPDATES_PER_ITEM = 100
MAX_ADO_HISTORY_REQUEST_WORKERS = 8
ADO_PULL_REQUESTS_PER_PAGE = 100
MAX_AZURE_DEVOPS_PULL_REQUESTS_PER_PROJECT = 1000
MAX_LINKED_WORK_ITEMS_PER_ITEM = 200
MAX_JIRA_SPRINTS_PER_BOARD = 12
MAX_JIRA_SPRINT_ISSUES = 100
MAX_ADO_ITERATIONS = 100
MAX_ADO_ITERATION_WORK_ITEMS = 100
MAX_ADO_CAPACITY_TEAM_MEMBERS = 500
GITHUB_BRANCHES_PER_PAGE = 100
MAX_GITHUB_BRANCHES_PER_REPOSITORY = 1000
GITHUB_BRANCH_RULES_PER_PAGE = 100
MAX_GITHUB_BRANCH_RULES_PER_BRANCH = 500
GITHUB_REQUIRED_CHECKS_PER_PAGE = 100
MAX_GITHUB_REQUIRED_CHECK_RECORDS = 1000
MAX_GITHUB_REQUIRED_CHECK_BINDINGS_PER_BRANCH = 500
GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_PAGE = 100
MAX_GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_REPOSITORY = 1000
GITHUB_DEPLOYMENTS_PER_PAGE = 50
MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY = 50
GITHUB_PULL_REQUESTS_PER_PAGE = 100
MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY = 1000
GITHUB_PULL_REQUEST_REVIEWS_PER_PAGE = 100
MAX_GITHUB_PULL_REQUEST_REVIEWS_PER_PULL_REQUEST = 500
MAX_GITHUB_REVIEWED_PULL_REQUESTS_PER_REPOSITORY = 5
GITLAB_MERGE_REQUESTS_PER_PAGE = 100
MAX_GITLAB_MERGE_REQUESTS_PER_PROJECT = 1000
MAX_GITLAB_REVIEWED_MERGE_REQUESTS_PER_PROJECT = 5
GITLAB_ISSUES_PER_PAGE = 100
MAX_GITLAB_ISSUES_PER_PROJECT = 1000
GITLAB_MILESTONES_PER_PAGE = 100
MAX_GITLAB_MILESTONES_PER_PROJECT = 1000
GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PAGE = 100
MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT = 1000
GITLAB_DEPLOYMENTS_PER_PAGE = 100
MAX_GITLAB_DEPLOYMENTS_PER_PROJECT = 1000
GITLAB_PIPELINES_PER_PAGE = 50
MAX_GITLAB_PIPELINES_PER_PROJECT = 100
MAX_ARGOCD_DEPLOYMENT_HISTORY_PER_APPLICATION = 100
GITHUB_WORKFLOWS_PER_PAGE = 100
MAX_GITHUB_WORKFLOWS_PER_REPOSITORY = 500
GITHUB_CODE_SCANNING_PER_PAGE = 100
MAX_GITHUB_CODE_SCANNING_ALERTS_PER_REPOSITORY = 500
MAX_GITHUB_CODE_SCANNING_ANALYSES_PER_REPOSITORY = 100
MAX_GITHUB_SECRET_SCANNING_ALERTS_PER_REPOSITORY = 500
GITHUB_DEPENDABOT_PER_PAGE = 100
MAX_GITHUB_DEPENDABOT_ALERTS_PER_REPOSITORY = 500
MAX_GITHUB_RELEASE_ATTESTATIONS_PER_REPOSITORY = 5
GITHUB_RELEASE_ATTESTATION_TIMEOUT_SECONDS = 20
GITHUB_RELEASE_ATTESTATION_SYNC_BUDGET_SECONDS = 60
MAX_TESTRAIL_RUNS_PER_PROJECT = 500
MAX_TESTRAIL_ACTIVE_TESTS_PER_PROJECT = 5000
MAX_TESTRAIL_COMPLETED_RUNS_PER_PROJECT = 500
TESTRAIL_ITEMS_PER_PAGE = 250
MAX_TESTRAIL_CASE_RESULT_RUNS_PER_PROJECT = 25
MAX_TESTRAIL_CASE_RESULTS_PER_PROJECT = 5000
MAX_CELONIS_PROCESS_EVENTS_PER_RESOURCE = 10000
CELONIS_PROCESS_PAGE_SIZE = 500
MAX_CELONIS_PROCESS_PAGES = MAX_CELONIS_PROCESS_EVENTS_PER_RESOURCE // CELONIS_PROCESS_PAGE_SIZE
POSTHOG_ANALYTICS_WINDOW_DAYS = 30
POSTHOG_FEATURE_FLAG_PAGE_SIZE = 100
MAX_POSTHOG_FEATURE_FLAGS = 1000
MAX_POSTHOG_FEATURE_FLAG_PAGES = MAX_POSTHOG_FEATURE_FLAGS // POSTHOG_FEATURE_FLAG_PAGE_SIZE
MAX_AZURE_TEST_CASE_RESULT_RUNS_PER_PROJECT = 25
MAX_AZURE_TEST_CASE_RESULTS_PER_PROJECT = 5000
AZURE_TEST_CASE_RESULTS_PER_PAGE = 1000
AZURE_PIPELINE_DEFINITIONS_PER_PAGE = 100
MAX_AZURE_PIPELINE_DEFINITIONS = 500
MAX_PIPELINE_ARTIFACT_RUNS_PER_RESOURCE = 25
MAX_PIPELINE_ARTIFACTS_PER_RUN = 100
MAX_PIPELINE_ARTIFACTS_PER_RESOURCE = 1000
MAX_TEXT = 12000
SONARQUBE_METRIC_KEYS = (
    "alert_status",
    "sqale_rating",
    "software_quality_maintainability_rating",
    "sqale_index",
    "software_quality_maintainability_remediation_effort",
    "open_issues",
    "ncloc",
    "code_smells",
    "bugs",
    "vulnerabilities",
    "coverage",
    "duplicated_lines_density",
    "security_hotspots",
)


@dataclass(frozen=True)
class IngestedRecord:
    object_type: str
    external_id: str
    title: str
    external_url: str | None
    payload: dict[str, Any]
    source_created_at: datetime | None = None
    source_updated_at: datetime | None = None


def _date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _provider_date_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()[:40]
    return normalized or None


def _jira_due_date_text(value: Any) -> str | None:
    normalized = _provider_date_text(value)
    # Jira serializes its date-only due-date changelog as a SQL midnight value.
    if normalized and re.fullmatch(r"\d{4}-\d{2}-\d{2} 00:00:00(?:\.0+)?", normalized):
        try:
            return datetime.fromisoformat(normalized).date().isoformat()
        except ValueError:
            pass
    return normalized


def _date_with_timezone(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _jira_history_date(value: Any) -> datetime | None:
    # Jira bulk changelogs use epoch milliseconds, unlike issue timestamps.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None
    return _date_with_timezone(value)


def _elapsed_seconds(start: Any, end: Any) -> float | None:
    """Derive a duration only from two valid, timezone-bearing provider timestamps."""
    started_at = _date_with_timezone(start)
    ended_at = _date_with_timezone(end)
    if started_at is None or ended_at is None:
        return None
    duration = (ended_at - started_at).total_seconds()
    if not math.isfinite(duration) or duration < 0:
        return None
    return round(duration, 3)


def _jira_release_datetime(value: Any) -> datetime | None:
    parsed = _date(value)
    if parsed is not None:
        return parsed
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            timestamp = float(value)
            if abs(timestamp) > 10_000_000_000:
                timestamp /= 1000
            return datetime.fromtimestamp(timestamp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _slack_timestamp(value: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    if isinstance(value, str):
        return value[:limit]
    if isinstance(value, dict):
        return " ".join(_text(child, limit) for child in value.values())[:limit]
    if isinstance(value, list):
        return " ".join(_text(child, limit) for child in value)[:limit]
    return "" if value is None else str(value)[:limit]


def _safe_url(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.hostname:
            return None
        return urlunparse(("https", parsed.netloc.rsplit("@", 1)[-1], parsed.path, "", "", ""))[:2000]
    except ValueError:
        return None


def _record(kind: str, external_id: Any, title: Any, payload: dict[str, Any], url: Any = None, created: Any = None, updated: Any = None) -> IngestedRecord | None:
    if external_id is None:
        return None
    return IngestedRecord(
        object_type=kind,
        external_id=str(external_id)[:255],
        title=_text(title, 500),
        external_url=_safe_url(url),
        payload=payload,
        source_created_at=_date(created),
        source_updated_at=_date(updated),
    )


def _pipeline_artifact_record(
    provider: str,
    resource_id: str,
    run_id: str,
    run_title: Any,
    run_created_at: Any,
    run_updated_at: Any,
    run_branch: Any,
    run_revision: Any,
    artifact: Any,
) -> IngestedRecord | None:
    """Persist artifact metadata only; never store provider download locations or bytes."""
    if provider not in {"azure_pipelines", "github_actions"} or not isinstance(artifact, dict):
        return None
    raw_id = artifact.get("id")
    artifact_id = str(raw_id) if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
    name = re.sub(r"[\x00-\x1f\x7f]", " ", _text(artifact.get("name"), 180)).strip()
    if not artifact_id.isdigit() or len(artifact_id) > 20 or int(artifact_id) < 1 or not name:
        return None

    size_bytes: int | None = None
    expired: bool | None = None
    artifact_created: datetime | None = None
    artifact_updated: datetime | None = None
    expires_at: datetime | None = None
    artifact_type: str | None = None
    if provider == "github_actions":
        raw_size = artifact.get("size_in_bytes")
        if isinstance(raw_size, bool) or not isinstance(raw_size, int) or raw_size < 0:
            return None
        if type(artifact.get("expired")) is not bool:
            return None
        size_bytes = raw_size
        expired = artifact["expired"]
        artifact_created = _date_with_timezone(artifact.get("created_at"))
        artifact_updated = _date_with_timezone(artifact.get("updated_at")) or artifact_created
        expires_at = _date_with_timezone(artifact.get("expires_at")) if artifact.get("expires_at") else None
        if artifact_created is None or (artifact.get("expires_at") and expires_at is None):
            return None
        workflow_run = artifact.get("workflow_run")
        if isinstance(workflow_run, dict) and workflow_run.get("id") is not None:
            raw_run_id = workflow_run["id"]
            if isinstance(raw_run_id, bool) or str(raw_run_id) != run_id:
                return None
    else:
        resource = artifact.get("resource") if isinstance(artifact.get("resource"), dict) else {}
        raw_type = resource.get("type")
        if raw_type is not None:
            if not isinstance(raw_type, str) or len(raw_type) > 80 or any(ord(char) < 32 for char in raw_type):
                return None
            artifact_type = raw_type.strip() or None

    external_id = f"{resource_id}#{run_id}#{artifact_id}"
    if len(external_id) > 255:
        return None
    branch = re.sub(r"[\x00-\x1f\x7f]", " ", _text(run_branch, 255)).strip() or None
    revision = re.sub(r"[\x00-\x1f\x7f]", " ", _text(run_revision, 128)).strip() or None
    run_name = re.sub(r"[\x00-\x1f\x7f]", " ", _text(run_title, 160)).strip() or "Completed build"
    payload = {
        "source": provider,
        "run_id": run_id,
        "artifact_id": artifact_id,
        "artifact_name": name,
        "artifact_type": artifact_type,
        "size_bytes": size_bytes,
        "expired": expired,
        "artifact_created_at": artifact_created.isoformat() if artifact_created else None,
        "artifact_updated_at": artifact_updated.isoformat() if artifact_updated else None,
        "expires_at": expires_at.isoformat() if expires_at else None,
        "branch": branch,
        "revision": revision,
    }
    source_created = artifact_created or _date_with_timezone(run_created_at)
    source_updated = artifact_updated or source_created or _date_with_timezone(run_updated_at)
    return _record(
        "pipeline_artifact",
        external_id,
        f"{run_name} · {name}",
        payload,
        None,
        source_created.isoformat() if source_created else None,
        source_updated.isoformat() if source_updated else None,
    )


def _email_identity_hash(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().casefold()
    if not normalized or normalized.count("@") != 1 or any(character.isspace() for character in normalized):
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _provider_identity_hash(provider: str, value: Any) -> str | None:
    if not isinstance(provider, str) or provider.casefold() not in {"jira", "azure_devops", "gitlab", "testrail"}:
        return None
    normalized_provider = provider.casefold()
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    identity = str(value).strip()
    if not identity or len(identity) > 512 or any(ord(character) < 32 for character in identity):
        return None
    if normalized_provider == "gitlab":
        if not identity.isdigit() or len(identity) > 20 or int(identity) < 1:
            return None
        identity = str(int(identity))
    return hashlib.sha256(f"{normalized_provider}-user:{identity.casefold()}".encode("utf-8")).hexdigest()


def _github_identity_hash(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    identity = str(value).strip()
    if not identity.isdigit() or int(identity) < 1:
        return None
    return hashlib.sha256(f"github-user:{int(identity)}".encode("utf-8")).hexdigest()


def build_defect_inventory_records(
    provider: str,
    resource: IntegrationResource,
    sync_run_id: str,
    records: list[IngestedRecord],
) -> list[IngestedRecord]:
    """Build a privacy-safe, per-sync defect aggregate from a complete selected project inventory."""
    resource_type = str(getattr(resource, "resource_type", "") or "")
    provider_id = str(provider or "").casefold()
    source = "gitlab" if provider_id == "gitlab_ci" else provider_id
    if not (
        (source == "jira" and resource_type == "board_project")
        or (source == "azure_devops" and resource_type == "ado_project")
        or (source == "gitlab" and resource_type == "gitlab_project")
    ):
        return []

    inventory_markers = [row for row in records if row.object_type == "work_item_sync"]
    inventory = inventory_markers[0].payload if len(inventory_markers) == 1 and isinstance(inventory_markers[0].payload, dict) else {}
    work_item_ids = inventory.get("work_item_ids")
    provider_is_expected = str(inventory.get("source") or "").casefold() == source
    valid_ids = (
        isinstance(work_item_ids, list)
        and all(isinstance(item_id, str) and item_id.strip() for item_id in work_item_ids)
        and len(set(work_item_ids)) == len(work_item_ids)
    )
    complete = (
        len(inventory_markers) == 1
        and provider_is_expected
        and inventory.get("status") == "completed"
        and inventory.get("work_item_inventory_complete") is True
        and valid_ids
        and isinstance(sync_run_id, str)
        and bool(sync_run_id.strip())
        and bool(str(getattr(resource, "id", "") or "").strip())
    )

    item_rows = [row for row in records if row.object_type == "work_item"]
    by_id: dict[str, IngestedRecord] = {}
    for item in item_rows:
        if item.external_id in by_id:
            complete = False
        by_id[item.external_id] = item
        payload = item.payload if isinstance(item.payload, dict) else {}
        if str(payload.get("source") or "").casefold() != source:
            complete = False
        issue_type = payload.get("issue_type")
        if not isinstance(issue_type, str) or not issue_type.strip():
            complete = False

    if valid_ids and set(by_id) != set(work_item_ids):
        complete = False

    defect_count = 0
    open_defect_count = 0
    closed_defect_count = 0
    classification_fingerprint = defect_type_classification_fingerprint(
        getattr(resource, "metadata_json", None)
    )
    terminal_states = {"closed", "resolved", "completed", "done", "removed", "fixed", "cancelled", "canceled", "merged"}
    if complete:
        for item_id in work_item_ids:
            payload = by_id[item_id].payload
            if not is_defect_work_item(
                payload.get("issue_type"),
                getattr(resource, "metadata_json", None),
                payload.get("labels"),
            ):
                continue
            state = payload.get("status") or payload.get("state")
            if not isinstance(state, str) or not state.strip():
                complete = False
                break
            defect_count += 1
            if state.strip().casefold() in terminal_states:
                closed_defect_count += 1
            else:
                open_defect_count += 1

    observed_at = datetime.now(timezone.utc).isoformat()
    resource_id = str(getattr(resource, "id", "") or "")
    safe_resource_name = _text(getattr(resource, "name", None) or "selected project", 180)
    snapshot_id = f"{resource_id}:{sync_run_id}" if complete else None
    result: list[IngestedRecord] = []
    if snapshot_id:
        snapshot = _record(
            "defect_inventory_snapshot",
            snapshot_id,
            "Defect inventory aggregate",
            {
                "source": source,
                "sync_run_id": sync_run_id,
                "captured_at": observed_at,
                "inventory_complete": True,
                "work_item_count": len(work_item_ids),
                "defect_count": defect_count,
                "open_defect_count": open_defect_count,
                "closed_defect_count": closed_defect_count,
                "type_classification_fingerprint": classification_fingerprint,
            },
            created=observed_at,
            updated=observed_at,
        )
        if snapshot is not None:
            result.append(snapshot)
        else:
            complete = False
            snapshot_id = None

    marker_payload: dict[str, Any] = {
        "source": source,
        "sync_run_id": str(sync_run_id or "")[:80],
        "status": "completed" if complete and snapshot_id else "partial",
        "inventory_complete": bool(complete and snapshot_id),
        "type_classification_fingerprint": classification_fingerprint,
    }
    if snapshot_id:
        marker_payload["snapshot_id"] = snapshot_id
    else:
        marker_payload["availability_reason"] = "The latest selected inventory is incomplete or a configured defect workflow state is unavailable."
    marker = _record(
        "defect_inventory_sync",
        getattr(resource, "external_id", None),
        f"{safe_resource_name} defect inventory sync",
        marker_payload,
        getattr(resource, "url", None),
        updated=observed_at,
    )
    if marker is not None:
        result.append(marker)
    return result


def _jira_status_history_records(
    client: httpx.Client,
    base: str,
    project_ref: str,
    auth: Any,
    issue_ids: list[str],
    issue_keys_by_id: dict[str, str],
    web_base: str | None = None,
) -> list[IngestedRecord]:
    """Fetch bounded Jira status history and persist only normalized status transitions."""
    endpoint = f"{base}/rest/api/3/changelog/bulkfetch"
    records: list[IngestedRecord] = []
    status = "completed"
    error_code: str | None = None
    events_seen = 0
    unusable_events = 0
    next_page_token: str | None = None
    seen_tokens: set[str] = set()

    if issue_ids:
        for page_index in range(MAX_STATUS_HISTORY_PAGES):
            remaining = MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE - events_seen
            if remaining <= 0:
                status = "partial"
                break
            request_body: dict[str, Any] = {
                "issueIdsOrKeys": issue_ids[:MAX_RECORDS_PER_RESOURCE],
                "fieldIds": ["status", "duedate"],
                "maxResults": min(STATUS_HISTORY_PAGE_SIZE, remaining),
            }
            if next_page_token:
                request_body["nextPageToken"] = next_page_token
            try:
                response = _json(client, "POST", endpoint, auth=auth, json=request_body)
            except ConnectorError as error:
                status = "unavailable"
                error_code = error.code
                break

            changelog_groups = response.get("issueChangeLogs") if isinstance(response, dict) else None
            if not isinstance(changelog_groups, list):
                status = "unavailable"
                error_code = "provider_invalid_response"
                break

            for group in changelog_groups:
                if not isinstance(group, dict):
                    continue
                issue_ref = _text(group.get("issueId"), 255)
                issue_key = issue_keys_by_id.get(issue_ref)
                if not issue_key:
                    continue
                histories = group.get("changeHistories")
                if not isinstance(histories, list):
                    continue
                for history in histories:
                    if not isinstance(history, dict):
                        continue
                    changed_at = _jira_history_date(history.get("created"))
                    history_id = _text(history.get("id"), 128)
                    if not history_id and changed_at is not None:
                        history_id = changed_at.isoformat()
                    items = history.get("items")
                    if not isinstance(items, list):
                        continue
                    for item_index, item in enumerate(items):
                        if not isinstance(item, dict):
                            continue
                        field_id = str(item.get("fieldId") or "").casefold()
                        field_name = str(item.get("field") or "").casefold()
                        is_status_field = field_id == "status" or field_name == "status"
                        is_due_date_field = field_id == "duedate" or field_name in {"due date", "duedate"}
                        if not is_status_field and not is_due_date_field:
                            continue
                        from_status = _text(item.get("fromString"), 255).strip()
                        to_status = _text(item.get("toString"), 255).strip()
                        if changed_at is None or (is_status_field and not to_status):
                            unusable_events += 1
                            continue
                        external_id = f"${issue_key}:${history_id or 'history'}:${item_index}"
                        if is_status_field:
                            record = _record(
                                "work_item_transition",
                                external_id,
                                f"${issue_key} status change",
                                {
                                    "source": "jira",
                                    "work_item_id": issue_key,
                                    "from_status": from_status,
                                    "to_status": to_status,
                                    "changed_at": changed_at.isoformat(),
                                },
                                f"{web_base or base}/browse/{quote(issue_key, safe='-')}",
                                changed_at.isoformat(),
                                changed_at.isoformat(),
                            )
                            if record:
                                records.append(record)
                                events_seen += 1
                        if is_due_date_field:
                            due_date_record = _record(
                                "work_item_due_date_transition",
                                f"{external_id}:duedate",
                                f"${issue_key} due date change",
                                {
                                    "source": "jira",
                                    "work_item_id": issue_key,
                                    "from_due_date": _jira_due_date_text(item.get("fromString")),
                                    "to_due_date": _jira_due_date_text(item.get("toString")),
                                    "changed_at": changed_at.isoformat(),
                                },
                                f"{web_base or base}/browse/{quote(issue_key, safe='-')}",
                                changed_at.isoformat(),
                                changed_at.isoformat(),
                            )
                            if due_date_record:
                                records.append(due_date_record)
                                events_seen += 1
                        if events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE:
                            break
                    if events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE:
                        break
                if events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE:
                    break

            token = response.get("nextPageToken") if isinstance(response, dict) else None
            if not token:
                break
            if not isinstance(token, str) or token in seen_tokens:
                status = "partial"
                break
            seen_tokens.add(token)
            if events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE or page_index == MAX_STATUS_HISTORY_PAGES - 1:
                status = "partial"
                break
            next_page_token = token

    if unusable_events and status == "completed":
        status = "partial"
    observed_at = datetime.now(timezone.utc)
    marker_payload: dict[str, Any] = {
        "source": "jira",
        "status": status,
        "events_seen": events_seen,
        "issues_seen": len(issue_ids),
        "due_date_history_complete": status == "completed",
    }
    if unusable_events:
        marker_payload["unusable_events"] = unusable_events
    if status == "partial":
        marker_payload["truncated"] = True
    if error_code:
        marker_payload["error_code"] = error_code
    marker = _record(
        "work_item_history_sync",
        project_ref,
        "Jira work-item transition history sync",
        marker_payload,
        endpoint,
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    if marker:
        records.append(marker)
    return records


def _jira_linked_work_item_ids(issue_links: Any) -> tuple[list[str], bool]:
    if not isinstance(issue_links, list):
        return [], False
    linked_ids: list[str] = []
    complete = len(issue_links) < MAX_LINKED_WORK_ITEMS_PER_ITEM
    for link in issue_links[:MAX_LINKED_WORK_ITEMS_PER_ITEM]:
        if not isinstance(link, dict):
            complete = False
            continue
        found_target = False
        for direction in ("inwardIssue", "outwardIssue"):
            target = link.get(direction)
            if target is None:
                continue
            found_target = True
            target_id = target.get("key") or target.get("id") if isinstance(target, dict) else None
            if isinstance(target_id, bool) or not isinstance(target_id, (str, int)) or not str(target_id).strip():
                complete = False
                continue
            linked_ids.append(str(target_id)[:255])
        if not found_target:
            complete = False
    return list(dict.fromkeys(linked_ids)), complete


def _ado_linked_work_item_ids(relations: Any) -> tuple[list[str], bool]:
    if not isinstance(relations, list):
        return [], False
    linked_ids: list[str] = []
    complete = len(relations) < MAX_LINKED_WORK_ITEMS_PER_ITEM
    for relation in relations[:MAX_LINKED_WORK_ITEMS_PER_ITEM]:
        if not isinstance(relation, dict):
            complete = False
            continue
        relation_type = relation.get("rel")
        target_url = relation.get("url")
        if isinstance(relation_type, str) and relation_type.startswith("System.LinkTypes."):
            match = re.search(r"/_apis/wit/workitems/([0-9]+)(?:[/?#]|$)", str(target_url or ""), re.IGNORECASE)
            if match is None:
                complete = False
            else:
                linked_ids.append(match.group(1))
    return list(dict.fromkeys(linked_ids)), complete


def _jira_records(client: httpx.Client, connection: IntegrationConnection, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    base = _jira_api_base(credentials)
    web_base = _jira_web_base(credentials)
    auth = _jira_auth(credentials)
    metadata = resource.metadata_json or {}
    project_ref = str(metadata.get("key") or resource.external_id)
    project_ref = project_ref.replace('"', '\\"')
    service_field = configured_incident_service_field(metadata)
    work_item_fields = ["summary", "description", "status", "issuetype", "priority", "assignee", "labels", "issuelinks", "created", "updated", "startdate", "duedate"]
    # Jira Cloud exposes Start date as a tenant-specific custom date field.
    start_date_field = None
    try:
        field_catalog = _json(client, "GET", f"{base}/rest/api/3/field", auth=auth)
    except ConnectorError:
        field_catalog = []
    start_date_fields = [
        field["id"] for field in field_catalog if isinstance(field, dict)
        and str(field.get("name", "")).strip().casefold() == "start date"
        and isinstance(field.get("schema"), dict) and field["schema"].get("type") == "date"
        and re.fullmatch(r"customfield_\d+", str(field.get("id", "")))
    ] if isinstance(field_catalog, list) else []
    if len(start_date_fields) == 1:
        start_date_field = start_date_fields[0]
        work_item_fields.append(start_date_field)
    if service_field:
        work_item_fields.append(service_field)
    response = _json(client, "POST", f"{base}/rest/api/3/search/jql", auth=auth, json={
        "jql": f'project = "{project_ref}" ORDER BY updated DESC',
        "fields": work_item_fields,
        "maxResults": MAX_RECORDS_PER_RESOURCE,
    })
    search_response_valid = isinstance(response, dict) and isinstance(response.get("issues"), list)
    issues = response.get("issues", []) if search_response_valid else []
    records = []
    work_item_ids: list[str] = []
    test_case_ids: list[str] = []
    test_case_types = configured_test_case_types(resource.metadata_json)
    risk_type_fingerprint = risk_type_classification_fingerprint(resource.metadata_json)
    work_item_types_known = True
    blocker_labels_complete = True
    history_issue_ids: list[str] = []
    history_issue_keys: dict[str, str] = {}
    for issue in issues[:MAX_RECORDS_PER_RESOURCE]:
        if not isinstance(issue, dict):
            continue
        fields = issue.get("fields") or {}
        if not isinstance(fields, dict):
            fields = {}
        labels = fields.get("labels")
        if not isinstance(labels, list) or any(not isinstance(label, str) for label in labels):
            blocker_labels_complete = False
        key = issue.get("key") or issue.get("id")
        if key is not None:
            issue_key = _text(key, 255)
            issue_id = _text(issue.get("id") or key, 255)
            if issue_id not in history_issue_keys:
                history_issue_ids.append(issue_id)
            history_issue_keys[issue_id] = issue_key
            history_issue_keys[issue_key] = issue_key
        status = (fields.get("status") or {}).get("name")
        issue_type_field = fields.get("issuetype")
        issue_type = issue_type_field.get("name") if isinstance(issue_type_field, dict) else None
        if not isinstance(issue_type, str) or not issue_type.strip():
            work_item_types_known = False
        linked_work_item_ids, linked_work_item_ids_complete = _jira_linked_work_item_ids(fields.get("issuelinks"))
        incident_type_fingerprint = incident_type_classification_fingerprint(resource.metadata_json)
        incident_lifecycle_fingerprint = incident_lifecycle_classification_fingerprint(resource.metadata_json)
        incident_service_field_fingerprint = incident_service_field_classification_fingerprint(metadata)
        change_request_fingerprint = change_request_classification_fingerprint(resource.metadata_json)
        service_identity = (
            clean_incident_service_identity(fields.get(service_field))
            if service_field and is_incident_work_item(issue_type, metadata)
            else None
        )
        priority = (fields.get("priority") or {}).get("name")
        assignee_data = fields.get("assignee") if isinstance(fields.get("assignee"), dict) else {}
        assignee_display_name = assignee_data.get("displayName")
        assignee_email = assignee_data.get("emailAddress")
        record = _record("work_item", key, f"{key} · {fields.get('summary', '')}", {
            "source": "jira", "status": status, "issue_type": issue_type, "priority": priority,
            "assignee": _text(assignee_display_name, 255).strip() or None,
            "assignee_identity_hash": _email_identity_hash(assignee_email),
            "assignee_provider_identity_hash": _provider_identity_hash("jira", assignee_data.get("accountId")),
            "labels": fields.get("labels", []),
            "linked_work_item_ids": linked_work_item_ids,
            "linked_work_item_ids_complete": linked_work_item_ids_complete,
            "incident_type_classification_fingerprint": incident_type_fingerprint,
            "incident_lifecycle_classification_fingerprint": incident_lifecycle_fingerprint,
            "incident_service_field_fingerprint": incident_service_field_fingerprint,
            **({"service_identity": service_identity} if service_identity else {}),
            "change_request_classification_fingerprint": change_request_fingerprint,
            "risk_type_classification_fingerprint": risk_type_fingerprint,
            "description": _text(fields.get("description")), "start_date": fields.get(start_date_field) if start_date_field else fields.get("startdate"), "due_date": fields.get("duedate"),
        }, f"{web_base}/browse/{quote(str(key), safe='-')}", fields.get("created"), fields.get("updated"))
        if record:
            records.append(record)
            work_item_ids.append(record.external_id)
        if record and is_test_case_work_item(issue_type, resource.metadata_json):
            test_case = _record("test_case", key, f"{key} · {fields.get('summary', '')}", {
                "source": "jira",
                "status": status,
                "assignee": _text(assignee_display_name, 255).strip() or None,
                "assignee_identity_hash": _email_identity_hash(assignee_email),
                "assignee_provider_identity_hash": _provider_identity_hash("jira", assignee_data.get("accountId")),
            }, f"{web_base}/browse/{quote(str(key), safe='-')}", fields.get("created"), fields.get("updated"))
            if test_case:
                records.append(test_case)
                test_case_ids.append(test_case.external_id)

    inventory_complete = (
        search_response_valid
        and response.get("isLast") is True
        and not response.get("nextPageToken")
        and len(issues) <= MAX_RECORDS_PER_RESOURCE
        and len(work_item_ids) == len(issues)
        and work_item_types_known
    )
    work_item_sync = _record("work_item_sync", project_ref, "Jira work-item inventory sync", {
        "source": "jira",
        "status": "completed" if inventory_complete else "partial",
        "work_item_ids": work_item_ids,
        "work_item_inventory_complete": inventory_complete,
        "jira_blocker_labels_complete": inventory_complete and blocker_labels_complete,
        "work_items_seen": len(work_item_ids),
        "incident_type_classification_fingerprint": incident_type_classification_fingerprint(resource.metadata_json),
        "incident_lifecycle_classification_fingerprint": incident_lifecycle_classification_fingerprint(resource.metadata_json),
        "incident_service_field_fingerprint": incident_service_field_classification_fingerprint(metadata),
        "story_classification_fingerprint": story_classification_fingerprint(resource.metadata_json),
        "change_request_classification_fingerprint": change_request_classification_fingerprint(resource.metadata_json),
        "risk_type_classification_fingerprint": risk_type_fingerprint,
    }, f"{base}/rest/api/3/search/jql", updated=datetime.now(timezone.utc).isoformat())
    if work_item_sync:
        records.append(work_item_sync)
    if test_case_types:
        test_case_sync = _record("jira_test_case_sync", project_ref, "Jira Test Case inventory sync", {
            "source": "jira",
            "status": "completed" if inventory_complete else "partial",
            "test_case_ids": test_case_ids,
            "test_case_inventory_complete": inventory_complete,
            "test_cases_seen": len(test_case_ids),
            "work_items_seen": len(work_item_ids),
            "type_classification_fingerprint": test_case_type_classification_fingerprint(resource.metadata_json),
        }, f"{base}/rest/api/3/search/jql", updated=datetime.now(timezone.utc).isoformat())
        if test_case_sync:
            records.append(test_case_sync)

    versions_url = f"{base}/rest/api/3/project/{quote(project_ref, safe='')}/version"
    inventory_status = "completed"
    inventory_error: str | None = None
    versions: list[Any] = []
    versions_inventory_complete = False
    provider_total_count: int | None = None
    try:
        version_response = _json(
            client,
            "GET",
            versions_url,
            auth=auth,
            params={"startAt": 0, "maxResults": MAX_RECORDS_PER_RESOURCE},
        )
        if isinstance(version_response, dict) and isinstance(version_response.get("values"), list):
            raw_versions = version_response["values"]
            versions = raw_versions[:MAX_RECORDS_PER_RESOURCE]
            total = version_response.get("total")
            total_is_valid = type(total) is int and total >= 0
            if total_is_valid:
                provider_total_count = total
            versions_inventory_complete = (
                len(raw_versions) <= MAX_RECORDS_PER_RESOURCE
                and version_response.get("isLast") is not False
                and (total is None or (total_is_valid and total == len(raw_versions)))
                and (version_response.get("isLast") is True or (total_is_valid and total == len(raw_versions)))
            )
        else:
            inventory_status = "unavailable"
            inventory_error = "provider_invalid_response"
    except ConnectorError as error:
        # Version inventory is an optional metric source; it must not discard a
        # successfully fetched Jira work-item snapshot.
        inventory_status = "unavailable"
        inventory_error = error.code

    release_ids: list[str] = []
    invalid_release_record = False
    for version in versions:
        if not isinstance(version, dict):
            invalid_release_record = True
            continue
        version_id = version.get("id")
        if isinstance(version_id, bool) or not str(version_id or "").isdigit() or int(version_id or 0) < 1:
            invalid_release_record = True
            continue
        name = version.get("name")
        released = version.get("released") is True
        archived = version.get("archived") is True
        payload: dict[str, Any] = {
            "source": "jira",
            "version_id": _text(version_id, 255),
            "released": released,
            "archived": archived,
        }
        release_date = _jira_release_datetime(version.get("releaseDate"))
        if release_date is not None and version.get("releaseDateSet") is not False:
            payload["release_date"] = release_date.isoformat()
        if version.get("released") is False and version.get("releaseDateSet") is not False and release_date is not None:
            payload["planned_at"] = release_date.isoformat()
        record = _record("release", version_id, name, payload, version.get("self"))
        if record is None or record.external_id in release_ids:
            invalid_release_record = True
            continue
        release_ids.append(record.external_id)
        records.append(record)

    inventory_complete = (
        inventory_status == "completed"
        and versions_inventory_complete
        and not invalid_release_record
        and len(release_ids) == len(versions)
    )
    if inventory_status == "completed" and not inventory_complete:
        inventory_status = "partial"
    observed_at = datetime.now(timezone.utc)
    sync_payload: dict[str, Any] = {
        "source": "jira",
        "status": inventory_status,
        "records_seen": len(release_ids),
        "release_ids": release_ids,
        "inventory_complete": inventory_complete,
    }
    if provider_total_count is not None:
        sync_payload["provider_total_count"] = provider_total_count
    if inventory_error:
        sync_payload["error_code"] = inventory_error
    sync_record = _record(
        "release_sync",
        project_ref,
        "Jira version inventory sync",
        sync_payload,
        versions_url,
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    if sync_record:
        records.append(sync_record)
    records.extend(_jira_status_history_records(
        client,
        base,
        project_ref,
        auth,
        history_issue_ids,
        history_issue_keys,
        web_base,
    ))
    return records


def _sprint_progress_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "total_items": len(items),
        "completed_items": sum(item.get("state") == "completed" for item in items),
        "in_progress_items": sum(item.get("state") == "in_progress" for item in items),
        "not_started_items": sum(item.get("state") == "not_started" for item in items),
        "unmapped_items": sum(item.get("state") == "unknown" for item in items),
        "blocked_items": sum(item.get("blocked") is True for item in items),
    }


def _jira_carryover_evidence(
    client: httpx.Client, base: str, auth: Any, board_id: str, project_ref: str,
    sprint: dict[str, Any], issues: list[dict[str, Any]], sprint_field_id: str | None,
) -> dict[str, Any]:
    """Reconstruct current members' membership and status at the preceding actual close."""
    evidence: dict[str, Any] = {
        "carryover_available": False, "carryover_item_ids": [],
        "carryover_basis": "jira_changelog_at_previous_actual_complete_date",
    }
    started = _date_with_timezone(sprint.get("startDate"))
    if started is None:
        return evidence
    try:
        inventory = _json(client, "GET", f"{base}/rest/agile/1.0/board/{board_id}/sprint", auth=auth,
            params={"state": "closed", "startAt": 0, "maxResults": MAX_RECORDS_PER_RESOURCE})
        values = inventory.get("values") if isinstance(inventory, dict) else None
        if not isinstance(values, list) or len(values) > MAX_RECORDS_PER_RESOURCE:
            return evidence
        total = inventory.get("total")
        if not (inventory.get("isLast") is True or (type(total) is int and total == len(values))):
            return evidence
        previous = []
        for value in values:
            if not isinstance(value, dict) or str(value.get("state")).casefold() != "closed":
                return evidence
            finished = _date_with_timezone(value.get("completeDate"))
            if finished is None or not re.fullmatch(r"\d{1,12}", str(value.get("id") or "")):
                return evidence
            if finished <= started:
                previous.append((finished, str(value["id"])))
        if not previous:
            evidence["carryover_available"] = True
            return evidence
        previous.sort(reverse=True)
        finished, previous_id = previous[0]
        if len(previous) > 1 and previous[1][0] == finished:
            return evidence
        evidence.update(previous_sprint_id=previous_id, previous_finish=finished.isoformat())
        candidates: dict[str, dict[str, Any]] = {}
        seen_ids: set[str] = set()
        for issue in issues:
            if not isinstance(issue, dict):
                return evidence
            issue_id = str(issue.get("id") or "")
            fields = issue.get("fields")
            if not issue_id or issue_id in seen_ids or not isinstance(fields, dict):
                return evidence
            seen_ids.add(issue_id)
            created = _date_with_timezone(fields.get("created"))
            if created is None:
                return evidence
            if created <= finished:
                candidates[issue_id] = fields
        if not candidates:
            evidence["carryover_available"] = True
            return evidence
        if not sprint_field_id:
            return evidence

        statuses = _json(client, "GET", f"{base}/rest/api/3/project/{quote(project_ref, safe='')}/statuses", auth=auth)
        if not isinstance(statuses, list):
            return evidence
        category_by_id: dict[str, str] = {}
        for work_type in statuses:
            entries = work_type.get("statuses") if isinstance(work_type, dict) else None
            if not isinstance(entries, list):
                return evidence
            for status in entries:
                if not isinstance(status, dict) or not isinstance(status.get("statusCategory"), dict):
                    return evidence
                status_id, category = str(status.get("id") or ""), status["statusCategory"].get("key")
                if not status_id or category not in {"new", "indeterminate", "done"}:
                    return evidence
                if status_id in category_by_id and category_by_id[status_id] != category:
                    return evidence
                category_by_id[status_id] = category
        status_names: dict[str, list[tuple[datetime, str, str]]] = {}
        status_ids: dict[str, list[tuple[datetime, str, str]]] = {}
        membership_changes, complete = _jira_estimate_changes(
            client, base, auth, list(candidates), sprint_field_id, "Sprint", status_names, status_ids)
        if not complete:
            return evidence
        carried: list[str] = []
        for issue_id, fields in candidates.items():
            membership = fields.get(sprint_field_id)
            if not isinstance(membership, list) or any(not isinstance(value, dict) or not value.get("id") for value in membership):
                return evidence
            member_ids = {str(value["id"]) for value in membership}
            later = sorted((change for change in membership_changes.get(issue_id, []) if change[0] > finished), key=lambda change: change[0])
            if later:
                old = later[0][1]
                if old is None or old == "":
                    member_ids = set()
                elif isinstance(old, str) and re.fullmatch(r"\s*\d+(?:\s*,\s*\d+)*\s*", old):
                    member_ids = {value.strip() for value in old.split(",")}
                else:
                    return evidence
            if previous_id not in member_ids:
                continue
            status = fields.get("status")
            if not isinstance(status, dict):
                return evidence
            status_id = str(status.get("id") or "")
            later_states = sorted((change for change in status_ids.get(issue_id, []) if change[0] > finished), key=lambda change: change[0])
            if later_states:
                status_id = later_states[0][1]
            if status_id not in category_by_id:
                return evidence
            if category_by_id[status_id] != "done":
                carried.append(issue_id)
        evidence.update(carryover_available=True, carryover_item_ids=sorted(carried))
    except ConnectorError:
        pass
    return evidence


def _jira_sprint_progress_records(
    client: httpx.Client,
    resource: IntegrationResource,
    base: str,
    auth: Any,
    board_id: str,
    project_ref: str,
    estimate_field_id: str | None = None,
) -> list[IngestedRecord]:
    """Persist bounded current Jira sprint membership and status-category evidence."""
    endpoint = f"{base}/rest/agile/1.0/board/{quote(board_id, safe='')}/sprint"
    response = _json(client, "GET", endpoint, auth=auth, params={
        "state": "active", "startAt": 0, "maxResults": MAX_RECORDS_PER_RESOURCE,
    })
    values = response.get("values") if isinstance(response, dict) else None
    if not isinstance(values, list):
        raise ConnectorError("provider_invalid_response", "Jira returned an invalid active sprint inventory.")
    total = response.get("total") if isinstance(response, dict) else None
    inventory_complete = (
        isinstance(total, int) and not isinstance(total, bool) and total == len(values)
    ) or (isinstance(response, dict) and response.get("isLast") is True)
    current_sprints: list[dict[str, Any]] = []
    for value in values:
        if not isinstance(value, dict):
            inventory_complete = False
            continue
        if str(value.get("state") or "").casefold() == "active":
            current_sprints.append(value)
    if len(current_sprints) > MAX_JIRA_SPRINTS_PER_BOARD:
        inventory_complete = False
    current_sprints = current_sprints[:MAX_JIRA_SPRINTS_PER_BOARD]

    sprint_field_id = None
    if current_sprints:
        try:
            fields = _json(client, "GET", f"{base}/rest/api/3/field", auth=auth)
            sprint_fields = [field.get("id") for field in fields if isinstance(field, dict)
                and isinstance(field.get("schema"), dict)
                and field["schema"].get("custom") == "com.pyxis.greenhopper.jira:gh-sprint"] if isinstance(fields, list) else []
            if len(sprint_fields) == 1 and isinstance(sprint_fields[0], str) and re.fullmatch(r"customfield_\d+", sprint_fields[0]):
                sprint_field_id = sprint_fields[0]
        except ConnectorError:
            pass

    project_jql = f'project = {project_ref}' if project_ref.isdigit() else f'project = "{project_ref}"'
    observed_at = datetime.now(timezone.utc).isoformat()
    records: list[IngestedRecord] = []
    sprint_ids: list[str] = []
    board_blocker_labels_complete = True
    for sprint in current_sprints:
        sprint_id = str(sprint.get("id") or "")
        if not re.fullmatch(r"\d{1,12}", sprint_id):
            inventory_complete = False
            continue
        external_id = f"{board_id}:{sprint_id}"
        sprint_ids.append(external_id)
        issue_response = _json(
            client,
            "GET",
            f"{endpoint}/{quote(sprint_id, safe='')}/issue",
            auth=auth,
            params={
                "startAt": 0,
                "maxResults": MAX_JIRA_SPRINT_ISSUES,
                "jql": project_jql,
                "fields": "summary,status,labels,created" + (f",{estimate_field_id}" if estimate_field_id else "") + (f",{sprint_field_id}" if sprint_field_id else ""),
            },
        )
        issues = issue_response.get("issues") if isinstance(issue_response, dict) else None
        if not isinstance(issues, list):
            raise ConnectorError("provider_invalid_response", "Jira returned invalid active sprint membership data.")
        issue_total = issue_response.get("total") if isinstance(issue_response, dict) else None
        membership_complete = (
            isinstance(issue_total, int) and not isinstance(issue_total, bool) and issue_total <= len(issues)
        ) or (isinstance(issue_response, dict) and issue_response.get("isLast") is True)
        if len(issues) > MAX_JIRA_SPRINT_ISSUES:
            membership_complete = False

        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        blocker_labels_complete = True
        for issue in issues[:MAX_JIRA_SPRINT_ISSUES]:
            if not isinstance(issue, dict):
                membership_complete = False
                continue
            issue_id = str(issue.get("id") or issue.get("key") or "").strip()
            if not issue_id or len(issue_id) > 255 or issue_id in seen_ids:
                membership_complete = False
                continue
            seen_ids.add(issue_id)
            fields = issue.get("fields") if isinstance(issue.get("fields"), dict) else {}
            status = fields.get("status") if isinstance(fields.get("status"), dict) else {}
            category = status.get("statusCategory") if isinstance(status.get("statusCategory"), dict) else {}
            category_key = str(category.get("key") or "").strip().casefold()
            state = {
                "done": "completed",
                "indeterminate": "in_progress",
                "new": "not_started",
            }.get(category_key, "unknown")
            raw_labels = fields.get("labels")
            labels_complete = isinstance(raw_labels, list) and all(isinstance(value, str) for value in raw_labels)
            blocker_labels_complete = blocker_labels_complete and labels_complete
            labels = raw_labels if isinstance(raw_labels, list) else []
            blocked = (
                str(status.get("name") or "").strip().casefold() == "blocked"
                or any(isinstance(value, str) and value.strip().casefold() == "blocked" for value in labels)
            )
            estimate = fields.get(estimate_field_id) if estimate_field_id else None
            points = None
            if isinstance(estimate, (int, float)) and not isinstance(estimate, bool):
                if math.isfinite(estimate) and estimate >= 0:
                    points = float(estimate)
            items.append({"id": issue_id, "key": " ".join(_text(issue.get("key"), 80).split()) or None,
                          "title": " ".join(_text(fields.get("summary"), 180).split()) or None,
                          "state": state, "blocked": blocked, "estimate": points, "estimate_unit_code": "SP" if estimate_field_id else None})

        counts = _sprint_progress_counts(items)
        carryover = _jira_carryover_evidence(client, base, auth, board_id, project_ref, sprint, issues, sprint_field_id)
        carryover["carryover_available"] = carryover["carryover_available"] and membership_complete
        snapshot_payload = {
            "source": "jira",
            "board_id": board_id,
            "sprint_id": sprint_id,
            "state": "active",
            "start_date": _date(sprint.get("startDate")).isoformat() if _date(sprint.get("startDate")) else None,
            "end_date": _date(sprint.get("endDate")).isoformat() if _date(sprint.get("endDate")) else None,
            "items": items,
            "membership_complete": membership_complete,
            "done_mapping_available": True,
            "not_started_mapping_available": True,
            "phase_mapping_available": True,
            "blocked_mapping_available": blocker_labels_complete,
            "state_mapping_complete": counts["unmapped_items"] == 0,
            **carryover,
            **counts,
        }
        snapshot = _record(
            "sprint_progress_snapshot",
            external_id,
            " ".join(_text(sprint.get("name"), 128).split()) or f"Jira active sprint {sprint_id}",
            snapshot_payload,
            sprint.get("self"),
            sprint.get("startDate"),
            observed_at,
        )
        if snapshot:
            records.append(snapshot)
        board_blocker_labels_complete = board_blocker_labels_complete and blocker_labels_complete

        history_snapshot = _record(
            "sprint_carryover_snapshot", f"{external_id}:{carryover.get('previous_sprint_id') or 'none'}",
            f"Jira sprint {sprint_id} carry-over", {
                "source": "jira", "current_sprint_id": sprint_id,
                "current_item_ids": sorted(seen_ids), **carryover,
            }, updated=observed_at,
        )
        if history_snapshot:
            records.append(history_snapshot)

    marker = _record(
        "sprint_progress_sync",
        board_id,
        resource.name,
        {
            "source": "jira",
            "status": "completed",
            "board_id": board_id,
            "sprint_ids": sprint_ids,
            "inventory_complete": inventory_complete,
            "done_mapping_available": True,
            "not_started_mapping_available": True,
            "phase_mapping_available": True,
            "blocked_mapping_available": inventory_complete and board_blocker_labels_complete,
            "records_seen": len(records),
        },
        getattr(resource, "url", None),
        updated=observed_at,
    )
    if marker:
        records.append(marker)
    return records


def _jira_estimate_changes(
    client: httpx.Client,
    base: str,
    auth: Any,
    issue_references: list[str],
    field_id: str,
    field_name: str,
    status_changes: dict[str, list[tuple[datetime, str, str]]] | None = None,
    status_ids: dict[str, list[tuple[datetime, str, str]]] | None = None,
) -> tuple[dict[str, list[tuple[datetime, Any]]], bool]:
    """Fetch complete, bounded changelog evidence for reconstructing estimates at sprint close."""
    references = list(dict.fromkeys(issue_references[:MAX_JIRA_SPRINT_ISSUES]))
    histories_by_issue: dict[str, list[tuple[datetime, Any]]] = {}
    if not references:
        return histories_by_issue, True
    if len(references) != len(issue_references):
        return histories_by_issue, False

    endpoint = f"{base}/rest/api/3/changelog/bulkfetch"
    complete = True
    events_seen = 0
    next_page_token: str | None = None
    seen_tokens: set[str] = set()
    for page_index in range(MAX_STATUS_HISTORY_PAGES):
        remaining = MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE - events_seen
        if remaining <= 0:
            complete = False
            break
        request_body: dict[str, Any] = {
            "issueIdsOrKeys": references,
            "fieldIds": [field_id, "status"] if status_changes is not None else [field_id],
            "maxResults": min(STATUS_HISTORY_PAGE_SIZE, remaining),
        }
        if next_page_token:
            request_body["nextPageToken"] = next_page_token
        try:
            response = _json(client, "POST", endpoint, auth=auth, json=request_body)
        except ConnectorError:
            return {}, False

        groups = response.get("issueChangeLogs") if isinstance(response, dict) else None
        if not isinstance(groups, list):
            return {}, False
        for group in groups:
            if not isinstance(group, dict):
                complete = False
                continue
            issue_reference = str(group.get("issueId") or "")
            if issue_reference not in references:
                complete = False
                continue
            histories = group.get("changeHistories")
            if not isinstance(histories, list):
                complete = False
                continue
            for history in histories:
                if not isinstance(history, dict):
                    complete = False
                    continue
                items = history.get("items")
                if not isinstance(items, list):
                    complete = False
                    continue
                changed_at = _jira_history_date(history.get("created"))
                for item in items:
                    if not isinstance(item, dict):
                        complete = False
                        continue
                    changed_field_id = str(item.get("fieldId") or "").casefold()
                    changed_field_name = str(item.get("field") or "").casefold()
                    if status_changes is not None and (changed_field_id == "status" or changed_field_name == "status"):
                        if changed_at is None or not item.get("toString"):
                            complete = False
                        else:
                            status_changes.setdefault(issue_reference, []).append((changed_at, str(item.get("fromString") or ""), str(item["toString"])))
                            if status_ids is not None:
                                if not item.get("from") or not item.get("to"):
                                    complete = False
                                else:
                                    status_ids.setdefault(issue_reference, []).append((changed_at, str(item["from"]), str(item["to"])))
                            events_seen += 1
                        continue
                    if changed_field_id != field_id.casefold() and changed_field_name != field_name.casefold():
                        continue
                    if changed_at is None or not any(key in item for key in ("from", "fromString", "to", "toString")):
                        complete = False
                        continue
                    previous_value = item.get("from") if "from" in item else item.get("fromString")
                    histories_by_issue.setdefault(issue_reference, []).append((changed_at, previous_value))
                    events_seen += 1
                    if events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE:
                        complete = False
                        break
                if events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE:
                    break
            if events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE:
                break

        token = response.get("nextPageToken") if isinstance(response, dict) else None
        if not token:
            break
        if not isinstance(token, str) or token in seen_tokens:
            complete = False
            break
        seen_tokens.add(token)
        if page_index == MAX_STATUS_HISTORY_PAGES - 1 or events_seen >= MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE:
            complete = False
            break
        next_page_token = token

    return histories_by_issue, complete


def _jira_sprint_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    """Ingest a bounded Jira Scrum-board sprint inventory and normalized point totals."""
    base = _jira_api_base(credentials)
    board_id = resource.external_id
    metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
    project_ref = str(metadata.get("project_key") or metadata.get("project_ref") or "")
    if not re.fullmatch(r"\d{1,12}", board_id) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", project_ref):
        raise ConnectorError("invalid_source_resource", "The selected Jira Scrum board scope is incomplete or invalid.")
    auth = _jira_auth(credentials)
    try:
        configuration = _json(client, "GET", f"{base}/rest/agile/1.0/board/{quote(board_id, safe='')}/configuration", auth=auth)
    except ConnectorError:
        progress_records = _jira_sprint_progress_records(client, resource, base, auth, board_id, project_ref)
        reason = "Jira sprint progress synced, but the board estimate configuration is unavailable; Team Velocity needs configuration access."
        marker = _record("sprint_velocity_sync", board_id, resource.name, {
            "source": "jira", "status": "completed", "board_id": board_id,
            "sprint_ids": [], "availability_reason": reason,
        }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
        return progress_records + ([marker] if marker else [])
    estimation = configuration.get("estimation") if isinstance(configuration, dict) else None
    estimation = estimation if isinstance(estimation, dict) else {}
    field = estimation.get("field") if isinstance(estimation.get("field"), dict) else {}
    field_id = str(field.get("fieldId") or "")
    field_name = str(field.get("displayName") or "")[:128]
    if (
        str(estimation.get("type") or "").casefold() != "field"
        or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,127}", field_id)
        or re.search(r"\bstory\s*points?\b", field_name.casefold()) is None
    ):
        progress_records = _jira_sprint_progress_records(client, resource, base, auth, board_id, project_ref)
        reason = "The selected Jira Scrum board does not expose a field named Story Points; other estimate units are not converted to story points."
        marker = _record("sprint_velocity_sync", board_id, resource.name, {
            "source": "jira", "status": "completed", "board_id": board_id,
            "sprint_ids": [], "availability_reason": reason,
        }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
        return progress_records + ([marker] if marker else [])

    progress_records = _jira_sprint_progress_records(client, resource, base, auth, board_id, project_ref, field_id)
    sprint_endpoint = f"{base}/rest/agile/1.0/board/{quote(board_id, safe='')}/sprint"
    sprint_response = _json(client, "GET", sprint_endpoint, auth=auth, params={
        "state": "closed", "startAt": 0, "maxResults": MAX_RECORDS_PER_RESOURCE,
    })
    sprint_values = sprint_response.get("values") if isinstance(sprint_response, dict) else None
    if not isinstance(sprint_values, list):
        raise ConnectorError("provider_invalid_response", "Jira returned an invalid sprint inventory.")
    sprint_total = sprint_response.get("total") if isinstance(sprint_response, dict) else None
    inventory_complete = (
        isinstance(sprint_total, int) and not isinstance(sprint_total, bool) and sprint_total <= len(sprint_values)
    ) or (isinstance(sprint_response, dict) and sprint_response.get("isLast") is True)
    selected_sprints = sprint_values[:MAX_RECORDS_PER_RESOURCE]
    if isinstance(sprint_total, int) and not isinstance(sprint_total, bool) and sprint_total > len(sprint_values):
        latest_start = max(0, sprint_total - MAX_RECORDS_PER_RESOURCE)
        latest_response = _json(client, "GET", sprint_endpoint, auth=auth, params={
            "state": "closed", "startAt": latest_start, "maxResults": MAX_RECORDS_PER_RESOURCE,
        })
        latest_values = latest_response.get("values") if isinstance(latest_response, dict) else None
        if not isinstance(latest_values, list):
            raise ConnectorError("provider_invalid_response", "Jira returned an invalid paginated sprint inventory.")
        selected_sprints = latest_values[:MAX_RECORDS_PER_RESOURCE]
        latest_total = latest_response.get("total") if isinstance(latest_response, dict) else None
        inventory_complete = (
            isinstance(latest_total, int) and not isinstance(latest_total, bool)
            and latest_start + len(selected_sprints) >= latest_total
        ) or (isinstance(latest_response, dict) and latest_response.get("isLast") is True)

    closed_sprints = [item for item in selected_sprints if isinstance(item, dict) and str(item.get("state") or "").casefold() == "closed"]
    closed_sprints.sort(key=lambda item: _date(item.get("completeDate")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    closed_sprints = closed_sprints[:MAX_JIRA_SPRINTS_PER_BOARD]
    records: list[IngestedRecord] = list(progress_records)
    sprint_ids: list[str] = []
    jql_project = f'project = {project_ref}' if project_ref.isdigit() else f'project = "{project_ref}"'

    for sprint in closed_sprints:
        sprint_id = str(sprint.get("id") or "")
        if not re.fullmatch(r"\d{1,12}", sprint_id):
            continue
        external_id = f"{board_id}:{sprint_id}"
        sprint_ids.append(external_id)
        start_date = _date(sprint.get("startDate"))
        end_date = _date(sprint.get("endDate"))
        complete_date = _date_with_timezone(sprint.get("completeDate"))
        issue_response = _json(client, "GET", f"{base}/rest/agile/1.0/board/{quote(board_id, safe='')}/sprint/{quote(sprint_id, safe='')}/issue", auth=auth, params={
            "startAt": 0,
            "maxResults": MAX_JIRA_SPRINT_ISSUES,
            "jql": jql_project,
            "fields": ",".join(("status", "resolutiondate", field_id)),
        })
        issues = issue_response.get("issues") if isinstance(issue_response, dict) else None
        if not isinstance(issues, list):
            raise ConnectorError("provider_invalid_response", "Jira returned invalid sprint membership data.")
        issue_total = issue_response.get("total") if isinstance(issue_response, dict) else None
        membership_complete = (
            isinstance(issue_total, int) and not isinstance(issue_total, bool) and issue_total <= len(issues)
        ) or (isinstance(issue_response, dict) and issue_response.get("isLast") is True)
        issue_count = issue_total if isinstance(issue_total, int) and not isinstance(issue_total, bool) and issue_total >= len(issues) else len(issues)
        issue_references: list[str] = []
        for issue in issues[:MAX_JIRA_SPRINT_ISSUES]:
            if not isinstance(issue, dict):
                continue
            reference = str(issue.get("id") or issue.get("key") or "")
            if reference:
                issue_references.append(reference)
        status_changes: dict[str, list[tuple[datetime, str, str]]] = {}
        estimate_changes, estimate_snapshot_complete = _jira_estimate_changes(
            client, base, auth, issue_references, field_id, field_name, status_changes,
        ) if complete_date is not None else ({}, False)
        estimate_snapshot_complete = (
            estimate_snapshot_complete
            and len(issue_references) == len(issues[:MAX_JIRA_SPRINT_ISSUES])
        )
        committed_points = 0.0
        completed_points = 0.0
        estimated_issue_count = 0
        completed_issue_count = 0
        completion_date_unknown = 0
        for issue_index, issue in enumerate(issues[:MAX_JIRA_SPRINT_ISSUES]):
            fields = issue.get("fields") if isinstance(issue, dict) and isinstance(issue.get("fields"), dict) else {}
            reference = issue_references[issue_index] if issue_index < len(issue_references) else ""
            estimate = fields.get(field_id)
            if estimate_snapshot_complete and complete_date is not None:
                later_changes = [
                    (changed_at, previous_value)
                    for changed_at, previous_value in estimate_changes.get(reference, [])
                    if changed_at > complete_date
                ]
                if later_changes:
                    later_changes.sort(key=lambda change: change[0])
                    estimate = later_changes[0][1]
            else:
                estimate = None
            if not isinstance(estimate, bool) and estimate is not None:
                try:
                    numeric_estimate = float(estimate)
                except (TypeError, ValueError, OverflowError):
                    numeric_estimate = float("nan")
                if math.isfinite(numeric_estimate) and numeric_estimate >= 0:
                    committed_points += numeric_estimate
                    estimated_issue_count += 1
                else:
                    numeric_estimate = None
            else:
                numeric_estimate = None

            status = fields.get("status") if isinstance(fields.get("status"), dict) else {}
            category = status.get("statusCategory") if isinstance(status.get("statusCategory"), dict) else {}
            is_done = str(category.get("key") or "").casefold() == "done" or str(status.get("name") or "").strip().casefold() in {
                "done", "closed", "resolved", "complete", "completed", "released", "accepted", "verified",
            }
            if not is_done:
                continue
            resolution_date = _date_with_timezone(fields.get("resolutiondate"))
            if resolution_date is None and complete_date is not None and estimate_snapshot_complete:
                transitions = sorted(status_changes.get(reference, []), key=lambda event: event[0])
                if transitions and transitions[-1][2].casefold() == str(status.get("name") or "").casefold():
                    # A proven completion after close is excluded, not an unknown timestamp.
                    resolution_date = transitions[-1][0]
            if resolution_date is None:
                completion_date_unknown += 1
            elif complete_date is not None and resolution_date <= complete_date:
                completed_issue_count += 1
                if numeric_estimate is not None:
                    completed_points += numeric_estimate

        reasons: list[str] = []
        if not inventory_complete:
            reasons.append("incomplete_sprint_inventory")
        if complete_date is None:
            reasons.append("missing_actual_sprint_completion_date")
        if not estimate_snapshot_complete:
            reasons.append("incomplete_estimate_snapshot")
        if not membership_complete:
            reasons.append("incomplete_sprint_membership")
        if issue_count == 0:
            reasons.append("empty_sprint_membership")
        if estimated_issue_count < issue_count:
            reasons.append("missing_story_point_estimates")
        if completion_date_unknown:
            reasons.append("missing_completion_timestamps")
        payload = {
            "source": "jira",
            "board_id": board_id,
            "board_name": resource.name,
            "sprint_id": sprint_id,
            "state": "closed",
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "complete_date": complete_date.isoformat() if complete_date else None,
            "issue_count": issue_count,
            "estimated_issue_count": estimated_issue_count,
            "completed_issue_count": completed_issue_count,
            "completion_date_unknown_count": completion_date_unknown,
            "committed_points": round(committed_points, 4),
            "completed_points": round(completed_points, 4),
            "estimate_field_id": field_id,
            "estimate_field_name": field_name,
            "estimate_snapshot_basis": "jira_changelog_at_actual_sprint_complete_date",
            "estimate_as_of": complete_date.isoformat() if complete_date else None,
            "estimate_snapshot_complete": estimate_snapshot_complete,
            "membership_complete": membership_complete,
            "sprint_inventory_complete": inventory_complete,
            "velocity_eligible": not reasons,
            "eligibility_reasons": reasons,
        }
        snapshot = _record(
            "sprint_snapshot", external_id, sprint.get("name") or f"Sprint {sprint_id}", payload,
            sprint.get("self"), sprint.get("startDate"), sprint.get("completeDate"),
        )
        if snapshot:
            records.append(snapshot)

    marker_reason = None
    if not inventory_complete:
        marker_reason = "Jira returned only a partial closed-sprint inventory; velocity is withheld until a complete inventory is available."
    marker_payload: dict[str, Any] = {
        "source": "jira",
        "status": "completed",
        "board_id": board_id,
        "sprint_ids": sprint_ids,
        "inventory_complete": inventory_complete,
        "records_seen": len(records),
        "estimate_field_id": field_id,
        "estimate_field_name": field_name,
    }
    if marker_reason:
        marker_payload["availability_reason"] = marker_reason
    marker = _record(
        "sprint_velocity_sync", board_id, resource.name, marker_payload, getattr(resource, "url", None),
        updated=datetime.now(timezone.utc).isoformat(),
    )
    if marker:
        records.append(marker)
    return records


def _ado_pull_request_records(
    client: httpx.Client,
    base: str,
    project: str,
    auth: httpx.BasicAuth,
    resource: IntegrationResource,
) -> tuple[list[IngestedRecord], IngestedRecord]:
    """Sync a bounded active Azure DevOps PR inventory without reviewer identities."""
    records: list[IngestedRecord] = []
    pull_request_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    unavailable = False
    has_more = False
    reached_last_page = False
    items_seen = 0
    pages_fetched = 0
    skip = 0
    vote_names = {
        10: "approved",
        5: "approved_with_suggestions",
        0: "no_vote",
        -5: "waiting_for_author",
        -10: "rejected",
    }
    availability_reason: str | None = None
    max_pages = (
        MAX_AZURE_DEVOPS_PULL_REQUESTS_PER_PROJECT + ADO_PULL_REQUESTS_PER_PAGE - 1
    ) // ADO_PULL_REQUESTS_PER_PAGE + 1
    project_path = quote(project, safe="")

    for _ in range(max_pages):
        remaining = MAX_AZURE_DEVOPS_PULL_REQUESTS_PER_PROJECT - len(pull_request_ids)
        page_size = min(ADO_PULL_REQUESTS_PER_PAGE, remaining) if remaining > 0 else 1
        try:
            response, _http_response = _json_with_response(
                client,
                "GET",
                f"{base}/{project_path}/_apis/git/pullrequests",
                auth=auth,
                params={
                    "api-version": "7.1",
                    "searchCriteria.status": "active",
                    "$top": page_size,
                    "$skip": skip,
                },
            )
        except ConnectorError as error:
            unavailable = True
            if error.code == "invalid_credentials":
                availability_reason = (
                    "Azure DevOps denied pull-request access. Reconnect and approve read-only code access, "
                    "and check that your account can read the selected project's repositories."
                )
            else:
                availability_reason = "Azure DevOps could not return pull requests. Retry the project sync later."
            break

        pages_fetched += 1
        items = response.get("value") if isinstance(response, dict) else None
        if not isinstance(items, list) or len(items) > page_size:
            invalid_inventory = True
            break
        items_seen += len(items)

        if remaining <= 0:
            has_more = bool(items)
            reached_last_page = not items
            break

        for item in items:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("pullRequestId")
            state = str(item.get("status") or "").casefold()
            repository = item.get("repository")
            repository_id = repository.get("id") if isinstance(repository, dict) else None
            repository_name = repository.get("name") if isinstance(repository, dict) else None
            if (
                isinstance(raw_id, bool)
                or not str(raw_id or "").isdigit()
                or int(raw_id) < 1
                or state != "active"
                or not isinstance(item.get("title"), str)
                or not item["title"].strip()
                or not isinstance(repository_id, str)
                or re.fullmatch(r"[A-Fa-f0-9-]{36}", repository_id) is None
                or not isinstance(repository_name, str)
                or not repository_name.strip()
            ):
                invalid_inventory = True
                continue

            pull_request_id = int(raw_id)
            external_id = f"{repository_id.casefold()}:{pull_request_id}"
            if external_id in seen_ids:
                invalid_inventory = True
                continue

            reviewer_values = item.get("reviewers")
            review_inventory_complete = isinstance(reviewer_values, list)
            vote_counts = {name: 0 for name in vote_names.values()}
            if isinstance(reviewer_values, list):
                for reviewer in reviewer_values:
                    vote = reviewer.get("vote") if isinstance(reviewer, dict) else None
                    if isinstance(vote, bool) or not isinstance(vote, int) or vote not in vote_names:
                        review_inventory_complete = False
                        continue
                    vote_counts[vote_names[vote]] += 1

            web_link = ((item.get("_links") or {}).get("web") or {}).get("href") if isinstance(item.get("_links"), dict) else None
            safe_web_link = _safe_url(web_link)
            if safe_web_link:
                hostname = (urlparse(safe_web_link).hostname or "").casefold()
                if hostname != "dev.azure.com" and not hostname.endswith(".visualstudio.com"):
                    safe_web_link = None
            if not safe_web_link:
                # Azure's project-wide PR API commonly omits a web link; use its verified IDs.
                try:
                    parsed_base = urlparse(base)
                    host = (parsed_base.hostname or "").casefold()
                    org_path = parsed_base.path.strip("/")
                    trusted_base = (
                        parsed_base.scheme == "https" and not parsed_base.username and not parsed_base.password
                        and parsed_base.port in (None, 443) and not parsed_base.query and not parsed_base.fragment
                        and ((host == "dev.azure.com" and re.fullmatch(r"[A-Za-z0-9_-]+", org_path))
                             or (host.endswith(".visualstudio.com") and not org_path))
                    )
                    if trusted_base:
                        safe_web_link = f"{base.rstrip('/')}/{project_path}/_git/{quote(repository_id, safe='')}/pullrequest/{pull_request_id}"
                except ValueError:
                    pass

            record = _record(
                "pull_request",
                external_id,
                item.get("title"),
                {
                    "source": "azure_devops",
                    "pull_request_id": pull_request_id,
                    "repository_id": repository_id.casefold(),
                    "repository_name": _text(repository_name, 255).strip(),
                    "state": "active",
                    "draft": item.get("isDraft") is True,
                    "review_inventory_complete": review_inventory_complete,
                    "review_vote_counts": vote_counts if review_inventory_complete else None,
                },
                safe_web_link,
                item.get("creationDate"),
            )
            if record is None:
                invalid_inventory = True
                continue
            seen_ids.add(external_id)
            pull_request_ids.append(external_id)
            records.append(record)

        skip += len(items)
        if len(items) < page_size:
            reached_last_page = True
            break

    inventory_complete = (
        not unavailable
        and not invalid_inventory
        and reached_last_page
        and len(pull_request_ids) == items_seen
        and not has_more
    )
    if not unavailable:
        if inventory_complete:
            availability_reason = None
        elif has_more:
            availability_reason = (
                f"The selected Azure DevOps project exceeds EngOS's {MAX_AZURE_DEVOPS_PULL_REQUESTS_PER_PROJECT}-pull-request safety limit; narrow the selected scope or raise the configured limit."
            )
        else:
            availability_reason = (
                "Azure DevOps returned an incomplete or invalid pull-request inventory; retry the selected project sync."
            )

    observed_at = datetime.now(timezone.utc).isoformat()
    marker = _record(
        "ado_pull_request_sync",
        project,
        "Azure DevOps pull-request inventory sync",
        {
            "source": "azure_devops",
            "status": "unavailable" if unavailable else ("completed" if inventory_complete else "incomplete"),
            "pull_request_ids": pull_request_ids,
            "pull_request_inventory_complete": inventory_complete,
            "records_seen": items_seen,
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
        },
        getattr(resource, "url", None),
        observed_at,
        observed_at,
    )
    assert marker is not None
    return records, marker


def _ado_release_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    """Import a bounded classic-release inventory without failing the work-item sync."""
    project = str(getattr(resource, 'external_id', '') or '')
    if not project:
        return []
    parsed = urlparse(credentials.get('organization_url', '').strip().rstrip('/'))
    host = (parsed.hostname or '').lower()
    org = parsed.path.strip('/') if host == 'dev.azure.com' else host.removesuffix('.visualstudio.com') if host.endswith('.visualstudio.com') else ''
    records: list[IngestedRecord] = []
    ids: list[str] = []
    status = 'unavailable'
    if (parsed.scheme == 'https' and not parsed.username and not parsed.password
            and parsed.port in (None, 443) and not parsed.query and not parsed.fragment
            and re.fullmatch(r'[A-Za-z0-9_-]{1,100}', org)
            and re.fullmatch(r'[A-Za-z0-9-]{8,80}', project)):
        url = f"https://vsrm.dev.azure.com/{quote(org, safe='')}/{quote(project, safe='')}/_apis/release/releases"
        try:
            body, response = _json_with_response(client, 'GET', url, auth=_ado_auth(credentials),
                headers={'Accept': 'application/json'}, params={'api-version': '7.1', '$top': 101, 'isDeleted': 'false'})
            values = body.get('value') if isinstance(body, dict) else None
            complete = (isinstance(values, list) and len(values) <= 100
                        and not response.headers.get('x-ms-continuationtoken'))
            if isinstance(values, list):
                for item in values[:100]:
                    if not isinstance(item, dict):
                        complete = False
                        continue
                    identifier, name, state = item.get('id'), item.get('name'), item.get('status')
                    if (type(identifier) is not int or identifier < 1 or identifier > 2147483647
                            or not isinstance(name, str) or not name.strip()
                            or state not in {'draft', 'active', 'abandoned'} or str(identifier) in ids):
                        complete = False
                        continue
                    record = _record('ado_release', identifier, name,
                        {'source': 'azure_devops', 'status': state}, created=item.get('createdOn'), updated=item.get('modifiedOn'))
                    if record:
                        ids.append(record.external_id)
                        records.append(record)
                status = 'completed' if complete else 'partial'
        except ConnectorError:
            pass
    marker = _record('ado_release_sync', project, 'Azure DevOps release inventory',
        {'source': 'azure_devops', 'status': status, 'inventory_complete': status == 'completed',
         'release_ids': ids, 'records_seen': len(ids)}, updated=datetime.now(timezone.utc).isoformat())
    return records + ([marker] if marker else [])


def _ado_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    base = _custom_url(credentials.get("organization_url", ""), provider="Azure DevOps", allowed_suffixes=("dev.azure.com", "visualstudio.com"))
    metadata = getattr(resource, "metadata_json", None)
    project = resource.external_id
    if not re.fullmatch(r"[A-Za-z0-9-]{8,80}", project):
        raise ConnectorError("invalid_source_resource", "The selected Azure DevOps project identifier is invalid.")
    auth = _ado_auth(credentials)
    query = {"api-version": "7.1"}
    wiql = _json(client, "POST", f"{base}/{quote(project, safe='')}/_apis/wit/wiql", auth=auth, params=query, json={
        "query": "SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = @project ORDER BY [System.ChangedDate] DESC",
    })
    wiql_items = wiql.get("workItems") if isinstance(wiql, dict) else None
    if not isinstance(wiql_items, list):
        raise ConnectorError("provider_invalid_response", "Azure DevOps returned an invalid work-item inventory.")
    candidate_issue_count = len(wiql_items)
    ids = [
        str(item.get("id"))
        for item in wiql_items[:MAX_RECORDS_PER_RESOURCE]
        if isinstance(item, dict)
        and not isinstance(item.get("id"), bool)
        and re.fullmatch(r"[0-9]+", str(item.get("id") or ""))
    ]
    records: list[IngestedRecord] = []
    fetched_work_item_ids: set[str] = set()
    normalized_work_item_ids: list[str] = []
    test_case_ids: list[str] = []
    work_item_types_known = True
    service_field = configured_incident_service_field(metadata)
    incident_type_fingerprint = incident_type_classification_fingerprint(metadata)
    incident_lifecycle_fingerprint = incident_lifecycle_classification_fingerprint(metadata)
    incident_service_fingerprint = incident_service_field_classification_fingerprint(metadata)
    change_request_fingerprint = change_request_classification_fingerprint(metadata)
    risk_type_fingerprint = risk_type_classification_fingerprint(metadata)
    for offset in range(0, len(ids), 100):
        batch = ids[offset:offset + 100]
        body = _json(client, "GET", f"{base}/_apis/wit/workitems", auth=auth, params={"ids": ",".join(batch), "api-version": "7.1", "$expand": "all"})
        work_items = body.get("value", []) if isinstance(body, dict) else []
        for item in work_items:
            if not isinstance(item, dict):
                continue
            fields = item.get("fields") or {}
            work_item_id = str(item.get("id") or "")
            if work_item_id:
                fetched_work_item_ids.add(work_item_id)
            work_item_type = fields.get("System.WorkItemType")
            if not isinstance(work_item_type, str) or not work_item_type.strip():
                work_item_types_known = False
            service_identity = (
                clean_incident_service_identity(fields.get(service_field))
                if service_field and is_incident_work_item(work_item_type, metadata)
                else None
            )
            linked_work_item_ids, linked_work_item_ids_complete = _ado_linked_work_item_ids(item.get("relations"))
            assigned_to = fields.get("System.AssignedTo")
            if isinstance(assigned_to, dict):
                assignee = _text(assigned_to.get("displayName"), 255).strip()
                unique_name = assigned_to.get("uniqueName")
                provider_identity = assigned_to.get("id") or unique_name
            else:
                assignee = _text(assigned_to, 255).strip()
                unique_name = assigned_to
                provider_identity = unique_name
            record = _record("work_item", item.get("id"), fields.get("System.Title"), {
                "source": "azure_devops", "status": fields.get("System.State"), "issue_type": work_item_type,
                "priority": fields.get("Microsoft.VSTS.Common.Priority"), "assignee": assignee or None,
                "assignee_identity_hash": _email_identity_hash(unique_name),
                "assignee_provider_identity_hash": _provider_identity_hash("azure_devops", provider_identity),
                "description": _text(fields.get("System.Description")), "tags": fields.get("System.Tags"),
                "start_date": fields.get("Microsoft.VSTS.Scheduling.StartDate"), "due_date": fields.get("Microsoft.VSTS.Scheduling.DueDate"),
                "linked_work_item_ids": linked_work_item_ids,
                "linked_work_item_ids_complete": linked_work_item_ids_complete,
                "incident_type_classification_fingerprint": incident_type_fingerprint,
                "incident_lifecycle_classification_fingerprint": incident_lifecycle_fingerprint,
                "incident_service_field_fingerprint": incident_service_fingerprint,
                **({"service_identity": service_identity} if service_identity else {}),
                "change_request_classification_fingerprint": change_request_fingerprint,
                "risk_type_classification_fingerprint": risk_type_fingerprint,
            }, (item.get("_links") or {}).get("html", {}).get("href"), fields.get("System.CreatedDate"), fields.get("System.ChangedDate"))
            if record:
                records.append(record)
                normalized_work_item_ids.append(record.external_id)
            if isinstance(work_item_type, str) and work_item_type.strip().casefold() == "test case":
                test_case = _record("test_case", item.get("id"), fields.get("System.Title"), {
                    "source": "azure_devops",
                    "status": _text(fields.get("System.State"), 100).strip() or None,
                    "assignee": assignee or None,
                    "assignee_identity_hash": _email_identity_hash(unique_name),
                    "assignee_provider_identity_hash": _provider_identity_hash("azure_devops", provider_identity),
                }, (item.get("_links") or {}).get("html", {}).get("href"), fields.get("System.CreatedDate"), fields.get("System.ChangedDate"))
                if test_case:
                    records.append(test_case)
                    test_case_ids.append(test_case.external_id)
        records.extend(_ado_status_history_records(client, base, project, auth, batch, candidate_issue_count))
    inventory_complete = (
        candidate_issue_count < MAX_RECORDS_PER_RESOURCE
        and candidate_issue_count == len(ids)
        and len(set(ids)) == len(ids)
        and fetched_work_item_ids == set(ids)
        and len(normalized_work_item_ids) == len(ids)
        and work_item_types_known
    )
    work_item_marker = _record("work_item_sync", project, getattr(resource, "name", "Azure DevOps project"), {
        "source": "azure_devops",
        "status": "completed" if inventory_complete else "partial",
        "work_item_ids": normalized_work_item_ids,
        "work_item_inventory_complete": inventory_complete,
        "work_items_seen": len(normalized_work_item_ids),
        "incident_type_classification_fingerprint": incident_type_fingerprint,
        "incident_lifecycle_classification_fingerprint": incident_lifecycle_fingerprint,
        "incident_service_field_fingerprint": incident_service_fingerprint,
        "story_classification_fingerprint": story_classification_fingerprint(getattr(resource, "metadata_json", None)),
        "change_request_classification_fingerprint": change_request_fingerprint,
        "risk_type_classification_fingerprint": risk_type_fingerprint,
    }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
    if work_item_marker:
        records.append(work_item_marker)
    marker = _record("ado_test_case_sync", project, getattr(resource, "name", "Azure DevOps project"), {
        "source": "azure_devops",
        "status": "completed",
        "test_case_ids": test_case_ids,
        "test_case_inventory_complete": inventory_complete,
        "test_cases_seen": len(test_case_ids),
        "work_items_seen": len(fetched_work_item_ids),
    }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
    if marker:
        records.append(marker)
    pull_requests, pull_request_marker = _ado_pull_request_records(client, base, project, auth, resource)
    records.extend(pull_requests)
    records.append(pull_request_marker)
    return records


def _testrail_paged_items(
    client: httpx.Client,
    base: str,
    auth: httpx.BasicAuth,
    method: str,
    list_key: str,
    *,
    filters: dict[str, Any] | None = None,
    maximum: int,
) -> tuple[list[dict[str, Any]], bool]:
    items: list[dict[str, Any]] = []
    offset = 0
    complete = True
    while offset < maximum:
        limit = min(TESTRAIL_ITEMS_PER_PAGE, maximum - offset)
        query = urlencode({**(filters or {}), "limit": limit, "offset": offset})
        response = _json(
            client,
            "GET",
            f"{_testrail_api_url(base, method)}&{query}",
            auth=auth,
        )
        values = response.get(list_key) if isinstance(response, dict) else response
        if not isinstance(values, list):
            raise ConnectorError("provider_invalid_response", "TestRail returned an invalid paginated inventory.")
        items.extend(item for item in values[:limit] if isinstance(item, dict))
        if isinstance(response, dict):
            links = response.get("_links") if isinstance(response.get("_links"), dict) else {}
            has_next = isinstance(links.get("next"), str) and bool(links["next"].strip())
        else:
            has_next = len(values) >= limit
        if not values or len(values) < limit or not has_next:
            break
        offset += len(values)
        if offset >= maximum:
            complete = False
    return items, complete


def _provider_test_case_result_external_id(provider: str, resource_id: str, run_id: str, result_id: str) -> str:
    identity = "\0".join((provider, resource_id, run_id, result_id))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _testrail_result_outcome(status_name: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "", status_name.casefold())
    return {
        "passed": "passed",
        "failed": "failed",
        "blocked": "blocked",
        "untested": "not_executed",
        "retest": "retest",
    }.get(normalized, "custom" if normalized.startswith("customstatus") else "unknown")


def _testrail_suite_id(run: dict[str, Any]) -> str | None:
    raw_suite_id = run.get("suite_id")
    if isinstance(raw_suite_id, bool) or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_suite_id or "")) is None:
        return None
    return str(raw_suite_id)


def _azure_test_result_outcome(value: Any) -> str:
    if not isinstance(value, str):
        return "unknown"
    normalized = re.sub(r"[^a-z0-9]+", "", value.casefold())
    return {
        "passed": "passed",
        "failed": "failed",
        "error": "error",
        "timeout": "error",
        "aborted": "error",
        "notexecuted": "skipped",
        "notapplicable": "skipped",
        "skipped": "skipped",
        "blocked": "blocked",
        "inconclusive": "inconclusive",
        "warning": "warning",
        "inprogress": "in_progress",
        "paused": "in_progress",
        "notimpacted": "not_impacted",
        "none": "unknown",
        "unspecified": "unknown",
    }.get(normalized, "unknown")


def _testrail_records(
    client: httpx.Client,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    """Ingest bounded assigned test instances from active runs in a selected TestRail project."""
    base = _custom_url(credentials.get("base_url", ""), provider="TestRail", allowed_suffixes=("testrail.io",))
    project_id = str(resource.external_id or "")
    if re.fullmatch(r"[1-9][0-9]{0,17}", project_id) is None:
        raise ConnectorError("invalid_source_resource", "The selected TestRail project identifier is invalid.")
    email = credentials.get("email", "").strip()
    api_key = credentials.get("api_key", "").strip()
    if not email or not api_key:
        raise ConnectorError("missing_configuration", "Complete the TestRail username and API key before syncing.")
    auth = _basic(email, api_key)

    status_response = _json(client, "GET", _testrail_api_url(base, "get_statuses"), auth=auth)
    statuses = status_response.get("statuses") if isinstance(status_response, dict) else status_response
    status_by_id: dict[str, tuple[str, bool]] = {}
    test_run_status_names: set[str] = set()
    test_run_status_catalog_complete = isinstance(statuses, list) and bool(statuses)
    if isinstance(statuses, list):
        for status in statuses:
            if not isinstance(status, dict):
                test_run_status_catalog_complete = False
                continue
            raw_id = status.get("id")
            name = status.get("name")
            final = status.get("is_final")
            if (
                isinstance(raw_id, bool)
                or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_id or "")) is None
                or not isinstance(name, str)
                or not name.strip()
                or not isinstance(final, bool)
            ):
                test_run_status_catalog_complete = False
                continue
            normalized_name = name.strip().casefold()
            if str(raw_id) in status_by_id or normalized_name in test_run_status_names:
                test_run_status_catalog_complete = False
                continue
            status_by_id[str(raw_id)] = (_text(name, 100).strip(), final)
            test_run_status_names.add(normalized_name)

    runs, runs_complete = _testrail_paged_items(
        client,
        base,
        auth,
        f"get_runs/{project_id}",
        "runs",
        filters={"is_completed": 0, "include_plan_runs": 1},
        maximum=MAX_TESTRAIL_RUNS_PER_PROJECT,
    )
    active_runs: list[tuple[str, dict[str, Any]]] = []
    inventory_complete = runs_complete and bool(status_by_id)
    seen_runs: set[str] = set()
    for run in runs:
        raw_run_id = run.get("id")
        if (
            isinstance(raw_run_id, bool)
            or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_run_id or "")) is None
            or run.get("is_completed") is not False
        ):
            inventory_complete = False
            continue
        run_id = str(raw_run_id)
        if run_id in seen_runs:
            inventory_complete = False
            continue
        seen_runs.add(run_id)
        if run.get("is_archived") is True:
            continue
        active_runs.append((run_id, run))

    assigned_tests: list[tuple[dict[str, Any], str, str, tuple[str, bool]]] = []
    seen_test_ids: set[str] = set()
    total_tests = 0
    active_run_summaries: dict[str, dict[str, Any]] = {}
    suite_identity_complete = True
    for run_id, run in active_runs:
        suite_id = _testrail_suite_id(run)
        if suite_id is None:
            suite_identity_complete = False
        active_run_summaries[run_id] = {
            "suite_id": suite_id,
            "tests": 0,
            "passed": 0,
            "failed": 0,
            "final_tests": 0,
            "status_counts": {},
        }
        remaining_test_capacity = MAX_TESTRAIL_ACTIVE_TESTS_PER_PROJECT - total_tests
        if remaining_test_capacity <= 0:
            inventory_complete = False
            break
        tests, tests_complete = _testrail_paged_items(
            client,
            base,
            auth,
            f"get_tests/{run_id}",
            "tests",
            maximum=remaining_test_capacity,
        )
        inventory_complete = inventory_complete and tests_complete
        total_tests += len(tests)
        for test in tests:
            raw_test_id = test.get("id")
            raw_case_id = test.get("case_id")
            raw_status_id = test.get("status_id")
            if (
                isinstance(raw_test_id, bool)
                or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_test_id or "")) is None
                or isinstance(raw_case_id, bool)
                or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_case_id or "")) is None
            ):
                inventory_complete = False
                continue
            test_id = str(raw_test_id)
            status = status_by_id.get(str(raw_status_id)) if not isinstance(raw_status_id, bool) else None
            if test_id in seen_test_ids or status is None:
                inventory_complete = False
                continue
            seen_test_ids.add(test_id)
            assigned_tests.append((test, run_id, test_id, status))
            run_summary = active_run_summaries[run_id]
            run_summary["tests"] += 1
            status_key = status[0].strip().casefold()
            run_summary["status_counts"][status_key] = run_summary["status_counts"].get(status_key, 0) + 1
            if status[1]:
                run_summary["final_tests"] += 1
            if status_key == "passed":
                run_summary["passed"] += 1
            elif status_key == "failed":
                run_summary["failed"] += 1

    user_names: dict[str, str] = {}
    if assigned_tests:
        try:
            user_response = _json(
                client,
                "GET",
                _testrail_api_url(base, f"get_users/{project_id}"),
                auth=auth,
            )
            users = user_response.get("users") if isinstance(user_response, dict) else user_response
            if isinstance(users, list):
                for user in users[:1000]:
                    if not isinstance(user, dict):
                        continue
                    raw_user_id = user.get("id")
                    name = user.get("name")
                    if (
                        isinstance(raw_user_id, bool)
                        or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_user_id or "")) is None
                        or not isinstance(name, str)
                        or not name.strip()
                    ):
                        continue
                    user_names[str(raw_user_id)] = _text(name, 255).strip()
        except ConnectorError:
            # Explicit identity mapping remains available without a provider display-name lookup.
            user_names = {}

    records: list[IngestedRecord] = []
    test_case_ids: list[str] = []
    for test, run_id, test_id, (status_name, status_is_final) in assigned_tests:
        raw_assignee_id = test.get("assignedto_id")
        assignee_hash = _provider_identity_hash("testrail", raw_assignee_id)
        if raw_assignee_id is None:
            assignee = None
        elif assignee_hash:
            assignee = user_names.get(str(raw_assignee_id)) or f"TestRail user {assignee_hash[:8]}"
        else:
            inventory_complete = False
            assignee = None
        title = _text(test.get("title") or f"TestRail case {test.get('case_id')}", 500)
        record = _record("test_case", test_id, title, {
            "source": "testrail",
            "run_id": run_id,
            "case_id": str(test.get("case_id")),
            "status": status_name,
            "status_is_final": status_is_final,
            "assignee": assignee,
            "assignee_identity_hash": None,
            "assignee_provider_identity_hash": assignee_hash,
        }, updated=_provider_time(test.get("updated_on")))
        if record:
            records.append(record)
            test_case_ids.append(test_id)

    regression_run_records: list[IngestedRecord] = []
    regression_run_ids: list[str] = []
    active_regression_run_ids: list[str] = []
    for run_id, summary in active_run_summaries.items():
        record = _record("testrail_regression_run", run_id, f"TestRail suite run {run_id}", {
            "source": "testrail",
            "suite_id": summary["suite_id"],
            "state": "active",
            "summary_complete": inventory_complete,
            "tests": summary["tests"],
            "passed": summary["passed"],
            "failed": summary["failed"],
            "final_tests": summary["final_tests"],
            "status_counts": summary["status_counts"],
        }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
        if record:
            regression_run_records.append(record)
            regression_run_ids.append(run_id)
            active_regression_run_ids.append(run_id)

    marker = _record("testrail_test_case_sync", project_id, resource.name, {
        "source": "testrail",
        "status": "completed" if inventory_complete else "partial",
        "test_case_ids": test_case_ids,
        "test_case_inventory_complete": inventory_complete,
        "test_cases_seen": len(test_case_ids),
        "active_runs_seen": len(active_runs),
        "active_run_ids": list(active_regression_run_ids),
    }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
    if marker:
        records.append(marker)

    test_run_inventory_complete = (
        test_run_status_catalog_complete
        and {"passed", "blocked", "untested", "retest", "failed"}.issubset(test_run_status_names)
    )
    completed_runs: list[dict[str, Any]] = []
    try:
        completed_runs, completed_runs_pagination_complete = _testrail_paged_items(
            client,
            base,
            auth,
            f"get_runs/{project_id}",
            "runs",
            filters={"is_completed": 1, "include_plan_runs": 1},
            maximum=MAX_TESTRAIL_COMPLETED_RUNS_PER_PROJECT,
        )
        test_run_inventory_complete = test_run_inventory_complete and completed_runs_pagination_complete
    except ConnectorError:
        # Keep the assigned-test queue usable if this optional history endpoint is unavailable.
        test_run_inventory_complete = False

    test_run_ids: list[str] = []
    test_run_records: list[IngestedRecord] = []
    completed_run_details: list[tuple[str, dict[str, Any], int, str]] = []
    required_statuses = set(test_run_status_names)
    final_status_names = {name.casefold() for name, is_final in status_by_id.values() if is_final}
    if test_run_inventory_complete:
        for run in completed_runs:
            raw_run_id = run.get("id")
            if (
                isinstance(raw_run_id, bool)
                or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_run_id or "")) is None
                or run.get("is_completed") is not True
            ):
                test_run_inventory_complete = False
                continue
            run_id = str(raw_run_id)
            if run_id in test_run_ids:
                test_run_inventory_complete = False
                continue

            count_fields = {
                key[:-6]: value
                for key, value in run.items()
                if isinstance(key, str)
                and re.fullmatch(r"(?:passed|blocked|untested|retest|failed|custom_status[1-9][0-9]*)_count", key)
            }
            if set(count_fields) != required_statuses or any(type(count) is not int or count < 0 for count in count_fields.values()):
                test_run_inventory_complete = False
                continue
            total_tests = sum(count_fields.values())
            passed_tests = count_fields.get("passed", 0)
            raw_completed_at = run.get("completed_on")
            if (
                isinstance(raw_completed_at, bool)
                or not isinstance(raw_completed_at, (int, float, str))
                or (isinstance(raw_completed_at, (int, float)) and not math.isfinite(float(raw_completed_at)))
            ):
                completed_at = None
            else:
                completed_at = _provider_time(raw_completed_at)
            if completed_at is None:
                test_run_inventory_complete = False
                continue

            record = _record("test_result", run_id, f"TestRail run {run_id}", {
                "source": "testrail",
                "suite_id": _testrail_suite_id(run),
                "state": "completed",
                "summary_complete": True,
                "tests": total_tests,
                "passed": passed_tests,
                "failed": count_fields.get("failed", 0),
                "status_counts": count_fields,
            }, updated=completed_at)
            if record:
                test_run_records.append(record)
                test_run_ids.append(run_id)
                completed_run_details.append((run_id, run, total_tests, completed_at))
                suite_id = _testrail_suite_id(run)
                if suite_id is None:
                    suite_identity_complete = False
                final_tests = sum(count for status_name, count in count_fields.items() if status_name.casefold() in final_status_names)
                regression_record = _record("testrail_regression_run", run_id, f"TestRail suite run {run_id}", {
                    "source": "testrail",
                    "suite_id": suite_id,
                    "state": "completed",
                    "summary_complete": True,
                    "tests": total_tests,
                    "passed": passed_tests,
                    "failed": count_fields.get("failed", 0),
                    "final_tests": final_tests,
                    "status_counts": count_fields,
                }, getattr(resource, "url", None), updated=completed_at)
                if regression_record:
                    regression_run_records.append(regression_record)
                    regression_run_ids.append(run_id)

    records.extend(test_run_records)
    records.extend(regression_run_records)
    test_run_marker = _record("testrail_test_run_sync", project_id, f"TestRail completed runs for {resource.name}", {
        "source": "testrail",
        "status": "completed" if test_run_inventory_complete else "partial",
        "test_run_ids": test_run_ids,
        "test_run_inventory_complete": test_run_inventory_complete,
        "test_runs_seen": len(test_run_ids),
    }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
    if test_run_marker:
        records.append(test_run_marker)

    resource_metadata = getattr(resource, "metadata_json", None)
    resource_metadata = resource_metadata if isinstance(resource_metadata, dict) else {}
    raw_suite_ids = resource_metadata.get("_engos_regression_suite_ids", [])
    configured_suite_ids = [
        str(suite_id) for suite_id in raw_suite_ids
        if not isinstance(suite_id, bool) and re.fullmatch(r"[1-9][0-9]{0,17}", str(suite_id or ""))
    ] if isinstance(raw_suite_ids, list) and len(raw_suite_ids) <= 100 else []
    suite_mapping_complete = (
        isinstance(raw_suite_ids, list)
        and len(raw_suite_ids) <= 100
        and len(configured_suite_ids) == len(raw_suite_ids)
        and len(configured_suite_ids) == len(set(configured_suite_ids))
    )
    if not suite_mapping_complete:
        configured_suite_ids = []
    regression_inventory_complete = (
        inventory_complete
        and test_run_inventory_complete
        and len(active_regression_run_ids) == len(active_runs)
        and len(test_run_ids) == len(completed_runs)
        and len(regression_run_ids) == len(set(regression_run_ids))
        and len(regression_run_ids) == len(active_runs) + len(test_run_ids)
    )
    regression_marker = _record("testrail_regression_run_sync", project_id, f"TestRail regression-suite inventory for {resource.name}", {
        "source": "testrail",
        "status": "completed" if regression_inventory_complete and suite_identity_complete else "partial",
        "inventory_complete": regression_inventory_complete,
        "suite_identity_complete": suite_identity_complete,
        "suite_mapping_complete": suite_mapping_complete,
        "suite_ids": configured_suite_ids,
        "regression_run_ids": regression_run_ids,
        "regression_runs_seen": len(regression_run_ids),
        "active_run_ids": active_regression_run_ids,
    }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
    if regression_marker:
        records.append(regression_marker)

    case_result_inventory_complete = test_run_inventory_complete
    case_result_records: list[IngestedRecord] = []
    case_result_ids: list[str] = []
    case_result_run_ids: list[str] = []
    if case_result_inventory_complete:
        selected_run_details = sorted(
            completed_run_details,
            key=lambda item: _date(item[3]) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )[:MAX_TESTRAIL_CASE_RESULT_RUNS_PER_PROJECT]
        remaining_results = MAX_TESTRAIL_CASE_RESULTS_PER_PROJECT
        try:
            for run_id, run, expected_count, completed_at in selected_run_details:
                if expected_count > remaining_results:
                    case_result_inventory_complete = False
                    break
                test_items, tests_complete = _testrail_paged_items(
                    client,
                    base,
                    auth,
                    f"get_tests/{run_id}",
                    "tests",
                    maximum=min(MAX_TESTRAIL_ACTIVE_TESTS_PER_PROJECT, expected_count or 1),
                )
                result_items, results_complete = _testrail_paged_items(
                    client,
                    base,
                    auth,
                    f"get_results_for_run/{run_id}",
                    "results",
                    maximum=remaining_results,
                )
                if (
                    not tests_complete
                    or not results_complete
                    or len(test_items) != expected_count
                    or len(result_items) != expected_count
                ):
                    case_result_inventory_complete = False
                    break

                test_titles: dict[str, tuple[str, str]] = {}
                for test in test_items:
                    raw_test_id = test.get("id")
                    raw_case_id = test.get("case_id")
                    if (
                        isinstance(raw_test_id, bool)
                        or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_test_id or "")) is None
                        or isinstance(raw_case_id, bool)
                        or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_case_id or "")) is None
                        or str(raw_test_id) in test_titles
                    ):
                        case_result_inventory_complete = False
                        break
                    title = _text(test.get("title") or "TestRail test case", 500).strip()
                    case_hash = _provider_identity_hash("testrail", raw_case_id)
                    if not title or case_hash is None:
                        case_result_inventory_complete = False
                        break
                    test_titles[str(raw_test_id)] = (title, case_hash)
                if not case_result_inventory_complete:
                    break

                seen_result_ids: set[str] = set()
                run_records: list[IngestedRecord] = []
                for result in result_items:
                    raw_result_id = result.get("id")
                    raw_test_id = result.get("test_id")
                    raw_case_id = result.get("case_id")
                    if (
                        isinstance(raw_result_id, bool)
                        or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_result_id or "")) is None
                        or isinstance(raw_test_id, bool)
                        or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_test_id or "")) is None
                        or isinstance(raw_case_id, bool)
                        or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_case_id or "")) is None
                    ):
                        case_result_inventory_complete = False
                        break
                    result_id = str(raw_result_id)
                    test_id = str(raw_test_id)
                    if result_id in seen_result_ids or test_id not in test_titles:
                        case_result_inventory_complete = False
                        break
                    seen_result_ids.add(result_id)
                    title, case_hash = test_titles[test_id]
                    if case_hash != _provider_identity_hash("testrail", raw_case_id):
                        case_result_inventory_complete = False
                        break
                    status = status_by_id.get(str(result.get("status_id")))
                    if status is None:
                        case_result_inventory_complete = False
                        break
                    status_name, status_is_final = status
                    outcome = _testrail_result_outcome(status_name)
                    if outcome == "unknown":
                        case_result_inventory_complete = False
                        break
                    external_id = _provider_test_case_result_external_id(
                        "testrail", project_id, run_id, result_id,
                    )
                    record = _record(
                        "test_case_result",
                        external_id,
                        title,
                        {
                            "source": "testrail",
                            "run_id": run_id,
                            "outcome": outcome,
                            "provider_status": status_name,
                            "status_is_final": status_is_final,
                            "test_case_reference_hash": case_hash,
                            "state": "completed",
                        },
                        created=_provider_time(result.get("created_on")),
                        updated=_provider_time(result.get("updated_on") or result.get("created_on")) or completed_at,
                    )
                    if record is None:
                        case_result_inventory_complete = False
                        break
                    run_records.append(record)
                if not case_result_inventory_complete or len(run_records) != expected_count:
                    case_result_inventory_complete = False
                    break
                case_result_records.extend(run_records)
                case_result_ids.extend(item.external_id for item in run_records)
                case_result_run_ids.append(run_id)
                remaining_results -= len(run_records)
        except ConnectorError:
            # Detailed results are optional; keep the completed-run summaries available.
            case_result_inventory_complete = False

    records.extend(case_result_records)
    case_result_marker = _record(
        "testrail_test_case_result_sync",
        project_id,
        f"TestRail per-test result inventory for {resource.name}",
        {
            "source": "testrail",
            "status": "completed" if case_result_inventory_complete else "incomplete",
            "test_case_result_inventory_complete": case_result_inventory_complete,
            "test_case_result_ids": case_result_ids,
            "test_case_result_run_ids": case_result_run_ids,
            "test_case_results_seen": len(case_result_ids),
            "runs_checked": len(case_result_run_ids),
            "run_window_limit": MAX_TESTRAIL_CASE_RESULT_RUNS_PER_PROJECT,
        },
        getattr(resource, "url", None),
        updated=datetime.now(timezone.utc).isoformat(),
    )
    if case_result_marker:
        records.append(case_result_marker)
    return records


def _azure_pipeline_record_limit() -> int:
    # Builds and test runs, definitions, artifacts and individual test results,
    # plus the artifact, test-case-result and overall sync inventory markers.
    return (MAX_RECORDS_PER_RESOURCE + MAX_AZURE_PIPELINE_TEST_RUNS + MAX_AZURE_PIPELINE_DEFINITIONS
            + MAX_PIPELINE_ARTIFACTS_PER_RESOURCE + MAX_AZURE_TEST_CASE_RESULTS_PER_PROJECT + 3)


def _azure_pipeline_records(
    client: httpx.Client,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    """Sync bounded Azure definitions, build, and automated test summaries without identities or logs."""
    base = _custom_url(credentials.get("organization_url", ""), provider="Azure DevOps", allowed_suffixes=("dev.azure.com", "visualstudio.com"))
    project = str(resource.external_id or "")
    if not re.fullmatch(r"[A-Fa-f0-9-]{36}", project):
        raise ConnectorError("invalid_source_resource", "The selected Azure Pipelines project identifier is invalid.")
    auth = _ado_auth(credentials)
    project_path = quote(project, safe="")
    records: list[IngestedRecord] = []
    resource_metadata = getattr(resource, "metadata_json", None)
    if not isinstance(resource_metadata, dict):
        resource_metadata = {}
    raw_regression_definition_ids = resource_metadata.get("_engos_regression_pipeline_definition_ids")
    regression_definition_mapping_complete = (
        isinstance(raw_regression_definition_ids, list)
        and 0 < len(raw_regression_definition_ids) <= 100
        and all(
            isinstance(definition_id, str)
            and re.fullmatch(r"[1-9][0-9]{0,17}", definition_id) is not None
            for definition_id in raw_regression_definition_ids
        )
        and len(raw_regression_definition_ids) == len(set(raw_regression_definition_ids))
    )
    regression_definition_ids = (
        sorted(raw_regression_definition_ids) if regression_definition_mapping_complete else []
    )

    definition_records: list[IngestedRecord] = []
    definition_ids: list[str] = []
    seen_definition_ids: set[str] = set()
    definition_inventory_complete = False
    invalid_definition_data = False
    continuation_token: str | None = None
    seen_continuation_tokens: set[str] = set()
    definition_page_count = (MAX_AZURE_PIPELINE_DEFINITIONS + AZURE_PIPELINE_DEFINITIONS_PER_PAGE - 1) // AZURE_PIPELINE_DEFINITIONS_PER_PAGE
    for _ in range(definition_page_count):
        params: dict[str, Any] = {
            "api-version": "7.1",
            "$top": min(AZURE_PIPELINE_DEFINITIONS_PER_PAGE, MAX_AZURE_PIPELINE_DEFINITIONS - len(definition_records)),
        }
        if continuation_token:
            params["continuationToken"] = continuation_token
        definitions_response, response = _json_with_response(
            client,
            "GET",
            f"{base}/{project_path}/_apis/build/definitions",
            auth=auth,
            params=params,
        )
        if isinstance(definitions_response, list):
            definitions = definitions_response
        else:
            definitions = definitions_response.get("value")
        if not isinstance(definitions, list) or len(definitions) > params["$top"]:
            raise ConnectorError("provider_invalid_response", "Azure DevOps returned an invalid pipeline-definition inventory.")

        for definition in definitions:
            if len(definition_records) >= MAX_AZURE_PIPELINE_DEFINITIONS:
                invalid_definition_data = True
                break
            if not isinstance(definition, dict):
                invalid_definition_data = True
                continue
            raw_definition_id = definition.get("id")
            revision = definition.get("revision")
            name = definition.get("name")
            if (
                isinstance(raw_definition_id, bool)
                or not str(raw_definition_id or "").isdigit()
                or type(revision) is not int
                or revision < 1
                or not isinstance(name, str)
                or not name.strip()
            ):
                invalid_definition_data = True
                continue
            definition_id = f"{project}:{raw_definition_id}"
            if definition_id in seen_definition_ids:
                invalid_definition_data = True
                continue
            seen_definition_ids.add(definition_id)
            definition_ids.append(definition_id)
            payload = {
                "source": "azure_pipelines",
                "definition_id": str(raw_definition_id),
                "revision": revision,
                "path": _text(definition.get("path"), 255) or None,
                "queue_status": _text(definition.get("queueStatus"), 80) or None,
                "definition_type": _text(definition.get("type"), 80) or None,
            }
            record = _record(
                "pipeline_definition",
                definition_id,
                name,
                payload,
                definition.get("url"),
                definition.get("createdDate"),
                definition.get("createdDate"),
            )
            if record is None:
                invalid_definition_data = True
                continue
            definition_records.append(record)

        next_token = response.headers.get("x-ms-continuationtoken", "").strip()
        if not next_token:
            definition_inventory_complete = not invalid_definition_data
            break
        if next_token in seen_continuation_tokens:
            invalid_definition_data = True
            break
        seen_continuation_tokens.add(next_token)
        if len(definition_records) >= MAX_AZURE_PIPELINE_DEFINITIONS:
            break
        continuation_token = next_token

    records.extend(definition_records)

    builds_response = _json(
        client,
        "GET",
        f"{base}/{project_path}/_apis/build/builds",
        auth=auth,
        params={"api-version": "7.1", "$top": MAX_RECORDS_PER_RESOURCE, "queryOrder": "finishTimeDescending"},
    )
    builds = builds_response.get("value") if isinstance(builds_response, dict) else None
    if not isinstance(builds, list):
        raise ConnectorError("provider_invalid_response", "Azure DevOps returned an invalid pipeline build inventory.")
    raw_build_count = builds_response.get("count")
    build_count = raw_build_count if isinstance(raw_build_count, int) and not isinstance(raw_build_count, bool) and raw_build_count >= 0 else None
    build_inventory_complete = build_count <= len(builds) if build_count is not None else len(builds) < MAX_RECORDS_PER_RESOURCE
    build_ids: list[str] = []
    seen_build_ids: set[str] = set()
    invalid_build_data = False
    build_definition_identity_complete = True
    persisted_build_ids: set[str] = set()
    for build in builds[:MAX_RECORDS_PER_RESOURCE]:
        if not isinstance(build, dict):
            invalid_build_data = True
            continue
        build_id = build.get("id")
        if isinstance(build_id, bool) or not str(build_id or "").isdigit():
            invalid_build_data = True
            continue
        build_id = str(build_id)
        if build_id in seen_build_ids:
            invalid_build_data = True
            continue
        seen_build_ids.add(build_id)
        build_ids.append(build_id)
        definition = build.get("definition") if isinstance(build.get("definition"), dict) else {}
        raw_build_definition_id = definition.get("id")
        build_definition_id = (
            str(raw_build_definition_id)
            if not isinstance(raw_build_definition_id, bool)
            and re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_build_definition_id or "")) is not None
            and f"{project}:{raw_build_definition_id}" in seen_definition_ids
            else None
        )
        if build_definition_id is None:
            build_definition_identity_complete = False
        links = build.get("_links") if isinstance(build.get("_links"), dict) else {}
        web_link = links.get("web") if isinstance(links.get("web"), dict) else {}
        record = _record("pipeline_run", build_id, build.get("buildNumber") or definition.get("name") or f"Build {build_id}", {
            "source": "azure_pipelines",
            "status": _text(build.get("status") or "unknown", 80),
            "result": _text(build.get("result") or "", 80) or None,
            "reason": _text(build.get("reason") or "", 80) or None,
            "duration_seconds": (
                _elapsed_seconds(build.get("startTime"), build.get("finishTime"))
                if str(build.get("status") or "").casefold() == "completed"
                else None
            ),
            "branch": _text(build.get("sourceBranch") or "", 255) or None,
            "build_number": _text(build.get("buildNumber") or "", 160) or None,
            "definition_name": _text(definition.get("name") or "", 180) or None,
            "definition_id": build_definition_id,
        }, web_link.get("href"),
            build.get("startTime"), build.get("finishTime") or build.get("lastChangedDate"))
        if record:
            records.append(record)
            persisted_build_ids.add(build_id)

    expected_build_window_count = (
        min(build_count, MAX_RECORDS_PER_RESOURCE) if build_count is not None else None
    )
    build_window_complete = not invalid_build_data and (
        len(builds) == expected_build_window_count
        if expected_build_window_count is not None
        else len(builds) < MAX_RECORDS_PER_RESOURCE
    )
    regression_build_definition_inventory_complete = (
        definition_inventory_complete
        and build_window_complete
        and build_definition_identity_complete
        and len(persisted_build_ids) == len(build_ids)
    )
    completed_builds = [
        build for build in builds
        if isinstance(build, dict) and str(build.get("status") or "").casefold() == "completed"
    ][:MAX_PIPELINE_ARTIFACT_RUNS_PER_RESOURCE]
    artifact_run_ids: list[str] = []
    artifact_ids: list[str] = []
    artifact_records: list[IngestedRecord] = []
    artifact_error: str | None = None
    artifact_invalid = not build_window_complete
    if not build_window_complete:
        artifact_error = "build_inventory_window_incomplete"
    else:
        for build in completed_builds:
            run_id = str(build.get("id"))
            artifact_run_ids.append(run_id)
            try:
                artifacts_response, _artifact_http_response = _json_with_response(
                    client,
                    "GET",
                    f"{base}/{project_path}/_apis/build/builds/{quote(run_id, safe='')}/artifacts",
                    auth=auth,
                    params={"api-version": "7.1"},
                )
            except ConnectorError as error:
                artifact_error = str(getattr(error, "code", "provider_request_failed"))
                break
            if not isinstance(artifacts_response, list) or len(artifacts_response) > MAX_PIPELINE_ARTIFACTS_PER_RUN:
                artifact_invalid = True
                artifact_error = "provider_invalid_artifact_inventory"
                break
            definition = build.get("definition") if isinstance(build.get("definition"), dict) else {}
            run_title = build.get("buildNumber") or definition.get("name") or f"Build {run_id}"
            for artifact in artifacts_response:
                if len(artifact_ids) >= MAX_PIPELINE_ARTIFACTS_PER_RESOURCE:
                    artifact_invalid = True
                    artifact_error = "artifact_inventory_exceeds_safety_limit"
                    break
                record = _pipeline_artifact_record(
                    "azure_pipelines",
                    project,
                    run_id,
                    run_title,
                    build.get("startTime"),
                    build.get("finishTime") or build.get("lastChangedDate"),
                    build.get("sourceBranch"),
                    None,
                    artifact,
                )
                if record is None or record.external_id in artifact_ids:
                    artifact_invalid = True
                    artifact_error = "provider_invalid_artifact_inventory"
                    break
                artifact_ids.append(record.external_id)
                artifact_records.append(record)
            if artifact_invalid:
                break

    records.extend(artifact_records)
    artifact_inventory_complete = (
        build_window_complete
        and not artifact_invalid
        and artifact_error is None
        and len(artifact_run_ids) == len(completed_builds)
    )
    artifact_status = "completed" if artifact_inventory_complete else (
        "unavailable" if artifact_error and not artifact_run_ids else "incomplete"
    )
    artifact_marker_payload: dict[str, Any] = {
        "source": "azure_pipelines",
        "status": artifact_status,
        "artifact_inventory_complete": artifact_inventory_complete,
        "artifact_ids": artifact_ids,
        "build_run_ids": artifact_run_ids,
        "builds_checked": len(artifact_run_ids),
        "artifacts_seen": len(artifact_ids),
        "build_window_complete": build_window_complete,
        "build_window_limit": MAX_PIPELINE_ARTIFACT_RUNS_PER_RESOURCE,
    }
    if artifact_error:
        artifact_marker_payload["availability_reason"] = artifact_error
    artifact_marker = _record(
        "azure_pipeline_artifact_sync",
        project,
        f"Azure Pipelines artifact metadata for {resource.name}",
        artifact_marker_payload,
        None,
        updated=datetime.now(timezone.utc).isoformat(),
    )
    if artifact_marker:
        records.append(artifact_marker)

    runs: list[Any] = []
    test_inventory_complete = False
    while True:
        offset = len(runs)
        # Probe one additional item at the cap to distinguish an exact fit from truncation.
        page_size = min(MAX_RECORDS_PER_RESOURCE, MAX_AZURE_PIPELINE_TEST_RUNS - offset) if offset < MAX_AZURE_PIPELINE_TEST_RUNS else 1
        runs_response = _json(
            client, "GET", f"{base}/{project_path}/_apis/test/runs", auth=auth,
            params={"api-version": "7.1", "$top": page_size, "$skip": offset, "automated": "true", "includeRunDetails": "true"},
        )
        page = runs_response if isinstance(runs_response, list) else runs_response.get("value") if isinstance(runs_response, dict) else None
        raw_count = runs_response.get("count") if isinstance(runs_response, dict) else None
        if not isinstance(page, list) or len(page) > page_size or (raw_count is not None and (type(raw_count) is not int or raw_count < len(page))):
            raise ConnectorError("provider_invalid_response", "Azure DevOps returned an invalid test-run inventory.")
        if offset >= MAX_AZURE_PIPELINE_TEST_RUNS:
            test_inventory_complete = not page and (raw_count is None or raw_count <= offset)
            break
        runs.extend(page)
        if len(page) < page_size:
            if raw_count is None or raw_count <= len(page) or raw_count <= len(runs):
                test_inventory_complete = True
                break
            if not page:
                break
    test_run_ids: list[str] = []
    completed_test_run_details: list[tuple[str, dict[str, Any], int, str | None]] = []

    def nonnegative_count(value: Any) -> int | None:
        if isinstance(value, bool):
            return None
        try:
            result = int(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return result if result >= 0 else None

    for run in runs:
        if not isinstance(run, dict) or run.get("isAutomated") is not True:
            continue
        if str(run.get("state") or "").casefold() != "completed":
            continue
        run_id_raw = run.get("id")
        if isinstance(run_id_raw, bool) or not str(run_id_raw or "").isdigit():
            continue
        run_id = str(run_id_raw)
        tests = nonnegative_count(run.get("totalTests"))
        passed = nonnegative_count(run.get("passedTests"))
        failed = nonnegative_count(run.get("unanalyzedTests"))
        if tests is None or passed is None or failed is None or passed + failed > tests:
            continue
        run_ids_entry = run.get("runStatistics")
        flaky_metadata_available = isinstance(run_ids_entry, list) and (bool(run_ids_entry) or tests == 0)
        explicit_flaky_count = 0
        if flaky_metadata_available:
            for statistic in run_ids_entry:
                if not isinstance(statistic, dict):
                    flaky_metadata_available = False
                    break
                count_value = statistic.get("count")
                if type(count_value) is not int or count_value < 0 or count_value > tests:
                    flaky_metadata_available = False
                    break
                metadata_value = statistic.get("resultMetadata")
                if metadata_value is None:
                    metadata = []
                elif isinstance(metadata_value, str):
                    metadata = [metadata_value.casefold()]
                elif isinstance(metadata_value, list) and all(isinstance(value, str) for value in metadata_value):
                    metadata = [value.casefold() for value in metadata_value]
                else:
                    flaky_metadata_available = False
                    break
                if any(value not in {"flaky", "rerun"} for value in metadata):
                    flaky_metadata_available = False
                    break
                if "flaky" in metadata:
                    explicit_flaky_count += count_value
                    if explicit_flaky_count > tests:
                        flaky_metadata_available = False
                        break
        test_run_ids.append(run_id)
        payload = {
            "source": "azure_pipelines",
            "run_id": run_id,
            "state": "completed",
            "automated": True,
            "duration_seconds": _elapsed_seconds(run.get("startedDate"), run.get("completedDate")),
            "tests": tests,
            "passed": passed,
            "failed": failed,
            "not_applicable": nonnegative_count(run.get("notApplicableTests")),
            "incomplete": nonnegative_count(run.get("incompleteTests")),
            "explicit_flaky_count": explicit_flaky_count if flaky_metadata_available else None,
            "flaky_metadata_available": flaky_metadata_available,
            "flaky_statistics_validation_version": 1,
            "summary_complete": True,
        }
        build_ref = run.get("build") if isinstance(run.get("build"), dict) else {}
        if str(build_ref.get("id") or "").isdigit():
            payload["build_id"] = str(build_ref["id"])
        record = _record(
            "test_result", run_id, run.get("name") or f"Automated test run {run_id}", payload,
            run.get("webAccessUrl") or run.get("url"), run.get("startedDate") or run.get("createdDate"),
            run.get("completedDate") or run.get("lastUpdatedDate"),
        )
        if record:
            records.append(record)
            completed_test_run_details.append((
                run_id,
                run,
                tests,
                _provider_time(run.get("completedDate") or run.get("lastUpdatedDate")),
            ))

    completed_automated_run_count = sum(
        1 for run in runs
        if isinstance(run, dict)
        and run.get("isAutomated") is True
        and str(run.get("state") or "").casefold() == "completed"
    )
    test_inventory_complete = (
        test_inventory_complete
        and all(isinstance(run, dict) and type(run.get("isAutomated")) is bool
                and isinstance(run.get("state"), str) and bool(run["state"].strip())
                and not isinstance(run.get("id"), bool) and str(run.get("id") or "").isdigit()
                for run in runs)
        and len({str(run["id"]) for run in runs if isinstance(run, dict) and "id" in run}) == len(runs)
        and len(completed_test_run_details) == completed_automated_run_count
        and len(test_run_ids) == len(set(test_run_ids))
        and all(item[3] is not None for item in completed_test_run_details)
    )
    regression_test_run_inventory_complete = (
        test_inventory_complete
        and len(completed_test_run_details) == completed_automated_run_count
        and len(test_run_ids) == len(set(test_run_ids))
        and all(
            item[3] is not None
            and isinstance(item[1].get("build"), dict)
            and not isinstance(item[1]["build"].get("id"), bool)
            and re.fullmatch(r"[1-9][0-9]{0,17}", str(item[1]["build"].get("id") or "")) is not None
            and str(item[1]["build"].get("id")) in seen_build_ids
            for item in completed_test_run_details
        )
    )
    case_result_inventory_complete = (
        test_inventory_complete
        and len(completed_test_run_details) == completed_automated_run_count
        and all(item[3] is not None for item in completed_test_run_details)
    )
    case_result_records: list[IngestedRecord] = []
    case_result_ids: list[str] = []
    case_result_run_ids: list[str] = []
    case_result_error: str | None = None
    if case_result_inventory_complete:
        selected_test_runs = sorted(
            completed_test_run_details,
            key=lambda item: (_date(item[3]) or datetime.min.replace(tzinfo=timezone.utc), item[0]),
            reverse=True,
        )[:MAX_AZURE_TEST_CASE_RESULT_RUNS_PER_PROJECT]
        remaining_results = MAX_AZURE_TEST_CASE_RESULTS_PER_PROJECT
        try:
            for run_id, run, expected_count, completed_at in selected_test_runs:
                if expected_count > remaining_results:
                    case_result_inventory_complete = False
                    break
                gathered: list[dict[str, Any]] = []
                page_size = AZURE_TEST_CASE_RESULTS_PER_PAGE
                offsets = [0] if expected_count == 0 else range(0, expected_count, page_size)
                for offset in offsets:
                    requested_top = min(page_size, max(1, expected_count - offset))
                    response = _json(
                        client,
                        "GET",
                        f"{base}/{project_path}/_apis/test/runs/{quote(run_id, safe='')}/results",
                        auth=auth,
                        params={"api-version": "7.1", "$top": requested_top, "$skip": offset},
                    )
                    if isinstance(response, list):
                        page = response
                    elif isinstance(response, dict):
                        page = response.get("value")
                        if page is None:
                            page = response.get("results")
                        raw_count = response.get("count")
                    else:
                        page = None
                    if not isinstance(page, list) or len(page) > requested_top:
                        case_result_inventory_complete = False
                        break
                    if isinstance(response, dict) and raw_count is not None and (
                        type(raw_count) is not int or raw_count not in (len(page), expected_count)
                    ):
                        case_result_inventory_complete = False
                        break
                    gathered.extend(item for item in page if isinstance(item, dict))
                    if len(page) != sum(1 for item in page if isinstance(item, dict)):
                        case_result_inventory_complete = False
                        break
                    if len(page) < requested_top and len(gathered) < expected_count:
                        case_result_inventory_complete = False
                        break
                if (
                    not case_result_inventory_complete
                    or len(gathered) != expected_count
                ):
                    case_result_inventory_complete = False
                    break

                run_records: list[IngestedRecord] = []
                seen_result_ids: set[str] = set()
                for result in gathered:
                    raw_result_id = result.get("id")
                    raw_outcome = result.get("outcome")
                    if (
                        isinstance(raw_result_id, bool)
                        or re.fullmatch(r"[1-9][0-9]{0,17}", str(raw_result_id or "")) is None
                        or str(result.get("state") or "").casefold() != "completed"
                        or _azure_test_result_outcome(raw_outcome) == "unknown"
                    ):
                        case_result_inventory_complete = False
                        break
                    result_id = str(raw_result_id)
                    if result_id in seen_result_ids:
                        case_result_inventory_complete = False
                        break
                    seen_result_ids.add(result_id)
                    raw_title = result.get("testCaseTitle") or result.get("automatedTestName")
                    title = _text(raw_title or "Azure Pipelines test case", 500).strip()
                    if not title:
                        case_result_inventory_complete = False
                        break
                    duration_ms = result.get("durationInMs")
                    duration_seconds = None
                    if isinstance(duration_ms, (int, float)) and not isinstance(duration_ms, bool):
                        numeric_duration = float(duration_ms)
                        if math.isfinite(numeric_duration) and numeric_duration >= 0:
                            duration_seconds = round(numeric_duration / 1000, 3)
                    reference_hash = _provider_identity_hash("azure_devops", result.get("testCaseReferenceId"))
                    external_id = _provider_test_case_result_external_id(
                        "azure_pipelines", project, run_id, result_id,
                    )
                    record = _record(
                        "test_case_result",
                        external_id,
                        title,
                        {
                            "source": "azure_pipelines",
                            "run_id": run_id,
                            "outcome": _azure_test_result_outcome(raw_outcome),
                            "provider_outcome": _text(raw_outcome, 60),
                            "state": "completed",
                            "duration_seconds": duration_seconds,
                            "test_case_reference_hash": reference_hash,
                        },
                        created=result.get("startedDate"),
                        updated=result.get("completedDate") or result.get("lastUpdatedDate") or completed_at,
                    )
                    if record is None:
                        case_result_inventory_complete = False
                        break
                    run_records.append(record)
                if not case_result_inventory_complete or len(run_records) != expected_count:
                    case_result_inventory_complete = False
                    break
                case_result_records.extend(run_records)
                case_result_ids.extend(item.external_id for item in run_records)
                case_result_run_ids.append(run_id)
                remaining_results -= len(run_records)
        except ConnectorError as error:
            # Per-case detail is optional; preserve already ingested run summaries.
            case_result_inventory_complete = False
            case_result_error = str(getattr(error, "code", "provider_request_failed"))[:80]

    records.extend(case_result_records)
    case_result_marker_payload: dict[str, Any] = {
        "source": "azure_pipelines",
        "status": "completed" if case_result_inventory_complete else "incomplete",
        "test_case_result_inventory_complete": case_result_inventory_complete,
        "test_case_result_ids": case_result_ids,
        "test_case_result_run_ids": case_result_run_ids,
        "test_case_results_seen": len(case_result_ids),
        "runs_checked": len(case_result_run_ids),
        "run_window_limit": MAX_AZURE_TEST_CASE_RESULT_RUNS_PER_PROJECT,
    }
    if case_result_error:
        case_result_marker_payload["availability_reason"] = case_result_error
    case_result_marker = _record(
        "azure_pipeline_test_case_result_sync",
        project,
        f"Azure Pipelines per-test result inventory for {resource.name}",
        case_result_marker_payload,
        updated=datetime.now(timezone.utc).isoformat(),
    )
    if case_result_marker:
        records.append(case_result_marker)

    marker = _record("azure_pipeline_sync", project, resource.name, {
        "source": "azure_pipelines",
        "status": "completed",
        "definition_ids": definition_ids,
        "definition_inventory_complete": definition_inventory_complete,
        "definitions_seen": len(definition_ids),
        "build_ids": build_ids,
        "build_inventory_complete": build_inventory_complete,
        "build_window_complete": build_window_complete,
        "build_count": build_count,
        "test_run_ids": test_run_ids,
        "test_run_inventory_complete": test_inventory_complete,
        "test_run_inventory_validation_version": 1,
        "regression_definition_ids": regression_definition_ids,
        "regression_definition_mapping_complete": regression_definition_mapping_complete,
        "regression_build_definition_inventory_complete": regression_build_definition_inventory_complete,
        "regression_test_run_inventory_complete": regression_test_run_inventory_complete,
        "builds_seen": len(build_ids),
        "test_runs_seen": len(test_run_ids),
    }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
    if marker:
        records.append(marker)
    return records[:_azure_pipeline_record_limit()]


def _ado_carryover_evidence(
    client: httpx.Client,
    base: str,
    auth: Any,
    iteration_url: str,
    iteration: dict[str, Any],
    current_fields: dict[int, dict[str, Any]],
    done_statuses: set[str],
) -> dict[str, Any]:
    """Match current members to unfinished work at the preceding scheduled finish."""
    evidence: dict[str, Any] = {
        "carryover_available": False,
        "carryover_item_ids": [],
        "carryover_basis": "azure_devops_as_of_previous_scheduled_finish",
    }
    attributes = iteration.get("attributes")
    start = _date_with_timezone(attributes.get("startDate")) if isinstance(attributes, dict) else None
    current_path = iteration.get("path")
    if (start is None or not done_statuses or not isinstance(current_path, str) or not current_path.strip()
            or any(not isinstance(fields.get("System.IterationPath"), str) or not fields["System.IterationPath"].strip()
                   for fields in current_fields.values())):
        return evidence
    # The iteration workitems endpoint can include hierarchy parents assigned to
    # another sprint; only actual members of this iteration can be carried in.
    current_fields = {item_id: fields for item_id, fields in current_fields.items()
                      if fields["System.IterationPath"].strip().casefold() == current_path.strip().casefold()}
    try:
        response = _json(client, "GET", iteration_url, auth=auth, params={"api-version": "7.1"})
        values = response.get("value") if isinstance(response, dict) else None
        count = response.get("count") if isinstance(response, dict) else None
        if not isinstance(values, list) or type(count) is not int or count != len(values) or len(values) > MAX_ADO_ITERATIONS:
            return evidence
        previous = []
        for value in values:
            if not isinstance(value, dict) or not isinstance(value.get("attributes"), dict):
                return evidence
            if str(value["attributes"].get("timeFrame") or "").casefold() != "past":
                continue
            finish = _date_with_timezone(value["attributes"].get("finishDate"))
            if finish is None or not isinstance(value.get("path"), str) or not value["path"].strip() or not value.get("id"):
                return evidence
            if finish < start:
                previous.append((finish, value))
        if not previous:
            return {**evidence, "carryover_available": True}
        previous.sort(key=lambda pair: pair[0], reverse=True)
        finish, prior = previous[0]
        if len(previous) > 1 and previous[1][0] == finish:
            return evidence
        evidence.update({"previous_iteration_id": str(prior["id"]), "previous_finish": finish.isoformat()})
        eligible_ids = []
        for item_id, fields in current_fields.items():
            created = _date_with_timezone(fields.get("System.CreatedDate"))
            if created is None:
                return evidence
            if created <= finish:
                eligible_ids.append(item_id)
        historical_fields: dict[int, dict[str, Any]] = {}
        for offset in range(0, len(eligible_ids), 200):
            batch = eligible_ids[offset:offset + 200]
            response = _json(client, "GET", f"{base}/_apis/wit/workitems", auth=auth, params={
                "ids": ",".join(str(item_id) for item_id in batch),
                "fields": "System.State,System.IterationPath",
                "asOf": finish.isoformat(), "api-version": "7.1",
            })
            values = response.get("value") if isinstance(response, dict) else None
            if not isinstance(values, list) or len(values) != len(batch):
                return evidence
            for value in values:
                item_id = value.get("id") if isinstance(value, dict) else None
                fields = value.get("fields") if isinstance(value, dict) else None
                if type(item_id) is not int or item_id not in batch or item_id in historical_fields or not isinstance(fields, dict):
                    return evidence
                if not isinstance(fields.get("System.State"), str) or not fields["System.State"].strip() or not isinstance(fields.get("System.IterationPath"), str):
                    return evidence
                historical_fields[item_id] = fields
        carried = [str(item_id) for item_id, fields in historical_fields.items()
            if fields["System.IterationPath"].strip().casefold() == prior["path"].strip().casefold()
            and fields["System.State"].strip().casefold() not in done_statuses]
        return {**evidence, "carryover_available": True, "carryover_item_ids": sorted(carried)}
    except ConnectorError:
        return evidence


def _ado_sprint_progress_records(
    client: httpx.Client,
    resource: IntegrationResource,
    base: str,
    auth: Any,
    project_id: str,
    team_id: str,
    metadata: dict[str, Any],
) -> list[IngestedRecord]:
    """Persist bounded current Azure DevOps iteration membership and mapped states."""
    project_path = quote(project_id, safe="")
    team_path = quote(team_id, safe="")
    estimate_field = str(metadata.get("_engos_velocity_effort_field") or "")
    estimate_definition = VELOCITY_EFFORT_FIELDS.get(estimate_field)
    iteration_url = f"{base}/{project_path}/{team_path}/_apis/work/teamsettings/iterations"
    response = _json(client, "GET", iteration_url, auth=auth, params={
        "$timeframe": "current", "api-version": "7.1",
    })
    values = response.get("value") if isinstance(response, dict) else None
    if not isinstance(values, list):
        raise ConnectorError("provider_invalid_response", "Azure DevOps returned an invalid current iteration inventory.")
    count = response.get("count") if isinstance(response, dict) else None
    inventory_complete = (
        isinstance(count, int) and not isinstance(count, bool) and count == len(values)
    ) or (
        (not isinstance(count, int) or isinstance(count, bool)) and len(values) < MAX_ADO_ITERATIONS
    )
    iterations: list[dict[str, Any]] = []
    for item in values:
        if not isinstance(item, dict):
            inventory_complete = False
            continue
        attributes = item.get("attributes") if isinstance(item.get("attributes"), dict) else {}
        if str(attributes.get("timeFrame") or "").casefold() != "current":
            inventory_complete = False
            continue
        iteration_id = str(item.get("id") or "")
        if not re.fullmatch(r"[A-Fa-f0-9-]{36}", iteration_id):
            inventory_complete = False
            continue
        iterations.append(item)
    if len(iterations) > MAX_JIRA_SPRINTS_PER_BOARD:
        inventory_complete = False
    iterations = iterations[:MAX_JIRA_SPRINTS_PER_BOARD]

    capacity_records = _ado_team_capacity_records(
        client,
        resource,
        base,
        auth,
        project_path,
        team_path,
        iterations,
        inventory_complete,
    )

    workflow_mapping = metadata.get("_engos_workflow_phase_mapping")
    workflow_mapping = workflow_mapping if isinstance(workflow_mapping, dict) else {}

    def statuses_for(phase: str) -> set[str]:
        values_for_phase = workflow_mapping.get(phase)
        if not isinstance(values_for_phase, list):
            return set()
        return {
            value.strip().casefold()
            for value in values_for_phase
            if isinstance(value, str) and value.strip()
        }

    phase_statuses = {
        phase: statuses_for(phase)
        for phase in ("requirements", "development", "qa", "release")
    }
    done_statuses = statuses_for("done")
    not_started_statuses = statuses_for("not_started")
    blocked_statuses = statuses_for("blocked")
    phase_mapping_available = any(phase_statuses.values())
    observed_at = datetime.now(timezone.utc).isoformat()
    allocation_effort_unit = metadata.get("_engos_allocation_effort_unit")
    allocation_mapping_enabled = allocation_effort_unit in {"hours", "days"}
    records: list[IngestedRecord] = list(capacity_records)
    sprint_ids: list[str] = []
    tags_available_for_all = True

    for iteration in iterations:
        iteration_id = str(iteration["id"])
        external_id = f"{team_id}:{iteration_id}"
        sprint_ids.append(external_id)
        iteration_path = f"{iteration_url}/{quote(iteration_id, safe='')}/workitems"
        membership = _json(client, "GET", iteration_path, auth=auth, params={"api-version": "7.1"})
        relations = membership.get("workItemRelations") if isinstance(membership, dict) else None
        membership_complete = isinstance(relations, list)
        relations = relations if isinstance(relations, list) else []
        if len(relations) > MAX_ADO_ITERATION_WORK_ITEMS:
            membership_complete = False
        issue_ids: list[int] = []
        for relation in relations[:MAX_ADO_ITERATION_WORK_ITEMS]:
            target = relation.get("target") if isinstance(relation, dict) else None
            item_id = target.get("id") if isinstance(target, dict) else None
            if isinstance(item_id, int) and not isinstance(item_id, bool) and item_id > 0:
                issue_ids.append(item_id)
            elif isinstance(item_id, str) and item_id.isdigit() and int(item_id) > 0:
                issue_ids.append(int(item_id))
            else:
                membership_complete = False
        if len(set(issue_ids)) != len(issue_ids):
            issue_ids = list(dict.fromkeys(issue_ids))

        # Parent estimates roll up child work; only leaf items contribute to allocation.
        selected_item_ids = {str(item_id) for item_id in issue_ids}
        allocation_parent_ids = {
            str(relation["source"]["id"])
            for relation in relations[:MAX_ADO_ITERATION_WORK_ITEMS]
            if isinstance(relation, dict)
            and relation.get("rel") == "System.LinkTypes.Hierarchy-Forward"
            and isinstance(relation.get("source"), dict)
            and relation["source"].get("id") is not None
            and isinstance(relation.get("target"), dict)
            and str(relation["target"].get("id")) in selected_item_ids
        }

        work_items_by_id: dict[int, dict[str, Any]] = {}
        if issue_ids:
            response_items = _json(
                client,
                "GET",
                f"{base}/_apis/wit/workitems",
                auth=auth,
                params={
                    "ids": ",".join(str(item_id) for item_id in issue_ids),
                    "fields": ",".join([
                        "System.Title",
                        "System.State",
                        "System.Tags",
                        "System.CreatedDate",
                        "System.IterationPath",
                        "System.WorkItemType",
                        *([estimate_field] if estimate_definition else []),
                        *(["System.AssignedTo", "Microsoft.VSTS.Scheduling.RemainingWork"] if allocation_mapping_enabled else []),
                    ]),
                    "api-version": "7.1",
                },
            )
            work_items = response_items.get("value") if isinstance(response_items, dict) else None
            if not isinstance(work_items, list):
                membership_complete = False
            else:
                for work_item in work_items:
                    if not isinstance(work_item, dict):
                        membership_complete = False
                        continue
                    try:
                        item_id = int(work_item.get("id"))
                    except (TypeError, ValueError, OverflowError):
                        membership_complete = False
                        continue
                    fields = work_item.get("fields")
                    if item_id in issue_ids and isinstance(fields, dict):
                        work_items_by_id[item_id] = fields
            if len(work_items_by_id) != len(issue_ids):
                membership_complete = False

        items: list[dict[str, Any]] = []
        for item_id in issue_ids:
            fields = work_items_by_id.get(item_id, {})
            state_value = fields.get("System.State")
            state_name = state_value.strip().casefold() if isinstance(state_value, str) else ""
            if state_name in done_statuses:
                state = "completed"
            elif state_name in not_started_statuses:
                state = "not_started"
            elif any(state_name in mapped for mapped in phase_statuses.values()):
                state = "in_progress"
            elif state_name in blocked_statuses:
                state = "in_progress"
            else:
                state = "unknown"
            tag_value = fields.get("System.Tags")
            if isinstance(tag_value, str):
                tags = {tag.strip().casefold() for tag in tag_value.split(";") if tag.strip()}
                tag_blocked = "blocked" in tags
            elif tag_value is None and item_id in work_items_by_id and state_name:
                # Azure DevOps omits unset Tags even when the field is explicitly requested.
                tag_blocked = False
            else:
                tag_blocked = False
                tags_available_for_all = False
            item_payload = {
                "id": str(item_id),
                "title": " ".join(_text(fields.get("System.Title"), 180).split()) or None,
                "state": state,
                "blocked": state_name in blocked_statuses or tag_blocked,
            }
            estimate = fields.get(estimate_field) if estimate_definition else None
            item_payload["estimate"] = (
                float(estimate) if isinstance(estimate, (int, float)) and not isinstance(estimate, bool)
                and math.isfinite(estimate) and estimate >= 0 else None
            )
            item_payload["estimate_unit_code"] = estimate_definition[1] if estimate_definition else None
            # Native Tasks track Remaining Work, not the backlog item's estimate.
            item_payload["estimate_required"] = fields.get("System.WorkItemType") != "Task"
            if allocation_mapping_enabled:
                assigned_to = fields.get("System.AssignedTo")
                provider_identity = (
                    assigned_to.get("id") or assigned_to.get("uniqueName")
                    if isinstance(assigned_to, dict)
                    else assigned_to
                )
                remaining_effort = fields.get("Microsoft.VSTS.Scheduling.RemainingWork")
                valid_remaining_effort = (
                    isinstance(remaining_effort, (int, float))
                    and not isinstance(remaining_effort, bool)
                    and math.isfinite(float(remaining_effort))
                    and float(remaining_effort) >= 0
                )
                item_payload.update({
                    "allocation_is_parent": str(item_id) in allocation_parent_ids,
                    "assignee_provider_identity_hash": _provider_identity_hash("azure_devops", provider_identity),
                    "remaining_effort": round(float(remaining_effort), 6) if valid_remaining_effort else None,
                })
            items.append(item_payload)

        counts = _sprint_progress_counts(items)
        attributes = iteration.get("attributes") if isinstance(iteration.get("attributes"), dict) else {}
        start_date = _date(attributes.get("startDate"))
        finish_date = _date_with_timezone(attributes.get("finishDate"))
        carryover = _ado_carryover_evidence(client, base, auth, iteration_url, iteration, work_items_by_id, done_statuses)
        carryover["carryover_available"] = carryover["carryover_available"] and membership_complete
        snapshot_payload = {
            "source": "azure_devops",
            "team_id": team_id,
            "iteration_id": iteration_id,
            "state": "active",
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": finish_date.isoformat() if finish_date else None,
            "items": items,
            "membership_complete": membership_complete,
            "done_mapping_available": bool(done_statuses),
            "not_started_mapping_available": bool(not_started_statuses),
            "phase_mapping_available": phase_mapping_available,
            "blocked_mapping_available": bool(blocked_statuses) or (bool(sprint_ids) and tags_available_for_all),
            "state_mapping_complete": counts["unmapped_items"] == 0,
            **carryover,
            **counts,
        }
        if allocation_mapping_enabled:
            snapshot_payload["allocation_effort_unit"] = allocation_effort_unit
        snapshot = _record(
            "sprint_progress_snapshot",
            external_id,
            " ".join(_text(iteration.get("name"), 128).split()) or f"Azure DevOps current iteration {iteration_id}",
            snapshot_payload,
            iteration.get("url"),
            start_date.isoformat() if start_date else None,
            observed_at,
        )
        if snapshot:
            records.append(snapshot)
        history = _record(
            "sprint_carryover_snapshot",
            f"{external_id}:{carryover.get('previous_iteration_id', 'none')}",
            "Azure DevOps previous-boundary carry-over evidence",
            {"source": "azure_devops", "current_iteration_id": iteration_id,
             "current_item_ids": [item["id"] for item in items], **carryover},
            updated=observed_at,
        )
        if history:
            records.append(history)

    marker = _record(
        "sprint_progress_sync",
        team_id,
        resource.name,
        {
            "source": "azure_devops",
            "status": "completed",
            "team_id": team_id,
            "sprint_ids": sprint_ids,
            "inventory_complete": inventory_complete,
            "done_mapping_available": bool(done_statuses),
            "not_started_mapping_available": bool(not_started_statuses),
            "phase_mapping_available": phase_mapping_available,
            "blocked_mapping_available": bool(blocked_statuses) or (bool(sprint_ids) and tags_available_for_all),
            "records_seen": len(records),
        },
        getattr(resource, "url", None),
        updated=observed_at,
    )
    if marker:
        records.append(marker)
    return records


def _ado_team_capacity_records(
    client: httpx.Client,
    resource: IntegrationResource,
    base: str,
    auth: Any,
    project_path: str,
    team_path: str,
    iterations: list[dict[str, Any]],
    iteration_inventory_complete: bool,
) -> list[IngestedRecord]:
    """Persist only aggregate current-team capacity; never retain member identities or leave ranges."""
    observed_at = datetime.now(timezone.utc).isoformat()
    team_id = str(resource.external_id or "")
    metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
    snapshot_ids: list[str] = []
    reason: str | None = None
    inventory_complete = False
    snapshot: IngestedRecord | None = None

    if not iteration_inventory_complete:
        reason = "Azure DevOps current-iteration inventory is incomplete; retry the team sync before calculating capacity."
    elif len(iterations) != 1:
        reason = (
            "Azure DevOps has no single current iteration for this selected team."
            if not iterations
            else "Azure DevOps returned multiple current iterations for this team; capacity cannot be assigned to one period."
        )
        inventory_complete = not iterations
    else:
        iteration = iterations[0]
        iteration_id = str(iteration.get("id") or "")
        attributes = iteration.get("attributes") if isinstance(iteration.get("attributes"), dict) else {}
        start_date = _date(attributes.get("startDate"))
        finish_date = _date(attributes.get("finishDate"))
        if start_date is None or finish_date is None or start_date.date() > finish_date.date():
            reason = "The current Azure DevOps iteration is missing a valid start or finish date."
        else:
            settings_url = f"{base}/{project_path}/{team_path}/_apis/work/teamsettings"
            capacity_url = (
                f"{base}/{project_path}/{team_path}/_apis/work/teamsettings/iterations/"
                f"{quote(iteration_id, safe='')}/capacities"
            )
            try:
                settings = _json(client, "GET", settings_url, auth=auth, params={"api-version": "7.1"})
                capacity = _json(client, "GET", capacity_url, auth=auth, params={"api-version": "7.1"})
            except ConnectorError as error:
                reason = f"Azure DevOps team settings or capacity data is unavailable ({error.code}); verify Work read access and retry sync."
            else:
                raw_working_days = settings.get("workingDays") if isinstance(settings, dict) else None
                valid_days = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
                working_days = [
                    value.strip().casefold()
                    for value in raw_working_days
                    if isinstance(value, str) and value.strip()
                ] if isinstance(raw_working_days, list) else []
                team_members = capacity.get("teamMembers") if isinstance(capacity, dict) else None
                total_capacity = capacity.get("totalCapacityPerDay") if isinstance(capacity, dict) else None
                total_days_off = capacity.get("totalDaysOff") if isinstance(capacity, dict) else None
                valid_capacity = (
                    isinstance(total_capacity, (int, float))
                    and not isinstance(total_capacity, bool)
                    and math.isfinite(float(total_capacity))
                    and float(total_capacity) >= 0
                )
                valid_days_off = type(total_days_off) is int and total_days_off >= 0
                valid_members = (
                    isinstance(team_members, list)
                    and len(team_members) <= MAX_ADO_CAPACITY_TEAM_MEMBERS
                    and all(isinstance(member, dict) for member in team_members)
                )
                valid_working_days = (
                    bool(working_days)
                    and len(working_days) == len(raw_working_days or [])
                    and len(set(working_days)) == len(working_days)
                    and set(working_days).issubset(valid_days)
                )
                if not (valid_capacity and valid_days_off and valid_members and valid_working_days):
                    reason = "Azure DevOps returned incomplete or invalid team capacity, member-count, leave-total, or working-day data."
                else:
                    allocation_effort_unit = metadata.get("_engos_allocation_effort_unit")
                    member_capacities: list[dict[str, Any]] = []
                    allocation_roster_complete = False
                    if allocation_effort_unit in {"hours", "days"}:
                        member_capacities, allocation_roster_complete = _ado_member_remaining_capacities(
                            team_members,
                            start_date.date(),
                            finish_date.date(),
                            working_days,
                        )
                        capacity_sum = sum(float(member.get("capacity_per_day", 0)) for member in member_capacities)
                        allocation_roster_complete = allocation_roster_complete and (
                            len(member_capacities) == len(team_members)
                            and abs(capacity_sum - float(total_capacity)) <= max(0.000001, abs(float(total_capacity)) * 0.000001)
                        )
                    snapshot_id = f"{team_id}:{iteration_id}"
                    team_name = _text(metadata.get("team_name") or resource.name or "Azure DevOps team", 180)
                    snapshot_payload = {
                        "source": "azure_devops",
                        "state": "active",
                        "team_id": team_id,
                        "iteration_id": iteration_id,
                        "start_date": start_date.date().isoformat(),
                        "end_date": finish_date.date().isoformat(),
                        "working_days": working_days,
                        "team_member_count": len(team_members),
                        "total_capacity_per_day": round(float(total_capacity), 6),
                        "total_days_off": total_days_off,
                    }
                    if allocation_effort_unit in {"hours", "days"}:
                        snapshot_payload.update({
                            "allocation_effort_unit": allocation_effort_unit,
                            "allocation_roster_complete": allocation_roster_complete,
                            "member_capacities": member_capacities if allocation_roster_complete else [],
                        })
                    snapshot = _record(
                        "team_capacity_snapshot",
                        snapshot_id,
                        f"{team_name} current iteration capacity",
                        snapshot_payload,
                        updated=observed_at,
                    )
                    if snapshot is not None:
                        snapshot_ids.append(snapshot_id)
                        inventory_complete = True

    records = [snapshot] if snapshot is not None else []
    marker_payload: dict[str, Any] = {
        "source": "azure_devops",
        "status": "completed",
        "team_id": team_id,
        "inventory_complete": inventory_complete,
        "snapshot_ids": snapshot_ids,
    }
    if reason:
        marker_payload["availability_reason"] = reason
    marker = _record(
        "team_capacity_sync",
        team_id,
        _text(metadata.get("team_name") or resource.name or "Azure DevOps team", 180),
        marker_payload,
        getattr(resource, "url", None),
        updated=observed_at,
    )
    if marker is not None:
        records.append(marker)
    return records


def _ado_member_remaining_capacities(
    team_members: list[Any],
    iteration_start: date,
    iteration_finish: date,
    working_days: list[str],
    today: date | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Return a privacy-safe roster with remaining capacity through iteration end."""
    if not team_members or len(team_members) > MAX_ADO_CAPACITY_TEAM_MEMBERS:
        return [], False
    if iteration_start > iteration_finish or (iteration_finish - iteration_start).days > 366:
        return [], False
    valid_weekdays = {
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
        "friday": 4, "saturday": 5, "sunday": 6,
    }
    if (
        not working_days
        or len(set(working_days)) != len(working_days)
        or any(day not in valid_weekdays for day in working_days)
    ):
        return [], False

    as_of = today or datetime.now(timezone.utc).date()
    if iteration_finish < as_of:
        return [], False
    first_day = max(iteration_start, as_of)
    scheduled_days = {
        first_day + timedelta(days=offset)
        for offset in range((iteration_finish - first_day).days + 1)
        if (first_day + timedelta(days=offset)).weekday() in {valid_weekdays[day] for day in working_days}
    }

    capacities: list[dict[str, Any]] = []
    seen_identity_hashes: set[str] = set()
    for member in team_members:
        if not isinstance(member, dict):
            return [], False
        team_member = member.get("teamMember")
        identity_hash = _provider_identity_hash(
            "azure_devops",
            team_member.get("id") if isinstance(team_member, dict) else None,
        )
        activities = member.get("activities")
        days_off = member.get("daysOff")
        if (
            identity_hash is None
            or identity_hash in seen_identity_hashes
            or not isinstance(activities, list)
            or not activities
            or len(activities) > 100
            or not isinstance(days_off, list)
            or len(days_off) > 500
        ):
            return [], False
        seen_identity_hashes.add(identity_hash)

        capacity_per_day = 0.0
        for activity in activities:
            if not isinstance(activity, dict):
                return [], False
            capacity = activity.get("capacityPerDay")
            if (
                not isinstance(capacity, (int, float))
                or isinstance(capacity, bool)
                or not math.isfinite(float(capacity))
                or float(capacity) < 0
            ):
                return [], False
            capacity_per_day += float(capacity)
        if not math.isfinite(capacity_per_day):
            return [], False

        leave_ranges: list[tuple[date, date]] = []
        for period in days_off:
            if not isinstance(period, dict):
                return [], False
            period_start = _date(period.get("start"))
            period_finish = _date(period.get("end"))
            if period_start is None or period_finish is None or period_start.date() > period_finish.date():
                return [], False
            first_off = max(period_start.date(), first_day)
            last_off = min(period_finish.date(), iteration_finish)
            if first_off <= last_off:
                if (last_off - first_off).days > 366:
                    return [], False
                leave_ranges.append((first_off, last_off))
        leave_ranges.sort()
        merged_leave_ranges: list[tuple[date, date]] = []
        for leave_start, leave_finish in leave_ranges:
            if merged_leave_ranges and leave_start <= merged_leave_ranges[-1][1] + timedelta(days=1):
                previous_start, previous_finish = merged_leave_ranges[-1]
                merged_leave_ranges[-1] = (previous_start, max(previous_finish, leave_finish))
            else:
                merged_leave_ranges.append((leave_start, leave_finish))
        days_off_dates: set[date] = set()
        for leave_start, leave_finish in merged_leave_ranges:
            days_off_dates.update(
                leave_start + timedelta(days=offset)
                for offset in range((leave_finish - leave_start).days + 1)
            )
        available_workdays = len(scheduled_days - days_off_dates)
        capacities.append({
            "assignee_provider_identity_hash": identity_hash,
            "capacity_per_day": round(capacity_per_day, 6),
            "remaining_capacity": round(capacity_per_day * available_workdays, 6),
        })

    return capacities, len(capacities) == len(team_members)


def _ado_iteration_records(
    client: httpx.Client,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    """Ingest normalized iteration velocity evidence for one explicitly mapped team."""
    base = _custom_url(credentials.get("organization_url", ""), provider="Azure DevOps", allowed_suffixes=("dev.azure.com", "visualstudio.com"))
    metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
    project_id = str(metadata.get("project_id") or "")
    team_id = str(resource.external_id or "")
    if not re.fullmatch(r"[A-Fa-f0-9-]{36}", project_id) or not re.fullmatch(r"[A-Fa-f0-9-]{36}", team_id):
        raise ConnectorError("invalid_source_resource", "The selected Azure DevOps team scope is incomplete or invalid.")

    effort_field = str(metadata.get("_engos_velocity_effort_field") or "")
    effort_definition = VELOCITY_EFFORT_FIELDS.get(effort_field)
    auth = _ado_auth(credentials)
    project_path = quote(project_id, safe="")
    team_path = quote(team_id, safe="")
    progress_records = _ado_sprint_progress_records(client, resource, base, auth, project_id, team_id, metadata)
    if effort_definition is None:
        reason = "Map this team's Story Points, Effort, or Size field in onboarding before calculating Team Velocity."
        marker = _record("sprint_velocity_sync", team_id, resource.name, {
            "source": "azure_devops", "status": "completed", "team_id": team_id,
            "sprint_ids": [], "availability_reason": reason,
        }, getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat())
        return progress_records + ([marker] if marker else [])

    effort_name, effort_unit = effort_definition
    iteration_url = f"{base}/{project_path}/{team_path}/_apis/work/teamsettings/iterations"
    response = _json(client, "GET", iteration_url, auth=auth, params={"api-version": "7.1"})
    values = response.get("value") if isinstance(response, dict) else None
    if not isinstance(values, list):
        raise ConnectorError("provider_invalid_response", "Azure DevOps returned an invalid team iteration inventory.")

    count = response.get("count") if isinstance(response, dict) else None
    inventory_complete = len(values) < MAX_ADO_ITERATIONS
    if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
        inventory_complete = count <= len(values)
    iterations: list[tuple[datetime, datetime | None, dict[str, Any]]] = []
    for item in values[:MAX_ADO_ITERATIONS]:
        if not isinstance(item, dict):
            inventory_complete = False
            continue
        attributes = item.get("attributes") if isinstance(item, dict) and isinstance(item.get("attributes"), dict) else {}
        time_frame = str(attributes.get("timeFrame") or "").casefold()
        if not time_frame:
            inventory_complete = False
            continue
        if time_frame != "past":
            continue
        iteration_id = str(item.get("id") or "")
        finish_date = _date(attributes.get("finishDate"))
        if not re.fullmatch(r"[A-Fa-f0-9-]{36}", iteration_id) or finish_date is None:
            inventory_complete = False
            continue
        start_date = _date(attributes.get("startDate"))
        iterations.append((finish_date, start_date, item))
    iterations.sort(key=lambda row: (row[0], str(row[2].get("id"))), reverse=True)
    selected_iterations = iterations[:MAX_JIRA_SPRINTS_PER_BOARD]

    workflow_mapping = metadata.get("_engos_workflow_phase_mapping")
    done_statuses = workflow_mapping.get("done") if isinstance(workflow_mapping, dict) else None
    normalized_done = {
        status.strip().casefold()
        for status in done_statuses
        if isinstance(status, str) and status.strip()
    } if isinstance(done_statuses, list) else set()
    fields_param = f"System.State,Microsoft.VSTS.Common.ClosedDate,{effort_field}"
    records: list[IngestedRecord] = list(progress_records)
    sprint_ids: list[str] = []
    for finish_date, start_date, iteration in selected_iterations:
        iteration_id = str(iteration["id"])
        iteration_name = _text(iteration.get("name") or iteration.get("path") or iteration_id, 255)
        iteration_path = f"{base}/{project_path}/{team_path}/_apis/work/teamsettings/iterations/{quote(iteration_id, safe='')}/workitems"
        membership_complete = True
        issue_ids: list[int] = []
        try:
            membership = _json(client, "GET", iteration_path, auth=auth, params={"api-version": "7.1"})
            relations = membership.get("workItemRelations") if isinstance(membership, dict) else None
            if not isinstance(relations, list):
                membership_complete = False
                relations = []
            if len(relations) > MAX_ADO_ITERATION_WORK_ITEMS:
                membership_complete = False
            for relation in relations[:MAX_ADO_ITERATION_WORK_ITEMS]:
                target = relation.get("target") if isinstance(relation, dict) else None
                item_id = target.get("id") if isinstance(target, dict) else None
                if isinstance(item_id, int) and not isinstance(item_id, bool) and item_id > 0:
                    issue_ids.append(item_id)
                elif isinstance(item_id, str) and item_id.isdigit() and int(item_id) > 0:
                    issue_ids.append(int(item_id))
            issue_ids = list(dict.fromkeys(issue_ids))
        except ConnectorError:
            membership_complete = False

        work_items_by_id: dict[int, dict[str, Any]] = {}
        estimate_snapshot_complete = True
        if issue_ids:
            try:
                work_items_response = _json(
                    client,
                    "GET",
                    f"{base}/_apis/wit/workitems",
                    auth=auth,
                    params={
                        "ids": ",".join(str(item_id) for item_id in issue_ids),
                        "fields": fields_param,
                        "asOf": finish_date.isoformat(),
                        "api-version": "7.1",
                    },
                )
                work_items = work_items_response.get("value") if isinstance(work_items_response, dict) else None
                if not isinstance(work_items, list):
                    membership_complete = False
                    estimate_snapshot_complete = False
                else:
                    for work_item in work_items:
                        if not isinstance(work_item, dict):
                            membership_complete = False
                            estimate_snapshot_complete = False
                            continue
                        try:
                            work_item_id = int(work_item.get("id"))
                        except (TypeError, ValueError, OverflowError):
                            membership_complete = False
                            estimate_snapshot_complete = False
                            continue
                        if work_item_id in issue_ids and isinstance(work_item.get("fields"), dict):
                            work_items_by_id[work_item_id] = work_item["fields"]
                        else:
                            estimate_snapshot_complete = False
            except ConnectorError:
                membership_complete = False
                estimate_snapshot_complete = False
        if len(work_items_by_id) != len(issue_ids):
            membership_complete = False
            estimate_snapshot_complete = False

        estimated_issue_count = 0
        committed_points = 0.0
        completed_issue_count = 0
        completed_points = 0.0
        eligibility_reasons: list[str] = []
        if not membership_complete:
            eligibility_reasons.append("incomplete_sprint_membership")
        if not issue_ids:
            eligibility_reasons.append("empty_sprint_membership")
        if not normalized_done:
            eligibility_reasons.append("missing_done_state_mapping")
        missing_estimate = False
        missing_close_date = False
        for item_id in issue_ids:
            fields = work_items_by_id.get(item_id)
            if not isinstance(fields, dict):
                missing_estimate = True
                continue
            estimate = fields.get(effort_field)
            if isinstance(estimate, bool):
                missing_estimate = True
            else:
                try:
                    numeric_estimate = float(estimate)
                except (TypeError, ValueError, OverflowError):
                    missing_estimate = True
                else:
                    if not math.isfinite(numeric_estimate) or numeric_estimate < 0:
                        missing_estimate = True
                    else:
                        estimated_issue_count += 1
                        committed_points += numeric_estimate
            state = fields.get("System.State")
            if not isinstance(state, str) or state.strip().casefold() not in normalized_done:
                continue
            closed_at = _date_with_timezone(fields.get("Microsoft.VSTS.Common.ClosedDate"))
            if closed_at is None:
                missing_close_date = True
            elif closed_at <= finish_date:
                completed_issue_count += 1
                if not isinstance(estimate, bool):
                    try:
                        completed_estimate = float(estimate)
                    except (TypeError, ValueError, OverflowError):
                        continue
                    if math.isfinite(completed_estimate) and completed_estimate >= 0:
                        completed_points += completed_estimate
        if missing_estimate or estimated_issue_count != len(issue_ids):
            eligibility_reasons.append("missing_effort_estimates")
        if missing_close_date:
            eligibility_reasons.append("missing_completion_timestamps")
        if not estimate_snapshot_complete:
            eligibility_reasons.append("incomplete_estimate_snapshot")

        sprint_external_id = f"{team_id}:{iteration_id}"
        sprint_ids.append(sprint_external_id)
        payload = {
            "source": "azure_devops",
            "team_id": team_id,
            "team_name": _text(metadata.get("team_name") or resource.name, 180),
            "iteration_id": iteration_id,
            "iteration_path": _text(iteration.get("path") or "", 500),
            "state": "closed",
            "start_date": start_date.isoformat() if start_date else None,
            "complete_date": finish_date.isoformat(),
            "completion_date_basis": "scheduled_iteration_finish_date",
            "estimate_snapshot_basis": "azure_devops_as_of_scheduled_iteration_finish_date",
            "estimate_as_of": finish_date.isoformat(),
            "estimate_snapshot_complete": estimate_snapshot_complete,
            "membership_complete": membership_complete,
            "inventory_complete": inventory_complete,
            "issue_count": len(issue_ids),
            "estimated_issue_count": estimated_issue_count,
            "completed_issue_count": completed_issue_count,
            "committed_points": round(committed_points, 6),
            "completed_points": round(completed_points, 6),
            "estimate_field_id": effort_field,
            "estimate_field_name": effort_name,
            "estimate_unit_code": effort_unit,
            "velocity_eligible": not eligibility_reasons and estimate_snapshot_complete and estimated_issue_count == len(issue_ids),
            "eligibility_reasons": list(dict.fromkeys(eligibility_reasons)),
        }
        snapshot = _record(
            "sprint_snapshot", sprint_external_id, iteration_name, payload,
            f"{base}/{project_path}/{team_path}/_boards/board/t/{quote(iteration_id, safe='')}",
            start_date.isoformat() if start_date else None,
            finish_date.isoformat(),
        )
        if snapshot:
            records.append(snapshot)

    marker_payload: dict[str, Any] = {
        "source": "azure_devops",
        "status": "completed",
        "team_id": team_id,
        "sprint_ids": sprint_ids,
        "inventory_complete": inventory_complete,
        "records_seen": len(records),
        "estimate_field_id": effort_field,
        "estimate_field_name": effort_name,
        "estimate_unit_code": effort_unit,
    }
    if not inventory_complete:
        marker_payload["availability_reason"] = "The Azure DevOps team returned a bounded or incomplete iteration inventory; velocity is withheld."
    marker = _record(
        "sprint_velocity_sync", team_id, resource.name, marker_payload,
        getattr(resource, "url", None), updated=datetime.now(timezone.utc).isoformat(),
    )
    if marker:
        records.append(marker)
    return records


def _ado_status_history_records(
    client: httpx.Client,
    base: str,
    project: str,
    auth: Any,
    issue_ids: list[str],
    candidate_issue_count: int | None = None,
) -> list[IngestedRecord]:
    """Fetch bounded Azure DevOps state updates, omitting identity and free-text fields."""
    candidate_ids = list(dict.fromkeys(issue_ids[:MAX_RECORDS_PER_RESOURCE]))
    candidate_count = max(len(candidate_ids), candidate_issue_count or 0)
    selected_ids = candidate_ids[:MAX_ADO_HISTORY_ISSUES_PER_RESOURCE]
    unsampled_issues = max(0, candidate_count - len(selected_ids))

    def fetch_updates(issue_id: str) -> tuple[list[dict[str, Any]], bool, str | None]:
        endpoint = f"{base}/{quote(project, safe='')}/_apis/wit/workItems/{quote(issue_id, safe='')}/updates"
        try:
            response = _json(
                client,
                "GET",
                endpoint,
                auth=auth,
                params={"api-version": "7.1", "$top": MAX_ADO_HISTORY_UPDATES_PER_ITEM, "$skip": 0},
            )
        except ConnectorError as error:
            return [], False, error.code
        values = response.get("value") if isinstance(response, dict) else None
        count = response.get("count") if isinstance(response, dict) else None
        if not isinstance(values, list) or not isinstance(count, int) or isinstance(count, bool) or count < 0:
            return [], False, "provider_invalid_response"
        updates = [item for item in values[:MAX_ADO_HISTORY_UPDATES_PER_ITEM] if isinstance(item, dict)]
        if count > len(updates):
            return updates, False, "provider_page_limit"
        return updates, True, None

    fetched: dict[str, tuple[list[dict[str, Any]], bool, str | None]] = {}
    if selected_ids:
        with ThreadPoolExecutor(max_workers=min(MAX_ADO_HISTORY_REQUEST_WORKERS, len(selected_ids))) as executor:
            futures = {executor.submit(fetch_updates, issue_id): issue_id for issue_id in selected_ids}
            for future in as_completed(futures):
                issue_id = futures[future]
                try:
                    fetched[issue_id] = future.result()
                except ConnectorError as error:
                    fetched[issue_id] = ([], False, error.code)

    records: list[IngestedRecord] = []
    complete_issue_ids: list[str] = []
    incomplete_issues = unsampled_issues
    error_code: str | None = None
    events_seen = 0
    for issue_id in selected_ids:
        updates, complete, item_error = fetched.get(issue_id, ([], False, "provider_invalid_response"))
        issue_records: list[IngestedRecord] = []
        for update in updates:
            fields = update.get("fields")
            state_update = fields.get("System.State") if isinstance(fields, dict) else None
            due_date_update = fields.get("Microsoft.VSTS.Scheduling.TargetDate") if isinstance(fields, dict) else None
            if not isinstance(state_update, dict) and not isinstance(due_date_update, dict):
                continue
            changed_date = fields.get("System.ChangedDate") if isinstance(fields, dict) else None
            # revisedDate ends a revision's validity; the latest revision uses year 9999.
            changed_at = (
                _date_with_timezone(changed_date.get("newValue"))
                if isinstance(changed_date, dict)
                else _date(update.get("revisedDate"))
            )
            to_status = state_update.get("newValue") if isinstance(state_update, dict) else None
            if changed_at is None or (isinstance(state_update, dict) and (not isinstance(to_status, str) or not to_status.strip())):
                complete = False
                item_error = item_error or "provider_invalid_response"
                continue
            revision = update.get("rev") or update.get("id") or changed_at.isoformat()
            created_date = fields.get("System.CreatedDate") if isinstance(fields, dict) else None
            initial_state = (
                revision == 1
                and isinstance(state_update, dict)
                and not state_update.get("oldValue")
                and isinstance(created_date, dict)
                and _date_with_timezone(created_date.get("newValue")) == changed_at
            )
            if isinstance(state_update, dict):
                from_status = state_update.get("oldValue")
                if not isinstance(from_status, str):
                    from_status = ""
                record = _record(
                    "work_item_transition",
                    f"{issue_id}:{_text(revision, 120)}",
                    f"Work item {issue_id} state change",
                    {
                        "source": "azure_devops",
                        "work_item_id": issue_id,
                        "from_status": _text(from_status, 255).strip(),
                        "to_status": _text(to_status, 255).strip(),
                        "changed_at": changed_at.isoformat(),
                        **({"initial_state": True} if initial_state else {}),
                    },
                    f"{base}/{quote(project, safe='')}/_workitems/edit/{quote(issue_id, safe='')}",
                    changed_at.isoformat(),
                    changed_at.isoformat(),
                )
                if record:
                    issue_records.append(record)
            if isinstance(due_date_update, dict):
                old_due_date = due_date_update.get("oldValue")
                new_due_date = due_date_update.get("newValue")
                if any(value is not None and not isinstance(value, str) for value in (old_due_date, new_due_date)):
                    complete = False
                    item_error = item_error or "provider_invalid_response"
                    continue
                due_date_record = _record(
                    "work_item_due_date_transition",
                    f"{issue_id}:{_text(revision, 120)}:target-date",
                    f"Work item {issue_id} due date change",
                    {
                        "source": "azure_devops",
                        "work_item_id": issue_id,
                        "from_due_date": _provider_date_text(old_due_date),
                        "to_due_date": _provider_date_text(new_due_date),
                        "changed_at": changed_at.isoformat(),
                    },
                    f"{base}/{quote(project, safe='')}/_workitems/edit/{quote(issue_id, safe='')}",
                    changed_at.isoformat(),
                    changed_at.isoformat(),
                )
                if due_date_record:
                    issue_records.append(due_date_record)
        if complete:
            complete_issue_ids.append(issue_id)
            records.extend(issue_records)
            events_seen += len(issue_records)
        else:
            incomplete_issues += 1
            error_code = error_code or item_error or "provider_invalid_response"

    if len(complete_issue_ids) == len(selected_ids) and unsampled_issues == 0:
        status = "completed"
    elif complete_issue_ids or unsampled_issues:
        status = "partial"
    else:
        status = "unavailable" if error_code and error_code != "provider_page_limit" else "partial"
    observed_at = datetime.now(timezone.utc)
    marker_payload: dict[str, Any] = {
        "source": "azure_devops",
        "status": status,
        "events_seen": events_seen,
        "issues_seen": len(selected_ids) or candidate_count,
        "candidate_issues_seen": candidate_count,
        "complete_work_item_ids": complete_issue_ids,
        "sampled_issue_limit": MAX_ADO_HISTORY_ISSUES_PER_RESOURCE,
        "incomplete_issues": incomplete_issues,
        "due_date_history_complete": status == "completed",
    }
    if error_code:
        marker_payload["error_code"] = error_code
    if status == "partial":
        marker_payload["truncated"] = True
    marker = _record(
        "work_item_history_sync",
        project,
        "Azure DevOps work-item transition history sync",
        marker_payload,
        f"{base}/{quote(project, safe='')}/_apis/wit/workItems",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    if marker:
        records.append(marker)
    return records


def _github_actions_workflow_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> list[IngestedRecord]:
    records: list[IngestedRecord] = []
    workflow_ids: list[str] = []
    seen_workflow_ids: set[str] = set()
    total_count: int | None = None
    invalid_inventory = False
    inventory_complete = False
    page_size = min(GITHUB_WORKFLOWS_PER_PAGE, MAX_GITHUB_WORKFLOWS_PER_REPOSITORY)
    max_pages = (MAX_GITHUB_WORKFLOWS_PER_REPOSITORY + page_size - 1) // page_size
    observed_at = datetime.now(timezone.utc)

    for page in range(1, max_pages + 1):
        response, http_response = _json_with_response(
            client,
            "GET",
            f"https://api.github.com/repos/{repo}/actions/workflows",
            headers=headers,
            params={"per_page": page_size, "page": page},
        )
        workflows = response.get("workflows") if isinstance(response, dict) else None
        raw_total = response.get("total_count") if isinstance(response, dict) else None
        if (
            not isinstance(workflows, list)
            or type(raw_total) is not int
            or raw_total < 0
            or len(workflows) > page_size
        ):
            raise ConnectorError("provider_invalid_response", "GitHub returned an invalid Actions workflow inventory for the selected repository.")
        if total_count is None:
            total_count = raw_total
        elif raw_total != total_count:
            invalid_inventory = True

        for workflow in workflows:
            if len(workflow_ids) >= MAX_GITHUB_WORKFLOWS_PER_REPOSITORY:
                invalid_inventory = True
                break
            if not isinstance(workflow, dict):
                invalid_inventory = True
                continue
            raw_workflow_id = workflow.get("id")
            name = workflow.get("name")
            path = workflow.get("path")
            state = workflow.get("state")
            updated_at = _date_with_timezone(workflow.get("updated_at"))
            if (
                isinstance(raw_workflow_id, bool)
                or not str(raw_workflow_id or "").isdigit()
                or not isinstance(name, str)
                or not name.strip()
                or not isinstance(path, str)
                or not path.strip()
                or not isinstance(state, str)
                or not state.strip()
                or updated_at is None
            ):
                invalid_inventory = True
                continue
            workflow_id = f"{repo}:{raw_workflow_id}"
            if workflow_id in seen_workflow_ids:
                invalid_inventory = True
                continue
            seen_workflow_ids.add(workflow_id)
            workflow_ids.append(workflow_id)
            record = _record(
                "pipeline_definition",
                workflow_id,
                name,
                {
                    "source": "github_actions",
                    "workflow_id": str(raw_workflow_id),
                    "workflow_path": _text(path, 255),
                    "workflow_state": _text(state, 80),
                    "version_updated_at": updated_at.isoformat(),
                },
                workflow.get("html_url"),
                workflow.get("created_at"),
                updated_at.isoformat(),
            )
            if record is None:
                invalid_inventory = True
                continue
            records.append(record)

        has_next_page = bool(re.search(
            r'<[^>]+>\s*;\s*rel="next"',
            http_response.headers.get("link", ""),
            re.IGNORECASE,
        ))
        if not has_next_page:
            inventory_complete = not invalid_inventory and total_count == len(workflow_ids)
            break
        if len(workflow_ids) >= MAX_GITHUB_WORKFLOWS_PER_REPOSITORY or page >= max_pages:
            break

    marker = _record(
        "github_actions_workflow_sync",
        repo,
        "GitHub Actions workflow inventory sync",
        {
            "source": "github_actions",
            "status": "completed",
            "workflow_ids": workflow_ids,
            "workflow_inventory_complete": inventory_complete,
            "workflows_seen": len(workflow_ids),
            "provider_total_count": total_count,
        },
        f"https://github.com/{repo}/actions",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    if marker is not None:
        records.append(marker)
    return records


def _github_optional_json(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, Any],
) -> tuple[dict[str, Any] | list[Any] | None, httpx.Response | None, str | None]:
    """Read optional GitHub data without turning disabled features into a failed core sync."""
    try:
        response = client.get(url, headers=headers, params=params)
    except httpx.TimeoutException:
        return None, None, "provider_timeout"
    except httpx.HTTPError:
        return None, None, "provider_unreachable"
    if response.is_redirect:
        return None, response, "provider_redirect"
    if response.status_code in {401, 403, 404}:
        return None, response, "permission_or_feature_unavailable"
    if response.status_code == 429:
        return None, response, "provider_rate_limited"
    if response.status_code != 200:
        return None, response, "provider_request_failed"
    try:
        body = response.json()
    except ValueError:
        return None, response, "provider_invalid_response"
    if not isinstance(body, (dict, list)):
        return None, response, "provider_invalid_response"
    return body, response, None


def _github_actions_artifact_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
    runs: list[Any],
    run_window_complete: bool,
) -> tuple[list[IngestedRecord], IngestedRecord | None]:
    """Read bounded Actions artifact metadata for the latest completed workflow runs."""
    completed_runs: list[dict[str, Any]] = []
    seen_run_ids: set[str] = set()
    for item in runs:
        if not isinstance(item, dict) or str(item.get("status") or "").casefold() != "completed":
            continue
        raw_run_id = item.get("id")
        if isinstance(raw_run_id, bool) or not str(raw_run_id or "").isdigit() or int(raw_run_id) < 1:
            continue
        run_id = str(int(raw_run_id))
        if run_id in seen_run_ids:
            continue
        seen_run_ids.add(run_id)
        completed_runs.append(item)
        if len(completed_runs) >= MAX_PIPELINE_ARTIFACT_RUNS_PER_RESOURCE:
            break

    records: list[IngestedRecord] = []
    run_ids: list[str] = []
    artifact_ids: list[str] = []
    seen_artifact_ids: set[str] = set()
    inventory_error: str | None = None
    provider_request_failed = False
    if not run_window_complete:
        inventory_error = "run_inventory_window_incomplete"
    else:
        for run in completed_runs:
            run_id = str(int(run["id"]))
            run_ids.append(run_id)
            body, response, error_code = _github_optional_json(
                client,
                f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/artifacts",
                headers=headers,
                params={"per_page": MAX_PIPELINE_ARTIFACTS_PER_RUN, "page": 1},
            )
            if error_code is not None or response is None:
                inventory_error = error_code or "provider_request_failed"
                provider_request_failed = True
                break
            artifacts = body.get("artifacts") if isinstance(body, dict) else None
            total_count = body.get("total_count") if isinstance(body, dict) else None
            has_next_page = bool(re.search(
                r'<[^>]+>\s*;\s*rel="next"',
                response.headers.get("link", ""),
                re.IGNORECASE,
            ))
            if (
                not isinstance(artifacts, list)
                or type(total_count) is not int
                or total_count < 0
                or len(artifacts) > MAX_PIPELINE_ARTIFACTS_PER_RUN
                or len(artifacts) != total_count
                or has_next_page
            ):
                inventory_error = "provider_invalid_artifact_inventory"
                break
            for artifact in artifacts:
                if len(artifact_ids) >= MAX_PIPELINE_ARTIFACTS_PER_RESOURCE:
                    inventory_error = "artifact_inventory_exceeds_safety_limit"
                    break
                record = _pipeline_artifact_record(
                    "github_actions",
                    repo,
                    run_id,
                    run.get("name") or run.get("display_title"),
                    run.get("created_at"),
                    run.get("updated_at"),
                    run.get("head_branch"),
                    run.get("head_sha"),
                    artifact,
                )
                if record is None or record.external_id in seen_artifact_ids:
                    inventory_error = "provider_invalid_artifact_inventory"
                    break
                seen_artifact_ids.add(record.external_id)
                artifact_ids.append(record.external_id)
                records.append(record)
            if inventory_error:
                break

    inventory_complete = run_window_complete and inventory_error is None and len(run_ids) == len(completed_runs)
    status = "completed" if inventory_complete else (
        "unavailable" if provider_request_failed and len(run_ids) == 1 and not artifact_ids else "incomplete"
    )
    payload: dict[str, Any] = {
        "source": "github_actions",
        "status": status,
        "artifact_inventory_complete": inventory_complete,
        "artifact_ids": artifact_ids,
        "build_run_ids": run_ids,
        "builds_checked": len(run_ids),
        "artifacts_seen": len(artifact_ids),
        "run_window_complete": run_window_complete,
        "run_window_limit": MAX_PIPELINE_ARTIFACT_RUNS_PER_RESOURCE,
    }
    if inventory_error:
        payload["availability_reason"] = inventory_error
    observed_at = datetime.now(timezone.utc).isoformat()
    marker = _record(
        "github_actions_artifact_sync",
        repo,
        "GitHub Actions artifact metadata inventory",
        payload,
        None,
        observed_at,
        observed_at,
    )
    return records, marker


def _github_deployment_environment_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord | None]:
    """Persist a bounded, minimal inventory of configured GitHub environment names."""
    records: list[IngestedRecord] = []
    environment_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    pages_fetched = 0
    has_more = False
    inventory_complete = False
    expected_total: int | None = None
    availability_reason: str | None = None
    page_size = min(
        GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_PAGE,
        MAX_GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_REPOSITORY,
    )
    max_pages = max(
        1,
        (MAX_GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_REPOSITORY + page_size - 1) // page_size,
    )

    for page in range(1, max_pages + 1):
        body, response, error_code = _github_optional_json(
            client,
            f"https://api.github.com/repos/{repo}/environments",
            headers=headers,
            params={"per_page": page_size, "page": page},
        )
        if error_code is not None or response is None:
            availability_reason = error_code or "provider_request_failed"
            break
        pages_fetched += 1
        page_environments = body.get("environments") if isinstance(body, dict) else None
        total_count = body.get("total_count") if isinstance(body, dict) else None
        if (
            not isinstance(page_environments, list)
            or len(page_environments) > page_size
            or type(total_count) is not int
            or total_count < 0
            or (expected_total is not None and total_count != expected_total)
        ):
            invalid_inventory = True
            availability_reason = "provider_invalid_response"
            break
        if expected_total is None:
            expected_total = total_count

        for item in page_environments:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            environment_id = item.get("id")
            environment_id_text = str(environment_id) if isinstance(environment_id, (str, int)) and not isinstance(environment_id, bool) else ""
            environment_name = item.get("name")
            if (
                not environment_id_text.isdigit()
                or len(environment_id_text) > 20
                or int(environment_id_text or "0") < 1
                or not isinstance(environment_name, str)
                or not environment_name.strip()
                or len(environment_name.strip()) > 255
                or any(ord(character) < 32 for character in environment_name)
            ):
                invalid_inventory = True
                continue

            external_id = f"{repo}#{environment_id_text}"
            if len(external_id) > 255 or external_id in seen_ids:
                invalid_inventory = True
                continue

            environment_name = environment_name.strip()
            payload: dict[str, Any] = {
                "source": "github",
                "repository": repo,
                "environment_name": environment_name,
            }

            record = _record(
                "github_deployment_environment",
                external_id,
                environment_name,
                payload,
                created=item.get("created_at"),
                updated=item.get("updated_at"),
            )
            if record is None:
                invalid_inventory = True
                continue
            seen_ids.add(external_id)
            environment_ids.append(external_id)
            records.append(record)

        has_more = bool(re.search(
            r'<[^>]+>\s*;\s*rel="next"',
            response.headers.get("link", ""),
            re.IGNORECASE,
        ))
        if has_more:
            if len(environment_ids) >= MAX_GITHUB_DEPLOYMENT_ENVIRONMENTS_PER_REPOSITORY or page >= max_pages:
                break
            continue
        inventory_complete = (
            not invalid_inventory
            and expected_total is not None
            and len(environment_ids) == expected_total
        )
        break

    if invalid_inventory and availability_reason is None:
        availability_reason = "provider_invalid_response"
    status = "completed" if inventory_complete else ("unavailable" if pages_fetched == 0 else "incomplete")
    observed_at = datetime.now(timezone.utc)
    marker = _record(
        "github_deployment_environment_sync",
        repo,
        "GitHub deployment environment inventory sync",
        {
            "source": "github",
            "status": status,
            "environment_ids": environment_ids,
            "environment_inventory_complete": inventory_complete,
            "environments_seen": len(environment_ids),
            "provider_total_count": expected_total,
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
        },
        None,
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    return records, marker


def _github_deployment_history_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord | None]:
    """Capture a bounded GitHub deployment window and its explicit latest statuses."""
    records: list[IngestedRecord] = []
    deployment_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    inventory_complete = False
    outcomes_complete = True
    production_commit_times_complete = True
    production_commit_time_availability_reason: str | None = None
    commit_timestamp_by_revision: dict[str, datetime | None] = {}
    rollback_operation_metadata_complete = True
    unavailable = False
    has_more = False
    pages_fetched = 0
    page_size = min(GITHUB_DEPLOYMENTS_PER_PAGE, MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY)
    max_pages = max(1, (MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY + page_size - 1) // page_size)
    availability_reason: str | None = None
    outcome_availability_reason: str | None = None

    for page in range(1, max_pages + 1):
        remaining = MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY - len(deployment_ids)
        if remaining <= 0:
            has_more = True
            inventory_complete = True
            break
        requested_page_size = min(page_size, remaining)
        body, response, error_code = _github_optional_json(
            client,
            f"https://api.github.com/repos/{repo}/deployments",
            headers=headers,
            params={"per_page": requested_page_size, "page": page},
        )
        if error_code is not None or response is None:
            unavailable = True
            availability_reason = error_code or "provider_request_failed"
            break
        pages_fetched += 1
        if not isinstance(body, list) or len(body) > requested_page_size:
            invalid_inventory = True
            availability_reason = "provider_invalid_response"
            break

        for item in body:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("id")
            raw_id_text = str(raw_id) if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
            if not raw_id_text.isdigit() or len(raw_id_text) > 20 or int(raw_id_text or "0") < 1:
                invalid_inventory = True
                continue
            deployment_id = str(int(raw_id_text))
            external_id = f"{repo}#{deployment_id}"
            if len(external_id) > 255 or external_id in seen_ids:
                invalid_inventory = True
                continue
            created_at = _date_with_timezone(item.get("created_at"))
            if created_at is None:
                invalid_inventory = True
                continue

            raw_environment = item.get("environment")
            environment_name = raw_environment.strip() if isinstance(raw_environment, str) else ""
            raw_ref = item.get("ref")
            ref = raw_ref.strip() if isinstance(raw_ref, str) else ""
            raw_revision = item.get("sha")
            revision = raw_revision.strip() if isinstance(raw_revision, str) else ""
            raw_task = item.get("task")
            operation_name = raw_task.strip() if isinstance(raw_task, str) else ""
            if (
                not operation_name
                or len(operation_name) > 255
                or any(ord(character) < 32 for character in operation_name)
            ):
                rollback_operation_metadata_complete = False
                operation_name = ""
            if (
                len(environment_name) > 255
                or len(ref) > 255
                or len(revision) > 128
                or any(ord(character) < 32 for character in environment_name + ref + revision)
            ):
                invalid_inventory = True
                continue

            statuses, status_response, status_error = _github_optional_json(
                client,
                f"https://api.github.com/repos/{repo}/deployments/{deployment_id}/statuses",
                headers=headers,
                params={"per_page": 100, "page": 1},
            )
            status = "not_reported"
            provider_status: str | None = None
            status_at = created_at
            started_at: datetime | None = None
            outcome_observed = False
            if status_error is not None or status_response is None:
                outcomes_complete = False
                outcome_availability_reason = status_error or "provider_request_failed"
            elif not isinstance(statuses, list) or len(statuses) > 100:
                outcomes_complete = False
                outcome_availability_reason = "provider_invalid_response"
            else:
                status_inventory_valid = True
                status_has_more = bool(re.search(
                    r'<[^>]+>\s*;\s*rel="next"',
                    status_response.headers.get("link", ""),
                    re.IGNORECASE,
                ))
                valid_statuses: list[tuple[datetime, str]] = []
                for status_item in statuses:
                    if not isinstance(status_item, dict):
                        outcomes_complete = False
                        status_inventory_valid = False
                        continue
                    raw_state = status_item.get("state")
                    state = raw_state.strip().casefold() if isinstance(raw_state, str) else ""
                    status_created_at = _date_with_timezone(status_item.get("created_at"))
                    if state not in {"error", "failure", "inactive", "in_progress", "queued", "pending", "success"} or status_created_at is None:
                        outcomes_complete = False
                        status_inventory_valid = False
                        continue
                    valid_statuses.append((status_created_at, state))
                if status_has_more:
                    outcomes_complete = False
                    status_inventory_valid = False
                    outcome_availability_reason = "status_history_exceeds_safety_limit"
                started_at = min(
                    (timestamp for timestamp, state in valid_statuses if state == "in_progress"),
                    default=None,
                )
                if valid_statuses and status_inventory_valid:
                    status_at, provider_status = max(valid_statuses, key=lambda entry: entry[0])
                    status = {
                        "error": "failed",
                        "failure": "failed",
                        "in_progress": "running",
                        "queued": "running",
                        "pending": "running",
                    }.get(provider_status, provider_status)
                    outcome_observed = True
                elif not statuses:
                    # A successful empty statuses response means no outcome has been reported.
                    status = "not_reported"

            production_environment = item.get("production_environment") is True
            transient_environment = item.get("transient_environment") is True
            revision_committed_at: datetime | None = None
            if production_environment and not transient_environment and status == "success":
                if re.fullmatch(r"[0-9a-fA-F]{40,64}", revision) is None:
                    production_commit_times_complete = False
                    production_commit_time_availability_reason = "commit_sha_missing_or_invalid"
                else:
                    if revision not in commit_timestamp_by_revision:
                        commit_body, _, commit_error = _github_optional_json(
                            client,
                            f"https://api.github.com/repos/{repo}/commits/{revision}",
                            headers=headers,
                            params={},
                        )
                        commit_document = commit_body.get("commit") if isinstance(commit_body, dict) else None
                        committer = commit_document.get("committer") if isinstance(commit_document, dict) else None
                        committed_at = _date_with_timezone(committer.get("date")) if isinstance(committer, dict) else None
                        commit_timestamp_by_revision[revision] = committed_at
                        if committed_at is None:
                            production_commit_times_complete = False
                            production_commit_time_availability_reason = "commit_metadata_unavailable" if commit_error else "commit_timestamp_missing_or_invalid"
                    revision_committed_at = commit_timestamp_by_revision[revision]

            title_target = environment_name or "GitHub deployment"
            title_ref = ref or deployment_id
            record = _record(
                "github_deployment_attempt",
                external_id,
                f"{title_target} · {title_ref}",
                {
                    "source": "github",
                    "repository": repo,
                    "deployment_id": deployment_id,
                    "status": status,
                    "provider_status": provider_status,
                    "outcome_observed": outcome_observed,
                    "environment_name": environment_name or None,
                    "ref": ref or None,
                    "revision": revision or None,
                    "revision_committed_at": revision_committed_at.isoformat() if revision_committed_at else None,
                    "operation_kind": "task" if operation_name else None,
                    "operation_name": operation_name or None,
                    "started_at": started_at.isoformat() if started_at else None,
                    "finished_at": status_at.isoformat() if outcome_observed and status in {"success", "failed"} else None,
                    "production_environment": production_environment,
                    "transient_environment": transient_environment,
                    "deployed_at": status_at.isoformat(),
                },
                created=created_at.isoformat(),
                updated=status_at.isoformat(),
            )
            if record is None:
                invalid_inventory = True
                continue
            seen_ids.add(external_id)
            deployment_ids.append(external_id)
            records.append(record)

        has_more = bool(re.search(
            r'<[^>]+>\s*;\s*rel="next"',
            response.headers.get("link", ""),
            re.IGNORECASE,
        ))
        if has_more:
            if len(deployment_ids) >= MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY or page >= max_pages:
                inventory_complete = len(deployment_ids) == MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY and not invalid_inventory
                break
            continue
        inventory_complete = not invalid_inventory
        break

    if invalid_inventory and availability_reason is None:
        availability_reason = "provider_invalid_response"
    if unavailable:
        status_value = "unavailable" if pages_fetched == 0 else "incomplete"
    else:
        status_value = "completed" if inventory_complete else "incomplete"
    observed_at = datetime.now(timezone.utc)
    marker = _record(
        "github_deployment_sync",
        repo,
        "GitHub deployment history sync",
        {
            "source": "github",
            "status": status_value,
            "deployment_ids": deployment_ids,
            "deployment_inventory_complete": inventory_complete and not unavailable,
            "outcomes_complete": outcomes_complete and inventory_complete and not unavailable,
            "production_commit_timestamp_version": 1,
            "production_commit_times_complete": production_commit_times_complete and inventory_complete and not unavailable,
            "rollback_operation_metadata_version": 1,
            "rollback_operation_metadata_complete": rollback_operation_metadata_complete and inventory_complete and not unavailable,
            "deployments_seen": len(deployment_ids),
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
            **({"outcome_availability_reason": outcome_availability_reason} if outcome_availability_reason else {}),
            **({"production_commit_time_availability_reason": production_commit_time_availability_reason} if production_commit_time_availability_reason else {}),
        },
        None,
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    return records, marker


def _github_dependabot_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> list[IngestedRecord]:
    """Persist a bounded Dependabot inventory with package/advisory fields only."""
    observed_at = datetime.now(timezone.utc)
    alert_ids: list[str] = []
    alert_records: list[IngestedRecord] = []
    complete = False
    status = "unavailable"
    availability_reason: str | None = None
    invalid_data = False
    page_size = min(GITHUB_DEPENDABOT_PER_PAGE, MAX_GITHUB_DEPENDABOT_ALERTS_PER_REPOSITORY)
    max_pages = (MAX_GITHUB_DEPENDABOT_ALERTS_PER_REPOSITORY + page_size - 1) // page_size
    cursor: str | None = None
    seen_cursors: set[str] = set()

    for page in range(1, max_pages + 1):
        body, response, error_code = _github_optional_json(
            client,
            f"https://api.github.com/repos/{repo}/dependabot/alerts",
            headers=headers,
            params={"state": "open,fixed,dismissed,auto_dismissed", "per_page": page_size, **({"after": cursor} if cursor else {})},
        )
        if error_code:
            availability_reason = error_code
            status = "partial" if alert_records else "unavailable"
            break
        if not isinstance(body, list) or response is None or len(body) > page_size:
            availability_reason = "provider_invalid_response"
            status = "partial"
            break

        for item in body:
            if not isinstance(item, dict):
                invalid_data = True
                continue
            number = item.get("number")
            state = item.get("state")
            vulnerability = item.get("security_vulnerability")
            vulnerability = vulnerability if isinstance(vulnerability, dict) else {}
            package = vulnerability.get("package")
            package = package if isinstance(package, dict) else {}
            advisory = item.get("security_advisory")
            advisory = advisory if isinstance(advisory, dict) else {}
            if (
                isinstance(number, bool)
                or not isinstance(number, int)
                or number < 1
                or state not in {"open", "fixed", "dismissed", "auto_dismissed"}
            ):
                invalid_data = True
                continue

            raw_name = package.get("name")
            package_name = re.sub(r"[\x00-\x1f\x7f]", "", raw_name).strip()[:180] if isinstance(raw_name, str) else ""
            raw_ecosystem = package.get("ecosystem")
            ecosystem = re.sub(r"[^a-zA-Z0-9.+_-]", "", raw_ecosystem).casefold()[:48] if isinstance(raw_ecosystem, str) else ""
            if not package_name or not ecosystem:
                invalid_data = True
                continue

            alert_id = f"dependabot:{number}"
            if alert_id in alert_ids:
                invalid_data = True
                continue
            raw_severity = vulnerability.get("severity") or advisory.get("severity")
            severity = _text(raw_severity, 32).strip().casefold()
            if severity == "moderate":
                severity = "medium"
            if severity not in {"critical", "high", "medium", "low"}:
                severity = None
            vulnerable_range = vulnerability.get("vulnerable_version_range")
            vulnerable_range = (
                re.sub(r"[\x00-\x1f\x7f]", "", vulnerable_range).strip()[:255]
                if isinstance(vulnerable_range, str) else None
            ) or None
            patched = vulnerability.get("first_patched_version")
            patched = patched.get("identifier") if isinstance(patched, dict) else None
            patched = re.sub(r"[\x00-\x1f\x7f]", "", patched).strip()[:100] if isinstance(patched, str) else None
            ghsa_id = _text(advisory.get("ghsa_id"), 80).strip() or None
            cve_id = _text(advisory.get("cve_id"), 80).strip() or None
            created_at = _date(item.get("created_at"))
            updated_at = _date(item.get("updated_at")) or created_at
            fixed_at = _date(item.get("fixed_at"))
            dismissed_at = _date(item.get("dismissed_at"))
            record = _record(
                "security_finding",
                alert_id,
                f"Dependabot advisory · {package_name}",
                {
                    "source": "github_dependabot",
                    "state": state,
                    "severity": severity,
                    "package_ecosystem": ecosystem,
                    "package_name": package_name,
                    "ghsa_id": ghsa_id,
                    "cve_id": cve_id,
                    "vulnerable_version_range": vulnerable_range,
                    "first_patched_version": patched,
                    "fixed_at": fixed_at.isoformat() if fixed_at else None,
                    "dismissed_at": dismissed_at.isoformat() if dismissed_at else None,
                },
                item.get("html_url"),
                created_at.isoformat() if created_at else None,
                updated_at.isoformat() if updated_at else None,
            )
            if record is None:
                invalid_data = True
                continue
            alert_ids.append(alert_id)
            alert_records.append(record)

        next_url = response.links.get("next", {}).get("url")
        has_next_page = bool(next_url)
        if not has_next_page:
            complete = not invalid_data
            status = "completed" if complete else "partial"
            if not complete:
                availability_reason = "provider_invalid_response"
            break
        if page >= max_pages or len(alert_ids) >= MAX_GITHUB_DEPENDABOT_ALERTS_PER_REPOSITORY:
            status = "partial"
            availability_reason = "provider_inventory_cap"
            break
        try:
            parsed_next = urlparse(next_url)
            next_cursors = parse_qs(parsed_next.query).get("after", [])
            next_cursor = next_cursors[0] if len(next_cursors) == 1 else ""
            valid_next = (
                parsed_next.scheme == "https" and parsed_next.netloc == "api.github.com"
                and parsed_next.path == f"/repos/{repo}/dependabot/alerts"
                and not parsed_next.fragment and 0 < len(next_cursor) <= 1024
                and next_cursor not in seen_cursors
            )
        except (TypeError, ValueError):
            valid_next = False
        if not valid_next:
            status = "partial"
            availability_reason = "provider_invalid_response"
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    marker = _record(
        "github_dependabot_alert_sync",
        repo,
        "GitHub Dependabot alert inventory sync",
        {
            "source": "github_dependabot",
            "status": status,
            "alert_ids": alert_ids,
            "alert_inventory_complete": complete,
            "alerts_seen": len(alert_ids),
            "availability_reason": availability_reason,
        },
        f"https://github.com/{repo}/security/dependabot",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    return [*alert_records, *([marker] if marker is not None else [])]


def _github_code_scanning_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> list[IngestedRecord]:
    """Persist bounded alert lifecycles and analysis summaries without source snippets or actors."""
    records: list[IngestedRecord] = []
    observed_at = datetime.now(timezone.utc)
    alert_ids: list[str] = []
    alert_records: list[IngestedRecord] = []
    alert_complete = False
    alert_status = "unavailable"
    alert_reason: str | None = None
    invalid_alert_data = False
    alert_page_size = min(GITHUB_CODE_SCANNING_PER_PAGE, MAX_GITHUB_CODE_SCANNING_ALERTS_PER_REPOSITORY)
    max_alert_pages = (MAX_GITHUB_CODE_SCANNING_ALERTS_PER_REPOSITORY + alert_page_size - 1) // alert_page_size

    for page in range(1, max_alert_pages + 1):
        body, response, error_code = _github_optional_json(
            client,
            f"https://api.github.com/repos/{repo}/code-scanning/alerts",
            headers=headers,
            params={"state": "all", "per_page": alert_page_size, "page": page},
        )
        if error_code:
            alert_reason = error_code
            alert_status = "partial" if alert_records else "unavailable"
            break
        if not isinstance(body, list) or response is None or len(body) > alert_page_size:
            invalid_alert_data = True
            alert_status = "partial"
            break

        for item in body:
            if not isinstance(item, dict):
                invalid_alert_data = True
                continue
            number = item.get("number")
            state = item.get("state")
            rule = item.get("rule") if isinstance(item.get("rule"), dict) else {}
            tool = item.get("tool") if isinstance(item.get("tool"), dict) else {}
            instance = item.get("most_recent_instance") if isinstance(item.get("most_recent_instance"), dict) else {}
            location = instance.get("location") if isinstance(instance.get("location"), dict) else {}
            description = rule.get("description")
            if (
                isinstance(number, bool)
                or not isinstance(number, int)
                or number < 1
                or state not in {"open", "fixed", "dismissed"}
                or not isinstance(description, str)
                or not description.strip()
            ):
                invalid_alert_data = True
                continue
            alert_id = str(number)
            if alert_id in alert_ids:
                invalid_alert_data = True
                continue
            severity = rule.get("security_severity_level") or rule.get("severity")
            created_at = _date(item.get("created_at"))
            updated_at = _date(item.get("updated_at")) or created_at
            fixed_at = _date(item.get("fixed_at"))
            dismissed_at = _date(item.get("dismissed_at"))
            alert = _record(
                "security_finding",
                alert_id,
                description,
                {
                    "source": "github_code_scanning",
                    "state": state,
                    "severity": _text(severity, 32) or None,
                    "rule_id": _text(rule.get("id"), 180) or None,
                    "tool_name": _text(tool.get("name"), 120) or None,
                    "file_path": _text(location.get("path"), 255) or None,
                    "ref": _text(instance.get("ref"), 255) or None,
                    "fixed_at": fixed_at.isoformat() if fixed_at else None,
                    "dismissed_at": dismissed_at.isoformat() if dismissed_at else None,
                },
                item.get("html_url"),
                created_at.isoformat() if created_at else None,
                updated_at.isoformat() if updated_at else None,
            )
            if alert is None:
                invalid_alert_data = True
                continue
            alert_ids.append(alert_id)
            alert_records.append(alert)

        has_next_page = bool(re.search(r'<[^>]+>\s*;\s*rel="next"', response.headers.get("link", ""), re.IGNORECASE))
        if not has_next_page:
            alert_complete = not invalid_alert_data
            alert_status = "completed" if alert_complete else "partial"
            break
        if page >= max_alert_pages or len(alert_ids) >= MAX_GITHUB_CODE_SCANNING_ALERTS_PER_REPOSITORY:
            alert_status = "partial"
            alert_reason = "provider_inventory_cap"
            break

    records.extend(alert_records)
    alert_marker = _record(
        "github_code_scanning_alert_sync",
        repo,
        "GitHub Code Scanning alert inventory sync",
        {
            "source": "github_code_scanning",
            "status": alert_status,
            "alert_ids": alert_ids,
            "alert_inventory_complete": alert_complete,
            "alerts_seen": len(alert_ids),
            "availability_reason": alert_reason,
        },
        f"https://github.com/{repo}/security/code-scanning",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    if alert_marker is not None:
        records.append(alert_marker)

    analysis_ids: list[str] = []
    analysis_records: list[IngestedRecord] = []
    analysis_complete = False
    analysis_history_complete = False
    analysis_status = "unavailable"
    analysis_reason: str | None = None
    body, response, error_code = _github_optional_json(
        client,
        f"https://api.github.com/repos/{repo}/code-scanning/analyses",
        headers=headers,
        params={"per_page": MAX_GITHUB_CODE_SCANNING_ANALYSES_PER_REPOSITORY, "page": 1},
    )
    if error_code:
        analysis_reason = error_code
    elif not isinstance(body, list) or response is None or len(body) > MAX_GITHUB_CODE_SCANNING_ANALYSES_PER_REPOSITORY:
        analysis_status = "partial"
        analysis_reason = "provider_invalid_response"
    else:
        invalid_analysis_data = False
        for item in body:
            if not isinstance(item, dict):
                invalid_analysis_data = True
                continue
            analysis_id = item.get("id")
            tool = item.get("tool") if isinstance(item.get("tool"), dict) else {}
            if isinstance(analysis_id, bool) or not isinstance(analysis_id, int) or analysis_id < 1:
                invalid_analysis_data = True
                continue
            record_id = str(analysis_id)
            if record_id in analysis_ids:
                invalid_analysis_data = True
                continue
            analysis_created_at = _date(item.get("created_at"))
            error_text = item.get("error")
            analysis = _record(
                "security_scan",
                record_id,
                f"{_text(tool.get('name'), 120) or 'GitHub Code Scanning'} analysis",
                {
                    "source": "github_code_scanning",
                    "status": "failed" if isinstance(error_text, str) and bool(error_text.strip()) else "completed",
                    "tool_name": _text(tool.get("name"), 120) or None,
                    "results_count": item.get("results_count") if type(item.get("results_count")) is int and item["results_count"] >= 0 else None,
                    "rules_count": item.get("rules_count") if type(item.get("rules_count")) is int and item["rules_count"] >= 0 else None,
                    "ref": _text(item.get("ref"), 255) or None,
                    "commit_sha": _text(item.get("commit_sha"), 64) or None,
                },
                item.get("url"),
                analysis_created_at.isoformat() if analysis_created_at else None,
                analysis_created_at.isoformat() if analysis_created_at else None,
            )
            if analysis is None:
                invalid_analysis_data = True
                continue
            analysis_ids.append(record_id)
            analysis_records.append(analysis)
        has_next_page = bool(re.search(r'<[^>]+>\s*;\s*rel="next"', response.headers.get("link", ""), re.IGNORECASE))
        analysis_complete = not invalid_analysis_data and (not has_next_page or len(analysis_ids) == MAX_GITHUB_CODE_SCANNING_ANALYSES_PER_REPOSITORY)
        analysis_history_complete = analysis_complete and not has_next_page
        analysis_status = "completed" if analysis_complete else "partial"
        if not analysis_complete:
            analysis_reason = "provider_invalid_response"

    records.extend(analysis_records)
    analysis_marker = _record(
        "github_code_scanning_analysis_sync",
        repo,
        "GitHub Code Scanning recent analysis inventory sync",
        {
            "source": "github_code_scanning",
            "status": analysis_status,
            "analysis_ids": analysis_ids,
            "analysis_window_complete": analysis_complete,
            "analysis_history_complete": analysis_history_complete,
            "analyses_seen": len(analysis_ids),
            "availability_reason": analysis_reason,
        },
        f"https://github.com/{repo}/security/code-scanning",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    if analysis_marker is not None:
        records.append(analysis_marker)
    return records


def _github_secret_scanning_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> list[IngestedRecord]:
    """Persist a bounded Secret Scanning alert inventory without ever storing secret values."""
    observed_at = datetime.now(timezone.utc)
    alert_ids: list[str] = []
    alert_records: list[IngestedRecord] = []
    complete = False
    status = "unavailable"
    availability_reason: str | None = None
    invalid_data = False
    page_size = min(GITHUB_CODE_SCANNING_PER_PAGE, MAX_GITHUB_SECRET_SCANNING_ALERTS_PER_REPOSITORY)
    max_pages = (MAX_GITHUB_SECRET_SCANNING_ALERTS_PER_REPOSITORY + page_size - 1) // page_size

    for page in range(1, max_pages + 1):
        body, response, error_code = _github_optional_json(
            client,
            f"https://api.github.com/repos/{repo}/secret-scanning/alerts",
            headers=headers,
            params={"state": "all", "hide_secret": True, "per_page": page_size, "page": page},
        )
        if error_code:
            availability_reason = error_code
            status = "partial" if alert_records else "unavailable"
            break
        if not isinstance(body, list) or response is None or len(body) > page_size:
            availability_reason = "provider_invalid_response"
            status = "partial"
            break

        for item in body:
            if not isinstance(item, dict):
                invalid_data = True
                continue
            number = item.get("number")
            state = item.get("state")
            if (
                isinstance(number, bool)
                or not isinstance(number, int)
                or number < 1
                or state not in {"open", "resolved"}
            ):
                invalid_data = True
                continue
            alert_id = f"secret-scanning:{number}"
            if alert_id in alert_ids:
                invalid_data = True
                continue

            raw_type = item.get("secret_type")
            secret_type = (
                re.sub(r"[^a-zA-Z0-9_.+-]", "", raw_type).casefold()[:100]
                if isinstance(raw_type, str)
                else ""
            ) or "unknown"
            validity = item.get("validity")
            if validity not in {"active", "inactive", "unknown"}:
                validity = "unknown"
            publicly_leaked = item.get("publicly_leaked")
            push_protection_bypassed = item.get("push_protection_bypassed")
            created_at = _date(item.get("created_at"))
            updated_at = _date(item.get("updated_at")) or created_at
            record = _record(
                "secret_scan_finding",
                alert_id,
                "GitHub Secret Scanning alert",
                {
                    "source": "github_secret_scanning",
                    "state": state,
                    "secret_type": secret_type,
                    "validity": validity,
                    "publicly_leaked": publicly_leaked if type(publicly_leaked) is bool else None,
                    "push_protection_bypassed": push_protection_bypassed if type(push_protection_bypassed) is bool else None,
                },
                None,
                created_at.isoformat() if created_at else None,
                updated_at.isoformat() if updated_at else None,
            )
            if record is None:
                invalid_data = True
                continue
            alert_ids.append(alert_id)
            alert_records.append(record)

        has_next_page = bool(re.search(r'<[^>]+>\s*;\s*rel="next"', response.headers.get("link", ""), re.IGNORECASE))
        if not has_next_page:
            complete = not invalid_data
            status = "completed" if complete else "partial"
            if not complete:
                availability_reason = "provider_invalid_response"
            break
        if page >= max_pages or len(alert_ids) >= MAX_GITHUB_SECRET_SCANNING_ALERTS_PER_REPOSITORY:
            status = "partial"
            availability_reason = "provider_inventory_cap"
            break

    marker = _record(
        "github_secret_scanning_alert_sync",
        repo,
        "GitHub Secret Scanning alert inventory sync",
        {
            "source": "github_secret_scanning",
            "status": status,
            "alert_ids": alert_ids,
            "alert_inventory_complete": complete,
            "alerts_seen": len(alert_ids),
            "availability_reason": availability_reason,
        },
        f"https://github.com/{repo}/security/secret-scanning",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    return [*alert_records, *([marker] if marker is not None else [])]


def _github_dependency_graph_record(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
    *,
    pending_report_id: str | None = None,
) -> IngestedRecord:
    """Read GitHub's async SPDX export without forwarding credentials to its download URL."""
    observed_at = datetime.now(timezone.utc)
    report_id = pending_report_id
    if report_id is not None:
        try:
            report_id = str(uuid.UUID(report_id))
        except (ValueError, AttributeError):
            return _record(
                "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
                {"source": "github", "status": "unavailable", "availability_reason": "The pending GitHub dependency report identifier is invalid; request a fresh repository sync."},
                f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
            )

    if report_id is None:
        try:
            generated = client.get(
                f"https://api.github.com/repos/{repo}/dependency-graph/sbom/generate-report",
                headers=headers,
                follow_redirects=False,
            )
        except httpx.HTTPError:
            generated = None
        if generated is None or generated.status_code != 201:
            status_code = generated.status_code if generated is not None else None
            reason = (
                "GitHub could not export this repository dependency graph; check repository access and Contents: read permission."
                if status_code in {403, 404}
                else "GitHub's repository dependency export is temporarily unavailable; retry the integration sync."
            )
            return _record(
                "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
                {"source": "github", "status": "unavailable", "availability_reason": reason},
                f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
            )
        try:
            generated_body = generated.json()
        except (ValueError, json.JSONDecodeError):
            generated_body = None
        sbom_url = generated_body.get("sbom_url") if isinstance(generated_body, dict) else None
        try:
            parsed_url = urlparse(sbom_url) if isinstance(sbom_url, str) else None
        except ValueError:
            parsed_url = None
        expected_path_prefix = f"/repos/{repo}/dependency-graph/sbom/fetch-report/"
        if (
            parsed_url is None
            or parsed_url.scheme != "https"
            or parsed_url.hostname != "api.github.com"
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.query
            or parsed_url.fragment
            or not parsed_url.path.startswith(expected_path_prefix)
        ):
            return _record(
                "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
                {"source": "github", "status": "unavailable", "availability_reason": "GitHub returned an invalid dependency report reference; retry the integration sync."},
                f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
            )
        try:
            report_id = str(uuid.UUID(parsed_url.path[len(expected_path_prefix):]))
        except (ValueError, AttributeError):
            return _record(
                "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
                {"source": "github", "status": "unavailable", "availability_reason": "GitHub returned an invalid dependency report reference; retry the integration sync."},
                f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
            )

    # GitHub normally finishes shortly after generation; keep polling the same
    # job briefly, then let the scheduler resume it without blocking a worker.
    report = None
    for attempt in range(5):
        try:
            report = client.get(
                f"https://api.github.com/repos/{repo}/dependency-graph/sbom/fetch-report/{report_id}",
                headers=headers,
                follow_redirects=False,
            )
        except httpx.HTTPError:
            report = None
        if report is not None and report.status_code != 202:
            break
        if attempt < 4:
            time.sleep(1)
    if report is None:
        return _record(
            "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
            {"source": "github", "status": "pending", "report_id": report_id, "availability_reason": "GitHub is still preparing this repository dependency graph; EngOS will check again automatically."},
            f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
        )
    if report.status_code == 202:
        return _record(
            "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
            {"source": "github", "status": "pending", "report_id": report_id, "availability_reason": "GitHub is still preparing this repository dependency graph; EngOS will check again automatically."},
            f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
        )

    content: bytes | None = None
    if report.status_code == 302:
        location = report.headers.get("location", "")
        try:
            download = urlparse(location)
            hostname = (download.hostname or "").casefold()
            approved_hosts = ("github.com", "githubusercontent.com", "amazonaws.com")
            host_is_approved = hostname == "dgpproduction.blob.core.windows.net" or any(hostname == suffix or hostname.endswith(f".{suffix}") for suffix in approved_hosts)
            safe_download = (
                download.scheme == "https"
                and host_is_approved
                and download.username is None
                and download.password is None
                and download.port in {None, 443}
            )
        except ValueError:
            safe_download = False
        if not safe_download:
            report = None
        else:
            try:
                download_request = client.build_request("GET", location)
                download_request.headers.pop("Authorization", None)
                with closing(client.send(download_request, stream=True, follow_redirects=False)) as download_response:
                    if download_response.status_code == 200:
                        declared_length = download_response.headers.get("content-length")
                        try:
                            too_large = declared_length is not None and int(declared_length) > MAX_ARTIFACT_BYTES
                        except ValueError:
                            too_large = True
                        if not too_large:
                            chunks: list[bytes] = []
                            total = 0
                            for chunk in download_response.iter_bytes():
                                total += len(chunk)
                                if total > MAX_ARTIFACT_BYTES:
                                    chunks = []
                                    break
                                chunks.append(chunk)
                            if chunks:
                                content = b"".join(chunks)
            except httpx.HTTPError:
                content = None
    elif report.status_code == 200:
        if len(report.content) <= MAX_ARTIFACT_BYTES:
            content = report.content

    if not content:
        status_code = report.status_code if report is not None else None
        reason = (
            "GitHub could not export this repository dependency graph; check repository access and Contents: read permission."
            if status_code in {403, 404}
            else "GitHub's dependency report is unavailable or exceeded the supported report limit; retry sync or upload a CycloneDX/SPDX SBOM."
        )
        return _record(
            "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
            {"source": "github", "status": "unavailable", "availability_reason": reason},
            f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
        )

    try:
        document = json.loads(content)
        if isinstance(document, dict) and isinstance(document.get("sbom"), dict):
            document = document["sbom"]
            content = json.dumps(document, separators=(",", ":")).encode("utf-8")
        parsed = parse_evidence("spdx", "github-sbom.spdx.json", content)
    except (EvidenceParseError, ValueError, TypeError, UnicodeDecodeError):
        return _record(
            "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
            {"source": "github", "status": "unavailable", "availability_reason": "GitHub returned an invalid SPDX dependency report; retry sync or upload a validated SBOM."},
            f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
        )

    return _record(
        "github_dependency_graph", repo, f"GitHub dependency graph · {repo}",
        {
            "source": "github",
            "status": "completed",
            "dependency_graph": parsed["summary"]["dependency_graph"],
            "component_count": parsed["summary"]["component_count"],
            "report_created_at": _text(
                (document.get("creationInfo") or {}).get("created") if isinstance(document, dict) else None,
                64,
            ),
        },
        f"https://github.com/{repo}/network/dependencies", updated=observed_at.isoformat(),
    )


def _github_pull_request_review_decisions(
    client: httpx.Client,
    repo: str,
    pull_number: int,
    headers: dict[str, str],
) -> tuple[list[dict[str, str]] | None, str | None]:
    """Return latest submitted decisions by reviewer, retaining no review text or names."""
    latest_by_reviewer: dict[str, tuple[datetime, str]] = {}
    items_seen = 0
    reached_last_page = False
    max_pages = max(
        1,
        (MAX_GITHUB_PULL_REQUEST_REVIEWS_PER_PULL_REQUEST + GITHUB_PULL_REQUEST_REVIEWS_PER_PAGE - 1)
        // GITHUB_PULL_REQUEST_REVIEWS_PER_PAGE,
    )

    for page in range(1, max_pages + 1):
        remaining = MAX_GITHUB_PULL_REQUEST_REVIEWS_PER_PULL_REQUEST - items_seen
        if remaining <= 0:
            break
        page_size = min(GITHUB_PULL_REQUEST_REVIEWS_PER_PAGE, remaining)
        try:
            response, http_response = _json_with_response(
                client,
                "GET",
                f"https://api.github.com/repos/{repo}/pulls/{pull_number}/reviews",
                headers=headers,
                params={"per_page": page_size, "page": page},
            )
        except ConnectorError:
            return None, "GitHub review decisions are unavailable; confirm Pull requests: read and sync again."

        if not isinstance(response, list) or len(response) > page_size:
            return None, "GitHub returned an invalid review-decision page; sync again before relying on reviewer status."
        items_seen += len(response)
        next_page = bool(re.search(
            r'<[^>]+>\s*;\s*rel="next"',
            http_response.headers.get("link", ""),
            re.IGNORECASE,
        ))
        if not response and next_page:
            return None, "GitHub returned an incomplete review-decision history; sync again before relying on reviewer status."

        for item in response:
            if not isinstance(item, dict):
                return None, "GitHub returned an invalid review-decision record; sync again before relying on reviewer status."
            reviewer = item.get("user") if isinstance(item.get("user"), dict) else {}
            reviewer_hash = _github_identity_hash(reviewer.get("id"))
            state = str(item.get("state") or "").strip().upper()
            if reviewer_hash is None or state not in {"APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED", "PENDING"}:
                return None, "GitHub returned an unmappable review-decision record; sync again before relying on reviewer status."
            if state == "PENDING":
                continue
            submitted_at = _date(item.get("submitted_at"))
            if submitted_at is None:
                return None, "GitHub returned a review without a valid submission time; sync again before relying on reviewer status."
            submitted_at = submitted_at.astimezone(timezone.utc)
            previous = latest_by_reviewer.get(reviewer_hash)
            if previous is None or submitted_at >= previous[0]:
                latest_by_reviewer[reviewer_hash] = (submitted_at, state)

        if not next_page:
            reached_last_page = True
            break
        if items_seen >= MAX_GITHUB_PULL_REQUEST_REVIEWS_PER_PULL_REQUEST:
            break

    if not reached_last_page:
        return None, (
            f"GitHub review history exceeds EngOS's {MAX_GITHUB_PULL_REQUEST_REVIEWS_PER_PULL_REQUEST}-review safety limit; "
            "review decisions are unavailable until the limit is raised or the history is narrowed."
        )

    decisions = [
        {
            "reviewer_identity_hash": reviewer_hash,
            "state": state,
            "submitted_at": submitted_at.isoformat(),
        }
        for reviewer_hash, (submitted_at, state) in latest_by_reviewer.items()
    ]
    decisions.sort(key=lambda item: (item["submitted_at"], item["reviewer_identity_hash"]), reverse=True)
    return decisions, None


def _github_pull_request_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord | None]:
    """Ingest a bounded, identity-minimized current pull-request inventory."""
    records: list[IngestedRecord] = []
    pull_request_ids: list[str] = []
    invalid_inventory = False
    items_seen = 0
    pages_fetched = 0
    has_more = False
    reached_last_page = False
    unavailable = False
    max_pages = max(
        1,
        (MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY + GITHUB_PULL_REQUESTS_PER_PAGE - 1)
        // GITHUB_PULL_REQUESTS_PER_PAGE,
    )

    for page in range(1, max_pages + 1):
        remaining = MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY - len(pull_request_ids)
        if remaining <= 0:
            has_more = True
            break
        page_size = min(GITHUB_PULL_REQUESTS_PER_PAGE, remaining)
        try:
            response, http_response = _json_with_response(
                client,
                "GET",
                f"https://api.github.com/repos/{repo}/pulls",
                headers=headers,
                params={
                    "state": "all",
                    "per_page": page_size,
                    "page": page,
                    "sort": "updated",
                    "direction": "desc",
                },
            )
        except ConnectorError as exc:
            unavailable = True
            if exc.code == "invalid_credentials":
                availability_reason = (
                    "GitHub did not return pull requests. Confirm this token has repository Pull requests: read permission, then sync again."
                )
            else:
                availability_reason = "GitHub did not return a complete pull-request inventory; retry the selected repository sync."
            break

        pages_fetched += 1
        if not isinstance(response, list) or len(response) > page_size:
            invalid_inventory = True
            break
        items_seen += len(response)
        next_page = bool(re.search(
            r'<[^>]+>\s*;\s*rel="next"',
            http_response.headers.get("link", ""),
            re.IGNORECASE,
        ))
        has_more = next_page
        if not response and next_page:
            invalid_inventory = True
            break

        for item in response:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("id")
            raw_number = item.get("number")
            if (
                isinstance(raw_id, bool)
                or not str(raw_id or "").isdigit()
                or int(raw_id) < 1
                or isinstance(raw_number, bool)
                or not isinstance(raw_number, int)
                or raw_number < 1
                or not isinstance(item.get("title"), str)
                or not item["title"].strip()
                or str(item.get("state") or "").casefold() not in {"open", "closed"}
            ):
                invalid_inventory = True
                continue

            author = item.get("user") if isinstance(item.get("user"), dict) else {}
            author_identity_hash = _github_identity_hash(author.get("id"))
            raw_assignees = item.get("assignees")
            raw_reviewers = item.get("requested_reviewers")
            if not isinstance(raw_assignees, list) or not isinstance(raw_reviewers, list):
                invalid_inventory = True
                continue
            assignee_identity_hashes = [_github_identity_hash(person.get("id")) for person in raw_assignees if isinstance(person, dict)]
            reviewer_identity_hashes = [_github_identity_hash(person.get("id")) for person in raw_reviewers if isinstance(person, dict)]
            if (
                author_identity_hash is None
                or len(assignee_identity_hashes) != len(raw_assignees)
                or any(identity is None for identity in assignee_identity_hashes)
                or len(reviewer_identity_hashes) != len(raw_reviewers)
                or any(identity is None for identity in reviewer_identity_hashes)
            ):
                invalid_inventory = True
                continue

            merged_at = item.get("merged_at")
            parsed_merged_at = _date(merged_at) if merged_at is not None else None
            if merged_at is not None and parsed_merged_at is None:
                invalid_inventory = True
                continue
            labels = item.get("labels") if isinstance(item.get("labels"), list) else []
            record = _record(
                "pull_request",
                raw_id,
                item.get("title"),
                {
                    "source": "github",
                    "number": raw_number,
                    "state": str(item.get("state")).casefold(),
                    "draft": item.get("draft") is True,
                    "merged_at": parsed_merged_at.isoformat() if parsed_merged_at else None,
                    "author": _text(author.get("login"), 255).strip() or None,
                    "author_identity_hash": author_identity_hash,
                    "assignee_identity_hashes": assignee_identity_hashes,
                    "requested_reviewer_identity_hashes": reviewer_identity_hashes,
                    "labels": [_text(label.get("name"), 100) for label in labels if isinstance(label, dict) and label.get("name")],
                    "base_branch": _text((item.get("base") or {}).get("ref"), 255).strip() or None if isinstance(item.get("base"), dict) else None,
                    "merge_commit_sha": item.get("merge_commit_sha") if parsed_merged_at and isinstance(item.get("merge_commit_sha"), str) and re.fullmatch(r"[0-9a-f]{40}", item["merge_commit_sha"]) else None,
                },
                item.get("html_url"),
                item.get("created_at"),
                item.get("updated_at"),
            )
            if record is None or record.external_id in pull_request_ids:
                invalid_inventory = True
                continue
            pull_request_ids.append(record.external_id)
            records.append(record)

        if not next_page:
            reached_last_page = True
            break
        if len(pull_request_ids) >= MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY:
            has_more = True
            break

    inventory_complete = (
        not unavailable
        and not invalid_inventory
        and reached_last_page
        and len(pull_request_ids) == items_seen
    )
    if inventory_complete:
        review_candidates = sorted(
            (
                record for record in records
                if str(record.payload.get("state") or "").casefold() == "open"
                and not record.payload.get("merged_at")
            ),
            key=lambda record: (record.source_updated_at or datetime.min.replace(tzinfo=timezone.utc), record.external_id),
            reverse=True,
        )[:MAX_GITHUB_REVIEWED_PULL_REQUESTS_PER_REPOSITORY]
        for record in review_candidates:
            decisions, review_reason = _github_pull_request_review_decisions(
                client,
                repo,
                int(record.payload["number"]),
                headers,
            )
            record.payload["review_inventory_complete"] = decisions is not None
            record.payload["review_decisions"] = decisions or []
            if review_reason:
                record.payload["review_availability_reason"] = review_reason

    if not unavailable:
        if inventory_complete:
            availability_reason = None
        elif has_more:
            availability_reason = (
                f"The selected repository exceeds EngOS's {MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY}-pull-request safety limit; narrow the selected scope or raise the configured limit before relying on personal PR totals."
            )
        else:
            availability_reason = "GitHub returned an incomplete or invalid pull-request inventory; retry the selected repository sync."

    observed_at = datetime.now(timezone.utc).isoformat()
    marker = _record(
        "github_pull_request_sync",
        repo,
        "GitHub pull-request inventory sync",
        {
            "source": "github",
            "status": "unavailable" if unavailable else ("completed" if inventory_complete else "incomplete"),
            "pull_request_ids": pull_request_ids,
            "pull_request_inventory_complete": inventory_complete,
            "records_seen": items_seen,
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
        },
        f"https://github.com/{repo}/pulls",
        observed_at,
        observed_at,
    )
    return records, marker


def _github_policy_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 255 or any(ord(character) < 32 for character in normalized):
        return None
    return normalized


def _github_branch_ruleset_summary(raw_rules: Any) -> dict[str, Any] | None:
    if not isinstance(raw_rules, list) or len(raw_rules) > GITHUB_BRANCH_RULES_PER_PAGE:
        return None
    rule_types: set[str] = set()
    required_checks: set[str] = set()
    required_check_bindings: list[dict[str, Any]] = []
    required_environments: set[str] = set()
    for rule in raw_rules:
        if not isinstance(rule, dict):
            return None
        rule_type = rule.get("type")
        if not isinstance(rule_type, str) or re.fullmatch(r"[a-z][a-z0-9_]{0,63}", rule_type) is None:
            return None
        parameters = rule.get("parameters")
        if parameters is None:
            parameters = {}
        if not isinstance(parameters, dict):
            return None
        rule_types.add(rule_type)
        if rule_type == "required_status_checks":
            checks = parameters.get("required_status_checks")
            if not isinstance(checks, list):
                return None
            for check in checks:
                context = _github_policy_name(check.get("context") if isinstance(check, dict) else None)
                if context is None:
                    return None
                integration_id = check.get("integration_id") if isinstance(check, dict) else None
                if integration_id is not None and (
                    isinstance(integration_id, bool) or not isinstance(integration_id, int) or integration_id < 0
                ):
                    return None
                required_checks.add(context)
                required_check_bindings.append({"context": context, "app_id": integration_id})
                if len(required_check_bindings) > MAX_GITHUB_REQUIRED_CHECK_BINDINGS_PER_BRANCH:
                    return None
        elif rule_type == "required_deployments":
            environments = parameters.get("required_deployment_environments")
            if not isinstance(environments, list):
                return None
            for environment in environments:
                name = _github_policy_name(environment)
                if name is None:
                    return None
                required_environments.add(name)
    return {
        "active_rule_types": sorted(rule_types),
        "required_status_checks": sorted(required_checks, key=str.casefold),
        "required_status_check_bindings": sorted(
            required_check_bindings,
            key=lambda item: (item["context"].casefold(), item["app_id"] is not None, item["app_id"] or -1),
        ),
        "required_deployment_environments": sorted(required_environments, key=str.casefold),
    }


def _github_classic_protection_summary(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    status_checks = raw.get("required_status_checks")
    if status_checks is None:
        contexts: list[Any] = []
        check_records: list[Any] = []
        strict = None
    elif isinstance(status_checks, dict):
        contexts = status_checks.get("contexts", [])
        check_records = status_checks.get("checks", [])
        strict = status_checks.get("strict")
        if not isinstance(contexts, list) or not isinstance(check_records, list) or (strict is not None and not isinstance(strict, bool)):
            return None
    else:
        return None
    required_checks: set[str] = set()
    required_check_bindings: list[dict[str, Any]] = []
    for context_value in contexts:
        context = _github_policy_name(context_value)
        if context is None:
            return None
        required_checks.add(context)
        if not any(
            isinstance(check, dict)
            and isinstance(check.get("context"), str)
            and check["context"].strip().casefold() == context.casefold()
            for check in check_records
        ):
            required_check_bindings.append({"context": context, "app_id": None})
            if len(required_check_bindings) > MAX_GITHUB_REQUIRED_CHECK_BINDINGS_PER_BRANCH:
                return None
    for check in check_records:
        context = _github_policy_name(check.get("context") if isinstance(check, dict) else None)
        if context is None:
            return None
        app_id = check.get("app_id") if isinstance(check, dict) else None
        if app_id is not None and (isinstance(app_id, bool) or not isinstance(app_id, int) or app_id < 0):
            return None
        required_checks.add(context)
        required_check_bindings.append({"context": context, "app_id": app_id})
        if len(required_check_bindings) > MAX_GITHUB_REQUIRED_CHECK_BINDINGS_PER_BRANCH:
            return None

    reviews = raw.get("required_pull_request_reviews")
    if reviews is not None and not isinstance(reviews, dict):
        return None
    approvals = reviews.get("required_approving_review_count") if isinstance(reviews, dict) else None
    if approvals is not None and (isinstance(approvals, bool) or not isinstance(approvals, int) or approvals < 0):
        return None

    def enabled(setting_name: str) -> bool | None:
        setting = raw.get(setting_name)
        if setting is None:
            return None
        if not isinstance(setting, dict) or not isinstance(setting.get("enabled"), bool):
            raise ValueError(setting_name)
        return setting["enabled"]

    review_bools: dict[str, bool | None] = {}
    if isinstance(reviews, dict):
        for source_name, target_name in (
            ("require_code_owner_reviews", "code_owner_review_required"),
            ("dismiss_stale_reviews", "stale_reviews_dismissed"),
            ("require_last_push_approval", "last_push_requires_approval"),
        ):
            value = reviews.get(source_name)
            if value is not None and not isinstance(value, bool):
                return None
            review_bools[target_name] = value
    else:
        review_bools = {
            "code_owner_review_required": None,
            "stale_reviews_dismissed": None,
            "last_push_requires_approval": None,
        }
    try:
        return {
            "required_status_checks": sorted(required_checks, key=str.casefold),
            "_required_status_check_bindings": sorted(
                required_check_bindings,
                key=lambda item: (item["context"].casefold(), item["app_id"] is not None, item["app_id"] or -1),
            ),
            "required_status_checks_strict": strict,
            "required_approving_reviews": approvals,
            **review_bools,
            "admins_enforced": enabled("enforce_admins"),
            "conversation_resolution_required": enabled("required_conversation_resolution"),
            "linear_history_required": enabled("required_linear_history"),
            "signed_commits_required": enabled("required_signatures"),
        }
    except ValueError:
        return None


def _github_required_check_outcomes(
    client: httpx.Client,
    repo: str,
    branch: str,
    tip_commit_sha: str,
    required_check_bindings: Any,
    headers: dict[str, str],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Read bounded check/status evidence for one exact branch-tip SHA."""
    observed_at = now or datetime.now(timezone.utc)
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    observed_at = observed_at.astimezone(timezone.utc)
    snapshot: dict[str, Any] = {
        "status": "unavailable",
        "inventory_complete": False,
        "branch": branch,
        "commit_sha": tip_commit_sha,
        "observed_at": observed_at.isoformat(),
        "checks": [],
    }

    def incomplete(status: str, reason_code: str) -> dict[str, Any]:
        return {**snapshot, "status": status, "reason_code": reason_code}

    if not isinstance(tip_commit_sha, str) or re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", tip_commit_sha) is None:
        return incomplete("invalid", "branch_tip_sha_invalid")
    if not isinstance(required_check_bindings, list) or len(required_check_bindings) > MAX_GITHUB_REQUIRED_CHECK_BINDINGS_PER_BRANCH:
        return incomplete("invalid", "required_check_policy_invalid")

    normalized_bindings: dict[tuple[str, int | None], str] = {}
    for binding in required_check_bindings:
        if not isinstance(binding, dict):
            return incomplete("invalid", "required_check_policy_invalid")
        context = _github_policy_name(binding.get("context"))
        app_id = binding.get("app_id")
        if context is None or (
            app_id is not None
            and (isinstance(app_id, bool) or not isinstance(app_id, int) or app_id < 0)
        ):
            return incomplete("invalid", "required_check_policy_invalid")
        normalized_bindings[(context.casefold(), app_id)] = context

    if not normalized_bindings:
        return {
            **snapshot,
            "status": "not_configured",
            "inventory_complete": True,
        }

    expected_sha = tip_commit_sha.casefold()
    expected_contexts = {context_key for context_key, _app_id in normalized_bindings}
    max_pages = (MAX_GITHUB_REQUIRED_CHECK_RECORDS + GITHUB_REQUIRED_CHECKS_PER_PAGE - 1) // GITHUB_REQUIRED_CHECKS_PER_PAGE
    check_runs: list[dict[str, Any]] = []
    check_run_total: int | None = None
    check_runs_complete = False
    for page in range(1, max_pages + 1):
        try:
            body, response = _json_with_response(
                client,
                "GET",
                f"https://api.github.com/repos/{repo}/commits/{quote(tip_commit_sha, safe='')}/check-runs",
                headers=headers,
                params={"per_page": GITHUB_REQUIRED_CHECKS_PER_PAGE, "page": page, "filter": "all"},
            )
        except ConnectorError:
            return incomplete("unavailable", "check_run_inventory_unavailable")
        items = body.get("check_runs") if isinstance(body, dict) else None
        total = body.get("total_count") if isinstance(body, dict) else None
        if (
            not isinstance(items, list)
            or type(total) is not int
            or total < 0
            or total > MAX_GITHUB_REQUIRED_CHECK_RECORDS
            or len(items) > GITHUB_REQUIRED_CHECKS_PER_PAGE
            or (check_run_total is not None and total != check_run_total)
        ):
            return incomplete("invalid", "check_run_inventory_invalid")
        check_run_total = total
        check_runs.extend(items)
        has_next_page = bool(re.search(r'<[^>]+>\s*;\s*rel="next"', response.headers.get("link", ""), re.IGNORECASE))
        if not has_next_page:
            check_runs_complete = len(check_runs) == check_run_total
            break
        if len(check_runs) >= MAX_GITHUB_REQUIRED_CHECK_RECORDS:
            return incomplete("unavailable", "check_run_inventory_exceeds_limit")
    if not check_runs_complete:
        return incomplete("unavailable", "check_run_inventory_incomplete")

    commit_statuses: list[dict[str, Any]] = []
    commit_statuses_complete = True
    if any(app_id is None for _context, app_id in normalized_bindings):
        commit_statuses_complete = False
        for page in range(1, max_pages + 1):
            try:
                body, response = _json_with_response(
                    client,
                    "GET",
                    f"https://api.github.com/repos/{repo}/commits/{quote(tip_commit_sha, safe='')}/statuses",
                    headers=headers,
                    params={"per_page": GITHUB_REQUIRED_CHECKS_PER_PAGE, "page": page},
                )
            except ConnectorError:
                return incomplete("unavailable", "commit_status_inventory_unavailable")
            if not isinstance(body, list) or len(body) > GITHUB_REQUIRED_CHECKS_PER_PAGE:
                return incomplete("invalid", "commit_status_inventory_invalid")
            commit_statuses.extend(body)
            has_next_page = bool(re.search(r'<[^>]+>\s*;\s*rel="next"', response.headers.get("link", ""), re.IGNORECASE))
            if not has_next_page:
                commit_statuses_complete = True
                break
            if len(commit_statuses) >= MAX_GITHUB_REQUIRED_CHECK_RECORDS:
                return incomplete("unavailable", "commit_status_inventory_exceeds_limit")
        if not commit_statuses_complete:
            return incomplete("unavailable", "commit_status_inventory_incomplete")

    if now is None:
        observed_at = datetime.now(timezone.utc)
        snapshot["observed_at"] = observed_at.isoformat()
    required_context_display = {
        context_key: next(
            context for (binding_context, _app_id), context in normalized_bindings.items()
            if binding_context == context_key
        )
        for context_key in expected_contexts
    }
    latest_check_runs: dict[tuple[str, int | None], dict[str, Any]] = {}
    valid_run_statuses = {"queued", "in_progress", "completed", "waiting", "pending", "requested"}
    valid_conclusions = {
        "action_required", "cancelled", "failure", "neutral", "success", "skipped", "stale", "timed_out",
    }
    for item in check_runs:
        if not isinstance(item, dict):
            return incomplete("invalid", "check_run_record_invalid")
        sha = item.get("head_sha")
        context = _github_policy_name(item.get("name"))
        run_id = item.get("id")
        status = item.get("status")
        app = item.get("app")
        app_id = app.get("id") if isinstance(app, dict) else None
        if (
            not isinstance(sha, str)
            or re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", sha) is None
            or sha.casefold() != expected_sha
            or context is None
            or isinstance(run_id, bool)
            or not isinstance(run_id, int)
            or run_id <= 0
            or not isinstance(status, str)
            or status not in valid_run_statuses
            or (app_id is not None and (isinstance(app_id, bool) or not isinstance(app_id, int) or app_id < 0))
        ):
            return incomplete("invalid", "check_run_record_invalid")
        conclusion = item.get("conclusion")
        if status == "completed" and (not isinstance(conclusion, str) or conclusion not in valid_conclusions):
            return incomplete("invalid", "check_run_record_invalid")
        if status != "completed" and conclusion is not None and not isinstance(conclusion, str):
            return incomplete("invalid", "check_run_record_invalid")
        context_key = context.casefold()
        if context_key not in expected_contexts:
            continue
        key = (context_key, app_id)
        existing = latest_check_runs.get(key)
        if existing is None or run_id > existing["id"]:
            latest_check_runs[key] = {
                "id": run_id,
                "status": status,
                "conclusion": conclusion,
                "observed_at": _date_with_timezone(item.get("completed_at"))
                or _date_with_timezone(item.get("started_at")),
            }

    latest_commit_statuses: dict[str, dict[str, Any]] = {}
    valid_commit_states = {"error", "failure", "pending", "success"}
    for item in commit_statuses:
        if not isinstance(item, dict):
            return incomplete("invalid", "commit_status_record_invalid")
        context = _github_policy_name(item.get("context"))
        sha = item.get("sha")
        status_id = item.get("id")
        state = item.get("state")
        updated_at = _date_with_timezone(item.get("updated_at"))
        if (
            context is None
            or not isinstance(sha, str)
            or re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", sha) is None
            or sha.casefold() != expected_sha
            or isinstance(status_id, bool)
            or not isinstance(status_id, int)
            or status_id <= 0
            or not isinstance(state, str)
            or updated_at is None
        ):
            return incomplete("invalid", "commit_status_record_invalid")
        context_key = context.casefold()
        if context_key not in expected_contexts:
            continue
        if state not in valid_commit_states:
            outcome = "unknown"
        elif updated_at > observed_at:
            outcome = "unknown"
        elif updated_at < observed_at - timedelta(days=7):
            outcome = "stale"
        elif state == "success":
            outcome = "passed"
        elif state in {"failure", "error"}:
            outcome = "failed"
        else:
            outcome = "pending"
        previous = latest_commit_statuses.get(context_key)
        if previous is None or (updated_at, status_id) > (previous["updated_at"], previous["id"]):
            latest_commit_statuses[context_key] = {
                "id": status_id,
                "outcome": outcome,
                "updated_at": updated_at,
            }

    def run_outcome(run: dict[str, Any] | None) -> tuple[str | None, datetime | None]:
        if run is None:
            return None, None
        if run["observed_at"] is not None and run["observed_at"] > observed_at:
            return "unknown", run["observed_at"]
        if run["status"] != "completed":
            return "pending", run["observed_at"]
        completed_at = run["observed_at"]
        if completed_at is None:
            return "unknown", None
        if completed_at < observed_at - timedelta(days=7) or run["conclusion"] == "stale":
            return "stale", completed_at
        if run["conclusion"] in {"success", "neutral", "skipped"}:
            return "passed", completed_at
        return "failed", completed_at

    def combine(outcomes: list[str]) -> str:
        if "failed" in outcomes:
            return "failed"
        if "pending" in outcomes:
            return "pending"
        if "stale" in outcomes:
            return "stale"
        if "unknown" in outcomes:
            return "unknown"
        if not outcomes or "missing" in outcomes:
            return "missing"
        return "passed"

    checks_by_context: dict[str, dict[str, Any]] = {}
    for (context_key, app_id), context in normalized_bindings.items():
        check_run = latest_check_runs.get((context_key, app_id))
        if app_id is None:
            eligible_runs = [
                run for (run_context, _run_app_id), run in latest_check_runs.items()
                if run_context == context_key
            ]
            check_run = max(eligible_runs, key=lambda run: run["id"]) if eligible_runs else None
        check_run_state, check_run_time = run_outcome(check_run)
        commit_status = latest_commit_statuses.get(context_key) if app_id is None else None
        commit_status_state = commit_status["outcome"] if commit_status else None
        available_states = [state for state in (check_run_state, commit_status_state) if state is not None]
        binding_outcome = combine(available_states)
        entry = checks_by_context.setdefault(context_key, {
            "context": context,
            "outcomes": [],
            "check_run_outcomes": [],
            "commit_status_outcomes": [],
            "timestamps": [],
        })
        entry["outcomes"].append(binding_outcome)
        if check_run_state is not None:
            entry["check_run_outcomes"].append(check_run_state)
        if commit_status_state is not None:
            entry["commit_status_outcomes"].append(commit_status_state)
        if check_run_time is not None:
            entry["timestamps"].append(check_run_time)
        if commit_status is not None:
            entry["timestamps"].append(commit_status["updated_at"])

    normalized_checks: list[dict[str, Any]] = []
    for context_key, entry in sorted(checks_by_context.items(), key=lambda item: item[0]):
        item: dict[str, Any] = {
            "context": required_context_display[context_key],
            "outcome": combine(entry["outcomes"]),
        }
        if entry["check_run_outcomes"]:
            item["check_run_outcome"] = combine(entry["check_run_outcomes"])
        if entry["commit_status_outcomes"]:
            item["commit_status_outcome"] = combine(entry["commit_status_outcomes"])
        if entry["timestamps"]:
            item["latest_observed_at"] = max(entry["timestamps"]).isoformat()
        normalized_checks.append(item)

    return {
        **snapshot,
        "status": "complete",
        "inventory_complete": True,
        "checks": normalized_checks,
    }


def _github_default_branch_policy(
    client: httpx.Client,
    repo: str,
    branch: str,
    protected: bool,
    headers: dict[str, str],
    tip_commit_sha: str | None = None,
) -> dict[str, Any]:
    policy: dict[str, Any] = {
        "branch": branch,
        "inventory_complete": False,
        "ruleset_inventory_complete": False,
        "active_rule_types": [],
        "ruleset_required_status_checks": [],
        "ruleset_required_deployment_environments": [],
        "required_deployment_environments": [],
        "required_status_checks": [],
        "required_status_checks_complete": False,
        "classic_protection_status": "not_checked",
        "classic_protection": None,
    }
    rule_types: set[str] = set()
    required_checks: set[str] = set()
    required_check_bindings: list[dict[str, Any]] = []
    required_environments: set[str] = set()
    ruleset_complete = False
    max_pages = (MAX_GITHUB_BRANCH_RULES_PER_BRANCH + GITHUB_BRANCH_RULES_PER_PAGE - 1) // GITHUB_BRANCH_RULES_PER_PAGE
    for page in range(1, max_pages + 1):
        try:
            raw_rules, response = _json_with_response(
                client,
                "GET",
                f"https://api.github.com/repos/{repo}/rules/branches/{quote(branch, safe='')}?{urlencode({'per_page': GITHUB_BRANCH_RULES_PER_PAGE, 'page': page})}",
                headers=headers,
            )
        except ConnectorError:
            policy["reason_code"] = "ruleset_inventory_unavailable"
            return policy
        summary = _github_branch_ruleset_summary(raw_rules)
        if summary is None:
            policy["reason_code"] = "ruleset_inventory_invalid"
            return policy
        rule_types.update(summary["active_rule_types"])
        required_checks.update(summary["required_status_checks"])
        required_check_bindings.extend(summary["required_status_check_bindings"])
        required_environments.update(summary["required_deployment_environments"])
        has_next_page = bool(re.search(r'<[^>]+>\s*;\s*rel="next"', response.headers.get("link", ""), re.IGNORECASE))
        if not has_next_page:
            ruleset_complete = True
            break
    if not ruleset_complete:
        policy["reason_code"] = "ruleset_inventory_exceeds_limit"
        return policy

    policy.update({
        "ruleset_inventory_complete": True,
        "active_rule_types": sorted(rule_types),
        "ruleset_required_status_checks": sorted(required_checks, key=str.casefold),
        "ruleset_required_deployment_environments": sorted(required_environments, key=str.casefold),
    })
    if protected:
        try:
            classic_protection = _json(
                client,
                "GET",
                f"https://api.github.com/repos/{repo}/branches/{quote(branch, safe='')}/protection",
                headers=headers,
            )
        except ConnectorError:
            policy["classic_protection_status"] = "unavailable"
        else:
            normalized_classic = _github_classic_protection_summary(classic_protection)
            if normalized_classic is None:
                policy["classic_protection_status"] = "invalid"
            else:
                policy["classic_protection_status"] = "available"
                required_check_bindings.extend(normalized_classic["_required_status_check_bindings"])
                policy["classic_protection"] = {
                    key: value for key, value in normalized_classic.items()
                    if not key.startswith("_")
                }
    else:
        policy["classic_protection_status"] = "not_provider_reported_protected"
    classic_complete = policy["classic_protection_status"] in {"available", "not_provider_reported_protected"}
    combined_checks = set(policy["ruleset_required_status_checks"])
    if policy["classic_protection_status"] == "available" and isinstance(policy.get("classic_protection"), dict):
        combined_checks.update(policy["classic_protection"].get("required_status_checks", []))
    policy["required_status_checks"] = sorted(combined_checks, key=str.casefold)
    policy["required_deployment_environments"] = list(policy["ruleset_required_deployment_environments"])
    policy["required_status_checks_complete"] = classic_complete
    policy["inventory_complete"] = classic_complete
    if not policy["required_status_checks_complete"]:
        policy["required_check_outcomes"] = {
            "status": "unavailable",
            "inventory_complete": False,
            "branch": branch,
            "commit_sha": tip_commit_sha,
            "checks": [],
            "reason_code": "required_check_policy_incomplete",
        }
    elif tip_commit_sha is None:
        policy["required_check_outcomes"] = {
            "status": "unavailable",
            "inventory_complete": False,
            "branch": branch,
            "commit_sha": None,
            "checks": [],
            "reason_code": "branch_tip_unavailable",
        }
    else:
        policy["required_check_outcomes"] = _github_required_check_outcomes(
            client,
            repo,
            branch,
            tip_commit_sha,
            required_check_bindings,
            headers,
        )
    return policy


def _github_release_inventory_records(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
) -> tuple[list[dict[str, Any]], list[IngestedRecord], IngestedRecord | None]:
    response, http_response = _json_with_response(
        client,
        "GET",
        f"https://api.github.com/repos/{repo}/releases",
        headers=headers,
        params={"per_page": MAX_RECORDS_PER_RESOURCE},
    )
    if not isinstance(response, list):
        raise ConnectorError("provider_invalid_response", "GitHub returned an invalid release inventory for the selected repository.")

    release_items = [item for item in response[:MAX_RECORDS_PER_RESOURCE] if isinstance(item, dict)]
    release_ids: list[str] = []
    release_records: list[IngestedRecord] = []
    invalid_inventory = len(response) > MAX_RECORDS_PER_RESOURCE or len(release_items) != len(response)
    for item in release_items:
        release_id = item.get("id")
        if (
            isinstance(release_id, bool)
            or not str(release_id or "").isdigit()
            or int(release_id or 0) < 1
            or type(item.get("draft")) is not bool
            or type(item.get("prerelease")) is not bool
        ):
            invalid_inventory = True
            continue
        created_at = _date(item.get("created_at"))
        updated_at = _date(item.get("updated_at"))
        published_at = _date(item.get("published_at"))
        record = _record("release", release_id, item.get("name") or item.get("tag_name"), {
            "source": "github",
            "tag_name": _text(item.get("tag_name"), 128),
            "target_commitish": _text(item.get("target_commitish"), 128),
            "draft": item.get("draft") is True,
            "prerelease": item.get("prerelease") is True,
            "published_at": published_at.isoformat() if published_at else None,
        }, item.get("html_url"), created_at.isoformat() if created_at else None, updated_at.isoformat() if updated_at else None)
        if record is None or record.external_id in release_ids:
            invalid_inventory = True
            continue
        release_ids.append(record.external_id)
        release_records.append(record)

    has_next_page = bool(re.search(
        r'<[^>]+>\s*;\s*rel="next"',
        http_response.headers.get("link", ""),
        re.IGNORECASE,
    ))
    inventory_complete = (
        not invalid_inventory
        and not has_next_page
        and len(response) < MAX_RECORDS_PER_RESOURCE
    )
    if not invalid_inventory and len(response) == MAX_RECORDS_PER_RESOURCE and not has_next_page:
        try:
            next_page = _json(
                client,
                "GET",
                f"https://api.github.com/repos/{repo}/releases",
                headers=headers,
                params={"per_page": MAX_RECORDS_PER_RESOURCE, "page": 2},
            )
            inventory_complete = isinstance(next_page, list) and len(next_page) == 0
        except ConnectorError:
            inventory_complete = False

    observed_at = datetime.now(timezone.utc)
    sync_record = _record("release_sync", repo, "GitHub release inventory sync", {
        "source": "github",
        "status": "completed" if inventory_complete else "partial",
        "records_seen": len(release_ids),
        "release_ids": release_ids,
        "inventory_complete": inventory_complete,
    }, f"https://github.com/{repo}/releases", observed_at.isoformat(), observed_at.isoformat())
    return release_items, release_records, sync_record


def _github_run_attempt(value: Any) -> int | None:
    return value if type(value) is int and value >= 1 else None


def _record_github_previous_attempts(
    client: httpx.Client,
    repo: str,
    headers: dict[str, str],
    run_records: list[IngestedRecord],
) -> bool:
    """Add the immediately previous attempt's outcome to re-run workflow runs.

    Returns False when any re-run's previous attempt could not be read, so cards
    can withhold re-run recovery counts instead of showing a partial number.
    """
    reruns = [record for record in run_records if (record.payload.get("run_attempt") or 1) > 1]
    if len(reruns) > MAX_GITHUB_RERUN_ATTEMPT_CHECKS:
        return False
    complete = True
    for record in reruns:
        previous = record.payload["run_attempt"] - 1
        body, _, error_code = _github_optional_json(
            client,
            f"https://api.github.com/repos/{repo}/actions/runs/{record.external_id}/attempts/{previous}",
            headers=headers,
            params={},
        )
        status = body.get("status") if isinstance(body, dict) else None
        conclusion = body.get("conclusion") if isinstance(body, dict) else None
        if (
            error_code
            or not isinstance(body, dict)
            or str(body.get("id")) != record.external_id
            or body.get("run_attempt") != previous
            or status != "completed"
            or not isinstance(conclusion, str)
            or not conclusion
        ):
            complete = False
            continue
        record.payload["previous_attempt_conclusion"] = conclusion[:40]
    return complete


def _github_records(
    client: httpx.Client,
    resource: IntegrationResource,
    credentials: dict[str, str],
    *,
    actions: bool = False,
    pending_sbom_report_id: str | None = None,
    verify_release_attestations: bool = False,
    release_attestation_deadline: float | None = None,
) -> list[IngestedRecord]:
    repo = resource.external_id
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ConnectorError("invalid_source_resource", "The selected GitHub repository identifier is invalid.")
    headers = {**_bearer(credentials.get("personal_access_token", "")), "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"}
    if actions:
        records = _github_actions_workflow_records(client, repo, headers)
        response, http_response = _json_with_response(
            client,
            "GET",
            f"https://api.github.com/repos/{repo}/actions/runs",
            headers=headers,
            params={"per_page": MAX_RECORDS_PER_RESOURCE, "page": 1},
        )
        items = response.get("workflow_runs") if isinstance(response, dict) else None
        total_count = response.get("total_count") if isinstance(response, dict) else None
        if not isinstance(items, list) or type(total_count) is not int or total_count < 0 or len(items) > MAX_RECORDS_PER_RESOURCE:
            raise ConnectorError("provider_invalid_response", "GitHub returned an invalid Actions run inventory for the selected repository.")
        run_records: list[IngestedRecord] = []
        run_ids: list[str] = []
        invalid_inventory = False
        for item in items:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            run_id = item.get("id")
            if isinstance(run_id, bool) or not str(run_id or "").isdigit() or int(run_id) < 1:
                invalid_inventory = True
                continue
            record = _record("pipeline_run", run_id, item.get("name") or item.get("display_title"), {
                "source": "github_actions", "status": item.get("status"), "conclusion": item.get("conclusion"), "branch": item.get("head_branch"),
                "event": item.get("event"), "workflow_id": str(item.get("workflow_id")) if item.get("workflow_id") is not None else None,
                "duration_seconds": (
                    _elapsed_seconds(item.get("run_started_at"), item.get("updated_at"))
                    if str(item.get("status") or "").casefold() == "completed"
                    else None
                ),
                "run_attempt": _github_run_attempt(item.get("run_attempt")),
                "head_sha": item.get("head_sha") if isinstance(item.get("head_sha"), str) and re.fullmatch(r"[0-9a-f]{40}", item["head_sha"]) else None,
            }, item.get("html_url"), item.get("created_at"), item.get("updated_at"))
            if record is None or not record.title.strip() or not isinstance(item.get("status"), str) or not item["status"].strip():
                invalid_inventory = True
                continue
            if record.external_id in run_ids:
                invalid_inventory = True
                continue
            run_ids.append(record.external_id)
            run_records.append(record)
        has_next_page = bool(re.search(
            r'<[^>]+>\s*;\s*rel="next"',
            http_response.headers.get("link", ""),
            re.IGNORECASE,
        ))
        expected_count = min(total_count, MAX_RECORDS_PER_RESOURCE)
        run_window_complete = (
            not invalid_inventory
            and len(run_ids) == expected_count
            and has_next_page == (total_count > MAX_RECORDS_PER_RESOURCE)
        )
        rerun_complete = _record_github_previous_attempts(client, repo, headers, run_records)
        observed_at = datetime.now(timezone.utc)
        run_marker = _record(
            "github_actions_run_sync",
            repo,
            "GitHub Actions recent run inventory sync",
            {
                "source": "github_actions",
                "status": "completed",
                "run_ids": run_ids,
                "run_window_complete": run_window_complete,
                "run_history_complete": run_window_complete and total_count == len(run_ids),
                "runs_seen": len(run_ids),
                "provider_total_count": total_count,
                "rerun_inventory_complete": rerun_complete,
            },
            f"https://github.com/{repo}/actions",
            observed_at.isoformat(),
            observed_at.isoformat(),
        )
        artifact_records, artifact_marker = _github_actions_artifact_records(
            client, repo, headers, items, run_window_complete,
        )
        records.extend(run_records)
        records.extend(artifact_records)
        sarif_ids = []
        sarif_error = None
        for run in [item for item in items if isinstance(item, dict) and item.get("name") == "EngOS Semgrep"][:10]:
            run_id = str(run.get("id"))
            attempt = str(run.get("run_attempt") or 1)
            if not run_id.isdigit() or not attempt.isdigit() or int(attempt) < 1 or not re.fullmatch(r"[0-9a-f]{40}", str(run.get("head_sha") or "")):
                sarif_error = "invalid_scan_metadata"
                continue
            external_id = f"sarif:{repo}#{run_id}:{attempt}"
            state = "pending" if run.get("status") != "completed" else "failed"
            summary = {}
            candidates = [row for row in artifact_records if row.payload.get("run_id") == run_id
                          and row.payload.get("artifact_name") == f"engos-sarif-{run_id}-{attempt}"]
            if run.get("status") == "completed" and run.get("conclusion") == "success":
                if len(candidates) == 1 and not candidates[0].payload.get("expired"):
                    try:
                        summary = read_sarif_artifact(client, repo, candidates[0].payload["artifact_id"], headers)
                        state = "completed"
                    except (ValueError, httpx.HTTPError):
                        state = "invalid_report"
                else:
                    state = "report_unavailable"
            record = _record("sarif_scan", external_id, "GitHub Actions Semgrep scan", {
                "source": "github_actions_sarif", "run_id": run_id, "run_attempt": attempt,
                "repository": repo, "commit_sha": run.get("head_sha"), "status": state,
                "summary": summary,
            }, run.get("html_url"), run.get("run_started_at") or run.get("created_at"), run.get("updated_at"))
            if record:
                records.append(record)
                sarif_ids.append(external_id)
            else:
                sarif_error = "invalid_scan_metadata"
        sarif_observed = datetime.now(timezone.utc).isoformat()
        records.append(_record("github_sarif_sync", repo, "GitHub SARIF report inventory", {
            "source": "github_actions_sarif", "status": "completed" if not sarif_error and artifact_marker
            and artifact_marker.payload.get("artifact_inventory_complete") is True else "incomplete",
            "scan_ids": sarif_ids,
            "sarif_inventory_complete": bool(not sarif_error and artifact_marker and artifact_marker.payload.get("artifact_inventory_complete") is True),
            "scans_seen": len(sarif_ids),
        }, None, sarif_observed, sarif_observed))
        coverage_ids = []
        coverage_error = None
        for run in [item for item in items if isinstance(item, dict)
                    and item.get("name") in {"EngOS Coverage", "EngOS Integration Regressions"}][:10]:
            run_id = str(run.get("id"))
            attempt = str(run.get("run_attempt") or 1)
            if not run_id.isdigit() or not attempt.isdigit() or int(attempt) < 1 or not re.fullmatch(r"[0-9a-f]{40}", str(run.get("head_sha") or "")):
                coverage_error = "invalid_coverage_metadata"
                continue
            state = "pending" if run.get("status") != "completed" else "failed"
            summary = {}
            candidates = [(row, fmt) for row in artifact_records for fmt in ("lcov", "cobertura")
                          if row.payload.get("run_id") == run_id and row.payload.get("artifact_name") == f"engos-coverage-{fmt}-{run_id}-{attempt}"]
            if run.get("status") == "completed" and run.get("conclusion") == "success":
                if len(candidates) == 1 and not candidates[0][0].payload.get("expired") and candidates[0][0].payload.get("size_bytes", MAX_ARTIFACT_BYTES + 1) <= MAX_ARTIFACT_BYTES:
                    try:
                        summary = read_coverage_artifact(client, repo, candidates[0][0].payload["artifact_id"], headers, candidates[0][1])
                        state = "completed"
                    except (ValueError, httpx.HTTPError):
                        state = "invalid_report"
                else:
                    state = "report_unavailable"
            external_id = f"coverage:{repo}#{run_id}:{attempt}"
            record = _record("coverage_report", external_id, "GitHub Actions coverage", {
                "source": "github_actions_coverage", "run_id": run_id, "run_attempt": attempt,
                "repository": repo, "commit_sha": run.get("head_sha"), "status": state, **summary,
            }, run.get("html_url"), run.get("run_started_at") or run.get("created_at"), run.get("updated_at"))
            if record:
                records.append(record)
                coverage_ids.append(external_id)
            else:
                coverage_error = "invalid_coverage_metadata"
        records.append(_record("github_coverage_sync", repo, "GitHub coverage inventory", {
            "source": "github_actions_coverage", "status": "completed" if not coverage_error and artifact_marker and artifact_marker.payload.get("artifact_inventory_complete") else "incomplete",
            "coverage_ids": coverage_ids,
        }, None, sarif_observed, sarif_observed))
        junit_ids = []
        junit_error = None
        junit_by_run = {}
        junit_artifacts_by_run = {}
        junit_history_truncated = False
        junit_history_boundary = None
        run_by_id = {str(item.get("id")): item for item in items if isinstance(item, dict)}
        for artifact in artifact_records:
            payload = artifact.payload
            name = str(payload.get("artifact_name") or "").casefold()
            if not (name == "junit" or name.startswith("junit-")):
                continue
            junit_artifacts_by_run.setdefault(payload["run_id"], []).append(artifact)
        if any(_date(run_by_id[run_id].get("updated_at")) is None for run_id in junit_artifacts_by_run):
            junit_error = "junit_run_timestamp_invalid"
        else:
            for run_id in sorted(junit_artifacts_by_run,
                                 key=lambda key: (_date(run_by_id[key].get("updated_at")), int(key)), reverse=True):
                artifacts = junit_artifacts_by_run[run_id]
                # Bound history, never truncate a run's shards or discard valid recent runs for older history.
                if len(junit_ids) + len(artifacts) > 10:
                    junit_history_truncated = True
                    if not junit_ids:
                        junit_error = "junit_artifact_limits_exceeded"
                    break
                run_artifact_ids = []
                run_totals = {key: 0 for key in ("tests", "passed", "failures", "errors", "skipped")}
                run_flaky_keys: set[str] = set()
                run_flaky_complete = True
                run_durations: list[float] = []
                run_timing_complete = True
                for artifact in artifacts:
                    payload = artifact.payload
                    if payload.get("expired") is True or payload.get("size_bytes", MAX_ARTIFACT_BYTES + 1) > MAX_ARTIFACT_BYTES:
                        junit_error = "junit_artifact_unavailable_or_invalid"
                        break
                    try:
                        summary = read_junit_artifact(client, repo, payload["artifact_id"], headers, include_flaky_keys=True, include_timing_samples=True)
                    except (ValueError, httpx.HTTPError):
                        junit_error = "junit_artifact_unavailable_or_invalid"
                        break
                    run_artifact_ids.append(artifact.external_id)
                    for key in run_totals:
                        run_totals[key] += summary[key]
                    timing = summary.get("_duration_samples")
                    if (not isinstance(timing, list) or len(timing) != summary["tests"]
                        or len(run_durations) + len(timing) > MAX_JUNIT_TIMING_CASES
                        or any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in timing)):
                        run_timing_complete = False
                        run_durations.clear()
                    elif run_timing_complete:
                        run_durations.extend(timing)
                    flaky_keys = summary.get("_flaky_case_keys")
                    if flaky_keys is None:
                        run_flaky_complete = False
                    else:
                        run_flaky_keys.update(flaky_keys)
                        if len(run_flaky_keys) > MAX_JUNIT_CASES:
                            run_flaky_complete = False
                            run_flaky_keys.clear()
                if junit_error:
                    if junit_by_run:
                        # Keep only the complete newer prefix; never cross an unavailable run.
                        junit_history_truncated = True
                        junit_history_boundary = {
                            "reason": junit_error, "run_id": run_id,
                            "completed_at": _date(run_by_id[run_id].get("updated_at")).isoformat(),
                        }
                        junit_error = None
                    break
                junit_ids.extend(run_artifact_ids)
                timing_summary: dict[str, Any] = {"case_duration_complete": False, "case_duration_version": 1}
                if run_timing_complete and len(run_durations) == run_totals["tests"] and run_durations:
                    try:
                        average = math.fsum(run_durations) / len(run_durations)
                    except OverflowError:
                        average = float("inf")
                    if math.isfinite(average):
                        ordered = sorted(run_durations)
                        timing_summary.update({"case_duration_complete": True, "case_duration_count": len(ordered),
                                               "case_duration_mean_seconds": average,
                                               "case_duration_p95_seconds": ordered[math.ceil(.95 * len(ordered)) - 1],
                                               "case_duration_max_seconds": ordered[-1]})
                junit_by_run[run_id] = {**run_totals, **timing_summary, "flaky_metadata_available": run_flaky_complete,
                                        "explicit_flaky_count": len(run_flaky_keys) if run_flaky_complete else None}
        test_ids = []
        if junit_error is None:
            for run_id, totals in junit_by_run.items():
                run = run_by_id[run_id]
                external_id = f"{repo}#{run_id}"
                test_record = _record("test_result", external_id, "GitHub Actions JUnit results", {
                    "source": "github_actions", "run_id": run_id, "repository": repo,
                    "state": "completed", "automated": True, "summary_complete": True, **totals,
                    "failed": totals["failures"] + totals["errors"],
                }, run.get("html_url"), run.get("created_at"), run.get("updated_at"))
                if test_record is not None:
                    records.append(test_record)
                    test_ids.append(external_id)
                else:
                    junit_error = "junit_run_timestamp_invalid"
        observed = datetime.now(timezone.utc).isoformat()
        records.append(_record("github_junit_sync", repo, "GitHub JUnit report inventory", {
            "source": "github_actions", "status": "completed" if junit_error is None and artifact_marker and artifact_marker.payload.get("artifact_inventory_complete") else "incomplete",
            "test_run_ids": test_ids, "artifact_ids": junit_ids, "availability_reason": junit_error,
            "history_truncated": junit_history_truncated, "artifact_window_limit": 10,
            "history_boundary": junit_history_boundary,
            "run_window_limit": MAX_PIPELINE_ARTIFACT_RUNS_PER_RESOURCE,
        }, None, observed, observed))
        if run_marker is not None:
            records.append(run_marker)
        if artifact_marker is not None:
            records.append(artifact_marker)
        return records
    response = _json(client, "GET", f"https://api.github.com/repos/{repo}/issues", headers=headers, params={"state": "all", "per_page": MAX_RECORDS_PER_RESOURCE, "sort": "updated", "direction": "desc"})
    records: list[IngestedRecord] = []
    if not isinstance(response, list):
        return records
    for item in response[:MAX_RECORDS_PER_RESOURCE]:
        if not isinstance(item, dict):
            continue
        is_pr = "pull_request" in item
        if is_pr:
            continue
        record = _record("work_item", item.get("id"), item.get("title"), {
            "source": "github", "number": item.get("number"), "state": item.get("state"),
            "author": (item.get("user") or {}).get("login"), "labels": [label.get("name") for label in item.get("labels", []) if isinstance(label, dict)],
            "comments": item.get("comments", 0), "body": _text(item.get("body")),
        }, item.get("html_url"), item.get("created_at"), item.get("updated_at"))
        if record:
            records.append(record)
    pull_requests, pull_request_sync = _github_pull_request_records(client, repo, headers)
    records.extend(pull_requests)
    if pull_request_sync is not None:
        records.append(pull_request_sync)
    releases, release_records, sync_record = _github_release_inventory_records(client, repo, headers)
    records.extend(release_records)
    if sync_record:
        records.append(sync_record)

    if verify_release_attestations:
        records.extend(_github_release_attestation_records(
            repo,
            releases,
            credentials.get("personal_access_token", ""),
            deadline=release_attestation_deadline,
        ))

    dependency_graph_record = _github_dependency_graph_record(
        client,
        repo,
        headers,
        pending_report_id=pending_sbom_report_id,
    )
    records.append(dependency_graph_record)

    default_branch: str | None = None
    try:
        repository_metadata = _json(client, "GET", f"https://api.github.com/repos/{repo}", headers=headers)
    except ConnectorError:
        repository_metadata = None
    if isinstance(repository_metadata, dict):
        candidate_default_branch = _github_policy_name(repository_metadata.get("default_branch"))
        if candidate_default_branch is not None:
            default_branch = candidate_default_branch

    branch_records: list[IngestedRecord] = []
    branch_ids: list[str] = []
    seen_branch_names: set[str] = set()
    inventory_complete = False
    invalid_branch_data = False
    page_size = min(GITHUB_BRANCHES_PER_PAGE, MAX_GITHUB_BRANCHES_PER_REPOSITORY)
    max_pages = (MAX_GITHUB_BRANCHES_PER_REPOSITORY + page_size - 1) // page_size + 1
    branches_seen = 0
    for page in range(1, max_pages + 1):
        branch_response = _json(
            client,
            "GET",
            f"https://api.github.com/repos/{repo}/branches",
            headers=headers,
            params={"per_page": page_size, "page": page},
        )
        if not isinstance(branch_response, list):
            raise ConnectorError("provider_invalid_response", "GitHub returned an invalid branch inventory for the selected repository.")
        if not branch_response:
            inventory_complete = not invalid_branch_data
            break
        branches_seen += len(branch_response)
        if len(branch_response) > page_size:
            invalid_branch_data = True
        overflow = False
        for item in branch_response:
            if len(branch_records) >= MAX_GITHUB_BRANCHES_PER_REPOSITORY:
                overflow = True
                break
            if not isinstance(item, dict):
                invalid_branch_data = True
                continue
            branch_name = item.get("name")
            commit = item.get("commit") if isinstance(item.get("commit"), dict) else {}
            commit_sha = commit.get("sha")
            protected = item.get("protected")
            if (
                not isinstance(branch_name, str)
                or not branch_name.strip()
                or len(branch_name) > 255
                or branch_name in seen_branch_names
                or not isinstance(commit_sha, str)
                or not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", commit_sha)
                or not isinstance(protected, bool)
            ):
                invalid_branch_data = True
                continue
            seen_branch_names.add(branch_name)
            branch_id = hashlib.sha256(f"{repo}\0{branch_name}".encode("utf-8")).hexdigest()
            branch_record = _record(
                "repository_branch",
                branch_id,
                branch_name,
                {
                    "source": "github",
                    "branch_name": branch_name,
                    "commit_sha": commit_sha.casefold(),
                    "protected": protected,
                },
                f"https://github.com/{repo}/tree/{quote(branch_name, safe='/')}",
            )
            if branch_record is None:
                invalid_branch_data = True
                continue
            branch_records.append(branch_record)
            branch_ids.append(branch_id)
        if overflow:
            break
        if len(branch_response) < page_size:
            inventory_complete = not invalid_branch_data
            break
    default_branch_record = next(
        (record for record in branch_records if record.payload.get("branch_name") == default_branch),
        None,
    )
    if inventory_complete and default_branch_record is not None and default_branch is not None:
        default_branch_policy = _github_default_branch_policy(
            client,
            repo,
            default_branch,
            default_branch_record.payload["protected"],
            headers,
            tip_commit_sha=default_branch_record.payload["commit_sha"],
        )
        default_branch_policy["tip_commit_sha"] = default_branch_record.payload["commit_sha"]
    else:
        default_branch_policy = {
            "branch": default_branch,
            "tip_commit_sha": None,
            "inventory_complete": False,
            "ruleset_inventory_complete": False,
            "active_rule_types": [],
            "ruleset_required_status_checks": [],
            "ruleset_required_deployment_environments": [],
            "required_deployment_environments": [],
            "required_status_checks": [],
            "required_status_checks_complete": False,
            "required_check_outcomes": {
                "status": "unavailable",
                "inventory_complete": False,
                "branch": default_branch,
                "commit_sha": None,
                "checks": [],
                "reason_code": "default_branch_unavailable" if default_branch is None else "default_branch_not_in_complete_inventory",
            },
            "classic_protection_status": "not_checked",
            "classic_protection": None,
            "reason_code": "default_branch_unavailable" if default_branch is None else "default_branch_not_in_complete_inventory",
        }
    records.extend(branch_records)
    observed_at = datetime.now(timezone.utc)
    branch_sync = _record(
        "repository_branch_sync",
        repo,
        "GitHub branch inventory sync",
        {
            "source": "github",
            "status": "completed",
            "branch_ids": sorted(branch_ids),
            "branch_inventory_complete": inventory_complete,
            "branches_seen": branches_seen,
            "default_branch_policy": default_branch_policy,
        },
        f"https://github.com/{repo}/branches",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    if branch_sync:
        records.append(branch_sync)
    deployment_environments, deployment_environment_sync = _github_deployment_environment_records(client, repo, headers)
    records.extend(deployment_environments)
    if deployment_environment_sync is not None:
        records.append(deployment_environment_sync)
    deployment_history, deployment_history_sync = _github_deployment_history_records(client, repo, headers)
    records.extend(deployment_history)
    if deployment_history_sync is not None:
        records.append(deployment_history_sync)
    records.extend(_github_code_scanning_records(client, repo, headers))
    records.extend(_github_secret_scanning_records(client, repo, headers))
    records.extend(_github_dependabot_records(client, repo, headers))
    return records


def _github_release_attestation_records(
    repo: str,
    releases: list[dict[str, Any]],
    token: str,
    *,
    deadline: float | None = None,
) -> list[IngestedRecord]:
    """Cryptographically verify a bounded window of published GitHub releases."""
    observed_at = datetime.now(timezone.utc)
    candidates = [item for item in releases if item.get("draft") is not True]
    candidates.sort(
        key=lambda item: _date(item.get("published_at")) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    candidates = candidates[:MAX_GITHUB_RELEASE_ATTESTATIONS_PER_REPOSITORY]
    release_ids: list[str] = []
    verified_ids: list[str] = []
    unsigned_ids: list[str] = []
    verification_records: list[IngestedRecord] = []
    all_verified = True

    for item in candidates:
        release_id = item.get("id")
        tag = item.get("tag_name")
        published_at = _date(item.get("published_at"))
        valid_identity = (
            isinstance(release_id, int)
            and not isinstance(release_id, bool)
            and release_id > 0
            and isinstance(tag, str)
            and bool(tag.strip())
            and len(tag) <= 128
            and published_at is not None
        )
        if not valid_identity:
            all_verified = False
            continue

        external_id = str(release_id)
        release_ids.append(external_id)
        # GitHub generates release attestations only for immutable releases.
        unsigned = item.get("immutable") is False
        verified = not unsigned and _verify_github_release_attestation(repo, tag, token, deadline=deadline)
        if verified:
            verified_ids.append(external_id)
        elif unsigned:
            unsigned_ids.append(external_id)
        else:
            all_verified = False
        record = _record(
            "release_attestation",
            external_id,
            _text(item.get("name") or tag, 180) or tag,
            {
                "source": "github_attestation",
                "tag_name": tag,
                "status": "verified" if verified else "unsigned" if unsigned else "unavailable",
                "verified": verified,
                "verification_method": "github_release_metadata" if unsigned else "gh_release_verify",
                **({"immutable": False} if unsigned else {}),
                "verified_at": observed_at.isoformat() if verified else None,
                "published_at": published_at.isoformat(),
            },
            item.get("html_url"),
            published_at.isoformat(),
            observed_at.isoformat(),
        )
        if record is None:
            all_verified = False
        else:
            verification_records.append(record)

    marker = _record(
        "github_release_attestation_sync",
        repo,
        "GitHub release attestation verification",
        {
            "source": "github_attestation",
            "status": "completed" if all_verified else "unavailable",
            "verification_inventory_complete": all_verified,
            "checked_release_ids": release_ids,
            "verified_release_ids": verified_ids if all_verified else [],
            "unsigned_release_ids": unsigned_ids if all_verified else [],
            "checked_count": len(release_ids),
            "verification_window_limit": MAX_GITHUB_RELEASE_ATTESTATIONS_PER_REPOSITORY,
            **({"availability_reason": "verification_incomplete"} if not all_verified else {}),
        },
        f"https://github.com/{repo}/releases",
        observed_at.isoformat(),
        observed_at.isoformat(),
    )
    return [*verification_records, *([marker] if marker is not None else [])]


def _verify_github_release_attestation(
    repo: str,
    tag: str,
    token: str,
    *,
    deadline: float | None = None,
) -> bool:
    """Return true only when GitHub CLI completes cryptographic release verification."""
    if not token:
        return False
    remaining_seconds = (
        deadline - time.monotonic()
        if deadline is not None
        else GITHUB_RELEASE_ATTESTATION_TIMEOUT_SECONDS
    )
    if remaining_seconds <= 0:
        return False
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": "/tmp",
        "GH_CONFIG_DIR": "/tmp/engos-gh-config",
        "GH_PROMPT_DISABLED": "1",
        "GH_NO_UPDATE_NOTIFIER": "1",
        "GH_TOKEN": token,
    }
    try:
        result = subprocess.run(
            ["gh", "release", "verify", tag, "--repo", repo, "--format", "json"],
            check=False,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=min(GITHUB_RELEASE_ATTESTATION_TIMEOUT_SECONDS, remaining_seconds),
            env=environment,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if result.returncode != 0:
        return False
    try:
        verification = json.loads(result.stdout)
    except (TypeError, json.JSONDecodeError):
        return False
    return isinstance(verification, dict)


def _github_sbom_attestation_records(
    client: httpx.Client,
    repo: str,
    token: str,
    release_records: list[IngestedRecord],
    *,
    deadline: float,
) -> list[IngestedRecord]:
    """Verify declared JSON SBOM assets only after the core release pass is done."""
    checked_ids: list[str] = []
    candidates: list[tuple[IngestedRecord, dict[str, Any]]] = []
    verified: list[IngestedRecord] = []
    unsigned_ids: list[str] = []
    reason: str | None = None
    try:
        if not token:
            raise ValueError("sbom_asset_release_verification_unavailable")
        inventories = [row for row in release_records if row.object_type == "release_sync"]
        if (len(inventories) != 1 or inventories[0].payload.get("source") != "github"
                or inventories[0].payload.get("status") != "completed" or inventories[0].payload.get("inventory_complete") is not True):
            raise ValueError("sbom_asset_release_inventory_incomplete")
        markers = [row for row in release_records if row.object_type == "github_release_attestation_sync"]
        if len(markers) != 1:
            raise ValueError("sbom_asset_release_verification_unavailable")
        parent = markers[0].payload
        ids = parent.get("checked_release_ids")
        verified_ids = parent.get("verified_release_ids")
        unsigned = parent.get("unsigned_release_ids", [])
        if (
            parent.get("source") != "github_attestation" or parent.get("status") != "completed"
            or parent.get("verification_inventory_complete") is not True
            or parent.get("verification_window_limit") != MAX_GITHUB_RELEASE_ATTESTATIONS_PER_REPOSITORY
            or not isinstance(ids, list) or len(ids) > MAX_GITHUB_RELEASE_ATTESTATIONS_PER_REPOSITORY
            or type(parent.get("checked_count")) is not int or parent["checked_count"] != len(ids)
            or any(not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", value) for value in ids)
            or len(set(ids)) != len(ids)
            or not isinstance(verified_ids, list) or not isinstance(unsigned, list)
            or any(not isinstance(value, str) or value not in ids for value in [*verified_ids, *unsigned])
            or len(set([*verified_ids, *unsigned])) != len(verified_ids) + len(unsigned)
            or set([*verified_ids, *unsigned]) != set(ids)
        ):
            raise ValueError("sbom_asset_release_verification_unavailable")
        checked_ids = ids
        inventory_ids = inventories[0].payload.get("release_ids")
        if not isinstance(inventory_ids, list) or any(value not in inventory_ids for value in checked_ids):
            raise ValueError("sbom_asset_release_inventory_incomplete")
        releases = [row for row in release_records if row.object_type == "release_attestation"]
        by_id = {row.external_id: row for row in releases}
        if len(by_id) != len(releases) or set(by_id) != set(ids):
            raise ValueError("sbom_asset_release_verification_unavailable")
        for release_id in ids:
            if time.monotonic() >= deadline:
                raise ValueError("sbom_asset_download_budget_exhausted")
            release = by_id[release_id]
            payload = release.payload
            tag = payload.get("tag_name")
            if (payload.get("source") != "github_attestation" or not isinstance(tag, str) or not tag or len(tag) > 128
                    or (release_id in verified_ids and (payload.get("status") != "verified" or payload.get("verified") is not True or payload.get("verification_method") != "gh_release_verify"))
                    or (release_id in verified_ids and _date_with_timezone(payload.get("verified_at")) is None)
                    or (release_id in unsigned and (payload.get("status") != "unsigned" or payload.get("verified") is not False or payload.get("immutable") is not False or payload.get("verification_method") != "github_release_metadata"))):
                raise ValueError("sbom_asset_release_verification_unavailable")
            assets, response = _json_with_response(
                client, "GET", f"https://api.github.com/repos/{repo}/releases/{release_id}/assets",
                headers={**_bearer(token), "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"},
                params={"per_page": MAX_GITHUB_RELEASE_ASSET_INVENTORY},
                timeout=max(0.1, min(20.0, deadline - time.monotonic())),
            )
            if (not isinstance(assets, list) or len(assets) >= MAX_GITHUB_RELEASE_ASSET_INVENTORY
                    or re.search(r'<[^>]+>\s*;\s*rel="next"', response.headers.get("link", ""), re.IGNORECASE)):
                raise ValueError("sbom_asset_inventory_incomplete")
            seen: set[int] = set()
            for asset in assets:
                if (not isinstance(asset, dict) or type(asset.get("id")) is not int or asset["id"] < 1
                        or asset["id"] in seen or not isinstance(asset.get("name"), str)
                        or not asset["name"] or len(asset["name"]) > 255
                        or any(character in asset["name"] for character in ("/", "\\"))
                        or any(ord(character) < 32 for character in asset["name"])):
                    raise ValueError("sbom_asset_inventory_invalid")
                seen.add(asset["id"])
                if is_declared_sbom_asset_name(asset["name"]):
                    candidates.append((release, asset))
            if len(candidates) > MAX_GITHUB_SBOM_ASSETS_PER_REPOSITORY:
                raise ValueError("sbom_asset_candidate_limit_exceeded")
        for release, asset in candidates:
            key = f"{release.external_id}:{asset['id']}"
            if release.external_id in unsigned:
                unsigned_ids.append(key)
                continue
            if asset.get("state") != "uploaded":
                raise ValueError("sbom_asset_inventory_incomplete")
            content = download_sbom_release_asset(repo, asset, token, deadline=deadline)
            evidence = verify_sbom_release_asset(content, asset, repo, release.payload["tag_name"], int(release.external_id), token, deadline=deadline)
            record = _record("sbom_attestation", key, asset["name"], evidence,
                             f"https://github.com/{repo}/releases/tag/{quote(release.payload['tag_name'], safe='')}",
                             release.source_created_at.isoformat() if release.source_created_at else None, evidence["verified_at"])
            if record is None:
                raise ValueError("sbom_asset_inventory_invalid")
            verified.append(record)
    except (ConnectorError, httpx.HTTPError):
        reason = "sbom_asset_inventory_unavailable"
    except ValueError as error:
        reason = str(error) if re.fullmatch(r"sbom_asset_[a-z_]+", str(error)) else "sbom_asset_inventory_invalid"
    observed = datetime.now(timezone.utc).isoformat()
    complete = reason is None
    marker = _record("github_sbom_attestation_sync", repo, "GitHub SBOM release-asset verification", {
        "source": "github_release_sbom_asset", "status": "completed" if complete else "unavailable",
        "verification_inventory_complete": complete, "checked_release_ids": checked_ids,
        "candidate_asset_ids": [f"{release.external_id}:{asset['id']}" for release, asset in candidates] if complete else [],
        "verified_asset_ids": [row.external_id for row in verified] if complete else [],
        "unsigned_asset_ids": unsigned_ids if complete else [],
        "verified_asset_count": len(verified) if complete else None,
        "verification_window_limit": MAX_GITHUB_RELEASE_ATTESTATIONS_PER_REPOSITORY,
        "asset_inventory_limit": MAX_GITHUB_RELEASE_ASSET_INVENTORY,
        "candidate_limit": MAX_GITHUB_SBOM_ASSETS_PER_REPOSITORY,
        "naming_policy": SBOM_ASSET_NAMING_POLICY,
        **({"availability_reason": reason} if reason else {}),
    }, f"https://github.com/{repo}/releases", observed, observed)
    return [*(verified if complete else []), *([marker] if marker is not None else [])]


def _slack_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    channel = resource.external_id
    if not re.fullmatch(r"[A-Za-z0-9]+", channel):
        raise ConnectorError("invalid_source_resource", "The selected Slack channel identifier is invalid.")
    response = _json(client, "POST", "https://slack.com/api/conversations.history", headers=_bearer(credentials.get("bot_token", "")), data={"channel": channel, "limit": 15})
    if isinstance(response, dict) and not response.get("ok"):
        if response.get("error") == "not_in_channel":
            raise ConnectorError(
                "slack_app_not_in_channel",
                "Add the EngOS app to this Slack channel before syncing its history.",
            )
        raise ConnectorError("provider_request_failed", "Slack could not return history for the selected channel.")
    messages = response.get("messages") if isinstance(response, dict) else None
    if not isinstance(messages, list) or len(messages) > 15:
        raise ConnectorError("invalid_provider_response", "Slack returned invalid channel history.")
    seen = set()
    roots = replied_threads = replies = 0
    for item in messages:
        if not isinstance(item, dict) or not isinstance(item.get("ts"), str) or _slack_timestamp(item["ts"]) is None or item["ts"] in seen:
            raise ConnectorError("invalid_provider_response", "Slack returned invalid channel history.")
        seen.add(item["ts"])
        count = item.get("reply_count", 0)
        if type(count) is not int or count < 0:
            raise ConnectorError("invalid_provider_response", "Slack returned invalid thread counts.")
        if (item.get("type", "message") == "message" and not item.get("subtype")
                and not item.get("bot_id") and not item.get("app_id")
                and (not item.get("thread_ts") or item["thread_ts"] == item["ts"])):
            roots += 1
            replied_threads += int(count > 0)
            replies += count
    records = [record for item in messages if (record := _record("communication_signal", f"{channel}:{item.get('ts', '')}", "Slack channel signal", {
        "source": "slack", "channel_id": channel,
        "is_thread_reply": bool(item.get("thread_ts") and item.get("thread_ts") != item.get("ts")),
    }, created=_slack_timestamp(item.get("ts")))) is not None]
    measured_at = datetime.now(timezone.utc).isoformat()
    # Reuse this one bounded history request; do not fetch reply bodies or member identities.
    aggregate = _record("slack_thread_activity", channel, "Slack sampled thread activity", {
        "source": "slack", "sample_limit": 15, "sampled_messages": len(messages),
        "root_messages": roots, "replied_threads": replied_threads, "reply_count": replies,
        "has_more": bool(response.get("has_more") or (response.get("response_metadata") or {}).get("next_cursor")),
        "measured_at": measured_at,
    }, created=measured_at, updated=measured_at)
    if aggregate is not None:
        records.append(aggregate)
    return records


class _TeamsCollaborationInventoryIncomplete(Exception):
    """The full eligible Teams inventory could not be proven within safe bounds."""


def _graph_next_link(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _TeamsCollaborationInventoryIncomplete
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        raise _TeamsCollaborationInventoryIncomplete from None
    if (
        parsed.scheme != "https"
        or parsed.hostname != "graph.microsoft.com"
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or not parsed.path.startswith("/v1.0/")
        or parsed.fragment
    ):
        raise _TeamsCollaborationInventoryIncomplete
    return value


def _graph_collection_values(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    *,
    params: dict[str, Any],
    max_pages: int,
    max_items: int,
) -> list[dict[str, Any]]:
    values: list[dict[str, Any]] = []
    next_url: str | None = url
    next_params: dict[str, Any] | None = params
    pages = 0
    while next_url:
        body = _json(client, "GET", next_url, headers=headers, **({"params": next_params} if next_params is not None else {}))
        if not isinstance(body, dict) or not isinstance(body.get("value"), list):
            raise _TeamsCollaborationInventoryIncomplete
        page = body["value"]
        if any(not isinstance(item, dict) for item in page) or len(values) + len(page) > max_items:
            raise _TeamsCollaborationInventoryIncomplete
        values.extend(page)
        pages += 1
        link = body.get("@odata.nextLink")
        if link is None or link == "":
            break
        if pages >= max_pages:
            raise _TeamsCollaborationInventoryIncomplete
        next_url = _graph_next_link(link)
        next_params = None
    return values


def _teams_collaboration_aggregate_record(
    measured_at: datetime,
    mapping_fingerprint: str,
    *,
    aggregate: dict[str, Any] | None = None,
    incomplete: bool = False,
) -> IngestedRecord:
    payload: dict[str, Any] = {
        "source": "microsoft_teams",
        "metric": "collaboration_rate",
        "privacy_acknowledged": True,
        "mapping_fingerprint": mapping_fingerprint,
        "window_days": TEAMS_COLLABORATION_WINDOW_DAYS,
        "measured_at": measured_at.isoformat(),
        "aggregate_complete": not incomplete,
    }
    if incomplete:
        payload["unavailable_reason"] = "inventory_incomplete"
    elif aggregate is None:
        payload["suppressed"] = True
        payload["suppression_reason"] = "minimum_cohort_size"
    else:
        payload.update(aggregate)
    record = _record(
        TEAMS_COLLABORATION_OBJECT_TYPE,
        f"participation:{mapping_fingerprint}",
        "Teams 30-day participation aggregate",
        payload,
        created=measured_at.isoformat(),
        updated=measured_at.isoformat(),
    )
    if record is None:
        raise ConnectorError("provider_invalid_response", "Microsoft Teams returned an invalid aggregate response.")
    return record


def _teams_collaboration_records(
    client: httpx.Client,
    resource: IntegrationResource,
    headers: dict[str, str],
) -> list[IngestedRecord]:
    try:
        mapping_fingerprint = teams_collaboration_mapping_fingerprint(resource.external_id)
    except ValueError as error:
        raise ConnectorError("invalid_source_resource", "The selected Microsoft Teams identifier is invalid.") from error
    measured_at = datetime.now(timezone.utc)
    team_id = quote(resource.external_id, safe="")

    def incomplete() -> list[IngestedRecord]:
        return [_teams_collaboration_aggregate_record(measured_at, mapping_fingerprint, incomplete=True)]

    try:
        member_rows = _graph_collection_values(
            client,
            f"https://graph.microsoft.com/v1.0/teams/{team_id}/members",
            headers,
            params={"$top": 999},
            max_pages=MAX_TEAMS_COLLABORATION_MEMBER_PAGES,
            max_items=MAX_TEAMS_COLLABORATION_MEMBERS,
        )
        channels = _graph_collection_values(
            client,
            f"https://graph.microsoft.com/v1.0/teams/{team_id}/channels",
            headers,
            params={"$select": "id"},
            max_pages=MAX_TEAMS_COLLABORATION_CHANNEL_PAGES,
            max_items=MAX_TEAMS_COLLABORATION_CHANNELS,
        )
        if not channels:
            return incomplete()

        # Keep only identifiers in memory; names, bodies, message IDs and member
        # identities are never written to SourceRecord.
        members = [
            {"userId": item.get("userId"), "@odata.type": item.get("@odata.type")}
            for item in member_rows
        ]
        messages: list[dict[str, Any]] = []
        for channel in channels:
            raw_channel_id = channel.get("id")
            if not isinstance(raw_channel_id, str) or not raw_channel_id.strip():
                return incomplete()
            channel_id = quote(raw_channel_id, safe="")

            channel_messages = _graph_collection_values(
                client,
                f"https://graph.microsoft.com/v1.0/teams/{team_id}/channels/{channel_id}/messages",
                headers,
                params={"$top": 50},
                max_pages=MAX_TEAMS_COLLABORATION_MESSAGE_PAGES_PER_CHANNEL,
                max_items=MAX_TEAMS_COLLABORATION_MESSAGES_PER_CHANNEL,
            )
            for item in channel_messages:
                sender = item.get("from")
                sender_user = sender.get("user") if isinstance(sender, dict) else None
                messages.append({
                    "messageType": item.get("messageType"),
                    "createdDateTime": item.get("createdDateTime"),
                    "deletedDateTime": item.get("deletedDateTime"),
                    "from": {"user": {"id": sender_user.get("id")}}
                    if isinstance(sender_user, dict) and isinstance(sender_user.get("id"), str)
                    else None,
                })
                if len(messages) > MAX_TEAMS_COLLABORATION_TOTAL_MESSAGES:
                    raise _TeamsCollaborationInventoryIncomplete
        aggregate = aggregate_teams_participation(members, messages, measured_at)
    except _TeamsCollaborationInventoryIncomplete:
        return incomplete()
    except ValueError:
        return incomplete()

    return [_teams_collaboration_aggregate_record(measured_at, mapping_fingerprint, aggregate=aggregate)]


def _graph_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str], provider: str) -> list[IngestedRecord]:
    headers = _bearer(credentials.get("access_token", ""))
    if provider == "microsoft_teams":
        metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
        try:
            mapping = clean_teams_collaboration_mapping(metadata.get(TEAMS_COLLABORATION_MAPPING_METADATA_KEY))
        except ValueError as error:
            raise ConnectorError("invalid_configuration", "The Microsoft Teams privacy mapping is invalid; reopen onboarding.") from error
        # No message content is ingested without explicit opt-in.
        if mapping is None:
            return []
        return _teams_collaboration_records(client, resource, headers)
    folder_id = quote(resource.external_id, safe="")
    response = _json(client, "GET", f"https://graph.microsoft.com/v1.0/me/mailFolders/{folder_id}/messages", headers=headers, params={"$top": MAX_RECORDS_PER_RESOURCE, "$select": "id,subject,bodyPreview,from,receivedDateTime,sentDateTime,webLink"})
    return [record for item in (response.get("value", []) if isinstance(response, dict) else [])[:MAX_RECORDS_PER_RESOURCE] if (record := _record("communication_signal", item.get("id"), item.get("subject"), {
        "source": "outlook", "text": _text(item.get("bodyPreview")), "sender": (((item.get("from") or {}).get("emailAddress") or {}).get("address")),
        "folder_id": resource.external_id,
    }, item.get("webLink"), item.get("sentDateTime"), item.get("receivedDateTime"))) is not None]


def _gmail_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    headers = _bearer(_google_token(credentials))
    listing = _json(client, "GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages", headers=headers, params={
        "labelIds": resource.external_id, "maxResults": MAX_RECORDS_PER_RESOURCE,
    })
    records = []
    for item in (listing.get("messages", []) if isinstance(listing, dict) else [])[:MAX_RECORDS_PER_RESOURCE]:
        message_id = str(item.get("id", ""))
        if not message_id:
            continue
        detail = _json(client, "GET", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{quote(message_id, safe='')}", headers=headers, params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]})
        payload = detail.get("payload", {}) if isinstance(detail, dict) else {}
        mail_headers = {str(header.get("name", "")).lower(): str(header.get("value", ""))[:1000] for header in payload.get("headers", []) if isinstance(header, dict)}
        record = _record("communication_signal", message_id, mail_headers.get("subject") or "Email", {
            "source": "gmail", "text": _text(detail.get("snippet")), "sender": mail_headers.get("from"),
            "label_id": resource.external_id,
        }, created=mail_headers.get("date"), updated=None)
        if record:
            records.append(record)
    return records


def _meeting_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str], provider: str) -> list[IngestedRecord]:
    if provider == "zoom":
        meeting_id = resource.external_id
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,80}", meeting_id):
            raise ConnectorError("invalid_source_resource", "The selected Zoom meeting identifier is invalid.")
        meeting = _json(client, "GET", f"https://api.zoom.us/v2/meetings/{quote(meeting_id, safe='')}", headers=_bearer(credentials.get("access_token", "")))
        return [record for row in [meeting] if (record := _record("meeting", meeting_id, row.get("topic"), {
            "source": "zoom", "status": row.get("status"), "start_time": row.get("start_time"), "duration_minutes": row.get("duration"),
            "timezone": row.get("timezone"), "host_id": row.get("host_id"),
        }, created=row.get("created_at"), updated=row.get("start_time"))) is not None]
    name = resource.external_id
    if not re.fullmatch(r"conferenceRecords/[A-Za-z0-9_-]+", name):
        raise ConnectorError("invalid_source_resource", "The selected Google Meet conference identifier is invalid.")
    meeting = _json(client, "GET", f"https://meet.googleapis.com/v2/{name}", headers=_bearer(_google_token(credentials)))
    return [record for row in [meeting] if (record := _record("meeting", name, row.get("space"), {
        "source": "google_meet", "start_time": row.get("startTime"), "end_time": row.get("endTime"),
        "expire_time": row.get("expireTime"),
    }, created=row.get("startTime"), updated=row.get("endTime"))) is not None]


def _figma_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    team_id = credentials.get("team_id", "").strip()
    project_id = resource.external_id
    if not re.fullmatch(r"[A-Za-z0-9_-]+", team_id) or not re.fullmatch(r"[A-Za-z0-9_-]+", project_id):
        raise ConnectorError("invalid_source_resource", "The selected Figma team or project identifier is invalid.")
    figma_headers = _bearer(credentials["access_token"]) if credentials.get("access_token") else {"X-Figma-Token": credentials.get("personal_access_token", "")}
    files = _json(client, "GET", f"https://api.figma.com/v1/teams/{quote(team_id, safe='')}/projects/{quote(project_id, safe='')}/files", headers=figma_headers)
    return [record for item in (files.get("files", []) if isinstance(files, dict) else [])[:MAX_RECORDS_PER_RESOURCE] if (record := _record("design_file", item.get("key"), item.get("name"), {
        "source": "figma", "thumbnail_url": _safe_url(item.get("thumbnail_url")), "last_modified": item.get("last_modified"),
    }, item.get("key") and f"https://www.figma.com/file/{quote(str(item['key']), safe='')}", updated=item.get("last_modified"))) is not None]


def _gitlab_merge_request_records(
    client: httpx.Client,
    project_url: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord]:
    """Persist a bounded opened-MR inventory plus approval counts for five recent items."""
    records: list[IngestedRecord] = []
    merge_request_ids: list[str] = []
    invalid_inventory = False
    unavailable = False
    has_more = False
    reached_last_page = False
    pages_fetched = 0
    items_seen = 0
    max_pages = max(
        1,
        (MAX_GITLAB_MERGE_REQUESTS_PER_PROJECT + GITLAB_MERGE_REQUESTS_PER_PAGE - 1)
        // GITLAB_MERGE_REQUESTS_PER_PAGE,
    )
    availability_reason: str | None = None

    for page in range(1, max_pages + 1):
        remaining = MAX_GITLAB_MERGE_REQUESTS_PER_PROJECT - len(merge_request_ids)
        if remaining <= 0:
            has_more = True
            break
        page_size = min(GITLAB_MERGE_REQUESTS_PER_PAGE, remaining)
        try:
            response, http_response = _json_with_response(
                client,
                "GET",
                f"{project_url}/merge_requests",
                headers=headers,
                params={
                    "state": "opened",
                    "per_page": page_size,
                    "order_by": "updated_at",
                    "sort": "desc",
                    "page": page,
                },
            )
        except ConnectorError:
            unavailable = True
            availability_reason = (
                "GitLab did not return a complete merge-request inventory; confirm read access and retry the selected project sync."
            )
            break

        pages_fetched += 1
        if not isinstance(response, list) or len(response) > page_size:
            invalid_inventory = True
            break
        items_seen += len(response)

        headers_seen = http_response.headers
        next_page_header = headers_seen.get("x-next-page", "").strip()
        total_pages_header = headers_seen.get("x-total-pages", "").strip()
        if total_pages_header:
            if not total_pages_header.isdigit() or int(total_pages_header) < page:
                invalid_inventory = True
                break
            next_page = page < int(total_pages_header)
        elif "x-next-page" in headers_seen:
            if next_page_header and not next_page_header.isdigit():
                invalid_inventory = True
                break
            next_page = bool(next_page_header)
        elif "link" in headers_seen:
            next_page = "next" in http_response.links
        else:
            # Fetch one more page when a full page has no pagination metadata; an
            # empty/short page then proves completion without trusting a guess.
            next_page = len(response) == page_size

        if not response and next_page:
            invalid_inventory = True
            has_more = True
            break

        for item in response:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("id")
            raw_iid = item.get("iid")
            state = str(item.get("state") or "").casefold()
            if (
                isinstance(raw_id, bool)
                or not str(raw_id or "").isdigit()
                or int(raw_id) < 1
                or isinstance(raw_iid, bool)
                or not isinstance(raw_iid, int)
                or raw_iid < 1
                or not isinstance(item.get("title"), str)
                or not item["title"].strip()
                or state != "opened"
            ):
                invalid_inventory = True
                continue
            merged_at = item.get("merged_at")
            parsed_merged_at = _date(merged_at) if merged_at is not None else None
            if merged_at is not None and parsed_merged_at is None:
                invalid_inventory = True
                continue
            record = _record(
                "pull_request",
                raw_id,
                item.get("title"),
                {
                    "source": "gitlab",
                    "iid": raw_iid,
                    "state": state,
                    "draft": item.get("draft") is True,
                    "merged_at": parsed_merged_at.isoformat() if parsed_merged_at else None,
                    "approval_inventory_complete": False,
                },
                item.get("web_url"),
                item.get("created_at"),
                item.get("updated_at"),
            )
            if record is None or record.external_id in merge_request_ids:
                invalid_inventory = True
                continue
            merge_request_ids.append(record.external_id)
            records.append(record)

        if not next_page:
            reached_last_page = True
            break
        if len(merge_request_ids) >= MAX_GITLAB_MERGE_REQUESTS_PER_PROJECT:
            has_more = True
            break

    inventory_complete = (
        not unavailable
        and not invalid_inventory
        and reached_last_page
        and len(merge_request_ids) == items_seen
    )
    if inventory_complete:
        candidates = sorted(
            records,
            key=lambda row: (row.source_updated_at or datetime.min.replace(tzinfo=timezone.utc), row.external_id),
            reverse=True,
        )[:MAX_GITLAB_REVIEWED_MERGE_REQUESTS_PER_PROJECT]
        for record in candidates:
            try:
                approval, _approval_response = _json_with_response(
                    client,
                    "GET",
                    f"{project_url}/merge_requests/{int(record.payload['iid'])}/approvals",
                    headers=headers,
                )
            except ConnectorError:
                record.payload["approval_availability_reason"] = (
                    "GitLab approval state is unavailable; confirm API-token permissions and sync again."
                )
                continue
            required = approval.get("approvals_required") if isinstance(approval, dict) else None
            remaining = approval.get("approvals_left") if isinstance(approval, dict) else None
            if (
                isinstance(required, bool)
                or not isinstance(required, int)
                or required < 0
                or isinstance(remaining, bool)
                or not isinstance(remaining, int)
                or remaining < 0
                or remaining > required
            ):
                record.payload["approval_availability_reason"] = (
                    "GitLab returned invalid approval counts; sync again before relying on review status."
                )
                continue
            record.payload.update({
                "approval_inventory_complete": True,
                "approvals_required": required,
                "approvals_left": remaining,
            })

    if not unavailable:
        if inventory_complete:
            availability_reason = None
        elif has_more:
            availability_reason = (
                f"The selected GitLab project exceeds EngOS's {MAX_GITLAB_MERGE_REQUESTS_PER_PROJECT}-merge-request safety limit; narrow the selected scope or raise the configured limit."
            )
        else:
            availability_reason = "GitLab returned an incomplete or invalid merge-request inventory; retry the selected project sync."

    observed_at = datetime.now(timezone.utc).isoformat()
    marker = _record(
        "gitlab_merge_request_sync",
        project_id,
        "GitLab merge-request inventory sync",
        {
            "source": "gitlab",
            "status": "unavailable" if unavailable else ("completed" if inventory_complete else "incomplete"),
            "merge_request_ids": merge_request_ids,
            "merge_request_inventory_complete": inventory_complete,
            "records_seen": items_seen,
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
        },
        f"{project_url}/merge_requests",
        observed_at,
        observed_at,
    )
    assert marker is not None
    return records, marker


def _gitlab_deployment_environment_records(
    client: httpx.Client,
    project_url: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord]:
    """Fetch a bounded, read-only inventory of configured GitLab environment names."""
    records: list[IngestedRecord] = []
    environment_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    unavailable = False
    has_more = False
    reached_last_page = False
    pages_fetched = 0
    page_size = min(
        GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PAGE,
        MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT,
    )
    max_pages = max(
        1,
        (MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT + page_size - 1) // page_size,
    )

    for page in range(1, max_pages + 1):
        remaining = MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT - len(environment_ids)
        if remaining <= 0:
            has_more = True
            break
        requested_page_size = min(page_size, remaining)
        try:
            response, http_response = _json_with_response(
                client,
                "GET",
                f"{project_url}/environments",
                headers=headers,
                params={"per_page": requested_page_size, "page": page},
            )
        except ConnectorError:
            unavailable = True
            break

        pages_fetched += 1
        if not isinstance(response, list) or len(response) > requested_page_size:
            invalid_inventory = True
            break

        response_headers = http_response.headers
        next_page_header = response_headers.get("x-next-page", "").strip()
        total_pages_header = response_headers.get("x-total-pages", "").strip()
        if total_pages_header:
            if not total_pages_header.isdigit() or len(total_pages_header) > 10:
                invalid_inventory = True
                break
            total_pages = int(total_pages_header)
            if total_pages == 0 and page == 1 and not response:
                next_page = False
            elif total_pages < page:
                invalid_inventory = True
                break
            else:
                next_page = page < total_pages
        elif "x-next-page" in response_headers:
            if next_page_header not in {"", "0"} and (
                not next_page_header.isdigit()
                or len(next_page_header) > 10
                or int(next_page_header) != page + 1
            ):
                invalid_inventory = True
                break
            next_page = next_page_header not in {"", "0"}
        elif "link" in response_headers:
            next_page = "next" in http_response.links
        else:
            next_page = len(response) == requested_page_size

        has_more = next_page
        if not response and next_page:
            invalid_inventory = True
            break

        for item in response:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("id")
            raw_id_text = str(raw_id) if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
            environment_name = item.get("name")
            if (
                not raw_id_text.isdigit()
                or len(raw_id_text) > 20
                or int(raw_id_text or "0") < 1
                or not isinstance(environment_name, str)
                or not environment_name.strip()
                or len(environment_name.strip()) > 255
                or any(ord(character) < 32 for character in environment_name)
            ):
                invalid_inventory = True
                continue

            provider_id = str(int(raw_id_text))
            external_id = f"{project_id}#{provider_id}"
            if len(external_id) > 255 or external_id in seen_ids:
                invalid_inventory = True
                continue

            environment_name = environment_name.strip()
            record = _record(
                "gitlab_deployment_environment",
                external_id,
                environment_name,
                {
                    "source": "gitlab",
                    "project_id": project_id,
                    "environment_name": environment_name,
                },
            )
            if record is None:
                invalid_inventory = True
                continue
            seen_ids.add(external_id)
            environment_ids.append(external_id)
            records.append(record)

        if next_page:
            if page == max_pages or len(environment_ids) >= MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT:
                break
        else:
            reached_last_page = True
            break

    inventory_complete = reached_last_page and not invalid_inventory and not unavailable and not has_more
    availability_reason = None
    if unavailable:
        availability_reason = "GitLab environment inventory is unavailable; confirm project read access and retry the selected project sync."
    elif not inventory_complete:
        availability_reason = (
            f"The selected GitLab project exceeds EngOS's {MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT}-environment safety limit."
            if has_more else
            "GitLab returned an incomplete or invalid environment inventory; retry the selected project sync."
        )

    observed_at = datetime.now(timezone.utc).isoformat()
    marker = _record(
        "gitlab_deployment_environment_sync",
        project_id,
        "GitLab deployment environment inventory",
        {
            "source": "gitlab",
            "status": "unavailable" if unavailable else ("completed" if inventory_complete else "incomplete"),
            "environment_ids": environment_ids,
            "environment_inventory_complete": inventory_complete,
            "environments_seen": len(environment_ids),
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
        },
        None,
        observed_at,
        observed_at,
    )
    assert marker is not None
    return records, marker


def _gitlab_deployment_records(
    client: httpx.Client,
    project_url: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord]:
    """Fetch explicit GitLab deployment outcomes with a bounded complete-inventory marker."""
    records: list[IngestedRecord] = []
    deployment_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    unavailable = False
    rollback_operation_metadata_complete = True
    has_more = False
    reached_last_page = False
    pages_fetched = 0
    page_size = min(GITLAB_DEPLOYMENTS_PER_PAGE, MAX_GITLAB_DEPLOYMENTS_PER_PROJECT)
    max_pages = max(1, (MAX_GITLAB_DEPLOYMENTS_PER_PROJECT + page_size - 1) // page_size)

    for page in range(1, max_pages + 1):
        remaining = MAX_GITLAB_DEPLOYMENTS_PER_PROJECT - len(deployment_ids)
        if remaining <= 0:
            has_more = True
            break
        requested_page_size = min(page_size, remaining)
        try:
            response, http_response = _json_with_response(
                client,
                "GET",
                f"{project_url}/deployments",
                headers=headers,
                params={
                    "per_page": requested_page_size,
                    "page": page,
                    "order_by": "id",
                    "sort": "desc",
                },
            )
        except ConnectorError:
            unavailable = True
            break

        pages_fetched += 1
        if not isinstance(response, list) or len(response) > requested_page_size:
            invalid_inventory = True
            break

        response_headers = http_response.headers
        next_page_header = response_headers.get("x-next-page", "").strip()
        total_pages_header = response_headers.get("x-total-pages", "").strip()
        if total_pages_header:
            if not total_pages_header.isdigit() or len(total_pages_header) > 10:
                invalid_inventory = True
                break
            total_pages = int(total_pages_header)
            if total_pages == 0 and page == 1 and not response:
                next_page = False
            elif total_pages < page:
                invalid_inventory = True
                break
            else:
                next_page = page < total_pages
        elif "x-next-page" in response_headers:
            if next_page_header not in {"", "0"} and (
                not next_page_header.isdigit()
                or len(next_page_header) > 10
                or int(next_page_header) != page + 1
            ):
                invalid_inventory = True
                break
            next_page = next_page_header not in {"", "0"}
        elif "link" in response_headers:
            next_page = "next" in http_response.links
        else:
            next_page = len(response) == requested_page_size

        has_more = next_page
        if not response and next_page:
            invalid_inventory = True
            break

        for item in response:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("id")
            raw_id_text = str(raw_id) if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
            if not raw_id_text.isdigit() or len(raw_id_text) > 20 or int(raw_id_text or "0") < 1:
                invalid_inventory = True
                continue
            deployment_id = str(int(raw_id_text))
            external_id = f"{project_id}#{deployment_id}"
            if len(external_id) > 255 or external_id in seen_ids:
                invalid_inventory = True
                continue

            deployable = item.get("deployable") if isinstance(item.get("deployable"), dict) else {}
            raw_operation_name = deployable.get("name")
            operation_name = raw_operation_name.strip() if isinstance(raw_operation_name, str) else ""
            if (
                not operation_name
                or len(operation_name) > 255
                or any(ord(character) < 32 for character in operation_name)
            ):
                rollback_operation_metadata_complete = False
                operation_name = ""
            raw_status = deployable.get("status") if isinstance(deployable.get("status"), str) else item.get("status")
            status = raw_status.strip().casefold() if isinstance(raw_status, str) else ""
            if status not in {"created", "running", "success", "failed", "canceled", "blocked"}:
                invalid_inventory = True
                continue

            created_at = _date_with_timezone(item.get("created_at"))
            updated_at = _date_with_timezone(item.get("updated_at"))
            started_at = _date_with_timezone(deployable.get("started_at"))
            finished_at = _date_with_timezone(deployable.get("finished_at"))
            deployed_at = finished_at or updated_at or created_at
            if deployed_at is None:
                invalid_inventory = True
                continue

            environment = item.get("environment") if isinstance(item.get("environment"), dict) else {}
            raw_environment_name = environment.get("name")
            environment_name = _text(raw_environment_name, 255).strip() if isinstance(raw_environment_name, str) else ""
            raw_ref = item.get("ref")
            ref = _text(raw_ref, 128).strip() if isinstance(raw_ref, str) else ""
            raw_revision = item.get("sha")
            revision = _text(raw_revision, 128).strip() if isinstance(raw_revision, str) else ""
            title_target = environment_name or "GitLab deployment"
            title_ref = ref or deployment_id
            record = _record(
                "gitlab_deployment_attempt",
                external_id,
                f"{title_target} · {title_ref}",
                {
                    "source": "gitlab",
                    "project_id": project_id,
                    "deployment_id": deployment_id,
                    "status": status,
                    "environment_name": environment_name or None,
                    "ref": ref or None,
                    "revision": revision or None,
                    "operation_kind": "job" if operation_name else None,
                    "operation_name": operation_name or None,
                    "started_at": started_at.isoformat() if started_at else None,
                    "finished_at": finished_at.isoformat() if finished_at else None,
                    "deployed_at": deployed_at.isoformat(),
                },
                created=(created_at or deployed_at).isoformat(),
                updated=(updated_at or deployed_at).isoformat(),
            )
            if record is None:
                invalid_inventory = True
                continue
            seen_ids.add(external_id)
            deployment_ids.append(external_id)
            records.append(record)

        if next_page:
            if page == max_pages or len(deployment_ids) >= MAX_GITLAB_DEPLOYMENTS_PER_PROJECT:
                has_more = True
                break
        else:
            reached_last_page = True
            break

    inventory_complete = reached_last_page and not invalid_inventory and not unavailable and not has_more
    availability_reason = None
    if unavailable:
        availability_reason = "GitLab deployment inventory is unavailable; confirm project read access and retry the selected project sync."
    elif not inventory_complete:
        availability_reason = (
            f"The selected GitLab project exceeds EngOS's {MAX_GITLAB_DEPLOYMENTS_PER_PROJECT}-deployment safety limit."
            if has_more else
            "GitLab returned an incomplete or invalid deployment inventory; retry the selected project sync."
        )

    observed_at = datetime.now(timezone.utc).isoformat()
    marker = _record(
        "gitlab_deployment_sync",
        project_id,
        "GitLab deployment attempt inventory",
        {
            "source": "gitlab",
            "status": "unavailable" if unavailable else ("completed" if inventory_complete else "incomplete"),
            "deployment_ids": deployment_ids,
            "deployment_inventory_complete": inventory_complete,
            "rollback_operation_metadata_version": 1,
            "rollback_operation_metadata_complete": rollback_operation_metadata_complete and inventory_complete and not unavailable,
            "deployments_seen": len(deployment_ids),
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
        },
        None,
        observed_at,
        observed_at,
    )
    assert marker is not None
    return records, marker


def _gitlab_milestone_records(
    client: httpx.Client,
    project_url: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord]:
    """Fetch a bounded complete project-milestone inventory without descriptions."""
    records: list[IngestedRecord] = []
    milestone_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    unavailable = False
    has_more = False
    reached_last_page = False
    pages_fetched = 0
    max_pages = max(
        1,
        (MAX_GITLAB_MILESTONES_PER_PROJECT + GITLAB_MILESTONES_PER_PAGE - 1)
        // GITLAB_MILESTONES_PER_PAGE,
    )

    for page in range(1, max_pages + 1):
        remaining = MAX_GITLAB_MILESTONES_PER_PROJECT - len(milestone_ids)
        if remaining <= 0:
            has_more = True
            break
        page_size = min(GITLAB_MILESTONES_PER_PAGE, remaining)
        try:
            response, http_response = _json_with_response(
                client,
                "GET",
                f"{project_url}/milestones",
                headers=headers,
                params={"per_page": page_size, "page": page},
            )
        except ConnectorError:
            unavailable = True
            break

        pages_fetched += 1
        if not isinstance(response, list) or len(response) > page_size:
            invalid_inventory = True
            break

        response_headers = http_response.headers
        next_page_header = response_headers.get("x-next-page", "").strip()
        total_pages_header = response_headers.get("x-total-pages", "").strip()
        if total_pages_header:
            if not total_pages_header.isdigit() or len(total_pages_header) > 10:
                invalid_inventory = True
                break
            total_pages = int(total_pages_header)
            if total_pages == 0 and page == 1 and not response:
                next_page = False
            elif total_pages < page:
                invalid_inventory = True
                break
            else:
                next_page = page < total_pages
        elif "x-next-page" in response_headers:
            if next_page_header not in {"", "0"} and (
                not next_page_header.isdigit()
                or len(next_page_header) > 10
                or int(next_page_header) != page + 1
            ):
                invalid_inventory = True
                break
            next_page = next_page_header not in {"", "0"}
        elif "link" in response_headers:
            next_page = "next" in http_response.links
        else:
            next_page = len(response) == page_size

        has_more = next_page
        if not response and next_page:
            invalid_inventory = True
            break

        for item in response:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("id")
            raw_id_text = str(raw_id or "")
            title = item.get("title")
            if (
                isinstance(raw_id, bool)
                or not raw_id_text.isdigit()
                or len(raw_id_text) > 20
                or int(raw_id_text) < 1
                or not isinstance(title, str)
                or not title.strip()
            ):
                invalid_inventory = True
                continue
            milestone_id = str(int(raw_id_text))
            if milestone_id in seen_ids:
                invalid_inventory = True
                continue
            raw_start_date = item.get("start_date")
            raw_due_date = item.get("due_date")
            if any(
                value not in (None, "") and not isinstance(value, str)
                for value in (raw_start_date, raw_due_date)
            ):
                invalid_inventory = True
                continue
            start_date = _provider_date_text(raw_start_date)
            due_date = _provider_date_text(raw_due_date)
            try:
                parsed_start_date = date.fromisoformat(start_date) if start_date else None
                parsed_due_date = date.fromisoformat(due_date) if due_date else None
            except ValueError:
                invalid_inventory = True
                continue
            if (
                (parsed_start_date is not None and parsed_start_date.isoformat() != start_date)
                or (parsed_due_date is not None and parsed_due_date.isoformat() != due_date)
                or (
                    parsed_start_date is not None
                    and parsed_due_date is not None
                    and parsed_due_date < parsed_start_date
                )
            ):
                invalid_inventory = True
                continue
            record = _record(
                "milestone",
                milestone_id,
                title,
                {
                    "source": "gitlab",
                    "state": _text(item.get("state"), 40).strip().casefold() or None,
                    "start_date": start_date,
                    "due_date": due_date,
                },
                item.get("web_url"),
                item.get("created_at"),
                item.get("updated_at"),
            )
            if record is None:
                invalid_inventory = True
                continue
            seen_ids.add(milestone_id)
            milestone_ids.append(milestone_id)
            records.append(record)

        if next_page:
            has_more = True
            if page == max_pages or len(milestone_ids) >= MAX_GITLAB_MILESTONES_PER_PROJECT:
                break
        else:
            reached_last_page = True
            break

    inventory_complete = reached_last_page and not invalid_inventory and not unavailable and not has_more
    availability_reason = None
    if unavailable:
        availability_reason = "GitLab milestone data is unavailable; confirm project read access and retry the selected project sync."
    elif not inventory_complete:
        availability_reason = (
            f"The selected GitLab project exceeds EngOS's {MAX_GITLAB_MILESTONES_PER_PROJECT}-milestone safety limit."
            if has_more else
            "GitLab returned an incomplete or invalid milestone inventory; retry the selected project sync."
        )

    observed_at = datetime.now(timezone.utc).isoformat()
    marker = _record(
        "gitlab_milestone_sync",
        project_id,
        "GitLab milestone inventory",
        {
            "source": "gitlab",
            "status": "unavailable" if unavailable else ("completed" if inventory_complete else "incomplete"),
            "milestone_ids": milestone_ids,
            "milestone_inventory_complete": inventory_complete,
            "records_seen": len(milestone_ids),
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            **({"availability_reason": availability_reason} if availability_reason else {}),
        },
        f"{project_url}/milestones",
        observed_at,
        observed_at,
    )
    assert marker is not None
    return records, marker


def _gitlab_work_item_records(
    client: httpx.Client,
    project_url: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord]:
    """Fetch a bounded, complete GitLab issue inventory and privacy-safe assignee identities."""
    records: list[IngestedRecord] = []
    work_item_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    unavailable = False
    has_more = False
    reached_last_page = False
    pages_fetched = 0
    max_pages = max(
        1,
        (MAX_GITLAB_ISSUES_PER_PROJECT + GITLAB_ISSUES_PER_PAGE - 1) // GITLAB_ISSUES_PER_PAGE,
    )

    for page in range(1, max_pages + 1):
        remaining = MAX_GITLAB_ISSUES_PER_PROJECT - len(work_item_ids)
        if remaining <= 0:
            has_more = True
            break
        page_size = min(GITLAB_ISSUES_PER_PAGE, remaining)
        try:
            response, http_response = _json_with_response(
                client,
                "GET",
                f"{project_url}/issues",
                headers=headers,
                params={
                    "state": "all",
                    "per_page": page_size,
                    "order_by": "updated_at",
                    "sort": "desc",
                    "page": page,
                },
            )
        except ConnectorError:
            unavailable = True
            break

        pages_fetched += 1
        if not isinstance(response, list) or len(response) > page_size:
            invalid_inventory = True
            break

        response_headers = http_response.headers
        next_page_header = response_headers.get("x-next-page", "").strip()
        total_pages_header = response_headers.get("x-total-pages", "").strip()
        if total_pages_header:
            if not total_pages_header.isdigit() or len(total_pages_header) > 10:
                invalid_inventory = True
                break
            total_pages = int(total_pages_header)
            if total_pages == 0 and page == 1 and not response:
                next_page = False
            elif total_pages < page:
                invalid_inventory = True
                break
            else:
                next_page = page < total_pages
        elif "x-next-page" in response_headers:
            if next_page_header not in {"", "0"} and (
                not next_page_header.isdigit()
                or len(next_page_header) > 10
                or int(next_page_header) != page + 1
            ):
                invalid_inventory = True
                break
            next_page = next_page_header not in {"", "0"}
        elif "link" in response_headers:
            next_page = "next" in http_response.links
        else:
            # A full page without pagination metadata is ambiguous. Probe the next
            # page instead of silently treating the first page as the full inventory.
            next_page = len(response) == page_size

        has_more = next_page
        if not response and next_page:
            invalid_inventory = True
            has_more = True
            break

        for item in response:
            if not isinstance(item, dict):
                invalid_inventory = True
                continue
            raw_id = item.get("id")
            raw_id_text = str(raw_id or "")
            if (
                isinstance(raw_id, bool)
                or not raw_id_text.isdigit()
                or len(raw_id_text) > 20
                or int(raw_id_text) < 1
                or not isinstance(item.get("title"), str)
                or not item["title"].strip()
            ):
                invalid_inventory = True
                continue
            item_id = str(int(raw_id))
            if item_id in seen_ids:
                invalid_inventory = True
                continue
            seen_ids.add(item_id)
            work_item_ids.append(item_id)

            assignees = item.get("assignees")
            assignee_names: list[str] = []
            assignee_hashes: list[str | None] = []
            assignment_identity_unavailable = not isinstance(assignees, list)
            if isinstance(assignees, list):
                for assignee in assignees:
                    if not isinstance(assignee, dict):
                        assignee_names.append("GitLab assignee")
                        assignee_hashes.append(None)
                        assignment_identity_unavailable = True
                        continue
                    assignee_id = assignee.get("id")
                    identity_hash = _provider_identity_hash("gitlab", assignee_id)
                    assignee_names.append(
                        (_text(assignee.get("name"), 255).strip() or "GitLab assignee")
                        if identity_hash else "GitLab assignee"
                    )
                    assignee_hashes.append(identity_hash)
                    if identity_hash is None:
                        assignment_identity_unavailable = True

            payload = {
                "source": "gitlab",
                "state": _text(item.get("state"), 80) or None,
                "status": _text(item.get("state"), 80) or None,
                "issue_type": "issue",
                "start_date": _provider_date_text(item.get("start_date")),
                "due_date": _provider_date_text(item.get("due_date")),
                "author": (item.get("author") or {}).get("username") if isinstance(item.get("author"), dict) else None,
                "labels": item.get("labels", []) if isinstance(item.get("labels"), list) else [],
                "description": _text(item.get("description")),
                "assignee": ", ".join(name for name in assignee_names if name),
                "assignee_names": assignee_names,
                "assignee_provider_identity_hashes": assignee_hashes,
                "assignee_identity_unavailable": assignment_identity_unavailable,
            }
            # GitLab's global issue id is not the project-local number in its URL.
            # Preserve the latter only when the response belongs to this project.
            iid, issue_project = item.get("iid"), item.get("project_id")
            if (not isinstance(iid, bool) and not isinstance(issue_project, bool)
                and str(iid or "").isdigit() and len(str(iid)) <= 20 and int(iid) > 0
                and str(issue_project or "").isdigit() and str(issue_project) == str(project_id)):
                payload["issue_iid"] = str(int(iid))
                payload["issue_project_id"] = str(issue_project)
            record = _record(
                "work_item", item_id, item["title"], payload, item.get("web_url"),
                item.get("created_at"), item.get("updated_at"),
            )
            if record:
                records.append(record)

        if next_page:
            has_more = True
            if page == max_pages or len(work_item_ids) >= MAX_GITLAB_ISSUES_PER_PROJECT:
                break
        else:
            reached_last_page = True
            break

    inventory_complete = reached_last_page and not invalid_inventory and not unavailable and not has_more
    marker = _record("work_item_sync", project_id, "GitLab work-item inventory", {
        "source": "gitlab",
        "status": "completed" if inventory_complete else "partial",
        "work_item_ids": work_item_ids,
        "work_item_inventory_complete": inventory_complete,
        "work_items_seen": len(work_item_ids),
        "pages_fetched": pages_fetched,
        "has_more": has_more,
        "availability_reason": (
            "GitLab did not return a complete issue inventory; confirm read access and retry the selected project sync."
            if unavailable else
            "GitLab issue data was invalid, duplicated, or exceeded the inventory safety cap."
            if invalid_inventory or has_more else None
        ),
    }, f"{project_url}/issues", updated=datetime.now(timezone.utc).isoformat())
    return records, marker or IngestedRecord(
        "work_item_sync", project_id, "GitLab work-item inventory", None,
        {"source": "gitlab", "status": "partial", "work_item_ids": [], "work_item_inventory_complete": False},
    )


def _gitlab_pipeline_records(
    client: httpx.Client,
    project_url: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[list[IngestedRecord], IngestedRecord]:
    records: list[IngestedRecord] = []
    pipeline_ids: list[str] = []
    seen_ids: set[str] = set()
    invalid_inventory = False
    unavailable = False
    has_more = False
    streams_complete = True
    pages_fetched = 0
    page_size = GITLAB_PIPELINES_PER_PAGE
    max_pipeline_count = MAX_GITLAB_PIPELINES_PER_PROJECT
    pipeline_source_filters: tuple[str | None, ...] = (None, "parent_pipeline")
    max_per_source = max_pipeline_count // len(pipeline_source_filters)
    max_pages = (max_per_source + page_size - 1) // page_size

    for pipeline_source in pipeline_source_filters:
        source_pipeline_count = 0
        source_complete = False
        for page in range(1, max_pages + 1):
            remaining = max_per_source - source_pipeline_count
            if remaining <= 0:
                has_more = True
                break
            requested_page_size = min(page_size, remaining)
            params: dict[str, Any] = {
                "per_page": requested_page_size,
                "page": page,
                "order_by": "updated_at",
                "sort": "desc",
            }
            if pipeline_source:
                params["source"] = pipeline_source
            try:
                response, http_response = _json_with_response(
                    client, "GET", f"{project_url}/pipelines", headers=headers, params=params,
                )
            except ConnectorError:
                unavailable = True
                break

            pages_fetched += 1
            if not isinstance(response, list) or len(response) > requested_page_size:
                invalid_inventory = True
                break

            response_headers = http_response.headers
            next_page_header = response_headers.get("x-next-page", "").strip()
            total_pages_header = response_headers.get("x-total-pages", "").strip()
            if total_pages_header:
                if not total_pages_header.isdigit() or len(total_pages_header) > 10:
                    invalid_inventory = True
                    break
                total_pages = int(total_pages_header)
                if total_pages == 0 and page == 1 and not response:
                    next_page = False
                elif total_pages < page:
                    invalid_inventory = True
                    break
                else:
                    next_page = page < total_pages
            elif "x-next-page" in response_headers:
                if next_page_header not in {"", "0"} and (
                    not next_page_header.isdigit()
                    or len(next_page_header) > 10
                    or int(next_page_header) != page + 1
                ):
                    invalid_inventory = True
                    break
                next_page = next_page_header not in {"", "0"}
            elif "link" in response_headers:
                next_page = "next" in http_response.links
            else:
                # Probe another page when headers are omitted but the current page is full.
                next_page = len(response) == requested_page_size

            if not response and next_page:
                invalid_inventory = True
                break

            for item in response:
                if not isinstance(item, dict):
                    invalid_inventory = True
                    continue
                raw_id = item.get("id")
                raw_id_text = str(raw_id) if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool) else ""
                if not raw_id_text.isdigit() or len(raw_id_text) > 20 or int(raw_id_text or "0") < 1:
                    invalid_inventory = True
                    continue
                pipeline_id = str(int(raw_id_text))
                if pipeline_id in seen_ids:
                    invalid_inventory = True
                    continue

                status = item.get("status")
                updated_at = _date_with_timezone(item.get("updated_at"))
                if not isinstance(status, str) or not status.strip() or len(status) > 80 or updated_at is None:
                    invalid_inventory = True
                    continue

                started_at = _date_with_timezone(item.get("started_at"))
                finished_at = _date_with_timezone(item.get("finished_at"))
                record = _record(
                    "pipeline_run",
                    pipeline_id,
                    f"Pipeline {pipeline_id}",
                    {
                        "source": "gitlab_ci",
                        "status": status.strip(),
                        "ref": _text(item.get("ref"), 255) or None,
                        "sha": _text(item.get("sha"), 128) or None,
                        "event": _text(item.get("source"), 80) or None,
                        "started_at": started_at.isoformat() if started_at else None,
                        "ended_at": finished_at.isoformat() if finished_at else None,
                        "duration_seconds": _elapsed_seconds(item.get("started_at"), item.get("finished_at")),
                        "web_url": _safe_url(item.get("web_url")),
                    },
                    item.get("web_url"),
                    item.get("created_at"),
                    updated_at.isoformat(),
                )
                if record is None or record.source_updated_at is None:
                    invalid_inventory = True
                    continue
                seen_ids.add(pipeline_id)
                pipeline_ids.append(pipeline_id)
                records.append(record)
                source_pipeline_count += 1

            if next_page:
                if page == max_pages or source_pipeline_count >= max_per_source:
                    has_more = True
                    break
            else:
                source_complete = True
                break

        if unavailable or not source_complete:
            streams_complete = False
            break

    inventory_complete = streams_complete and not invalid_inventory and not unavailable and not has_more
    if unavailable:
        status = "unavailable"
        reason = "GitLab CI pipeline inventory is unavailable; confirm read_api access and retry the selected project sync."
    elif inventory_complete:
        status = "completed"
        reason = None
    else:
        status = "partial"
        reason = "GitLab CI pipeline history was invalid or exceeded the supported inventory limit; retry sync or narrow the selected scope."

    marker = _record("gitlab_pipeline_sync", project_id, "GitLab CI pipeline inventory", {
        "source": "gitlab_ci",
        "status": status,
        "pipeline_ids": pipeline_ids,
        "pipelines_seen": len(pipeline_ids),
        "pipeline_inventory_complete": inventory_complete,
        "pipeline_sources_included": ["project", "parent_pipeline"],
        "pages_fetched": pages_fetched,
        "has_more": has_more,
        "availability_reason": reason,
    }, updated=datetime.now(timezone.utc).isoformat())
    return records, marker or IngestedRecord(
        "gitlab_pipeline_sync", project_id, "GitLab CI pipeline inventory", None,
        {
            "source": "gitlab_ci", "status": "unavailable", "pipeline_ids": [], "pipelines_seen": 0,
            "pipeline_inventory_complete": False, "pipeline_sources_included": ["project", "parent_pipeline"],
            "availability_reason": "GitLab CI pipeline inventory could not be recorded.",
        },
    )


def _gitlab_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    base = _custom_url(credentials.get("base_url", "https://gitlab.com"), provider="GitLab", allowed_suffixes=("gitlab.com",))
    project_id = resource.external_id
    if not re.fullmatch(r"\d+", project_id):
        raise ConnectorError("invalid_source_resource", "The selected GitLab project identifier is invalid.")
    headers = {"PRIVATE-TOKEN": credentials.get("personal_access_token", "")}
    project_url = f"{base}/api/v4/projects/{project_id}"
    work_items, work_item_sync = _gitlab_work_item_records(client, project_url, project_id, headers)
    milestones, milestone_sync = _gitlab_milestone_records(client, project_url, project_id, headers)
    deployment_environments, deployment_environment_sync = _gitlab_deployment_environment_records(
        client, project_url, project_id, headers
    )
    deployments, deployment_sync = _gitlab_deployment_records(client, project_url, project_id, headers)
    pipelines, pipeline_sync = _gitlab_pipeline_records(client, project_url, project_id, headers)
    merge_requests, merge_request_sync = _gitlab_merge_request_records(client, project_url, project_id, headers)
    records: list[IngestedRecord] = []
    records.extend(work_items)
    records.extend(milestones)
    records.extend(deployment_environments)
    records.extend(deployments)
    records.extend(pipelines)
    records.extend(merge_requests)
    records.append(work_item_sync)
    records.append(milestone_sync)
    records.append(deployment_environment_sync)
    records.append(deployment_sync)
    records.append(pipeline_sync)
    records.append(merge_request_sync)
    return records[:MAX_GITLAB_ISSUES_PER_PROJECT + MAX_GITLAB_PIPELINES_PER_PROJECT + MAX_GITLAB_MILESTONES_PER_PROJECT + MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT + MAX_GITLAB_DEPLOYMENTS_PER_PROJECT + MAX_GITLAB_MERGE_REQUESTS_PER_PROJECT + 6]


def _jenkins_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    base = _custom_url(credentials.get("base_url", ""), provider="Jenkins")
    parsed_job = urlparse(resource.url or "")
    parsed_base = urlparse(base)
    if parsed_job.hostname != parsed_base.hostname or parsed_job.scheme != parsed_base.scheme or parsed_job.username or parsed_job.password:
        raise ConnectorError("invalid_source_resource", "The selected Jenkins job does not belong to the verified server.")
    job_path = parsed_job.path.rstrip("/")
    data = _json(client, "GET", f"{base}{job_path}/api/json", auth=_basic(credentials.get("username", ""), credentials.get("api_token", "")), params={"tree": "name,url,builds[number,result,timestamp,duration,url]{0,100}"})
    return [record for build in data.get("builds", [])[:MAX_RECORDS_PER_RESOURCE] if (record := _record("pipeline_run", f"{resource.external_id}#{build.get('number', '')}", f"{data.get('name', resource.name)} #{build.get('number', '')}", {
        "source": "jenkins", "status": build.get("result"), "duration_ms": build.get("duration"),
    }, build.get("url"), _slack_timestamp(float(build.get("timestamp", 0)) / 1000), _slack_timestamp(float(build.get("timestamp", 0)) / 1000))) is not None]


def _circleci_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    slug = resource.external_id
    if not re.fullmatch(r"(?:gh|bb)/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", slug):
        raise ConnectorError("invalid_source_resource", "The selected CircleCI project slug is invalid.")
    data = _json(client, "GET", f"https://circleci.com/api/v2/project/{quote(slug, safe='/')}/pipeline", headers={"Circle-Token": credentials.get("personal_access_token", "")}, params={"limit": MAX_RECORDS_PER_RESOURCE})
    records: list[IngestedRecord] = []
    for item in (data.get("items", []) if isinstance(data, dict) else [])[:MAX_RECORDS_PER_RESOURCE]:
        trigger = item.get("trigger") if isinstance(item.get("trigger"), dict) else {}
        record = _record("pipeline_run", item.get("id"), f"Pipeline {item.get('number', '')}", {
            "source": "circleci",
            "state": item.get("state"),
            "number": item.get("number"),
            "event": _text(trigger.get("type") or "", 80) or None,
        }, None, (item.get("created_at") or None), (item.get("created_at") or None))
        if record is not None:
            records.append(record)
    return records


def _argocd_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    base = _custom_url(credentials.get("base_url", ""), provider="Argo CD")
    name = resource.external_id
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise ConnectorError("invalid_source_resource", "The selected Argo CD application identifier is invalid.")
    data = _json(client, "GET", f"{base}/api/v1/applications/{quote(name, safe='')}", headers=_bearer(credentials.get("auth_token", "")))
    spec = data.get("spec", {}) if isinstance(data, dict) else {}
    destination = spec.get("destination", {}) if isinstance(spec, dict) else {}
    destination = destination if isinstance(destination, dict) else {}
    cluster_name = _text(destination.get("name"), 255).strip()
    destination_server = _text(destination.get("server"), 2048).strip()
    try:
        server_host = urlparse(destination_server).hostname if destination_server else None
    except ValueError:
        server_host = None
    destination_cluster = cluster_name or (server_host or "")
    destination_namespace = _text(destination.get("namespace"), 255).strip()
    status = data.get("status", {}) if isinstance(data, dict) else {}
    status = status if isinstance(status, dict) else {}
    sync = status.get("sync") if isinstance(status.get("sync"), dict) else {}
    health = status.get("health") if isinstance(status.get("health"), dict) else {}
    records = [IngestedRecord("deployment", name, name, None, {
        "source": "argocd", "sync_status": sync.get("status"), "health_status": health.get("status"),
        "revision": sync.get("revision"),
        "destination_cluster": destination_cluster or None,
        "destination_namespace": destination_namespace or None,
    })]

    raw_history = status.get("history")
    history = raw_history if isinstance(raw_history, list) else []
    history_inventory_complete = isinstance(raw_history, list) and len(history) <= MAX_ARGOCD_DEPLOYMENT_HISTORY_PER_APPLICATION
    event_ids: list[str] = []
    seen_history_ids: set[int] = set()
    for item in history[:MAX_ARGOCD_DEPLOYMENT_HISTORY_PER_APPLICATION]:
        if not isinstance(item, dict):
            history_inventory_complete = False
            continue
        history_id = item.get("id")
        if isinstance(history_id, bool) or not isinstance(history_id, int) or history_id < 0 or history_id in seen_history_ids:
            history_inventory_complete = False
            continue
        deployed_at = _date_with_timezone(item.get("deployedAt"))
        deploy_started_at = _date_with_timezone(item.get("deployStartedAt"))
        if deployed_at is None:
            history_inventory_complete = False
            continue
        seen_history_ids.add(history_id)
        event_id = hashlib.sha256(f"{name}\0{history_id}".encode("utf-8")).hexdigest()
        revision = _text(item.get("revision"), 160).strip() if isinstance(item.get("revision"), str) else ""
        event = _record(
            "argocd_deployment_event",
            event_id,
            f"{name} · sync {history_id}",
            {
                "source": "argocd",
                "application": name,
                "history_id": history_id,
                "revision": revision or None,
                "deploy_started_at": deploy_started_at.isoformat() if deploy_started_at else None,
                "deployed_at": deployed_at.isoformat(),
            },
            created=(deploy_started_at or deployed_at).isoformat(),
            updated=deployed_at.isoformat(),
        )
        if event is None:
            history_inventory_complete = False
            continue
        event_ids.append(event.external_id)
        records.append(event)

    observed_at = datetime.now(timezone.utc)
    history_sync = _record(
        "argocd_deployment_history_sync",
        name,
        f"Argo CD deployment history for {name}",
        {
            "source": "argocd",
            "application": name,
            "inventory_complete": history_inventory_complete,
            "event_ids": event_ids,
            "history_entries_seen": len(history) if isinstance(raw_history, list) else 0,
            "history_entries_recorded": len(event_ids),
        },
        created=observed_at.isoformat(),
        updated=observed_at.isoformat(),
    )
    if history_sync is not None:
        records.append(history_sync)
    return records


def _prometheus_history_record_set(
    resource_id: str,
    metric: str,
    response: Any,
    service_label_key: str,
    threshold: float,
    mapping_fingerprint: str,
    start_epoch: int,
    end_epoch: int,
    current_series_ids: set[str],
    *,
    unavailable: bool = False,
) -> tuple[list[IngestedRecord], IngestedRecord]:
    start_at = datetime.fromtimestamp(start_epoch, tz=timezone.utc)
    end_at = datetime.fromtimestamp(end_epoch, tz=timezone.utc)
    history_records: list[IngestedRecord] = []
    reason_code = "query_failed" if unavailable else "invalid_or_incomplete_range"
    result: Any = None
    if not unavailable and isinstance(response, dict):
        data = response.get("data")
        if response.get("status") == "success" and isinstance(data, dict) and data.get("resultType") == "matrix":
            result = data.get("result")

    series_payloads: list[tuple[str, str, dict[str, Any]]] = []
    history_complete = isinstance(result, list) and 0 < len(result) <= PROMETHEUS_HISTORY_MAX_SERIES
    seen_service_ids: set[str] = set()
    value_limit = prometheus_availability_value_limit(metric)
    if value_limit is None:
        history_complete = False
    if history_complete and value_limit is not None:
        for item in result:
            if not isinstance(item, dict):
                history_complete = False
                break
            labels = item.get("metric")
            values = item.get("values")
            if (
                not isinstance(labels, dict)
                or len(labels) > 100
                or any(not isinstance(key, str) or not isinstance(value, str) or len(key) > 128 or len(value) > 1024 for key, value in labels.items())
                or not isinstance(values, list)
                or len(values) != PROMETHEUS_HISTORY_EXPECTED_SAMPLES
            ):
                history_complete = False
                break
            service_identity = prometheus_service_identity(labels, service_label_key)
            if not service_identity or service_identity in seen_service_ids:
                history_complete = False
                break
            seen_service_ids.add(service_identity)
            series_id = hashlib.sha256(json.dumps(labels, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")).hexdigest()
            timestamps: list[float] = []
            sample_values: list[float] = []
            for index, sample in enumerate(values):
                if not isinstance(sample, list) or len(sample) != 2:
                    history_complete = False
                    break
                raw_timestamp, raw_value = sample
                if isinstance(raw_timestamp, bool) or not isinstance(raw_timestamp, (int, float)) or not math.isfinite(float(raw_timestamp)):
                    history_complete = False
                    break
                timestamp = float(raw_timestamp)
                expected_timestamp = start_epoch + index * PROMETHEUS_HISTORY_STEP_SECONDS
                if abs(timestamp - expected_timestamp) > 0.01:
                    history_complete = False
                    break
                if isinstance(raw_value, bool) or not isinstance(raw_value, (str, int, float)):
                    history_complete = False
                    break
                try:
                    value = float(raw_value)
                except (TypeError, ValueError):
                    history_complete = False
                    break
                if not math.isfinite(value) or not 0 <= value <= value_limit:
                    history_complete = False
                    break
                timestamps.append(timestamp)
                sample_values.append(value)
            if not history_complete:
                break

            outages: list[dict[str, Any]] = []
            active: dict[str, Any] | None = None
            for index, value in enumerate(sample_values):
                is_outage = value < threshold
                if active is None and is_outage:
                    onset_observed = index > 0 and sample_values[index - 1] >= threshold
                    active = {
                        "first_failed_index": index,
                        "onset_observed": onset_observed,
                        "failure_started_at": (
                            (timestamps[index - 1] + timestamps[index]) / 2 if onset_observed else None
                        ),
                    }
                elif active is not None and not is_outage:
                    first_failed_index = int(active["first_failed_index"])
                    recovery_at = (timestamps[index - 1] + timestamps[index]) / 2
                    failure_started_at = active["failure_started_at"]
                    onset_observed = bool(active["onset_observed"])
                    outages.append({
                        "failure_started_at": datetime.fromtimestamp(failure_started_at, tz=timezone.utc).isoformat() if onset_observed else None,
                        "failure_first_observed_at": datetime.fromtimestamp(timestamps[first_failed_index], tz=timezone.utc).isoformat(),
                        "recovery_at": datetime.fromtimestamp(recovery_at, tz=timezone.utc).isoformat(),
                        "recovery_first_observed_at": datetime.fromtimestamp(timestamps[index], tz=timezone.utc).isoformat(),
                        "recovery_duration_seconds": round(recovery_at - failure_started_at, 3) if onset_observed else None,
                        "onset_observed": onset_observed,
                        "recovery_observed": True,
                        "left_censored": not onset_observed,
                        "right_censored": False,
                    })
                    active = None
            if active is not None:
                first_failed_index = int(active["first_failed_index"])
                onset_observed = bool(active["onset_observed"])
                failure_started_at = active["failure_started_at"]
                outages.append({
                    "failure_started_at": datetime.fromtimestamp(failure_started_at, tz=timezone.utc).isoformat() if onset_observed else None,
                    "failure_first_observed_at": datetime.fromtimestamp(timestamps[first_failed_index], tz=timezone.utc).isoformat(),
                    "recovery_at": None,
                    "recovery_first_observed_at": None,
                    "recovery_duration_seconds": None,
                    "onset_observed": onset_observed,
                    "recovery_observed": False,
                    "left_censored": not onset_observed,
                    "right_censored": True,
                })
            series_payloads.append((series_id, service_identity, {
                "source": "prometheus",
                "metric_name": metric,
                "series_id": series_id,
                "service_label_key": service_label_key,
                "service_identity": service_identity,
                "mapping_fingerprint": mapping_fingerprint,
                "window_start_at": start_at.isoformat(),
                "window_end_at": end_at.isoformat(),
                "window_seconds": PROMETHEUS_HISTORY_WINDOW_SECONDS,
                "sample_step_seconds": PROMETHEUS_HISTORY_STEP_SECONDS,
                "samples_seen": len(sample_values),
                "outage_operator": "lt",
                "outage_threshold": threshold,
                "outages": outages,
            }))

    range_series_ids = {series_id for series_id, _, _ in series_payloads}
    if history_complete and not current_series_ids.issubset(range_series_ids):
        history_complete = False
        reason_code = "current_series_missing_from_range"
    if not history_complete:
        series_payloads = []

    for series_id, _, payload in series_payloads:
        record = _record(
            "monitoring_metric_history", f"{metric}:{series_id}", metric, payload,
            created=start_at.isoformat(), updated=end_at.isoformat(),
        )
        if record is None:
            history_complete = False
            series_payloads = []
            history_records = []
            break
        history_records.append(record)

    if not history_complete:
        history_records = []
        series_ids: list[str] = []
        status = "unavailable" if unavailable else "incomplete"
    else:
        series_ids = [record.external_id for record in history_records]
        status = "completed"
        reason_code = ""
    marker = _record("prometheus_history_sync", resource_id, metric, {
        "source": "prometheus",
        "status": status,
        "metric_name": metric,
        "service_label_key": service_label_key,
        "mapping_fingerprint": mapping_fingerprint,
        "window_start_at": start_at.isoformat(),
        "window_end_at": end_at.isoformat(),
        "window_seconds": PROMETHEUS_HISTORY_WINDOW_SECONDS,
        "sample_step_seconds": PROMETHEUS_HISTORY_STEP_SECONDS,
        "expected_samples_per_series": PROMETHEUS_HISTORY_EXPECTED_SAMPLES,
        "series_ids": series_ids,
        "series_seen": len(result) if isinstance(result, list) else 0,
        "history_complete": history_complete,
        "outages_seen": sum(len(payload.get("outages", [])) for _, _, payload in series_payloads) if history_complete else 0,
        **({"reason_code": reason_code} if reason_code else {}),
    }, created=end_at.isoformat(), updated=end_at.isoformat())
    assert marker is not None
    return history_records, marker


def _prometheus_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    metric = resource.external_id
    if not re.fullmatch(r"[A-Za-z_:][A-Za-z0-9_:]*", metric):
        raise ConnectorError("invalid_source_resource", "The selected Prometheus metric identifier is invalid.")
    metadata = getattr(resource, "metadata_json", None)
    raw_service_label_key = metadata.get(PROMETHEUS_SERVICE_LABEL_METADATA_KEY) if isinstance(metadata, dict) else None
    service_label_key = None
    if raw_service_label_key is not None:
        try:
            service_label_key = clean_prometheus_service_label_key(raw_service_label_key) or None
        except ValueError as error:
            raise ConnectorError("invalid_source_resource", "The configured Prometheus service label is invalid.") from error
    outage_threshold, outage_threshold_error = configured_prometheus_outage_threshold(metadata, metric)
    if outage_threshold_error:
        raise ConnectorError("invalid_source_resource", "The configured Prometheus outage threshold is invalid.")
    query_mapping, query_mapping_error = configured_prometheus_query_mapping(metadata, metric)
    if query_mapping_error:
        raise ConnectorError("invalid_source_resource", "The configured Prometheus query identity mapping is invalid.")
    query_mapping_fingerprint = (
        prometheus_query_mapping_fingerprint(metric, metadata) if query_mapping is not None else None
    )
    utilization_target_percent, utilization_target_error = configured_prometheus_utilization_target_percent(metadata, metric)
    if utilization_target_error:
        raise ConnectorError("invalid_source_resource", "The configured Prometheus utilization target is invalid.")
    utilization_mapping_fingerprint = (
        prometheus_utilization_mapping_fingerprint(metric, metadata)
        if utilization_target_percent is not None else None
    )
    throughput_unit, throughput_unit_error = configured_prometheus_throughput_unit(metadata, metric)
    if throughput_unit_error or (throughput_unit is not None and not service_label_key):
        raise ConnectorError("invalid_source_resource", "The configured Prometheus throughput source is invalid or lacks its service label.")
    base = _prometheus_private_url(credentials.get("base_url", ""))
    headers: dict[str, str] = {}
    response = _json(client, "GET", f"{base}/api/v1/query", headers=headers, params={"query": metric})
    values = response.get("data", {}).get("result", []) if isinstance(response, dict) else []
    if not isinstance(values, list):
        values = []
        inventory_complete = False
    else:
        inventory_complete = len(values) <= MAX_RECORDS_PER_RESOURCE
    records = []
    sample_ids: list[str] = []
    observed_at = datetime.now(timezone.utc)
    for index, item in enumerate(values[:MAX_RECORDS_PER_RESOURCE]):
        if not isinstance(item, dict):
            inventory_complete = False
            continue
        sample = item.get("value", [None, None])
        labels = item.get("metric", {})
        if not isinstance(labels, dict):
            labels = {}
            inventory_complete = False
        identity = hashlib.sha256(json.dumps(labels, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")).hexdigest()
        alert_state = str(labels.get("alertstate") or "").strip().casefold()
        if metric.casefold() != "alerts" or alert_state not in {"firing", "pending"}:
            alert_state = ""
        quantile: float | None = None
        try:
            parsed_quantile = float(labels.get("quantile"))
            if math.isfinite(parsed_quantile) and 0 <= parsed_quantile <= 1:
                quantile = parsed_quantile
        except (TypeError, ValueError):
            pass
        external_id = f"{metric}:{identity}"
        query_identity_matches = (
            labels.get(query_mapping["label_key"]) == query_mapping["identity"]
            if query_mapping is not None else None
        )
        record = _record("monitoring_metric", external_id, metric, {
            "source": "prometheus",
            "metric_name": metric,
            "series_id": identity,
            "service_label_key": service_label_key,
            "service_identity": prometheus_service_identity(labels, service_label_key),
            "throughput_unit": throughput_unit,
            "query_identity_matches": query_identity_matches,
            "query_mapping_fingerprint": query_mapping_fingerprint,
            "utilization_mapping_fingerprint": utilization_mapping_fingerprint,
            "alert_state": alert_state or None,
            "quantile": quantile,
            "value": sample[1] if isinstance(sample, list) and len(sample) > 1 else None,
        }, created=_slack_timestamp(sample[0] if isinstance(sample, list) and sample else None), updated=_slack_timestamp(sample[0] if isinstance(sample, list) and sample else None))
        if record:
            records.append(record)
            sample_ids.append(record.external_id)
        else:
            inventory_complete = False
    marker = _record("prometheus_metric_sync", resource.id, metric, {
        "source": "prometheus",
        "status": "completed",
        "metric_name": metric,
        "service_label_key": service_label_key,
        "throughput_unit": throughput_unit,
        "query_mapping_fingerprint": query_mapping_fingerprint,
        "utilization_mapping_fingerprint": utilization_mapping_fingerprint,
        "sample_ids": sample_ids,
        "samples_seen": len(values) if isinstance(values, list) else 0,
        "inventory_complete": inventory_complete,
    }, updated=observed_at.isoformat())
    if marker is not None:
        records.append(marker)
    from app.observability_trends import TREND_STEP_SECONDS, TREND_WINDOW_SECONDS, trend_records
    trend_end = int(observed_at.timestamp() // TREND_STEP_SECONDS * TREND_STEP_SECONDS)
    trend_start = trend_end - TREND_WINDOW_SECONDS
    try:
        trend_response = _json(client, "GET", f"{base}/api/v1/query_range", headers=headers,
            params={"query": metric, "start": str(trend_start), "end": str(trend_end), "step": f"{TREND_STEP_SECONDS}s"})
        records.extend(trend_records(_record, resource.id, metric, trend_response, trend_start, trend_end))
    except ConnectorError:
        records.extend(trend_records(_record, resource.id, metric, None, trend_start, trend_end, unavailable=True))
    if isinstance(metadata, dict) and PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY in metadata:
        mapping_fingerprint = prometheus_history_mapping_fingerprint(metric, metadata)
        range_end = int(observed_at.timestamp() // PROMETHEUS_HISTORY_STEP_SECONDS * PROMETHEUS_HISTORY_STEP_SECONDS)
        range_start = range_end - PROMETHEUS_HISTORY_WINDOW_SECONDS
        range_response = None
        unavailable = outage_threshold is None or service_label_key is None
        if not unavailable:
            try:
                range_response = _json(
                    client,
                    "GET",
                    f"{base}/api/v1/query_range",
                    headers=headers,
                    params={
                        "query": metric,
                        "start": str(range_start),
                        "end": str(range_end),
                        "step": f"{PROMETHEUS_HISTORY_STEP_SECONDS}s",
                    },
                )
            except ConnectorError:
                unavailable = True
        history_records, history_marker = _prometheus_history_record_set(
            resource.id,
            metric,
            range_response,
            service_label_key or "",
            outage_threshold if outage_threshold is not None else 0.0,
            mapping_fingerprint,
            range_start,
            range_end,
            {
                str(record.payload.get("series_id"))
                for record in records
                if record.object_type == "monitoring_metric"
                and isinstance(record.payload, dict)
                and isinstance(record.payload.get("series_id"), str)
            },
            unavailable=unavailable,
        )
        records.extend(history_records)
        records.append(history_marker)
    return records


def _azure_resource_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    subscription = resource.external_id
    if not re.fullmatch(r"[A-Fa-f0-9-]{36}", subscription):
        raise ConnectorError("invalid_source_resource", "The selected Azure subscription identifier is invalid.")
    token = _azure_token(credentials)
    data = _json(client, "GET", f"https://management.azure.com/subscriptions/{quote(subscription, safe='')}/resources", headers=_bearer(token), params={"api-version": "2021-04-01", "$top": MAX_RECORDS_PER_RESOURCE})
    items = data.get("value", []) if isinstance(data, dict) else []
    return [record for item in items[:MAX_RECORDS_PER_RESOURCE] if (record := _record("cloud_resource", item.get("id"), item.get("name"), {
        "source": "azure", "resource_type": item.get("type"), "location": item.get("location"), "provisioning_state": ((item.get("properties") or {}).get("provisioningState")),
    }, None, updated=item.get("changedTime"))) is not None]


def _aws_resource_records(resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    region = credentials.get("region", "us-east-1").strip() or "us-east-1"
    body = json.dumps({"ResourcesPerPage": MAX_RECORDS_PER_RESOURCE}, separators=(",", ":"))
    raw = _aws_signed_request(credentials, "ResourceGroupsTaggingAPI_20170126.GetResources", body, service="resourcegroupstaggingapi", region=region)
    try:
        data = json.loads(raw)
    except ValueError:
        raise ConnectorError("provider_invalid_response", "AWS returned an unexpected resource-list response.") from None
    items = data.get("ResourceTagMappingList", []) if isinstance(data, dict) else []
    return [record for item in items[:MAX_RECORDS_PER_RESOURCE] if (record := _record("cloud_resource", item.get("ResourceARN"), item.get("ResourceARN"), {
        "source": "aws", "tags": item.get("Tags", []), "region": region,
    })) is not None]


def _gcp_resource_records(client: httpx.Client, resource: IntegrationResource, credentials: dict[str, str]) -> list[IngestedRecord]:
    project_id = resource.external_id
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{4,62}", project_id):
        raise ConnectorError("invalid_source_resource", "The selected Google Cloud project identifier is invalid.")
    token = _gcp_token(credentials)
    data = _json(client, "GET", f"https://cloudasset.googleapis.com/v1/projects/{quote(project_id, safe='')}:searchAllResources", headers=_bearer(token), params={"pageSize": MAX_RECORDS_PER_RESOURCE})
    items = data.get("results", []) if isinstance(data, dict) else []
    return [record for item in items[:MAX_RECORDS_PER_RESOURCE] if (record := _record("cloud_resource", item.get("name"), item.get("displayName") or item.get("name"), {
        "source": "gcp", "asset_type": item.get("assetType"), "state": item.get("state"), "location": item.get("location"),
    }, updated=item.get("updateTime"))) is not None]


def _provider_time(value: Any) -> str | None:
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if abs(timestamp) >= 100_000_000_000:
            timestamp /= 1000
        return _slack_timestamp(timestamp)
    if isinstance(value, str):
        if value.strip().isdigit():
            return _provider_time(int(value.strip()))
        parsed = _date(value)
        return parsed.isoformat() if parsed else None
    return None


def _harness_records(
    client: httpx.Client,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    base = _custom_url(
        (connection.settings or {}).get("base_url", "https://app.harness.io"),
        provider="Harness",
        allowed_suffixes=("harness.io",),
    )
    account_id = connection.external_account_id
    project_id = resource.external_id
    org_id = (resource.metadata_json or {}).get("orgIdentifier", "")
    identifier = re.compile(r"[A-Za-z0-9_$-]{1,128}")
    if not identifier.fullmatch(account_id) or not identifier.fullmatch(org_id) or not identifier.fullmatch(project_id):
        raise ConnectorError("invalid_source_resource", "The selected Harness project scope is incomplete or invalid.")

    response = _json(
        client,
        "POST",
        f"{base}/pipeline/api/pipelines/execution/summary",
        headers={"x-api-key": credentials.get("api_key", ""), "Content-Type": "application/json"},
        params={
            "accountIdentifier": account_id,
            "orgIdentifier": org_id,
            "projectIdentifier": project_id,
            "page": 0,
            "size": MAX_RECORDS_PER_RESOURCE,
            "showAllExecutions": "true",
        },
        json={"filterType": "PipelineExecution", "pipelineTags": []},
    )
    data = response.get("data", response) if isinstance(response, dict) else response
    if isinstance(data, list):
        executions = data
    elif isinstance(data, dict):
        executions = next((data[key] for key in ("content", "items", "pipelineExecutionSummary", "executionSummary") if isinstance(data.get(key), list)), [])
    else:
        executions = []

    records: list[IngestedRecord] = []
    for execution in executions[:MAX_RECORDS_PER_RESOURCE]:
        if not isinstance(execution, dict):
            continue
        execution_id = execution.get("planExecutionId") or execution.get("executionId") or execution.get("id")
        pipeline_id = execution.get("pipelineIdentifier") or execution.get("pipelineId")
        pipeline_name = execution.get("pipelineName") or execution.get("name") or pipeline_id or "Harness pipeline"
        started = _provider_time(execution.get("startTs") or execution.get("startTime") or execution.get("startedAt"))
        ended = _provider_time(execution.get("endTs") or execution.get("endTime") or execution.get("endedAt"))
        record = _record("pipeline_run", execution_id, pipeline_name, {
            "source": "harness",
            "pipeline_identifier": pipeline_id,
            "project_identifier": project_id,
            "org_identifier": org_id,
            "status": execution.get("status") or execution.get("executionStatus"),
            "branch": execution.get("branch") or execution.get("branchName"),
            "started_at": started,
            "ended_at": ended,
            "duration_seconds": _elapsed_seconds(started, ended),
        }, execution.get("executionUrl") or execution.get("url"), started, ended or started)
        if record:
            records.append(record)
    return records


def _celonis_process_records(
    client: httpx.Client,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    credentials: dict[str, str],
    token: str,
) -> list[IngestedRecord]:
    metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
    settings = connection.settings if isinstance(connection.settings, dict) else {}
    base = _celonis_base(str(credentials.get("base_url") or settings.get("base_url") or ""))
    saved_base = _celonis_base(str(settings.get("base_url") or ""))
    if base != saved_base:
        raise ConnectorError("invalid_configuration", "The Celonis endpoint differs from the verified connection. Reconnect the integration.")
    model_id = metadata.get("knowledge_model_id")
    record_id = metadata.get("record_id")
    if not isinstance(model_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,255}", model_id):
        raise ConnectorError("invalid_configuration", "The selected Celonis Knowledge Model resource is invalid.")
    if not isinstance(record_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,255}", record_id):
        raise ConnectorError("invalid_configuration", "The selected Celonis process record is invalid.")
    if resource.external_id != f"{model_id}:{record_id}":
        raise ConnectorError("invalid_configuration", "The selected Celonis record does not match its discovered identity.")
    try:
        mapping = clean_process_mapping(metadata.get("_engos_celonis_process_mapping"), metadata.get("fields"))
    except ValueError as error:
        raise ConnectorError("missing_configuration", str(error)) from error

    field_ids = [mapping["case_field_id"], mapping["activity_field_id"], mapping["timestamp_field_id"]]
    endpoint = (
        f"{base}/intelligence/api/knowledge-models/{quote(model_id, safe='')}"
        f"/records/{quote(record_id, safe='')}/data"
    )
    events: list[dict[str, Any]] = []
    inventory_complete = True
    reported_total: int | None = None
    headers = _bearer(token)
    for page in range(MAX_CELONIS_PROCESS_PAGES):
        body = _json(
            client,
            "GET",
            endpoint,
            headers=headers,
            params={"fields": ",".join(field_ids), "page": page, "pageSize": CELONIS_PROCESS_PAGE_SIZE},
        )
        if not isinstance(body, dict):
            raise ConnectorError("provider_invalid_response", "Celonis returned an invalid process-event page.")
        content = body.get("content")
        content = content if isinstance(content, dict) else body
        page_rows = content.get("data")
        page_headers = content.get("headers")
        if not isinstance(page_rows, list) or not isinstance(page_headers, list):
            raise ConnectorError("provider_invalid_response", "Celonis returned an incomplete process-event page.")
        returned_fields = {
            item.get("id") for item in page_headers
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        if not set(field_ids).issubset(returned_fields):
            inventory_complete = False
        response_page = body.get("page")
        if response_page is not None and response_page != page:
            inventory_complete = False
        total = body.get("total")
        if total is None and isinstance(content, dict):
            total = content.get("total")
        if isinstance(total, int) and not isinstance(total, bool) and total >= 0:
            if reported_total is None:
                reported_total = total
            elif reported_total != total:
                inventory_complete = False
        response_page_size = body.get("pageSize")
        if not isinstance(response_page_size, int) or isinstance(response_page_size, bool) or response_page_size <= 0:
            response_page_size = CELONIS_PROCESS_PAGE_SIZE
        if reported_total is not None and reported_total > MAX_CELONIS_PROCESS_EVENTS_PER_RESOURCE:
            inventory_complete = False
        if any(not isinstance(row, dict) for row in page_rows):
            inventory_complete = False
        for row in page_rows:
            if not isinstance(row, dict):
                events.append({})
                continue
            timestamp_text = row.get(mapping["timestamp_field_id"])
            events.append({
                "case": row.get(mapping["case_field_id"]),
                "activity": row.get(mapping["activity_field_id"]),
                "timestamp": _date(timestamp_text),
            })
        if len(events) >= MAX_CELONIS_PROCESS_EVENTS_PER_RESOURCE:
            if reported_total is None or len(events) != reported_total:
                inventory_complete = False
            break
        if reported_total is not None and len(events) >= reported_total:
            break
        if len(page_rows) < response_page_size:
            break
    else:
        inventory_complete = False
    if reported_total is not None and len(events) != reported_total:
        inventory_complete = False

    now = datetime.now(timezone.utc).isoformat()
    summary = aggregate_process_events(
        events,
        mapping,
        inventory_complete=inventory_complete,
        as_of=datetime.fromisoformat(now),
    )
    mapping_fingerprint = process_mapping_fingerprint(mapping)
    cycle_time_comparison = summary["cycle_time_comparison"]
    snapshot = _record(
        "celonis_process_efficiency",
        resource.id,
        resource.name,
        {
            "source": "celonis",
            "knowledge_model_id": model_id,
            "record_id": record_id,
            "mapping_fingerprint": mapping_fingerprint,
            "inventory_complete": summary["inventory_complete"],
            "metric_complete": summary["metric_complete"],
            "event_count": summary["event_count"],
            "completed_case_count": summary["completed_case_count"],
            "incomplete_case_count": summary["incomplete_case_count"],
            "unclassified_case_count": summary["unclassified_case_count"],
            "efficiency_percent": summary["efficiency_percent"],
            "average_cycle_seconds": summary["average_cycle_seconds"],
            "active_seconds_total": summary["active_seconds_total"] if summary["metric_complete"] else None,
            "waiting_seconds_total": summary["waiting_seconds_total"] if summary["metric_complete"] else None,
            "cycle_seconds_total": summary["cycle_seconds_total"] if summary["metric_complete"] else None,
            "cycle_time_comparison": cycle_time_comparison,
            "manual_activity_candidates": summary["manual_activity_candidates"] if summary["metric_complete"] else None,
            "measured_at": now,
        },
        created=now,
        updated=now,
    )
    marker = _record(
        "celonis_process_efficiency_sync",
        resource.id,
        resource.name,
        {
            "source": "celonis",
            "status": "completed",
            "knowledge_model_id": model_id,
            "record_id": record_id,
            "mapping_fingerprint": mapping_fingerprint,
            "inventory_complete": summary["inventory_complete"],
            "metric_complete": summary["metric_complete"],
            "event_count": summary["event_count"],
            "completed_case_count": summary["completed_case_count"],
            "incomplete_case_count": summary["incomplete_case_count"],
            "unclassified_case_count": summary["unclassified_case_count"],
            "cycle_time_comparison": cycle_time_comparison,
            "measured_at": now,
        },
        created=now,
        updated=now,
    )
    return [record for record in (snapshot, marker) if record is not None]


def _posthog_hogql_count(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
    name: str,
    query: str,
) -> int:
    body = _json(
        client,
        "POST",
        f"{base}/api/projects/{project_id}/query/",
        headers=headers,
        json={"query": {"kind": "HogQLQuery", "query": query}, "name": name},
    )
    status = body.get("query_status") if isinstance(body, dict) else None
    if isinstance(body, dict) and body.get("error"):
        raise ConnectorError("provider_invalid_response", "PostHog could not complete the configured aggregate query.")
    if status is not None and (
        not isinstance(status, dict)
        or status.get("error") is True
        or status.get("complete") is not True
    ):
        raise ConnectorError("provider_incomplete_response", "PostHog did not complete the configured aggregate query.")
    results = body.get("results") if isinstance(body, dict) else None
    if not isinstance(results, list) or len(results) != 1:
        raise ConnectorError("provider_incomplete_response", "PostHog returned no single aggregate result for the configured query.")
    row = results[0]
    if isinstance(row, dict):
        values = list(row.values())
    elif isinstance(row, list):
        values = row
    else:
        raise ConnectorError("provider_invalid_response", "PostHog returned an invalid aggregate result.")
    if len(values) != 1:
        raise ConnectorError("provider_invalid_response", "PostHog returned an ambiguous aggregate result.")
    value = values[0]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConnectorError("provider_invalid_response", "PostHog returned an invalid aggregate count.")
    return value


def _posthog_event_user_count(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
    event_name: str,
    *,
    eligible_event: str | None = None,
    result_name: str,
) -> int:
    event_literal = posthog_event_sql_literal(event_name)
    query = (
        "SELECT count(DISTINCT person_id) AS people FROM events "
        f"WHERE event = {event_literal} AND person_id IS NOT NULL "
        f"AND timestamp >= now() - INTERVAL {POSTHOG_ANALYTICS_WINDOW_DAYS} DAY"
    )
    if eligible_event is not None:
        eligible_literal = posthog_event_sql_literal(eligible_event)
        query += (
            " AND person_id IN (SELECT DISTINCT person_id FROM events "
            f"WHERE event = {eligible_literal} AND person_id IS NOT NULL "
            f"AND timestamp >= now() - INTERVAL {POSTHOG_ANALYTICS_WINDOW_DAYS} DAY)"
        )
    return _posthog_hogql_count(client, base, project_id, headers, result_name, query)


def _posthog_content_people_count(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
    event_name: str,
    content_view_event: str,
    content_property_name: str,
    *,
    eligible_content_viewers_only: bool,
    result_name: str,
) -> int:
    event_literal = posthog_event_sql_literal(event_name)
    view_literal = posthog_event_sql_literal(content_view_event)
    property_sql = posthog_content_property_sql_expression(content_property_name)
    view_filter = (
        f"event = {view_literal} AND person_id IS NOT NULL "
        f"AND timestamp >= now() - INTERVAL {POSTHOG_ANALYTICS_WINDOW_DAYS} DAY "
        f"AND timestamp < now() AND {property_sql} IS NOT NULL AND toString({property_sql}) != ''"
    )
    query = (
        "SELECT count(DISTINCT person_id) AS people FROM events "
        f"WHERE event = {event_literal} AND person_id IS NOT NULL "
        f"AND timestamp >= now() - INTERVAL {POSTHOG_ANALYTICS_WINDOW_DAYS} DAY AND timestamp < now()"
    )
    if eligible_content_viewers_only:
        query += f" AND person_id IN (SELECT DISTINCT person_id FROM events WHERE {view_filter})"
    elif event_name == content_view_event:
        query += f" AND {property_sql} IS NOT NULL AND toString({property_sql}) != ''"
    else:
        raise ValueError("Content viewer counts must be scoped to the mapped view event.")
    return _posthog_hogql_count(client, base, project_id, headers, result_name, query)


def _posthog_event_occurrence_count(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
    event_name: str,
    *,
    offset_days: int,
    result_name: str,
) -> int:
    if isinstance(offset_days, bool) or offset_days not in (0, POSTHOG_ANALYTICS_WINDOW_DAYS):
        raise ValueError("Unsupported PostHog comparison-window offset.")
    event_literal = posthog_event_sql_literal(event_name)
    window_start_days = offset_days + POSTHOG_ANALYTICS_WINDOW_DAYS
    query = (
        "SELECT count() AS events FROM events "
        f"WHERE event = {event_literal} "
        f"AND timestamp >= now() - INTERVAL {window_start_days} DAY"
    )
    if offset_days:
        query += f" AND timestamp < now() - INTERVAL {offset_days} DAY"
    else:
        query += " AND timestamp < now()"
    return _posthog_hogql_count(client, base, project_id, headers, result_name, query)


def _posthog_event_property_exists(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
    event_name: str,
    property_name: str,
) -> bool:
    """Verify a content identifier is a discovered event property for the mapped view event."""
    offset = 0
    page_size = 100
    max_pages = 5
    expected_count: int | None = None
    observed = 0
    for _page in range(max_pages):
        body = _json(
            client,
            "GET",
            f"{base}/api/projects/{project_id}/property_definitions/",
            headers=headers,
            params={
                "type": "event",
                "event_names": event_name,
                "filter_by_event_names": "true",
                "search": property_name,
                "limit": page_size,
                "offset": offset,
                "exclude_hidden": "true",
                "exclude_restricted": "true",
            },
        )
        if isinstance(body, list):
            items = body
            count = None
            capped = False
        elif isinstance(body, dict):
            items = body.get("results")
            raw_count = body.get("count")
            count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count >= 0 else None
            capped = body.get("count_is_capped") is True
            if raw_count is not None and count is None:
                raise ConnectorError("provider_incomplete_response", "PostHog returned an incomplete event-property inventory.")
        else:
            raise ConnectorError("provider_invalid_response", "PostHog returned an invalid event-property inventory.")
        if not isinstance(items, list) or len(items) > page_size or capped:
            raise ConnectorError("provider_incomplete_response", "PostHog did not return a complete event-property inventory.")
        if expected_count is None:
            expected_count = count
        elif count is not None and count != expected_count:
            raise ConnectorError("provider_incomplete_response", "PostHog event-property inventory changed during discovery.")
        if any(isinstance(item, dict) and item.get("name") == property_name for item in items):
            return True
        observed += len(items)
        offset += len(items)
        if expected_count is not None and observed >= expected_count:
            break
        if len(items) < page_size:
            if expected_count is not None and observed != expected_count:
                raise ConnectorError("provider_incomplete_response", "PostHog event-property inventory was truncated.")
            break
    else:
        raise ConnectorError("provider_incomplete_response", "PostHog event-property inventory exceeded the supported bound.")
    if expected_count is not None and observed != expected_count:
        raise ConnectorError("provider_incomplete_response", "PostHog event-property inventory was incomplete.")
    return False


def _posthog_feature_flag_counts(
    client: httpx.Client,
    base: str,
    project_id: str,
    headers: dict[str, str],
) -> tuple[dict[str, int], bool]:
    offset = 0
    expected_count: int | None = None
    seen_ids: set[str] = set()
    active_count = 0
    inactive_count = 0
    complete = True
    for _page in range(MAX_POSTHOG_FEATURE_FLAG_PAGES):
        body = _json(
            client,
            "GET",
            f"{base}/api/projects/{project_id}/feature_flags/",
            headers=headers,
            params={"limit": POSTHOG_FEATURE_FLAG_PAGE_SIZE, "offset": offset, "archived": "false"},
        )
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise ConnectorError("provider_invalid_response", "PostHog returned an invalid feature-flag inventory.")
        items = body["results"]
        raw_count = body.get("count")
        if isinstance(raw_count, bool) or not isinstance(raw_count, int) or raw_count < 0:
            complete = False
        elif expected_count is None:
            expected_count = raw_count
        elif expected_count != raw_count:
            complete = False
        if len(items) > POSTHOG_FEATURE_FLAG_PAGE_SIZE:
            complete = False
            break
        for item in items:
            if not isinstance(item, dict):
                complete = False
                continue
            raw_id = item.get("id")
            if isinstance(raw_id, bool) or not isinstance(raw_id, (str, int)) or not str(raw_id):
                complete = False
                continue
            flag_id = str(raw_id)
            if flag_id in seen_ids:
                complete = False
                continue
            seen_ids.add(flag_id)
            if item.get("archived") is not False:
                complete = False
                continue
            deleted = item.get("deleted", False)
            active = item.get("active")
            if not isinstance(deleted, bool) or not isinstance(active, bool):
                complete = False
                continue
            if deleted:
                continue
            if active:
                active_count += 1
            else:
                inactive_count += 1
        offset += len(items)
        if expected_count is not None and offset >= expected_count:
            break
        if len(items) < POSTHOG_FEATURE_FLAG_PAGE_SIZE:
            if expected_count is not None and offset != expected_count:
                complete = False
            break
    else:
        complete = False
    if expected_count is not None and offset != expected_count:
        complete = False
    counts = {
        "total_flags": active_count + inactive_count,
        "active_flags": active_count,
        "inactive_flags": inactive_count,
    }
    return counts, complete


def _posthog_records(
    client: httpx.Client,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    _require(credentials, "access_token" if credentials.get("access_token") else "personal_api_key")
    if resource.resource_type != "posthog_project":
        raise ConnectorError("invalid_source_resource", "The selected PostHog source is not a discovered project.")
    settings = connection.settings if isinstance(connection.settings, dict) else {}
    base = _posthog_base(str(settings.get("base_url") or credentials.get("base_url") or ""))
    credential_base = _posthog_base(str(credentials.get("base_url") or ""))
    project_id = str(settings.get("project_id") or resource.external_id or "")
    if (
        base != credential_base
        or not re.fullmatch(r"[1-9][0-9]{0,17}", project_id)
        or resource.external_id != project_id
        or str(settings.get("project_id") or project_id) != project_id
    ):
        raise ConnectorError("invalid_configuration", "The selected PostHog project differs from the verified connection. Reconnect the integration.")
    metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
    try:
        mapping = clean_posthog_event_mapping(
            metadata.get(POSTHOG_MAPPING_METADATA_KEY),
            metadata.get("event_names"),
            metadata.get("event_property_names"),
        )
    except ValueError as error:
        raise ConnectorError("invalid_source_resource", str(error)) from None
    fingerprint = posthog_mapping_fingerprint(mapping)
    headers = _bearer(credentials.get("access_token") or credentials["personal_api_key"])
    metric_values: dict[str, int] = {}
    query_cache: dict[tuple[str, str | None], int] = {}
    query_plan = (
        ("active_users", "active_event", None, "active users"),
        ("eligible_users", "eligible_event", None, "eligible users"),
        ("adoption_users", "adoption_event", "eligible_event", "adoption users"),
        ("engagement_users", "engagement_event", "eligible_event", "engagement users"),
    )
    for output_key, event_key, cohort_key, name in query_plan:
        event = mapping[event_key]
        cohort = mapping[cohort_key] if cohort_key else None
        if not event or (cohort_key and not cohort):
            continue
        cache_key = (event, cohort)
        if cache_key not in query_cache:
            query_cache[cache_key] = _posthog_event_user_count(
                client, base, project_id, headers, event,
                eligible_event=cohort, result_name=f"EngOS {name} · 30 days",
            )
        metric_values[output_key] = query_cache[cache_key]
    content_event = mapping["content_interaction_event"]
    if content_event:
        for window_name, offset_days in (("current", 0), ("previous", POSTHOG_ANALYTICS_WINDOW_DAYS)):
            output_key = f"content_interactions_{window_name}"
            metric_values[output_key] = _posthog_event_occurrence_count(
                client,
                base,
                project_id,
                headers,
                content_event,
                offset_days=offset_days,
                result_name=f"EngOS content interactions {window_name} {POSTHOG_ANALYTICS_WINDOW_DAYS} days",
            )
    dashboard_event = mapping["dashboard_view_event"]
    if dashboard_event:
        cache_key = (dashboard_event, None)
        if cache_key not in query_cache:
            query_cache[cache_key] = _posthog_event_user_count(
                client,
                base,
                project_id,
                headers,
                dashboard_event,
                result_name="EngOS dashboard identified viewers · 30 days",
            )
        metric_values["dashboard_viewers"] = query_cache[cache_key]
        metric_values["dashboard_views"] = _posthog_event_occurrence_count(
            client,
            base,
            project_id,
            headers,
            dashboard_event,
            offset_days=0,
            result_name="EngOS dashboard views 30 days",
        )
    content_view_event = mapping["content_view_event"]
    content_share_event = mapping["content_share_event"]
    content_property = mapping[POSTHOG_CONTENT_PROPERTY_MAPPING_KEY]
    content_acknowledged = mapping[POSTHOG_CONTENT_PRIVACY_ACK_KEY] is True
    content_mapping_requested = bool(
        content_view_event or content_event or content_share_event or content_property or content_acknowledged
    )
    content_mapping_status = "unmapped" if not content_mapping_requested else "mapping_incomplete"
    content_mapping_ready = bool(
        content_view_event
        and content_event
        and content_share_event
        and content_property
        and content_acknowledged
    )
    if content_mapping_ready:
        try:
            property_exists = _posthog_event_property_exists(
                client,
                base,
                project_id,
                headers,
                str(content_view_event),
                str(content_property),
            )
        except ConnectorError as error:
            content_mapping_status = "permission_unavailable" if error.code == "invalid_credentials" else "property_validation_unavailable"
        else:
            if not property_exists:
                content_mapping_status = "property_not_found_on_view_event"
            else:
                content_view_sql = posthog_event_sql_literal(str(content_view_event))
                content_property_sql = posthog_content_property_sql_expression(str(content_property))
                eligible_content_view_filter = (
                    f"event = {content_view_sql} "
                    f"AND timestamp >= now() - INTERVAL {POSTHOG_ANALYTICS_WINDOW_DAYS} DAY "
                    f"AND timestamp < now() "
                    f"AND {content_property_sql} IS NOT NULL "
                    f"AND toString({content_property_sql}) != ''"
                )
                content_aggregates: dict[str, int] = {}
                try:
                    content_aggregates["content_views"] = _posthog_hogql_count(
                        client,
                        base,
                        project_id,
                        headers,
                        "EngOS content views with ID 30 days",
                        f"SELECT count() AS views FROM events WHERE {eligible_content_view_filter}",
                    )
                    content_aggregates["content_posts"] = _posthog_hogql_count(
                        client,
                        base,
                        project_id,
                        headers,
                        "EngOS distinct viewed content items 30 days",
                        f"SELECT count(DISTINCT {content_property_sql}) AS posts FROM events WHERE {eligible_content_view_filter}",
                    )
                    content_aggregates["content_viewers"] = _posthog_content_people_count(
                        client,
                        base,
                        project_id,
                        headers,
                        str(content_view_event),
                        str(content_view_event),
                        str(content_property),
                        eligible_content_viewers_only=False,
                        result_name="EngOS content viewers · 30 days",
                    )
                    content_aggregates["content_interactors"] = _posthog_content_people_count(
                        client,
                        base,
                        project_id,
                        headers,
                        str(content_event),
                        str(content_view_event),
                        str(content_property),
                        eligible_content_viewers_only=True,
                        result_name="EngOS content interactors among viewers · 30 days",
                    )
                    content_aggregates["content_sharers"] = _posthog_content_people_count(
                        client,
                        base,
                        project_id,
                        headers,
                        str(content_share_event),
                        str(content_view_event),
                        str(content_property),
                        eligible_content_viewers_only=True,
                        result_name="EngOS content sharers among viewers · 30 days",
                    )
                except ConnectorError as error:
                    content_mapping_status = "aggregate_unavailable" if error.code != "invalid_credentials" else "permission_unavailable"
                else:
                    metric_values.update(content_aggregates)
                    content_mapping_status = "complete"
    mapped_fields = {
        output_key: output_key in metric_values
        for output_key, _event_key, _cohort_key, _name in query_plan
    }
    mapped_fields["content_interactions_current"] = bool(content_event) and "content_interactions_current" in metric_values
    mapped_fields["content_interactions_previous"] = bool(content_event) and "content_interactions_previous" in metric_values
    mapped_fields["dashboard_viewers"] = bool(dashboard_event) and "dashboard_viewers" in metric_values
    mapped_fields["dashboard_views"] = bool(dashboard_event) and "dashboard_views" in metric_values
    mapped_fields["content_interaction"] = content_mapping_status == "complete" and all(
        key in metric_values for key in (
            "content_views", "content_posts", "content_viewers", "content_interactors", "content_sharers",
        )
    )
    for key in ("content_views", "content_posts", "content_viewers", "content_interactors", "content_sharers"):
        mapped_fields[key] = mapped_fields["content_interaction"]
    configured_fields = [
        output_key for output_key, event_key, cohort_key, _name in query_plan
        if mapping[event_key] and (cohort_key is None or mapping[cohort_key])
    ]
    if content_event:
        configured_fields.extend(("content_interactions_current", "content_interactions_previous"))
    if dashboard_event:
        configured_fields.extend(("dashboard_viewers", "dashboard_views"))
    if content_mapping_status == "complete":
        configured_fields.extend(("content_views", "content_posts", "content_viewers", "content_interactors", "content_sharers"))
    analytics_complete = bool(configured_fields) and all(mapped_fields.get(key) is True for key in configured_fields)
    measured_at = datetime.now(timezone.utc).isoformat()

    flag_counts = {"total_flags": 0, "active_flags": 0, "inactive_flags": 0}
    flags_complete = False
    flags_status = "unavailable"
    try:
        flag_counts, flags_complete = _posthog_feature_flag_counts(client, base, project_id, headers)
        flags_status = "complete" if flags_complete else "incomplete"
    except ConnectorError as error:
        flags_status = "permission_unavailable" if error.code == "invalid_credentials" else "unavailable"

    analytics_payload = {
        "source": "posthog",
        "project_id": project_id,
        "mapping_fingerprint": fingerprint,
        "window_days": POSTHOG_ANALYTICS_WINDOW_DAYS,
        "mapped_fields": mapped_fields,
        "analytics_complete": analytics_complete,
        "content_mapping_status": content_mapping_status,
        "counts": metric_values,
        "measured_at": measured_at,
    }
    flags_payload = {
        "source": "posthog",
        "project_id": project_id,
        "inventory_complete": flags_complete,
        "inventory_status": flags_status,
        **flag_counts,
        "measured_at": measured_at,
    }
    sync_payload = {
        "source": "posthog",
        "status": "completed",
        "project_id": project_id,
        "mapping_fingerprint": fingerprint,
        "event_inventory_complete": metadata.get("event_inventory_complete") is True,
        "analytics_complete": analytics_complete,
        "mapped_fields": analytics_payload["mapped_fields"],
        "content_mapping_status": content_mapping_status,
        "feature_flag_inventory_complete": flags_complete,
        "feature_flag_inventory_status": flags_status,
        "measured_at": measured_at,
    }
    records = (
        _record("posthog_product_analytics", resource.id, "PostHog product analytics aggregate", analytics_payload, created=measured_at, updated=measured_at),
        _record("posthog_feature_flags", resource.id, "PostHog feature-flag inventory aggregate", flags_payload, created=measured_at, updated=measured_at),
        _record("posthog_sync", resource.id, "PostHog aggregate sync", sync_payload, created=measured_at, updated=measured_at),
    )
    return [record for record in records if record is not None]


def _surveymonkey_feedback_records(
    client: httpx.Client,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    _require(credentials, "access_token")
    if resource.resource_type != "surveymonkey_survey":
        raise ConnectorError("invalid_source_resource", "The selected SurveyMonkey source is not a discovered survey.")
    settings = connection.settings if isinstance(connection.settings, dict) else {}
    base = _surveymonkey_base(str(settings.get("base_url") or credentials.get("base_url") or ""))
    credential_base = _surveymonkey_base(str(credentials.get("base_url") or ""))
    survey_id = str(resource.external_id or "")
    if base != credential_base or not re.fullmatch(r"[0-9]{1,20}", survey_id):
        raise ConnectorError("invalid_configuration", "The SurveyMonkey region or selected survey differs from the verified connection. Reconnect the integration.")

    metadata = resource.metadata_json if isinstance(resource.metadata_json, dict) else {}
    raw_mapping = metadata.get(SURVEYMONKEY_MAPPING_METADATA_KEY)
    if not isinstance(raw_mapping, dict):
        return []
    try:
        mapping = clean_surveymonkey_feedback_mapping(raw_mapping, metadata.get(SURVEYMONKEY_RATING_QUESTIONS_KEY))
    except ValueError as error:
        raise ConnectorError("invalid_configuration", "The SurveyMonkey rating mapping is no longer valid. Reopen onboarding and map the current question again.") from error
    if mapping is None:
        return []

    headers = {**_bearer(credentials["access_token"].strip()), "Accept": "application/json"}
    current_details = _json(client, "GET", f"{base}/v3/surveys/{survey_id}/details", headers=headers)
    current_questions = discover_numeric_rating_questions(current_details)
    try:
        current_mapping = clean_surveymonkey_feedback_mapping(
            {"page_id": mapping["page_id"], "question_id": mapping["question_id"], "privacy_acknowledged": True},
            current_questions,
        )
    except ValueError as error:
        raise ConnectorError("invalid_configuration", "The mapped SurveyMonkey question or numeric scale changed. Reopen onboarding and confirm the current scale.") from error
    if current_mapping is None or surveymonkey_mapping_fingerprint(current_mapping) != surveymonkey_mapping_fingerprint(mapping):
        raise ConnectorError("invalid_configuration", "The mapped SurveyMonkey question or numeric scale changed. Reopen onboarding and confirm the current scale.")

    measured_at = datetime.now(timezone.utc)
    window_start = measured_at - timedelta(days=SURVEYMONKEY_FEEDBACK_WINDOW_DAYS)
    rollups = _json(
        client,
        "GET",
        f"{base}/v3/surveys/{survey_id}/rollups",
        headers=headers,
        params={
            "start_created_at": window_start.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "end_created_at": measured_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "status": "completed",
        },
    )
    try:
        aggregates = aggregate_surveymonkey_rating_rollup(
            rollups,
            question_id=mapping["question_id"],
            choice_values=mapping["choice_values"],
        )
    except ValueError as error:
        raise ConnectorError("provider_invalid_response", str(error)) from error

    payload = {
        "source": "surveymonkey",
        "survey_id": survey_id,
        "page_id": mapping["page_id"],
        "question_id": mapping["question_id"],
        "mapping_fingerprint": surveymonkey_mapping_fingerprint(mapping),
        "window_days": SURVEYMONKEY_FEEDBACK_WINDOW_DAYS,
        "window_start": window_start.isoformat(),
        "window_end": measured_at.isoformat(),
        "measured_at": measured_at.isoformat(),
        "rating_min": mapping["min_value"],
        "rating_max": mapping["max_value"],
        "privacy_acknowledged": mapping["privacy_acknowledged"],
        "aggregate_complete": True,
        **aggregates,
    }
    record = _record(
        "surveymonkey_feedback",
        resource.id,
        "SurveyMonkey numeric feedback aggregate",
        payload,
        created=measured_at,
        updated=measured_at,
    )
    return [record] if record is not None else []


def _bamboohr_workforce_records(
    client: httpx.Client,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    """Read a bounded BambooHR roster and persist only organization-wide counts."""
    _require(credentials, "company_domain", "access_token" if credentials.get("access_token") else "api_key")
    if resource.resource_type != "bamboohr_employee_roster" or resource.external_id != "employee":
        raise ConnectorError("invalid_source_resource", "The selected BambooHR source is not the discovered employee roster.")
    try:
        company_domain = clean_bamboohr_company_domain(credentials.get("company_domain"))
        settings = connection.settings if isinstance(connection.settings, dict) else {}
        configured_domain = clean_bamboohr_company_domain(settings.get("company_domain"))
    except ValueError as error:
        raise ConnectorError("invalid_configuration", str(error)) from None
    if company_domain != configured_domain:
        raise ConnectorError("invalid_configuration", "The BambooHR company differs from the verified connection. Reconnect the integration.")

    base = _bamboohr_base(company_domain)
    if credentials.get("access_token"):
        auth = None
        headers = {"Accept": "application/json", **_bearer(credentials["access_token"].strip())}
    else:
        auth = _basic(credentials["api_key"].strip(), "x")
        headers = {"Accept": "application/json"}
    measured_at = datetime.now(timezone.utc).isoformat()
    rows: list[dict[str, Any]] = []
    expected_total: int | None = None
    expected_pages: int | None = None
    pagination_complete = True
    pages_fetched = 0

    for page in range(1, BAMBOOHR_WORKFORCE_MAX_PAGES + 1):
        body = _json(
            client,
            "POST",
            f"{base}/api/v2/datasets/employee/data",
            auth=auth,
            headers=headers,
            json={
                "fields": list(BAMBOOHR_WORKFORCE_FIELDS),
                "page": page,
                "pageSize": BAMBOOHR_WORKFORCE_PAGE_SIZE,
            },
        )
        page_rows = body.get("data") if isinstance(body, dict) else None
        meta = body.get("meta") if isinstance(body, dict) else None
        if not isinstance(page_rows, list) or len(page_rows) > BAMBOOHR_WORKFORCE_PAGE_SIZE or not isinstance(meta, dict):
            raise ConnectorError("provider_invalid_response", "BambooHR returned an invalid employee-roster page.")
        current_page = meta.get("page")
        page_size = meta.get("pageSize")
        total_items = meta.get("totalItems")
        total_pages = meta.get("totalPages")
        if (
            isinstance(current_page, bool)
            or not isinstance(current_page, int)
            or current_page != page
            or isinstance(page_size, bool)
            or not isinstance(page_size, int)
            or page_size != BAMBOOHR_WORKFORCE_PAGE_SIZE
            or isinstance(total_items, bool)
            or not isinstance(total_items, int)
            or total_items < 0
            or isinstance(total_pages, bool)
            or not isinstance(total_pages, int)
            or total_pages < 0
        ):
            raise ConnectorError("provider_invalid_response", "BambooHR returned invalid employee-roster pagination metadata.")
        calculated_pages = math.ceil(total_items / BAMBOOHR_WORKFORCE_PAGE_SIZE)
        if total_pages != calculated_pages:
            pagination_complete = False
        if expected_total is None:
            expected_total = total_items
            expected_pages = total_pages
            if expected_total > BAMBOOHR_WORKFORCE_MAX_EMPLOYEES or expected_pages > BAMBOOHR_WORKFORCE_MAX_PAGES:
                pagination_complete = False
        elif total_items != expected_total or total_pages != expected_pages:
            pagination_complete = False
        expected_page_rows = max(0, min(BAMBOOHR_WORKFORCE_PAGE_SIZE, (expected_total or 0) - ((page - 1) * BAMBOOHR_WORKFORCE_PAGE_SIZE)))
        if len(page_rows) != expected_page_rows:
            pagination_complete = False
        normalized_page_rows = [item for item in page_rows if isinstance(item, dict)]
        if len(normalized_page_rows) != len(page_rows):
            pagination_complete = False
        rows.extend(normalized_page_rows)
        pages_fetched += 1
        if page >= (expected_pages or 0):
            break
        if page == BAMBOOHR_WORKFORCE_MAX_PAGES:
            pagination_complete = False

    if expected_total is None or expected_pages is None:
        raise ConnectorError("provider_invalid_response", "BambooHR did not return employee-roster pagination metadata.")
    expected_fetches = max(1, min(expected_pages, BAMBOOHR_WORKFORCE_MAX_PAGES))
    if pages_fetched != expected_fetches:
        pagination_complete = False
    summary = aggregate_employee_roster(rows, expected_total=expected_total)
    inventory_complete = summary["inventory_complete"] is True and pagination_complete
    status = "completed" if inventory_complete else "partial"
    snapshot_payload = {
        "source": "bamboohr",
        "company_domain": company_domain,
        "status": status,
        "measured_at": measured_at,
        **summary,
        "inventory_complete": inventory_complete,
    }
    marker_payload = {
        "source": "bamboohr",
        "company_domain": company_domain,
        "dataset": "employee",
        "status": status,
        "measured_at": measured_at,
        "inventory_complete": inventory_complete,
        "page_size": BAMBOOHR_WORKFORCE_PAGE_SIZE,
        "page_count": pages_fetched,
        "source_page_count": expected_pages,
        "pagination_complete": pagination_complete,
        "source_total_items": expected_total,
    }
    records = (
        _record(BAMBOOHR_WORKFORCE_SNAPSHOT, resource.id, "BambooHR workforce aggregate", snapshot_payload, created=measured_at, updated=measured_at),
        _record(BAMBOOHR_WORKFORCE_SYNC, resource.id, "BambooHR workforce sync", marker_payload, created=measured_at, updated=measured_at),
    )
    return [record for record in records if record is not None]


def _sonarqube_records(
    client: httpx.Client,
    connection: IntegrationConnection,
    resource: IntegrationResource,
    credentials: dict[str, str],
) -> list[IngestedRecord]:
    """Read one selected project's latest measures without retaining code or issue detail."""
    _require(credentials, "api_token")
    settings = connection.settings if isinstance(connection.settings, dict) else {}
    base = _custom_url(
        str(settings.get("base_url") or credentials.get("base_url") or ""),
        provider="SonarQube",
        allowed_suffixes=("sonarcloud.io", "sonarqube.us"),
    )
    organization = str(settings.get("organization") or credentials.get("organization") or "").strip()
    project_key = str(resource.external_id or "")
    if resource.resource_type != "sonarqube_project" or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,255}", project_key):
        raise ConnectorError("invalid_source_resource", "The selected SonarQube project identifier is invalid.")
    host = (urlparse(base).hostname or "").lower()
    if (host == "sonarcloud.io" or host.endswith(".sonarcloud.io") or host == "sonarqube.us") and not organization:
        raise ConnectorError("missing_configuration", "The SonarQube Cloud organization key is missing.")
    if organization and not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", organization):
        raise ConnectorError("invalid_source_resource", "The SonarQube organization key is invalid.")
    headers = _bearer(credentials["api_token"])
    scope_params = {"organization": organization} if organization else {}
    analyses = _json(
        client,
        "GET",
        f"{base}/api/project_analyses/search",
        headers=headers,
        params={"project": project_key, "p": 1, "ps": 1, **scope_params},
    )
    analysis_items = analyses.get("analyses") if isinstance(analyses, dict) else None
    latest_analysis = analysis_items[0] if isinstance(analysis_items, list) and analysis_items and isinstance(analysis_items[0], dict) else {}
    analysis_date = _date(latest_analysis.get("date"))

    response = _json(
        client,
        "GET",
        f"{base}/api/measures/component",
        headers=headers,
        params={
            "component": project_key,
            "metricKeys": ",".join(SONARQUBE_METRIC_KEYS),
            **scope_params,
        },
    )
    component = response.get("component") if isinstance(response, dict) else None
    if (
        not isinstance(component, dict)
        or component.get("key") != project_key
        or component.get("qualifier") != "TRK"
    ):
        raise ConnectorError("provider_invalid_response", "SonarQube returned data outside the selected project scope.")
    raw_measures = component.get("measures")
    if not isinstance(raw_measures, list):
        raise ConnectorError("provider_invalid_response", "SonarQube returned an incomplete measure response.")

    measures: dict[str, str] = {}
    inventory_complete = analysis_date is not None
    allowed_keys = set(SONARQUBE_METRIC_KEYS)
    for item in raw_measures:
        if not isinstance(item, dict):
            inventory_complete = False
            continue
        metric_key = item.get("metric")
        value = item.get("value")
        if not isinstance(metric_key, str) or metric_key not in allowed_keys:
            continue
        if metric_key in measures:
            inventory_complete = False
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            inventory_complete = False
            continue
        normalized = str(value).strip()
        if not normalized or len(normalized) > 80 or not re.fullmatch(r"[A-Za-z0-9+.,:% -]+", normalized):
            inventory_complete = False
            continue
        measures[metric_key] = normalized

    analysis_text = analysis_date.isoformat() if analysis_date is not None else None
    project_name = str(component.get("name") or resource.name or project_key)[:255]
    snapshot = _record(
        "sonarqube_project_measures",
        resource.id,
        project_name,
        {
            "source": "sonarqube",
            "project_key": project_key,
            "analysis_date": analysis_text,
            "measures": measures,
        },
        created=analysis_text,
        updated=analysis_text,
    )
    marker = _record(
        "sonarqube_project_measure_sync",
        resource.id,
        project_name,
        {
            "source": "sonarqube",
            "status": "completed",
            "project_key": project_key,
            "analysis_date": analysis_text,
            "requested_metric_keys": list(SONARQUBE_METRIC_KEYS),
            "available_metric_keys": sorted(measures),
            "inventory_complete": inventory_complete,
        },
        created=analysis_text,
        updated=analysis_text,
    )
    return [record for record in (snapshot, marker) if record is not None]


def fetch_selected_records(
    connection: IntegrationConnection,
    resources: list[IntegrationResource],
    credentials: dict[str, str],
    *,
    pending_github_sbom_report_ids: dict[str, str] | None = None,
    verify_github_release_attestations: bool = False,
) -> dict[str, list[IngestedRecord]]:
    """Fetch a bounded first-page snapshot for selected resources only."""
    results: dict[str, list[IngestedRecord]] = {}
    release_attestation_deadline = (
        time.monotonic() + GITHUB_RELEASE_ATTESTATION_SYNC_BUDGET_SECONDS
        if verify_github_release_attestations and connection.provider == "github"
        else None
    )
    with httpx.Client(timeout=httpx.Timeout(20.0, connect=7.0), follow_redirects=False, headers={"User-Agent": "EngOS-Integration/1.0"}) as client:
        celonis_token: str | None = None
        if connection.provider == "celonis" and resources:
            settings = connection.settings if isinstance(connection.settings, dict) else {}
            configured_base = _celonis_base(str(settings.get("base_url") or ""))
            credential_base = _celonis_base(str(credentials.get("base_url") or ""))
            if configured_base != credential_base:
                raise ConnectorError("invalid_configuration", "The Celonis endpoint differs from the verified connection. Reconnect the integration.")
            celonis_token = _celonis_token(client, configured_base, credentials)
        for resource in resources:
            if connection.provider == "jira" and resource.resource_type == "board_project":
                records = _jira_records(client, connection, resource, credentials)
            elif connection.provider == "jira" and resource.resource_type == "jira_board":
                records = _jira_sprint_records(client, resource, credentials)
            elif connection.provider == "azure_devops" and resource.resource_type == "ado_team":
                records = _ado_iteration_records(client, resource, credentials)
            elif connection.provider == "azure_devops" and resource.resource_type == "ado_project":
                records = _ado_records(client, resource, credentials)
                records.extend(_ado_release_records(client, resource, credentials))
            elif connection.provider == "testrail" and resource.resource_type == "testrail_project":
                records = _testrail_records(client, resource, credentials)
            elif connection.provider == "azure_pipelines" and resource.resource_type == "ado_project":
                records = _azure_pipeline_records(client, resource, credentials)
            elif connection.provider == "github" and resource.resource_type == GITHUB_PROJECT_RESOURCE_TYPE:
                project_token = credentials.get("github_projects_token") or credentials.get("personal_access_token") or ""
                if not project_token:
                    raise ConnectorError("missing_configuration", "GitHub Project sync needs an installation token; reconnect the GitHub App.")
                records = github_project_sprint_records(client, resource, project_token)
            elif connection.provider in {"github", "github_actions"} and resource.resource_type == "repository":
                records = _github_records(
                    client,
                    resource,
                    credentials,
                    actions=connection.provider == "github_actions",
                    pending_sbom_report_id=(pending_github_sbom_report_ids or {}).get(resource.id)
                    if connection.provider == "github" else None,
                    verify_release_attestations=verify_github_release_attestations and connection.provider == "github",
                    release_attestation_deadline=release_attestation_deadline,
                )
                if connection.provider == "github" and getattr(connection, "auth_type", None) == "github_app":
                    # The managed GitHub App already grants Actions: read; customers
                    # must not need the unavailable legacy PAT connector for CI cards.
                    try:
                        records.extend(_github_records(client, resource, credentials, actions=True))
                    except ConnectorError as error:
                        observed = datetime.now(timezone.utc).isoformat()
                        for marker_type in ("github_actions_workflow_sync", "github_actions_run_sync", "github_actions_artifact_sync"):
                            marker = _record(marker_type, resource.external_id, "GitHub Actions inventory unavailable", {
                                "source": "github_actions", "status": "unavailable", "error_code": error.code,
                            }, created=observed, updated=observed)
                            if marker is not None:
                                records.append(marker)
            elif connection.provider == "slack" and resource.resource_type == "channel":
                records = _slack_records(client, resource, credentials)
            elif connection.provider in {"microsoft_teams", "outlook"} and resource.resource_type in {"team", "mail_folder"}:
                records = _graph_records(client, resource, credentials, connection.provider)
            elif connection.provider == "gmail" and resource.resource_type == "mail_label":
                records = _gmail_records(client, resource, credentials)
            elif connection.provider in {"zoom", "google_meet"} and resource.resource_type in {"meeting", "meeting_record"}:
                records = _meeting_records(client, resource, credentials, connection.provider)
            elif connection.provider == "figma" and resource.resource_type == "figma_project":
                records = _figma_records(client, resource, credentials)
            elif connection.provider == "gitlab_ci" and resource.resource_type == "gitlab_project":
                records = _gitlab_records(client, resource, credentials)
            elif connection.provider == "jenkins" and resource.resource_type == "jenkins_job":
                records = _jenkins_records(client, resource, credentials)
            elif connection.provider == "circleci" and resource.resource_type == "circleci_project":
                records = _circleci_records(client, resource, credentials)
            elif connection.provider == "argocd" and resource.resource_type == "argocd_application":
                records = _argocd_records(client, resource, credentials)
            elif connection.provider == "prometheus" and resource.resource_type == "prometheus_metric":
                records = _prometheus_records(client, resource, credentials)
            elif connection.provider == "sonarqube" and resource.resource_type == "sonarqube_project":
                records = _sonarqube_records(client, connection, resource, credentials)
            elif connection.provider == "celonis" and resource.resource_type == "celonis_process_record" and celonis_token:
                records = _celonis_process_records(client, connection, resource, credentials, celonis_token)
            elif connection.provider == "bamboohr" and resource.resource_type == "bamboohr_employee_roster":
                records = _bamboohr_workforce_records(client, connection, resource, credentials)
            elif connection.provider == "posthog" and resource.resource_type == "posthog_project":
                records = _posthog_records(client, connection, resource, credentials)
            elif connection.provider == "surveymonkey" and resource.resource_type == "surveymonkey_survey":
                records = _surveymonkey_feedback_records(client, connection, resource, credentials)
            elif connection.provider == "azure" and resource.resource_type == "azure_subscription":
                records = _azure_resource_records(client, resource, credentials)
            elif connection.provider == "aws" and resource.resource_type == "aws_account":
                records = _aws_resource_records(resource, credentials)
            elif connection.provider == "gcp" and resource.resource_type == "gcp_project":
                records = _gcp_resource_records(client, resource, credentials)
            elif connection.provider == "harness" and resource.resource_type == "harness_project":
                records = _harness_records(client, connection, resource, credentials)
            else:
                raise ConnectorError("source_sync_not_supported", "This provider is verified, but its source-data sync adapter is not available yet.")
            if connection.provider == "jira":
                record_limit = MAX_RECORDS_PER_RESOURCE * 2 + MAX_STATUS_HISTORY_EVENTS_PER_RESOURCE + 3
            elif connection.provider == "github" and resource.resource_type == GITHUB_PROJECT_RESOURCE_TYPE:
                record_limit = MAX_GITHUB_PROJECT_ITEMS + MAX_GITHUB_PROJECT_CURRENT_ITERATIONS + MAX_GITHUB_PROJECT_COMPLETED_ITERATIONS + MAX_GITHUB_PROJECT_STATUS_EVENTS + 4
            elif connection.provider == "github":
                record_limit = (
                    MAX_RECORDS_PER_RESOURCE * 2
                    + MAX_GITHUB_PULL_REQUESTS_PER_REPOSITORY
                    + MAX_GITHUB_BRANCHES_PER_REPOSITORY
                    + MAX_GITHUB_CODE_SCANNING_ALERTS_PER_REPOSITORY
                    + MAX_GITHUB_CODE_SCANNING_ANALYSES_PER_REPOSITORY
                    + MAX_GITHUB_SECRET_SCANNING_ALERTS_PER_REPOSITORY
                    + MAX_GITHUB_DEPENDABOT_ALERTS_PER_REPOSITORY
                    + MAX_GITHUB_DEPLOYMENTS_PER_REPOSITORY
                    + MAX_GITHUB_RELEASE_ATTESTATIONS_PER_REPOSITORY
                    + MAX_RECORDS_PER_RESOURCE
                    + MAX_GITHUB_WORKFLOWS_PER_REPOSITORY
                    + MAX_PIPELINE_ARTIFACTS_PER_RESOURCE
                    + 11
                )
            elif connection.provider == "github_actions":
                record_limit = (
                    MAX_RECORDS_PER_RESOURCE
                    + MAX_GITHUB_WORKFLOWS_PER_REPOSITORY
                    + MAX_PIPELINE_ARTIFACTS_PER_RESOURCE
                    + 3
                )
            elif connection.provider == "azure_devops":
                record_limit = (
                    MAX_RECORDS_PER_RESOURCE * 2
                    + MAX_ADO_HISTORY_ISSUES_PER_RESOURCE * MAX_ADO_HISTORY_UPDATES_PER_ITEM
                    + MAX_AZURE_DEVOPS_PULL_REQUESTS_PER_PROJECT
                    + 4
                )
            elif connection.provider == "azure_pipelines":
                record_limit = _azure_pipeline_record_limit()
            elif connection.provider == "prometheus":
                record_limit = MAX_RECORDS_PER_RESOURCE * 2 + 2 + 21
            elif connection.provider == "sonarqube":
                record_limit = 2
            elif connection.provider == "celonis":
                record_limit = 2
            elif connection.provider == "bamboohr":
                record_limit = 2
            elif connection.provider == "posthog":
                record_limit = 3
            elif connection.provider == "argocd":
                record_limit = MAX_ARGOCD_DEPLOYMENT_HISTORY_PER_APPLICATION + 2
            elif connection.provider == "gitlab_ci":
                record_limit = MAX_GITLAB_ISSUES_PER_PROJECT + MAX_GITLAB_PIPELINES_PER_PROJECT + MAX_GITLAB_MILESTONES_PER_PROJECT + MAX_GITLAB_DEPLOYMENT_ENVIRONMENTS_PER_PROJECT + MAX_GITLAB_DEPLOYMENTS_PER_PROJECT + MAX_GITLAB_MERGE_REQUESTS_PER_PROJECT + 6
            elif connection.provider == "testrail" and resource.resource_type == "testrail_project":
                record_limit = MAX_TESTRAIL_ACTIVE_TESTS_PER_PROJECT + MAX_TESTRAIL_COMPLETED_RUNS_PER_PROJECT + 2
            else:
                record_limit = MAX_RECORDS_PER_RESOURCE
            results[resource.id] = records[:record_limit]
        if connection.provider == "github" and verify_github_release_attestations:
            # Keep SBOM work out of every repository's established release-verification budget.
            sbom_deadline = time.monotonic() + GITHUB_SBOM_ATTESTATION_SYNC_BUDGET_SECONDS
            for resource in resources:
                if resource.resource_type == "repository":
                    results[resource.id].extend(_github_sbom_attestation_records(
                        client, resource.external_id, credentials.get("personal_access_token", ""),
                        results[resource.id], deadline=sbom_deadline,
                    ))
    return results
