"""Explicit links between current imported sprint scopes and provider releases."""
from hashlib import sha256
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.database import get_db
from app.models import IntegrationConnection, SourceRecord, SprintReleaseLink
from app.provider_evidence import current_azure_release_evidence
from app.project_card_metrics import _current_release_frequency_inventory, _current_sprint_progress_inventory, _explicit_source_datetime, _live_source_rows
from app.release_governance_api import _project_member, RELEASE_GOVERNANCE_MANAGERS
from app.schemas import Principal

router = APIRouter(prefix='/api')
LINK_MANAGERS = RELEASE_GOVERNANCE_MANAGERS | {'super admin'}


class LinkInput(BaseModel):
    sprint_id: str = Field(min_length=1, max_length=36)
    release_id: str = Field(min_length=1, max_length=36)
    sprint_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    release_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_id: UUID


def _fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _safe_title(value):
    return ' '.join(''.join(c for c in str(value or '') if ord(c) >= 32 and ord(c) != 127).split())[:180] or 'Untitled'


def _require_link_manager(membership):
    if str(membership.role or '').strip().casefold() not in LINK_MANAGERS:
        raise HTTPException(403, 'A release manager, engineering manager, or workspace admin is required.')


def _ado_release_options(db, project):
    records, reason, count = current_azure_release_evidence(db, project_id=str(project.id), workspace_id=str(project.workspace_id))
    options = []
    for row in records:
        item = {'id': row.id, 'resource_id': row.resource_id, 'provider': 'azure_devops',
                'name': _safe_title(row.title), 'state': row.payload['status']}
        options.append({**item, 'fingerprint': _fingerprint(item)})
    return options, reason, bool(count)


def _candidates(db, project):
    rows = _live_source_rows(db, project.id)
    progress, sprint_reason, _ = _current_sprint_progress_inventory(db, project, rows)
    sprints = []
    if progress is not None and not sprint_reason:
        for sprint in progress['sprint_risk_evidence']:
            if not sprint.get('source_record_id'):
                continue
            item = {'id': sprint['source_record_id'], 'resource_id': sprint['resource_id'],
                    'provider': sprint['source'], 'name': _safe_title(sprint['name'])}
            sprints.append({**item, 'fingerprint': _fingerprint(item)})
    releases, release_reason, _ = _current_release_frequency_inventory(db, project, rows)
    options = []
    if not release_reason:
        for row in releases:
            payload = row.payload if isinstance(row.payload, dict) else {}
            provider = payload.get('source')
            # Drafts are not published releases. Unreleased Jira versions are valid plans.
            if provider == 'github' and (payload.get('draft') is not False or not _explicit_source_datetime(payload.get('published_at'))):
                continue
            if provider == 'jira' and (type(payload.get('released')) is not bool or payload.get('archived') is not False):
                continue
            if provider not in {'jira', 'github'}:
                continue
            item = {'id': row.id, 'resource_id': row.resource_id, 'provider': provider,
                    'name': _safe_title(payload.get('tag_name') or row.title),
                    'state': ('released' if payload.get('released') is True else 'unreleased') if provider == 'jira' else 'published'}
            options.append({**item, 'fingerprint': _fingerprint(item)})
    ado_options, ado_reason, has_ado_resources = _ado_release_options(db, project)
    options.extend(ado_options)
    if has_ado_resources and not ado_reason and release_reason and release_reason.startswith('Connect and select a Jira project or GitHub repository'):
        release_reason = None
    elif ado_reason:
        release_reason = f'{release_reason} {ado_reason}' if release_reason and not release_reason.startswith('Connect and select a Jira project or GitHub repository') else ado_reason
    return sprints, sprint_reason, options, release_reason


@router.get('/projects/{project_id}/sprint-release-links')
def list_links(project_id: str, response: Response, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, membership = _project_member(db, principal, project_id)
    sprints, sprint_reason, releases, release_reason = _candidates(db, project)
    sprint_by_id = {row['id']: row for row in sprints}
    release_by_id = {row['id']: row for row in releases}
    links = db.scalars(select(SprintReleaseLink).where(SprintReleaseLink.project_id == project.id,
        SprintReleaseLink.workspace_id == project.workspace_id).order_by(SprintReleaseLink.created_at.desc(), SprintReleaseLink.id).limit(101)).all()
    response.headers['Cache-Control'] = 'no-store'
    return {'project_id': project.id, 'workspace_id': project.workspace_id,
        'can_manage': str(membership.role or '').strip().casefold() in LINK_MANAGERS,
        'sprints': sprints[:100], 'sprints_truncated': len(sprints) > 100, 'sprint_reason': sprint_reason,
        'releases': releases[:100], 'releases_truncated': len(releases) > 100, 'release_reason': release_reason,
        'links': [{'id': link.id, 'sprint': sprint_by_id.get(link.sprint_record_id),
                   'release': release_by_id.get(link.release_record_id),
                   'current': link.sprint_record_id in sprint_by_id and link.release_record_id in release_by_id,
                   'created_at': link.created_at.isoformat()} for link in links[:100]],
        'links_truncated': len(links) > 100}


@router.post('/projects/{project_id}/sprint-release-links', status_code=201)
def create_link(project_id: str, payload: LinkInput, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    _require_link_manager(membership)
    # Lock provider connections in stable order against sync finalization/disconnect.
    connections = db.scalars(select(IntegrationConnection).join(SourceRecord, SourceRecord.connection_id == IntegrationConnection.id)
        .where(SourceRecord.id.in_([payload.sprint_id, payload.release_id]), SourceRecord.project_id == project.id,
               SourceRecord.workspace_id == project.workspace_id, IntegrationConnection.project_id == project.id,
               IntegrationConnection.workspace_id == project.workspace_id)
        .order_by(IntegrationConnection.id).with_for_update(of=IntegrationConnection)).all()
    if not connections:
        raise HTTPException(409, 'The selected source records are unavailable; refresh the evidence.')
    sprints, sprint_reason, releases, release_reason = _candidates(db, project)
    sprint = next((row for row in sprints if row['id'] == payload.sprint_id), None)
    release = next((row for row in releases if row['id'] == payload.release_id), None)
    if not sprint or not release or sprint['fingerprint'] != payload.sprint_fingerprint or release['fingerprint'] != payload.release_fingerprint:
        raise HTTPException(409, sprint_reason or release_reason or 'The selected evidence changed; refresh and choose it again.')
    link = SprintReleaseLink(workspace_id=project.workspace_id, project_id=project.id,
        sprint_record_id=sprint['id'], release_record_id=release['id'], request_id=str(payload.request_id), created_by=user.id)
    db.add(link)
    try:
        db.flush()
        record_audit(db, user, 'sprint_release.linked', 'sprint_release_link', link.id, {'project_id': project.id})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'This sprint and release are already linked or the request was already used.') from None
    return {'id': link.id, 'project_id': project.id}


@router.delete('/projects/{project_id}/sprint-release-links/{link_id}')
def delete_link(project_id: str, link_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    _require_link_manager(membership)
    link = db.scalar(select(SprintReleaseLink).where(SprintReleaseLink.id == link_id,
        SprintReleaseLink.project_id == project.id, SprintReleaseLink.workspace_id == project.workspace_id))
    if link is None:
        raise HTTPException(404, 'Link not found.')
    record_audit(db, user, 'sprint_release.unlinked', 'sprint_release_link', link.id, {'project_id': project.id})
    db.delete(link)
    db.commit()
    return {'deleted': True}
