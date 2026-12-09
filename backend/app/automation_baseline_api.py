"""Declared manual-effort baselines for automated activities, and the measured runs they apply to.

Run counts are measured (synced GitHub Actions runs, EngOS worker task runs). Minutes saved per run are a
baseline a governance manager declares and versions; the card labels the result as an estimate.
"""
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.authorization_policy import RELEASE_GOVERNANCE_MANAGERS
from app.database import get_db
from app.models import AgentTaskRun, AutomationBaseline, Project, now_utc
from app.release_governance_api import _clean_text, _project_member
from app.schemas import Principal

router = APIRouter(prefix='/api')
SOURCE = 'declared_automation_baseline_and_measured_runs'
WINDOW_DAYS = 30
ENGOS_TASKS = {'ri_analysis': 'EngOS RI analysis', 'automation_generation': 'EngOS automation generation',
               'meeting_extraction': 'EngOS meeting extraction'}
ACTIVITY = re.compile(r'^(github_workflow:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+:[0-9]{1,20}|engos_task:(ri_analysis|automation_generation|meeting_extraction))$')
LIMIT = ('Measured successful automated runs in the last 30 days multiplied by manual minutes per run that a manager declared. '
         'The minutes are an estimate, not a measurement, and the result is not a cost or ROI figure.')


class BaselineDefinition(BaseModel):
    model_config = ConfigDict(extra='forbid')
    minutes: dict[str, float] = Field(min_length=1, max_length=50)

    @field_validator('minutes')
    @classmethod
    def valid(cls, value):
        for key, minutes in value.items():
            if not ACTIVITY.fullmatch(key) or isinstance(minutes, bool) or not 0 < minutes <= 10080:
                raise ValueError('Each activity needs a known identifier and between 0 and 10080 minutes.')
        return value


class SaveBaseline(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(strict=True, ge=0, le=2147483646)
    rationale: str = Field(min_length=10, max_length=2000)
    definition: BaselineDefinition


def can_manage(membership):
    return str(membership.role or '').strip().casefold() in RELEASE_GOVERNANCE_MANAGERS


def latest_baseline(db, project):
    return db.scalar(select(AutomationBaseline).where(AutomationBaseline.project_id == project.id)
        .order_by(AutomationBaseline.version.desc()).limit(1))


def activities(rows):
    found = {f'engos_task:{key}': label for key, label in ENGOS_TASKS.items()}
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        if row.object_type == 'pipeline_definition' and payload.get('source') == 'github_actions':
            key = f'github_workflow:{row.external_id}'
            if ACTIVITY.fullmatch(key):
                found[key] = f'GitHub workflow: {row.title}'
    return found


def measured_runs(db, project, rows, keys, now=None):
    """Successful runs in the window per activity; None when an activity cannot be measured completely."""
    from app.project_card_metrics import _current_github_actions_run_records
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=WINDOW_DAYS)
    counts, gaps = {}, []
    workflow_keys = [key for key in keys if key.startswith('github_workflow:')]
    if workflow_keys:
        runs = _current_github_actions_run_records(rows, [row for row in rows if row.object_type == 'pipeline_run'
            and isinstance(row.payload, dict) and row.payload.get('source') == 'github_actions'])
        if not runs:
            gaps.append('GitHub Actions runs are not synced in a complete current window.')
        for key in workflow_keys:
            workflow_id = key.rsplit(':', 1)[1]
            counts[key] = sum(1 for row in runs if str(row.payload.get('workflow_id')) == workflow_id
                and row.payload.get('conclusion') == 'success'
                and row.source_created_at is not None
                and (row.source_created_at if row.source_created_at.tzinfo else row.source_created_at.replace(tzinfo=timezone.utc)) >= since)
    for key in keys:
        if key.startswith('engos_task:'):
            counts[key] = db.scalar(select(func.count()).select_from(AgentTaskRun).where(
                AgentTaskRun.project_id == project.id, AgentTaskRun.task_type == key.split(':', 1)[1],
                AgentTaskRun.status == 'completed', AgentTaskRun.completed_at >= since)) or 0
    return counts, gaps


def project_rows(db, project):
    from app.project_card_metrics import _live_workspace_source_rows
    return [row for row in _live_workspace_source_rows(db, project.workspace_id) if row.project_id == project.id]


@router.get('/projects/{project_id}/automation-baseline')
def get_baseline(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, membership = _project_member(db, principal, project_id)
    baseline = latest_baseline(db, project)
    rows = project_rows(db, project)
    known = activities(rows)
    counts, gaps = measured_runs(db, project, rows, list(known))
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'can_manage': can_manage(membership), 'limitation': LIMIT,
        'window_days': WINDOW_DAYS, 'gaps': gaps,
        'activities': [{'id': key, 'label': label, 'successful_runs': counts.get(key, 0)} for key, label in sorted(known.items(), key=lambda item: item[1])],
        'baseline': None if baseline is None else {'id': baseline.id, 'version': baseline.version, 'rationale': baseline.rationale,
            'definition': baseline.definition, 'approved_by': baseline.approved_by_name, 'created_at': baseline.created_at.isoformat()}}


@router.post('/projects/{project_id}/automation-baseline')
def save_baseline(project_id: str, payload: SaveBaseline, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    if not can_manage(membership):
        raise HTTPException(403, 'A workspace governance manager must approve automation baselines.')
    db.scalar(select(Project).where(Project.id == project.id).with_for_update())
    current = latest_baseline(db, project)
    if (current.version if current else 0) != payload.expected_version:
        raise HTTPException(409, 'The baseline changed. Refresh before approving a new version.')
    known = activities(project_rows(db, project))
    if set(payload.definition.minutes) - set(known):
        raise HTTPException(422, 'Every activity must be a synced workflow or an EngOS task type in this project.')
    row = AutomationBaseline(workspace_id=project.workspace_id, project_id=project.id, version=payload.expected_version + 1,
        rationale=_clean_text(payload.rationale, 'Baseline rationale', 2000, required=True), definition=payload.definition.model_dump(),
        approved_by=user.id, approved_by_name=user.display_name)
    db.add(row)
    try:
        db.flush()
        record_audit(db, user, 'automation_baseline.approved', 'project', project.id, {'version': row.version, 'baseline_id': row.id})
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'The baseline changed. Refresh before approving a new version.') from None
    return {'project_id': project.id, 'version': row.version}


def automation_impact_card(db, title, rows, *, project_id=None, workspace_id=None):
    from app.project_card_metrics import _na

    def unavailable(reason, project=None, workspace=None):
        result = _na(title, reason, 'automation_impact', source=SOURCE, label='manual hours avoided (declared baseline)')
        result['provenance'].update(project_id=project, workspace_id=workspace)
        return result
    if not project_id:
        return unavailable('Select a project; baselines are declared per project.', None, workspace_id)
    project = db.get(Project, project_id) if db is not None else None
    if project is None:
        return unavailable('The selected project is unavailable.', project_id, workspace_id)
    baseline = latest_baseline(db, project)
    if baseline is None:
        return unavailable('No manual-effort baseline has been approved. A governance manager can declare minutes per automated run from this card.', project.id, None)
    minutes = baseline.definition.get('minutes', {})
    known = activities(rows)
    missing = [key for key in minutes if key not in known]
    if missing:
        return unavailable('A baselined workflow is no longer synced; approve an updated baseline.', project.id, None)
    counts, gaps = measured_runs(db, project, rows, list(minutes))
    if gaps:
        return unavailable(gaps[0], project.id, None)
    hours = sum(counts[key] * minutes[key] for key in minutes) / 60
    details = [{'label': known[key], 'value': f"{counts[key]} successful runs × {minutes[key]:g} min"} for key in sorted(minutes, key=lambda item: known[item])]
    details.append({'label': 'Baseline', 'value': f"version {baseline.version} · approved by {baseline.approved_by_name}"})
    return {'id': 'automation_impact', 'title': title, 'metric': {'value': f"{hours:.1f} h", 'label': 'manual hours avoided (declared baseline)'},
        'description': LIMIT, 'status_line': f"{sum(counts.values())} successful automated runs in the last {WINDOW_DAYS} days",
        'details': details, 'source': 'project_live_data',
        'provenance': {'source': SOURCE, 'formula': 'sum over baselined activities of successful runs in the last 30 days × declared manual minutes per run / 60',
            'project_id': project.id, 'workspace_id': None, 'baseline_version': baseline.version, 'mapping_status': 'mapped',
            'record_count': sum(counts.values()), 'calculated_at': now_utc().isoformat()}}
