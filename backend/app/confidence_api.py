"""Versioned evidence-coverage rubrics. These are not calibrated confidence predictions."""
import hashlib
import json
import math
import re
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, or_, and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api import ensure_user, record_audit, require_workspace_access
from app.auth import current_principal
from app.authorization_policy import RELEASE_GOVERNANCE_MANAGERS
from app.database import get_db
from app.handoff_api import private_response
from app.models import ConfidenceRubric, ConfidenceEvaluation, Requirement, AcceptanceCriterion, TraceabilityLink, GeneratedBDDScenario, AnalysisRun, Project, now_utc
from app.release_governance_api import _project_member, _clean_text
from app.schemas import Principal
from app.traceability_review import valid_link_condition

router=APIRouter(prefix='/api',dependencies=[Depends(private_response)])
DIMENSIONS={
    'traceability':'Requirements with structurally valid criterion links',
    'criteria':'Requirements with non-empty acceptance criteria',
    'bdd':'Non-empty criteria with current generated BDD scenarios',
    'security':'Approved security-review coverage (not integrated)',
    'compliance':'Compliance-classification coverage (not integrated)',
}
LIMIT='Evidence-coverage rubric only; not a calibrated confidence probability, quality verdict, test execution result, security sign-off or release authorization.'
Weight=Annotated[int,Field(ge=0,le=100,strict=True)]


class Weights(BaseModel):
    model_config=ConfigDict(extra='forbid')
    traceability: Weight
    criteria: Weight
    bdd: Weight
    security: Weight
    compliance: Weight

    @model_validator(mode='after')
    def total(self):
        if sum(self.model_dump().values())!=100:raise ValueError('Dimension weights must sum to 100.')
        return self


class SaveRubric(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version: int=Field(ge=0,le=2147483646,strict=True)
    name: str=Field(min_length=1,max_length=100)
    rationale: str=Field(min_length=10,max_length=2000)
    weights: Weights


class Evaluate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id: UUID
    rubric_version: int=Field(ge=1,le=2147483647,strict=True)
    source_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')


def manager(membership):
    return membership.role.strip().casefold() in RELEASE_GOVERNANCE_MANAGERS


def latest_rubric(db,project_id):
    return db.scalar(select(ConfidenceRubric).where(ConfidenceRubric.project_id==project_id).order_by(ConfidenceRubric.version.desc()).limit(1))


def rubric_view(row):
    if row:
        try:
            if row.version<=0 or row.definition['engine']!='evidence_coverage_v1' or row.definition['missing_policy']!='require_all_weighted_inputs':raise ValueError('Unsupported rubric.')
            Weights.model_validate(row.definition['weights'])
        except (KeyError,TypeError,ValueError):raise HTTPException(409,'Saved confidence rubric is invalid. Approve a valid replacement before evaluating it.')
    return dict(id=row.id,project_id=row.project_id,workspace_id=row.workspace_id,version=row.version,name=row.name,definition=row.definition,rationale=row.rationale,
        approved_by_name=row.approved_by_name,created_at=row.created_at.isoformat()) if row else None


def source_inputs(db,project):
    requirements=db.scalars(select(Requirement).where(Requirement.project_id==project.id,Requirement.workspace_id==project.workspace_id).order_by(Requirement.id)).all()
    ids=[row.id for row in requirements]
    criteria=db.scalars(select(AcceptanceCriterion).where(AcceptanceCriterion.requirement_id.in_(ids)).order_by(AcceptanceCriterion.id)).all()
    links=db.scalars(select(TraceabilityLink).where(TraceabilityLink.requirement_id.in_(ids),valid_link_condition()).order_by(TraceabilityLink.id)).all()
    nonempty=[row for row in criteria if row.text and row.text.strip()]
    evidence=[dict(id=row.id,title=row.title,description=row.description,updated_at=row.updated_at) for row in requirements]
    evidence += [dict(id=row.id,requirement_id=row.requirement_id,text=row.text,status=row.status) for row in criteria]
    evidence += [dict(id=row.id,requirement_id=row.requirement_id,criterion_id=row.acceptance_criterion_id) for row in links]
    def measured(key,numerator,denominator,reason=None):
        return dict(key=key,label=DIMENSIONS[key],numerator=numerator if denominator else None,denominator=denominator,
            percent=round(numerator*100/denominator,4) if denominator and reason is None else None,
            reason=reason if reason else None if denominator else 'No records exist for this input denominator.')
    inputs=[measured('traceability',len({row.requirement_id for row in links}),len(requirements)),
        measured('criteria',len({row.requirement_id for row in nonempty}),len(requirements))]
    # Reuse the BDD card's run-count, version, source-link and fingerprint validator.
    from app.project_card_metrics import _generated_ri_artifact_metric_value
    bdd=_generated_ri_artifact_metric_value(db,'BDD Scenarios','bdd_scenarios','Current versioned RI scenarios',
        'persisted_ri_generated_bdd_scenarios','current generated BDD scenarios',project_id=project.id,include_scenarios=True)
    scenarios=bdd.get('scenarios')
    covered={row['acceptance_criterion_id'] for row in scenarios or [] if not row['stale'] and row['status']!='archived'}
    reason=None if scenarios is not None else bdd.get('description','BDD generation inventory is unavailable.')
    inputs.append(measured('bdd',len(covered & {row.id for row in nonempty}),len(nonempty),reason))
    evidence.append(dict(bdd_inventory=scenarios,bdd_reason=reason))
    # Persisted generation metadata matters even when an invalid inventory has no rows to expose.
    for row in db.scalars(select(GeneratedBDDScenario).where(GeneratedBDDScenario.project_id==project.id).order_by(GeneratedBDDScenario.id)):
        evidence.append(dict(bdd_id=row.id,source=row.source_fingerprint,status=row.status,version=row.generation_version,
            run=row.analysis_run_id,requirement=row.requirement_id,criterion=row.acceptance_criterion_id,
            title=row.title,given=row.given_clause,when=row.when_clause,then=row.then_clause))
    for row in db.scalars(select(AnalysisRun).where(AnalysisRun.requirement_id.in_(ids)).order_by(AnalysisRun.id)):
        evidence.append(dict(run=row.id,requirement_id=row.requirement_id,status=row.status,completed_at=row.completed_at,output=row.result))
    inputs += [measured(key,0,0,'No persisted approved '+('security-review' if key=='security' else 'compliance-classification')+' inventory is integrated. Provider workflow states are not this evidence.') for key in ['security','compliance']]
    fingerprint=hashlib.sha256(json.dumps(evidence,sort_keys=True,default=str).encode()).hexdigest()
    return inputs,fingerprint


def calculate(rubric,inputs):
    if not rubric:return dict(score=None,reason='No project rubric has been approved.',inputs=inputs)
    rubric_view(rubric)
    weights=rubric.definition['weights']
    missing=[row['label'] for row in inputs if weights[row['key']]>0 and row['percent'] is None]
    weighted=sum(int(round(row['percent']*10000))*weights[row['key']] for row in inputs if weights[row['key']]>0 and row['percent'] is not None)
    score=None if missing else ((weighted+5000)//10000)/100
    return dict(score=score,reason='Required input unavailable: '+ '; '.join(missing) if missing else None,inputs=inputs)


def evaluation_view(row,rubric,current,fingerprint):
    try:
        if rubric is None or row.project_id!=rubric.project_id or row.workspace_id!=rubric.workspace_id or not re.fullmatch(r'[a-f0-9]{64}',row.source_fingerprint):raise ValueError('Invalid scope or fingerprint.')
        snapshot=row.snapshot;inputs=snapshot['inputs']
        if len(inputs)!=len(DIMENSIONS) or {item['key'] for item in inputs}!=set(DIMENSIONS):raise ValueError('Invalid dimensions.')
        for item in inputs:
            if item['label']!=DIMENSIONS[item['key']] or type(item['denominator']) is not int or item['denominator']<0:raise ValueError('Invalid denominator.')
            if item['reason'] is not None and not isinstance(item['reason'],str):raise ValueError('Invalid reason.')
            if item['numerator'] is not None and (type(item['numerator']) is not int or not 0<=item['numerator']<=item['denominator']):raise ValueError('Invalid numerator.')
            if item['percent'] is not None:
                if item['numerator'] is None or item['denominator']<=0 or type(item['percent']) not in (int,float) or not math.isfinite(item['percent']):raise ValueError('Invalid percentage.')
                if abs(item['percent']-item['numerator']*100/item['denominator'])>.0001:raise ValueError('Percentage does not match the denominator.')
        expected=calculate(rubric,inputs)
        if snapshot!=expected:raise ValueError('Saved score does not match its input counts and approved weights.')
    except (KeyError,TypeError,ValueError,ZeroDivisionError):raise HTTPException(409,'Saved confidence evaluation is invalid; no score can be shown from this record.')
    return dict(id=row.id,project_id=row.project_id,workspace_id=row.workspace_id,rubric=rubric_view(rubric),source_fingerprint=row.source_fingerprint,
        snapshot=row.snapshot,stale=row.source_fingerprint!=fingerprint or current is None or row.rubric_id!=current.id,
        recorded_by_name=row.recorded_by_name,created_at=row.created_at.isoformat())


def overview(db,project,can_manage=False):
    rubric=latest_rubric(db,project.id);inputs,fingerprint=source_inputs(db,project)
    latest=db.scalar(select(ConfidenceEvaluation).where(ConfidenceEvaluation.project_id==project.id).order_by(ConfidenceEvaluation.created_at.desc(),ConfidenceEvaluation.id.desc()).limit(1))
    return dict(project_id=project.id,workspace_id=project.workspace_id,can_manage=can_manage,read_only=not can_manage,
        limitation=LIMIT,calculated_at=now_utc().isoformat(),rubric=rubric_view(rubric),source_fingerprint=fingerprint,
        preview=calculate(rubric,inputs),latest=evaluation_view(latest,db.get(ConfidenceRubric,latest.rubric_id),rubric,fingerprint) if latest else None)


@router.get('/projects/{project_id}/confidence')
def get_confidence(project_id:str,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    _,project,membership=_project_member(db,principal,project_id)
    return overview(db,project,manager(membership))


@router.get('/workspaces/{workspace_id}/confidence')
def get_workspace_confidence(workspace_id:str,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal)
    if not user.is_active:raise HTTPException(403,'An active account is required.')
    require_workspace_access(db,user,workspace_id)
    return dict(project_id=None,workspace_id=workspace_id,read_only=True,can_manage=False,limitation=LIMIT,
        reason='Select a project. Different project rubrics and denominators cannot be averaged into a workspace confidence score.')


@router.post('/projects/{project_id}/confidence/rubrics')
def save_rubric(project_id:str,payload:SaveRubric,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=_project_member(db,principal,project_id)
    if not manager(membership):raise HTTPException(403,'A workspace governance manager must approve the rubric.')
    db.scalar(select(Project).where(Project.id==project.id).with_for_update())
    current=latest_rubric(db,project.id)
    if (current.version if current else 0)!=payload.expected_version:raise HTTPException(409,'The rubric changed. Refresh before approving a new version.')
    row=ConfidenceRubric(workspace_id=project.workspace_id,project_id=project.id,version=payload.expected_version+1,
        name=_clean_text(payload.name,'Rubric name',100,required=True),rationale=_clean_text(payload.rationale,'Approval rationale',2000,required=True),
        definition=dict(engine='evidence_coverage_v1',missing_policy='require_all_weighted_inputs',weights=payload.weights.model_dump()),
        approved_by=user.id,approved_by_name=user.display_name)
    db.add(row)
    try:
        db.flush();record_audit(db,user,'confidence.rubric_approved','project',project.id,{'version':row.version,'rubric_id':row.id});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'The rubric changed. Refresh before approving a new version.')
    return dict(project_id=project.id,workspace_id=project.workspace_id,rubric=rubric_view(row))


@router.post('/projects/{project_id}/confidence/evaluations')
def evaluate(project_id:str,payload:Evaluate,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=_project_member(db,principal,project_id)
    if not manager(membership):raise HTTPException(403,'A workspace governance manager must record evaluations.')
    db.scalar(select(Project).where(Project.id==project.id).with_for_update())
    rubric=latest_rubric(db,project.id);inputs,fingerprint=source_inputs(db,project)
    existing=db.scalar(select(ConfidenceEvaluation).where(ConfidenceEvaluation.project_id==project.id,ConfidenceEvaluation.request_id==str(payload.request_id)))
    if existing:
        saved=db.get(ConfidenceRubric,existing.rubric_id)
        if existing.source_fingerprint!=payload.source_fingerprint or saved.version!=payload.rubric_version:raise HTTPException(409,'This evaluation request ID was already used with different evidence.')
        return dict(project_id=project.id,workspace_id=project.workspace_id,evaluation=evaluation_view(existing,saved,rubric,fingerprint))
    if not rubric or rubric.version!=payload.rubric_version or fingerprint!=payload.source_fingerprint:raise HTTPException(409,'The rubric or source evidence changed. Refresh before recording an evaluation.')
    row=ConfidenceEvaluation(workspace_id=project.workspace_id,project_id=project.id,rubric_id=rubric.id,request_id=str(payload.request_id),
        source_fingerprint=fingerprint,snapshot=calculate(rubric,inputs),recorded_by=user.id,recorded_by_name=user.display_name)
    db.add(row)
    try:
        db.flush();record_audit(db,user,'confidence.evaluated','project',project.id,{'rubric_id':rubric.id,'version':rubric.version,'evaluation_id':row.id});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'This evaluation was recorded concurrently. Refresh to inspect its outcome.')
    return dict(project_id=project.id,workspace_id=project.workspace_id,evaluation=evaluation_view(row,rubric,rubric,fingerprint))


@router.get('/projects/{project_id}/confidence/history')
def history(project_id:str,before:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    _,project,_=_project_member(db,principal,project_id)
    current=latest_rubric(db,project.id);_,fingerprint=source_inputs(db,project)
    query=select(ConfidenceEvaluation).where(ConfidenceEvaluation.project_id==project.id)
    if before:
        anchor=db.scalar(query.where(ConfidenceEvaluation.id==before))
        if not anchor:raise HTTPException(400,'History cursor does not belong to this project.')
        query=query.where(or_(ConfidenceEvaluation.created_at<anchor.created_at,and_(ConfidenceEvaluation.created_at==anchor.created_at,ConfidenceEvaluation.id<anchor.id)))
    rows=db.scalars(query.order_by(ConfidenceEvaluation.created_at.desc(),ConfidenceEvaluation.id.desc()).limit(51)).all()
    rubrics={row.id:row for row in db.scalars(select(ConfidenceRubric).where(ConfidenceRubric.id.in_({row.rubric_id for row in rows}))).all()}
    return dict(project_id=project.id,workspace_id=project.workspace_id,evaluations=[evaluation_view(row,rubrics[row.rubric_id],current,fingerprint) for row in rows[:50]],next_cursor=rows[49].id if len(rows)>50 else None)


def confidence_card(db,title,*,project_id=None,workspace_id=None):
    from app.project_card_metrics import _na
    if not project_id:return _na(title,'Select a project; project rubrics cannot be averaged into a workspace confidence score.','confidence_score')
    project=db.get(Project,project_id) if db is not None else None
    if not project:return _na(title,'The selected project is unavailable.','confidence_score')
    try:data=overview(db,project)
    except HTTPException as error:return _na(title,str(error.detail),'confidence_score',source='persisted_versioned_evidence_coverage_rubric')
    latest=data['latest']
    if not latest or latest['stale'] or latest['snapshot']['score'] is None:
        reason='No evaluation has been recorded.' if not latest else 'The saved evaluation is stale; record current evidence.' if latest['stale'] else latest['snapshot']['reason']
        return _na(title,reason+' '+LIMIT,'confidence_score',source='persisted_versioned_evidence_coverage_rubric')
    return dict(id='confidence_score',title=title,metric={'value':f"{latest['snapshot']['score']:g}/100",'label':'saved evidence-coverage rubric score'},
        description=LIMIT,status_line=f"Rubric version {latest['rubric']['version']} / observed {latest['created_at']}",source='project_live_data',
        details=[{'label':row['label'],'value':f"{row['numerator']}/{row['denominator']}" if row['percent'] is not None else 'N/A'} for row in latest['snapshot']['inputs']],
        provenance=dict(source='persisted_versioned_evidence_coverage_rubric',project_id=project.id,workspace_id=project.workspace_id,
            formula='sum each measured percentage times its approved weight / 100; all positively weighted inputs required; no missing-value renormalization',
            rubric_id=latest['rubric']['id'],rubric_version=latest['rubric']['version'],evaluation_id=latest['id'],source_fingerprint=latest['source_fingerprint'],calculated_at=now_utc().isoformat()))
