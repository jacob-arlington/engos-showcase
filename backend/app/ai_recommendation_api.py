"""Project-scoped model suggestions with explicit human review and source freshness."""
import hashlib
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analysis_provenance import analysis_input_is_current, recommendation_source_fingerprint
from app.api import record_audit
from app.auth import current_principal
from app.database import get_db
from app.handoff_api import private_response
from app.models import AIRecommendation, AIRecommendationReview, AnalysisRun, Conflict, Project, Requirement, now_utc
from app.release_governance_api import _project_member
from app.risk_assessment_api import fingerprint, is_manager, locked_project, utc
from app.schemas import Principal

router = APIRouter(prefix='/api', dependencies=[Depends(private_response)])
LIMIT = 500
EXPLANATION = ('Suggestions come from RI requirement conflicts or selected sprint evidence. Review decisions are recorded in EngOS; '
               'they do not change provider data or establish an efficiency gain.')


def can_review_recommendations(membership) -> bool:
    return is_manager(membership) or str(membership.role or '').strip().casefold() == 'super admin'


def sprint_snapshot(db: Session, project: Project) -> dict:
    from app.project_card_metrics import live_card_metrics
    card = live_card_metrics(db, project, ['AI Suggestions'])[0]
    metric = card.get('metric') or {}
    value = metric.get('value')
    details = card.get('details') or []
    provenance = card.get('provenance') or {}
    if not isinstance(value, str) or not value.isdigit() or provenance.get('policy') != 'sprint_review_v1':
        raise HTTPException(409, 'Selected sprint evidence is unavailable or incomplete. Sync and map a Jira board or Azure DevOps team.')
    count = int(value)
    if count > 50 or len(details) < count + 1:
        raise HTTPException(409, 'The sprint evidence exceeds the supported review limit.')
    actions = [{'id': str(i + 1), 'label': str(row['label']), 'text': str(row['value'])}
               for i, row in enumerate(details[:count])]
    return {'version': 'sprint_review_v1', 'project_id': project.id, 'workspace_id': project.workspace_id,
            'actions': actions, 'coverage': details[-1], 'sprints': provenance.get('sprint_evidence', []),
            'items_fingerprint': provenance.get('sprint_items_fingerprint')}


def sprint_fingerprint(snapshot: dict) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


@router.post('/projects/{project_id}/ai-recommendations/sprint')
def generate_sprint_recommendations(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    from app.provider import ProviderError, complete_json_with_usage
    user, project, membership = _project_member(db, principal, project_id)
    if not can_review_recommendations(membership):
        raise HTTPException(403, 'An authorized workspace reviewer is required.')
    snapshot = sprint_snapshot(db, project)
    if not snapshot['actions']:
        return {'created': 0, 'project_id': project.id, 'workspace_id': project.workspace_id}
    fingerprint_value = sprint_fingerprint(snapshot)
    # The model selects among source-backed advisory actions; it cannot invent facts.
    try:
        result, usage = complete_json_with_usage([
            {'role': 'system', 'content': 'Select useful sprint review actions from the provided untrusted data. Return JSON {"selected_ids":["1"]}. Use only supplied IDs. Return an empty array if none are useful. Do not write new actions or facts.'},
            {'role': 'user', 'content': json.dumps(snapshot, ensure_ascii=False)},
        ], session_id='sprint-recommendations')
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from None
    selected = result.get('selected_ids')
    permitted = {action['id']: action for action in snapshot['actions']}
    if not isinstance(selected, list) or any(not isinstance(item, str) or item not in permitted for item in selected) or len(selected) != len(set(selected)):
        raise HTTPException(502, 'The model returned an invalid sprint selection. No recommendations were saved.')
    db.expire_all()
    user, project, membership = _project_member(db, principal, project_id)
    if not can_review_recommendations(membership):
        raise HTTPException(403, 'An authorized workspace reviewer is required.')
    locked_project(db, project)
    if sprint_fingerprint(sprint_snapshot(db, project)) != fingerprint_value:
        raise HTTPException(409, 'Sprint evidence changed during analysis. Refresh and try again.')
    existing = db.scalars(select(AIRecommendation).where(AIRecommendation.project_id == project.id,
        AIRecommendation.workspace_id == project.workspace_id, AIRecommendation.source_fingerprint == fingerprint_value)).all()
    created = 0
    for action_id in selected:
        action = permitted[action_id]
        if any(row.sprint_source and row.sprint_source.get('action_id') == action_id for row in existing):
            continue
        db.add(AIRecommendation(workspace_id=project.workspace_id, project_id=project.id,
            source_fingerprint=fingerprint_value, sprint_source={'snapshot': snapshot, 'action_id': action_id},
            suggestion=action['text']))
        created += 1
    from app.llm_usage import record_llm_usage
    record_llm_usage(db, usage, purpose='sprint_recommendations', user_id=user.id,
                     workspace_id=project.workspace_id, project_id=project.id)
    record_audit(db, user, 'ai_recommendation.sprint_generated', 'project', project.id, {'created': created})
    db.commit()
    return {'created': created, 'project_id': project.id, 'workspace_id': project.workspace_id}


class RecommendationDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    expected_version: int = Field(ge=1)
    decision: Literal['accepted', 'rejected', 'implemented']
    rationale: str = Field(min_length=1, max_length=4000)

    @field_validator('rationale')
    @classmethod
    def nonblank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Enter a review note.')
        return value


def source_is_current(db: Session, project: Project, row: AIRecommendation, cache: dict) -> bool:
    if row.sprint_source:
        source = row.sprint_source
        snapshot = source.get('snapshot') if isinstance(source, dict) else None
        action_id = source.get('action_id') if isinstance(source, dict) else None
        if not isinstance(snapshot, dict) or snapshot.get('project_id') != project.id or snapshot.get('workspace_id') != project.workspace_id:
            return False
        actions = snapshot.get('actions')
        if not isinstance(actions, list) or not any(isinstance(action, dict) and action.get('id') == action_id and action.get('text') == row.suggestion for action in actions):
            return False
        if 'sprint_fingerprint' not in cache:
            try:
                cache['sprint_fingerprint'] = sprint_fingerprint(sprint_snapshot(db, project))
            except HTTPException:
                cache['sprint_fingerprint'] = None
        return sprint_fingerprint(snapshot) == row.source_fingerprint == cache['sprint_fingerprint']
    if not row.conflict_id or not row.analysis_run_id or not row.requirement_id:
        return False
    conflict = db.get(Conflict, row.conflict_id)
    run = db.get(AnalysisRun, row.analysis_run_id)
    requirement = db.get(Requirement, row.requirement_id)
    if (not conflict or not run or not requirement or row.project_id != project.id
            or row.workspace_id != project.workspace_id or requirement.project_id != project.id
            or requirement.workspace_id != project.workspace_id or conflict.requirement_id != requirement.id
            or conflict.analysis_run_id != run.id or run.requirement_id != requirement.id
            or conflict.recommendation.strip() != row.suggestion or not isinstance(run.result, dict)
            or not isinstance(run.result.get('analysis_input_fingerprint'), str)
            or recommendation_source_fingerprint(run.result['analysis_input_fingerprint'], conflict) != row.source_fingerprint):
        return False
    if run.id not in cache:
        cache[run.id] = analysis_input_is_current(db, run)
    return cache[run.id]


def overview(db: Session, project: Project, can_review: bool = False) -> dict:
    items = db.scalars(select(AIRecommendation).where(
        AIRecommendation.project_id == project.id, AIRecommendation.workspace_id == project.workspace_id,
    ).order_by(AIRecommendation.created_at.desc(), AIRecommendation.id.desc()).limit(LIMIT + 1)).all()
    if len(items) > LIMIT:
        raise HTTPException(409, 'This project exceeds the supported recommendation inventory limit.')
    reviews = db.scalars(select(AIRecommendationReview).where(
        AIRecommendationReview.project_id == project.id, AIRecommendationReview.workspace_id == project.workspace_id,
        AIRecommendationReview.recommendation_id.in_([row.id for row in items]),
    ).order_by(AIRecommendationReview.version)).all() if items else []
    by_item = {}
    for review in reviews:
        by_item.setdefault(review.recommendation_id, []).append({
            'version': review.version, 'decision': review.decision, 'rationale': review.rationale,
            'reviewer': review.reviewer_name, 'created_at': utc(review.created_at).isoformat(),
        })
    cache = {}
    results = []
    for row in items:
        current = source_is_current(db, project, row, cache)
        requirement = db.get(Requirement, row.requirement_id) if current and row.requirement_id else None
        run = db.get(AnalysisRun, row.analysis_run_id) if current and row.analysis_run_id else None
        conflict = db.get(Conflict, row.conflict_id) if current and row.conflict_id else None
        related = db.get(Requirement, conflict.related_requirement_id) if conflict and conflict.related_requirement_id else None
        if related and (related.project_id != project.id or related.workspace_id != project.workspace_id):
            related = None
        results.append({
            'id': row.id, 'project_id': row.project_id, 'workspace_id': row.workspace_id,
            'source_type': 'sprint' if row.sprint_source else 'requirement',
            'sprint_source': row.sprint_source if current and row.sprint_source else None,
            'suggestion': row.suggestion, 'status': row.status, 'version': row.version,
            'source_current': current, 'requirement_title': requirement.title if requirement else None,
            'requirement_description': requirement.description if requirement else None,
            'conflict_summary': conflict.summary if conflict else None,
            'related_requirement': {'title': related.title, 'description': related.description} if related else None,
            'session_id': run.session_id if run else None, 'reviews': by_item.get(row.id, []),
            'created_at': utc(row.created_at).isoformat(),
        })
    active = [row for row in results if row['status'] in ('proposed', 'accepted')]
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'can_review': can_review,
            'recommendations': results, 'summary': {'current_active': sum(row['source_current'] for row in active),
            'stale_active': sum(not row['source_current'] for row in active), 'total': len(results)}, 'explanation': EXPLANATION}


@router.get('/projects/{project_id}/ai-recommendations')
def get_recommendations(project_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project, membership = _project_member(db, principal, project_id)
    return overview(db, project, can_review=can_review_recommendations(membership))


@router.post('/projects/{project_id}/ai-recommendations/{recommendation_id}/reviews')
def review_recommendation(project_id: str, recommendation_id: str, payload: RecommendationDecision,
                          principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    if not can_review_recommendations(membership):
        raise HTTPException(403, 'An authorized workspace reviewer is required.')
    locked_project(db, project)
    digest = fingerprint(user, payload, target=recommendation_id)
    previous = db.scalar(select(AIRecommendationReview).where(
        AIRecommendationReview.project_id == project.id, AIRecommendationReview.request_id == str(payload.request_id)))
    if previous:
        if previous.request_fingerprint != digest:
            raise HTTPException(409, 'This request ID belongs to a different review.')
        return {'project_id': project.id, 'workspace_id': project.workspace_id, 'recommendation_id': previous.recommendation_id, 'replayed': True}
    row = db.scalar(select(AIRecommendation).where(AIRecommendation.id == recommendation_id,
        AIRecommendation.project_id == project.id, AIRecommendation.workspace_id == project.workspace_id).with_for_update())
    if not row:
        raise HTTPException(404, 'Recommendation not found.')
    if row.version != payload.expected_version:
        raise HTTPException(409, 'The recommendation changed. Refresh before reviewing.')
    allowed = {'proposed': {'accepted', 'rejected'}, 'accepted': {'implemented', 'rejected'}}
    if payload.decision not in allowed.get(row.status, set()):
        raise HTTPException(409, 'This decision is not available for the current review state.')
    if payload.decision != 'rejected' and not source_is_current(db, project, row, {}):
        raise HTTPException(409, 'The source context changed or is unavailable. Reanalyze before accepting or recording implementation.')
    row.version += 1
    row.status = payload.decision
    row.updated_at = now_utc()
    review = AIRecommendationReview(workspace_id=project.workspace_id, project_id=project.id, recommendation_id=row.id,
        request_id=str(payload.request_id), request_fingerprint=digest, version=row.version, decision=payload.decision,
        rationale=payload.rationale, reviewer_id=user.id, reviewer_name=user.display_name)
    db.add(review)
    record_audit(db, user, 'ai_recommendation.reviewed', 'ai_recommendation', row.id,
                 {'decision': payload.decision, 'version': row.version})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'The recommendation or request changed. Refresh before retrying.') from None
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'recommendation_id': row.id, 'replayed': False}


def recommendation_card(db: Session, title: str, *, project_id: str | None = None, workspace_id: str | None = None):
    from app.project_card_metrics import _na
    source = 'persisted_project_recommendations'
    formula = 'Count proposed or accepted suggestions whose saved requirement or sprint evidence still matches the current project context.'
    def unavailable(reason, project, workspace):
        result = _na(title, reason, 'ai_recommendations', formula, source, 'current active suggestions')
        result['provenance'].update(project_id=project, workspace_id=workspace)
        return result
    if not db or not project_id:
        return unavailable('Select a project to review its suggestions. ' + EXPLANATION, project_id, workspace_id)
    project = db.get(Project, project_id)
    if not project:
        return unavailable('The selected project is unavailable.', project_id, workspace_id)
    try:
        data = overview(db, project)
    except HTTPException as exc:
        return unavailable(str(exc.detail), project.id, project.workspace_id)
    if not data['summary']['total']:
        return unavailable('No recommendations are recorded yet. ' + EXPLANATION, project.id, project.workspace_id)
    summary = data['summary']
    return {'id':'ai_recommendations', 'title':title,
        'metric':{'value':str(summary['current_active']), 'label':'current active suggestions'},
        'description':EXPLANATION, 'status_line':f"{summary['stale_active']} active suggestions need updated source analysis",
        'details':[{'label':'Recorded suggestions','value':str(summary['total'])},
                   {'label':'Active suggestions with changed or unavailable source','value':str(summary['stale_active'])}],
        'source':'project_live_data', 'provenance':{'source':source, 'formula':formula, 'project_id':project.id,
        'workspace_id':project.workspace_id, 'record_count':summary['total'], 'calculated_at':now_utc().isoformat()}}
