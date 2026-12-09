from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import _current_generated_case_fingerprint, ensure_user, record_audit, require_workspace_access
from app.agent_task_tracking import fail_queued_agent_task, queue_agent_task
from app.auth import current_principal
from app.authorization_policy import AUTOMATION_GENERATOR_ROLES, AUTOMATION_REVIEW_ASSIGNERS
from app.automation_artifacts import (
    AUTOMATION_ARTIFACT_GENERATION_VERSION,
    automation_artifact_fingerprint,
    automation_artifact_assignment_view,
    automation_artifact_review_fingerprint,
    automation_artifact_review_view,
    configured_test_framework,
    latest_automation_artifact_assignments,
    latest_automation_artifact_reviews,
)
from app.database import get_db
from app.generated_case_review import (
    GENERATED_CASE_APPROVER_ROLES,
    GENERATED_CASE_REVIEWER_ROLES,
    latest_generated_case_reviews,
)
from app.models import (
    AutomationExecutionLink,
    EvidenceArtifact,
    GeneratedAutomationArtifact,
    GeneratedAutomationArtifactAssignment,
    GeneratedAutomationArtifactReview,
    GeneratedTestCase,
    Project,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.provider_test_result_evidence import current_provider_test_results
from app.schemas import (
    AutomationArtifactAssignmentInput,
    AutomationArtifactCreateInput,
    AutomationArtifactReviewInput,
    AutomationExecutionLinkInput,
    Principal,
)
from app.worker import generate_automation_artifact


router = APIRouter(prefix="/api")
MAX_AUTOMATION_PROVIDER_EVIDENCE = 1000


def _current_approved_case_fingerprint(db: Session, case: GeneratedTestCase) -> str | None:
    fingerprint = _current_generated_case_fingerprint(db, case)
    if fingerprint is None:
        return None
    review = latest_generated_case_reviews(db, {str(case.id)}).get(str(case.id))
    if review is None or review.review_fingerprint != fingerprint or review.decision != "approved":
        return None
    return fingerprint


def _current_artifact_review_fingerprint(db: Session, artifact: GeneratedAutomationArtifact) -> str | None:
    case = db.get(GeneratedTestCase, artifact.test_case_id)
    project = db.get(Project, artifact.project_id)
    if case is None or project is None or case.project_id != project.id:
        return None
    case_fingerprint = _current_approved_case_fingerprint(db, case)
    if case_fingerprint is None:
        return None
    try:
        framework, language = configured_test_framework(project.configuration or {}, artifact.framework, artifact.language)
    except ValueError:
        return None
    expected_source = automation_artifact_fingerprint(case_fingerprint, framework, language)
    if (
        artifact.generation_version != AUTOMATION_ARTIFACT_GENERATION_VERSION
        or artifact.source_fingerprint != expected_source
    ):
        return None
    return automation_artifact_review_fingerprint(artifact)


def _automation_artifact_view(
    db: Session,
    artifact: GeneratedAutomationArtifact,
    review: GeneratedAutomationArtifactReview | None,
    current_provider_results: dict[str, tuple[SourceRecord, str]] | None = None,
    assignment: GeneratedAutomationArtifactAssignment | None = None,
) -> dict:
    current_fingerprint = _current_artifact_review_fingerprint(db, artifact)
    current = current_fingerprint is not None
    evidence_links = db.execute(
        select(AutomationExecutionLink, EvidenceArtifact, SourceRecord)
        .outerjoin(EvidenceArtifact, EvidenceArtifact.id == AutomationExecutionLink.evidence_artifact_id)
        .outerjoin(SourceRecord, SourceRecord.id == AutomationExecutionLink.source_record_id)
        .where(AutomationExecutionLink.automation_artifact_id == artifact.id)
        .order_by(AutomationExecutionLink.created_at.desc(), AutomationExecutionLink.id.desc())
        .limit(50)
    ).all()
    current_provider_results = current_provider_results or {}
    return {
        "id": artifact.id,
        "test_case_id": artifact.test_case_id,
        "project_id": artifact.project_id,
        "framework": artifact.framework,
        "language": artifact.language,
        "file_name": artifact.file_name,
        "source_code": artifact.source_code,
        "missing_context": artifact.missing_context_json if isinstance(artifact.missing_context_json, list) else [],
        "status": artifact.status if current else "stale",
        "stored_status": artifact.status,
        "stale": not current,
        "generation_model": artifact.generation_model,
        "error_message": artifact.error_message,
        "created_at": artifact.created_at.isoformat() if artifact.created_at else None,
        "updated_at": artifact.updated_at.isoformat() if artifact.updated_at else None,
        "review": automation_artifact_review_view(review, current_fingerprint=current_fingerprint),
        "assignment": automation_artifact_assignment_view(assignment, current_fingerprint=current_fingerprint),
        "execution_status": "Not executed by EngOS; linked outcomes come from uploaded JUnit or current connected-provider test results.",
        "execution_links": [
            {
                "id": link.id,
                "evidence_artifact_id": link.evidence_artifact_id,
                "source_record_id": link.source_record_id,
                "evidence_file_name": (
                    evidence.file_name if evidence is not None else
                    f"{(source.payload or {}).get('source', 'Provider')} · {source.title}" if source is not None else
                    "Unavailable evidence source"
                ),
                "evidence_sha256": link.evidence_sha256,
                "case_key": link.case_key,
                "outcome": link.outcome,
                "link_reason": link.link_reason,
                "linked_by_name": link.linked_by_name,
                "linked_at": link.created_at.isoformat() if link.created_at else None,
                "is_current": (
                    (
                        evidence is not None
                        and evidence.sha256 == link.evidence_sha256
                        and evidence.kind == "test_result"
                        and evidence.artifact_format == "junit"
                    )
                    or (
                        source is not None
                        and source.project_id == link.project_id
                        and source.workspace_id == link.workspace_id
                        and source.external_id == link.case_key
                        and current_provider_results.get(str(source.id), (None, None))[1] == link.evidence_sha256
                    )
                ),
            }
            for link, evidence, source in evidence_links
        ],
    }


def _artifact_queue(db: Session, *, project_id: str | None = None, workspace_id: str | None = None) -> dict:
    query = select(GeneratedAutomationArtifact)
    if project_id:
        query = query.where(GeneratedAutomationArtifact.project_id == project_id)
    if workspace_id:
        query = query.where(GeneratedAutomationArtifact.workspace_id == workspace_id)
    rows = db.scalars(
        query.order_by(GeneratedAutomationArtifact.created_at.desc(), GeneratedAutomationArtifact.id.desc()).limit(101)
    ).all()
    artifacts = rows[:100]
    reviews = latest_automation_artifact_reviews(db, {str(item.id) for item in artifacts})
    assignments = latest_automation_artifact_assignments(db, {str(item.id) for item in artifacts})
    current_provider_results = current_provider_test_results(
        db,
        {str(item.project_id) for item in artifacts},
    )
    return {
        "automation_artifacts": [
            _automation_artifact_view(
                db,
                item,
                reviews.get(str(item.id)),
                current_provider_results,
                assignments.get(str(item.id)),
            )
            for item in artifacts
        ],
        "truncated": len(rows) > 100,
    }


def _automation_reviewer_candidates(db: Session, workspace_id: str) -> tuple[list[dict[str, str]], bool]:
    rows = db.execute(
        select(User, WorkspaceMembership)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(
            WorkspaceMembership.workspace_id == workspace_id,
            User.is_active.is_(True),
            func.lower(func.trim(WorkspaceMembership.role)).in_(GENERATED_CASE_REVIEWER_ROLES),
        )
        .order_by(User.display_name, User.id)
        .limit(101)
    ).all()
    return (
        [
            {"id": user.id, "display_name": user.display_name, "role": membership.role}
            for user, membership in rows[:100]
        ],
        len(rows) > 100,
    )


def _automation_evidence_reports(db: Session, *, project_id: str | None = None, workspace_id: str | None = None) -> dict:
    query = select(EvidenceArtifact, Project.name).join(Project, Project.id == EvidenceArtifact.project_id).where(
        EvidenceArtifact.artifact_format == "junit",
        EvidenceArtifact.kind == "test_result",
    )
    if project_id:
        query = query.where(EvidenceArtifact.project_id == project_id)
    if workspace_id:
        query = query.where(EvidenceArtifact.workspace_id == workspace_id)
    rows = db.execute(
        query.order_by(EvidenceArtifact.created_at.desc(), EvidenceArtifact.id.desc()).limit(51)
    ).all()
    reports = []
    for evidence, project_name in rows[:50]:
        summary = evidence.summary_json if isinstance(evidence.summary_json, dict) else {}
        cases = summary.get("test_cases")
        if summary.get("test_cases_truncated") != 0 or not isinstance(cases, list):
            continue
        valid_cases = [
            {
                "case_key": item.get("case_key"),
                "classname": str(item.get("classname") or "")[:180],
                "name": str(item.get("name") or "")[:180],
                "outcome": item.get("outcome"),
            }
            for item in cases
            if isinstance(item, dict)
            and isinstance(item.get("case_key"), str)
            and len(item["case_key"]) == 64
            and item.get("outcome") in {"passed", "failed", "error", "skipped"}
        ]
        key_counts: dict[str, int] = {}
        for item in valid_cases:
            key_counts[item["case_key"]] = key_counts.get(item["case_key"], 0) + 1
        unique_cases = [item for item in valid_cases if key_counts[item["case_key"]] == 1]
        reports.append({
            "id": evidence.id,
            "project_id": evidence.project_id,
            "project_name": project_name,
            "file_name": evidence.file_name,
            "sha256": evidence.sha256,
            "created_at": evidence.created_at.isoformat() if evidence.created_at else None,
            "test_cases": unique_cases,
            "ambiguous_case_count": len(valid_cases) - len(unique_cases),
        })
    if project_id:
        scoped_project_ids = {str(project_id)}
    else:
        scoped_project_ids = {
            str(value)
            for value in db.scalars(select(Project.id).where(Project.workspace_id == workspace_id)).all()
        }
    current_results = current_provider_test_results(db, scoped_project_ids)
    project_names = {
        str(item.id): str(item.name)
        for item in db.scalars(select(Project).where(Project.id.in_(scoped_project_ids))).all()
    } if scoped_project_ids else {}
    linkable_results = [
        (record, fingerprint)
        for record, fingerprint in current_results.values()
        if isinstance(record.payload, dict)
        and record.payload.get("outcome") in {"passed", "failed", "error", "skipped"}
    ]
    def result_order(item: tuple[SourceRecord, str]) -> tuple[float, str]:
        observed_at = item[0].source_updated_at or item[0].ingested_at
        if observed_at is None:
            timestamp = float("-inf")
        else:
            normalized = observed_at.replace(tzinfo=timezone.utc) if observed_at.tzinfo is None else observed_at
            timestamp = normalized.timestamp()
        return timestamp, str(item[0].id)

    linkable_results.sort(key=result_order, reverse=True)
    provider_results = []
    for record, fingerprint in linkable_results[:MAX_AUTOMATION_PROVIDER_EVIDENCE]:
        payload = record.payload if isinstance(record.payload, dict) else {}
        provider_results.append({
            "source_record_id": str(record.id),
            "project_id": str(record.project_id),
            "project_name": project_names.get(str(record.project_id), "Project"),
            "provider": str(payload.get("source") or "provider"),
            "case_key": str(record.external_id),
            "name": str(record.title or "Provider test result")[:500],
            "outcome": str(payload.get("outcome")),
            "provider_outcome": str(payload.get("provider_outcome") or payload.get("provider_status") or "")[:80],
            "completed_at": record.source_updated_at.isoformat() if record.source_updated_at else None,
            "evidence_sha256": fingerprint,
        })
    return {
        "junit_reports": reports,
        "provider_results": provider_results,
        "truncated": len(rows) > 50 or len(linkable_results) > MAX_AUTOMATION_PROVIDER_EVIDENCE,
    }


@router.get("/projects/{project_id}/automation-artifacts")
def list_project_automation_artifacts(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    membership = require_workspace_access(db, user, project.workspace_id)
    db.commit()
    role = str(membership.role or "").strip().casefold()
    can_assign = user.is_active and role in AUTOMATION_REVIEW_ASSIGNERS
    reviewers, reviewers_truncated = _automation_reviewer_candidates(db, project.workspace_id) if can_assign else ([], False)
    return {
        "can_generate": user.is_active and role in AUTOMATION_GENERATOR_ROLES,
        "can_review": user.is_active and role in GENERATED_CASE_REVIEWER_ROLES,
        "can_approve": user.is_active and role in GENERATED_CASE_APPROVER_ROLES,
        "can_assign": can_assign,
        "viewer_user_id": user.id,
        "reviewers": reviewers,
        "reviewers_truncated": reviewers_truncated,
        **_artifact_queue(db, project_id=project.id),
    }


@router.get("/workspaces/{workspace_id}/automation-artifacts")
def list_workspace_automation_artifacts(
    workspace_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    db.commit()
    role = str(membership.role or "").strip().casefold()
    can_assign = user.is_active and role in AUTOMATION_REVIEW_ASSIGNERS
    reviewers, reviewers_truncated = _automation_reviewer_candidates(db, workspace_id) if can_assign else ([], False)
    return {
        "can_generate": user.is_active and role in AUTOMATION_GENERATOR_ROLES,
        "can_review": user.is_active and role in GENERATED_CASE_REVIEWER_ROLES,
        "can_approve": user.is_active and role in GENERATED_CASE_APPROVER_ROLES,
        "can_assign": can_assign,
        "viewer_user_id": user.id,
        "reviewers": reviewers,
        "reviewers_truncated": reviewers_truncated,
        **_artifact_queue(db, workspace_id=workspace_id),
    }


@router.get("/projects/{project_id}/automation-evidence")
def list_project_automation_evidence(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    require_workspace_access(db, user, project.workspace_id)
    db.commit()
    return _automation_evidence_reports(db, project_id=project.id)


@router.get("/workspaces/{workspace_id}/automation-evidence")
def list_workspace_automation_evidence(
    workspace_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    db.commit()
    return _automation_evidence_reports(db, workspace_id=workspace_id)


@router.post("/ri/test-cases/{test_case_id}/automation-artifacts", status_code=status.HTTP_202_ACCEPTED)
def create_automation_artifact(
    test_case_id: str,
    payload: AutomationArtifactCreateInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    case = db.scalar(
        select(GeneratedTestCase).where(GeneratedTestCase.id == test_case_id).with_for_update()
    )
    if case is None:
        raise HTTPException(status_code=404, detail="Generated test case not found")
    membership = require_workspace_access(db, user, case.workspace_id)
    role = str(membership.role or "").strip().casefold()
    if not user.is_active or role not in AUTOMATION_GENERATOR_ROLES:
        raise HTTPException(status_code=403, detail="Automation generation requires an active QA, SDET, Developer, or Admin workspace member.")
    if str(case.status or "").casefold() != "draft":
        raise HTTPException(status_code=409, detail="Only a current RI-generated test case can receive an automation draft.")
    current_case_fingerprint = _current_approved_case_fingerprint(db, case)
    if current_case_fingerprint is None:
        raise HTTPException(status_code=409, detail="Automation can be generated only from a current RI test case with an active QA approval.")
    project = db.get(Project, case.project_id)
    if project is None:
        raise HTTPException(status_code=409, detail="The generated test case project is unavailable.")
    try:
        framework, language = configured_test_framework(project.configuration or {}, payload.framework, payload.language)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    source_fingerprint = automation_artifact_fingerprint(current_case_fingerprint, framework, language)
    existing = db.scalar(
        select(GeneratedAutomationArtifact).where(
            GeneratedAutomationArtifact.test_case_id == case.id,
            GeneratedAutomationArtifact.source_fingerprint == source_fingerprint,
            GeneratedAutomationArtifact.status.in_(("queued", "running", "draft", "needs_context")),
        )
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="An automation artifact already exists for this approved case and framework/language pair.")

    artifact = GeneratedAutomationArtifact(
        workspace_id=case.workspace_id,
        project_id=case.project_id,
        test_case_id=case.id,
        requested_by_user_id=user.id,
        source_fingerprint=source_fingerprint,
        generation_version=AUTOMATION_ARTIFACT_GENERATION_VERSION,
        framework=framework,
        language=language,
        status="queued",
    )
    db.add(artifact)
    db.flush()
    agent_task = queue_agent_task(
        db,
        workspace_id=artifact.workspace_id,
        project_id=artifact.project_id,
        requested_by_user_id=user.id,
        task_type="automation_generation",
        source_id=artifact.id,
    )
    record_audit(db, user, "automation_artifact.queued", "generated_automation_artifact", artifact.id, {
        "test_case_id": case.id,
        "framework": framework,
        "language": language,
        "source_fingerprint": source_fingerprint,
    })
    db.commit()
    db.refresh(artifact)
    try:
        generate_automation_artifact.delay(artifact.id)
    except Exception:
        artifact.status = "failed"
        artifact.error_message = "The automation worker could not be reached. Retry generation."
        artifact.updated_at = datetime.now(timezone.utc)
        fail_queued_agent_task(db, agent_task.id)
        db.commit()
        raise HTTPException(status_code=503, detail="Automation generation is temporarily unavailable; the request is saved for retry.") from None
    return _automation_artifact_view(db, artifact, None)


@router.post("/automation-artifacts/{artifact_id}/assignments", status_code=status.HTTP_201_CREATED)
def assign_automation_reviewer(
    artifact_id: str,
    payload: AutomationArtifactAssignmentInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    artifact = db.scalar(
        select(GeneratedAutomationArtifact).where(GeneratedAutomationArtifact.id == artifact_id).with_for_update()
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Automation artifact not found")
    membership = require_workspace_access(db, user, artifact.workspace_id)
    role = str(membership.role or "").strip().casefold()
    if not user.is_active or role not in AUTOMATION_REVIEW_ASSIGNERS:
        raise HTTPException(status_code=403, detail="Only an active QA Lead or Admin can assign automation reviewers.")
    if artifact.status != "draft":
        raise HTTPException(status_code=409, detail="Only complete automation drafts can be assigned for review.")
    assignment_fingerprint = _current_artifact_review_fingerprint(db, artifact)
    if assignment_fingerprint is None:
        raise HTTPException(status_code=409, detail="The automation source or its approved RI case is stale; regenerate before assigning review.")

    previous_review = latest_automation_artifact_reviews(db, {str(artifact.id)}).get(str(artifact.id))
    if (
        previous_review is not None
        and previous_review.review_fingerprint == assignment_fingerprint
        and previous_review.decision in {"approved", "rejected"}
    ):
        raise HTTPException(status_code=409, detail="A final QA decision is already recorded for this automation artifact.")

    assigned_to: User | None = None
    action = "unassigned"
    if payload.assigned_user_id is not None:
        reviewer_row = db.execute(
            select(User, WorkspaceMembership)
            .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
            .where(
                User.id == payload.assigned_user_id,
                User.is_active.is_(True),
                WorkspaceMembership.workspace_id == artifact.workspace_id,
                func.lower(func.trim(WorkspaceMembership.role)).in_(GENERATED_CASE_REVIEWER_ROLES),
            )
        ).first()
        if reviewer_row is None:
            raise HTTPException(status_code=404, detail="Assignee must be an active QA reviewer in this workspace.")
        assigned_to = reviewer_row[0]
        action = "assigned"

    latest_assignment = latest_automation_artifact_assignments(db, {str(artifact.id)}).get(str(artifact.id))
    if (
        latest_assignment is not None
        and latest_assignment.assignment_fingerprint == assignment_fingerprint
        and latest_assignment.action == action
        and latest_assignment.assigned_to_user_id == (assigned_to.id if assigned_to else None)
    ):
        raise HTTPException(status_code=409, detail="This reviewer assignment is already recorded for the current automation source.")

    assignment = GeneratedAutomationArtifactAssignment(
        workspace_id=artifact.workspace_id,
        project_id=artifact.project_id,
        automation_artifact_id=artifact.id,
        assigned_to_user_id=assigned_to.id if assigned_to else None,
        assigned_to_name=assigned_to.display_name if assigned_to else "",
        assigned_by_user_id=user.id,
        assigned_by_name=user.display_name,
        assignment_fingerprint=assignment_fingerprint,
        action=action,
    )
    db.add(assignment)
    record_audit(db, user, f"automation_artifact.{action}", "generated_automation_artifact", artifact.id, {
        "assigned_user_id": assigned_to.id if assigned_to else None,
        "assignment_fingerprint": assignment_fingerprint,
    })
    db.commit()
    db.refresh(assignment)
    return {
        "id": artifact.id,
        "assignment": automation_artifact_assignment_view(assignment, current_fingerprint=assignment_fingerprint),
    }


@router.post("/automation-artifacts/{artifact_id}/reviews", status_code=status.HTTP_201_CREATED)
def review_automation_artifact(
    artifact_id: str,
    payload: AutomationArtifactReviewInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    artifact = db.scalar(
        select(GeneratedAutomationArtifact).where(GeneratedAutomationArtifact.id == artifact_id).with_for_update()
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Automation artifact not found")
    membership = require_workspace_access(db, user, artifact.workspace_id)
    role = str(membership.role or "").strip().casefold()
    if not user.is_active or role not in GENERATED_CASE_REVIEWER_ROLES:
        raise HTTPException(status_code=403, detail="Automation reviews require an active QA Engineer, QA Lead, or Admin workspace member.")
    if payload.decision in {"approved", "rejected"} and role not in GENERATED_CASE_APPROVER_ROLES:
        raise HTTPException(status_code=403, detail="Only a QA Lead or Admin can approve or reject automation code.")
    if artifact.status != "draft":
        raise HTTPException(status_code=409, detail="Only complete generated automation drafts can be reviewed.")
    review_fingerprint = _current_artifact_review_fingerprint(db, artifact)
    if review_fingerprint is None:
        raise HTTPException(status_code=409, detail="The approved RI case or configured framework changed; regenerate before reviewing this artifact.")
    assignment = latest_automation_artifact_assignments(db, {str(artifact.id)}).get(str(artifact.id))
    if (
        assignment is not None
        and assignment.assignment_fingerprint == review_fingerprint
        and assignment.action == "assigned"
        and assignment.assigned_to_user_id != user.id
        and role not in GENERATED_CASE_APPROVER_ROLES
    ):
        raise HTTPException(status_code=403, detail="Only the assigned QA reviewer or a QA Lead/Admin can review this automation artifact.")
    comment = " ".join(str(payload.comment or "").split())
    if payload.decision in {"rejected", "needs_changes"} and not comment:
        raise HTTPException(status_code=422, detail="Add a review comment when rejecting automation or requesting changes.")
    previous = latest_automation_artifact_reviews(db, {str(artifact.id)}).get(str(artifact.id))
    if previous is not None and previous.review_fingerprint == review_fingerprint:
        if previous.decision in {"approved", "rejected"}:
            raise HTTPException(status_code=409, detail="This automation artifact already has a final review decision.")
        if previous.decision == payload.decision:
            raise HTTPException(status_code=409, detail="This automation review decision is already recorded.")
    review = GeneratedAutomationArtifactReview(
        workspace_id=artifact.workspace_id,
        project_id=artifact.project_id,
        automation_artifact_id=artifact.id,
        reviewer_id=user.id,
        reviewer_name=user.display_name,
        review_fingerprint=review_fingerprint,
        decision=payload.decision,
        comment=comment,
    )
    db.add(review)
    record_audit(db, user, "automation_artifact.reviewed", "generated_automation_artifact", artifact.id, {
        "decision": payload.decision,
        "review_fingerprint": review_fingerprint,
    })
    db.commit()
    db.refresh(review)
    return {
        "id": artifact.id,
        "review": automation_artifact_review_view(review, current_fingerprint=review_fingerprint),
    }


@router.post("/automation-artifacts/{artifact_id}/execution-links", status_code=status.HTTP_201_CREATED)
def link_automation_execution(
    artifact_id: str,
    payload: AutomationExecutionLinkInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    artifact = db.scalar(
        select(GeneratedAutomationArtifact).where(GeneratedAutomationArtifact.id == artifact_id).with_for_update()
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Automation artifact not found")
    membership = require_workspace_access(db, user, artifact.workspace_id)
    role = str(membership.role or "").strip().casefold()
    if not user.is_active or role not in GENERATED_CASE_APPROVER_ROLES:
        raise HTTPException(status_code=403, detail="Execution evidence must be linked by an active QA Lead or Admin.")
    if artifact.status != "draft":
        raise HTTPException(status_code=409, detail="Only a complete automation draft can be linked to execution evidence.")
    current_fingerprint = _current_artifact_review_fingerprint(db, artifact)
    latest_review = latest_automation_artifact_reviews(db, {str(artifact.id)}).get(str(artifact.id))
    if (
        current_fingerprint is None
        or latest_review is None
        or latest_review.review_fingerprint != current_fingerprint
        or latest_review.decision != "approved"
    ):
        raise HTTPException(status_code=409, detail="A current QA-approved automation artifact is required before linking execution evidence.")
    if bool(payload.evidence_artifact_id) == bool(payload.source_record_id):
        raise HTTPException(status_code=422, detail="Choose exactly one uploaded report or current provider test result.")
    evidence: EvidenceArtifact | None = None
    source_record: SourceRecord | None = None
    if payload.evidence_artifact_id:
        evidence = db.get(EvidenceArtifact, payload.evidence_artifact_id)
        if (
            evidence is None
            or evidence.project_id != artifact.project_id
            or evidence.workspace_id != artifact.workspace_id
            or evidence.artifact_format != "junit"
            or evidence.kind != "test_result"
            or not isinstance(evidence.summary_json, dict)
        ):
            raise HTTPException(status_code=404, detail="Select a JUnit test-result upload from this project.")
        summary = evidence.summary_json
        cases = summary.get("test_cases")
        if summary.get("test_cases_truncated") != 0 or not isinstance(cases, list):
            raise HTTPException(status_code=409, detail="This JUnit upload lacks a complete normalized test-case inventory; upload a complete report.")
        matching_cases = [item for item in cases if isinstance(item, dict) and item.get("case_key") == payload.case_key]
        if len(matching_cases) != 1:
            raise HTTPException(status_code=422, detail="Choose one unique test case from the normalized JUnit report.")
        outcome = matching_cases[0].get("outcome")
        if outcome not in {"passed", "failed", "error", "skipped"}:
            raise HTTPException(status_code=409, detail="The selected JUnit case has an unrecognized result.")
        evidence_sha256 = evidence.sha256
    else:
        current_results = current_provider_test_results(db, {str(artifact.project_id)})
        current_entry = current_results.get(str(payload.source_record_id))
        if current_entry is None:
            raise HTTPException(status_code=409, detail="The selected provider test result is no longer in a complete, current selected-resource inventory.")
        source_record, evidence_sha256 = current_entry
        if (
            source_record.project_id != artifact.project_id
            or source_record.workspace_id != artifact.workspace_id
            or source_record.external_id != payload.case_key
        ):
            raise HTTPException(status_code=422, detail="Choose the exact provider test result returned for this project.")
        source_payload = source_record.payload if isinstance(source_record.payload, dict) else {}
        outcome = source_payload.get("outcome")
        if outcome not in {"passed", "failed", "error", "skipped"}:
            raise HTTPException(status_code=409, detail="The provider result does not represent a linkable completed test outcome.")
    reason = " ".join(payload.link_reason.split())
    if len(reason) < 12:
        raise HTTPException(status_code=422, detail="Explain why this JUnit test case corresponds to the approved automation artifact.")
    duplicate_query = select(AutomationExecutionLink.id).where(
        AutomationExecutionLink.automation_artifact_id == artifact.id,
        AutomationExecutionLink.case_key == payload.case_key,
    )
    if evidence is not None:
        duplicate_query = duplicate_query.where(AutomationExecutionLink.evidence_artifact_id == evidence.id)
    elif source_record is not None:
        duplicate_query = duplicate_query.where(AutomationExecutionLink.source_record_id == source_record.id)
    duplicate = db.scalar(duplicate_query)
    if duplicate:
        raise HTTPException(status_code=409, detail="This JUnit case is already linked to this automation artifact.")
    link = AutomationExecutionLink(
        workspace_id=artifact.workspace_id,
        project_id=artifact.project_id,
        automation_artifact_id=artifact.id,
        evidence_artifact_id=evidence.id if evidence is not None else None,
        source_record_id=source_record.id if source_record is not None else None,
        evidence_sha256=evidence_sha256,
        case_key=payload.case_key,
        outcome=outcome,
        link_reason=reason,
        linked_by_user_id=user.id,
        linked_by_name=user.display_name,
    )
    db.add(link)
    record_audit(db, user, "automation_execution.linked", "generated_automation_artifact", artifact.id, {
        "evidence_artifact_id": evidence.id if evidence is not None else None,
        "source_record_id": source_record.id if source_record is not None else None,
        "evidence_sha256": evidence_sha256,
        "case_key": payload.case_key,
        "outcome": outcome,
    })
    db.commit()
    db.refresh(link)
    return {
        "id": link.id,
        "automation_artifact_id": artifact.id,
        "evidence_artifact_id": evidence.id if evidence is not None else None,
        "source_record_id": source_record.id if source_record is not None else None,
        "case_key": link.case_key,
        "outcome": link.outcome,
        "link_reason": link.link_reason,
        "evidence_sha256": link.evidence_sha256,
    }
