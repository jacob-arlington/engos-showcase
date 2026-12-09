"""Current, selected test evidence and its persisted QA review history."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    EvidenceArtifact,
    IntegrationConnection,
    IntegrationResource,
    Project,
    SourceRecord,
    TestReviewRecord,
)


def _timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    return None


def _fingerprint(values: dict[str, Any]) -> str:
    encoded = json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _safe_title(value: Any, fallback: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    return re.sub(r"\s+", " ", cleaned).strip()[:500] or fallback


def _nonnegative_int(value: Any) -> int | None:
    if type(value) is not int or value < 0:
        return None
    return value


def current_test_evidence(db: Session, projects: list[Project]) -> list[dict[str, Any]]:
    """Return reviewable uploads and complete selected provider test-run summaries."""
    project_ids = [project.id for project in projects]
    project_by_id = {project.id: project for project in projects}
    if not project_ids:
        return []

    selected_rows = db.execute(
        select(SourceRecord, IntegrationResource)
        .join(IntegrationConnection, IntegrationConnection.id == SourceRecord.connection_id)
        .join(IntegrationResource, IntegrationResource.id == SourceRecord.resource_id)
        .where(
            SourceRecord.project_id.in_(project_ids),
            SourceRecord.object_type.in_(("test_result", "azure_pipeline_sync")),
            IntegrationConnection.project_id == SourceRecord.project_id,
            IntegrationConnection.workspace_id == SourceRecord.workspace_id,
            IntegrationConnection.status == "connected",
            IntegrationResource.selected.is_(True),
        )
        .order_by(SourceRecord.source_updated_at.desc().nullslast(), SourceRecord.id.desc())
        .limit(5000)
    ).all()
    markers: dict[tuple[str, str], tuple[datetime, SourceRecord]] = {}
    for record, _resource in selected_rows:
        payload = record.payload if isinstance(record.payload, dict) else {}
        if record.object_type != "azure_pipeline_sync" or payload.get("source") != "azure_pipelines":
            continue
        resource_id = str(record.resource_id or "")
        updated = _timestamp(record.source_updated_at) or _timestamp(record.ingested_at)
        if not resource_id or updated is None:
            continue
        key = (record.project_id, resource_id)
        previous = markers.get(key)
        if previous is None or updated >= previous[0]:
            markers[key] = (updated, record)

    evidence: list[dict[str, Any]] = []
    for record, resource in selected_rows:
        payload = record.payload if isinstance(record.payload, dict) else {}
        if (
            record.object_type != "test_result"
            or payload.get("source") != "azure_pipelines"
            or str(payload.get("state") or "").casefold() != "completed"
            or payload.get("automated") is not True
            or payload.get("summary_complete") is not True
        ):
            continue
        resource_id = str(record.resource_id or "")
        latest = markers.get((record.project_id, resource_id))
        if latest is None:
            continue
        inventory = latest[1].payload if isinstance(latest[1].payload, dict) else {}
        inventory_ids = inventory.get("test_run_ids")
        if (
            str(inventory.get("status") or "").casefold() != "completed"
            or inventory.get("test_run_inventory_complete") is not True
            or not isinstance(inventory_ids, list)
            or str(record.external_id) not in {str(item) for item in inventory_ids}
        ):
            continue
        tests = _nonnegative_int(payload.get("tests"))
        passed = _nonnegative_int(payload.get("passed"))
        failed = _nonnegative_int(payload.get("failed"))
        if tests is None or tests < 1 or passed is None or failed is None or passed + failed > tests:
            continue
        evidence_id = f"{resource_id}:{record.external_id}"
        source_updated = _timestamp(record.source_updated_at)
        fingerprint = _fingerprint({
            "kind": "pipeline_test_run",
            "resource_id": resource_id,
            "external_id": str(record.external_id),
            "title": _safe_title(record.title, "Automated pipeline test run"),
            "source_updated_at": source_updated.isoformat() if source_updated else None,
            "tests": tests,
            "passed": passed,
            "failed": failed,
        })
        evidence.append({
            "project_id": record.project_id,
            "project_name": project_by_id[record.project_id].name,
            "evidence_kind": "pipeline_test_run",
            "evidence_id": evidence_id,
            "evidence_fingerprint": fingerprint,
            "title": _safe_title(record.title, "Automated pipeline test run"),
            "source_name": _safe_title(resource.name, "Azure Pipelines"),
            "test_count": tests,
            "passed_count": passed,
            "failed_count": failed,
            "error_count": None,
            "recorded_source_at": source_updated.isoformat() if source_updated else None,
        })

    # Reuse the same current-inventory and whole-run completeness checks as
    # Quality Trends. Import lazily because card metrics use this module.
    from app.project_card_metrics import _github_junit_quality_runs, _live_source_rows
    for project in projects:
        rows = _live_source_rows(db, project.id)
        runs, error = _github_junit_quality_runs(db, project, rows)
        if error:
            continue
        for record, tests, passed, completed in runs:
            payload = record.payload
            marker = next((row for row in rows if row.object_type == 'github_junit_sync'
                           and row.resource_id == record.resource_id), None)
            inventory = marker.payload if marker and isinstance(marker.payload, dict) else {}
            artifact_ids = inventory.get('artifact_ids')
            run_prefix = f"{payload.get('repository')}#{payload.get('run_id')}#"
            if (not isinstance(artifact_ids, list) or any(not isinstance(item, str) for item in artifact_ids)
                    or len(set(artifact_ids)) != len(artifact_ids)):
                continue
            run_artifacts = sorted(item for item in artifact_ids if item.startswith(run_prefix))
            if not run_artifacts:
                continue
            fingerprint = _fingerprint({
                'kind': 'github_actions_junit', 'resource_id': str(record.resource_id),
                'external_id': str(record.external_id), 'artifact_ids': run_artifacts,
                'completed_at': completed.isoformat(),
                'tests': tests, 'passed': passed, 'failures': payload['failures'],
                'errors': payload['errors'], 'skipped': payload['skipped'],
            })
            evidence.append({
                'project_id': project.id, 'project_name': project.name,
                'evidence_kind': 'pipeline_test_run',
                'evidence_id': f"{record.resource_id}:{record.external_id}",
                'evidence_fingerprint': fingerprint,
                'title': _safe_title(f"{payload.get('repository')} / GitHub Actions run {payload.get('run_id')}", 'GitHub Actions JUnit'),
                'source_name': 'GitHub Actions JUnit', 'test_count': tests,
                'passed_count': passed, 'failed_count': payload['failures'],
                'error_count': payload['errors'], 'skipped_count': payload['skipped'],
                'recorded_source_at': completed.isoformat(),
            })

    artifacts = db.scalars(
        select(EvidenceArtifact)
        .where(
            EvidenceArtifact.project_id.in_(project_ids),
            EvidenceArtifact.kind == "test_result",
            EvidenceArtifact.artifact_format == "junit",
        )
        .order_by(EvidenceArtifact.created_at.desc(), EvidenceArtifact.id.desc())
        .limit(1000)
    ).all()
    for artifact in artifacts:
        summary_root = artifact.summary_json if isinstance(artifact.summary_json, dict) else {}
        # Current uploads store parsed counts at the top level. Older saved
        # records may have nested counts; never mix a partial top-level record
        # with nested values when deciding whether evidence is complete.
        count_keys = {"tests", "passed", "failures", "errors", "skipped"}
        summary = summary_root if count_keys.intersection(summary_root) else summary_root.get("summary")
        if not isinstance(summary, dict):
            summary = {}
        tests = _nonnegative_int(summary.get("tests"))
        passed = _nonnegative_int(summary.get("passed"))
        failures = _nonnegative_int(summary.get("failures"))
        errors = _nonnegative_int(summary.get("errors"))
        skipped = _nonnegative_int(summary.get("skipped"))
        if (
            tests is None or tests < 1 or passed is None or failures is None
            or errors is None or skipped is None or passed + failures + errors + skipped != tests
        ):
            continue
        evidence.append({
            "project_id": artifact.project_id,
            "project_name": project_by_id[artifact.project_id].name,
            "evidence_kind": "junit_report",
            "evidence_id": artifact.id,
            "evidence_fingerprint": artifact.sha256,
            "title": _safe_title(artifact.file_name, "JUnit test report"),
            "source_name": "JUnit report",
            "test_count": tests,
            "passed_count": passed,
            "failed_count": failures,
            "error_count": errors,
            "skipped_count": skipped,
            "recorded_source_at": artifact.created_at.isoformat() if artifact.created_at else None,
        })
    evidence.sort(key=lambda item: (item["recorded_source_at"] or "", item["evidence_id"]), reverse=True)
    return evidence


def _review_summary(record: TestReviewRecord, *, show_comment: bool, is_current: bool) -> dict[str, Any]:
    return {
        "id": record.id,
        "project_id": record.project_id,
        "evidence_kind": record.evidence_kind,
        "evidence_id": record.evidence_id,
        "evidence_fingerprint": record.evidence_fingerprint,
        "evidence_title": record.evidence_title,
        "source_name": record.source_name,
        "test_count": record.test_count,
        "passed_count": record.passed_count,
        "failed_count": record.failed_count,
        "error_count": record.error_count,
        "decision": record.decision,
        "comment": record.comment if show_comment else "",
        "reviewer_name": record.reviewer_name,
        "recorded_at": record.recorded_at.isoformat() if record.recorded_at else None,
        "is_current": is_current,
    }


def _latest_reviews_for_current_evidence(
    db: Session,
    evidence: list[dict[str, Any]],
) -> dict[tuple[str, str, str, str], TestReviewRecord]:
    keys = list(dict.fromkeys(
        (
            str(item["project_id"]),
            str(item["evidence_kind"]),
            str(item["evidence_id"]),
            str(item["evidence_fingerprint"]),
        )
        for item in evidence
    ))
    latest_by_key: dict[tuple[str, str, str, str], TestReviewRecord] = {}
    for offset in range(0, len(keys), 200):
        chunk = keys[offset:offset + 200]
        matching_keys = or_(*[
            and_(
                TestReviewRecord.project_id == project_id,
                TestReviewRecord.evidence_kind == evidence_kind,
                TestReviewRecord.evidence_id == evidence_id,
                TestReviewRecord.evidence_fingerprint == evidence_fingerprint,
            )
            for project_id, evidence_kind, evidence_id, evidence_fingerprint in chunk
        ])
        ranked_reviews = (
            select(
                TestReviewRecord.id.label("review_id"),
                func.row_number().over(
                    partition_by=(
                        TestReviewRecord.project_id,
                        TestReviewRecord.evidence_kind,
                        TestReviewRecord.evidence_id,
                        TestReviewRecord.evidence_fingerprint,
                    ),
                    order_by=(TestReviewRecord.recorded_at.desc(), TestReviewRecord.id.desc()),
                ).label("review_position"),
            )
            .where(matching_keys)
            .subquery()
        )
        records = db.scalars(
            select(TestReviewRecord)
            .join(ranked_reviews, TestReviewRecord.id == ranked_reviews.c.review_id)
            .where(ranked_reviews.c.review_position == 1)
        ).all()
        for record in records:
            key = (record.project_id, record.evidence_kind, record.evidence_id, record.evidence_fingerprint)
            latest_by_key[key] = record
    return latest_by_key


def test_review_list(
    db: Session,
    projects: list[Project],
    *,
    current_user_id: str,
    viewer_role: str,
) -> dict[str, Any]:
    project_ids = [project.id for project in projects]
    if not project_ids:
        return {"can_review": False, "can_approve": False, "queue": [], "history": []}
    role = str(viewer_role or "").strip().casefold()
    can_review = role in {"qa engineer", "qa lead", "admin", "administrator"}
    can_approve = role in {"qa lead", "admin", "administrator"}
    show_comments = can_review
    evidence = current_test_evidence(db, projects)
    current_by_key = {
        (item["project_id"], item["evidence_kind"], item["evidence_id"], item["evidence_fingerprint"]): item
        for item in evidence
    }
    history_records = db.scalars(
        select(TestReviewRecord)
        .where(TestReviewRecord.project_id.in_(project_ids))
        .order_by(TestReviewRecord.recorded_at.desc(), TestReviewRecord.id.desc())
        .limit(200)
    ).all()
    latest_by_key: dict[tuple[str, str, str, str], TestReviewRecord] = {}
    for record in history_records:
        key = (record.project_id, record.evidence_kind, record.evidence_id, record.evidence_fingerprint)
        latest_by_key.setdefault(key, record)

    queue: list[dict[str, Any]] = []
    for item in evidence:
        key = (item["project_id"], item["evidence_kind"], item["evidence_id"], item["evidence_fingerprint"])
        previous = latest_by_key.get(key)
        if previous is not None and previous.decision in {"approved", "rejected"}:
            continue
        queue.append({
            **item,
            "latest_decision": previous.decision if previous else None,
            "latest_reviewer": previous.reviewer_name if previous else None,
            "latest_recorded_at": previous.recorded_at.isoformat() if previous and previous.recorded_at else None,
            "latest_comment": previous.comment if previous and show_comments else "",
        })

    history = []
    for record in history_records:
        key = (record.project_id, record.evidence_kind, record.evidence_id, record.evidence_fingerprint)
        current = current_by_key.get(key)
        item = {
            **_review_summary(record, show_comment=show_comments or record.reviewer_id == current_user_id,
                              is_current=current is not None),
            "project_name": next((project.name for project in projects if project.id == record.project_id), "Project"),
        }
        if current is not None and 'skipped_count' in current:
            item['skipped_count'] = current['skipped_count']
        history.append(item)
    return {"can_review": can_review, "can_approve": can_approve, "queue": queue, "history": history}


def test_review_card_metric(db: Session, projects: list[Project], *, workspace_id: str | None = None) -> dict[str, Any]:
    title = "Test Review Record"
    project_ids = [project.id for project in projects]
    if not project_ids:
        reason = "No project is available in this scope for test-review data."
        return _test_review_metric_na(title, reason, workspace_id)
    evidence = current_test_evidence(db, projects)
    latest = db.scalar(
        select(TestReviewRecord)
        .where(TestReviewRecord.project_id.in_(project_ids))
        .order_by(TestReviewRecord.recorded_at.desc(), TestReviewRecord.id.desc())
        .limit(1)
    )
    if not evidence and latest is None:
        reason = "No current selected Azure Pipelines test runs, GitHub Actions JUnit runs, uploaded JUnit reports, or persisted test-review decisions are available."
        return _test_review_metric_na(title, reason, workspace_id, projects[0].id if len(projects) == 1 else None)

    current_keys = {
        (item["project_id"], item["evidence_kind"], item["evidence_id"], item["evidence_fingerprint"])
        for item in evidence
    }
    latest_by_key = _latest_reviews_for_current_evidence(db, evidence)
    current_decision_count = len(latest_by_key)
    current_evidence_count = len(evidence)
    review_coverage = (
        f"{current_decision_count} / {current_evidence_count} ({current_decision_count * 100 / current_evidence_count:.1f}%)"
        if current_evidence_count
        else "N/A · no current reviewable evidence"
    )
    review_record_count = int(
        db.scalar(
            select(func.count())
            .select_from(TestReviewRecord)
            .where(TestReviewRecord.project_id.in_(project_ids))
        )
        or 0
    )
    queue_count = sum(
        1 for item in evidence
        if (
            (record := latest_by_key.get((item["project_id"], item["evidence_kind"], item["evidence_id"], item["evidence_fingerprint"]))) is None
            or record.decision == "needs_changes"
        )
    )
    record_is_current = bool(latest and (
        latest.project_id,
        latest.evidence_kind,
        latest.evidence_id,
        latest.evidence_fingerprint,
    ) in current_keys)
    if latest is not None:
        value = latest.decision.replace("_", " ").title()
        reviewer = latest.reviewer_name or "Former reviewer"
        recorded = latest.recorded_at.isoformat() if latest.recorded_at else "N/A"
        source = f"{latest.source_name} · {latest.evidence_title}"
        review_label = f"{latest.decision.replace('_', ' ').title()} · {'current evidence' if record_is_current else 'historical evidence'}"
        project_id = latest.project_id if len(projects) == 1 else None
    else:
        value = "Pending"
        reviewer = "N/A"
        recorded = "N/A"
        item = evidence[0]
        source = f"{item['source_name']} · {item['title']}"
        review_label = "Pending · no persisted decision yet"
        project_id = item["project_id"] if len(projects) == 1 else None
    details = [
        {"label": "Review status", "value": review_label},
        {"label": "Reviewer", "value": reviewer},
        {"label": "Recorded at", "value": recorded},
        {"label": "Record source", "value": source},
        {"label": "Current review coverage", "value": review_coverage},
        {"label": "Open review items", "value": str(queue_count) if evidence else "N/A · no current reviewable evidence"},
    ]
    provenance = {
        "source": "persisted_test_review_records_and_current_selected_test_evidence",
        "formula": "show the latest persisted reviewer decision without making a release decision; coverage matches each current complete selected Azure automated test run, complete GitHub Actions JUnit run, or validated uploaded JUnit summary by evidence fingerprint, while the open queue excludes only current evidence with an approved/rejected decision",
        "record_count": review_record_count,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }
    if workspace_id:
        provenance["workspace_id"] = workspace_id
    if project_id:
        provenance["project_id"] = project_id
    return {
        "id": "test_review_record",
        "title": title,
        "metric": {"value": value, "label": "latest persisted QA decision" if latest else "current evidence awaiting QA review"},
        "description": "The latest persisted QA review is displayed separately from release approval. Queue evidence is restricted to current, selected, complete Azure test-run and GitHub Actions JUnit inventories and validated JUnit uploads.",
        "status_line": "API-calculated persisted QA review state",
        "source": "project_live_data",
        "provenance": provenance,
        "details": details,
    }


def _test_review_metric_na(
    title: str,
    reason: str,
    workspace_id: str | None,
    project_id: str | None = None,
) -> dict[str, Any]:
    provenance: dict[str, Any] = {
        "source": "persisted_test_review_records_and_current_selected_test_evidence",
        "reason": reason,
        "record_count": 0,
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }
    if workspace_id:
        provenance["workspace_id"] = workspace_id
    if project_id:
        provenance["project_id"] = project_id
    return {
        "id": "test_review_record",
        "title": title,
        "metric": {"value": "N/A", "label": "review decision"},
        "description": reason,
        "status_line": "No current review evidence or persisted decisions",
        "source": "project_live_data",
        "provenance": provenance,
        "details": [
            {"label": "Review status", "value": "N/A"},
            {"label": "Reviewer", "value": "N/A"},
            {"label": "Recorded at", "value": "N/A"},
            {"label": "Record source", "value": "N/A · no current test evidence"},
            {"label": "Current review coverage", "value": "N/A · no current reviewable evidence"},
            {"label": "Open review items", "value": "N/A · no current reviewable evidence"},
        ],
    }
