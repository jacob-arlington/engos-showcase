import {apiRequest} from './client';
export interface RefinementRequirement {id:string;title:string;status:string;project_id:string;project_name:string;session_id:string|null;updated_at:string;gaps:string[]}
export interface RefinementReview {project_id:string|null;workspace_id:string;source:string;calculated_at:string;read_only:true;gaps_only:boolean;summary:{requirements:number;queued:number;missing_narrative:number;missing_criteria:number;missing_analysis:number;with_open_conflicts:number};requirements:RefinementRequirement[];next_cursor:string|null}
export async function getRefinementReview(projectId:string|null,workspaceId:string,gapsOnly:boolean,after:string|undefined,signal:AbortSignal):Promise<RefinementReview>{
  const query=new URLSearchParams({gaps_only:String(gapsOnly)});if(after)query.set('after',after);
  const scope=projectId?`projects/${encodeURIComponent(projectId)}`:`workspaces/${encodeURIComponent(workspaceId)}`;
  const value=await apiRequest<RefinementReview>(`/${scope}/refinement-review?${query}`,{signal,cache:'no-store'});
  if(value.project_id!==projectId||value.workspace_id!==workspaceId||value.gaps_only!==gapsOnly||value.read_only!==true||!value.summary||!Array.isArray(value.requirements)||value.requirements.some(row=>!Array.isArray(row.gaps)||(projectId&&row.project_id!==projectId)))throw new Error('Refinement review did not match the selected scope.');
  return value;
}
