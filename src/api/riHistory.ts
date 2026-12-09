import {apiRequest} from './client';
export interface HistorySession {
  id:string;workspace_id:string;project_id:string;project_name:string;title:string;status:string;requirement_id:string;
  created_at:string;updated_at:string;message_count:number;analysis_run_count:number;
}
interface Scope {workspace_id:string;workspace_name:string;project_id:string|null;scope_name:string;read_only:true}
export interface RIHistory extends Scope {state:'all'|'active';total:number;active_total:number;filtered_total:number;sessions:HistorySession[];next_cursor:string|null}
export interface HistoryDetail extends Scope {session:HistorySession;requirement:{id:string;title:string;status:string}}
export interface HistoryActivity extends Scope {session_id:string;section:'analysis'|'audit';total:number;next_cursor:string|null;items:Array<{
  id:string;created_at:string;status?:string;completed_at?:string|null;action?:string;actor_name?:string|null;entity_type?:string;entity_id?:string;
}>}
const id=(value:unknown)=>typeof value==='string'&&value.length>0&&value.length<=36;
const date=(value:unknown)=>typeof value==='string'&&Number.isFinite(Date.parse(value));
const count=(value:unknown)=>typeof value==='number'&&Number.isSafeInteger(value)&&value>=0;
const path=(project:string|null,workspace:string|null)=>project?`/projects/${encodeURIComponent(project)}/ri-session-history`:`/workspaces/${encodeURIComponent(workspace||'')}/ri-session-history`;
function scope(data:Scope,project:string|null,workspace:string|null){
  if(!data||!id(data.workspace_id)||workspace&&data.workspace_id!==workspace||data.project_id!==project
      ||typeof data.workspace_name!=='string'||typeof data.scope_name!=='string'||data.read_only!==true)throw new Error('RI history did not match the selected scope.');
}
function session(row:HistorySession,project:string|null,workspace:string){
  if(!row||!id(row.id)||row.workspace_id!==workspace||!id(row.project_id)||project&&row.project_id!==project
    ||!id(row.requirement_id)||typeof row.title!=='string'||typeof row.project_name!=='string'||typeof row.status!=='string'||!row.status
    ||!date(row.created_at)||!date(row.updated_at)||!count(row.message_count)||!count(row.analysis_run_count))throw new Error('Invalid scoped RI session record.');
}
function page(data:{total:number;next_cursor:string|null},rows:Array<{id:string}>){
  if(!Array.isArray(rows)||rows.length>50||!count(data.total)||data.total<rows.length||new Set(rows.map(row=>row?.id)).size!==rows.length
    ||data.next_cursor!==null&&(!id(data.next_cursor)||data.next_cursor!==rows.at(-1)?.id))throw new Error('Invalid RI history page.');
}
export async function getRIHistory(project:string|null,workspace:string|null,state:'all'|'active',signal:AbortSignal,before?:string){
  const params=new URLSearchParams({state});if(before)params.set('before',before);
  const data=await apiRequest<RIHistory>(`${path(project,workspace)}?${params}`,{signal});scope(data,project,workspace);
  if(data.state!==state||!count(data.total)||!count(data.active_total)||data.active_total>data.total||data.filtered_total!==(state==='active'?data.active_total:data.total))throw new Error('RI history totals are invalid.');
  page({...data,total:data.filtered_total},data.sessions);data.sessions.forEach(row=>session(row,project,data.workspace_id));return data;
}
export async function getRIHistoryDetail(project:string|null,workspace:string|null,target:HistorySession,signal:AbortSignal){
  const data=await apiRequest<HistoryDetail>(`${path(project,workspace)}/${encodeURIComponent(target.id)}`,{signal});scope(data,project,workspace);
  session(data.session,project,data.workspace_id);
  if(data.session.id!==target.id||data.session.project_id!==target.project_id||!data.requirement||data.requirement.id!==data.session.requirement_id
    ||typeof data.requirement.title!=='string'||typeof data.requirement.status!=='string')throw new Error('RI session detail did not match the selected record.');
  return data;
}
export async function getRIHistoryActivity(project:string|null,workspace:string|null,target:HistorySession,section:'analysis'|'audit',signal:AbortSignal,before?:string){
  const params=new URLSearchParams({section});if(before)params.set('before',before);
  const data=await apiRequest<HistoryActivity>(`${path(project,workspace)}/${encodeURIComponent(target.id)}/activity?${params}`,{signal});scope(data,project,workspace);page(data,data.items);
  if(data.session_id!==target.id||data.section!==section||data.items.some(row=>!row||!id(row.id)||!date(row.created_at)
    ||(section==='analysis'?typeof row.status!=='string'||row.completed_at!==null&&!date(row.completed_at)
      :typeof row.action!=='string'||(row.actor_name!==null&&typeof row.actor_name!=='string')||!['ri_session','analysis_run'].includes(row.entity_type||'')||!id(row.entity_id))))throw new Error('RI activity did not match the selected session.');
  return data;
}
