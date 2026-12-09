"""Assigned QA handoff reviews of current mapped provider snapshots, without provider writes."""
import hashlib
import json
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api import ensure_user, record_audit, require_workspace_access
from app.auth import current_principal
from app.authorization_policy import HANDOFF_REQUESTERS, HANDOFF_REVIEWERS, RELEASE_GOVERNANCE_MANAGERS
from app.database import get_db
from app.models import HandoffReview, HandoffReviewEvent, IntegrationConnection, IntegrationResource, Project, SourceRecord, now_utc
from app.policy_exceptions import members
from app.release_governance_api import _project_member, _clean_text
from app.schemas import Principal
from app.work_item_semantics import story_classification_fingerprint


def private_response(response: Response):
    response.headers['Cache-Control'] = 'no-store, private'


router = APIRouter(prefix='/api', dependencies=[Depends(private_response)])
STATES = ('pending', 'paused', 'accepted', 'returned', 'cancelled')


class CreateReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    source_record_id: str = Field(min_length=1, max_length=36)
    source_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    reviewer_id: str = Field(min_length=1, max_length=36)
    note: str = Field(min_length=1, max_length=2000)


class ChangeReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, le=2147483646, strict=True)
    action: Literal['pause', 'resume', 'accept', 'return', 'cancel']
    note: str = Field(min_length=1, max_length=2000)


def query_scope(workspace_id, project_id=None):
    query = select(HandoffReview).join(Project, Project.id == HandoffReview.project_id).where(
        Project.workspace_id == workspace_id, HandoffReview.workspace_id == workspace_id)
    return query.where(HandoffReview.project_id == project_id) if project_id else query


def counts(db, workspace_id, project_id=None):
    values = dict(db.execute(query_scope(workspace_id, project_id).with_only_columns(
        HandoffReview.status, func.count()).group_by(HandoffReview.status)).all())
    return {state: values.get(state, 0) for state in STATES}


def candidates(db, project):
    from app.project_card_metrics import _current_handoff_inventory
    records = db.scalars(select(SourceRecord).where(SourceRecord.project_id == project.id,
        SourceRecord.workspace_id == project.workspace_id, SourceRecord.object_type.in_(['work_item', 'work_item_sync']))).all()
    rows, reason, covered = _current_handoff_inventory(db, project, records)
    if reason: return {}, reason, 0
    resources = {row.id:row for row in db.scalars(select(IntegrationResource).where(IntegrationResource.id.in_({item.resource_id for item in rows}))).all()}
    connections = {row.id:row for row in db.scalars(select(IntegrationConnection).where(IntegrationConnection.id.in_({item.connection_id for item in rows}))).all()}
    result = {}
    for row in rows:
        resource = resources.get(row.resource_id)
        connection = connections.get(row.connection_id)
        if resource is None or connection is None or connection.project_id != project.id or connection.workspace_id != project.workspace_id:
            return {}, 'A handoff source does not match this project. Refresh its selected inventory.', 0
        payload = row.payload if isinstance(row.payload, dict) else {}
        snapshot = dict(source_record_id=row.id, external_id=row.external_id, title=row.title,
            provider=connection.provider, resource_name=resource.name, status=payload.get('status') or payload.get('state'),
            source_updated_at=row.source_updated_at.isoformat() if row.source_updated_at else None)
        fingerprint = hashlib.sha256(json.dumps(dict(snapshot=snapshot, payload=payload,
            mapping=story_classification_fingerprint(resource.metadata_json or {})), sort_keys=True, default=str).encode()).hexdigest()
        result[row.id] = dict(**snapshot, fingerprint=fingerprint)
    return result, None, covered


def role(member):
    return str(member.get('role') or '').strip().casefold() if member else ''


def reviewer_valid(row, active_members):
    return row.requested_by is not None and row.reviewer_id != row.requested_by and role(active_members.get(row.reviewer_id)) in HANDOFF_REVIEWERS


def view(row, active_members, user, membership, current, project_name, *, read_only=False):
    observed = current.get(row.source_record_id) if current is not None else None
    source_current = observed is not None and observed['fingerprint'] == row.source_fingerprint if current is not None else None
    actions = []
    if not read_only:
        manages = membership.role.strip().casefold() in RELEASE_GOVERNANCE_MANAGERS or row.requested_by == user.id
        if manages and row.status in {'pending', 'paused'}:
            actions = ['cancel', 'pause'] if row.status == 'pending' else ['cancel']
            if row.status == 'paused' and source_current and reviewer_valid(row, active_members): actions.append('resume')
        if row.status == 'pending' and row.reviewer_id == user.id and reviewer_valid(row, active_members):
            actions += ['accept', 'return'] if source_current else ['return']
    return dict(id=row.id, workspace_id=row.workspace_id, project_id=row.project_id, project_name=project_name,
        requested_by=row.requested_by, requester_name=active_members.get(row.requested_by, {}).get('name', 'Former member'),
        reviewer_id=row.reviewer_id, reviewer_name=active_members.get(row.reviewer_id, {}).get('name', 'Unavailable reviewer'),
        reviewer_available=reviewer_valid(row, active_members), source_current=source_current,
        snapshot=row.snapshot, note=row.note, status=row.status, version=row.version, actions=actions,
        created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat())


def inventory(db, workspace_id, project_id, user, membership, after):
    query = query_scope(workspace_id, project_id)
    if after:
        cursor = db.scalar(query.where(HandoffReview.id == after))
        if cursor is None: raise HTTPException(422, 'Review cursor is unavailable in this scope.')
        query = query.where((HandoffReview.created_at < cursor.created_at) | ((HandoffReview.created_at == cursor.created_at) & (HandoffReview.id < cursor.id)))
    rows = db.scalars(query.order_by(HandoffReview.created_at.desc(), HandoffReview.id.desc()).limit(51)).all()
    project_names = dict(db.execute(select(Project.id, Project.name).where(Project.id.in_({row.project_id for row in rows[:50]}))).all())
    active_members = members(db, workspace_id)
    current, reason, covered = candidates(db, db.get(Project, project_id)) if project_id else (
        None, 'Select a project to check handoff source readiness; workspace views do not evaluate provider-item currency.', 0)
    totals = counts(db, workspace_id, project_id)
    return dict(project_id=project_id, workspace_id=workspace_id, read_only=not project_id,
        summary=totals, total=sum(totals.values()), next_cursor=rows[49].id if len(rows) > 50 else None,
        can_request=bool(project_id and membership.role.strip().casefold() in HANDOFF_REQUESTERS),
        reviewers=[member for member in active_members.values() if member['id'] != user.id and role(member) in HANDOFF_REVIEWERS] if project_id else [],
        candidate_status=dict(reason=reason, total=len(current or {}), covered_resources=covered),
        requests=[view(row, active_members, user, membership, current, project_names[row.project_id], read_only=not project_id) for row in rows[:50]])


@router.get('/projects/{project_id}/handoff-reviews')
def project_reviews(project_id: str, after: str | None = Query(default=None, max_length=36), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    return inventory(db, project.workspace_id, project.id, user, membership, after)


@router.get('/workspaces/{workspace_id}/handoff-reviews')
def workspace_reviews(workspace_id: str, after: str | None = Query(default=None, max_length=36), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    require_workspace_access(db, user, workspace_id)
    if not user.is_active: raise HTTPException(403, 'An active workspace account is required.')
    return inventory(db, workspace_id, None, user, None, after)


@router.get('/projects/{project_id}/handoff-candidates')
def candidate_page(project_id: str, after: str | None = Query(default=None, max_length=36), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, _ = _project_member(db, principal, project_id)
    current, reason, covered = candidates(db, project)
    keys = sorted(current)
    if after and after not in current: raise HTTPException(422, 'Candidate cursor changed. Refresh the current inventory.')
    selected = [key for key in keys if not after or key > after][:51]
    return dict(project_id=project.id, workspace_id=project.workspace_id, reason=reason, covered_resources=covered,
        total=len(keys), candidates=[current[key] for key in selected[:50]], next_cursor=selected[49] if len(selected)>50 else None)


def record_event(db, row, user, action, note):
    db.add(HandoffReviewEvent(review_id=row.id, version=row.version, actor_id=user.id, actor_name=user.display_name, action=action, note=note))
    record_audit(db, user, f'handoff_review.{action}', 'handoff_review', row.id,
        dict(project_id=row.project_id, version=row.version, status=row.status))


def clean_note(note):
    if any((ord(char)<32 and char not in '\n\r\t') or ord(char)==127 for char in note): raise HTTPException(422, 'Review notes cannot contain control characters.')
    return _clean_text(note, 'Review note', 2000, required=True)


@router.post('/projects/{project_id}/handoff-reviews', status_code=201)
def create_review(project_id: str, payload: CreateReview, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    if membership.role.strip().casefold() not in HANDOFF_REQUESTERS: raise HTTPException(403, 'Your workspace role cannot request a QA handoff review.')
    active_members = members(db, project.workspace_id)
    if payload.reviewer_id == user.id or role(active_members.get(payload.reviewer_id)) not in HANDOFF_REVIEWERS:
        raise HTTPException(422, 'Choose another active QA reviewer or release/engineering manager in this workspace.')
    current, reason, _ = candidates(db, project)
    observed = current.get(payload.source_record_id)
    if reason or observed is None or observed['fingerprint'] != payload.source_fingerprint:
        raise HTTPException(409, reason or 'This item changed or is no longer mapped ready for handoff. Refresh before requesting review.')
    note = clean_note(payload.note)
    row = HandoffReview(workspace_id=project.workspace_id, project_id=project.id, request_id=str(payload.request_id),
        requested_by=user.id, reviewer_id=payload.reviewer_id, source_record_id=payload.source_record_id,
        source_fingerprint=payload.source_fingerprint, snapshot={key:value for key,value in observed.items() if key!='fingerprint'},
        note=note, open_key=f'{payload.source_record_id}:{payload.reviewer_id}')
    try:
        db.add(row); db.flush(); record_event(db, row, user, 'created', note); db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'This request already exists, or the same item already has an open request for this reviewer. Refresh the queue.')
    return view(row, active_members, user, membership, current, project.name)


@router.post('/projects/{project_id}/handoff-reviews/{review_id}/transitions')
def transition(project_id: str, review_id: str, payload: ChangeReview, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    row = db.scalar(query_scope(project.workspace_id, project.id).where(HandoffReview.id == review_id).with_for_update(of=HandoffReview))
    if row is None: raise HTTPException(404, 'Review request is unavailable in this project.')
    if row.version != payload.version: raise HTTPException(409, 'This review changed. Refresh before changing its status.')
    active_members = members(db, project.workspace_id)
    current, _, _ = candidates(db, project)
    allowed = view(row, active_members, user, membership, current, project.name)['actions']
    if payload.action not in allowed: raise HTTPException(409, 'This action is not currently allowed for this account, status or source snapshot.')
    note = clean_note(payload.note)
    status = {'pause':'paused','resume':'pending','accept':'accepted','return':'returned','cancel':'cancelled'}[payload.action]
    values = dict(status=status, version=row.version+1, updated_at=now_utc())
    if status in {'accepted','returned','cancelled'}: values['open_key'] = None
    changed = db.execute(update(HandoffReview).where(HandoffReview.id == row.id, HandoffReview.version == payload.version).values(**values))
    if changed.rowcount != 1:
        db.rollback(); raise HTTPException(409, 'This review changed. Refresh before changing its status.')
    db.refresh(row); record_event(db, row, user, payload.action, note); db.commit()
    return view(row, active_members, user, membership, current, project.name)


@router.get('/projects/{project_id}/handoff-reviews/{review_id}/history')
def history(project_id: str, review_id: str, before_version: int | None = Query(default=None, ge=1, le=2147483647), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, _ = _project_member(db, principal, project_id)
    row = db.scalar(query_scope(project.workspace_id, project.id).where(HandoffReview.id == review_id))
    if row is None: raise HTTPException(404, 'Review request is unavailable in this project.')
    query = select(HandoffReviewEvent).where(HandoffReviewEvent.review_id == row.id)
    if before_version: query = query.where(HandoffReviewEvent.version < before_version)
    rows = db.scalars(query.order_by(HandoffReviewEvent.version.desc()).limit(51)).all()
    return dict(project_id=project.id, workspace_id=project.workspace_id, review_id=row.id,
        events=[dict(version=item.version, action=item.action, note=item.note, actor_name=item.actor_name, created_at=item.created_at.isoformat()) for item in rows[:50]],
        next_before_version=rows[49].version if len(rows)>50 else None)


def handoff_card(db, title, *, project_id=None, workspace_id=None):
    from app.project_card_metrics import _na
    if db is None: return _na(title, 'Recorded QA handoff requests require a persisted scope.', 'handoff_signals')
    project = db.get(Project, project_id) if project_id else None
    if project_id and project is None: return _na(title, 'The selected project is unavailable.', 'handoff_signals')
    wid = workspace_id or project.workspace_id
    totals = counts(db, wid, project_id)
    return dict(id='handoff_signals', title=title, metric={'value':str(totals['pending']+totals['paused']),'label':'unresolved QA handoff requests'},
        description='Recorded requests to an assigned independent reviewer for a snapshot of a current Jira/Azure DevOps item in a mapped handoff-ready state. Counts are saved workflow states, not evidence that sources remain current or that QA, security or release gates passed. Acceptance acknowledges receipt only; provider boards and release decisions are unchanged.',
        status_line='Persisted QA review requests; open the queue to check current source validity', source='project_live_data',
        details=[{'label':state.title(),'value':str(totals[state])} for state in STATES],
        provenance={'source':'persisted_qa_handoff_reviews','formula':'count all pending and paused project/workspace review requests; accepted/returned/cancelled are historical outcomes, not quality or delivery authorization',
            'project_id':project_id,'workspace_id':wid,'record_count':sum(totals.values()),'calculated_at':now_utc().isoformat()})
