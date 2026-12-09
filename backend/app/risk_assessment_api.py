"""Owned project risks and explicit, versioned impact/likelihood reviews."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import ensure_user, record_audit
from app.auth import current_principal
from app.authorization_policy import PRODUCT_ROADMAP_MANAGERS
from app.database import get_db
from app.handoff_api import private_response
from app.models import (IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project, RiskAssessmentItem,
                        RiskAssessmentPolicyRecord, RiskAssessmentReview, SourceRecord, User,
                        Workspace, WorkspaceMembership, now_utc)
from app.release_governance_api import _project_member
from app.risk_assessment_policy import RiskAssessmentPolicy, RiskReviewLevels, assess_risk, review_is_current
from app.schemas import Principal

router = APIRouter(prefix='/api', dependencies=[Depends(private_response)])
LIMIT = ('Recorded, policy-ranked project risks only; this is not a prediction, proof that all risks '
         'were identified, or a release authorization.')
MAX_PROJECT_RISKS = 500
MAX_WORKSPACE_PROJECTS = 100
RiskDomain = Literal['general', 'strategic']


def clean(value: str, label: str, *, single_line: bool = False) -> str:
    if any(ord(char) < 32 and char not in '\n\t' or ord(char) == 127 for char in value):
        raise ValueError(f'{label} contains a control character.')
    result = value.strip()
    if not result or single_line and ('\n' in result or '\t' in result):
        raise ValueError(f'{label} must contain visible text' + (' on one line.' if single_line else '.'))
    return result


class PolicyInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(strict=True, ge=0, le=2147483646)
    name: str = Field(min_length=1, max_length=100)
    rationale: str = Field(min_length=1, max_length=2000)
    definition: RiskAssessmentPolicy

    @field_validator('name')
    @classmethod
    def name_visible(cls, value):
        return clean(value, 'Policy name', single_line=True)

    @field_validator('rationale')
    @classmethod
    def rationale_visible(cls, value):
        return clean(value, 'Policy rationale')


class RiskFields(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=180)
    description: str = Field(min_length=1, max_length=4000)
    owner_id: str = Field(min_length=1, max_length=36)
    source_record_id: str | None = Field(default=None, min_length=1, max_length=36)

    @field_validator('title')
    @classmethod
    def title_visible(cls, value):
        return clean(value, 'Risk title', single_line=True)

    @field_validator('description')
    @classmethod
    def description_visible(cls, value):
        return clean(value, 'Risk description')


class CreateRisk(RiskFields):
    request_id: UUID


class UpdateRisk(RiskFields):
    expected_version: int = Field(strict=True, ge=1, le=2147483646)
    status: Literal['open', 'closed']


class ReviewInput(RiskReviewLevels):
    request_id: UUID
    expected_version: int = Field(strict=True, ge=1, le=2147483646)
    policy_version: int = Field(strict=True, ge=1, le=2147483647)
    rationale: str = Field(min_length=1, max_length=4000)
    mitigation_plan: str = Field(min_length=1, max_length=4000)
    due_at: datetime

    @field_validator('rationale', 'mitigation_plan')
    @classmethod
    def review_text_visible(cls, value):
        return clean(value, 'Review text')

    @field_validator('due_at')
    @classmethod
    def due_timezone(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError('Review due date must include a timezone.')
        return value.astimezone(timezone.utc)


def is_manager(membership: WorkspaceMembership) -> bool:
    return str(membership.role or '').strip().casefold() in PRODUCT_ROADMAP_MANAGERS


def require_manager(membership: WorkspaceMembership) -> None:
    if not is_manager(membership):
        raise HTTPException(403, 'Managing risk policies and assignments requires an authorized workspace role.')


def fingerprint(user: User, payload: BaseModel, *, target: str = '') -> str:
    value = {'actor': user.id, 'target': target, 'payload': payload.model_dump(mode='json')}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def utc(value: datetime) -> datetime:
    # SQLite drops timezone information in the isolated test database; database values are stored in UTC.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def latest_policy(db: Session, project: Project, *, validate: bool = True, domain: RiskDomain = 'general') -> RiskAssessmentPolicyRecord | None:
    row = db.scalar(select(RiskAssessmentPolicyRecord).where(
        RiskAssessmentPolicyRecord.project_id == project.id,
        RiskAssessmentPolicyRecord.workspace_id == project.workspace_id,
        RiskAssessmentPolicyRecord.domain == domain,
    ).order_by(RiskAssessmentPolicyRecord.version.desc()).limit(1))
    if row and validate:
        try:
            if row.version < 1:
                raise ValueError('Invalid version')
            RiskAssessmentPolicy.model_validate(row.definition)
        except (ValueError, TypeError):
            raise HTTPException(409, 'The saved risk policy is invalid; an authorized manager must replace it.') from None
    return row


def policy_view(row: RiskAssessmentPolicyRecord | None) -> dict | None:
    return None if row is None else {'id': row.id, 'project_id': row.project_id, 'workspace_id': row.workspace_id,
        'version': row.version, 'name': row.name, 'domain': row.domain,
        'definition': row.definition, 'rationale': row.rationale, 'approved_by': row.approved_by_name,
        'created_at': utc(row.created_at).isoformat()}


def owner_in_workspace(db: Session, project: Project, owner_id: str) -> User | None:
    return db.scalar(select(User).join(WorkspaceMembership, WorkspaceMembership.user_id == User.id).where(
        User.id == owner_id, User.is_active.is_(True), WorkspaceMembership.workspace_id == project.workspace_id))


def selected_sources(db: Session, project: Project, ids: list[str] | None = None):
    latest = (select(IntegrationSyncRun).where(IntegrationSyncRun.connection_id == IntegrationConnection.id)
              .order_by(IntegrationSyncRun.started_at.desc(), IntegrationSyncRun.id.desc()).limit(1))
    status = latest.with_only_columns(IntegrationSyncRun.status).scalar_subquery()
    started = latest.with_only_columns(IntegrationSyncRun.started_at).scalar_subquery()
    completed = latest.with_only_columns(IntegrationSyncRun.completed_at).scalar_subquery()
    query = (select(SourceRecord).join(IntegrationConnection, IntegrationConnection.id == SourceRecord.connection_id)
        .join(IntegrationResource, IntegrationResource.id == SourceRecord.resource_id)
        .where(SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
               SourceRecord.object_type == 'work_item', IntegrationConnection.project_id == project.id,
               IntegrationConnection.workspace_id == project.workspace_id, IntegrationConnection.status == 'connected',
               IntegrationResource.connection_id == IntegrationConnection.id, IntegrationResource.selected.is_(True),
               status == 'completed', completed >= now_utc() - timedelta(hours=24), SourceRecord.ingested_at >= started))
    return query.where(SourceRecord.id.in_(ids)) if ids is not None else query


def validate_assignment(db: Session, project: Project, owner_id: str, source_id: str | None) -> User:
    owner = owner_in_workspace(db, project, owner_id)
    if not owner:
        raise HTTPException(422, 'Choose an active member of this workspace as risk owner.')
    if source_id and not db.scalar(selected_sources(db, project, [source_id])):
        raise HTTPException(422, 'Choose a current work item from a selected project integration.')
    return owner


def locked_project(db: Session, project: Project) -> Project:
    return db.scalar(select(Project).where(Project.id == project.id).with_for_update())


def review_view(row: RiskAssessmentReview) -> dict:
    return {'id': row.id, 'project_id': row.project_id, 'workspace_id': row.workspace_id,
        'risk_id': row.risk_id, 'version': row.version, 'policy_id': row.policy_id,
        'owner_id': row.owner_id, 'owner_name': row.owner_name, 'reviewed_by': row.reviewed_by_name,
        'impact': row.impact, 'likelihood': row.likelihood, 'score': row.score, 'band': row.band,
        'rationale': row.rationale, 'mitigation_plan': row.mitigation_plan,
        'source_was_linked': row.source_was_linked, 'source_record_id': row.source_record_id,
        'created_at': utc(row.created_at).isoformat(), 'due_at': utc(row.due_at).isoformat()}


def project_overview(db: Session, project: Project, *, actor: User | None = None,
                     membership: WorkspaceMembership | None = None, domain: RiskDomain = 'general') -> dict:
    policy = latest_policy(db, project, domain=domain)
    definition = RiskAssessmentPolicy.model_validate(policy.definition) if policy else None
    items = db.scalars(select(RiskAssessmentItem).where(
        RiskAssessmentItem.project_id == project.id, RiskAssessmentItem.workspace_id == project.workspace_id, RiskAssessmentItem.domain == domain,
    ).order_by(RiskAssessmentItem.created_at.desc(), RiskAssessmentItem.id.desc()).limit(MAX_PROJECT_RISKS + 1)).all()
    if len(items) > MAX_PROJECT_RISKS:
        raise HTTPException(409, 'The project exceeds the supported risk-register limit.')
    ids = [item.id for item in items]
    latest_versions = (select(RiskAssessmentReview.risk_id, func.max(RiskAssessmentReview.version).label('version'))
        .where(RiskAssessmentReview.risk_id.in_(ids), RiskAssessmentReview.project_id == project.id,
               RiskAssessmentReview.workspace_id == project.workspace_id)
        .group_by(RiskAssessmentReview.risk_id).subquery())
    reviews = {row.risk_id: row for row in db.scalars(select(RiskAssessmentReview).join(
        latest_versions, and_(RiskAssessmentReview.risk_id == latest_versions.c.risk_id,
                              RiskAssessmentReview.version == latest_versions.c.version))).all()}
    owners = {row.id: row for row in db.scalars(select(User).join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(WorkspaceMembership.workspace_id == project.workspace_id, User.is_active.is_(True),
               User.id.in_([item.owner_id for item in items if item.owner_id]))).all()}
    source_ids = [item.source_record_id for item in items if item.source_record_id]
    sources = {row.id: row for row in db.scalars(selected_sources(db, project, source_ids)).all()}
    result, current_bands, open_count, incomplete = [], [], 0, 0
    for item in items:
        owner, review, source = owners.get(item.owner_id), reviews.get(item.id), sources.get(item.source_record_id)
        reason = None
        if not policy:
            reason = 'No approved policy is configured.'
        elif not owner:
            reason = 'The assigned owner is no longer an active workspace member.'
        elif not review or review.version != item.version or review.owner_id != item.owner_id:
            reason = 'The risk or its owner has changed since its latest review.'
        elif review.policy_id != policy.id:
            reason = 'The risk was reviewed under an older policy.'
        elif review.source_was_linked and (not source or review.source_record_id != item.source_record_id):
            reason = 'The linked work item is no longer available in a selected connection.'
        elif review.source_was_linked and (not source.source_updated_at or utc(source.source_updated_at) > utc(review.created_at)):
            reason = 'The linked work item has changed or has no verifiable source update time.'
        elif not review_is_current(definition, utc(review.created_at), utc(review.due_at), now_utc()):
            reason = 'The review is past its due date or policy freshness limit.'
        else:
            try:
                calculated = assess_risk(definition, RiskReviewLevels(impact=review.impact, likelihood=review.likelihood))
                if calculated['score'] != review.score or calculated['band'] != review.band:
                    reason = 'The saved review does not match its approved policy.'
            except (ValueError, TypeError):
                reason = 'The saved review is invalid.'
        if item.status == 'open':
            open_count += 1
            if reason:
                incomplete += 1
            else:
                current_bands.append(review.band)
        result.append({'id': item.id, 'project_id': item.project_id, 'workspace_id': item.workspace_id,
            'version': item.version, 'title': item.title, 'description': item.description, 'domain': item.domain,
            'status': item.status, 'owner_id': item.owner_id, 'owner_name': owner.display_name if owner else 'Inactive workspace member',
            'source': {'id': source.id, 'project_id': source.project_id, 'workspace_id': source.workspace_id,
                       'external_id': source.external_id, 'title': source.title} if source else None,
            'source_record_id': item.source_record_id, 'review': review_view(review) if review else None,
            'review_current': reason is None, 'review_reason': reason,
            'can_review': bool(item.status == 'open' and actor and owner and (actor.id == owner.id or membership and is_manager(membership))),
            'created_at': utc(item.created_at).isoformat(), 'updated_at': utc(item.updated_at).isoformat()})
    highest = max(current_bands, key={'low': 0, 'medium': 1, 'high': 2}.get) if current_bands and not incomplete else None
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'policy': policy_view(policy),
        'domain': domain, 'can_manage': bool(membership and is_manager(membership)), 'risks': result,
        'summary': {'recorded_open': open_count, 'current_reviews': len(current_bands),
                    'needs_review': incomplete, 'highest_band': highest}, 'limit': LIMIT}


@router.get('/projects/{project_id}/risk-assessments')
def get_project_risks(project_id: str, domain: RiskDomain = 'general', principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    return project_overview(db, project, actor=user, membership=membership, domain=domain)


def workspace_overview(db: Session, workspace: Workspace, *, domain: RiskDomain = 'general') -> dict:
    projects = db.scalars(select(Project).where(Project.workspace_id == workspace.id)
                          .order_by(Project.name, Project.id).limit(MAX_WORKSPACE_PROJECTS + 1)).all()
    if len(projects) > MAX_WORKSPACE_PROJECTS:
        raise HTTPException(409, 'The workspace exceeds the supported risk-summary project limit.')
    result = []
    for project in projects:
        data = project_overview(db, project, domain=domain)
        result.append({'project_id': project.id, 'workspace_id': project.workspace_id, 'project_name': project.name,
                       'policy_version': data['policy']['version'] if data['policy'] else None,
                       'summary': data['summary']})
    return {'project_id': None, 'workspace_id': workspace.id, 'domain': domain, 'read_only': True, 'can_manage': False, 'projects': result,
            'summary': {'projects': len(result), 'configured_projects': sum(row['policy_version'] is not None for row in result),
                        'recorded_open': sum(row['summary']['recorded_open'] for row in result),
                        'current_reviews': sum(row['summary']['current_reviews'] for row in result),
                        'needs_review': sum(row['summary']['needs_review'] for row in result)}, 'limit': LIMIT}


@router.get('/workspaces/{workspace_id}/risk-assessments')
def get_workspace_risks(workspace_id: str, domain: RiskDomain = 'general', principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    workspace = db.get(Workspace, workspace_id)
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id, WorkspaceMembership.user_id == user.id)) if workspace else None
    if not workspace or not membership:
        raise HTTPException(404, 'Workspace not found.')
    if not user.is_active:
        raise HTTPException(403, 'An active workspace account is required.')
    return workspace_overview(db, workspace, domain=domain)


@router.get('/projects/{project_id}/risk-assessments/owners')
def list_risk_owners(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, _ = _project_member(db, principal, project_id)
    rows = db.scalars(select(User).join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(WorkspaceMembership.workspace_id == project.workspace_id, User.is_active.is_(True))
        .order_by(User.display_name, User.id).limit(501)).all()
    if len(rows) > 500:
        raise HTTPException(409, 'The workspace member directory exceeds the supported limit.')
    return {'project_id': project.id, 'workspace_id': project.workspace_id,
            'owners': [{'id': user.id, 'workspace_id': project.workspace_id, 'name': user.display_name} for user in rows]}


@router.get('/projects/{project_id}/risk-assessments/source-options')
def list_risk_sources(project_id: str, after: str | None = Query(default=None, max_length=36),
                      principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, _ = _project_member(db, principal, project_id)
    query = selected_sources(db, project)
    if after:
        if not db.scalar(selected_sources(db, project, [after])):
            raise HTTPException(400, 'The source cursor does not belong to a selected project connection.')
        query = query.where(SourceRecord.id > after)
    rows = db.scalars(query.order_by(SourceRecord.id).limit(51)).all()
    return {'project_id': project.id, 'workspace_id': project.workspace_id,
            'sources': [{'id': row.id, 'project_id': row.project_id, 'workspace_id': row.workspace_id,
                         'external_id': row.external_id, 'title': row.title} for row in rows[:50]],
            'next_cursor': rows[49].id if len(rows) > 50 else None}


@router.post('/projects/{project_id}/risk-assessments/policies')
def save_policy(project_id: str, payload: PolicyInput, domain: RiskDomain = 'general', principal: Principal = Depends(current_principal),
                db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    require_manager(membership)
    locked_project(db, project)
    previous = latest_policy(db, project, validate=False, domain=domain)
    if payload.expected_version != (previous.version if previous else 0):
        raise HTTPException(409, 'The risk policy changed. Refresh before approving another version.')
    row = RiskAssessmentPolicyRecord(workspace_id=project.workspace_id, project_id=project.id,
        domain=domain, version=payload.expected_version + 1, name=payload.name, definition=payload.definition.model_dump(),
        rationale=payload.rationale, approved_by=user.id, approved_by_name=user.display_name)
    db.add(row)
    try:
        db.flush()
        record_audit(db, user, 'risk.policy_approved', 'project', project.id, {'policy_id': row.id, 'version': row.version})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'The risk policy changed concurrently. Refresh before approving another version.') from None
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'policy': policy_view(row)}


@router.post('/projects/{project_id}/risk-assessments')
def create_risk(project_id: str, payload: CreateRisk, domain: RiskDomain = 'general', principal: Principal = Depends(current_principal),
                db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    require_manager(membership)
    key, digest = str(payload.request_id), fingerprint(user, payload, target=domain if domain != 'general' else '')
    locked_project(db, project)
    existing = db.scalar(select(RiskAssessmentItem).where(RiskAssessmentItem.project_id == project.id,
                                                          RiskAssessmentItem.request_id == key))
    if existing:
        if existing.request_fingerprint != digest:
            raise HTTPException(409, 'This request ID belongs to different risk details.')
        return {'project_id': project.id, 'workspace_id': project.workspace_id, 'risk_id': existing.id, 'replayed': True}
    validate_assignment(db, project, payload.owner_id, payload.source_record_id)
    count = db.scalar(select(func.count()).select_from(RiskAssessmentItem).where(RiskAssessmentItem.project_id == project.id, RiskAssessmentItem.domain == domain))
    if count >= MAX_PROJECT_RISKS:
        raise HTTPException(409, 'The project reached the supported risk-register limit.')
    row = RiskAssessmentItem(workspace_id=project.workspace_id, project_id=project.id, request_id=key,
        domain=domain, request_fingerprint=digest, title=payload.title, description=payload.description,
        owner_id=payload.owner_id, source_record_id=payload.source_record_id, created_by=user.id, status='open', version=1)
    db.add(row)
    try:
        db.flush()
        record_audit(db, user, 'risk.created', 'project', project.id, {'risk_id': row.id, 'version': row.version})
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(RiskAssessmentItem).where(RiskAssessmentItem.project_id == project.id,
                                                              RiskAssessmentItem.request_id == key))
        if existing and existing.request_fingerprint == digest:
            return {'project_id': project.id, 'workspace_id': project.workspace_id, 'risk_id': existing.id, 'replayed': True}
        raise HTTPException(409, 'Risk creation conflicted with another request. Refresh and try again.') from None
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'risk_id': row.id, 'replayed': False}


def project_risk(db: Session, project: Project, risk_id: str, *, lock: bool = True, domain: RiskDomain = 'general') -> RiskAssessmentItem:
    query = select(RiskAssessmentItem).where(RiskAssessmentItem.id == risk_id,
        RiskAssessmentItem.project_id == project.id, RiskAssessmentItem.workspace_id == project.workspace_id, RiskAssessmentItem.domain == domain)
    row = db.scalar(query.with_for_update() if lock else query)
    if not row:
        raise HTTPException(404, 'Risk not found.')
    return row


@router.put('/projects/{project_id}/risk-assessments/{risk_id}')
def update_risk(project_id: str, risk_id: str, payload: UpdateRisk, domain: RiskDomain = 'general', principal: Principal = Depends(current_principal),
                db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    require_manager(membership)
    locked_project(db, project)
    row = project_risk(db, project, risk_id, domain=domain)
    if row.version != payload.expected_version:
        raise HTTPException(409, 'The risk changed. Refresh before saving.')
    validate_assignment(db, project, payload.owner_id, payload.source_record_id)
    row.title, row.description, row.owner_id = payload.title, payload.description, payload.owner_id
    row.source_record_id, row.status = payload.source_record_id, payload.status
    row.version += 1
    row.updated_at = now_utc()
    record_audit(db, user, 'risk.updated', 'project', project.id, {'risk_id': row.id, 'version': row.version, 'status': row.status})
    db.commit()
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'risk_id': row.id, 'version': row.version}


@router.post('/projects/{project_id}/risk-assessments/{risk_id}/reviews')
def record_review(project_id: str, risk_id: str, payload: ReviewInput,
                  domain: RiskDomain = 'general', principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    locked_project(db, project)
    item = project_risk(db, project, risk_id, domain=domain)
    owner = owner_in_workspace(db, project, item.owner_id) if item.owner_id else None
    if not owner or not (is_manager(membership) or user.id == owner.id):
        raise HTTPException(403, 'Only the active owner or an authorized manager can record this review.')
    key, digest = str(payload.request_id), fingerprint(user, payload, target=item.id)
    existing = db.scalar(select(RiskAssessmentReview).where(RiskAssessmentReview.project_id == project.id,
                                                            RiskAssessmentReview.request_id == key))
    if existing:
        if existing.request_fingerprint != digest:
            raise HTTPException(409, 'This request ID belongs to a different review.')
        return {'project_id': project.id, 'workspace_id': project.workspace_id, 'review': review_view(existing), 'replayed': True}
    if item.status != 'open' or item.version != payload.expected_version:
        raise HTTPException(409, 'The risk changed or was closed. Refresh before reviewing.')
    policy = latest_policy(db, project, domain=domain)
    if not policy or policy.version != payload.policy_version:
        raise HTTPException(409, 'Approve or refresh the current risk policy before reviewing.')
    now = now_utc()
    if payload.due_at <= now:
        raise HTTPException(422, 'Choose a future review due date.')
    if item.source_record_id:
        source = db.scalar(selected_sources(db, project, [item.source_record_id]))
        if not source or not source.source_updated_at or utc(source.source_updated_at) > now:
            raise HTTPException(409, 'The linked work item is unavailable or lacks a valid source update time; update the risk first.')
    calculated = assess_risk(RiskAssessmentPolicy.model_validate(policy.definition), payload)
    item.version += 1
    item.updated_at = now
    row = RiskAssessmentReview(workspace_id=project.workspace_id, project_id=project.id, risk_id=item.id,
        policy_id=policy.id, request_id=key, request_fingerprint=digest, version=item.version,
        owner_id=owner.id, owner_name=owner.display_name, source_record_id=item.source_record_id,
        source_was_linked=bool(item.source_record_id), reviewed_by=user.id, reviewed_by_name=user.display_name,
        impact=payload.impact, likelihood=payload.likelihood, score=calculated['score'], band=calculated['band'],
        rationale=payload.rationale, mitigation_plan=payload.mitigation_plan, due_at=payload.due_at, created_at=now)
    db.add(row)
    try:
        db.flush()
        record_audit(db, user, 'risk.reviewed', 'project', project.id,
                     {'risk_id': item.id, 'review_id': row.id, 'version': row.version, 'policy_id': policy.id})
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(RiskAssessmentReview).where(RiskAssessmentReview.project_id == project.id,
                                                                RiskAssessmentReview.request_id == key))
        if existing and existing.request_fingerprint == digest:
            return {'project_id': project.id, 'workspace_id': project.workspace_id, 'review': review_view(existing), 'replayed': True}
        raise HTTPException(409, 'The risk review conflicted with another request. Refresh and try again.') from None
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'review': review_view(row), 'replayed': False}


@router.get('/projects/{project_id}/risk-assessments/{risk_id}/reviews')
def review_history(project_id: str, risk_id: str, before: str | None = Query(default=None, max_length=36),
                   domain: RiskDomain = 'general', principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, _ = _project_member(db, principal, project_id)
    item = project_risk(db, project, risk_id, lock=False, domain=domain)
    query = select(RiskAssessmentReview).where(RiskAssessmentReview.project_id == project.id,
        RiskAssessmentReview.workspace_id == project.workspace_id, RiskAssessmentReview.risk_id == item.id)
    if before:
        anchor = db.scalar(query.where(RiskAssessmentReview.id == before))
        if not anchor:
            raise HTTPException(400, 'The review cursor does not belong to this risk.')
        query = query.where(or_(RiskAssessmentReview.version < anchor.version,
                                and_(RiskAssessmentReview.version == anchor.version, RiskAssessmentReview.id < anchor.id)))
    rows = db.scalars(query.order_by(RiskAssessmentReview.version.desc(), RiskAssessmentReview.id.desc()).limit(51)).all()
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'risk_id': item.id,
            'reviews': [review_view(row) for row in rows[:50]], 'next_cursor': rows[49].id if len(rows) > 50 else None}


def risk_assessment_card(db: Session, title: str, *, project_id: str | None = None,
                         workspace_id: str | None = None, domain: RiskDomain = 'general') -> dict:
    from app.project_card_metrics import _na

    source = 'persisted_strategic_risks_and_versioned_review_policy' if domain == 'strategic' else 'persisted_owned_risks_and_versioned_review_policy'
    metric_id = 'strategic_risk_assessment' if domain == 'strategic' else 'risk_assessment'
    limit = ('Explicitly recorded strategic business risks under a separately approved policy. This does not establish that all strategic risks were identified.' if domain == 'strategic' else LIMIT)
    formula = ('Rank each recorded open risk by the project-approved impact/likelihood policy only when '
               'its current owner, source link and review are valid; never infer unidentified risks.')

    def unavailable(reason: str, scope_project: str | None, scope_workspace: str | None) -> dict:
        result = _na(title, reason, metric_id, formula, source, 'recorded strategic risk assessment' if domain == 'strategic' else 'recorded risk assessment')
        result['provenance'].update(project_id=scope_project, workspace_id=scope_workspace)
        return result

    if db is None:
        return unavailable('Risk assessment storage is unavailable.', project_id, workspace_id)
    try:
        if project_id:
            project = db.get(Project, project_id)
            if not project:
                return unavailable('The selected project is unavailable.', project_id, None)
            data = project_overview(db, project, domain=domain)
            summary = data['summary']
            if not data['policy']:
                return unavailable('No project risk-ranking policy is approved. ' + limit, project.id, project.workspace_id)
            if summary['needs_review']:
                return unavailable('One or more recorded open risks need a current owner and review. ' + limit,
                                   project.id, project.workspace_id)
            value = summary['highest_band'].title() if summary['highest_band'] else '0'
            label = 'highest recorded risk band' if summary['highest_band'] else 'recorded open risks'
            details = [{'label': 'Recorded open risks', 'value': str(summary['recorded_open'])},
                       {'label': 'Current reviewed risks', 'value': str(summary['current_reviews'])},
                       {'label': 'Approved policy version', 'value': str(data['policy']['version'])}]
            scope_project, scope_workspace = project.id, project.workspace_id
        else:
            workspace = db.get(Workspace, workspace_id) if workspace_id else None
            if not workspace:
                return unavailable('Select an authorized workspace or project.', None, workspace_id)
            data = workspace_overview(db, workspace, domain=domain)
            summary = data['summary']
            if not summary['projects'] or summary['configured_projects'] != summary['projects']:
                return unavailable('Every project needs an approved risk policy for a complete workspace summary. ' + limit,
                                   None, workspace.id)
            if summary['needs_review']:
                return unavailable('One or more recorded open risks need a current owner and review. ' + limit,
                                   None, workspace.id)
            value, label = str(summary['recorded_open']), 'recorded open risks'
            details = [{'label': 'Projects with an approved policy', 'value': f"{summary['configured_projects']}/{summary['projects']}"},
                       {'label': 'Current reviewed risks', 'value': str(summary['current_reviews'])},
                       {'label': 'Cross-project comparison', 'value': 'Not calculated; project policies may differ'}]
            scope_project, scope_workspace = None, workspace.id
    except HTTPException as error:
        return unavailable(str(error.detail), project_id, workspace_id)
    return {'id': metric_id, 'title': title, 'metric': {'value': value, 'label': label},
        'description': limit, 'status_line': 'Based on saved reviews under the current project policies.',
        'source': 'project_live_data', 'details': details,
        'provenance': {'source': source, 'formula': formula, 'project_id': scope_project,
                       'workspace_id': scope_workspace, 'record_count': summary['recorded_open'],
                       'calculated_at': now_utc().isoformat()}}
