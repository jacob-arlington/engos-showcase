"""Requirement sign-offs requested from named stakeholders and decided by those stakeholders."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.authorization_policy import PRODUCT_ROADMAP_MANAGERS
from app.database import get_db
from app.models import Project, Requirement, StakeholderSignoff, now_utc
from app.policy_exceptions import members
from app.release_governance_api import _clean_text, _project_member
from app.schemas import Principal

router = APIRouter(prefix='/api')
SOURCE = 'persisted_requirement_stakeholder_signoffs'
LIMIT = ('Share of requested requirement sign-offs that the named stakeholder approved. A sign-off records that person\'s '
         'decision on the requirement as written; it does not verify the requirement was delivered.')


class RequestSignoff(BaseModel):
    model_config = ConfigDict(extra='forbid')
    requirement_id: str = Field(min_length=1, max_length=36)
    stakeholder_user_id: str = Field(min_length=1, max_length=36)
    due_on: date


class DecideSignoff(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Literal['approved', 'rejected']
    note: str = Field(default='', max_length=2000)
    version: int = Field(ge=1, le=2147483646, strict=True)


class WithdrawSignoff(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, le=2147483646, strict=True)


def can_manage(membership):
    return str(membership.role or '').strip().casefold() in PRODUCT_ROADMAP_MANAGERS


def view(row, active, requirements):
    return {'id': row.id, 'project_id': row.project_id, 'workspace_id': row.workspace_id, 'requirement_id': row.requirement_id,
        'requirement_title': requirements.get(row.requirement_id, 'Unavailable requirement'),
        'stakeholder_user_id': row.stakeholder_user_id,
        'stakeholder_name': active.get(row.stakeholder_user_id, {}).get('name', 'Unavailable stakeholder'),
        'stakeholder_available': row.stakeholder_user_id in active, 'due_on': row.due_on.isoformat(), 'status': row.status,
        'decision_note': row.decision_note, 'decided_at': row.decided_at.isoformat() if row.decided_at else None,
        'version': row.version, 'created_at': row.created_at.isoformat()}


def summary(rows, today=None):
    today = today or date.today()
    live = [row for row in rows if row.status != 'withdrawn']
    counts = {status: sum(row.status == status for row in live) for status in ('approved', 'pending', 'rejected')}
    counts['overdue'] = sum(row.status == 'pending' and row.due_on < today for row in live)
    return live, counts


@router.get('/projects/{project_id}/stakeholder-signoffs')
def list_signoffs(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    active = members(db, project.workspace_id)
    requirements = dict(db.execute(select(Requirement.id, Requirement.title).where(Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id).order_by(Requirement.title).limit(500)).all())
    rows = db.scalars(select(StakeholderSignoff).where(StakeholderSignoff.project_id == project.id)
        .order_by(StakeholderSignoff.due_on, StakeholderSignoff.id).limit(500)).all()
    _, counts = summary(rows)
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'can_manage': can_manage(membership),
        'current_user_id': user.id, 'limitation': LIMIT, 'summary': counts,
        'requirements': [{'id': key, 'title': value} for key, value in requirements.items()],
        'members': sorted(active.values(), key=lambda item: (item['name'], item['id'])),
        'signoffs': [view(row, active, requirements) for row in rows]}


@router.post('/projects/{project_id}/stakeholder-signoffs', status_code=201)
def request_signoff(project_id: str, payload: RequestSignoff, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    if not can_manage(membership):
        raise HTTPException(403, 'Your workspace role cannot request stakeholder sign-offs.')
    active = members(db, project.workspace_id)
    if payload.stakeholder_user_id not in active:
        raise HTTPException(422, 'Choose an active member of this workspace as the stakeholder.')
    requirement = db.get(Requirement, payload.requirement_id)
    if requirement is None or requirement.project_id != project.id or requirement.workspace_id != project.workspace_id:
        raise HTTPException(422, 'Choose a requirement saved in this project.')
    existing = db.scalar(select(StakeholderSignoff).where(StakeholderSignoff.requirement_id == requirement.id,
        StakeholderSignoff.stakeholder_user_id == payload.stakeholder_user_id))
    if existing is not None:
        if existing.status == 'pending':
            raise HTTPException(409, 'This stakeholder already has a pending sign-off for this requirement.')
        existing.status, existing.due_on, existing.decision_note, existing.decided_at = 'pending', payload.due_on, '', None
        existing.version += 1; existing.requested_by = user.id; existing.updated_at = now_utc(); row = existing
    else:
        row = StakeholderSignoff(workspace_id=project.workspace_id, project_id=project.id, requirement_id=requirement.id,
            stakeholder_user_id=payload.stakeholder_user_id, requested_by=user.id, due_on=payload.due_on, status='pending')
        db.add(row)
    try:
        db.flush()
        record_audit(db, user, 'stakeholder_signoff.requested', 'requirement', requirement.id, {'signoff_id': row.id, 'project_id': project.id})
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'The sign-off changed. Refresh before retrying.') from None
    return view(row, active, {requirement.id: requirement.title})


@router.post('/projects/{project_id}/stakeholder-signoffs/{signoff_id}/decision')
def decide_signoff(project_id: str, signoff_id: str, payload: DecideSignoff, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, _ = _project_member(db, principal, project_id)
    row = db.scalar(select(StakeholderSignoff).where(StakeholderSignoff.id == signoff_id, StakeholderSignoff.project_id == project.id))
    if row is None:
        raise HTTPException(404, 'Sign-off is unavailable in this project.')
    if row.stakeholder_user_id != user.id:
        raise HTTPException(403, 'Only the named stakeholder can record this decision.')
    if row.status != 'pending':
        raise HTTPException(409, 'This sign-off is no longer pending.')
    note = _clean_text(payload.note, 'Decision note', 2000, required=payload.decision == 'rejected')
    changed = db.execute(update(StakeholderSignoff).where(StakeholderSignoff.id == row.id, StakeholderSignoff.version == payload.version,
        StakeholderSignoff.status == 'pending').values(status=payload.decision, decision_note=note, decided_at=now_utc(),
        version=payload.version + 1, updated_at=now_utc()).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback(); raise HTTPException(409, 'The sign-off changed. Refresh before deciding.')
    db.refresh(row)
    record_audit(db, user, 'stakeholder_signoff.decided', 'requirement', row.requirement_id, {'signoff_id': row.id, 'decision': row.status})
    db.commit()
    requirement = db.get(Requirement, row.requirement_id)
    return view(row, members(db, project.workspace_id), {row.requirement_id: requirement.title if requirement else ''})


@router.post('/projects/{project_id}/stakeholder-signoffs/{signoff_id}/withdraw')
def withdraw_signoff(project_id: str, signoff_id: str, payload: WithdrawSignoff, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    if not can_manage(membership):
        raise HTTPException(403, 'Your workspace role cannot withdraw stakeholder sign-offs.')
    changed = db.execute(update(StakeholderSignoff).where(StakeholderSignoff.id == signoff_id, StakeholderSignoff.project_id == project.id,
        StakeholderSignoff.version == payload.version, StakeholderSignoff.status == 'pending')
        .values(status='withdrawn', version=payload.version + 1, updated_at=now_utc()).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback(); raise HTTPException(409, 'Only a current pending sign-off can be withdrawn. Refresh first.')
    record_audit(db, user, 'stakeholder_signoff.withdrawn', 'project', project.id, {'signoff_id': signoff_id})
    db.commit()
    return {'id': signoff_id, 'status': 'withdrawn'}


def stakeholder_alignment_card(db, title, *, project_id=None, workspace_id=None):
    from app.project_card_metrics import _na

    def unavailable(reason, project=None, workspace=None):
        result = _na(title, reason, 'stakeholder_alignment', source=SOURCE, label='requested sign-offs approved')
        result['provenance'].update(project_id=project, workspace_id=workspace)
        return result
    if db is None:
        return unavailable('Requirement sign-offs require a persisted scope.')
    if project_id:
        project = db.get(Project, project_id)
        if project is None:
            return unavailable('The selected project is unavailable.', project_id, workspace_id)
        condition, scope = StakeholderSignoff.project_id == project.id, (project.id, None)
        requirement_total = db.scalar(select(Requirement.id).where(Requirement.project_id == project.id).limit(1)) is not None
    else:
        condition, scope = StakeholderSignoff.workspace_id == workspace_id, (None, workspace_id)
        requirement_total = True
    rows = db.scalars(select(StakeholderSignoff).where(condition).limit(5000)).all()
    live, counts = summary(rows)
    if not live:
        reason = ('No requirements are saved in this project yet, so no sign-off can be requested.' if not requirement_total
                  else 'No stakeholder sign-offs have been requested. Request them from this card.')
        return unavailable(reason, *scope)
    decided = counts['approved'] + counts['rejected']
    requirements = {row.requirement_id for row in live}
    approved_requirements = {row.requirement_id for row in live} - {row.requirement_id for row in live if row.status != 'approved'}
    return {'id': 'stakeholder_alignment', 'title': title,
        'metric': {'value': f"{counts['approved'] * 100 / len(live):.0f}%", 'label': 'requested sign-offs approved'},
        'description': LIMIT,
        'status_line': f"{counts['approved']} approved · {counts['pending']} pending ({counts['overdue']} overdue) · {counts['rejected']} rejected",
        'details': [
            {'label': 'Requested sign-offs', 'value': str(len(live))},
            {'label': 'Decided', 'value': str(decided)},
            {'label': 'Overdue pending', 'value': str(counts['overdue'])},
            {'label': 'Rejected', 'value': str(counts['rejected'])},
            {'label': 'Requirements fully approved', 'value': f"{len(approved_requirements)} of {len(requirements)} with requested sign-offs"},
        ],
        'source': 'project_live_data',
        'provenance': {'source': SOURCE, 'formula': 'approved / requested sign-offs (withdrawn excluded); overdue = pending past the due date',
            'project_id': scope[0], 'workspace_id': scope[1], 'mapping_status': 'mapped', 'record_count': len(live),
            'calculated_at': now_utc().isoformat()}}
