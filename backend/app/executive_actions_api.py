from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import ensure_user, record_audit, require_workspace_access
from app.auth import current_principal
from app.authorization_policy import EXECUTIVE_ACTION_ASSIGNERS
from app.database import get_db
from app.executive_actions import (
    current_executive_action_source,
    executive_action_workflow_view,
    latest_executive_action_workflows,
    list_current_executive_actions,
)
from app.models import (
    ExecutiveActionWorkflowEvent,
    Project,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.schemas import ExecutiveActionWorkflowInput, Principal


router = APIRouter(prefix="/api")
MAX_ACTION_ASSIGNEES = 100


def _role(membership: WorkspaceMembership) -> str:
    return str(membership.role or "").strip().casefold()


def _assignee_options(db: Session, workspace_id: str) -> tuple[list[dict[str, str]], bool]:
    rows = db.execute(
        select(User.id, User.display_name, WorkspaceMembership.role)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(
            WorkspaceMembership.workspace_id == workspace_id,
            User.is_active.is_(True),
        )
        .order_by(User.display_name, User.id)
        .limit(MAX_ACTION_ASSIGNEES + 1)
    ).all()
    return [
        {"id": str(user_id), "display_name": str(display_name), "role": str(role or "")}
        for user_id, display_name, role in rows[:MAX_ACTION_ASSIGNEES]
    ], len(rows) > MAX_ACTION_ASSIGNEES


def _action_view(
    source: dict[str, Any],
    event: ExecutiveActionWorkflowEvent | None,
    viewer_user_id: str,
    can_assign: bool,
) -> dict[str, Any]:
    workflow = executive_action_workflow_view(event, source["source_fingerprint"])
    is_current_owner = (
        workflow["is_current"]
        and workflow["assigned_user_id"] == viewer_user_id
    )
    return {
        **source,
        "workflow": workflow,
        "can_update_status": can_assign or is_current_owner,
    }


def _action_queue(
    db: Session,
    user: User,
    membership: WorkspaceMembership,
    project_ids: set[str],
) -> dict[str, Any]:
    can_assign = user.is_active and _role(membership) in EXECUTIVE_ACTION_ASSIGNERS
    actions, truncated = list_current_executive_actions(db, project_ids)
    workflows = latest_executive_action_workflows(db, project_ids, actions)
    assignees, assignees_truncated = _assignee_options(db, membership.workspace_id) if can_assign else ([], False)
    return {
        "can_assign": can_assign,
        "viewer_user_id": user.id,
        "assignees": assignees,
        "assignees_truncated": assignees_truncated,
        "truncated": truncated,
        "actions": [
            _action_view(action, workflows.get(action["id"]), user.id, can_assign)
            for action in actions
        ],
    }


@router.get("/projects/{project_id}/executive-actions")
def list_project_executive_actions(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = ensure_user(db, principal)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    membership = require_workspace_access(db, user, project.workspace_id)
    return _action_queue(db, user, membership, {str(project.id)})


@router.get("/workspaces/{workspace_id}/executive-actions")
def list_workspace_executive_actions(
    workspace_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = ensure_user(db, principal)
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    membership = require_workspace_access(db, user, workspace.id)
    project_ids = {
        str(project_id)
        for project_id in db.scalars(select(Project.id).where(Project.workspace_id == workspace.id)).all()
    }
    return _action_queue(db, user, membership, project_ids)


@router.post(
    "/projects/{project_id}/executive-actions/{action_id}/workflow",
    status_code=status.HTTP_201_CREATED,
)
def update_executive_action_workflow(
    project_id: str,
    action_id: str,
    payload: ExecutiveActionWorkflowInput,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = ensure_user(db, principal)
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    membership = require_workspace_access(db, user, project.workspace_id)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace member is required to update executive actions.")

    can_assign = _role(membership) in EXECUTIVE_ACTION_ASSIGNERS
    source = current_executive_action_source(db, project.id, action_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Current RI action evidence not found")
    if payload.source_fingerprint != source["source_fingerprint"]:
        raise HTTPException(status_code=409, detail="The RI evidence changed; reload the current action before updating it.")

    latest = latest_executive_action_workflows(db, {str(project.id)}, [source]).get(action_id)
    current_event = latest if latest and latest.source_fingerprint == source["source_fingerprint"] else None
    is_current_owner = bool(current_event and current_event.assigned_to_user_id == user.id)
    if not can_assign and not is_current_owner:
        raise HTTPException(status_code=403, detail="Only an action manager or the current assigned owner can update this action.")
    if not can_assign and payload.assigned_user_id != current_event.assigned_to_user_id:
        raise HTTPException(status_code=403, detail="Assigned owners may update status but cannot change action ownership.")

    assigned_to: User | None = None
    if payload.assigned_user_id is not None:
        assigned_row = db.execute(
            select(User)
            .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
            .where(
                User.id == payload.assigned_user_id,
                User.is_active.is_(True),
                WorkspaceMembership.workspace_id == project.workspace_id,
            )
        ).first()
        if assigned_row is None:
            raise HTTPException(status_code=404, detail="Assignee must be an active member of this workspace.")
        assigned_to = assigned_row[0]

    current_assignee_id = current_event.assigned_to_user_id if current_event else None
    current_status = current_event.status if current_event else "open"
    if (
        current_event is not None
        and payload.assigned_user_id == current_assignee_id
        and payload.status == current_status
    ):
        raise HTTPException(status_code=409, detail="The requested executive-action workflow state is already current.")

    event = ExecutiveActionWorkflowEvent(
        workspace_id=project.workspace_id,
        project_id=project.id,
        source_type=source["source_type"],
        source_id=source["source_id"],
        source_fingerprint=source["source_fingerprint"],
        assigned_to_user_id=assigned_to.id if assigned_to else None,
        assigned_to_name=assigned_to.display_name if assigned_to else "",
        status=payload.status,
        changed_by_user_id=user.id,
        changed_by_name=user.display_name,
    )
    db.add(event)
    record_audit(
        db,
        user,
        "executive_action.workflow_updated",
        "executive_action_workflow",
        source["source_id"],
        {
            "source_type": source["source_type"],
            "source_fingerprint": source["source_fingerprint"],
            "assigned_user_id": assigned_to.id if assigned_to else None,
            "status": payload.status,
        },
    )
    db.commit()
    db.refresh(event)
    return {
        "action": _action_view(source, event, user.id, can_assign),
    }
