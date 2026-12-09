"""Current, scope-safe evidence helpers for individual provider test results."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord


PROVIDER_TEST_RESULT_MARKERS = {
    "azure_pipelines": "azure_pipeline_test_case_result_sync",
    "testrail": "testrail_test_case_result_sync",
}
MAX_PROVIDER_TEST_RESULT_RECORDS_PER_SCOPE = 20_000


def provider_test_result_fingerprint(record: SourceRecord) -> str:
    """Fingerprint only normalized provider facts; re-syncing identical facts stays current."""
    payload = {
        "version": "provider-test-result-v1",
        "project_id": str(record.project_id),
        "workspace_id": str(record.workspace_id),
        "connection_id": str(record.connection_id),
        "resource_id": str(record.resource_id or ""),
        "external_id": str(record.external_id),
        "title": str(record.title or ""),
        "source_created_at": _datetime_text(record.source_created_at),
        "source_updated_at": _datetime_text(record.source_updated_at),
        "payload": record.payload if isinstance(record.payload, dict) else {},
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def current_provider_test_results(
    db: Session,
    project_ids: set[str] | list[str] | tuple[str, ...],
) -> dict[str, tuple[SourceRecord, str]]:
    """Return provider case-result records only from a complete, selected, latest successful sync."""
    normalized_project_ids = {str(item) for item in project_ids if str(item)}
    if not normalized_project_ids:
        return {}

    rows = db.execute(
        select(SourceRecord, IntegrationConnection, IntegrationResource)
        .join(IntegrationConnection, IntegrationConnection.id == SourceRecord.connection_id)
        .join(IntegrationResource, IntegrationResource.id == SourceRecord.resource_id)
        .where(
            SourceRecord.project_id.in_(normalized_project_ids),
            SourceRecord.object_type == "test_case_result",
            IntegrationConnection.project_id == SourceRecord.project_id,
            IntegrationConnection.workspace_id == SourceRecord.workspace_id,
            IntegrationResource.connection_id == SourceRecord.connection_id,
            IntegrationConnection.status == "connected",
            IntegrationResource.selected.is_(True),
        )
        .order_by(SourceRecord.project_id, SourceRecord.connection_id, SourceRecord.id)
        .limit(MAX_PROVIDER_TEST_RESULT_RECORDS_PER_SCOPE + 1)
    ).all()
    if len(rows) > MAX_PROVIDER_TEST_RESULT_RECORDS_PER_SCOPE:
        return {}
    if not rows:
        return {}

    connection_ids = {str(connection.id) for _record, connection, _resource in rows}
    resource_ids = {str(resource.id) for _record, _connection, resource in rows}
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
    syncs = db.scalars(
        select(IntegrationSyncRun)
        .join(ranked_syncs, ranked_syncs.c.sync_id == IntegrationSyncRun.id)
        .where(ranked_syncs.c.sync_rank == 1)
    ).all()
    latest_sync_by_connection = {str(sync.connection_id): sync for sync in syncs}

    markers = db.scalars(
        select(SourceRecord).where(
            SourceRecord.project_id.in_(normalized_project_ids),
            SourceRecord.connection_id.in_(connection_ids),
            SourceRecord.resource_id.in_(resource_ids),
            SourceRecord.object_type.in_(set(PROVIDER_TEST_RESULT_MARKERS.values())),
        )
    ).all()
    marker_by_resource = {
        (str(marker.connection_id), str(marker.resource_id)): marker
        for marker in markers
        if marker.resource_id is not None
    }

    current: dict[str, tuple[SourceRecord, str]] = {}
    for record, connection, resource in rows:
        provider = str(connection.provider or "").casefold()
        expected_marker_type = PROVIDER_TEST_RESULT_MARKERS.get(provider)
        latest_sync = latest_sync_by_connection.get(str(connection.id))
        marker = marker_by_resource.get((str(connection.id), str(resource.id)))
        data = record.payload if isinstance(record.payload, dict) else {}
        marker_data = marker.payload if marker is not None and isinstance(marker.payload, dict) else {}
        result_ids = marker_data.get("test_case_result_ids")
        run_ids = marker_data.get("test_case_result_run_ids")
        run_id = data.get("run_id")
        allowed_outcomes = {
            "passed", "failed", "error", "skipped", "blocked", "not_executed", "retest",
            "custom", "inconclusive", "warning", "in_progress", "not_impacted",
        }
        if (
            expected_marker_type is None
            or resource.resource_type != ("ado_project" if provider == "azure_pipelines" else "testrail_project")
            or record.object_type != "test_case_result"
            or data.get("source") != provider
            or marker is None
            or marker.object_type != expected_marker_type
            or marker.external_id != resource.external_id
            or marker_data.get("source") != provider
            or marker_data.get("status") != "completed"
            or marker_data.get("test_case_result_inventory_complete") is not True
            or not isinstance(result_ids, list)
            or not all(isinstance(item, str) for item in result_ids)
            or not all(re.fullmatch(r"[0-9a-f]{64}", item) for item in result_ids)
            or type(marker_data.get("test_case_results_seen")) is not int
            or len(result_ids) != marker_data.get("test_case_results_seen")
            or len(set(result_ids)) != len(result_ids)
            or result_ids.count(record.external_id) != 1
            or not isinstance(run_ids, list)
            or not all(isinstance(item, str) for item in run_ids)
            or type(marker_data.get("runs_checked")) is not int
            or len(run_ids) != marker_data.get("runs_checked")
            or len(set(run_ids)) != len(run_ids)
            or not isinstance(run_id, str)
            or run_ids.count(run_id) != 1
            or latest_sync is None
            or latest_sync.status != "completed"
            or latest_sync.completed_at is None
            or _utc(marker.ingested_at) < _utc(latest_sync.started_at)
            or data.get("state") != "completed"
            or data.get("outcome") not in allowed_outcomes
        ):
            continue
        current[str(record.id)] = (record, provider_test_result_fingerprint(record))
    return current


def _datetime_text(value: datetime | None) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _utc(value: datetime | None) -> datetime:
    if not isinstance(value, datetime):
        return datetime.min.replace(tzinfo=timezone.utc)
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).astimezone(timezone.utc)
