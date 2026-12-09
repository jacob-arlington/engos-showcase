"""Dated, human-recorded mitigation outcomes tied to source-linked risk reviews."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import record_audit
from app.auth import current_principal
from app.database import get_db
from app.handoff_api import private_response
from app.models import Project, RiskAssessmentPolicyRecord, RiskAssessmentReview, RiskMitigationOutcome, now_utc
from app.release_governance_api import _project_member
from app.risk_assessment_api import (clean, fingerprint, is_manager, locked_project, owner_in_workspace,
                                     project_overview, project_risk, utc)
from app.risk_assessment_policy import RiskAssessmentPolicy, RiskReviewLevels, assess_risk
from app.schemas import Principal

router = APIRouter(prefix='/api', dependencies=[Depends(private_response)])
LIMIT = ('Recorded mitigation actions and observations linked to reviewed risks and selected work items; '
         'review score changes are ordinal and do not establish causation or overall risk reduction.')
HISTORY_PAGE_SIZE = 50


class OutcomeInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    risk_id: str = Field(min_length=1, max_length=36)
    before_review_id: str = Field(min_length=1, max_length=36)
    after_review_id: str = Field(min_length=1, max_length=36)
    action: str = Field(min_length=1, max_length=4000)
    action_completed_at: datetime
    outcome: str = Field(min_length=1, max_length=4000)
    outcome_observed_at: datetime

    @field_validator('action', 'outcome')
    @classmethod
    def visible_text(cls, value):
        return clean(value, 'Mitigation evidence')

    @field_validator('action_completed_at', 'outcome_observed_at')
    @classmethod
    def timezone_required(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError('Evidence dates must include a timezone.')
        return value.astimezone(timezone.utc)


def validated_reviews(db: Session, project: Project, risk_id: str, before_id: str, after_id: str):
    rows = db.scalars(select(RiskAssessmentReview).where(
        RiskAssessmentReview.project_id == project.id, RiskAssessmentReview.workspace_id == project.workspace_id,
        RiskAssessmentReview.risk_id == risk_id, RiskAssessmentReview.id.in_([before_id, after_id]))).all()
    by_id = {row.id: row for row in rows}
    before, after = by_id.get(before_id), by_id.get(after_id)
    if (not before or not after or before.id == after.id or before.version >= after.version
            or utc(before.created_at) >= utc(after.created_at) or before.policy_id != after.policy_id
            or not before.source_was_linked or not after.source_was_linked
            or not before.source_record_id or before.source_record_id != after.source_record_id
            or not before.owner_id or before.owner_id != after.owner_id):
        raise HTTPException(409, 'Choose ordered reviews for the same linked source, owner, and policy.')
    intermediate = db.scalar(select(RiskAssessmentReview.id).where(
        RiskAssessmentReview.project_id == project.id, RiskAssessmentReview.workspace_id == project.workspace_id,
        RiskAssessmentReview.risk_id == risk_id, RiskAssessmentReview.version > before.version,
        RiskAssessmentReview.version < after.version).limit(1))
    if intermediate:
        raise HTTPException(409, 'Use the immediately preceding review so intervening changes are not omitted.')
    policy = db.get(RiskAssessmentPolicyRecord, before.policy_id)
    try:
        if not policy or policy.project_id != project.id or policy.workspace_id != project.workspace_id:
            raise ValueError('Invalid policy scope')
        definition = RiskAssessmentPolicy.model_validate(policy.definition)
        for review in (before, after):
            calculated = assess_risk(definition, RiskReviewLevels(impact=review.impact, likelihood=review.likelihood))
            if review.score != calculated['score'] or review.band != calculated['band']:
                raise ValueError('Invalid review score')
    except (ValueError, TypeError):
        raise HTTPException(409, 'The selected review evidence is invalid.') from None
    return before, after


def project_outcomes(db: Session, project: Project, *, actor=None, membership=None, before=None, current_only=False):
    overview = project_overview(db, project, actor=actor, membership=membership)
    risks = {row['id']: row for row in overview['risks']}
    latest_review_ids = [row['review']['id'] for row in risks.values() if row['review']]
    base = select(RiskMitigationOutcome).where(
        RiskMitigationOutcome.project_id == project.id, RiskMitigationOutcome.workspace_id == project.workspace_id)
    review_outcome_ids = list(db.scalars(select(RiskMitigationOutcome.after_review_id).where(
        RiskMitigationOutcome.project_id == project.id, RiskMitigationOutcome.workspace_id == project.workspace_id,
        RiskMitigationOutcome.after_review_id.in_(latest_review_ids))).all())
    query = base
    if current_only:
        query = query.where(RiskMitigationOutcome.after_review_id.in_(latest_review_ids))
    elif before:
        anchor = db.scalar(base.where(RiskMitigationOutcome.id == before))
        if not anchor:
            raise HTTPException(400, 'The outcome cursor does not belong to this project.')
        query = query.where(or_(RiskMitigationOutcome.created_at < anchor.created_at,
            and_(RiskMitigationOutcome.created_at == anchor.created_at, RiskMitigationOutcome.id < anchor.id)))
    query = query.order_by(RiskMitigationOutcome.created_at.desc(), RiskMitigationOutcome.id.desc())
    rows = db.scalars(query if current_only else query.limit(HISTORY_PAGE_SIZE + 1)).all()
    next_cursor = rows[HISTORY_PAGE_SIZE - 1].id if not current_only and len(rows) > HISTORY_PAGE_SIZE else None
    if not current_only:
        rows = rows[:HISTORY_PAGE_SIZE]
    outcomes = []
    for row in rows:
        risk = risks.get(row.risk_id)
        try:
            before, after = validated_reviews(db, project, row.risk_id, row.before_review_id, row.after_review_id)
            valid_dates = utc(before.created_at) <= utc(row.action_completed_at) <= utc(row.outcome_observed_at) <= utc(after.created_at)
            current = bool(valid_dates and risk and risk['status'] == 'open' and risk['review_current']
                and risk['review'] and risk['review']['id'] == after.id and risk['source_record_id'] == row.source_record_id
                and row.source_record_id == before.source_record_id)
        except HTTPException:
            before = after = None
            current = False
        outcomes.append({'id': row.id, 'project_id': project.id, 'workspace_id': project.workspace_id,
            'risk_id': row.risk_id, 'risk_title': risk['title'] if risk else 'Unavailable risk',
            'before_review_id': row.before_review_id, 'after_review_id': row.after_review_id,
            'before_score': before.score if before else None, 'after_score': after.score if after else None,
            'action': row.action, 'action_completed_at': utc(row.action_completed_at).isoformat(),
            'outcome': row.outcome, 'outcome_observed_at': utc(row.outcome_observed_at).isoformat(),
            'recorded_by': row.recorded_by_name, 'created_at': utc(row.created_at).isoformat(), 'current': current})
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'outcomes': outcomes,
            'review_outcome_ids': review_outcome_ids, 'next_cursor': next_cursor, 'limit': LIMIT}


@router.get('/projects/{project_id}/risk-reduction')
def get_outcomes(project_id: str, before: str | None = None, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    return project_outcomes(db, project, actor=user, membership=membership, before=before)


@router.post('/projects/{project_id}/risk-reduction')
def record_outcome(project_id: str, payload: OutcomeInput, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project, membership = _project_member(db, principal, project_id)
    locked_project(db, project)
    item = project_risk(db, project, payload.risk_id)
    owner = owner_in_workspace(db, project, item.owner_id) if item.owner_id else None
    if not owner or not (is_manager(membership) or user.id == owner.id):
        raise HTTPException(403, 'Only the active risk owner or an authorized manager can record an outcome.')
    key, digest = str(payload.request_id), fingerprint(user, payload, target=item.id)
    previous = db.scalar(select(RiskMitigationOutcome).where(RiskMitigationOutcome.project_id == project.id,
                                                              RiskMitigationOutcome.request_id == key))
    if previous:
        if previous.request_fingerprint != digest:
            raise HTTPException(409, 'This request ID belongs to different mitigation evidence.')
        return {'project_id': project.id, 'workspace_id': project.workspace_id, 'outcome_id': previous.id, 'replayed': True}
    before, after = validated_reviews(db, project, item.id, payload.before_review_id, payload.after_review_id)
    current = next((risk for risk in project_overview(db, project)['risks'] if risk['id'] == item.id), None)
    if (not current or current['status'] != 'open' or not current['review_current'] or not current['review']
            or current['review']['id'] != after.id or item.source_record_id != before.source_record_id):
        raise HTTPException(409, 'The risk, linked source, or current review changed. Refresh before recording.')
    if not (utc(before.created_at) <= payload.action_completed_at <= payload.outcome_observed_at <= utc(after.created_at)):
        raise HTTPException(422, 'The action and observation must occur in order between the selected reviews.')
    row = RiskMitigationOutcome(project_id=project.id, workspace_id=project.workspace_id, risk_id=item.id,
        before_review_id=before.id, after_review_id=after.id, source_record_id=item.source_record_id,
        request_id=key, request_fingerprint=digest, action=payload.action, action_completed_at=payload.action_completed_at,
        outcome=payload.outcome, outcome_observed_at=payload.outcome_observed_at,
        recorded_by=user.id, recorded_by_name=user.display_name)
    db.add(row)
    try:
        db.flush()
        record_audit(db, user, 'risk.mitigation_outcome_recorded', 'project', project.id,
                     {'risk_id': item.id, 'outcome_id': row.id, 'before_review_id': before.id, 'after_review_id': after.id})
        db.commit()
    except IntegrityError:
        db.rollback()
        previous = db.scalar(select(RiskMitigationOutcome).where(RiskMitigationOutcome.project_id == project.id,
                                                                  RiskMitigationOutcome.request_id == key))
        if previous and previous.request_fingerprint == digest:
            return {'project_id': project.id, 'workspace_id': project.workspace_id, 'outcome_id': previous.id, 'replayed': True}
        raise HTTPException(409, 'This review already has an outcome or the request conflicted. Refresh before retrying.') from None
    return {'project_id': project.id, 'workspace_id': project.workspace_id, 'outcome_id': row.id, 'replayed': False}


def risk_reduction_card(db: Session, title: str, *, project_id: str | None = None, workspace_id: str | None = None):
    from app.project_card_metrics import _na
    source = 'source_linked_reviewed_risks_and_recorded_mitigation_outcomes'
    formula = 'Count current recorded outcomes with a lower policy-ranked review score than their linked baseline.'
    def unavailable(reason, project, workspace):
        result = _na(title, reason, 'risk_reduction', formula, source, 'recorded lower risk reviews')
        result['provenance'].update(project_id=project, workspace_id=workspace)
        return result
    if not db or not project_id:
        return unavailable('Select a project; outcomes under different project risk policies are not aggregated.', project_id, workspace_id)
    project = db.get(Project, project_id)
    if not project:
        return unavailable('The selected project is unavailable.', project_id, workspace_id)
    try:
        data = project_outcomes(db, project, current_only=True)
    except HTTPException as error:
        return unavailable(str(error.detail), project.id, project.workspace_id)
    current = [row for row in data['outcomes'] if row['current']]
    if not current:
        return unavailable('No current source-linked mitigation outcome and comparable reviews are recorded. ' + LIMIT,
                           project.id, project.workspace_id)
    decreased = sum(row['after_score'] < row['before_score'] for row in current)
    return {'id':'risk_reduction', 'title':title, 'metric':{'value':str(decreased), 'label':'recorded lower risk reviews'},
        'description':LIMIT, 'status_line':f'{len(current)} current recorded mitigation outcomes', 'source':'project_live_data',
        'details':[{'label':'Current recorded outcomes','value':str(len(current))},
                   {'label':'Unchanged or higher reviewed scores','value':str(len(current)-decreased)}],
        'provenance':{'source':source, 'formula':formula, 'project_id':project.id, 'workspace_id':project.workspace_id,
                      'record_count':len(current), 'calculated_at':now_utc().isoformat()}}
