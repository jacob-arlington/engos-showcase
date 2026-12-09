from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AcceptanceCriterion,
    Conflict,
    ExecutiveActionWorkflowEvent,
    Project,
    Requirement,
)


MAX_EXECUTIVE_ACTIONS = 100
ACTION_STATUS_VALUES = frozenset({"open", "in_progress", "blocked", "done"})
_PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _source_fingerprint(payload: dict[str, str]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _created_at(value: Any) -> str:
    return value.isoformat() if value is not None else ""


def _conflict_action(
    conflict: Conflict,
    requirement_title: str,
    project: Project,
) -> dict[str, Any]:
    severity = str(conflict.severity or "medium").strip().casefold()
    summary = str(conflict.summary or "").strip() or "Review the evidence in this open RI conflict."
    recommendation = str(conflict.recommendation or "").strip()
    description = f"{requirement_title[:100]}: {summary[:170]}"
    if recommendation:
        description += f" · Next: {recommendation[:120]}"
    return {
        "id": f"conflict:{conflict.id}",
        "source_type": "conflict",
        "source_id": str(conflict.id),
        "project_id": str(project.id),
        "project_name": str(project.name),
        "title": f"Open {severity.title()} RI conflict",
        "summary": description[:360],
        "priority": severity if severity in _PRIORITY_RANK else "medium",
        "created_at": _created_at(conflict.created_at),
        "source_fingerprint": _source_fingerprint({
            "source_type": "conflict",
            "source_id": str(conflict.id),
            "requirement_title": requirement_title,
            "summary": str(conflict.summary or ""),
            "severity": str(conflict.severity or ""),
            "recommendation": str(conflict.recommendation or ""),
            "status": str(conflict.status or ""),
        }),
    }


def _criterion_action(
    criterion: AcceptanceCriterion,
    requirement_title: str,
    project: Project,
) -> dict[str, Any]:
    priority = str(criterion.priority or "medium").strip().casefold()
    text = str(criterion.text or "").strip()
    return {
        "id": f"acceptance_criterion:{criterion.id}",
        "source_type": "acceptance_criterion",
        "source_id": str(criterion.id),
        "project_id": str(project.id),
        "project_name": str(project.name),
        "title": f"Review {priority.title()} acceptance criterion",
        "summary": f"{requirement_title[:100]}: {text[:260]}",
        "priority": priority if priority in _PRIORITY_RANK else "medium",
        "created_at": _created_at(criterion.created_at),
        "source_fingerprint": _source_fingerprint({
            "source_type": "acceptance_criterion",
            "source_id": str(criterion.id),
            "requirement_title": requirement_title,
            "text": str(criterion.text or ""),
            "priority": str(criterion.priority or ""),
            "status": str(criterion.status or ""),
        }),
    }


def list_current_executive_actions(
    db: Session,
    project_ids: set[str],
) -> tuple[list[dict[str, Any]], bool]:
    """Return bounded open conflicts and pending criteria in the requested projects."""
    if not project_ids:
        return [], False

    conflicts = db.execute(
        select(Conflict, Requirement.title, Project)
        .join(Requirement, Requirement.id == Conflict.requirement_id)
        .join(Project, Project.id == Requirement.project_id)
        .where(Project.id.in_(project_ids), Conflict.status == "open")
        .order_by(Conflict.created_at.desc(), Conflict.id)
        .limit(MAX_EXECUTIVE_ACTIONS + 1)
    ).all()
    criteria = db.execute(
        select(AcceptanceCriterion, Requirement.title, Project)
        .join(Requirement, Requirement.id == AcceptanceCriterion.requirement_id)
        .join(Project, Project.id == Requirement.project_id)
        .where(
            Project.id.in_(project_ids),
            AcceptanceCriterion.status.in_(("draft", "pending")),
        )
        .order_by(AcceptanceCriterion.created_at.desc(), AcceptanceCriterion.id)
        .limit(MAX_EXECUTIVE_ACTIONS + 1)
    ).all()

    actions = [
        _conflict_action(conflict, str(requirement_title or "Requirement"), project)
        for conflict, requirement_title, project in conflicts
    ]
    actions.extend(
        _criterion_action(criterion, str(requirement_title or "Requirement"), project)
        for criterion, requirement_title, project in criteria
    )
    actions.sort(key=lambda item: (
        _PRIORITY_RANK.get(item["priority"], 4),
        item["created_at"],
        item["id"],
    ))
    truncated = len(actions) > MAX_EXECUTIVE_ACTIONS or len(conflicts) > MAX_EXECUTIVE_ACTIONS or len(criteria) > MAX_EXECUTIVE_ACTIONS
    return actions[:MAX_EXECUTIVE_ACTIONS], truncated


def current_executive_action_source(
    db: Session,
    project_id: str,
    action_id: str,
) -> dict[str, Any] | None:
    source_type, separator, source_id = action_id.partition(":")
    if not separator or not source_id:
        return None
    if source_type == "conflict":
        row = db.execute(
            select(Conflict, Requirement.title, Project)
            .join(Requirement, Requirement.id == Conflict.requirement_id)
            .join(Project, Project.id == Requirement.project_id)
            .where(
                Project.id == project_id,
                Conflict.id == source_id,
                Conflict.status == "open",
            )
        ).first()
        if row is None:
            return None
        conflict, requirement_title, project = row
        return _conflict_action(conflict, str(requirement_title or "Requirement"), project)

    if source_type == "acceptance_criterion":
        row = db.execute(
            select(AcceptanceCriterion, Requirement.title, Project)
            .join(Requirement, Requirement.id == AcceptanceCriterion.requirement_id)
            .join(Project, Project.id == Requirement.project_id)
            .where(
                Project.id == project_id,
                AcceptanceCriterion.id == source_id,
                AcceptanceCriterion.status.in_(("draft", "pending")),
            )
        ).first()
        if row is None:
            return None
        criterion, requirement_title, project = row
        return _criterion_action(criterion, str(requirement_title or "Requirement"), project)
    return None


def latest_executive_action_workflows(
    db: Session,
    project_ids: set[str],
    actions: list[dict[str, Any]],
) -> dict[str, ExecutiveActionWorkflowEvent]:
    if not project_ids or not actions:
        return {}
    source_ids = {str(action["source_id"]) for action in actions}
    ranked = (
        select(
            ExecutiveActionWorkflowEvent.id.label("event_id"),
            func.row_number().over(
                partition_by=(
                    ExecutiveActionWorkflowEvent.project_id,
                    ExecutiveActionWorkflowEvent.source_type,
                    ExecutiveActionWorkflowEvent.source_id,
                ),
                order_by=(
                    ExecutiveActionWorkflowEvent.created_at.desc(),
                    ExecutiveActionWorkflowEvent.id.desc(),
                ),
            ).label("position"),
        )
        .where(
            ExecutiveActionWorkflowEvent.project_id.in_(project_ids),
            ExecutiveActionWorkflowEvent.source_id.in_(source_ids),
        )
        .subquery()
    )
    latest_ids = select(ranked.c.event_id).where(ranked.c.position == 1)
    rows = db.scalars(select(ExecutiveActionWorkflowEvent).where(ExecutiveActionWorkflowEvent.id.in_(latest_ids))).all()
    return {f"{row.source_type}:{row.source_id}": row for row in rows}


def executive_action_workflow_view(
    event: ExecutiveActionWorkflowEvent | None,
    source_fingerprint: str,
) -> dict[str, Any]:
    current = event is not None and event.source_fingerprint == source_fingerprint
    stale = event is not None and not current
    return {
        "status": event.status if current else "open",
        "assigned_user_id": event.assigned_to_user_id if current else None,
        "assigned_name": event.assigned_to_name if current else "",
        "is_current": current,
        "stale": stale,
        "updated_at": _created_at(event.created_at) if current and event else None,
    }
