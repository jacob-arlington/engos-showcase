"""Project-scoped waiver policy approval, independent decisions and retained history."""
from datetime import datetime,timedelta
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select,update,func,or_,and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api import ensure_user,record_audit,require_workspace_access
from app.auth import current_principal
from app.browser_auth import PRIVATE_HEADERS
from app.database import get_db
from app.gate_overrides import (GATE_OVERRIDE_MANAGERS,LIMIT,OverrideContext,WaiverDefinition,gate_fingerprint,
    fingerprint,latest_policy,query_scope,summary,snapshot,policy_fingerprint)
from app.handoff_api import private_response
from app.models import GateOverride,GateOverrideEvent,GateOverridePolicy,Project,WorkspaceMembership,now_utc
from app.policy_exceptions import members
from app.release_gate_evaluation import normalize_release_gate_policies,release_gate_policy_fingerprint
from app.release_governance_api import _project_member,_clean_text
from app.release_reviews import utc
from app.schemas import Principal

router=APIRouter(prefix='/api',dependencies=[Depends(private_response)])


class SavePolicy(WaiverDefinition):
    expected_version: int=Field(ge=0,le=2147483646,strict=True)
    gate_policy_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    name: str=Field(min_length=1,max_length=100)
    rationale: str=Field(min_length=10,max_length=2000)


class RequestOverride(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id: UUID
    policy_version: int=Field(ge=1,le=2147483647,strict=True)
    gate_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    source_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    reviewer_id: str=Field(min_length=1,max_length=36)
    release_reference: str=Field(min_length=1,max_length=180)
    target_environment: str=Field(min_length=1,max_length=120)
    expires_at: datetime
    rationale: str=Field(min_length=10,max_length=2000)
    compensating_controls: str=Field(min_length=10,max_length=2000)


class ChangeOverride(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version: int=Field(ge=1,le=2147483646,strict=True)
    action: Literal['approve','reject','revoke','cancel']
    note: str=Field(min_length=1,max_length=2000)


def fail(status,message):raise HTTPException(status,message,headers=PRIVATE_HEADERS)


def access(db,principal,project_id,*,lock=False):
    try:user,project,membership=_project_member(db,principal,project_id)
    except HTTPException as error:
        error.headers={**PRIVATE_HEADERS,**(error.headers or {})};raise
    if lock:
        project=db.scalar(select(Project).where(Project.id==project.id).with_for_update().execution_options(populate_existing=True))
        membership=db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.workspace_id==project.workspace_id,
            WorkspaceMembership.user_id==user.id).execution_options(populate_existing=True))
        db.refresh(user,attribute_names=['is_active'])
        if membership is None or not user.is_active:fail(403,'Current active workspace membership is required.')
    return user,project,membership


def clean(value,label,limit,minimum=1):
    result=_clean_text(value,label,limit,required=True)
    if len(result)<minimum:fail(422,f'{label} must contain at least {minimum} visible characters.')
    return result


def can_manage(membership):return membership.role.strip().casefold() in GATE_OVERRIDE_MANAGERS


def actions(row,context,user,authorized,at):
    if type(row.version) is not int or not 0<row.version<2147483647:return []
    allowed=[];effective=context.state(row,at)
    if row.status=='pending' and row.requested_by==user.id:allowed.append('cancel')
    if authorized and row.status in ('pending','approved'):allowed.append('revoke')
    if effective=='pending' and authorized and row.reviewer_id==user.id and row.requested_by!=user.id:allowed+=['approve','reject']
    return allowed


def view(row,context,user,authorized,at,*,read_only=False):
    effective=context.state(row,at)
    return dict(id=row.id,project_id=row.project_id,workspace_id=row.workspace_id,project_name=context.project.name,
        policy_id=row.policy_id,policy_version=context.db.get(GateOverridePolicy,row.policy_id).version,
        gate_fingerprint=row.gate_fingerprint,source_fingerprint=row.source_fingerprint,
        snapshot=None if effective=='record_unavailable' else snapshot(row.snapshot),
        requested_by=row.requested_by,reviewer_id=row.reviewer_id,
        requester_name=context.members.get(row.requested_by,{}).get('name','Unavailable member'),
        reviewer_name=context.members.get(row.reviewer_id,{}).get('name','Unavailable member'),
        release_reference=row.release_reference,target_environment=row.target_environment,rationale=row.rationale,
        compensating_controls=row.compensating_controls,expires_at=utc(row.expires_at).isoformat(),status=row.status,
        effective_status=effective,version=row.version,created_at=utc(row.created_at).isoformat(),updated_at=utc(row.updated_at).isoformat(),
        actions=[] if read_only else actions(row,context,user,authorized,at))


def policy_view(row,context):
    if row is None:return None
    try:
        definition=WaiverDefinition.model_validate(row.definition)
        gates=normalize_release_gate_policies(row.gates_snapshot)
        if release_gate_policy_fingerprint(gates)!=row.gate_policy_fingerprint:raise ValueError('Invalid archived gates.')
        rules=[r.model_dump() for r in definition.rules]
    except (ValueError,TypeError):rules=[];gates=[]
    latest=context.policy is not None and row.id==context.policy.id
    return dict(id=row.id,project_id=row.project_id,workspace_id=row.workspace_id,version=row.version,name=row.name,
        rules=rules,gates_snapshot=gates,gate_policy_fingerprint=row.gate_policy_fingerprint,
        rationale=row.rationale,approved_by_name=row.approved_by_name,created_at=utc(row.created_at).isoformat(),
        current=latest and not bool(context.reason),reason=context.reason if latest else 'Superseded policy version')


def inventory(db,wid,pid,user,authorized,after):
    at=now_utc();active=members(db,wid);query=query_scope(wid,pid);contexts={}
    def context(project_id):
        if project_id not in contexts:contexts[project_id]=OverrideContext(db,db.get(Project,project_id),active)
        return contexts[project_id]
    if after:
        cursor=db.scalar(query.where(GateOverride.id==after))
        if cursor is None:fail(422,'The waiver cursor is unavailable in this scope.')
        query=query.where(or_(GateOverride.created_at<cursor.created_at,and_(GateOverride.created_at==cursor.created_at,GateOverride.id<cursor.id)))
    rows=list(db.scalars(query.order_by(GateOverride.created_at.desc(),GateOverride.id.desc()).limit(51)))
    current=context(pid) if pid else None
    candidates=[]
    if current and not current.reason:
        for key,gate in current.measurements(user.id).items():
            rule=current.rules.get(key)
            if rule and gate['status'] in rule['statuses'] and snapshot(gate) is not None:
                candidates.append(dict(gate_fingerprint=key,snapshot=snapshot(gate),rule=rule,
                    reviewer_ids=[m['id'] for m in active.values() if m['id']!=user.id and m['role'].strip().casefold() in rule['reviewer_roles']]))
    counts=summary(db,wid,pid)
    return dict(project_id=pid,workspace_id=wid,source='persisted_gate_overrides',limit=LIMIT,read_only=not bool(pid),
        can_manage=bool(pid and authorized),can_request=bool(pid and authorized and candidates),
        policy=policy_view(current.policy,current) if current else None,
        policy_reason=current.reason if current else None,
        gate_policy_fingerprint=current.gate_policy_fingerprint if current else None,
        gate_options=[dict(gate_fingerprint=gate_fingerprint(g),policy=g) for g in current.gates] if current else [],
        reviewer_role_options=sorted(GATE_OVERRIDE_MANAGERS) if pid else [],
        members=sorted(active.values(),key=lambda m:(m['name'],m['id'])) if pid else [],candidates=candidates,
        summary=counts,total=sum(counts.values()),next_cursor=rows[49].id if len(rows)>50 else None,
        requests=[view(row,context(row.project_id),user,bool(pid and authorized),at,read_only=not bool(pid)) for row in rows[:50]],calculated_at=at.isoformat())


@router.get('/projects/{project_id}/gate-overrides')
def project_inventory(project_id:str,after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=access(db,principal,project_id)
    return inventory(db,project.workspace_id,project.id,user,can_manage(membership),after)


@router.get('/workspaces/{workspace_id}/gate-overrides')
def workspace_inventory(workspace_id:str,after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal);require_workspace_access(db,user,workspace_id)
    if not user.is_active:fail(403,'An active workspace account is required.')
    return inventory(db,workspace_id,None,user,False,after)


@router.post('/projects/{project_id}/gate-override-policies',status_code=201)
def save_policy(project_id:str,payload:SavePolicy,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=access(db,principal,project_id,lock=True)
    if not can_manage(membership):fail(403,'Your actual workspace role cannot approve a waiver policy.')
    previous=latest_policy(db,project.id)
    if payload.expected_version!=(previous.version if previous else 0):fail(409,'The waiver policy changed. Refresh before saving a new version.')
    try:gates=normalize_release_gate_policies((project.configuration or {}).get('release_gate_policies',[]))
    except (ValueError,AttributeError):fail(409,'Repair the underlying gate policies first.')
    base=release_gate_policy_fingerprint(gates)
    if base!=payload.gate_policy_fingerprint:fail(409,'The gate policies changed. Refresh before declaring waiver rules.')
    if not {r.gate_fingerprint for r in payload.rules}<={gate_fingerprint(g) for g in gates}:fail(422,'A waiver rule references an unavailable configured gate.')
    row=GateOverridePolicy(workspace_id=project.workspace_id,project_id=project.id,version=payload.expected_version+1,
        name=clean(payload.name,'Policy name',100),definition={'rules':[r.model_dump() for r in payload.rules]},gates_snapshot=gates,gate_policy_fingerprint=base,
        rationale=clean(payload.rationale,'Policy rationale',2000,10),approved_by=user.id,approved_by_name=user.display_name[:160])
    db.add(row);db.flush();record_audit(db,user,'gate_override.policy_approved','project',project.id,{'policy_id':row.id,'version':row.version,'rule_count':len(payload.rules),'policy_fingerprint':policy_fingerprint(row)})
    db.commit()
    return policy_view(row,OverrideContext(db,project))


@router.post('/projects/{project_id}/gate-overrides',status_code=201)
def request_override(project_id:str,payload:RequestOverride,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=access(db,principal,project_id,lock=True)
    if not can_manage(membership):fail(403,'Your actual workspace role cannot request gate waivers.')
    context=OverrideContext(db,project);policy=context.policy;rule=context.rules.get(payload.gate_fingerprint)
    if context.reason or policy is None or payload.policy_version!=policy.version or not rule:fail(409,context.reason or 'The waiver policy changed. Refresh before requesting a waiver.')
    gate=context.measurements(user.id).get(payload.gate_fingerprint)
    if not gate or snapshot(gate) is None or gate['source_fingerprint']!=payload.source_fingerprint or gate['status'] not in rule['statuses']:fail(409,'This raw gate evidence changed or is not eligible under the explicit policy.')
    reviewer=context.members.get(payload.reviewer_id)
    if payload.reviewer_id==user.id or not reviewer or reviewer['role'].strip().casefold() not in rule['reviewer_roles']:fail(422,'Choose an independent active reviewer with an explicitly allowed workspace role.')
    at=now_utc()
    if payload.expires_at.tzinfo is None or payload.expires_at.utcoffset() is None:fail(422,'Expiry must include a timezone.')
    if not at<utc(payload.expires_at)<=at+timedelta(hours=rule['max_hours']):fail(422,'Expiry must be within the explicit policy duration.')
    reference=clean(payload.release_reference,'Release reference',180);environment=clean(payload.target_environment,'Target environment',120)
    open_key=fingerprint([payload.gate_fingerprint,reference,environment])
    existing=db.scalar(query_scope(project.workspace_id,project.id).where(GateOverride.open_key==open_key))
    if existing:
        if context.state(existing,at) in ('pending','active'):fail(409,'This gate/release/environment already has an open waiver request.')
        existing.open_key=None;db.flush()
    open_count=db.scalar(select(func.count()).select_from(GateOverride).where(GateOverride.project_id==project.id,
        GateOverride.status.in_(['pending','approved']),GateOverride.expires_at>at))
    if open_count>=100:fail(409,'Revoke or cancel unused unexpired requests before adding more than 100 in this project.')
    row=GateOverride(workspace_id=project.workspace_id,project_id=project.id,policy_id=policy.id,request_id=str(payload.request_id),
        requested_by=user.id,reviewer_id=payload.reviewer_id,gate_fingerprint=payload.gate_fingerprint,
        rule_fingerprint=fingerprint([policy.id,rule]),source_fingerprint=payload.source_fingerprint,snapshot=snapshot(gate),
        release_reference=reference,target_environment=environment,rationale=clean(payload.rationale,'Rationale',2000,10),
        compensating_controls=clean(payload.compensating_controls,'Compensating controls',2000,10),expires_at=utc(payload.expires_at),
        status='pending',version=1,open_key=open_key,created_at=at,updated_at=at)
    try:
        db.add(row);db.flush();record_event(db,row,user,'requested',row.rationale);db.commit()
    except IntegrityError:
        db.rollback();fail(409,'This waiver request was already submitted. Refresh its saved outcome.')
    return view(row,context,user,True,now_utc())


def record_event(db,row,user,action,note):
    db.add(GateOverrideEvent(override_id=row.id,version=row.version,actor_id=user.id,actor_name=user.display_name[:160],action=action,note=note))
    record_audit(db,user,'gate_override.'+action,'gate_override',row.id,{'project_id':row.project_id,'version':row.version,'policy_id':row.policy_id})


@router.post('/projects/{project_id}/gate-overrides/{override_id}/transitions')
def transition(project_id:str,override_id:str,payload:ChangeOverride,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=access(db,principal,project_id,lock=True)
    row=db.scalar(query_scope(project.workspace_id,project.id).where(GateOverride.id==override_id).with_for_update(of=GateOverride))
    if row is None:fail(404,'The waiver request is unavailable in this project.')
    if row.version!=payload.version:fail(409,'This request changed. Refresh before deciding.')
    context=OverrideContext(db,project);authorized=can_manage(membership)
    if payload.action not in actions(row,context,user,authorized,now_utc()):fail(409,'This decision is not allowed for the current account, policy, source or request state.')
    status={'approve':'approved','reject':'rejected','revoke':'revoked','cancel':'cancelled'}[payload.action]
    changed=db.execute(update(GateOverride).where(GateOverride.id==row.id,GateOverride.version==payload.version).values(
        status=status,version=row.version+1,updated_at=now_utc(),open_key=row.open_key if status=='approved' else None).execution_options(synchronize_session=False))
    if changed.rowcount!=1:db.rollback();fail(409,'This request changed. Refresh before deciding.')
    note=clean(payload.note,'Decision note',2000);db.refresh(row);record_event(db,row,user,payload.action,note);db.commit()
    return view(row,context,user,authorized,now_utc())


@router.get('/projects/{project_id}/gate-overrides/{override_id}/history')
def history(project_id:str,override_id:str,before_version:int|None=Query(default=None,ge=1,le=2147483647),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    _,project,_=access(db,principal,project_id)
    row=db.scalar(query_scope(project.workspace_id,project.id).where(GateOverride.id==override_id))
    if row is None:fail(404,'The waiver request is unavailable in this project.')
    query=select(GateOverrideEvent).where(GateOverrideEvent.override_id==row.id)
    if before_version:query=query.where(GateOverrideEvent.version<before_version)
    rows=list(db.scalars(query.order_by(GateOverrideEvent.version.desc()).limit(51)))
    return dict(project_id=project.id,workspace_id=project.workspace_id,override_id=row.id,
        events=[dict(version=e.version,action=e.action,actor_name=e.actor_name,note=e.note,created_at=utc(e.created_at).isoformat()) for e in rows[:50]],
        next_before_version=rows[49].version if len(rows)>50 else None)


@router.get('/projects/{project_id}/gate-override-policies')
def policy_history(project_id:str,before_version:int|None=Query(default=None,ge=1,le=2147483647),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    _,project,_=access(db,principal,project_id);context=OverrideContext(db,project)
    query=select(GateOverridePolicy).where(GateOverridePolicy.project_id==project.id,GateOverridePolicy.workspace_id==project.workspace_id)
    if before_version:query=query.where(GateOverridePolicy.version<before_version)
    rows=list(db.scalars(query.order_by(GateOverridePolicy.version.desc()).limit(51)))
    return dict(project_id=project.id,workspace_id=project.workspace_id,policies=[policy_view(r,context) for r in rows[:50]],
        next_before_version=rows[49].version if len(rows)>50 else None)
