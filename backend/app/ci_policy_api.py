"""Approved CI policy for a project and its compliance score from synced GitHub Actions runs.

The policy names the exact synced workflows that must pass on every commit pushed to a
branch. Nothing is inferred: without an approved policy, or without a complete current run
window, the Policy Compliance Score card stays N/A.
"""
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.authorization_policy import RELEASE_GOVERNANCE_MANAGERS
from app.database import get_db
from app.handoff_api import private_response
from app.models import CIPolicyRecord, Project, now_utc
from app.release_governance_api import _clean_text, _project_member
from app.schemas import Principal

router = APIRouter(prefix='/api', dependencies=[Depends(private_response)])
SOURCE = 'approved_ci_policy_and_selected_github_actions_runs'
LIMIT = ('Share of commits pushed to the policy branch in the latest synced GitHub Actions run window where every '
         'required workflow passed. It is not a security, compliance-framework or release verdict, and approved policy '
         'exceptions are not applied.')
WORKFLOW_ID = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+:[0-9]{1,20}$')
FAILED = {'failure', 'timed_out', 'startup_failure', 'cancelled', 'action_required'}


class CIPolicyDefinition(BaseModel):
    model_config = ConfigDict(extra='forbid')
    branch: str = Field(min_length=1, max_length=255)
    required_workflows: list[str] = Field(min_length=1, max_length=50)
    window_days: int = Field(strict=True, ge=1, le=90)

    @field_validator('branch')
    @classmethod
    def branch_name(cls, value):
        if not re.fullmatch(r'[A-Za-z0-9._/-]+', value) or '..' in value:
            raise ValueError('Branch must be a plain Git branch name.')
        return value

    @field_validator('required_workflows')
    @classmethod
    def workflow_ids(cls, value):
        if len(set(value)) != len(value) or any(not WORKFLOW_ID.fullmatch(item) for item in value):
            raise ValueError('Required workflows must be distinct synced workflow identifiers.')
        return value


class SaveCIPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_version: int = Field(strict=True, ge=0, le=2147483646)
    name: str = Field(min_length=1, max_length=100)
    rationale: str = Field(min_length=10, max_length=2000)
    definition: CIPolicyDefinition


def can_manage(membership):
    return str(membership.role or '').strip().casefold() in RELEASE_GOVERNANCE_MANAGERS


def latest_policy(db, project):
    row = db.scalar(select(CIPolicyRecord).where(CIPolicyRecord.project_id == project.id,
        CIPolicyRecord.workspace_id == project.workspace_id).order_by(CIPolicyRecord.version.desc()).limit(1))
    if row is not None:
        try:
            if row.version < 1:
                raise ValueError('Invalid version.')
            CIPolicyDefinition.model_validate(row.definition)
        except (TypeError, ValueError):
            raise HTTPException(409, 'The saved CI policy is invalid; approve a valid replacement.') from None
    return row


def policy_view(row):
    return None if row is None else {'id': row.id, 'project_id': row.project_id, 'workspace_id': row.workspace_id,
        'version': row.version, 'name': row.name, 'rationale': row.rationale, 'definition': row.definition,
        'approved_by': row.approved_by_name, 'created_at': row.created_at.isoformat()}


def project_rows(db, project):
    from app.project_card_metrics import _live_workspace_source_rows
    return [row for row in _live_workspace_source_rows(db, project.workspace_id) if row.project_id == project.id]


def workflow_inventory(rows):
    """Current synced GitHub Actions workflow definitions, keyed by '<repo>:<workflow id>'."""
    workflows = {}
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        if row.object_type == 'pipeline_definition' and payload.get('source') == 'github_actions' and WORKFLOW_ID.fullmatch(str(row.external_id)):
            workflows[str(row.external_id)] = {'id': str(row.external_id), 'name': row.title, 'path': payload.get('workflow_path'),
                'state': payload.get('workflow_state'), 'resource_id': str(row.resource_id)}
    return workflows


def compliance(definition, rows, now=None):
    """Evaluate commits pushed to the policy branch. Returns (result, reason)."""
    from app.project_card_metrics import _current_github_actions_run_records, _latest_github_actions_run_syncs
    policy = CIPolicyDefinition.model_validate(definition)
    workflows = workflow_inventory(rows)
    missing = [item for item in policy.required_workflows if item not in workflows]
    if missing:
        return None, 'A required workflow is no longer in the synced workflow inventory; approve an updated CI policy.'
    required_by_resource = defaultdict(set)
    for item in policy.required_workflows:
        required_by_resource[workflows[item]['resource_id']].add(item.rsplit(':', 1)[1])
    markers = _latest_github_actions_run_syncs(rows)
    if any(resource not in markers for resource in required_by_resource):
        return None, 'Sync the selected GitHub repository to load its Actions runs.'
    runs = _current_github_actions_run_records(rows, [row for row in rows if row.object_type == 'pipeline_run'
        and isinstance(row.payload, dict) and row.payload.get('source') == 'github_actions'])
    if not {str(row.resource_id) for row in runs} >= set(required_by_resource):
        return None, 'A selected repository has no complete current Actions run window; sync again.'
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=policy.window_days)
    commits = defaultdict(dict)
    for row in runs:
        payload = row.payload
        resource = str(row.resource_id)
        created = row.source_created_at
        if created is not None and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if (resource not in required_by_resource or payload.get('branch') != policy.branch or payload.get('event') != 'push'
                or created is None or created < since):
            continue
        sha = payload.get('head_sha')
        if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{40}', sha):
            return None, 'A synced run predates commit tracking; sync again before scoring the CI policy.'
        workflow = str(payload.get('workflow_id') or '')
        if workflow in required_by_resource[resource]:
            previous = commits[(resource, sha)].get(workflow)
            if previous is None or (previous.source_created_at or since) < created:
                commits[(resource, sha)][workflow] = row
    counts = {'compliant': 0, 'failed': 0, 'missing': 0, 'pending': 0}
    for (resource, _), found in commits.items():
        required = required_by_resource[resource]
        states = [found[item].payload for item in required if item in found]
        if any(state.get('conclusion') in FAILED for state in states):
            counts['failed'] += 1
        elif any(state.get('status') != 'completed' for state in states):
            counts['pending'] += 1
        elif len(states) < len(required):
            counts['missing'] += 1
        elif all(state.get('conclusion') == 'success' for state in states):
            counts['compliant'] += 1
        else:
            counts['failed'] += 1
    evaluated = counts['compliant'] + counts['failed'] + counts['missing']
    return {'counts': counts, 'evaluated': evaluated, 'workflows': [workflows[item] for item in policy.required_workflows],
            'since': since.isoformat()}, None


def ci_policy_card(db, title, rows, *, project_id=None, workspace_id=None):
    from app.project_card_metrics import _na

    def unavailable(reason, project=None, workspace=None):
        result = _na(title, reason, 'ci_policy_compliance', source=SOURCE, label='commits meeting the CI policy')
        result['provenance'].update(project_id=project, workspace_id=workspace)
        return result
    if not project_id:
        return unavailable('Select a project; CI policies are approved per project and are not averaged across a workspace.', None, workspace_id)
    project = db.get(Project, project_id) if db is not None else None
    if project is None:
        return unavailable('The selected project is unavailable.', project_id, workspace_id)
    try:
        policy = latest_policy(db, project)
    except HTTPException as error:
        return unavailable(str(error.detail), project.id, project.workspace_id)
    if policy is None:
        return unavailable('No CI policy has been approved for this project. A workspace governance manager can approve one from this card.', project.id, project.workspace_id)
    result, reason = compliance(policy.definition, rows)
    if reason:
        return unavailable(reason, project.id, project.workspace_id)
    counts, evaluated = result['counts'], result['evaluated']
    if evaluated == 0:
        return unavailable(f"No completed pushes to {policy.definition['branch']} in the policy window.", project.id, project.workspace_id)
    percent = counts['compliant'] * 100 / evaluated
    details = [
        {'label': 'Commits meeting the policy', 'value': f"{counts['compliant']} of {evaluated}"},
        {'label': 'A required workflow failed', 'value': str(counts['failed'])},
        {'label': 'A required workflow did not run', 'value': str(counts['missing'])},
        {'label': 'Still running (not scored)', 'value': str(counts['pending'])},
        {'label': 'Policy', 'value': f"{policy.name} · version {policy.version} · approved by {policy.approved_by_name}"},
        {'label': 'Branch and window', 'value': f"{policy.definition['branch']} pushes in the last {policy.definition['window_days']} days, within the latest synced run window"},
    ] + [{'label': 'Required workflow', 'value': f"{item['name']} ({item['path']})"} for item in result['workflows']]
    return {'id': 'ci_policy_compliance', 'title': title, 'metric': {'value': f'{percent:.0f}%', 'label': 'commits meeting the CI policy'},
        'description': LIMIT, 'status_line': f"{counts['compliant']} of {evaluated} pushes to {policy.definition['branch']} passed every required workflow",
        'details': details, 'source': 'project_live_data',
        'provenance': {'source': SOURCE, 'formula': 'commits where every required workflow concluded success / commits with every required workflow finished',
            'project_id': project.id, 'workspace_id': project.workspace_id, 'record_count': evaluated, 'policy_id': policy.id,
            'policy_version': policy.version, 'calculated_at': now_utc().isoformat()}}


@router.get('/projects/{project_id}/ci-policy')
def get_ci_policy(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, membership = _project_member(db, principal, project_id)
    rows = project_rows(db, project)
    workflows = sorted(workflow_inventory(rows).values(), key=lambda item: (item['name'] or '').casefold())
    policy = latest_policy(db, project)
    preview, reason = (compliance(policy.definition, rows) if policy else (None, 'No CI policy has been approved for this project.'))
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'can_manage': can_manage(membership),
        'policy': policy_view(policy), 'workflows': [{key: item[key] for key in ('id', 'name', 'path', 'state')} for item in workflows],
        'preview': preview, 'reason': reason, 'limitation': LIMIT}


@router.post('/projects/{project_id}/ci-policy')
def save_ci_policy(project_id: str, payload: SaveCIPolicy, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    if not can_manage(membership):
        raise HTTPException(403, 'A workspace governance manager must approve the CI policy.')
    db.scalar(select(Project).where(Project.id == project.id).with_for_update())
    current = latest_policy(db, project)
    if (current.version if current else 0) != payload.expected_version:
        raise HTTPException(409, 'The CI policy changed. Refresh before approving a new version.')
    workflows = workflow_inventory(project_rows(db, project))
    unknown = [item for item in payload.definition.required_workflows if item not in workflows]
    if unknown:
        raise HTTPException(422, 'Every required workflow must be in this project\'s current synced GitHub workflow inventory.')
    row = CIPolicyRecord(workspace_id=project.workspace_id, project_id=project.id, version=payload.expected_version + 1,
        name=_clean_text(payload.name, 'Policy name', 100, required=True),
        rationale=_clean_text(payload.rationale, 'Approval rationale', 2000, required=True),
        definition=payload.definition.model_dump(), approved_by=user.id, approved_by_name=user.display_name)
    db.add(row)
    try:
        db.flush()
        record_audit(db, user, 'ci_policy.approved', 'project', project.id, {'version': row.version, 'policy_id': row.id})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'The CI policy changed. Refresh before approving a new version.') from None
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'policy': policy_view(row)}
