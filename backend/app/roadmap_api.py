"""Persisted operator-authored roadmap; no inferred strategy or provider writes."""
import math
from datetime import date
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api import ensure_user, record_audit, require_workspace_access
from app.auth import current_principal
from app.authorization_policy import PRODUCT_ROADMAP_MANAGERS
from app.database import get_db
from app.models import Project, RoadmapInitiative, RoadmapRevision, User, WorkspaceMembership, now_utc
from app.policy_exceptions import members
from app.release_governance_api import _project_member, _clean_text
from app.schemas import Principal

router = APIRouter(prefix='/api')


class InitiativeInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=180)
    owner_id: str = Field(min_length=1, max_length=36)
    strategic_outcome: str = Field(min_length=1, max_length=2000)
    outcome_reference: str = Field(min_length=1, max_length=2000)
    priority: Literal['critical', 'high', 'medium', 'low']
    position: int = Field(ge=0, le=100000, strict=True)
    target_start: date
    target_end: date
    status: Literal['planned', 'active', 'completed', 'cancelled'] = 'planned'
    kind: Literal['product', 'digital_transformation'] = 'product'
    outcome_metric: str | None = Field(default=None, max_length=120)
    outcome_unit: str | None = Field(default=None, max_length=24)
    baseline_value: float | None = None
    target_value: float | None = None
    actual_value: float | None = None


class CreateInitiative(InitiativeInput):
    request_id: UUID


class UpdateInitiative(InitiativeInput):
    version: int = Field(ge=1, le=2147483646, strict=True)


def scope_query(workspace_id, project_id=None):
    query = select(RoadmapInitiative).join(Project, Project.id == RoadmapInitiative.project_id).where(
        Project.workspace_id == workspace_id, RoadmapInitiative.workspace_id == workspace_id)
    return query.where(RoadmapInitiative.project_id == project_id) if project_id else query


def fields(payload, active_members):
    if payload.owner_id not in active_members:
        raise HTTPException(422, 'Choose an active member of this workspace as owner.')
    if payload.target_end < payload.target_start:
        raise HTTPException(422, 'Target end must be on or after target start.')
    values = payload.model_dump(exclude={'request_id', 'version'})
    outcome_keys = ['outcome_metric', 'outcome_unit', 'baseline_value', 'target_value', 'actual_value']
    if values['kind'] == 'product':
        if any(values[key] is not None for key in outcome_keys):
            raise HTTPException(422, 'Measured outcomes are recorded only on digital-transformation initiatives.')
    else:
        for key in ['outcome_metric', 'outcome_unit']:
            if not values[key] or not values[key].strip() or any(ord(char) < 32 or ord(char) == 127 for char in values[key]):
                raise HTTPException(422, 'Name the measured outcome and its unit.')
            values[key] = _clean_text(values[key], key.replace('_', ' '), 120 if key == 'outcome_metric' else 24, required=True)
        numbers = [values[key] for key in ['baseline_value', 'target_value', 'actual_value'] if values[key] is not None]
        if values['baseline_value'] is None or values['target_value'] is None or any(not math.isfinite(number) or abs(number) > 1e12 for number in numbers):
            raise HTTPException(422, 'Enter a finite baseline and target for the measured outcome.')
        if values['baseline_value'] == values['target_value']:
            raise HTTPException(422, 'Baseline and target must differ.')
    for key, limit in [('title', 180), ('strategic_outcome', 2000), ('outcome_reference', 2000)]:
        value = values[key]
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise HTTPException(422, 'Planning fields cannot contain control characters.')
        values[key] = _clean_text(value, key.replace('_', ' '), limit, required=True)
    try:
        reference = urlsplit(values['outcome_reference'])
        valid = reference.scheme == 'https' and reference.hostname and not reference.username and not reference.password
    except ValueError:
        valid = False
    if not valid or any(char.isspace() for char in values['outcome_reference']):
        raise HTTPException(422, 'Use an HTTPS strategy or outcome reference without embedded credentials. EngOS does not fetch or verify this link.')
    return values


def snapshot(row):
    return {key: (getattr(row, key).isoformat() if key in {'target_start', 'target_end'} else getattr(row, key))
        for key in ['title', 'owner_id', 'strategic_outcome', 'outcome_reference', 'priority', 'position', 'target_start', 'target_end', 'status',
                    'kind', 'outcome_metric', 'outcome_unit', 'baseline_value', 'target_value', 'actual_value']}


def view(row, active_members, project_name):
    return dict(id=row.id, workspace_id=row.workspace_id, project_id=row.project_id, version=row.version,
        project_name=project_name,
        **snapshot(row), owner_available=row.owner_id in active_members,
        owner_name=active_members.get(row.owner_id, {}).get('name', 'Unavailable owner'),
        created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat())


def status_counts(db, query, kind=None):
    conditions = [RoadmapInitiative.id.in_(query.with_only_columns(RoadmapInitiative.id))]
    if kind:
        conditions.append(RoadmapInitiative.kind == kind)
    return dict(db.execute(select(RoadmapInitiative.status, func.count()).where(*conditions).group_by(RoadmapInitiative.status)).all())


def inventory(db, workspace_id, project_id, can_manage, after):
    query = scope_query(workspace_id, project_id)
    counts = status_counts(db, query)
    if after:
        cursor = db.scalar(query.where(RoadmapInitiative.id == after))
        if cursor is None: raise HTTPException(422, 'Roadmap cursor is unavailable in this scope.')
        query = query.where((RoadmapInitiative.position > cursor.position) | ((RoadmapInitiative.position == cursor.position) & (RoadmapInitiative.id > cursor.id)))
    rows = db.scalars(query.order_by(RoadmapInitiative.position, RoadmapInitiative.id).limit(51)).all()
    active_members = members(db, workspace_id)
    project_names = dict(db.execute(select(Project.id, Project.name).where(Project.id.in_({row.project_id for row in rows}))).all())
    return dict(project_id=project_id, workspace_id=workspace_id, can_manage=bool(project_id and can_manage),
        source='persisted_product_roadmap', summary=counts, total=sum(counts.values()),
        members=sorted(active_members.values(), key=lambda member: (member['name'], member['id'])) if project_id else [],
        initiatives=[view(row, active_members, project_names[row.project_id]) for row in rows[:50]],
        next_cursor=rows[49].id if len(rows) > 50 else None, calculated_at=now_utc().isoformat())


@router.get('/projects/{project_id}/roadmap')
def project_roadmap(project_id: str, after: str | None = Query(default=None, max_length=36), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, membership = _project_member(db, principal, project_id)
    return inventory(db, project.workspace_id, project.id, membership.role.strip().casefold() in PRODUCT_ROADMAP_MANAGERS, after)


@router.get('/workspaces/{workspace_id}/roadmap')
def workspace_roadmap(workspace_id: str, after: str | None = Query(default=None, max_length=36), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user = ensure_user(db, principal)
    require_workspace_access(db, user, workspace_id)
    if not user.is_active: raise HTTPException(403, 'An active workspace account is required.')
    return inventory(db, workspace_id, None, False, after)


def write_context(db, principal, project_id):
    user, project, membership = _project_member(db, principal, project_id)
    if membership.role.strip().casefold() not in PRODUCT_ROADMAP_MANAGERS:
        raise HTTPException(403, 'Your actual workspace role cannot manage product roadmap initiatives.')
    return user, project, members(db, project.workspace_id)


def save_revision(db, row, user, action):
    db.add(RoadmapRevision(initiative_id=row.id, version=row.version, changed_by=user.id, snapshot=snapshot(row)))
    record_audit(db, user, action, 'roadmap_initiative', row.id,
        {'project_id': row.project_id, 'version': row.version, 'status': row.status})


@router.post('/projects/{project_id}/roadmap', status_code=201)
def create_initiative(project_id: str, payload: CreateInitiative, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, active_members = write_context(db, principal, project_id)
    row = RoadmapInitiative(workspace_id=project.workspace_id, project_id=project.id, request_id=str(payload.request_id),
        created_by=user.id, **fields(payload, active_members))
    db.add(row)
    try:
        db.flush(); save_revision(db, row, user, 'roadmap.initiative_created'); db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'This request was already recorded. Refresh the roadmap before retrying.')
    return view(row, active_members, project.name)


@router.put('/projects/{project_id}/roadmap/{initiative_id}')
def update_initiative(project_id: str, initiative_id: str, payload: UpdateInitiative, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, active_members = write_context(db, principal, project_id)
    row = db.scalar(scope_query(project.workspace_id, project.id).where(RoadmapInitiative.id == initiative_id).with_for_update(of=RoadmapInitiative))
    if row is None: raise HTTPException(404, 'Roadmap initiative is unavailable in this project.')
    values = fields(payload, active_members)
    changed = db.execute(update(RoadmapInitiative).where(RoadmapInitiative.id == row.id, RoadmapInitiative.version == payload.version)
        .values(**values, version=payload.version + 1, updated_at=now_utc()).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        db.rollback(); raise HTTPException(409, 'This initiative changed. Refresh and review the latest version before editing.')
    db.refresh(row); save_revision(db, row, user, 'roadmap.initiative_updated'); db.commit()
    return view(row, active_members, project.name)


@router.get('/projects/{project_id}/roadmap/{initiative_id}/history')
def initiative_history(project_id: str, initiative_id: str, before_version: int | None = Query(default=None, ge=1, le=2147483647), principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, _ = _project_member(db, principal, project_id)
    row = db.scalar(scope_query(project.workspace_id, project.id).where(RoadmapInitiative.id == initiative_id))
    if row is None: raise HTTPException(404, 'Roadmap initiative is unavailable in this project.')
    query = select(RoadmapRevision).where(RoadmapRevision.initiative_id == row.id)
    if before_version: query = query.where(RoadmapRevision.version < before_version)
    rows = db.scalars(query.order_by(RoadmapRevision.version.desc()).limit(51)).all()
    return dict(project_id=project.id, initiative_id=row.id,
        revisions=[dict(version=item.version, snapshot=item.snapshot, changed_by=item.changed_by, created_at=item.created_at.isoformat()) for item in rows[:50]],
        next_before_version=rows[49].version if len(rows) > 50 else None)


def roadmap_card(db, title, *, project_id=None, workspace_id=None):
    from app.project_card_metrics import _na
    if db is None: return _na(title, 'Recorded product roadmap initiatives require a persisted scope.', 'product_roadmap')
    project = db.get(Project, project_id) if project_id else None
    if project_id and project is None: return _na(title, 'The selected project is unavailable.', 'product_roadmap')
    wid = workspace_id or project.workspace_id
    counts = status_counts(db, scope_query(wid, project_id), 'product')
    missing_owners = db.scalar(select(func.count()).select_from(RoadmapInitiative)
        .outerjoin(User, User.id == RoadmapInitiative.owner_id)
        .outerjoin(WorkspaceMembership, and_(WorkspaceMembership.user_id == RoadmapInitiative.owner_id, WorkspaceMembership.workspace_id == wid))
        .where(RoadmapInitiative.id.in_(scope_query(wid, project_id).with_only_columns(RoadmapInitiative.id)),
            RoadmapInitiative.status != 'cancelled', RoadmapInitiative.kind == 'product', or_(User.id.is_(None), User.is_active.is_(False), WorkspaceMembership.id.is_(None)))) or 0
    value = sum(count for status, count in counts.items() if status != 'cancelled')
    return dict(id='product_roadmap', title=title, metric={'value':str(value),'label':'non-cancelled recorded initiatives'},
        description='User-authored product initiatives with an accountable owner, explicit priority/order, target dates and an operator-entered strategic outcome reference. Dates are plans, completed status is manually recorded, and references are not fetched or verified. This is not an AI-generated strategy or measured business impact.',
        status_line='Persisted product planning records', source='project_live_data',
        details=[{'label':status.title(),'value':str(counts.get(status,0))} for status in ['planned','active','completed','cancelled']]
            + [{'label':'Owner reassignment required','value':str(missing_owners)}],
        provenance={'source':'persisted_product_roadmap','formula':'count all persisted project/workspace roadmap initiatives except cancelled; no delivery forecast or strategy quality is inferred',
            'project_id':project_id,'workspace_id':wid if not project_id else None,'mapping_status':'mapped','record_count':sum(counts.values()),'calculated_at':now_utc().isoformat()})


def transformation_card(db, title, *, project_id=None, workspace_id=None):
    """Digital-transformation initiatives with operator-recorded baseline, target and actual outcomes."""
    from app.project_card_metrics import _na
    if db is None:
        return _na(title, 'Recorded transformation initiatives require a persisted scope.', 'digital_transformation')
    project = db.get(Project, project_id) if project_id else None
    if project_id and project is None:
        return _na(title, 'The selected project is unavailable.', 'digital_transformation')
    wid = workspace_id or project.workspace_id
    rows = db.scalars(scope_query(wid, project_id).where(RoadmapInitiative.kind == 'digital_transformation',
        RoadmapInitiative.status != 'cancelled').order_by(RoadmapInitiative.position, RoadmapInitiative.id).limit(201)).all()
    if not rows:
        result = _na(title, 'No digital-transformation initiatives are recorded. Add one from the roadmap with an owner, dates and a measured baseline, target and actual outcome.', 'digital_transformation',
                     source='persisted_digital_transformation_roadmap', label='recorded transformation initiatives')
        result['provenance'].update(project_id=project_id, workspace_id=wid if not project_id else None)
        return result
    measured = [row for row in rows if row.actual_value is not None]
    reached = [row for row in measured if (row.actual_value - row.baseline_value) / (row.target_value - row.baseline_value) >= 1]

    def progress(row):
        if row.actual_value is None:
            return 'actual not recorded'
        share = (row.actual_value - row.baseline_value) / (row.target_value - row.baseline_value) * 100
        return f"{share:.0f}% of the way from baseline to target"
    details = [{'label': row.title, 'value': f"{row.status} · {row.outcome_metric}: {row.baseline_value:g} → {row.target_value:g} {row.outcome_unit}"
                + (f", actual {row.actual_value:g}" if row.actual_value is not None else '') + f" · {progress(row)} · due {row.target_end.isoformat()}"}
               for row in rows[:10]]
    if len(rows) > 10:
        details.append({'label': 'More initiatives', 'value': str(len(rows) - 10)})
    return dict(id='digital_transformation', title=title, metric={'value': str(len(rows)), 'label': 'recorded transformation initiatives'},
        description='Operator-recorded digital-transformation initiatives with an accountable owner, dates and a named outcome measured as baseline, target and actual. Actual values are entered by people, not measured by EngOS.',
        status_line=f"{len(measured)} with a recorded actual · {len(reached)} at or past target", source='project_live_data', details=details,
        provenance={'source': 'persisted_digital_transformation_roadmap', 'formula': 'count non-cancelled digital-transformation initiatives; progress = (actual - baseline) / (target - baseline)',
            'project_id': project_id, 'workspace_id': wid if not project_id else None, 'mapping_status': 'mapped', 'record_count': len(rows), 'calculated_at': now_utc().isoformat()})
