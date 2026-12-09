"""Workspace invitation lifecycle APIs for authorized workspace administrators."""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.api import ensure_user, record_audit
from app.auth import current_principal
from app.authorization_policy import WORKSPACE_INVITATION_MANAGERS
from app.database import get_db
from app.models import User, Workspace, WorkspaceInvitation, WorkspaceMembership
from app.schemas import Principal


router = APIRouter(prefix="/api")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
InvitationRole = Literal[
    "Developer",
    "BA / PO",
    "QA Engineer",
    "QA Lead",
    "Release Manager",
    "Eng Manager",
    "Stakeholder",
    "Admin",
    "SDET",
    "DevSecOps",
]


class WorkspaceInvitationCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: InvitationRole


class WorkspaceInvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=256)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _workspace_admin(db: Session, principal: Principal, workspace_id: str, *, action: str = 'manage invitations') -> tuple[User, Workspace]:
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
    if not user.is_active:
        raise HTTPException(status_code=403, detail=f"An active workspace account is required to {action}.")
    if str(membership.role or "").strip().casefold() not in WORKSPACE_INVITATION_MANAGERS:
        raise HTTPException(status_code=403, detail=f"Only a workspace Admin can {action}.")
    return user, workspace


def _count_invitations(db: Session, workspace_id: str, *, status_value: str, after: datetime | None = None, through: datetime | None = None) -> int:
    query = select(func.count(WorkspaceInvitation.id)).where(
        WorkspaceInvitation.workspace_id == workspace_id,
        WorkspaceInvitation.status == status_value,
    )
    if after is not None:
        query = query.where(WorkspaceInvitation.expires_at > after)
    if through is not None:
        query = query.where(WorkspaceInvitation.expires_at <= through)
    return int(db.scalar(query) or 0)


@router.get("/workspaces/{workspace_id}/invitations")
def get_workspace_invitation_summary(
    workspace_id: str,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _, workspace = _workspace_admin(db, principal, workspace_id)
    now = datetime.now(timezone.utc)
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return {
        "workspace_id": workspace.id,
        "summary": {
            "pending": _count_invitations(db, workspace.id, status_value="pending", after=now),
            "expired": _count_invitations(db, workspace.id, status_value="pending", through=now),
            "accepted": _count_invitations(db, workspace.id, status_value="accepted"),
            "revoked": _count_invitations(db, workspace.id, status_value="revoked"),
        },
    }


@router.get('/workspaces/{workspace_id}/members')
def list_workspace_members(workspace_id: str, response: Response, cursor: str | None = None,
        principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    _, workspace = _workspace_admin(db, principal, workspace_id, action='view the member directory')
    query = select(WorkspaceMembership, User).join(User, User.id == WorkspaceMembership.user_id).where(
        WorkspaceMembership.workspace_id == workspace.id)
    if cursor is not None:
        if not re.fullmatch(r'[A-Za-z0-9-]{1,36}', cursor) or not db.scalar(select(WorkspaceMembership.id).where(
                WorkspaceMembership.workspace_id == workspace.id, WorkspaceMembership.id == cursor)):
            raise HTTPException(status_code=422, detail='Invalid member directory cursor. Refresh the directory.')
        query = query.where(WorkspaceMembership.id > cursor)
    rows = db.execute(query.order_by(WorkspaceMembership.id).limit(51)).all()
    visible = rows[:50]
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    return {'workspace_id':workspace.id,
        'members':[{'id':membership.id, 'name':user.display_name, 'role':membership.role,
            'active':user.is_active, 'joined_at':_utc(membership.created_at).isoformat()} for membership,user in visible],
        'next_cursor':visible[-1][0].id if len(rows)>50 else None}


@router.post("/workspaces/{workspace_id}/invitations", status_code=status.HTTP_201_CREATED)
def create_workspace_invitation(
    workspace_id: str,
    payload: WorkspaceInvitationCreate,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, workspace = _workspace_admin(db, principal, workspace_id)
    email = payload.email.strip().casefold()
    if len(email) > 320 or not _EMAIL.fullmatch(email):
        raise HTTPException(status_code=422, detail="Enter a valid invitation email address.")

    # Serialize invite creation per workspace to prevent concurrent duplicate pending invites.
    db.scalar(select(Workspace).where(Workspace.id == workspace.id).with_for_update())
    now = datetime.now(timezone.utc)
    existing = db.scalar(select(WorkspaceInvitation.id).where(
        WorkspaceInvitation.workspace_id == workspace.id,
        WorkspaceInvitation.email == email,
        WorkspaceInvitation.status == "pending",
        WorkspaceInvitation.expires_at > now,
    ).limit(1))
    if existing is not None:
        raise HTTPException(status_code=409, detail="A pending invitation already exists for this email.")

    token = secrets.token_urlsafe(32)
    invitation = WorkspaceInvitation(
        workspace_id=workspace.id,
        email=email,
        role=payload.role,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        status="pending",
        created_by=user.id,
        created_at=now,
        expires_at=now + timedelta(days=7),
    )
    db.add(invitation)
    db.flush()
    record_audit(db, user, "workspace.invitation_created", "workspace_invitation", invitation.id, {"role": payload.role})
    db.commit()
    db.refresh(invitation)
    # This is the only response containing the raw bearer token; it is never persisted or audited.
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return {
        "id": invitation.id,
        "email": invitation.email,
        "role": invitation.role,
        "status": invitation.status,
        "expires_at": _utc(invitation.expires_at).isoformat(),
        "token": token,
    }


@router.get("/workspaces/{workspace_id}/invitation-requests")
def list_workspace_invitations(
    workspace_id: str,
    response: Response,
    cursor: str | None = None,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    _, workspace = _workspace_admin(db, principal, workspace_id)
    query = select(WorkspaceInvitation).where(WorkspaceInvitation.workspace_id == workspace.id)
    if cursor:
        try:
            if len(cursor) > 100:
                raise ValueError()
            timestamp, identity = cursor.split('|')
            before = datetime.fromisoformat(timestamp)
            if before.tzinfo is None or not re.fullmatch(r'[A-Za-z0-9-]{1,36}', identity):
                raise ValueError()
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid invitation history cursor.") from None
        query = query.where(or_(WorkspaceInvitation.created_at < before,
            and_(WorkspaceInvitation.created_at == before, WorkspaceInvitation.id < identity)))
    rows = db.scalars(query.order_by(WorkspaceInvitation.created_at.desc(), WorkspaceInvitation.id.desc()).limit(51)).all()
    now = datetime.now(timezone.utc)
    visible = rows[:50]
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return {
        "workspace_id": workspace.id,
        "invitations": [{"id": row.id, "email": row.email, "role": row.role,
            "status": "expired" if row.status == "pending" and _utc(row.expires_at) <= now else row.status,
            "created_at": _utc(row.created_at).isoformat(), "expires_at": _utc(row.expires_at).isoformat(),
            "can_revoke": row.status == "pending"} for row in visible],
        "next_cursor": f"{_utc(visible[-1].created_at).isoformat()}|{visible[-1].id}" if len(rows) > 50 else None,
    }


@router.delete("/workspaces/{workspace_id}/invitations/{invitation_id}")
def revoke_workspace_invitation(
    workspace_id: str,
    invitation_id: str,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user, workspace = _workspace_admin(db, principal, workspace_id)
    invitation = db.scalar(select(WorkspaceInvitation).where(
        WorkspaceInvitation.id == invitation_id,
        WorkspaceInvitation.workspace_id == workspace.id,
    ).with_for_update().execution_options(populate_existing=True))
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    if invitation.status != "pending":
        raise HTTPException(status_code=409, detail="Only a pending invitation can be revoked.")
    changed = db.execute(update(WorkspaceInvitation).where(WorkspaceInvitation.id == invitation.id,
        WorkspaceInvitation.status == "pending").values(status="revoked").execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Only a pending invitation can be revoked.")
    record_audit(db, user, "workspace.invitation_revoked", "workspace_invitation", invitation.id, {"role": invitation.role})
    db.commit()
    return {"id": invitation.id, "status": "revoked"}


def _recipient_invitation(db: Session, principal: Principal, token: str, *, lock: bool = False) -> tuple[WorkspaceInvitation, datetime]:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    query = select(WorkspaceInvitation).where(WorkspaceInvitation.token_hash == token_hash)
    if lock:
        query = query.with_for_update()
    invitation = db.scalar(query.execution_options(populate_existing=True))
    now = datetime.now(timezone.utc)
    if invitation is None or invitation.status != "pending" or _utc(invitation.expires_at) <= now:
        raise HTTPException(status_code=410, detail="This invitation is invalid, expired, or already used.")
    if not principal.email_verified or not principal.email:
        raise HTTPException(status_code=403, detail="Sign in with a verified email address to review or accept a workspace invitation.")
    if principal.email.strip().casefold() != invitation.email:
        raise HTTPException(status_code=403, detail="Sign in with the email address this invitation was sent to.")
    return invitation, now


@router.post("/invitations/preview")
def preview_workspace_invitation(
    payload: WorkspaceInvitationAccept,
    response: Response,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    invitation, _ = _recipient_invitation(db, principal, payload.token)
    workspace = db.get(Workspace, invitation.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=410, detail="The invitation workspace is no longer available.")
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    return {"workspace": {"id": workspace.id, "name": workspace.name}, "role": invitation.role,
        "expires_at": _utc(invitation.expires_at).isoformat()}


@router.post("/invitations/accept")
def accept_workspace_invitation(
    payload: WorkspaceInvitationAccept,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    invitation, now = _recipient_invitation(db, principal, payload.token, lock=True)

    user = ensure_user(db, principal)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active account is required to accept an invitation.")
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == invitation.workspace_id,
        WorkspaceMembership.user_id == user.id,
    ))
    if membership is not None:
        raise HTTPException(status_code=409, detail="This account is already a member of the workspace.")

    workspace = db.get(Workspace, invitation.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=410, detail="The invitation workspace is no longer available.")
    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        user_id=user.id,
        role=invitation.role,
    )
    changed = db.execute(update(WorkspaceInvitation).where(WorkspaceInvitation.id == invitation.id,
        WorkspaceInvitation.status == "pending", WorkspaceInvitation.expires_at > now)
        .values(status="accepted", accepted_by=user.id, accepted_at=now).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=410, detail="This invitation is invalid, expired, or already used.")
    db.add(membership)
    record_audit(db, user, "workspace.invitation_accepted", "workspace_invitation", invitation.id, {"role": invitation.role})
    db.commit()
    return {
        "workspace": {"id": workspace.id, "name": workspace.name},
        "membership": {"role": membership.role},
    }
