import {apiRequest} from './client';

export interface TraceabilityRequirement {
  id:string;title:string;status:string;project_id:string;project_name:string;updated_at:string;
  criteria:number;approved:number;links:number;invalid_links:number;unlinked_criteria:number;session_id:string|null;
}
export interface TraceabilityReview {
  project_id:string|null;workspace_id:string;calculated_at:string;source:string;
  summary:{requirements:number;requirements_with_criteria:number;linked_requirements:number;criteria:number;approved_criteria:number;
    valid_links:number;invalid_links:number;requirements_without_criteria:number;unlinked_criteria:number;coverage_percent:number|null};
  requirements:TraceabilityRequirement[];next_cursor:string|null;gaps_only:boolean;freshness_available:false;freshness_reason:string;read_only:true;
}
export async function getTraceabilityReview(projectId:string|null,workspaceId:string,options:{after?:string;gapsOnly:boolean;signal:AbortSignal}):Promise<TraceabilityReview>{
  const query=new URLSearchParams({gaps_only:String(options.gapsOnly)});
  if(options.after)query.set('after',options.after);
  const scope=projectId?`projects/${encodeURIComponent(projectId)}`:`workspaces/${encodeURIComponent(workspaceId)}`;
  const result=await apiRequest<TraceabilityReview>(`/${scope}/traceability-review?${query}`,{signal:options.signal,cache:'no-store'});
  if(result.project_id!==projectId||result.workspace_id!==workspaceId)throw new Error('Traceability response does not belong to the selected scope.');
  if(!Array.isArray(result.requirements)||!result.summary||result.read_only!==true||result.gaps_only!==options.gapsOnly)throw new Error('Invalid traceability review response.');
  if(projectId&&result.requirements.some(row=>row.project_id!==projectId))throw new Error('A requirement does not belong to the selected project.');
  return result;
}
