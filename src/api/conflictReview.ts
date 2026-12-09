import { apiRequest } from './client';
export type ConflictStatus = 'open' | 'resolved' | 'all';
export interface SavedConflict {
  id:string;requirement_id:string;requirement_title:string;project_id:string;project_name:string;session_id:string|null;
  related_requirement_id:string|null;summary:string;severity:string;status:string;recommendation:string;resolution:string|null;created_at:string;resolved_at:string|null;
  analysis_input_status?:'current'|'changed_or_unknown'|'not_recorded';
}
export interface ConflictReview {
  project_id:string|null;workspace_id:string;source:string;calculated_at:string;read_only:true;status:ConflictStatus;
  summary:{total:number;open:number;resolved:number;other:number};conflicts:SavedConflict[];next_cursor:string|null;
}
export async function getConflictReview(projectId:string|null,workspaceId:string,status:ConflictStatus,after:string|undefined,signal:AbortSignal):Promise<ConflictReview>{
  const query=new URLSearchParams({status});if(after)query.set('after',after);
  const scope=projectId?`projects/${encodeURIComponent(projectId)}`:`workspaces/${encodeURIComponent(workspaceId)}`;
  const value=await apiRequest<ConflictReview>(`/${scope}/conflict-review?${query}`,{signal,cache:'no-store'});
  if(value.project_id!==projectId||value.workspace_id!==workspaceId||value.status!==status||value.read_only!==true||!value.summary||!Array.isArray(value.conflicts)
    ||value.conflicts.some(row=>row.analysis_input_status!==undefined&&!['current','changed_or_unknown','not_recorded'].includes(row.analysis_input_status))
    ||(projectId&&value.conflicts.some(row=>row.project_id!==projectId)))throw new Error('Conflict review did not match the selected scope.');
  return value;
}
