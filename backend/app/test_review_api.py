"""Role-checked review decisions for current selected test evidence."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import ensure_user, record_audit
from app.auth import current_principal
from app.database import get_db
from app.models import Project, TestReviewRecord, User, Workspace, WorkspaceMembership
from app.schemas import Principal, TestReviewDecision
from app.test_review_workflow import current_test_evidence, test_review_list


router = APIRouter(prefix="/api")
APPROVER_ROLES = {"qa lead", "admin", "administrator"}
REVIEWER_ROLES = APPROVER_ROLES | {"qa engineer"}


def _role(membership: WorkspaceMembership) -> str:
    return str(membership.role or "").strip().casefold()


def _project_scope(
    db: Session,
    principal: Principal,
    project_id: str,
) -> tuple[User, Project, WorkspaceMembership]:
    user = ensure_user(db, principal)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == project.workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return user, project, membership


def _workspace_scope(
    db: Session,
    principal: Principal,
    workspace_id: str,
) -> tuple[User, Workspace, WorkspaceMembership, list[Project]]:
    user = ensure_user(db, principal)
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace.id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    projects = db.scalars(
        select(Project)
        .where(Project.workspace_id == workspace.id)
        .order_by(Project.name, Project.id)
    ).all()
    return user, workspace, membership, list(projects)


def _review_view(record: TestReviewRecord, *, show_comment: bool) -> dict:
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
    }


@router.get("/projects/{project_id}/quality/test-reviews")
def list_project_test_reviews(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_scope(db, principal, project_id)
    result = test_review_list(db, [project], current_user_id=user.id, viewer_role=membership.role)
    db.commit()
    return result


@router.get("/workspaces/{workspace_id}/quality/test-reviews")
def list_workspace_test_reviews(
    workspace_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, _workspace, membership, projects = _workspace_scope(db, principal, workspace_id)
    result = test_review_list(db, projects, current_user_id=user.id, viewer_role=membership.role)
    db.commit()
    return result


@router.post("/projects/{project_id}/quality/test-reviews", status_code=status.HTTP_201_CREATED)
def create_test_review(
    project_id: str,
    payload: TestReviewDecision,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_scope(db, principal, project_id)
    role = _role(membership)
    if role not in REVIEWER_ROLES:
        raise HTTPException(status_code=403, detail="Test-result reviews require the QA Engineer, QA Lead, or Admin workspace role.")
    if payload.decision in {"approved", "rejected"} and role not in APPROVER_ROLES:
        raise HTTPException(status_code=403, detail="Only a QA Lead or Admin can approve or reject test results.")

    candidates = current_test_evidence(db, [project])
    evidence = next((item for item in candidates if (
        item["evidence_kind"] == payload.evidence_kind
        and item["evidence_id"] == payload.evidence_id
        and item["evidence_fingerprint"] == payload.evidence_fingerprint
    )), None)
    if evidence is None:
        raise HTTPException(status_code=409, detail="This test evidence is no longer current or reviewable. Refresh the queue and try again.")

    previous = db.scalar(
        select(TestReviewRecord)
        .where(
            TestReviewRecord.project_id == project.id,
            TestReviewRecord.evidence_kind == payload.evidence_kind,
            TestReviewRecord.evidence_id == payload.evidence_id,
            TestReviewRecord.evidence_fingerprint == payload.evidence_fingerprint,
        )
        .order_by(TestReviewRecord.recorded_at.desc(), TestReviewRecord.id.desc())
        .limit(1)
    )
    if previous is not None and previous.decision in {"approved", "rejected"}:
        raise HTTPException(status_code=409, detail="This evidence already has a final review decision.")
    if previous is not None and previous.decision == payload.decision:
        raise HTTPException(status_code=409, detail="This review decision is already recorded for the current evidence.")

    comment = " ".join(str(payload.comment or "").split())[:2000]
    review = TestReviewRecord(
        workspace_id=project.workspace_id,
        project_id=project.id,
        reviewer_id=user.id,
        reviewer_name=user.display_name[:160],
        evidence_kind=evidence["evidence_kind"],
        evidence_id=evidence["evidence_id"],
        evidence_fingerprint=evidence["evidence_fingerprint"],
        evidence_title=evidence["title"],
        source_name=evidence["source_name"],
        test_count=evidence["test_count"],
        passed_count=evidence["passed_count"],
        failed_count=evidence["failed_count"],
        error_count=evidence["error_count"],
        decision=payload.decision,
        comment=comment,
    )
    db.add(review)
    db.flush()
    record_audit(
        db,
        user,
        f"quality.test_review.{payload.decision}",
        "test_review_record",
        review.id,
        {
            "project_id": project.id,
            "evidence_kind": evidence["evidence_kind"],
            "evidence_fingerprint": evidence["evidence_fingerprint"],
            "decision": payload.decision,
        },
    )
    db.commit()
    return _review_view(review, show_comment=role in REVIEWER_ROLES)
