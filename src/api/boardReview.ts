import {apiRequest} from './client';
export interface BoardRecord {id:string;project_id:string;project_name:string;provider:string;status:string;has_error:boolean;account_name?:string;selected_resources?:number;last_verified_at?:string|null;last_sync_at?:string|null;records_seen?:number;records_saved?:number;started_at?:string|null;completed_at?:string|null}
export interface BoardReview {project_id:string|null;workspace_id:string;section:'connections'|'history';read_only:true;outbound_enabled:false;source:string;calculated_at:string;total:number;items:BoardRecord[];next_cursor:string|null}
export async function getBoardReview(projectId:string|null,workspaceId:string,section:'connections'|'history',after:string|undefined,signal:AbortSignal):Promise<BoardReview>{
  const query=new URLSearchParams({section});if(after)query.set('after',after);
  const scope=projectId?`projects/${encodeURIComponent(projectId)}`:`workspaces/${encodeURIComponent(workspaceId)}`;
  const value=await apiRequest<BoardReview>(`/${scope}/board-review?${query}`,{signal,cache:'no-store'});
  if(value.project_id!==projectId||value.workspace_id!==workspaceId||value.section!==section||value.read_only!==true||value.outbound_enabled!==false||!Array.isArray(value.items)||!Number.isInteger(value.total)||value.items.some(row=>!row||typeof row.id!=='string'||typeof row.project_id!=='string'||typeof row.project_name!=='string'||(projectId&&row.project_id!==projectId)||!['jira','azure_devops','gitlab_ci'].includes(row.provider)||typeof row.status!=='string'||typeof row.has_error!=='boolean'))throw new Error('Board report did not match the selected scope.');
  return value;
}
