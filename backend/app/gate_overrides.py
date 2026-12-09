"""Explicit internal gate waivers. Raw measurements and provider execution are never rewritten."""
import hashlib
import json
import math
import re
from datetime import timedelta
from collections import Counter
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,ValidationError,model_validator
from sqlalchemy import select
from app.authorization_policy import GATE_OVERRIDE_MANAGERS
from app.models import AuditEvent,GateOverride,GateOverrideEvent,GateOverridePolicy,Project,User,now_utc
from app.policy_exceptions import members
from app.release_gate_evaluation import KPI_SOURCE_OPTIONS,measure_release_gate_policies,normalize_release_gate_policies,release_gate_policy_fingerprint
from app.release_reviews import utc

STATES=('pending','active','rejected','revoked','cancelled','expired','policy_changed','authority_unavailable','source_changed','record_unavailable')
LIMIT='Internal scoped waiver assessment only. Original failed/missing-data evidence remains visible; this is not a passed gate, human release approval or provider deployment.'
RAW_FIELDS=('name','family','source','source_label','source_title','unit','operator','threshold','value','status','source_fingerprint')


def snapshot(gate):
    if not isinstance(gate,dict) or not all(key in gate for key in RAW_FIELDS):return None
    try:
        policy={key:gate[key] for key in ('name','family','source','operator','threshold')}
        if normalize_release_gate_policies([policy])!=[policy]:return None
        option=KPI_SOURCE_OPTIONS[gate['source']]
        if gate['source_label']!=option['label'] or gate['source_title']!=option['card_title'] or gate['unit']!=option['unit']:return None
        if gate['status'] not in ('passed','failed','needs_data') or not isinstance(gate['source_fingerprint'],str) or not re.fullmatch('[a-f0-9]{64}',gate['source_fingerprint']):return None
        value=gate['value']
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<0 or (gate['unit']=='percent' and value>100)):return None
    except (KeyError,ValueError,TypeError):return None
    return {key:gate[key] for key in RAW_FIELDS}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def gate_fingerprint(gate):
    return release_gate_policy_fingerprint([{key:gate[key] for key in ('name','family','source','operator','threshold')}])


def policy_fingerprint(policy):return fingerprint([policy.version,policy.definition,policy.gate_policy_fingerprint])


class WaiverRule(BaseModel):
    model_config=ConfigDict(extra='forbid')
    gate_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    max_hours: int=Field(ge=1,le=168,strict=True)
    statuses: list[Literal['failed','needs_data']]=Field(min_length=1,max_length=2)
    reviewer_roles: list[str]=Field(min_length=1,max_length=5)

    @model_validator(mode='after')
    def valid(self):
        roles=[value.strip().casefold() for value in self.reviewer_roles]
        if len(set(roles))!=len(roles) or not set(roles)<=GATE_OVERRIDE_MANAGERS:
            raise ValueError('Reviewers must have explicitly selected existing policy-exception manager roles.')
        if len(set(self.statuses))!=len(self.statuses):raise ValueError('Choose each allowed evidence status once.')
        self.reviewer_roles=sorted(roles);self.statuses=sorted(self.statuses)
        return self


class WaiverDefinition(BaseModel):
    model_config=ConfigDict(extra='forbid')
    rules: list[WaiverRule]=Field(max_length=12)

    @model_validator(mode='after')
    def distinct(self):
        if len({r.gate_fingerprint for r in self.rules})!=len(self.rules):raise ValueError('Choose each gate once.')
        self.rules=sorted(self.rules,key=lambda r:r.gate_fingerprint)
        return self


def manager(member):
    return bool(member and member['role'].strip().casefold() in GATE_OVERRIDE_MANAGERS)


def latest_policy(db,project_id):
    return db.scalar(select(GateOverridePolicy).where(GateOverridePolicy.project_id==project_id).order_by(GateOverridePolicy.version.desc()).limit(1))


def query_scope(workspace_id,project_id=None):
    return select(GateOverride).join(Project,Project.id==GateOverride.project_id).join(GateOverridePolicy,GateOverridePolicy.id==GateOverride.policy_id).where(
        GateOverride.workspace_id==workspace_id,Project.workspace_id==workspace_id,
        GateOverridePolicy.workspace_id==workspace_id,GateOverridePolicy.project_id==GateOverride.project_id,
        GateOverride.project_id==project_id if project_id else True)


class OverrideContext:
    def __init__(self,db,project,active_members=None):
        self.db,self.project=db,project
        self.members=active_members if active_members is not None else members(db,project.workspace_id)
        try:self.gates=normalize_release_gate_policies((project.configuration or {}).get('release_gate_policies',[]))
        except (ValueError,AttributeError):raise HTTPException(409,'The saved gate configuration is invalid; replace it before assessing waivers.') from None
        self.gate_policy_fingerprint=release_gate_policy_fingerprint(self.gates)
        self.policy=latest_policy(db,project.id);self.rules={};self.invalid=False;self.reason=None;self.measured={};self.authority_missing=False;self.journals={}
        if self.policy is None:self.reason='No explicit waiver policy is configured. No gate can be waived.'
        else:
            try:
                definition=WaiverDefinition.model_validate(self.policy.definition)
                archived=normalize_release_gate_policies(self.policy.gates_snapshot)
                if release_gate_policy_fingerprint(archived)!=self.policy.gate_policy_fingerprint:raise ValueError('Invalid archived gates.')
                if self.policy.workspace_id!=project.workspace_id:raise ValueError('Invalid policy scope.')
                proof=db.scalar(select(AuditEvent.id).where(AuditEvent.entity_type=='project',AuditEvent.entity_id==project.id,
                    AuditEvent.action=='gate_override.policy_approved',AuditEvent.actor_user_id==self.policy.approved_by,
                    AuditEvent.details['policy_id'].as_string()==self.policy.id,
                    AuditEvent.details['policy_fingerprint'].as_string()==policy_fingerprint(self.policy)).limit(1))
                if proof is None:raise ValueError('Missing policy approval journal.')
                self.rules={r.gate_fingerprint:r.model_dump() for r in definition.rules}
            except (ValidationError,TypeError,ValueError):
                self.invalid=True;self.reason='The saved waiver policy is invalid; a manager must save a replacement version.'
            if not self.reason and self.policy.gate_policy_fingerprint!=self.gate_policy_fingerprint:
                self.reason='The underlying gate policies changed. Save a new explicit waiver policy before requesting or applying waivers.'
            if not self.reason and not set(self.rules)<={gate_fingerprint(g) for g in self.gates}:
                self.invalid=True;self.reason='The saved waiver policy references an unavailable gate.'
            if not self.reason and not manager(self.members.get(self.policy.approved_by)):
                self.authority_missing=True
                self.reason='The waiver-policy author no longer has active authority in this workspace.'

    def measurements(self,user_id):
        if user_id not in self.measured:
            user=self.db.get(User,user_id) if user_id else None
            self.measured[user_id]={gate_fingerprint(g):g for g in measure_release_gate_policies(self.db,self.project,user,self.gates)} if user else {}
        return self.measured[user_id]

    def state(self,row,at=None,measured=None):
        at=at or now_utc()
        if row.status in ('rejected','revoked','cancelled'):return row.status
        if row.status not in ('pending','approved') or snapshot(row.snapshot) is None:return 'record_unavailable'
        try:
            if gate_fingerprint(row.snapshot)!=row.gate_fingerprint or row.snapshot['source_fingerprint']!=row.source_fingerprint:
                return 'record_unavailable'
        except (KeyError,TypeError,ValueError):return 'record_unavailable'
        if utc(row.expires_at)<=at:return 'expired'
        if self.invalid:return 'record_unavailable'
        if self.authority_missing:return 'authority_unavailable'
        if self.reason or self.policy is None or row.policy_id!=self.policy.id:return 'policy_changed'
        rule=self.rules.get(row.gate_fingerprint)
        if not rule or row.rule_fingerprint!=fingerprint([self.policy.id,rule]):return 'policy_changed'
        if utc(row.expires_at)>utc(row.created_at)+timedelta(hours=rule['max_hours']):return 'record_unavailable'
        requester=self.members.get(row.requested_by);reviewer=self.members.get(row.reviewer_id)
        if not manager(requester) or not reviewer or row.requested_by==row.reviewer_id or reviewer['role'].strip().casefold() not in rule['reviewer_roles']:
            return 'authority_unavailable'
        gate=measured if measured is not None else self.measurements(row.requested_by).get(row.gate_fingerprint)
        if not gate or gate['source_fingerprint']!=row.source_fingerprint or gate['status'] not in rule['statuses']:
            return 'source_changed'
        if snapshot(row.snapshot)!=snapshot(gate):return 'record_unavailable'
        key=(row.id,row.version)
        if key not in self.journals:
            self.journals[key]=list(self.db.scalars(select(GateOverrideEvent).where(GateOverrideEvent.override_id==row.id,
                GateOverrideEvent.version.in_([1,row.version]))))
        events={e.version:e for e in self.journals[key]}
        first,last=events.get(1),events.get(row.version)
        if first is None or first.action!='requested' or first.actor_id!=row.requested_by:return 'record_unavailable'
        if row.status=='approved' and (row.version!=2 or last is None or last.action!='approve' or last.actor_id!=row.reviewer_id):return 'record_unavailable'
        if row.status=='pending' and row.version!=1:return 'record_unavailable'
        return 'active' if row.status=='approved' else 'pending'


def apply_gate_overrides(db,project,user,gates,release_reference,target_environment):
    enriched=[{**gate,'effective_status':gate['status'],'override_id':None,'override_expires_at':None} for gate in gates]
    if not target_environment:return enriched,fingerprint([])
    rows=list(db.scalars(query_scope(project.workspace_id,project.id).where(GateOverride.status=='approved',
        GateOverride.release_reference==release_reference,GateOverride.target_environment==target_environment,GateOverride.expires_at>now_utc())))
    if not rows:return enriched,fingerprint([])
    context=OverrideContext(db,project);by_gate={gate_fingerprint(g):g for g in enriched};active=[];at=now_utc()
    for row in rows:
        gate=by_gate.get(row.gate_fingerprint)
        if gate is not None and context.state(row,at,gate)=='active':
            gate.update(effective_status='waived',override_id=row.id,override_expires_at=utc(row.expires_at).isoformat())
            active.append([row.id,row.version,row.gate_fingerprint])
    return enriched,fingerprint(sorted(active))


def summary(db,workspace_id,project_id=None,*,strict=False):
    contexts={};counts=Counter();at=now_utc();active_members=members(db,workspace_id)
    projects=db.scalars(select(Project).where(Project.workspace_id==workspace_id,Project.id==project_id if project_id else True))
    for project in projects:
        context=OverrideContext(db,project,active_members)
        if context.invalid and strict:raise HTTPException(409,context.reason)
        contexts[project.id]=context
    for row in db.scalars(query_scope(workspace_id,project_id)).yield_per(200):
        counts[contexts[row.project_id].state(row,at)]+=1
    return {key:counts[key] for key in STATES}


def override_card(db,title,*,project_id=None,workspace_id=None):
    from app.project_card_metrics import _na
    if db is None:return _na(title,'Persisted explicit gate waivers require a database-backed scope.','gate_overrides')
    project=db.get(Project,project_id) if project_id else None
    wid=workspace_id or (project.workspace_id if project else None)
    if not wid:return _na(title,'Select an authorized project or workspace.','gate_overrides')
    try:counts=summary(db,wid,project_id,strict=True)
    except HTTPException as error:return _na(title,str(error.detail),'gate_overrides')
    return dict(id='gate_overrides' if title.casefold()=='gate override log' else 'override_signals',title=title,
        metric={'value':str(counts['active']),'label':'active scoped gate waivers'},source='project_live_data',
        description=LIMIT+' Counts require an unchanged explicit policy, source snapshot, active independent reviewers and an unexpired approval.',
        status_line='Saved waiver decisions and current source/policy validity; no provider execution',
        details=[{'label':key.replace('_',' ').title(),'value':str(counts[key])} for key in STATES],
        provenance={'source':'persisted_gate_overrides','project_id':project_id,'workspace_id':wid,'record_count':sum(counts.values()),
            'formula':'count approved unexpired exact-scope waivers with current policy, authority and captured raw source fingerprint; never relabel raw evidence as passed',
            'mapping_status':'mapped','calculated_at':now_utc().isoformat()})
