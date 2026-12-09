import { apiRequest } from './client';
import type { ReleaseGatePolicy } from './releaseGovernance';

export const overrideStates = ['pending','active','rejected','revoked','cancelled','expired','policy_changed','authority_unavailable','source_changed','record_unavailable'] as const;
export type OverrideState = typeof overrideStates[number];
export type OverrideAction = 'approve' | 'reject' | 'revoke' | 'cancel';
export type WaiverRule = { gate_fingerprint: string; max_hours: number; statuses: ('failed'|'needs_data')[]; reviewer_roles: string[] };
export type RawGate = ReleaseGatePolicy & { source_label: string; source_title: string; unit: 'percent'|'count'; value: number|null; status: 'passed'|'failed'|'needs_data'; source_fingerprint: string };
export type WaiverPolicy = { id:string; project_id:string; workspace_id:string; version:number; name:string; rationale:string; rules:WaiverRule[]; gates_snapshot:ReleaseGatePolicy[]; gate_policy_fingerprint:string; approved_by_name:string; created_at:string; current:boolean; reason:string|null };
export type GateOverride = { id:string; project_id:string; workspace_id:string; project_name:string; policy_id:string; policy_version:number; gate_fingerprint:string; source_fingerprint:string; snapshot:RawGate|null; requested_by:string|null; reviewer_id:string|null; requester_name:string; reviewer_name:string; release_reference:string; target_environment:string; rationale:string; compensating_controls:string; expires_at:string; status:'pending'|'approved'|'rejected'|'revoked'|'cancelled'; effective_status:OverrideState; version:number; created_at:string; updated_at:string; actions:OverrideAction[] };
export type OverrideInventory = { project_id:string|null; workspace_id:string; source:'persisted_gate_overrides'; limit:string; read_only:boolean; can_manage:boolean; can_request:boolean; policy:WaiverPolicy|null; policy_reason:string|null; gate_policy_fingerprint:string|null; gate_options:{gate_fingerprint:string;policy:ReleaseGatePolicy}[]; reviewer_role_options:string[]; members:{id:string;name:string;role:string}[]; candidates:{gate_fingerprint:string;snapshot:RawGate;rule:WaiverRule;reviewer_ids:string[]}[]; summary:Record<OverrideState,number>; total:number; next_cursor:string|null; requests:GateOverride[]; calculated_at:string };
export type OverrideRequest = {request_id:string;policy_version:number;gate_fingerprint:string;source_fingerprint:string;reviewer_id:string;release_reference:string;target_environment:string;expires_at:string;rationale:string;compensating_controls:string};
export type OverrideEvent = {version:number;action:'requested'|OverrideAction;actor_name:string;note:string;created_at:string};
const hash = (s:unknown):s is string => typeof s==='string' && /^[a-f0-9]{64}$/.test(s);
const text = (s:unknown):s is string => typeof s==='string';
const count = (n:number) => Number.isSafeInteger(n) && n>=0;
const version = (n:number) => count(n) && n>0;
const date = (s:string) => text(s) && Number.isFinite(Date.parse(s));
const unique = (a:unknown[]) => new Set(a).size===a.length;
const roles = ['admin','administrator','release manager','eng manager','devsecops'];
function scope(row:{project_id:string|null;workspace_id:string},project:string|null,workspace:string|null) {return row && row.project_id===project && text(row.workspace_id) && (!workspace || row.workspace_id===workspace);}
function gateValid(g:ReleaseGatePolicy) {return g && text(g.name) && text(g.source) && ['quality','team','promotion','security'].includes(g.family) && ['at_least','at_most'].includes(g.operator) && Number.isFinite(g.threshold) && g.threshold>=0;}
function rawValid(g:RawGate) {return gateValid(g) && text(g.source_label) && text(g.source_title) && ['percent','count'].includes(g.unit) && ['passed','failed','needs_data'].includes(g.status) && hash(g.source_fingerprint)
  && (g.status==='needs_data' ? g.value===null : typeof g.value==='number' && Number.isFinite(g.value) && g.value>=0 && (g.unit!=='percent'||g.value<=100));}
function ruleValid(r:WaiverRule) {return r && hash(r.gate_fingerprint) && version(r.max_hours) && r.max_hours<=168 && Array.isArray(r.statuses) && r.statuses.length>0 && r.statuses.length<=2 && unique(r.statuses) && r.statuses.every(s=>['failed','needs_data'].includes(s))
  && Array.isArray(r.reviewer_roles) && r.reviewer_roles.length>0 && r.reviewer_roles.length<=5 && unique(r.reviewer_roles) && r.reviewer_roles.every(role=>roles.includes(role));}
function policyValid(p:WaiverPolicy) {return p && text(p.id) && text(p.project_id) && text(p.workspace_id) && version(p.version) && text(p.name) && text(p.rationale) && hash(p.gate_policy_fingerprint) && text(p.approved_by_name) && date(p.created_at) && typeof p.current==='boolean' && (p.reason===null||text(p.reason))
  && Array.isArray(p.rules) && p.rules.length<=12 && p.rules.every(ruleValid) && unique(p.rules.map(r=>r.gate_fingerprint)) && Array.isArray(p.gates_snapshot) && p.gates_snapshot.length<=12 && p.gates_snapshot.every(gateValid);}
function rowValid(r:GateOverride,p:string|null,w:string|null) {return r && scope(r,p??r.project_id,w) && text(r.id) && text(r.project_name) && text(r.policy_id) && version(r.policy_version) && version(r.version) && hash(r.gate_fingerprint) && hash(r.source_fingerprint)
  && overrideStates.includes(r.effective_status) && ['pending','approved','rejected','revoked','cancelled'].includes(r.status)
  && (r.snapshot===null ? r.effective_status==='record_unavailable' : rawValid(r.snapshot) && r.source_fingerprint===r.snapshot.source_fingerprint)
  && (r.requested_by===null||text(r.requested_by)) && (r.reviewer_id===null||text(r.reviewer_id)) && text(r.requester_name) && text(r.reviewer_name)
  && ['release_reference','target_environment','rationale','compensating_controls'].every(key=>text(r[key as keyof GateOverride])) && date(r.created_at) && date(r.updated_at) && date(r.expires_at)
  && Array.isArray(r.actions) && unique(r.actions) && r.actions.every(a=>['approve','reject','revoke','cancel'].includes(a))
  && (p!==null || r.actions.length===0) && (!r.actions.some(a=>a==='approve'||a==='reject') || r.effective_status==='pending')
  && (!r.actions.includes('cancel')||r.status==='pending') && (!r.actions.includes('revoke')||['pending','approved'].includes(r.status))
  && (r.effective_status!=='active'||r.status==='approved') && (r.effective_status!=='pending'||r.status==='pending');}
const invalid = () => new Error('Waiver evidence did not match the selected scope or response format. Refresh to verify the saved outcome.');
export async function getGateOverrides(project:string|null,workspace:string|null,signal:AbortSignal,after?:string) {
  if (!project&&!workspace) throw new Error('Select an authorized project or workspace.');
  const d=await apiRequest<OverrideInventory>(`/${project?'projects/'+encodeURIComponent(project):'workspaces/'+encodeURIComponent(workspace!)}/gate-overrides${after?'?after='+encodeURIComponent(after):''}`,{signal});
  if (!scope(d,project,workspace) || d.source!=='persisted_gate_overrides' || !text(d.limit) || typeof d.can_manage!=='boolean' || typeof d.can_request!=='boolean' || d.read_only!==!project || date(d.calculated_at)===false
    || (d.policy_reason!==null&&!text(d.policy_reason)) || (project?!hash(d.gate_policy_fingerprint):d.gate_policy_fingerprint!==null)
    || (d.policy!==null&&(!project||!policyValid(d.policy)||!scope(d.policy,project,d.workspace_id)))
    || !Array.isArray(d.requests) || d.requests.length>50 || !d.requests.every(r=>rowValid(r,project,d.workspace_id)) || !unique(d.requests.map(r=>r.id))
    || !d.summary || Object.keys(d.summary).length!==overrideStates.length || overrideStates.some(s=>!count(d.summary[s])) || !count(d.total) || Object.values(d.summary).reduce((a,b)=>a+b,0)!==d.total
    || (d.next_cursor!==null && (!text(d.next_cursor)||d.requests.length!==50||d.next_cursor!==d.requests[49].id))
    || !Array.isArray(d.gate_options) || d.gate_options.length>12 || d.gate_options.some(g=>!g||!hash(g.gate_fingerprint)||!gateValid(g.policy)) || !unique(d.gate_options.map(g=>g.gate_fingerprint))
    || !Array.isArray(d.reviewer_role_options) || !unique(d.reviewer_role_options) || d.reviewer_role_options.some(r=>!roles.includes(r))
    || !Array.isArray(d.members) || d.members.some(m=>!m||!text(m.id)||!text(m.name)||!text(m.role)) || !unique(d.members.map(m=>m.id))
    || !Array.isArray(d.candidates) || d.candidates.length>12 || !unique(d.candidates.map(c=>c.gate_fingerprint)) || d.candidates.some(c=>!c||!hash(c.gate_fingerprint)||!rawValid(c.snapshot)||!ruleValid(c.rule)||c.rule.gate_fingerprint!==c.gate_fingerprint
      || !d.policy?.current || !d.policy.rules.some(r=>r.gate_fingerprint===c.rule.gate_fingerprint&&r.max_hours===c.rule.max_hours&&r.statuses.length===c.rule.statuses.length&&r.statuses.every(s=>c.rule.statuses.includes(s))&&r.reviewer_roles.length===c.rule.reviewer_roles.length&&r.reviewer_roles.every(role=>c.rule.reviewer_roles.includes(role))) || !c.rule.statuses.includes(c.snapshot.status as 'failed'|'needs_data')
      || !d.gate_options.some(g=>g.gate_fingerprint===c.gate_fingerprint) || !Array.isArray(c.reviewer_ids)||!unique(c.reviewer_ids)||c.reviewer_ids.some(id=>!d.members.some(m=>m.id===id&&c.rule.reviewer_roles.includes(m.role.trim().toLowerCase()))))
    || (!project&&(d.can_manage||d.can_request||d.policy!==null||d.members.length>0||d.gate_options.length>0||d.candidates.length>0||d.reviewer_role_options.length>0))
    || (d.can_request&&(!d.can_manage||!d.candidates.length))) throw invalid();
  return d;
}
export async function saveWaiverPolicy(project:string,workspace:string,payload:{expected_version:number;gate_policy_fingerprint:string;name:string;rationale:string;rules:WaiverRule[]}) {
  const p=await apiRequest<WaiverPolicy>(`/projects/${encodeURIComponent(project)}/gate-override-policies`,{method:'POST',body:JSON.stringify(payload)});
  if (!policyValid(p)||!scope(p,project,workspace)||p.version!==payload.expected_version+1||p.gate_policy_fingerprint!==payload.gate_policy_fingerprint) throw invalid();
  return p;
}
export async function requestGateOverride(project:string,workspace:string,payload:OverrideRequest) {
  const r=await apiRequest<GateOverride>(`/projects/${encodeURIComponent(project)}/gate-overrides`,{method:'POST',body:JSON.stringify(payload)});
  if (!rowValid(r,project,workspace)||r.version!==1||r.policy_version!==payload.policy_version||r.gate_fingerprint!==payload.gate_fingerprint||r.source_fingerprint!==payload.source_fingerprint||r.reviewer_id!==payload.reviewer_id
    ||r.release_reference!==payload.release_reference.trim()||r.target_environment!==payload.target_environment.trim()||r.status!=='pending') throw invalid();
  return r;
}
export async function transitionGateOverride(project:string,workspace:string,row:GateOverride,action:OverrideAction,note:string) {
  const r=await apiRequest<GateOverride>(`/projects/${encodeURIComponent(project)}/gate-overrides/${encodeURIComponent(row.id)}/transitions`,{method:'POST',body:JSON.stringify({version:row.version,action,note})});
  if (!rowValid(r,project,workspace)||r.id!==row.id||r.version!==row.version+1||r.status!==({approve:'approved',reject:'rejected',revoke:'revoked',cancel:'cancelled'} as const)[action]||r.policy_id!==row.policy_id) throw invalid();
  return r;
}
export async function getOverrideJournal(project:string,workspace:string,id:string,signal:AbortSignal,before?:number) {
  const d=await apiRequest<{project_id:string;workspace_id:string;override_id:string;events:OverrideEvent[];next_before_version:number|null}>(`/projects/${encodeURIComponent(project)}/gate-overrides/${encodeURIComponent(id)}/history${before?'?before_version='+before:''}`,{signal});
  if (!scope(d,project,workspace)||d.override_id!==id||!Array.isArray(d.events)||d.events.length>50||d.events.some((e,i)=>!e||!version(e.version)||!['requested','approve','reject','revoke','cancel'].includes(e.action)||!text(e.actor_name)||!text(e.note)||!date(e.created_at)||(i>0&&e.version>=d.events[i-1].version)||(before!==undefined&&e.version>=before))
    || (d.next_before_version!==null&&(d.events.length!==50||d.next_before_version!==d.events[49].version))) throw invalid();
  return d;
}
export async function getWaiverPolicies(project:string,workspace:string,signal:AbortSignal,before?:number) {
  const d=await apiRequest<{project_id:string;workspace_id:string;policies:WaiverPolicy[];next_before_version:number|null}>(`/projects/${encodeURIComponent(project)}/gate-override-policies${before?'?before_version='+before:''}`,{signal});
  if (!scope(d,project,workspace)||!Array.isArray(d.policies)||d.policies.length>50||d.policies.some((p,i)=>!policyValid(p)||!scope(p,project,workspace)||(i>0&&p.version>=d.policies[i-1].version)||(before!==undefined&&p.version>=before))
    || (d.next_before_version!==null&&(d.policies.length!==50||d.next_before_version!==d.policies[49].version))) throw invalid();
  return d;
}
