"""Approved, project-scoped scoring of current selected GitHub CI evidence."""
import hashlib
import json
import re
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import ensure_user, record_audit, require_workspace_access
from app.auth import current_principal
from app.authorization_policy import RELEASE_GOVERNANCE_MANAGERS
from app.database import get_db
from app.handoff_api import private_response
from app.models import Project, QualityScoreEvaluation, QualityScorePolicyRecord, now_utc
from app.quality_score_evidence import LIMIT, quality_score_evidence
from app.quality_score_policy import QualityScorePolicy, calculate_quality_score
from app.release_governance_api import _clean_text, _project_member
from app.schemas import Principal

router=APIRouter(prefix='/api',dependencies=[Depends(private_response)])


class SaveQualityPolicy(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version:int=Field(strict=True,ge=0,le=2147483646)
    name:str=Field(min_length=1,max_length=100)
    rationale:str=Field(min_length=10,max_length=2000)
    definition:QualityScorePolicy


class RecordQualityEvaluation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:UUID
    policy_version:int=Field(strict=True,ge=1,le=2147483647)
    source_fingerprint:str=Field(pattern=r'^[a-f0-9]{64}$')


def can_manage(membership):
    return str(membership.role or '').strip().casefold() in RELEASE_GOVERNANCE_MANAGERS


def latest_policy(db,project,validate=True):
    row=db.scalar(select(QualityScorePolicyRecord).where(QualityScorePolicyRecord.project_id==project.id,
        QualityScorePolicyRecord.workspace_id==project.workspace_id).order_by(QualityScorePolicyRecord.version.desc()).limit(1))
    if row and validate:
        try:
            if row.version<1:raise ValueError('Invalid version.')
            QualityScorePolicy.model_validate(row.definition)
        except (TypeError,ValueError):raise HTTPException(409,'The saved quality policy is invalid; approve a valid replacement.') from None
    return row


def policy_view(row):
    return None if row is None else {'id':row.id,'project_id':row.project_id,'workspace_id':row.workspace_id,
        'version':row.version,'name':row.name,'rationale':row.rationale,'definition':row.definition,
        'approved_by':row.approved_by_name,'created_at':row.created_at.isoformat()}


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def evaluation_view(row,policy,current,fingerprint,preview):
    try:
        if not policy or row.project_id!=policy.project_id or row.workspace_id!=policy.workspace_id:
            raise ValueError('Invalid evaluation scope.')
        if not re.fullmatch(r'[a-f0-9]{64}',row.source_fingerprint):raise ValueError('Invalid evidence fingerprint.')
        definition=QualityScorePolicy.model_validate(policy.definition)
        snapshot=row.snapshot
        if not isinstance(snapshot,dict) or not isinstance(snapshot.get('inputs'),list):raise ValueError('Invalid evaluation snapshot.')
        evidence={}
        for item in snapshot['inputs']:
            if not isinstance(item,dict) or item.get('source') in evidence:raise ValueError('Invalid input.')
            evidence[item['source']]={'value':item['value'],'complete':True,'observed_at':datetime.fromisoformat(item['observed_at'])}
        expected=calculate_quality_score(definition,evidence,aware(row.created_at))
        if expected!=snapshot or expected['score'] is None:raise ValueError('Invalid saved score.')
    except (KeyError,TypeError,ValueError):raise HTTPException(409,'Saved quality evidence is invalid; no score is shown.') from None
    return {'id':row.id,'project_id':row.project_id,'workspace_id':row.workspace_id,'policy':policy_view(policy),
        'source_fingerprint':row.source_fingerprint,'snapshot':snapshot,'recorded_by':row.recorded_by_name,
        'created_at':aware(row.created_at).isoformat(),
        'stale':not current or current.id!=policy.id or fingerprint!=row.source_fingerprint or preview.get('score') is None}


def overview(db,project,membership=None):
    policy=latest_policy(db,project)
    evidence,fingerprint,reason=quality_score_evidence(db,project)
    preview=calculate_quality_score(QualityScorePolicy.model_validate(policy.definition),evidence,now_utc()) if policy else {'score':None,'band':None,'inputs':[],'missing':[]}
    if not policy:reason='No quality-scoring policy has been approved for this project.'
    elif not reason and preview['missing']:reason='One or more required reports are missing, incomplete or outside the configured freshness window.'
    latest=db.scalar(select(QualityScoreEvaluation).where(QualityScoreEvaluation.project_id==project.id,
        QualityScoreEvaluation.workspace_id==project.workspace_id).order_by(QualityScoreEvaluation.created_at.desc(),QualityScoreEvaluation.id.desc()).limit(1))
    recorded=evaluation_view(latest,db.get(QualityScorePolicyRecord,latest.policy_id),policy,fingerprint,preview) if latest else None
    return {'project_id':project.id,'workspace_id':project.workspace_id,'can_manage':bool(membership and can_manage(membership)),
        'limit':LIMIT,'policy':policy_view(policy),'source_fingerprint':fingerprint or None,'preview':preview,'reason':reason,'latest':recorded}


@router.get('/projects/{project_id}/quality-score')
def get_quality_score(project_id:str,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    _,project,membership=_project_member(db,principal,project_id)
    return overview(db,project,membership)


@router.get('/workspaces/{workspace_id}/quality-score')
def get_workspace_quality_score(workspace_id:str,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal)
    if not user.is_active:raise HTTPException(403,'An active account is required.')
    require_workspace_access(db,user,workspace_id)
    return {'project_id':None,'workspace_id':workspace_id,'can_manage':False,'limit':LIMIT,
        'reason':'Select a project. Different project policies and evidence scopes cannot be averaged.'}


@router.post('/projects/{project_id}/quality-score/policies')
def save_quality_policy(project_id:str,payload:SaveQualityPolicy,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=_project_member(db,principal,project_id)
    if not can_manage(membership):raise HTTPException(403,'A workspace governance manager must approve the quality policy.')
    db.scalar(select(Project).where(Project.id==project.id).with_for_update())
    current=latest_policy(db,project,validate=False)
    if (current.version if current else 0)!=payload.expected_version:raise HTTPException(409,'The quality policy changed. Refresh before saving.')
    row=QualityScorePolicyRecord(workspace_id=project.workspace_id,project_id=project.id,version=payload.expected_version+1,
        name=_clean_text(payload.name,'Policy name',100,required=True),rationale=_clean_text(payload.rationale,'Approval rationale',2000,required=True),
        definition=payload.definition.model_dump(),approved_by=user.id,approved_by_name=user.display_name)
    db.add(row)
    try:
        db.flush();record_audit(db,user,'quality_score.policy_approved','project',project.id,{'policy_id':row.id,'version':row.version});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'The quality policy changed. Refresh before saving.') from None
    return {'project_id':project.id,'workspace_id':project.workspace_id,'policy':policy_view(row)}


@router.post('/projects/{project_id}/quality-score/evaluations')
def record_quality_evaluation(project_id:str,payload:RecordQualityEvaluation,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=_project_member(db,principal,project_id)
    if not can_manage(membership):raise HTTPException(403,'A workspace governance manager must record the evaluation.')
    db.scalar(select(Project).where(Project.id==project.id).with_for_update())
    current=latest_policy(db,project)
    evidence,fingerprint,reason=quality_score_evidence(db,project)
    preview=calculate_quality_score(QualityScorePolicy.model_validate(current.definition),evidence,now_utc()) if current else {'score':None}
    digest=hashlib.sha256(json.dumps({'actor':user.id,'policy_version':payload.policy_version,'source_fingerprint':payload.source_fingerprint},sort_keys=True).encode()).hexdigest()
    key=str(payload.request_id)
    existing=db.scalar(select(QualityScoreEvaluation).where(QualityScoreEvaluation.project_id==project.id,QualityScoreEvaluation.request_id==key))
    if existing:
        if existing.request_fingerprint!=digest:raise HTTPException(409,'This request ID belongs to a different evaluation.')
        return {'project_id':project.id,'workspace_id':project.workspace_id,'evaluation':evaluation_view(existing,db.get(QualityScorePolicyRecord,existing.policy_id),current,fingerprint,preview),'replayed':True}
    if not current or current.version!=payload.policy_version or fingerprint!=payload.source_fingerprint:
        raise HTTPException(409,'The policy or source evidence changed. Refresh before evaluating.')
    if reason or preview['score'] is None:raise HTTPException(409,reason or 'Required reports are incomplete or outside the freshness window.')
    row=QualityScoreEvaluation(workspace_id=project.workspace_id,project_id=project.id,policy_id=current.id,request_id=key,
        request_fingerprint=digest,source_fingerprint=fingerprint,snapshot=preview,recorded_by=user.id,recorded_by_name=user.display_name)
    db.add(row)
    try:
        db.flush();record_audit(db,user,'quality_score.evaluated','project',project.id,{'policy_id':current.id,'evaluation_id':row.id});db.commit()
    except IntegrityError:
        db.rollback()
        existing=db.scalar(select(QualityScoreEvaluation).where(QualityScoreEvaluation.project_id==project.id,QualityScoreEvaluation.request_id==key))
        if existing and existing.request_fingerprint==digest:
            return {'project_id':project.id,'workspace_id':project.workspace_id,'evaluation':evaluation_view(existing,db.get(QualityScorePolicyRecord,existing.policy_id),current,fingerprint,preview),'replayed':True}
        raise HTTPException(409,'The evaluation conflicted with another request. Refresh to verify its outcome.') from None
    return {'project_id':project.id,'workspace_id':project.workspace_id,'evaluation':evaluation_view(row,current,current,fingerprint,preview),'replayed':False}


@router.get('/projects/{project_id}/quality-score/history')
def quality_history(project_id:str,before:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    _,project,_=_project_member(db,principal,project_id)
    data=overview(db,project);current=latest_policy(db,project);fingerprint=data['source_fingerprint'] or ''
    query=select(QualityScoreEvaluation).where(QualityScoreEvaluation.project_id==project.id,QualityScoreEvaluation.workspace_id==project.workspace_id)
    if before:
        anchor=db.scalar(query.where(QualityScoreEvaluation.id==before))
        if not anchor:raise HTTPException(400,'History cursor does not belong to this project.')
        query=query.where(or_(QualityScoreEvaluation.created_at<anchor.created_at,and_(QualityScoreEvaluation.created_at==anchor.created_at,QualityScoreEvaluation.id<anchor.id)))
    rows=db.scalars(query.order_by(QualityScoreEvaluation.created_at.desc(),QualityScoreEvaluation.id.desc()).limit(51)).all()
    policies={row.id:row for row in db.scalars(select(QualityScorePolicyRecord).where(QualityScorePolicyRecord.id.in_({item.policy_id for item in rows}))).all()}
    return {'project_id':project.id,'workspace_id':project.workspace_id,
        'evaluations':[evaluation_view(row,policies.get(row.policy_id),current,fingerprint,data['preview']) for row in rows[:50]],
        'next_cursor':rows[49].id if len(rows)>50 else None}


def quality_score_card(db,title,*,project_id=None,workspace_id=None):
    from app.project_card_metrics import _na
    source='approved_quality_policy_and_selected_github_ci_reports'
    def unavailable(reason,project=None,workspace=None):
        result=_na(title,reason,'quality_score',source=source,label='configured quality score')
        result['provenance'].update(project_id=project,workspace_id=workspace)
        return result
    if not project_id:return unavailable('Select a project; different policies and evidence scopes cannot be averaged.',None,workspace_id)
    project=db.get(Project,project_id) if db else None
    if not project:return unavailable('The selected project is unavailable.',project_id,workspace_id)
    try:data=overview(db,project)
    except HTTPException as error:return unavailable(str(error.detail),project.id,project.workspace_id)
    latest=data['latest']
    if not latest or latest['stale']:
        return unavailable(data['reason'] or ('The saved evaluation is stale; record current evidence.' if latest else 'No evaluation has been recorded.'),project.id,project.workspace_id)
    snapshot=latest['snapshot']
    return {'id':'quality_score','title':title,'metric':{'value':f"{snapshot['score']:g}/100",'label':'configured CI evidence score'},
        'description':LIMIT,'status_line':f"{snapshot['band'].title()} under approved policy version {data['policy']['version']}",
        'details':[{'label':{'quality_trend':'JUnit test pass rate','test_coverage':'Measured line coverage'}[item['source']],
                    'value':f"{item['value']:.2f}% / weight {item['weight']}% / observed {item['observed_at']}"} for item in snapshot['inputs']],
        'source':'project_live_data','provenance':{'source':source,'formula':'Explicit weighted baseline-to-target normalization of current JUnit pass rate and measured line coverage.',
            'project_id':project.id,'workspace_id':project.workspace_id,'record_count':len(snapshot['inputs']),'calculated_at':latest['created_at']}}
