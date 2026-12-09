"""Current, selected provider evidence with complete-sync validation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models import IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project, SourceRecord

MAX_PROVIDER_EVIDENCE_RESOURCES = 500
MAX_PROVIDER_EVIDENCE_RECORDS = 20_000
MAX_PROVIDER_TEST_RUNS_PER_RESOURCE = 500
MAX_PROVIDER_SECURITY_FINDINGS_PER_RESOURCE = 500
MAX_PROVIDER_ARTIFACT_RUNS_PER_RESOURCE = 25
MAX_PROVIDER_SOURCE_RUNS_PER_RESOURCE = 100
MAX_PROVIDER_PIPELINE_ARTIFACTS_PER_RESOURCE = 1000
_ARTIFACT_SOURCES = {
    "azure_pipelines": (
        "azure_pipeline_artifact_sync", "azure_pipeline_sync", "ado_project",
        "build_ids", "builds_seen", "build_window_complete", "build_window_complete",
    ),
    "github_actions": (
        "github_actions_artifact_sync", "github_actions_run_sync", "repository",
        "run_ids", "runs_seen", "run_window_complete", "run_window_complete",
    ),
}
_PIPELINE_RUN_SOURCES = {
    "azure_pipelines": (
        "azure_pipeline_sync", "ado_project", "build_ids", "builds_seen", "build_window_complete",
    ),
    "github_actions": (
        "github_actions_run_sync", "repository", "run_ids", "runs_seen", "run_window_complete",
    ),
    "gitlab_ci": (
        "gitlab_pipeline_sync", "gitlab_project", "pipeline_ids", "pipelines_seen", "pipeline_inventory_complete",
    ),
}
_DEPLOYMENT_MARKERS = {
    "github": ("github_deployment_sync", "github_deployment_attempt", 50),
    "gitlab": ("gitlab_deployment_sync", "gitlab_deployment_attempt", 1000),
}
_MARKERS = {
    "azure_pipelines": ("azure_pipeline_sync", "test_run_inventory_complete"),
    "testrail": ("testrail_test_run_sync", "test_run_inventory_complete"),
}
_GITHUB_SECURITY_MARKERS = {
    "github_code_scanning": "github_code_scanning_alert_sync",
    "github_dependabot": "github_dependabot_alert_sync",
}


def _utc(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: Any) -> str | None:
    parsed = _utc(value)
    return parsed.isoformat() if parsed else None


def _clean_title(value: Any) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    return re.sub(r"\s+", " ", cleaned).strip()[:500] or "Provider evidence"


def current_azure_release_evidence(db: Session, *, project_id: str | None = None, workspace_id: str | None = None) -> tuple[list[SourceRecord], str | None, int]:
    """Read only releases in each selected Azure project's latest complete inventory."""
    if not project_id and not workspace_id:
        return [], "Select a project or workspace to review Azure DevOps releases.", 0
    query = (select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(IntegrationConnection.provider == "azure_devops", IntegrationConnection.status == "connected",
               IntegrationResource.resource_type == "ado_project", IntegrationResource.selected.is_(True)))
    if workspace_id:
        query = query.where(IntegrationConnection.workspace_id == workspace_id)
    if project_id:
        query = query.where(IntegrationConnection.project_id == project_id)
    resources = db.execute(query.order_by(IntegrationResource.id).limit(101)).all()
    if len(resources) > 100:
        return [], "Select fewer Azure DevOps projects to review their releases.", len(resources)
    records: list[SourceRecord] = []
    unavailable = False
    for resource, connection in resources:
        run = db.scalar(select(IntegrationSyncRun).where(IntegrationSyncRun.connection_id == connection.id)
            .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
        marker = db.scalar(select(SourceRecord).where(SourceRecord.project_id == connection.project_id,
            SourceRecord.workspace_id == connection.workspace_id, SourceRecord.connection_id == connection.id,
            SourceRecord.resource_id == resource.id, SourceRecord.object_type == "ado_release_sync",
            SourceRecord.external_id == resource.external_id))
        payload = marker.payload if marker and isinstance(marker.payload, dict) else {}
        ids = payload.get("release_ids")
        started, observed = _utc(run.started_at) if run else None, _utc(marker.ingested_at) if marker else None
        if (not run or run.status != "completed" or started is None or observed is None or observed < started
                or payload.get("source") != "azure_devops" or payload.get("status") != "completed"
                or payload.get("inventory_complete") is not True or not isinstance(ids, list) or len(ids) > 100
                or any(not isinstance(i, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", i) for i in ids)
                or len(set(ids)) != len(ids) or type(payload.get("records_seen")) is not int
                or payload["records_seen"] != len(ids)):
            unavailable = True
            continue
        found = db.scalars(select(SourceRecord).where(SourceRecord.project_id == connection.project_id,
            SourceRecord.workspace_id == connection.workspace_id, SourceRecord.connection_id == connection.id,
            SourceRecord.resource_id == resource.id, SourceRecord.object_type == "ado_release",
            SourceRecord.external_id.in_(ids)).limit(len(ids) + 1)).all() if ids else []
        if (len(found) != len(ids) or {row.external_id for row in found} != set(ids)
                or any(not isinstance(row.payload, dict) or row.payload.get("source") != "azure_devops"
                       or row.payload.get("status") not in {"active", "draft", "abandoned"} for row in found)):
            unavailable = True
            continue
        records.extend(found)
    return records, ("Azure DevOps releases are unavailable or the latest release inventory is incomplete. Check release access and sync again." if unavailable else None), len(resources)


def provider_evidence_kind(record: SourceRecord) -> str:
    payload = record.payload if isinstance(record.payload, dict) else {}
    source = payload.get("source")
    if record.object_type == "test_result" and source in {"azure_pipelines", "testrail"}:
        return "test_run"
    if record.object_type == "security_finding":
        return {
            "github_code_scanning": "code_scanning_finding",
            "github_dependabot": "dependabot_finding",
        }.get(str(source), "provider_finding")
    if record.object_type in {"github_deployment_attempt", "gitlab_deployment_attempt"}:
        return "deployment_attempt"
    if record.object_type == "pipeline_run" and source in _PIPELINE_RUN_SOURCES:
        return "pipeline_run"
    if record.object_type == "pipeline_artifact" and source in _ARTIFACT_SOURCES:
        return "build_artifact"
    return "provider_evidence"


def provider_evidence_fingerprint(record: SourceRecord) -> str:
    payload = record.payload if isinstance(record.payload, dict) else {}
    source = payload.get("source")
    values = {
        "version": 1,
        "source_record_id": record.id,
        "resource_id": record.resource_id,
        "provider": payload.get("source"),
        "external_id": record.external_id,
        "title": _clean_title(record.title),
        "source_created_at": _iso(record.source_created_at),
        "source_updated_at": _iso(record.source_updated_at),
        "state": payload.get("state"),
        "automated": payload.get("automated"),
        "summary_complete": payload.get("summary_complete"),
        "tests": payload.get("tests"),
        "passed": payload.get("passed"),
        "failed": payload.get("failed"),
        "status_counts": payload.get("status_counts"),
    }
    if record.object_type == "security_finding":
        values["security_finding"] = {
            key: payload.get(key)
            for key in (
                "severity", "package_ecosystem", "package_name", "ghsa_id", "cve_id",
                "vulnerable_version_range", "first_patched_version", "fixed_at", "dismissed_at",
                "rule_id", "tool_name", "file_path", "ref",
            )
        }
    elif record.object_type in {"github_deployment_attempt", "gitlab_deployment_attempt"}:
        values["deployment_attempt"] = {
            key: payload.get(key)
            for key in (
                "status", "provider_status", "outcome_observed", "environment_name", "ref", "revision",
                "started_at", "finished_at", "deployed_at", "production_environment", "transient_environment",
            )
        }
    elif record.object_type == "pipeline_artifact":
        values["build_artifact"] = {
            key: payload.get(key)
            for key in (
                "run_id", "artifact_id", "artifact_name", "artifact_type", "size_bytes", "expired",
                "artifact_created_at", "artifact_updated_at", "expires_at", "branch", "revision",
            )
        }
    elif record.object_type == "pipeline_run":
        values["pipeline_run"] = {
            key: payload.get(key)
            for key in (
                "status", "result", "conclusion", "reason", "duration_seconds", "branch",
                "build_number", "definition_name", "event", "workflow_id",
            )
        }
        if source == "gitlab_ci":
            values["gitlab_pipeline"] = {
                key: payload.get(key)
                for key in ("ref", "sha", "started_at", "ended_at")
            }
    encoded = json.dumps(values, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def provider_evidence_link_fingerprint(
    record: SourceRecord,
    requirement: Any,
    criterion: Any,
    link: Any,
) -> str:
    values = {
        "version": 1,
        "provider_evidence_fingerprint": provider_evidence_fingerprint(record),
        "requirement_id": requirement.id,
        "requirement_key": requirement.external_key,
        "requirement_title": requirement.title,
        "requirement_description": requirement.description,
        "criterion_id": criterion.id if criterion else None,
        "criterion_text": criterion.text if criterion else None,
        "relation_type": link.relation_type,
    }
    encoded = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _valid_run(record: SourceRecord, provider: str) -> bool:
    payload = record.payload if isinstance(record.payload, dict) else {}
    if (
        record.object_type != "test_result"
        or payload.get("source") != provider
        or str(payload.get("state") or "").casefold() != "completed"
        or payload.get("summary_complete") is not True
        or _utc(record.source_updated_at) is None
    ):
        return False
    tests = payload.get("tests")
    passed = payload.get("passed")
    if type(tests) is not int or tests < 0 or type(passed) is not int or not 0 <= passed <= tests:
        return False
    if provider == "azure_pipelines":
        failed = payload.get("failed")
        return payload.get("automated") is True and type(failed) is int and failed >= 0 and passed + failed <= tests
    counts = payload.get("status_counts")
    return (
        isinstance(counts, dict)
        and all(type(count) is int and count >= 0 for count in counts.values())
        and sum(counts.values()) == tests
        and counts.get("passed") == passed
    )


def current_provider_test_evidence(
    db: Session,
    projects: list[Project],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return test-run rows only from selected sources' latest complete successful sync."""
    project_ids = [str(project.id) for project in projects]
    if not project_ids:
        return [], []

    selected = db.execute(
        select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(
            IntegrationConnection.project_id.in_(project_ids),
            IntegrationConnection.status == "connected",
            IntegrationConnection.provider.in_(tuple(_MARKERS)),
            IntegrationResource.selected.is_(True),
        )
        .order_by(IntegrationConnection.provider, IntegrationResource.name, IntegrationResource.id)
        .limit(MAX_PROVIDER_EVIDENCE_RESOURCES + 1)
    ).all()
    if len(selected) > MAX_PROVIDER_EVIDENCE_RESOURCES:
        return [], [{
            "provider": "selected_test_sources",
            "evidence_kind": "test_run",
            "resource_id": None,
            "resource_name": "Selected test sources",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
            "reason": "The selected test-source inventory exceeds EngOS's evidence-link safety limit; narrow the selected resources.",
        }]
    if not selected:
        return [], []

    resource_ids = [str(resource.id) for resource, _connection in selected]
    connection_ids = list({str(connection.id) for _resource, connection in selected})
    ranked_syncs = (
        select(
            IntegrationSyncRun.id.label("sync_id"),
            func.row_number().over(
                partition_by=IntegrationSyncRun.connection_id,
                order_by=(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()),
            ).label("sync_rank"),
        )
        .where(IntegrationSyncRun.connection_id.in_(connection_ids))
        .subquery()
    )
    latest_syncs = db.scalars(
        select(IntegrationSyncRun)
        .join(ranked_syncs, IntegrationSyncRun.id == ranked_syncs.c.sync_id)
        .where(ranked_syncs.c.sync_rank == 1)
    ).all()
    sync_by_connection = {str(sync.connection_id): sync for sync in latest_syncs}

    rows = db.scalars(
        select(SourceRecord)
        .where(
            SourceRecord.project_id.in_(project_ids),
            SourceRecord.resource_id.in_(resource_ids),
            SourceRecord.object_type.in_(tuple({"test_result", *(marker for marker, _flag in _MARKERS.values())})),
        )
        .order_by(SourceRecord.id)
        .limit(MAX_PROVIDER_EVIDENCE_RECORDS + 1)
    ).all()
    if len(rows) > MAX_PROVIDER_EVIDENCE_RECORDS:
        return [], [{
            "provider": "selected_test_sources",
            "evidence_kind": "test_run",
            "resource_id": None,
            "resource_name": "Selected test sources",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
                "reason": "The selected provider evidence exceeds EngOS's inventory safety limit; narrow the selected resources.",
        }]
    by_resource: dict[str, list[SourceRecord]] = {resource_id: [] for resource_id in resource_ids}
    for row in rows:
        if row.resource_id is not None:
            by_resource.setdefault(str(row.resource_id), []).append(row)

    evidence: list[dict[str, Any]] = []
    inventories: list[dict[str, Any]] = []
    for resource, connection in selected:
        resource_id = str(resource.id)
        provider = str(connection.provider)
        marker_type, completeness_key = _MARKERS[provider]
        latest_sync = sync_by_connection.get(str(connection.id))
        reason: str | None = None
        marker: SourceRecord | None = None
        if latest_sync is None:
            reason = "No provider sync has been recorded for this selected resource."
        elif latest_sync.status in {"queued", "running"}:
            reason = "The selected provider import is in progress; wait for it to finish."
        elif latest_sync.status != "completed" or latest_sync.started_at is None or latest_sync.completed_at is None:
            reason = "The latest provider sync did not complete successfully."
        else:
            markers = [
                row for row in by_resource.get(resource_id, [])
                if row.object_type == marker_type
                and isinstance(row.payload, dict)
                and row.payload.get("source") == provider
            ]
            marker = max(markers, key=lambda row: (_utc(row.ingested_at) or datetime.min.replace(tzinfo=timezone.utc), row.id), default=None)
            marker_ingested = _utc(marker.ingested_at) if marker else None
            sync_started = _utc(latest_sync.started_at)
            marker_payload = marker.payload if marker and isinstance(marker.payload, dict) else {}
            ids = marker_payload.get("test_run_ids")
            if marker is None:
                reason = "The latest provider sync has no persisted test-run inventory marker."
            elif marker_ingested is None or sync_started is None or marker_ingested < sync_started:
                reason = "The persisted test-run inventory predates the latest provider sync."
            elif (
                str(marker_payload.get("status") or "").casefold() != "completed"
                or marker_payload.get(completeness_key) is not True
                or not isinstance(ids, list)
                or any(not isinstance(item, str) or not item.strip() for item in ids)
                or len(ids) > MAX_PROVIDER_TEST_RUNS_PER_RESOURCE
                or len(set(ids)) != len(ids)
                or type(marker_payload.get("test_runs_seen")) is not int
                or marker_payload.get("test_runs_seen") != len(ids)
            ):
                reason = "The latest provider test-run inventory is incomplete or malformed."

        valid_records: list[SourceRecord] = []
        if reason is None and marker is not None:
            expected_ids = set(marker.payload["test_run_ids"])
            matching = {
                str(row.external_id): row
                for row in by_resource.get(resource_id, [])
                if row.object_type == "test_result"
                and isinstance(row.payload, dict)
                and row.payload.get("source") == provider
                and str(row.external_id) in expected_ids
            }
            if set(matching) != expected_ids or any(not _valid_run(row, provider) for row in matching.values()):
                reason = "One or more test runs in the latest complete provider inventory are missing or invalid."
            else:
                valid_records = sorted(
                    matching.values(),
                    key=lambda row: (_utc(row.source_updated_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                    reverse=True,
                )

        synced_at = _iso(latest_sync.completed_at) if latest_sync else None
        inventory = {
            "provider": provider,
            "evidence_kind": "test_run",
            "resource_id": resource_id,
            "resource_name": _clean_title(resource.name),
            "status": "unavailable" if reason else "current",
            "record_count": len(valid_records) if reason is None else 0,
            "synced_at": synced_at,
            "reason": reason,
        }
        inventories.append(inventory)
        if reason:
            continue
        for row in valid_records:
            evidence.append({
                "source_record": row,
                "provider": provider,
                "evidence_kind": "test_run",
                "resource_name": _clean_title(resource.name),
                "title": _clean_title(row.title),
                "source_updated_at": _iso(row.source_updated_at),
                "fingerprint": provider_evidence_fingerprint(row),
            })

    return evidence, inventories


def _valid_security_finding(record: SourceRecord, source: str) -> bool:
    payload = record.payload if isinstance(record.payload, dict) else {}
    if (
        record.object_type != "security_finding"
        or payload.get("source") != source
        or payload.get("state") not in {"open", "fixed", "dismissed"}
        or not _clean_title(record.title)
        or _utc(record.source_updated_at) is None
    ):
        return False
    if source == "github_dependabot":
        return bool(
            isinstance(payload.get("package_name"), str)
            and payload["package_name"].strip()
            and isinstance(payload.get("package_ecosystem"), str)
            and payload["package_ecosystem"].strip()
        )
    return source == "github_code_scanning"


def current_provider_security_evidence(
    db: Session,
    projects: list[Project],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return GitHub Code Scanning and Dependabot findings only from current complete inventories."""
    project_ids = [str(project.id) for project in projects]
    if not project_ids:
        return [], []

    selected = db.execute(
        select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(
            IntegrationConnection.project_id.in_(project_ids),
            IntegrationConnection.status == "connected",
            IntegrationConnection.provider == "github",
            IntegrationResource.resource_type == "repository",
            IntegrationResource.selected.is_(True),
        )
        .order_by(IntegrationResource.name, IntegrationResource.id)
        .limit(MAX_PROVIDER_EVIDENCE_RESOURCES + 1)
    ).all()
    if len(selected) > MAX_PROVIDER_EVIDENCE_RESOURCES:
        return [], [
            {
                "provider": "github",
                "evidence_kind": source,
                "resource_id": None,
                "resource_name": "Selected GitHub repositories",
                "status": "unavailable",
                "record_count": 0,
                "synced_at": None,
                "reason": "The selected GitHub repository inventory exceeds EngOS's evidence-link safety limit; narrow the selected resources.",
            }
            for source in _GITHUB_SECURITY_MARKERS
        ]
    if not selected:
        return [], []

    resource_ids = [str(resource.id) for resource, _connection in selected]
    connection_ids = list({str(connection.id) for _resource, connection in selected})
    ranked_syncs = (
        select(
            IntegrationSyncRun.id.label("sync_id"),
            func.row_number().over(
                partition_by=IntegrationSyncRun.connection_id,
                order_by=(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()),
            ).label("sync_rank"),
        )
        .where(IntegrationSyncRun.connection_id.in_(connection_ids))
        .subquery()
    )
    latest_syncs = db.scalars(
        select(IntegrationSyncRun)
        .join(ranked_syncs, IntegrationSyncRun.id == ranked_syncs.c.sync_id)
        .where(ranked_syncs.c.sync_rank == 1)
    ).all()
    sync_by_connection = {str(sync.connection_id): sync for sync in latest_syncs}
    object_types = tuple([*_GITHUB_SECURITY_MARKERS.values(), "security_finding"])
    rows = db.scalars(
        select(SourceRecord)
        .where(
            SourceRecord.project_id.in_(project_ids),
            SourceRecord.resource_id.in_(resource_ids),
            SourceRecord.object_type.in_(object_types),
        )
        .order_by(SourceRecord.id)
        .limit(MAX_PROVIDER_EVIDENCE_RECORDS + 1)
    ).all()
    if len(rows) > MAX_PROVIDER_EVIDENCE_RECORDS:
        return [], [
            {
                "provider": "github",
                "evidence_kind": source,
                "resource_id": None,
                "resource_name": "Selected GitHub security findings",
                "status": "unavailable",
                "record_count": 0,
                "synced_at": None,
                "reason": "The selected GitHub security evidence exceeds EngOS's inventory safety limit; narrow the selected resources.",
            }
            for source in _GITHUB_SECURITY_MARKERS
        ]

    by_resource: dict[str, list[SourceRecord]] = {resource_id: [] for resource_id in resource_ids}
    for row in rows:
        if row.resource_id is not None:
            by_resource.setdefault(str(row.resource_id), []).append(row)

    evidence: list[dict[str, Any]] = []
    inventories: list[dict[str, Any]] = []
    for resource, connection in selected:
        resource_id = str(resource.id)
        latest_sync = sync_by_connection.get(str(connection.id))
        for source, marker_type in _GITHUB_SECURITY_MARKERS.items():
            reason: str | None = None
            marker: SourceRecord | None = None
            if latest_sync is None:
                reason = "No GitHub sync has been recorded for this selected repository."
            elif latest_sync.status in {"queued", "running"}:
                reason = "The selected GitHub import is in progress; wait for it to finish."
            elif latest_sync.status != "completed" or latest_sync.started_at is None or latest_sync.completed_at is None:
                reason = "The latest GitHub sync did not complete successfully."
            else:
                markers = [
                    row for row in by_resource.get(resource_id, [])
                    if row.object_type == marker_type
                    and isinstance(row.payload, dict)
                    and row.payload.get("source") == source
                ]
                marker = max(
                    markers,
                    key=lambda row: (_utc(row.ingested_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                    default=None,
                )
                marker_ingested = _utc(marker.ingested_at) if marker else None
                sync_started = _utc(latest_sync.started_at)
                payload = marker.payload if marker and isinstance(marker.payload, dict) else {}
                alert_ids = payload.get("alert_ids")
                if marker is None:
                    reason = f"The latest GitHub sync has no {source.replace('_', ' ')} inventory marker."
                elif marker_ingested is None or sync_started is None or marker_ingested < sync_started:
                    reason = f"The persisted {source.replace('_', ' ')} inventory predates the latest GitHub sync."
                elif str(payload.get("status") or "").casefold() == "unavailable":
                    service = "Code Scanning" if source == "github_code_scanning" else "Dependabot"
                    reason = f"GitHub {service} is unavailable for this repository. Check feature availability and the required read permission, then sync again."
                elif (
                    str(payload.get("status") or "").casefold() != "completed"
                    or payload.get("alert_inventory_complete") is not True
                    or not isinstance(alert_ids, list)
                    or any(not isinstance(item, str) or not item.strip() for item in alert_ids)
                    or len(alert_ids) > MAX_PROVIDER_SECURITY_FINDINGS_PER_RESOURCE
                    or len(set(alert_ids)) != len(alert_ids)
                    or type(payload.get("alerts_seen")) is not int
                    or payload.get("alerts_seen") != len(alert_ids)
                ):
                    reason = f"The latest {source.replace('_', ' ')} inventory is incomplete or malformed."

            valid_records: list[SourceRecord] = []
            if reason is None and marker is not None:
                expected_ids = set(marker.payload["alert_ids"])
                matching = {
                    str(row.external_id): row
                    for row in by_resource.get(resource_id, [])
                    if row.object_type == "security_finding"
                    and isinstance(row.payload, dict)
                    and row.payload.get("source") == source
                    and str(row.external_id) in expected_ids
                }
                if set(matching) != expected_ids or any(
                    not _valid_security_finding(row, source) for row in matching.values()
                ):
                    reason = f"One or more findings in the latest complete {source.replace('_', ' ')} inventory are missing or invalid."
                else:
                    valid_records = sorted(
                        matching.values(),
                        key=lambda row: (_utc(row.source_updated_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                        reverse=True,
                    )

            inventories.append({
                "provider": "github",
                "evidence_kind": source,
                "resource_id": resource_id,
                "resource_name": _clean_title(resource.name),
                "status": "unavailable" if reason else "current",
                "record_count": len(valid_records) if reason is None else 0,
                "synced_at": _iso(latest_sync.completed_at) if latest_sync else None,
                "reason": reason,
            })
            if reason:
                continue
            for row in valid_records:
                evidence.append({
                    "source_record": row,
                    "provider": "github",
                    "evidence_kind": provider_evidence_kind(row),
                    "resource_name": _clean_title(resource.name),
                    "title": _clean_title(row.title),
                    "source_updated_at": _iso(row.source_updated_at),
                    "fingerprint": provider_evidence_fingerprint(row),
                })

    return evidence, inventories


def _payload_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return _utc(datetime.fromisoformat(value.strip().replace("Z", "+00:00")))
    except ValueError:
        return None


def _valid_deployment_attempt(record: SourceRecord, provider: str, resource_key: str) -> bool:
    payload = record.payload if isinstance(record.payload, dict) else {}
    object_type = _DEPLOYMENT_MARKERS[provider][1]
    statuses = {
        "github": {"failed", "running", "inactive", "success", "not_reported"},
        "gitlab": {"created", "running", "success", "failed", "canceled", "blocked"},
    }
    resource_field = "repository" if provider == "github" else "project_id"
    if (
        record.object_type != object_type
        or payload.get("source") != provider
        or str(payload.get(resource_field) or "") != resource_key
        or str(payload.get("status") or "").casefold() not in statuses[provider]
        or _utc(record.source_updated_at) is None
        or _payload_time(payload.get("deployed_at")) is None
    ):
        return False
    for field in ("started_at", "finished_at"):
        if payload.get(field) is not None and _payload_time(payload.get(field)) is None:
            return False
    for field in ("environment_name", "ref", "revision"):
        value = payload.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > 255):
            return False
    operation_name = payload.get("operation_name")
    operation_kind = payload.get("operation_kind")
    if (operation_name is None) != (operation_kind is None):
        return False
    if operation_name is not None and (
        not isinstance(operation_name, str)
        or not operation_name.strip()
        or len(operation_name) > 255
        or any(ord(character) < 32 for character in operation_name)
        or operation_kind != ("task" if provider == "github" else "job")
    ):
        return False
    if provider == "github" and (
        type(payload.get("production_environment")) is not bool
        or type(payload.get("transient_environment")) is not bool
        or type(payload.get("outcome_observed")) is not bool
    ):
        return False
    return True


def current_provider_deployment_evidence(
    db: Session,
    projects: list[Project],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return GitHub/GitLab deployment attempts from selected, current complete inventories."""
    project_ids = [str(project.id) for project in projects]
    if not project_ids:
        return [], []

    selected = db.execute(
        select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(
            IntegrationConnection.project_id.in_(project_ids),
            IntegrationConnection.status == "connected",
            IntegrationConnection.provider.in_(tuple(_DEPLOYMENT_MARKERS)),
            IntegrationResource.resource_type.in_(("repository", "gitlab_project")),
            IntegrationResource.selected.is_(True),
        )
        .order_by(IntegrationConnection.provider, IntegrationResource.name, IntegrationResource.id)
        .limit(MAX_PROVIDER_EVIDENCE_RESOURCES + 1)
    ).all()
    if len(selected) > MAX_PROVIDER_EVIDENCE_RESOURCES:
        return [], [{
            "provider": "selected_deployment_sources",
            "evidence_kind": "deployment_attempt",
            "resource_id": None,
            "resource_name": "Selected deployment sources",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
            "reason": "The selected deployment-source inventory exceeds EngOS's evidence-link safety limit; narrow the selected resources.",
        }]
    if not selected:
        return [], []

    resource_ids = [str(resource.id) for resource, _connection in selected]
    connection_ids = list({str(connection.id) for _resource, connection in selected})
    ranked_syncs = (
        select(
            IntegrationSyncRun.id.label("sync_id"),
            func.row_number().over(
                partition_by=IntegrationSyncRun.connection_id,
                order_by=(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()),
            ).label("sync_rank"),
        )
        .where(IntegrationSyncRun.connection_id.in_(connection_ids))
        .subquery()
    )
    latest_syncs = db.scalars(
        select(IntegrationSyncRun)
        .join(ranked_syncs, IntegrationSyncRun.id == ranked_syncs.c.sync_id)
        .where(ranked_syncs.c.sync_rank == 1)
    ).all()
    sync_by_connection = {str(sync.connection_id): sync for sync in latest_syncs}
    marker_types = tuple({details[0] for details in _DEPLOYMENT_MARKERS.values()})
    attempt_types = tuple({details[1] for details in _DEPLOYMENT_MARKERS.values()})
    rows = db.scalars(
        select(SourceRecord)
        .where(
            SourceRecord.project_id.in_(project_ids),
            SourceRecord.resource_id.in_(resource_ids),
            SourceRecord.object_type.in_((*marker_types, *attempt_types)),
        )
        .order_by(SourceRecord.id)
        .limit(MAX_PROVIDER_EVIDENCE_RECORDS + 1)
    ).all()
    if len(rows) > MAX_PROVIDER_EVIDENCE_RECORDS:
        return [], [{
            "provider": "selected_deployment_sources",
            "evidence_kind": "deployment_attempt",
            "resource_id": None,
            "resource_name": "Selected deployment evidence",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
            "reason": "The selected deployment evidence exceeds EngOS's inventory safety limit; narrow the selected resources.",
        }]

    by_resource: dict[str, list[SourceRecord]] = {resource_id: [] for resource_id in resource_ids}
    for row in rows:
        if row.resource_id is not None:
            by_resource.setdefault(str(row.resource_id), []).append(row)

    evidence: list[dict[str, Any]] = []
    inventories: list[dict[str, Any]] = []
    for resource, connection in selected:
        provider = str(connection.provider)
        marker_type, attempt_type, resource_limit = _DEPLOYMENT_MARKERS[provider]
        resource_id = str(resource.id)
        latest_sync = sync_by_connection.get(str(connection.id))
        reason: str | None = None
        marker: SourceRecord | None = None
        if latest_sync is None:
            reason = "No provider sync has been recorded for this selected resource."
        elif latest_sync.status in {"queued", "running"}:
            reason = "The selected provider import is in progress; wait for it to finish."
        elif latest_sync.status != "completed" or latest_sync.started_at is None or latest_sync.completed_at is None:
            reason = "The latest provider sync did not complete successfully."
        else:
            markers = [
                row for row in by_resource.get(resource_id, [])
                if row.object_type == marker_type
                and isinstance(row.payload, dict)
                and row.payload.get("source") == provider
            ]
            marker = max(
                markers,
                key=lambda row: (_utc(row.ingested_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                default=None,
            )
            marker_ingested = _utc(marker.ingested_at) if marker else None
            sync_started = _utc(latest_sync.started_at)
            payload = marker.payload if marker and isinstance(marker.payload, dict) else {}
            deployment_ids = payload.get("deployment_ids")
            if marker is None:
                reason = "The latest provider sync has no deployment inventory marker."
            elif marker_ingested is None or sync_started is None or marker_ingested < sync_started:
                reason = "The persisted deployment inventory predates the latest provider sync."
            elif (
                str(payload.get("status") or "").casefold() != "completed"
                or payload.get("deployment_inventory_complete") is not True
                or not isinstance(deployment_ids, list)
                or any(not isinstance(item, str) or not item.strip() for item in deployment_ids)
                or len(deployment_ids) > resource_limit
                or len(set(deployment_ids)) != len(deployment_ids)
                or type(payload.get("deployments_seen")) is not int
                or payload.get("deployments_seen") != len(deployment_ids)
            ):
                reason = "The latest provider deployment inventory is incomplete or malformed."

        valid_records: list[SourceRecord] = []
        if reason is None and marker is not None:
            expected_ids = set(marker.payload["deployment_ids"])
            matching: dict[str, SourceRecord] = {}
            duplicate_ids = False
            for row in by_resource.get(resource_id, []):
                external_id = str(row.external_id)
                if row.object_type != attempt_type or external_id not in expected_ids:
                    continue
                if external_id in matching:
                    duplicate_ids = True
                matching[external_id] = row
            resource_key = str(resource.external_id)
            if (
                set(matching) != expected_ids
                or duplicate_ids
                or any(not _valid_deployment_attempt(row, provider, resource_key) for row in matching.values())
            ):
                reason = "One or more deployment attempts in the latest complete provider inventory are missing or invalid."
            else:
                valid_records = sorted(
                    matching.values(),
                    key=lambda row: (_utc(row.source_updated_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                    reverse=True,
                )

        inventories.append({
            "provider": provider,
            "evidence_kind": "deployment_attempt",
            "resource_id": resource_id,
            "resource_name": _clean_title(resource.name),
            "status": "unavailable" if reason else "current",
            "record_count": len(valid_records) if reason is None else 0,
            "synced_at": _iso(latest_sync.completed_at) if latest_sync else None,
            "reason": reason,
        })
        if reason:
            continue
        for row in valid_records:
            evidence.append({
                "source_record": row,
                "provider": provider,
                "evidence_kind": "deployment_attempt",
                "resource_name": _clean_title(resource.name),
                "title": _clean_title(row.title),
                "source_updated_at": _iso(row.source_updated_at),
                "fingerprint": provider_evidence_fingerprint(row),
            })

    return evidence, inventories


def _valid_pipeline_run_record(record: SourceRecord, provider: str) -> bool:
    payload = record.payload if isinstance(record.payload, dict) else {}
    if not (
        record.object_type == "pipeline_run"
        and payload.get("source") == provider
        and isinstance(payload.get("status"), str)
        and payload["status"].strip()
        and len(payload["status"]) <= 80
        and _utc(record.source_updated_at) is not None
        and isinstance(record.title, str)
        and record.title.strip()
    ):
        return False
    for field, limit in (
        ("result", 80), ("conclusion", 80), ("reason", 80), ("branch", 255),
        ("ref", 255), ("sha", 128), ("started_at", 64), ("ended_at", 64),
        ("build_number", 160), ("definition_name", 180), ("event", 80), ("workflow_id", 80),
    ):
        value = payload.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > limit):
            return False
    if any(payload.get(field) is not None and _payload_time(payload.get(field)) is None for field in ("started_at", "ended_at")):
        return False
    duration = payload.get("duration_seconds")
    return duration is None or (
        isinstance(duration, (int, float))
        and not isinstance(duration, bool)
        and math.isfinite(duration)
        and duration >= 0
    )


def current_provider_pipeline_run_evidence(
    db: Session,
    projects: list[Project],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return selected CI pipeline runs only from complete latest-sync windows."""
    project_ids = [str(project.id) for project in projects]
    if not project_ids:
        return [], []

    selected = db.execute(
        select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(
            IntegrationConnection.project_id.in_(project_ids),
            IntegrationConnection.status == "connected",
            IntegrationConnection.provider.in_((*_PIPELINE_RUN_SOURCES, "github")),
            IntegrationResource.selected.is_(True),
            or_(
                and_(
                    IntegrationConnection.provider == "azure_pipelines",
                    IntegrationResource.resource_type == "ado_project",
                ),
                and_(
                    or_(IntegrationConnection.provider == "github_actions", and_(IntegrationConnection.provider == "github", IntegrationConnection.auth_type == "github_app")),
                    IntegrationResource.resource_type == "repository",
                ),
                and_(
                    IntegrationConnection.provider == "gitlab_ci",
                    IntegrationResource.resource_type == "gitlab_project",
                ),
            ),
        )
        .order_by(IntegrationConnection.provider, IntegrationResource.name, IntegrationResource.id)
        .limit(MAX_PROVIDER_EVIDENCE_RESOURCES + 1)
    ).all()
    if len(selected) > MAX_PROVIDER_EVIDENCE_RESOURCES:
        return [], [{
            "provider": "selected_pipeline_run_sources",
            "evidence_kind": "pipeline_run",
            "resource_id": None,
            "resource_name": "Selected pipeline-run sources",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
            "reason": "The selected pipeline-run inventory exceeds EngOS's evidence-link safety limit; narrow the selected resources.",
        }]
    if not selected:
        return [], []

    resource_ids = [str(resource.id) for resource, _connection in selected]
    connection_ids = list({str(connection.id) for _resource, connection in selected})
    ranked_syncs = (
        select(
            IntegrationSyncRun.id.label("sync_id"),
            func.row_number().over(
                partition_by=IntegrationSyncRun.connection_id,
                order_by=(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()),
            ).label("sync_rank"),
        )
        .where(IntegrationSyncRun.connection_id.in_(connection_ids))
        .subquery()
    )
    latest_syncs = db.scalars(
        select(IntegrationSyncRun)
        .join(ranked_syncs, IntegrationSyncRun.id == ranked_syncs.c.sync_id)
        .where(ranked_syncs.c.sync_rank == 1)
    ).all()
    sync_by_connection = {str(sync.connection_id): sync for sync in latest_syncs}
    marker_types = tuple({details[0] for details in _PIPELINE_RUN_SOURCES.values()})
    rows = db.scalars(
        select(SourceRecord)
        .where(
            SourceRecord.project_id.in_(project_ids),
            SourceRecord.resource_id.in_(resource_ids),
            SourceRecord.object_type.in_((*marker_types, "pipeline_run")),
        )
        .order_by(SourceRecord.id)
        .limit(MAX_PROVIDER_EVIDENCE_RECORDS + 1)
    ).all()
    if len(rows) > MAX_PROVIDER_EVIDENCE_RECORDS:
        return [], [{
            "provider": "selected_pipeline_run_sources",
            "evidence_kind": "pipeline_run",
            "resource_id": None,
            "resource_name": "Selected pipeline-run evidence",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
            "reason": "The selected pipeline-run evidence exceeds EngOS's inventory safety limit; narrow the selected resources.",
        }]

    by_resource: dict[str, list[SourceRecord]] = {resource_id: [] for resource_id in resource_ids}
    for row in rows:
        if row.resource_id is not None:
            by_resource.setdefault(str(row.resource_id), []).append(row)

    evidence: list[dict[str, Any]] = []
    inventories: list[dict[str, Any]] = []
    for resource, connection in selected:
        provider = "github_actions" if connection.provider == "github" else str(connection.provider)
        marker_type, _resource_type, ids_key, seen_key, complete_key = _PIPELINE_RUN_SOURCES[provider]
        resource_id = str(resource.id)
        latest_sync = sync_by_connection.get(str(connection.id))
        sync_started = _utc(latest_sync.started_at) if latest_sync else None
        resource_rows = by_resource.get(resource_id, [])
        reason: str | None = None
        marker: SourceRecord | None = None
        if latest_sync is None:
            reason = "No provider sync has been recorded for this selected pipeline resource."
        elif latest_sync.status in {"queued", "running"}:
            reason = "The selected provider import is in progress; wait for it to finish."
        elif latest_sync.status != "completed" or latest_sync.started_at is None or latest_sync.completed_at is None:
            reason = "The latest provider sync did not complete successfully."
        else:
            markers = [
                row for row in resource_rows
                if row.object_type == marker_type
                and isinstance(row.payload, dict)
                and row.payload.get("source") == provider
            ]
            marker = max(
                markers,
                key=lambda row: (_utc(row.ingested_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                default=None,
            )
            marker_ingested = _utc(marker.ingested_at) if marker else None
            if marker is None:
                reason = "The latest provider sync has no pipeline-run inventory marker for this selected resource."
            elif (
                str(marker.workspace_id) != str(connection.workspace_id)
                or str(marker.project_id) != str(connection.project_id)
                or str(marker.connection_id) != str(connection.id)
                or str(marker.resource_id) != resource_id
            ):
                reason = "The persisted pipeline-run inventory does not match the selected connection and resource scope."
            elif marker_ingested is None or sync_started is None or marker_ingested < sync_started:
                reason = "The persisted pipeline-run inventory predates the latest provider sync."

        valid_records: list[SourceRecord] = []
        if reason is None and marker is not None:
            payload = marker.payload if isinstance(marker.payload, dict) else {}
            raw_ids = payload.get(ids_key)
            if provider == "gitlab_ci" and payload.get("pipeline_sources_included") != ["project", "parent_pipeline"]:
                reason = "The latest GitLab pipeline inventory does not include both project and child-pipeline views."
            elif (
                str(payload.get("status") or "").casefold() != "completed"
                or payload.get(complete_key) is not True
                or not isinstance(raw_ids, list)
                or any(not isinstance(item, str) or not item.isdigit() for item in raw_ids)
                or len(raw_ids) > MAX_PROVIDER_SOURCE_RUNS_PER_RESOURCE
                or len(set(raw_ids)) != len(raw_ids)
                or type(payload.get(seen_key)) is not int
                or payload.get(seen_key) != len(raw_ids)
            ):
                reason = "The latest selected pipeline-run window is incomplete or malformed."
            else:
                expected_ids = set(raw_ids)
                matching: dict[str, SourceRecord] = {}
                duplicate_ids = False
                for row in resource_rows:
                    row_payload = row.payload if isinstance(row.payload, dict) else {}
                    if row.object_type != "pipeline_run" or row_payload.get("source") != provider:
                        continue
                    external_id = str(row.external_id)
                    if external_id not in expected_ids:
                        continue
                    if external_id in matching:
                        duplicate_ids = True
                    matching[external_id] = row
                if (
                    set(matching) != expected_ids
                    or duplicate_ids
                    or any(
                        not _valid_pipeline_run_record(row, provider)
                        or str(row.workspace_id) != str(connection.workspace_id)
                        or str(row.project_id) != str(connection.project_id)
                        or str(row.connection_id) != str(connection.id)
                        or str(row.resource_id) != resource_id
                        or sync_started is None
                        or _utc(row.ingested_at) is None
                        or _utc(row.ingested_at) < sync_started
                        for row in matching.values()
                    )
                ):
                    reason = "One or more runs in the latest complete provider window are missing or invalid."
                else:
                    valid_records = sorted(
                        matching.values(),
                        key=lambda row: (_utc(row.source_updated_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                        reverse=True,
                    )

        inventories.append({
            "provider": provider,
            "evidence_kind": "pipeline_run",
            "resource_id": resource_id,
            "resource_name": _clean_title(resource.name),
            "status": "unavailable" if reason else "current",
            "record_count": len(valid_records) if reason is None else 0,
            "synced_at": _iso(latest_sync.completed_at) if latest_sync else None,
            "reason": reason,
        })
        if reason:
            continue
        for row in valid_records:
            evidence.append({
                "source_record": row,
                "provider": provider,
                "evidence_kind": "pipeline_run",
                "resource_name": _clean_title(resource.name),
                "resource_external_id": str(resource.external_id),
                "resource_url": resource.url,
                "title": _clean_title(row.title),
                "source_updated_at": _iso(row.source_updated_at),
                "fingerprint": provider_evidence_fingerprint(row),
            })

    return evidence, inventories


def _valid_pipeline_artifact(record: SourceRecord, provider: str, run_ids: set[str]) -> bool:
    payload = record.payload if isinstance(record.payload, dict) else {}
    name = payload.get("artifact_name")
    artifact_id = payload.get("artifact_id")
    size = payload.get("size_bytes")
    expired = payload.get("expired")
    if (
        record.object_type != "pipeline_artifact"
        or payload.get("source") != provider
        or not isinstance(payload.get("run_id"), str)
        or payload["run_id"] not in run_ids
        or not isinstance(artifact_id, str)
        or not artifact_id.isdigit()
        or not isinstance(name, str)
        or not name.strip()
        or len(name) > 180
        or (size is not None and (type(size) is not int or size < 0))
        or (expired is not None and type(expired) is not bool)
        or (provider == "github_actions" and (type(size) is not int or type(expired) is not bool))
        or (provider == "azure_pipelines" and expired is not None)
        or _utc(record.source_updated_at) is None
    ):
        return False
    artifact_type = payload.get("artifact_type")
    if artifact_type is not None and (not isinstance(artifact_type, str) or len(artifact_type) > 80):
        return False
    for field in ("artifact_created_at", "artifact_updated_at", "expires_at"):
        if payload.get(field) is not None and _payload_time(payload.get(field)) is None:
            return False
    for field, limit in (("branch", 255), ("revision", 128)):
        value = payload.get(field)
        if value is not None and (not isinstance(value, str) or len(value) > limit):
            return False
    return True


def current_provider_build_artifact_evidence(
    db: Session,
    projects: list[Project],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return non-expired Azure/GitHub build artifacts from complete selected run windows."""
    project_ids = [str(project.id) for project in projects]
    if not project_ids:
        return [], []

    selected = db.execute(
        select(IntegrationResource, IntegrationConnection)
        .join(IntegrationConnection, IntegrationConnection.id == IntegrationResource.connection_id)
        .where(
            IntegrationConnection.project_id.in_(project_ids),
            IntegrationConnection.status == "connected",
            IntegrationConnection.provider.in_((*_ARTIFACT_SOURCES, "github")),
            IntegrationResource.selected.is_(True),
            or_(
                and_(
                    IntegrationConnection.provider == "azure_pipelines",
                    IntegrationResource.resource_type == "ado_project",
                ),
                and_(
                    or_(IntegrationConnection.provider == "github_actions", and_(IntegrationConnection.provider == "github", IntegrationConnection.auth_type == "github_app")),
                    IntegrationResource.resource_type == "repository",
                ),
            ),
        )
        .order_by(IntegrationConnection.provider, IntegrationResource.name, IntegrationResource.id)
        .limit(MAX_PROVIDER_EVIDENCE_RESOURCES + 1)
    ).all()
    if len(selected) > MAX_PROVIDER_EVIDENCE_RESOURCES:
        return [], [{
            "provider": "selected_pipeline_sources",
            "evidence_kind": "build_artifact",
            "resource_id": None,
            "resource_name": "Selected pipeline sources",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
            "reason": "The selected pipeline-source inventory exceeds EngOS's artifact-evidence safety limit; narrow the selected resources.",
        }]
    if not selected:
        return [], []

    resource_ids = [str(resource.id) for resource, _connection in selected]
    connection_ids = list({str(connection.id) for _resource, connection in selected})
    ranked_syncs = (
        select(
            IntegrationSyncRun.id.label("sync_id"),
            func.row_number().over(
                partition_by=IntegrationSyncRun.connection_id,
                order_by=(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()),
            ).label("sync_rank"),
        )
        .where(IntegrationSyncRun.connection_id.in_(connection_ids))
        .subquery()
    )
    latest_syncs = db.scalars(
        select(IntegrationSyncRun)
        .join(ranked_syncs, IntegrationSyncRun.id == ranked_syncs.c.sync_id)
        .where(ranked_syncs.c.sync_rank == 1)
    ).all()
    sync_by_connection = {str(sync.connection_id): sync for sync in latest_syncs}
    marker_types = tuple({details[0] for details in _ARTIFACT_SOURCES.values()})
    run_marker_types = tuple({details[1] for details in _ARTIFACT_SOURCES.values()})
    rows = db.scalars(
        select(SourceRecord)
        .where(
            SourceRecord.project_id.in_(project_ids),
            SourceRecord.resource_id.in_(resource_ids),
            SourceRecord.object_type.in_((*marker_types, *run_marker_types, "pipeline_run", "pipeline_artifact")),
        )
        .order_by(SourceRecord.id)
        .limit(MAX_PROVIDER_EVIDENCE_RECORDS + 1)
    ).all()
    if len(rows) > MAX_PROVIDER_EVIDENCE_RECORDS:
        return [], [{
            "provider": "selected_pipeline_sources",
            "evidence_kind": "build_artifact",
            "resource_id": None,
            "resource_name": "Selected build-artifact evidence",
            "status": "unavailable",
            "record_count": 0,
            "synced_at": None,
            "reason": "The selected pipeline evidence exceeds EngOS's artifact-evidence safety limit; narrow the selected resources.",
        }]

    by_resource: dict[str, list[SourceRecord]] = {resource_id: [] for resource_id in resource_ids}
    for row in rows:
        if row.resource_id is not None:
            by_resource.setdefault(str(row.resource_id), []).append(row)

    evidence: list[dict[str, Any]] = []
    inventories: list[dict[str, Any]] = []
    for resource, connection in selected:
        provider = "github_actions" if connection.provider == "github" else str(connection.provider)
        (
            artifact_marker_type, run_marker_type, _resource_type,
            run_ids_key, run_count_key, run_complete_key, artifact_window_key,
        ) = _ARTIFACT_SOURCES[provider]
        resource_id = str(resource.id)
        latest_sync = sync_by_connection.get(str(connection.id))
        sync_started = _utc(latest_sync.started_at) if latest_sync else None
        reason: str | None = None
        run_marker: SourceRecord | None = None
        artifact_marker: SourceRecord | None = None
        resource_rows = by_resource.get(resource_id, [])
        if latest_sync is None:
            reason = "No provider sync has been recorded for this selected resource."
        elif latest_sync.status in {"queued", "running"}:
            reason = "The selected provider import is in progress; wait for it to finish."
        elif latest_sync.status != "completed" or latest_sync.started_at is None or latest_sync.completed_at is None:
            reason = "The latest provider sync did not complete successfully."
        else:
            run_markers = [
                row for row in resource_rows
                if row.object_type == run_marker_type
                and isinstance(row.payload, dict)
                and row.payload.get("source") == provider
            ]
            artifact_markers = [
                row for row in resource_rows
                if row.object_type == artifact_marker_type
                and isinstance(row.payload, dict)
                and row.payload.get("source") == provider
            ]
            marker_key = lambda row: (_utc(row.ingested_at) or datetime.min.replace(tzinfo=timezone.utc), row.id)
            run_marker = max(run_markers, key=marker_key, default=None)
            artifact_marker = max(artifact_markers, key=marker_key, default=None)
            run_marker_ingested = _utc(run_marker.ingested_at) if run_marker else None
            artifact_marker_ingested = _utc(artifact_marker.ingested_at) if artifact_marker else None
            if run_marker is None or artifact_marker is None:
                reason = "The latest provider sync has no complete build/run and artifact inventory markers."
            elif (
                sync_started is None
                or run_marker_ingested is None
                or artifact_marker_ingested is None
                or run_marker_ingested < sync_started
                or artifact_marker_ingested < sync_started
            ):
                reason = "The persisted build/run or artifact inventory predates the latest provider sync."

        source_run_ids: list[str] = []
        run_records_by_id: dict[str, SourceRecord] = {}
        expected_run_ids: list[str] = []
        if reason is None and run_marker is not None:
            run_payload = run_marker.payload if isinstance(run_marker.payload, dict) else {}
            raw_run_ids = run_payload.get(run_ids_key)
            if (
                str(run_payload.get("status") or "").casefold() != "completed"
                or run_payload.get(run_complete_key) is not True
                or not isinstance(raw_run_ids, list)
                or any(not isinstance(item, str) or not item.isdigit() for item in raw_run_ids)
                or len(raw_run_ids) > MAX_PROVIDER_SOURCE_RUNS_PER_RESOURCE
                or len(set(raw_run_ids)) != len(raw_run_ids)
                or type(run_payload.get(run_count_key)) is not int
                or run_payload.get(run_count_key) != len(raw_run_ids)
            ):
                reason = "The latest selected build/run window is incomplete or malformed."
            else:
                source_run_ids = raw_run_ids
                for row in resource_rows:
                    payload = row.payload if isinstance(row.payload, dict) else {}
                    if row.object_type != "pipeline_run" or payload.get("source") != provider:
                        continue
                    external_id = str(row.external_id)
                    if external_id in run_records_by_id:
                        reason = "The latest provider run inventory contains duplicate run records."
                        break
                    run_records_by_id[external_id] = row
                if reason is None and set(run_records_by_id) & set(source_run_ids) != set(source_run_ids):
                    reason = "One or more builds/runs in the latest complete provider window are missing."
                elif reason is None:
                    run_records_by_id = {run_id: run_records_by_id[run_id] for run_id in source_run_ids}
                    if any(
                        not _valid_pipeline_run_record(row, provider)
                        or sync_started is None
                        or _utc(row.ingested_at) is None
                        or _utc(row.ingested_at) < sync_started
                        for row in run_records_by_id.values()
                    ):
                        reason = "One or more builds/runs in the latest complete provider window are invalid."
                    else:
                        expected_run_ids = [
                            run_id for run_id in source_run_ids
                            if str((run_records_by_id[run_id].payload or {}).get("status") or "").casefold() == "completed"
                        ][:MAX_PROVIDER_ARTIFACT_RUNS_PER_RESOURCE]

        valid_records: list[SourceRecord] = []
        if reason is None and artifact_marker is not None:
            payload = artifact_marker.payload if isinstance(artifact_marker.payload, dict) else {}
            raw_artifact_ids = payload.get("artifact_ids")
            raw_artifact_run_ids = payload.get("build_run_ids")
            if (
                str(payload.get("status") or "").casefold() != "completed"
                or payload.get("artifact_inventory_complete") is not True
                or payload.get(artifact_window_key) is not True
                or not isinstance(raw_artifact_ids, list)
                or any(not isinstance(item, str) or not item.strip() for item in raw_artifact_ids)
                or len(raw_artifact_ids) > MAX_PROVIDER_PIPELINE_ARTIFACTS_PER_RESOURCE
                or len(set(raw_artifact_ids)) != len(raw_artifact_ids)
                or type(payload.get("artifacts_seen")) is not int
                or payload.get("artifacts_seen") != len(raw_artifact_ids)
                or not isinstance(raw_artifact_run_ids, list)
                or any(not isinstance(item, str) or not item.isdigit() for item in raw_artifact_run_ids)
                or len(raw_artifact_run_ids) > MAX_PROVIDER_ARTIFACT_RUNS_PER_RESOURCE
                or len(set(raw_artifact_run_ids)) != len(raw_artifact_run_ids)
                or raw_artifact_run_ids != expected_run_ids
                or type(payload.get("builds_checked")) is not int
                or payload.get("builds_checked") != len(expected_run_ids)
            ):
                reason = "The latest provider build-artifact inventory is incomplete or malformed."
            else:
                expected_artifact_ids = set(raw_artifact_ids)
                matching: dict[str, SourceRecord] = {}
                duplicate_ids = False
                target_run_ids = set(expected_run_ids)
                for row in resource_rows:
                    row_payload = row.payload if isinstance(row.payload, dict) else {}
                    external_id = str(row.external_id)
                    if (
                        row.object_type != "pipeline_artifact"
                        or row_payload.get("source") != provider
                        or external_id not in expected_artifact_ids
                    ):
                        continue
                    if external_id in matching:
                        duplicate_ids = True
                    matching[external_id] = row
                if (
                    set(matching) != expected_artifact_ids
                    or duplicate_ids
                    or any(not _valid_pipeline_artifact(row, provider, target_run_ids) for row in matching.values())
                    or any(
                        sync_started is None
                        or _utc(row.ingested_at) is None
                        or _utc(row.ingested_at) < sync_started
                        for row in matching.values()
                    )
                ):
                    reason = "One or more artifacts in the latest complete provider inventory are missing or invalid."
                else:
                    valid_records = sorted(
                        (row for row in matching.values() if (row.payload or {}).get("expired") is not True),
                        key=lambda row: (_utc(row.source_updated_at) or datetime.min.replace(tzinfo=timezone.utc), row.id),
                        reverse=True,
                    )

        inventories.append({
            "provider": provider,
            "evidence_kind": "build_artifact",
            "resource_id": resource_id,
            "resource_name": _clean_title(resource.name),
            "status": "unavailable" if reason else "current",
            "record_count": len(valid_records) if reason is None else 0,
            "synced_at": _iso(latest_sync.completed_at) if latest_sync else None,
            "reason": reason,
        })
        if reason:
            continue
        for row in valid_records:
            evidence.append({
                "source_record": row,
                "provider": provider,
                "evidence_kind": "build_artifact",
                "resource_name": _clean_title(resource.name),
                "title": _clean_title(row.title),
                "source_updated_at": _iso(row.source_updated_at),
                "fingerprint": provider_evidence_fingerprint(row),
            })

    return evidence, inventories


def current_provider_evidence(
    db: Session,
    projects: list[Project],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return current complete supported evidence from selected provider inventories."""
    test_evidence, test_inventories = current_provider_test_evidence(db, projects)
    security_evidence, security_inventories = current_provider_security_evidence(db, projects)
    deployment_evidence, deployment_inventories = current_provider_deployment_evidence(db, projects)
    pipeline_run_evidence, pipeline_run_inventories = current_provider_pipeline_run_evidence(db, projects)
    artifact_evidence, artifact_inventories = current_provider_build_artifact_evidence(db, projects)
    return (
        [*test_evidence, *security_evidence, *deployment_evidence, *pipeline_run_evidence, *artifact_evidence],
        [
            *test_inventories, *security_inventories, *deployment_inventories,
            *pipeline_run_inventories, *artifact_inventories,
        ],
    )
