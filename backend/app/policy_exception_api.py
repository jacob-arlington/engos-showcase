"""Scoped, independently reviewed exception register; never mutates release decisions or gates."""
from datetime import timedelta
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api import ensure_user, record_audit, require_workspace_access
from app.auth import current_principal
from app.authorization_policy import POLICY_EXCEPTION_MANAGERS
from app.database import get_db
from app.models import PolicyException, Project, now_utc
from app.policy_exceptions import members, policy_options, query_scope, state, summary
from app.release_governance_api import _project_member, _clean_text
from app.release_reviews import utc
from app.schemas import Principal
from datetime import datetime

router = APIRouter(prefix='/api')


class ExceptionInput(BaseModel):
    request_id: UUID
    policy_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    owner_id: str = Field(min_length=1, max_length=36)
    approver_id: str = Field(min_length=1, max_length=36)
    release_reference: str | None = Field(default=None, max_length=180)
    rationale: str = Field(min_length=1, max_length=4000)
    expires_at: datetime


class ExceptionDecision(BaseModel):
    decision: Literal['approved', 'rejected']
    note: str = Field(min_length=1, max_length=2000)


class ExceptionRevocation(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


def manager(membership):
    return membership.role.strip().casefold() in POLICY_EXCEPTION_MANAGERS


def view(row, project, policies, active_members, user, can_manage, at, *, allow_actions=True):
    effective = state(row, policies, active_members, at)
    return dict(id=row.id, project_id=row.project_id, workspace_id=row.workspace_id, project_name=project.name,
        policy=row.policy_snapshot, policy_fingerprint=row.policy_fingerprint, release_reference=row.release_reference,
        requested_by=row.requested_by, owner_id=row.owner_id, approver_id=row.approver_id,
        rationale=row.rationale, expires_at=utc(row.expires_at).isoformat(), status=row.status, effective_status=effective,
        decision_note=row.decision_note, decided_at=utc(row.decided_at).isoformat() if row.decided_at else None,
        revocation_note=row.revocation_note, revoked_by=row.revoked_by, revoked_at=utc(row.revoked_at).isoformat() if row.revoked_at else None,
        created_at=utc(row.created_at).isoformat(),
        can_decide=can_manage and row.approver_id == user.id and row.requested_by is not None and row.requested_by != user.id and effective == 'pending',
        can_revoke=allow_actions and (can_manage or row.requested_by == user.id) and row.status in {'pending', 'approved'})


def inventory(db, workspace_id, project_id, user, can_manage, after):
    at = now_utc()
    query = query_scope(workspace_id, project_id)
    if after:
        cursor = db.scalar(query.where(PolicyException.id == after))
        if cursor is None: raise HTTPException(422, 'Exception cursor is unavailable in this scope.')
        query = query.where((PolicyException.created_at < cursor.created_at) | ((PolicyException.created_at == cursor.created_at) & (PolicyException.id < cursor.id)))
    rows = db.scalars(query.order_by(PolicyException.created_at.desc(), PolicyException.id.desc()).limit(51)).all()
    active_members = members(db, workspace_id)
    counts = summary(db, workspace_id, project_id, at=at)
    project = db.get(Project, project_id) if project_id else None
    return dict(project_id=project_id, workspace_id=workspace_id, source='persisted_gate_policy_exceptions',
        can_request=bool(project_id and can_manage), read_only=not project_id,
        policies=policy_options(project) if project else [], members=sorted(active_members.values(), key=lambda member: (member['name'], member['id'])) if project else [],
        reviewer_ids=[member['id'] for member in active_members.values() if member['id'] != user.id and member['role'].strip().casefold() in POLICY_EXCEPTION_MANAGERS] if project else [],
        summary=counts, total=sum(counts.values()), next_cursor=rows[49].id if len(rows)>50 else None,
        exceptions=[view(row, db.get(Project, row.project_id), policy_options(db.get(Project, row.project_id)), active_members, user, bool(project_id and can_manage), at, allow_actions=bool(project_id)) for row in rows[:50]],
        calculated_at=at.isoformat())


@router.get('/projects/{project_id}/policy-exceptions')
def project_exceptions(project_id: str, after: str | None = Query(default=None, max_length=36), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    return inventory(db, project.workspace_id, project.id, user, manager(membership), after)


@router.get('/workspaces/{workspace_id}/policy-exceptions')
def workspace_exceptions(workspace_id: str, after: str | None = Query(default=None, max_length=36), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    require_workspace_access(db, user, workspace_id)
    if not user.is_active: raise HTTPException(403, 'An active workspace account is required.')
    return inventory(db, workspace_id, None, user, False, after)


def locked_context(db, principal, project_id):
    user, project, membership = _project_member(db, principal, project_id)
    project = db.scalar(select(Project).where(Project.id == project.id).with_for_update().execution_options(populate_existing=True))
    return user, project, membership


@router.post('/projects/{project_id}/policy-exceptions', status_code=201)
def request_exception(project_id: str, payload: ExceptionInput, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = locked_context(db, principal, project_id)
    if not manager(membership): raise HTTPException(403, 'Your actual workspace role cannot request policy exceptions.')
    policies, active_members = policy_options(project), members(db, project.workspace_id)
    selected = next((item for item in policies if item['fingerprint'] == payload.policy_fingerprint), None)
    if selected is None: raise HTTPException(409, 'The configured gate policy changed or is unavailable. Refresh before requesting an exception.')
    reviewer = active_members.get(payload.approver_id)
    if payload.owner_id not in active_members or not reviewer or reviewer['role'].strip().casefold() not in POLICY_EXCEPTION_MANAGERS or payload.approver_id in {user.id, payload.owner_id}:
        raise HTTPException(422, 'Choose an active owner and an authorized reviewer who differs from both requester and owner.')
    if payload.expires_at.tzinfo is None or payload.expires_at.utcoffset() is None: raise HTTPException(422, 'Expiry requires a timezone.')
    at = now_utc()
    if not at < utc(payload.expires_at) <= at + timedelta(days=90): raise HTTPException(422, 'Expiry must be in the future and within 90 days.')
    row = PolicyException(workspace_id=project.workspace_id, project_id=project.id, request_id=str(payload.request_id), requested_by=user.id,
        owner_id=payload.owner_id, approver_id=payload.approver_id, policy_snapshot=selected['policy'], policy_fingerprint=payload.policy_fingerprint,
        release_reference=_clean_text(payload.release_reference, 'Release reference', 180, required=True) if payload.release_reference else None,
        rationale=_clean_text(payload.rationale, 'Rationale', 4000, required=True), expires_at=utc(payload.expires_at), status='pending')
    db.add(row)
    try: db.flush()
    except IntegrityError as error:
        db.rollback(); raise HTTPException(409, 'This exception request was already submitted. Refresh its saved outcome.') from error
    record_audit(db, user, 'policy_exception.requested', 'policy_exception', row.id, {'project_id': project.id, 'policy_fingerprint': row.policy_fingerprint})
    db.commit(); db.refresh(row)
    return view(row, project, policies, active_members, user, True, now_utc())


@router.post('/projects/{project_id}/policy-exceptions/{exception_id}/decision')
def decide_exception(project_id: str, exception_id: str, payload: ExceptionDecision, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = locked_context(db, principal, project_id)
    row = db.scalar(query_scope(project.workspace_id, project.id).where(PolicyException.id == exception_id))
    if row is None: raise HTTPException(404, 'Policy exception not found.')
    if not manager(membership) or row.approver_id != user.id or row.requested_by is None or row.requested_by == user.id:
        raise HTTPException(403, 'Only the assigned independent authorized reviewer may decide.')
    policies, active_members = policy_options(project), members(db, project.workspace_id)
    if state(row, policies, active_members, now_utc()) != 'pending': raise HTTPException(409, 'This request is no longer pending with current policy and authority. Refresh its saved outcome.')
    note = _clean_text(payload.note, 'Decision note', 2000, required=True)
    changed = db.execute(update(PolicyException).where(PolicyException.id == row.id, PolicyException.status == 'pending', PolicyException.approver_id == user.id,
        PolicyException.owner_id.is_not(None), PolicyException.requested_by.is_not(None), PolicyException.expires_at > now_utc()).values(
        status=payload.decision, decision_note=note, decided_at=now_utc()).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback(); raise HTTPException(409, 'This request was already decided or expired.')
    record_audit(db, user, 'policy_exception.decided', 'policy_exception', row.id, {'project_id': project.id, 'decision': payload.decision, 'policy_fingerprint': row.policy_fingerprint})
    db.commit(); db.refresh(row)
    return view(row, project, policies, active_members, user, True, now_utc())


@router.post('/projects/{project_id}/policy-exceptions/{exception_id}/revocation')
def revoke_exception(project_id: str, exception_id: str, payload: ExceptionRevocation, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = locked_context(db, principal, project_id)
    row = db.scalar(query_scope(project.workspace_id, project.id).where(PolicyException.id == exception_id))
    if row is None: raise HTTPException(404, 'Policy exception not found.')
    if not manager(membership) and row.requested_by != user.id: raise HTTPException(403, 'Only the requester or a policy-exception manager may revoke.')
    note = _clean_text(payload.note, 'Revocation note', 2000, required=True)
    changed = db.execute(update(PolicyException).where(PolicyException.id == row.id, PolicyException.status.in_(['pending', 'approved'])).values(
        status='revoked', revocation_note=note, revoked_by=user.id, revoked_at=now_utc()).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback(); raise HTTPException(409, 'This request is already rejected or revoked.')
    record_audit(db, user, 'policy_exception.revoked', 'policy_exception', row.id, {'project_id': project.id, 'policy_fingerprint': row.policy_fingerprint})
    db.commit(); db.refresh(row)
    return view(row, project, [], members(db, project.workspace_id), user, manager(membership), now_utc())
