from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.authorization_policy import (
    GENERATED_CASE_APPROVER_ROLES,
    GENERATED_CASE_ASSIGNER_ROLES,
    GENERATED_CASE_REVIEWER_ROLES,
)
from app.models import GeneratedTestCaseAssignment, GeneratedTestCaseReview


def generated_test_case_review_fingerprint(case: Any, source_fingerprint: str) -> str:
    """Bind a decision to both the generated case and its current RI source."""
    payload = json.dumps(
        {
            "case_id": str(case.id),
            "generation_version": str(case.generation_version),
            "source_fingerprint": source_fingerprint,
            "title": str(case.title or "").strip(),
            "test_type": str(case.test_type or "").strip().casefold(),
            "steps": [str(step).strip() for step in (case.steps_json or [])],
            "expected_result": str(case.expected_result or "").strip(),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def latest_generated_case_reviews(db: Session, case_ids: set[str]) -> dict[str, GeneratedTestCaseReview]:
    if not case_ids:
        return {}
    ranked = (
        select(
            GeneratedTestCaseReview.id.label("review_id"),
            func.row_number().over(
                partition_by=GeneratedTestCaseReview.test_case_id,
                order_by=(GeneratedTestCaseReview.created_at.desc(), GeneratedTestCaseReview.id.desc()),
            ).label("review_rank"),
        )
        .where(GeneratedTestCaseReview.test_case_id.in_(case_ids))
        .subquery()
    )
    records = db.scalars(
        select(GeneratedTestCaseReview)
        .join(ranked, GeneratedTestCaseReview.id == ranked.c.review_id)
        .where(ranked.c.review_rank == 1)
    ).all()
    return {str(record.test_case_id): record for record in records}


def latest_generated_case_assignments(db: Session, case_ids: set[str]) -> dict[str, GeneratedTestCaseAssignment]:
    if not case_ids:
        return {}
    ranked = (
        select(
            GeneratedTestCaseAssignment.id.label("assignment_id"),
            func.row_number().over(
                partition_by=GeneratedTestCaseAssignment.test_case_id,
                order_by=(GeneratedTestCaseAssignment.created_at.desc(), GeneratedTestCaseAssignment.id.desc()),
            ).label("assignment_rank"),
        )
        .where(GeneratedTestCaseAssignment.test_case_id.in_(case_ids))
        .subquery()
    )
    records = db.scalars(
        select(GeneratedTestCaseAssignment)
        .join(ranked, GeneratedTestCaseAssignment.id == ranked.c.assignment_id)
        .where(ranked.c.assignment_rank == 1)
    ).all()
    return {str(record.test_case_id): record for record in records}


def generated_case_review_view(
    review: GeneratedTestCaseReview | None,
    *,
    current_fingerprint: str | None,
) -> dict[str, Any] | None:
    if review is None:
        return None
    is_current = bool(current_fingerprint and review.review_fingerprint == current_fingerprint)
    return {
        "id": review.id,
        "decision": review.decision,
        "comment": review.comment or "",
        "reviewer_name": review.reviewer_name,
        "reviewed_at": review.created_at.isoformat() if review.created_at else None,
        "is_current": is_current,
        "stale": not is_current,
    }


def generated_case_assignment_view(
    assignment: GeneratedTestCaseAssignment | None,
    *,
    current_fingerprint: str | None,
) -> dict[str, Any] | None:
    if assignment is None:
        return None
    is_current = bool(current_fingerprint and assignment.assignment_fingerprint == current_fingerprint)
    return {
        "id": assignment.id,
        "action": assignment.action,
        "assigned_user_id": assignment.assigned_to_user_id if assignment.action == "assigned" else None,
        "assigned_user_name": assignment.assigned_to_name if assignment.action == "assigned" else "",
        "assigned_by_name": assignment.assigned_by_name,
        "assigned_at": assignment.created_at.isoformat() if assignment.created_at else None,
        "is_current": is_current,
    }
