"""Explicit links between one current sprint's items and project requirements."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import distinct, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.database import get_db
from app.models import (AcceptanceCriterion, IntegrationConnection, IntegrationResource, Requirement, SourceRecord,
                        SprintQACriterionDecision, SprintQAItemRequirementLink)
from app.project_card_metrics import _current_sprint_progress_inventory, _live_source_rows, _stored_utc_datetime
from app.release_governance_api import _project_member
from app.schemas import Principal
from app.sprint_qa_api import MANAGERS, _candidates
from app.sprint_qa_evidence_api import _fingerprint, _policy, _title
from app.sprint_qa_acceptance import acceptance_observation
from app.sprint_qa_scope import current_sprint_scope

router = APIRouter(prefix='/api')
LIMIT = 100


class ItemLinkInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    item_id: str = Field(min_length=1, max_length=255)
    requirement_id: str = Field(min_length=1, max_length=36)
    requirement_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    sprint_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    expected_policy_version: StrictInt = Field(ge=1)


class AcceptanceInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Literal['accepted', 'not_accepted']
    fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    expected_policy_version: StrictInt = Field(ge=1)


@router.get('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/acceptance')
def list_acceptance(project_id: str, sprint_record_id: str, response: Response,
                    offset: int = Query(default=0, ge=0, le=1000000),
                    principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    _, project, membership = _project_member(db, principal, project_id)
    policy = _policy(db, project, sprint_record_id)
    if policy is None:
        raise HTTPException(404, 'Sprint QA policy not found in this project.')
    result = acceptance_observation(db, project, policy)
    rows = result.pop('criteria')
    response.headers['Cache-Control'] = 'no-store'
    return {**result, 'project_id': project.id, 'sprint_record_id': sprint_record_id,
            'policy_version': policy.version, 'can_manage': str(membership.role or '').strip().casefold() in MANAGERS,
            'criteria': rows[offset:offset + LIMIT], 'offset': offset, 'truncated': len(rows) > offset + LIMIT}


@router.put('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/acceptance/{criterion_id}')
def decide_acceptance(project_id: str, sprint_record_id: str, criterion_id: str, payload: AcceptanceInput,
                      principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, membership = _project_member(db, principal, project_id)
    if str(membership.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to record delivery acceptance.')
    sprint = db.scalar(select(SourceRecord).where(SourceRecord.id == sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
        SourceRecord.object_type == 'sprint_progress_snapshot'))
    if sprint is None:
        raise HTTPException(404, 'Sprint not found in this project.')
    connection = db.scalar(select(IntegrationConnection).where(IntegrationConnection.id == sprint.connection_id,
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id).with_for_update())
    if connection is None:
        raise HTTPException(409, 'The sprint connection is unavailable; refresh the evidence.')
    resources = db.scalars(select(IntegrationResource).where(IntegrationResource.connection_id == connection.id)
        .order_by(IntegrationResource.id).with_for_update()).all()
    if not any(str(row.id) == str(sprint.resource_id) and row.selected for row in resources):
        raise HTTPException(409, 'The sprint resource is no longer selected; refresh the evidence.')
    db.expire_all()
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None or policy.version != payload.expected_policy_version:
        raise HTTPException(409, 'The sprint QA policy changed; refresh before recording acceptance.')
    scope, reason = current_sprint_scope(db, project, policy)
    if scope is None:
        raise HTTPException(409, reason or 'Current sprint evidence is unavailable.')
    db.scalars(select(Requirement).where(Requirement.id.in_(scope['requirement_ids']))
        .order_by(Requirement.id).with_for_update()).all()
    db.scalars(select(AcceptanceCriterion).where(AcceptanceCriterion.requirement_id.in_(scope['requirement_ids']))
        .order_by(AcceptanceCriterion.id).with_for_update()).all()
    db.expire_all()
    observation = acceptance_observation(db, project, policy)
    if not observation.get('available'):
        raise HTTPException(409, observation.get('reason') or 'Current sprint evidence is unavailable.')
    row = next((item for item in observation.get('criteria', []) if item['id'] == criterion_id), None)
    if row is None:
        raise HTTPException(404, 'Criterion is not mapped to this current sprint.')
    if not row['fingerprint'] or row['fingerprint'] != payload.fingerprint:
        raise HTTPException(409, observation.get('reason') or 'The mapped criterion or sprint changed; refresh before deciding.')
    saved = db.scalar(select(SprintQACriterionDecision).where(SprintQACriterionDecision.policy_id == policy.id,
        SprintQACriterionDecision.criterion_id == criterion_id).with_for_update())
    if saved is None:
        saved = SprintQACriterionDecision(workspace_id=project.workspace_id, project_id=project.id,
            policy_id=policy.id, criterion_id=criterion_id)
        db.add(saved)
    saved.fingerprint = row['fingerprint']
    saved.decision = payload.decision
    saved.decided_by = user.id
    saved.decided_at = datetime.now(timezone.utc)
    try:
        db.flush()
        record_audit(db, user, 'sprint_qa.criterion_decided', 'sprint_qa_criterion_decision', saved.id,
            {'project_id': project.id, 'policy_id': policy.id, 'criterion_id': criterion_id, 'decision': payload.decision})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'The acceptance decision changed; refresh and try again.') from None
    return {'criterion_id': criterion_id, 'decision': payload.decision, 'decided_at': saved.decided_at.isoformat()}


def _current_scope(db, project, sprint_record_id):
    progress, reason, _ = _current_sprint_progress_inventory(db, project, _live_source_rows(db, project.id))
    if reason or progress is None:
        return None, reason or 'Current sprint evidence is unavailable.'
    scope = next((row for row in progress.get('sprint_scopes', []) if row['source_record_id'] == sprint_record_id), None)
    return (scope, None) if scope else (None, 'This sprint is not in the selected current inventory.')


def _criterion_review(db, project, policy, scope):
    """Review status for mapped current-sprint criteria, not delivery acceptance."""
    if scope is None:
        return {'available': False, 'reason': 'Current sprint evidence is unavailable.'}
    item_ids = {item['id'] for item in scope['items']}
    if not item_ids:
        return {'available': False, 'reason': 'No current sprint items are available to map.'}
    if len(item_ids) > 5000:
        return {'available': False, 'reason': 'The sprint inventory is too large to summarize safely.'}
    mapped_items, requirement_ids = set(), set()
    ids = sorted(item_ids)
    count = 0
    for start in range(0, len(ids), 500):
        rows = db.execute(select(SprintQAItemRequirementLink.item_id, Requirement.id).join(Requirement,
            Requirement.id == SprintQAItemRequirementLink.requirement_id).where(
            SprintQAItemRequirementLink.policy_id == policy.id,
            SprintQAItemRequirementLink.project_id == project.id,
            SprintQAItemRequirementLink.workspace_id == project.workspace_id,
            Requirement.project_id == project.id, Requirement.workspace_id == project.workspace_id,
            SprintQAItemRequirementLink.item_id.in_(ids[start:start + 500])).limit(5001 - count)).all()
        count += len(rows)
        if count > 5000:
            return {'available': False, 'reason': 'The sprint mappings are too large to summarize safely.'}
        mapped_items.update(item_id for item_id, _ in rows)
        requirement_ids.update(requirement_id for _, requirement_id in rows)
    if mapped_items != item_ids:
        return {'available': False, 'reason': 'Map every current sprint item to a saved requirement first.'}
    criteria = []
    ids = sorted(requirement_ids)
    for start in range(0, len(ids), 500):
        criteria.extend(db.scalars(select(AcceptanceCriterion).where(
            AcceptanceCriterion.requirement_id.in_(ids[start:start + 500])).limit(5001 - len(criteria))).all())
        if len(criteria) > 5000:
            return {'available': False, 'reason': 'The mapped criteria are too large to summarize safely.'}
    if {row.requirement_id for row in criteria} != requirement_ids:
        return {'available': False, 'reason': 'Every mapped requirement needs at least one saved acceptance criterion.'}
    now = datetime.now(timezone.utc)
    for row in criteria:
        approved_at = _stored_utc_datetime(row.approved_at)
        if (not str(row.text or '').strip() or row.status not in {'draft', 'pending', 'approved', 'rejected'}
                or (row.status == 'approved' and (approved_at is None or approved_at > now))):
            return {'available': False, 'reason': 'A mapped criterion has an invalid review status or approval time.'}
    return {'available': True, 'criteria': len(criteria), 'approved': sum(row.status == 'approved' for row in criteria),
            'scope': 'Review of criteria mapped to current sprint items; approval does not establish delivery acceptance or test execution.'}


@router.get('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/items')
def list_item_mappings(project_id: str, sprint_record_id: str, response: Response,
                       item_offset: int = Query(default=0, ge=0, le=1000000),
                       requirement_offset: int = Query(default=0, ge=0, le=1000000),
                       link_offset: int = Query(default=0, ge=0, le=1000000),
                       principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    _, project, member = _project_member(db, principal, project_id)
    policy = _policy(db, project, sprint_record_id)
    if policy is None:
        raise HTTPException(404, 'Sprint QA policy not found in this project.')
    scope, reason = _current_scope(db, project, sprint_record_id)
    sprints, _ = _candidates(db, project)
    sprint = next((row for row in sprints if row['id'] == sprint_record_id), None)
    items = scope['items'] if scope else []
    representable = [item for item in items if len(item['id']) <= 255]
    requirements = db.scalars(select(Requirement).where(Requirement.project_id == project.id,
        Requirement.workspace_id == project.workspace_id).order_by(Requirement.updated_at.desc(), Requirement.id)
        .offset(requirement_offset).limit(LIMIT + 1)).all()
    links = db.execute(select(SprintQAItemRequirementLink, Requirement).join(Requirement,
        Requirement.id == SprintQAItemRequirementLink.requirement_id).where(
            SprintQAItemRequirementLink.policy_id == policy.id, SprintQAItemRequirementLink.project_id == project.id,
            SprintQAItemRequirementLink.workspace_id == project.workspace_id, Requirement.project_id == project.id,
            Requirement.workspace_id == project.workspace_id).order_by(SprintQAItemRequirementLink.created_at.desc(),
            SprintQAItemRequirementLink.id).offset(link_offset).limit(LIMIT + 1)).all()
    item_ids = {item['id'] for item in items}
    mapped_count = 0
    ordered_item_ids = sorted(item_ids)
    for start in range(0, len(ordered_item_ids), 500):
        mapped_count += db.scalar(select(func.count(distinct(SprintQAItemRequirementLink.item_id))).join(Requirement,
            Requirement.id == SprintQAItemRequirementLink.requirement_id).where(
                SprintQAItemRequirementLink.policy_id == policy.id, SprintQAItemRequirementLink.project_id == project.id,
                SprintQAItemRequirementLink.workspace_id == project.workspace_id, Requirement.project_id == project.id,
                Requirement.workspace_id == project.workspace_id,
                SprintQAItemRequirementLink.item_id.in_(ordered_item_ids[start:start + 500]))) or 0
    summary = {'available': True, 'items': len(item_ids), 'mapped_items': mapped_count} if scope is not None else {
        'available': False, 'reason': reason or 'Current sprint evidence is unavailable.'}
    response.headers['Cache-Control'] = 'no-store'
    return {'project_id': project.id, 'policy_version': policy.version, 'sprint': sprint, 'sprint_reason': reason,
        'can_manage': str(member.role or '').strip().casefold() in MANAGERS,
        'items': [{'id': item['id'], 'key': _title(item['key']) if item.get('key') else None,
                   'title': _title(item['title']) if item.get('title') else None} for item in representable[item_offset:item_offset + LIMIT]],
        'items_truncated': len(representable) > item_offset + LIMIT, 'items_unrepresentable': len(items) - len(representable),
        'item_offset': item_offset,
        'requirements': [{'id': row.id, 'title': _title(row.title), 'external_key': _title(row.external_key) if row.external_key else None,
                          'fingerprint': _fingerprint('requirement', row)} for row in requirements[:LIMIT]],
        'requirements_truncated': len(requirements) > LIMIT, 'requirement_offset': requirement_offset,
        'mapping_summary': summary, 'criterion_review': _criterion_review(db, project, policy, scope),
        'links': [{'id': link.id, 'item_id': link.item_id, 'item_current': link.item_id in item_ids if scope is not None else None,
                   'requirement_id': requirement.id, 'requirement_title': _title(requirement.title)} for link, requirement in links[:LIMIT]],
        'links_truncated': len(links) > LIMIT, 'link_offset': link_offset,
        'notice': 'These mappings record relationships only. They do not approve requirements or prove test coverage.'}


@router.post('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/items', status_code=201)
def link_item_requirement(project_id: str, sprint_record_id: str, payload: ItemLinkInput,
                          principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, member = _project_member(db, principal, project_id)
    if str(member.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to map sprint items.')
    source = db.scalar(select(SourceRecord).where(SourceRecord.id == sprint_record_id,
        SourceRecord.project_id == project.id, SourceRecord.workspace_id == project.workspace_id,
        SourceRecord.object_type == 'sprint_progress_snapshot'))
    if source is None:
        raise HTTPException(404, 'Sprint not found in this project.')
    connection = db.scalar(select(IntegrationConnection).where(IntegrationConnection.id == source.connection_id,
        IntegrationConnection.project_id == project.id, IntegrationConnection.workspace_id == project.workspace_id).with_for_update())
    if connection is None:
        raise HTTPException(409, 'The sprint connection is unavailable; refresh the evidence.')
    resource = db.scalar(select(IntegrationResource).where(IntegrationResource.id == source.resource_id,
        IntegrationResource.connection_id == connection.id).with_for_update())
    if resource is None or not resource.selected:
        raise HTTPException(409, 'The sprint resource is no longer selected; refresh the evidence.')
    db.expire_all()
    policy = _policy(db, project, sprint_record_id, lock=True)
    if policy is None:
        raise HTTPException(404, 'Sprint QA policy not found in this project.')
    if policy.version != payload.expected_policy_version:
        raise HTTPException(409, 'The sprint QA policy changed; refresh before mapping.')
    requirement = db.scalar(select(Requirement).where(Requirement.id == payload.requirement_id,
        Requirement.project_id == project.id, Requirement.workspace_id == project.workspace_id).with_for_update())
    if requirement is None:
        raise HTTPException(404, 'Requirement not found in this project.')
    sprints, reason = _candidates(db, project)
    sprint = next((row for row in sprints if row['id'] == sprint_record_id), None)
    scope, scope_reason = _current_scope(db, project, sprint_record_id)
    if (sprint is None or sprint['fingerprint'] != payload.sprint_fingerprint or scope is None
            or not any(item['id'] == payload.item_id for item in scope['items'])
            or _fingerprint('requirement', requirement) != payload.requirement_fingerprint):
        raise HTTPException(409, reason or scope_reason or 'The sprint item or requirement changed; refresh before mapping.')
    link = SprintQAItemRequirementLink(workspace_id=project.workspace_id, project_id=project.id,
        policy_id=policy.id, item_id=payload.item_id, requirement_id=requirement.id, created_by=user.id)
    db.add(link)
    try:
        db.flush()
        record_audit(db, user, 'sprint_qa.item_mapped', 'sprint_qa_item_requirement_link', link.id,
                     {'project_id': project.id, 'policy_id': policy.id})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'This mapping already exists or changed; refresh and try again.') from None
    return {'id': link.id, 'item_id': link.item_id, 'requirement_id': link.requirement_id}


@router.delete('/projects/{project_id}/sprint-qa-policies/{sprint_record_id}/items/{link_id}')
def unlink_item_requirement(project_id: str, sprint_record_id: str, link_id: str,
                            principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    user, project, member = _project_member(db, principal, project_id)
    if str(member.role or '').strip().casefold() not in MANAGERS:
        raise HTTPException(403, 'A QA Lead or workspace Admin is required to remove sprint item mappings.')
    policy = _policy(db, project, sprint_record_id, lock=True)
    link = db.scalar(select(SprintQAItemRequirementLink).where(SprintQAItemRequirementLink.id == link_id,
        SprintQAItemRequirementLink.project_id == project.id, SprintQAItemRequirementLink.workspace_id == project.workspace_id,
        SprintQAItemRequirementLink.policy_id == policy.id)) if policy else None
    if link is None:
        raise HTTPException(404, 'Sprint item mapping not found.')
    record_audit(db, user, 'sprint_qa.item_unmapped', 'sprint_qa_item_requirement_link', link.id,
                 {'project_id': project.id, 'policy_id': policy.id})
    db.delete(link)
    db.commit()
    return {'deleted': True}
