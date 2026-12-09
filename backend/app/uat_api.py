"""Persisted, assignment-scoped UAT execution and sign-off API."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import ensure_user, record_audit
from app.auth import current_principal
from app.authorization_policy import UAT_MANAGEMENT_ROLES
from app.database import get_db
from app.models import (
    Project,
    Requirement,
    UATAssignment,
    UATSession,
    User,
    WorkspaceMembership,
)
from app.schemas import Principal, UATAssignmentCreate, UATExecutionUpdate, UATSessionCreate, UATSignOff


router = APIRouter(prefix="/api")
UAT_EXECUTION_STATES = {"in_progress", "passed", "failed", "blocked"}
UAT_TERMINAL_EXECUTION_STATES = {"passed", "failed", "blocked"}


def _project_membership(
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


def _require_management_role(membership: WorkspaceMembership) -> None:
    if str(membership.role or "").strip().casefold() not in UAT_MANAGEMENT_ROLES:
        raise HTTPException(status_code=403, detail="UAT session management requires the QA Lead or a workspace administrator role.")


def _active_workspace_members(
    db: Session,
    workspace_id: str,
    user_ids: list[str],
) -> list[tuple[User, WorkspaceMembership]]:
    if len(user_ids) != len(set(user_ids)):
        raise HTTPException(status_code=422, detail="A UAT participant can only be assigned once to a session.")
    if not user_ids:
        return []
    rows = db.execute(
        select(User, WorkspaceMembership)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(
            WorkspaceMembership.workspace_id == workspace_id,
            User.id.in_(user_ids),
            User.is_active.is_(True),
        )
        .order_by(User.display_name, User.id)
    ).all()
    if len(rows) != len(user_ids):
        raise HTTPException(status_code=422, detail="Every UAT participant must be an active member of this project workspace.")
    return [(row[0], row[1]) for row in rows]


def _assignment_view(
    assignment: UATAssignment,
    user: User,
    membership: WorkspaceMembership,
    *,
    current_user_id: str,
    can_manage: bool,
    session_active: bool,
) -> dict:
    can_execute = assignment.user_id == current_user_id and session_active and assignment.signoff_decision is None
    can_view_notes = can_manage or assignment.user_id == current_user_id
    return {
        "id": assignment.id,
        "user_id": user.id,
        "display_name": user.display_name,
        "role": membership.role,
        "execution_status": assignment.execution_status,
        "execution_notes": assignment.execution_notes if can_view_notes else "",
        "executed_at": assignment.executed_at.isoformat() if assignment.executed_at else None,
        "signoff_decision": assignment.signoff_decision,
        "signoff_comment": assignment.signoff_comment if can_view_notes else "",
        "signed_off_at": assignment.signed_off_at.isoformat() if assignment.signed_off_at else None,
        "can_execute": can_execute,
    }


def _session_view(
    db: Session,
    session: UATSession,
    *,
    current_user_id: str,
    can_manage: bool,
) -> dict:
    project = db.get(Project, session.project_id)
    assignment_rows = db.execute(
        select(UATAssignment, User, WorkspaceMembership)
        .join(User, User.id == UATAssignment.user_id)
        .join(
            WorkspaceMembership,
            (WorkspaceMembership.user_id == User.id)
            & (WorkspaceMembership.workspace_id == session.workspace_id),
        )
        .where(UATAssignment.session_id == session.id)
        .order_by(User.display_name, UATAssignment.created_at, UATAssignment.id)
    ).all()
    assignments = [
        _assignment_view(
            assignment,
            user,
            membership,
            current_user_id=current_user_id,
            can_manage=can_manage,
            session_active=session.status == "active",
        )
        for assignment, user, membership in assignment_rows
    ]
    completed = sum(item["execution_status"] in UAT_TERMINAL_EXECUTION_STATES for item in assignments)
    signed_off = sum(item["signoff_decision"] in {"approved", "rejected"} for item in assignments)
    return {
        "id": session.id,
        "project_id": session.project_id,
        "project_name": project.name if project else "Unknown project",
        "requirement_id": session.requirement_id,
        "title": session.title,
        "status": session.status,
        "due_on": session.due_on.isoformat() if session.due_on else None,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
        "assignment_count": len(assignments),
        "execution_complete_count": completed,
        "signoff_count": signed_off,
        "can_manage": can_manage,
        "assignments": assignments,
    }


@router.get("/projects/{project_id}/uat/members")
def list_uat_members(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _user, project, membership = _project_membership(db, principal, project_id)
    rows = db.execute(
        select(User, WorkspaceMembership)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(
            WorkspaceMembership.workspace_id == project.workspace_id,
            User.is_active.is_(True),
        )
        .order_by(User.display_name, User.id)
    ).all()
    db.commit()
    return {
        "can_manage": str(membership.role or "").strip().casefold() in UAT_MANAGEMENT_ROLES,
        "members": [
            {"id": member.id, "display_name": member.display_name, "role": member_membership.role}
            for member, member_membership in rows
        ],
    }


@router.get("/projects/{project_id}/uat/sessions")
def list_uat_sessions(
    project_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> list[dict]:
    user, project, membership = _project_membership(db, principal, project_id)
    can_manage = str(membership.role or "").strip().casefold() in UAT_MANAGEMENT_ROLES
    sessions = db.scalars(
        select(UATSession)
        .where(UATSession.project_id == project.id, UATSession.workspace_id == project.workspace_id)
        .order_by(UATSession.created_at.desc(), UATSession.id.desc())
        .limit(100)
    ).all()
    result = [
        _session_view(db, session, current_user_id=user.id, can_manage=can_manage)
        for session in sessions
    ]
    db.commit()
    return result


@router.post("/projects/{project_id}/uat/sessions", status_code=status.HTTP_201_CREATED)
def create_uat_session(
    project_id: str,
    payload: UATSessionCreate,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, project, membership = _project_membership(db, principal, project_id)
    _require_management_role(membership)
    if payload.requirement_id:
        requirement = db.scalar(select(Requirement).where(
            Requirement.id == payload.requirement_id,
            Requirement.project_id == project.id,
        ))
        if requirement is None:
            raise HTTPException(status_code=422, detail="The UAT requirement must belong to the selected project.")
    participants = _active_workspace_members(db, project.workspace_id, payload.assignee_user_ids)
    session = UATSession(
        workspace_id=project.workspace_id,
        project_id=project.id,
        requirement_id=payload.requirement_id,
        title=payload.title.strip(),
        due_on=payload.due_on,
        created_by=user.id,
    )
    db.add(session)
    db.flush()
    record_audit(
        db,
        user,
        "uat.session.created",
        "uat_session",
        session.id,
        {"project_id": project.id, "assignment_count": len(participants)},
    )
    for participant, _participant_membership in participants:
        assignment = UATAssignment(session_id=session.id, user_id=participant.id, assigned_by=user.id)
        db.add(assignment)
        db.flush()
        record_audit(db, user, "uat.assignment.created", "uat_assignment", assignment.id, {"session_id": session.id})
    db.commit()
    db.refresh(session)
    return _session_view(db, session, current_user_id=user.id, can_manage=True)


@router.post("/uat/sessions/{session_id}/assignments", status_code=status.HTTP_201_CREATED)
def assign_uat_participant(
    session_id: str,
    payload: UATAssignmentCreate,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    session = db.get(UATSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="UAT session not found.")
    user, project, membership = _project_membership(db, principal, session.project_id)
    _require_management_role(membership)
    if session.workspace_id != project.workspace_id:
        raise HTTPException(status_code=404, detail="UAT session not found.")
    if session.status != "active":
        raise HTTPException(status_code=409, detail="Participants cannot be added after a UAT session is completed.")
    participants = _active_workspace_members(db, project.workspace_id, [payload.user_id])
    existing = db.scalar(select(UATAssignment.id).where(
        UATAssignment.session_id == session.id,
        UATAssignment.user_id == payload.user_id,
    ))
    if existing:
        raise HTTPException(status_code=409, detail="This workspace member is already assigned to the UAT session.")
    participant = participants[0][0]
    assignment = UATAssignment(session_id=session.id, user_id=participant.id, assigned_by=user.id)
    db.add(assignment)
    db.flush()
    record_audit(db, user, "uat.assignment.created", "uat_assignment", assignment.id, {"session_id": session.id})
    db.commit()
    db.refresh(assignment)
    participant_membership = participants[0][1]
    return _assignment_view(
        assignment,
        participant,
        participant_membership,
        current_user_id=user.id,
        can_manage=True,
        session_active=True,
    )


@router.patch("/uat/assignments/{assignment_id}/execution")
def update_uat_execution(
    assignment_id: str,
    payload: UATExecutionUpdate,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    assignment = db.get(UATAssignment, assignment_id)
    session = db.get(UATSession, assignment.session_id) if assignment else None
    if assignment is None or session is None:
        raise HTTPException(status_code=404, detail="UAT assignment not found.")
    user, project, _membership = _project_membership(db, principal, session.project_id)
    if session.workspace_id != project.workspace_id or assignment.user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the assigned workspace member can record this UAT result.")
    if session.status != "active":
        raise HTTPException(status_code=409, detail="Results cannot be changed after the UAT session is completed.")
    if assignment.signoff_decision is not None:
        raise HTTPException(status_code=409, detail="A signed-off UAT result cannot be changed.")
    if payload.execution_status not in UAT_EXECUTION_STATES:
        raise HTTPException(status_code=422, detail="The UAT execution status is not supported.")
    assignment.execution_status = payload.execution_status
    assignment.execution_notes = payload.notes.strip()
    assignment.executed_at = datetime.now(timezone.utc)
    record_audit(
        db,
        user,
        "uat.assignment.execution_recorded",
        "uat_assignment",
        assignment.id,
        {"session_id": session.id, "execution_status": assignment.execution_status, "has_notes": bool(assignment.execution_notes)},
    )
    db.commit()
    db.refresh(assignment)
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == session.workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    return _assignment_view(
        assignment,
        user,
        membership,
        current_user_id=user.id,
        can_manage=str(membership.role or "").strip().casefold() in UAT_MANAGEMENT_ROLES,
        session_active=True,
    )


@router.post("/uat/assignments/{assignment_id}/sign-off")
def sign_off_uat_assignment(
    assignment_id: str,
    payload: UATSignOff,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    assignment = db.get(UATAssignment, assignment_id)
    session = db.get(UATSession, assignment.session_id) if assignment else None
    if assignment is None or session is None:
        raise HTTPException(status_code=404, detail="UAT assignment not found.")
    user, project, membership = _project_membership(db, principal, session.project_id)
    if session.workspace_id != project.workspace_id or assignment.user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the assigned workspace member can sign off this UAT result.")
    if session.status != "active":
        raise HTTPException(status_code=409, detail="This UAT session has already been completed.")
    if assignment.signoff_decision is not None:
        raise HTTPException(status_code=409, detail="This UAT assignment already has a recorded sign-off.")
    if assignment.execution_status not in UAT_TERMINAL_EXECUTION_STATES:
        raise HTTPException(status_code=409, detail="Record a passed, failed, or blocked UAT result before signing off.")
    if payload.decision == "approved" and assignment.execution_status != "passed":
        raise HTTPException(status_code=409, detail="A UAT result can only be approved after its execution passes.")

    assignment.signoff_decision = payload.decision
    assignment.signoff_comment = payload.comment.strip()
    assignment.signed_off_at = datetime.now(timezone.utc)
    db.flush()
    record_audit(
        db,
        user,
        "uat.assignment.signed_off",
        "uat_assignment",
        assignment.id,
        {"session_id": session.id, "decision": assignment.signoff_decision},
    )
    assignments = db.scalars(select(UATAssignment).where(UATAssignment.session_id == session.id)).all()
    if assignments and all(item.signoff_decision in {"approved", "rejected"} for item in assignments):
        session.status = "completed"
        record_audit(db, user, "uat.session.completed", "uat_session", session.id, {"assignment_count": len(assignments)})
    db.commit()
    db.refresh(session)
    return _session_view(
        db,
        session,
        current_user_id=user.id,
        can_manage=str(membership.role or "").strip().casefold() in UAT_MANAGEMENT_ROLES,
    )
