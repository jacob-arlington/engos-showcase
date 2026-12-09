import { apiRequest } from './client';

export const handoffStates = ['pending','paused','accepted','returned','cancelled'] as const;
export type HandoffState = typeof handoffStates[number];
export type HandoffAction = 'pause' | 'resume' | 'accept' | 'return' | 'cancel';
const actions: HandoffAction[] = ['pause','resume','accept','return','cancel'];
export type HandoffSource = { source_record_id: string; external_id: string; title: string; provider: string; resource_name: string; status: string; source_updated_at: string | null };
export type HandoffCandidate = HandoffSource & { fingerprint: string };
export type HandoffRequest = {
  id: string; project_id: string; workspace_id: string; project_name: string; requested_by: string | null; requester_name: string;
  reviewer_id: string | null; reviewer_name: string; reviewer_available: boolean; source_current: boolean | null;
  snapshot: HandoffSource; note: string; status: HandoffState; version: number; actions: HandoffAction[]; created_at: string; updated_at: string;
};
export type HandoffInventory = {
  project_id: string | null; workspace_id: string; read_only: boolean; can_request: boolean; total: number;
  summary: Record<HandoffState, number>; next_cursor: string | null; requests: HandoffRequest[];
  candidate_status: { reason: string | null; total: number; covered_resources: number };
  reviewers: Array<{id: string; name: string; role: string}>;
};
export type HandoffCandidates = { project_id: string; workspace_id: string; reason: string | null; covered_resources: number; total: number; candidates: HandoffCandidate[]; next_cursor: string | null };
export type HandoffHistory = { project_id: string; workspace_id: string; review_id: string; next_before_version: number | null;
  events: Array<{version: number; action: string; note: string; actor_name: string; created_at: string}> };
const count = (value: number) => Number.isInteger(value) && value >= 0;
const date = (value: string) => typeof value === 'string' && Number.isFinite(Date.parse(value));
const source = (row: HandoffSource) => row && ['source_record_id','external_id','title','provider','resource_name','status'].every(key => typeof row[key as keyof HandoffSource] === 'string')
  && (row.source_updated_at === null || date(row.source_updated_at));
const request = (row: HandoffRequest, projectId: string | null, workspaceId: string) => row && typeof row.id === 'string'
  && typeof row.project_id === 'string' && (!projectId || row.project_id === projectId) && row.workspace_id === workspaceId
  && typeof row.project_name === 'string' && source(row.snapshot) && handoffStates.includes(row.status)
  && Number.isInteger(row.version) && row.version > 0 && Array.isArray(row.actions) && row.actions.every(action=>actions.includes(action))
  && typeof row.note === 'string' && typeof row.requester_name === 'string' && typeof row.reviewer_name === 'string'
  && typeof row.reviewer_available === 'boolean' && (row.source_current === null || typeof row.source_current === 'boolean')
  && date(row.created_at) && date(row.updated_at);

export async function getHandoffs(projectId: string | null, workspaceId: string | null, signal: AbortSignal, after?: string) {
  if (!projectId && !workspaceId) throw new Error('Select an authorized project or workspace.');
  const path=projectId?`/projects/${encodeURIComponent(projectId)}`:`/workspaces/${encodeURIComponent(workspaceId!)}`;
  const data=await apiRequest<HandoffInventory>(`${path}/handoff-reviews${after?`?after=${encodeURIComponent(after)}`:''}`,{signal});
  if(!data || data.project_id !== projectId || typeof data.workspace_id !== 'string' || workspaceId && data.workspace_id !== workspaceId
    || typeof data.read_only !== 'boolean' || data.read_only !== !projectId || typeof data.can_request !== 'boolean' || !count(data.total)
    || !data.summary || handoffStates.some(state=>!count(data.summary[state])) || Object.values(data.summary).reduce((a,b)=>a+b,0)!==data.total
    || !Array.isArray(data.requests) || data.requests.length>50 || data.requests.some(row=>!request(row,projectId,data.workspace_id))
    || data.total<data.requests.length || new Set(data.requests.map(row=>row.id)).size!==data.requests.length
    || data.next_cursor!==null && typeof data.next_cursor!=='string' || !Array.isArray(data.reviewers)
    || data.reviewers.some(row=>!row || typeof row.id!=='string' || typeof row.name!=='string' || typeof row.role!=='string')
    || !projectId && (data.can_request || data.reviewers.length>0 || data.requests.some(row=>row.actions.length>0 || row.source_current!==null))
    || !data.candidate_status || !count(data.candidate_status.total) || !count(data.candidate_status.covered_resources)
    || data.candidate_status.reason!==null && typeof data.candidate_status.reason!=='string') throw new Error('Handoff evidence did not match the selected scope or response format.');
  return data;
}
export async function getHandoffCandidates(projectId: string, workspaceId: string, signal: AbortSignal, after?: string) {
  const data=await apiRequest<HandoffCandidates>(`/projects/${encodeURIComponent(projectId)}/handoff-candidates${after?`?after=${encodeURIComponent(after)}`:''}`,{signal});
  if(!data || data.project_id!==projectId || data.workspace_id!==workspaceId || !count(data.total) || !count(data.covered_resources)
    || data.reason!==null && typeof data.reason!=='string' || data.next_cursor!==null && typeof data.next_cursor!=='string'
    || !Array.isArray(data.candidates) || data.candidates.length>50 || data.total<data.candidates.length
    || data.candidates.some(row=>!source(row) || !/^[a-f0-9]{64}$/.test(row.fingerprint))
    || new Set(data.candidates.map(row=>row.source_record_id)).size!==data.candidates.length) throw new Error('Handoff candidates did not match the selected project.');
  return data;
}
export async function saveHandoff(projectId: string, workspaceId: string, payload: object, target?: HandoffRequest) {
  const path=`/projects/${encodeURIComponent(projectId)}/handoff-reviews${target?`/${encodeURIComponent(target.id)}/transitions`:''}`;
  const row=await apiRequest<HandoffRequest>(path,{method:'POST',body:JSON.stringify(payload)});
  const input=payload as Record<string,unknown>;
  const expected=target?({pause:'paused',resume:'pending',accept:'accepted',return:'returned',cancel:'cancelled'} as const)[input.action as HandoffAction]:'pending';
  if(!request(row,projectId,workspaceId) || row.status!==expected
    || target && (row.id!==target.id || row.version!==target.version+1)
    || !target && (row.version!==1 || row.snapshot.source_record_id!==input.source_record_id || row.reviewer_id!==input.reviewer_id)) throw new Error('The saved response did not match this handoff request. Refresh to verify its outcome.');
  return row;
}
export async function getHandoffHistory(projectId: string, workspaceId: string, id: string, signal: AbortSignal, before?: number) {
  const data=await apiRequest<HandoffHistory>(`/projects/${encodeURIComponent(projectId)}/handoff-reviews/${encodeURIComponent(id)}/history${before?`?before_version=${before}`:''}`,{signal});
  if(!data || data.project_id!==projectId || data.workspace_id!==workspaceId || data.review_id!==id
    || data.next_before_version!==null && (!Number.isInteger(data.next_before_version) || data.next_before_version<1)
    || !Array.isArray(data.events) || data.events.length>50 || data.events.some(row=>!Number.isInteger(row.version) || row.version<1
      || !['created',...actions].includes(row.action) || typeof row.note!=='string' || typeof row.actor_name!=='string' || !date(row.created_at))) throw new Error('Handoff history did not match the requested project and review.');
  return data;
}
