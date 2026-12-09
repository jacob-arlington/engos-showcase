import { apiRequest } from './client';

export type RecommendationStatus = 'proposed' | 'accepted' | 'rejected' | 'implemented';
export type RecommendationReview = {version:number; decision:Exclude<RecommendationStatus,'proposed'>; rationale:string; reviewer:string; created_at:string};
export type Recommendation = {id:string; project_id:string; workspace_id:string; suggestion:string; status:RecommendationStatus;
  source_type:'requirement'|'sprint'; sprint_source:{snapshot:{actions:{id:string;label:string;text:string}[];coverage:{label:string;value:string}};action_id:string}|null;
  version:number; source_current:boolean; requirement_title:string|null; requirement_description:string|null; conflict_summary:string|null;
  related_requirement:{title:string;description:string}|null;
  session_id:string|null; reviews:RecommendationReview[]; created_at:string};
export type RecommendationInventory = {project_id:string; workspace_id:string; can_review:boolean; recommendations:Recommendation[];
  summary:{current_active:number; stale_active:number; total:number}; explanation:string};
export type Decision = {request_id:string; expected_version:number; decision:Exclude<RecommendationStatus,'proposed'>; rationale:string};

const text = (v:unknown):v is string => typeof v==='string' && !!v.trim();
const date = (v:unknown) => text(v) && Number.isFinite(Date.parse(v));
const statuses:RecommendationStatus[] = ['proposed','accepted','rejected','implemented'];

export async function getRecommendations(project:string, workspace:string, signal:AbortSignal):Promise<RecommendationInventory> {
  const data=await apiRequest<RecommendationInventory>(`/projects/${encodeURIComponent(project)}/ai-recommendations`,{signal});
  if(!data || data.project_id!==project || data.workspace_id!==workspace || typeof data.can_review!=='boolean' || !text(data.explanation)
    || !Array.isArray(data.recommendations) || data.recommendations.length>500 || !data.summary
    || new Set(data.recommendations.map(row=>row.id)).size!==data.recommendations.length
    || data.recommendations.some(row=>!row || row.project_id!==project || row.workspace_id!==workspace || !text(row.id) || !text(row.suggestion)
      || !statuses.includes(row.status) || !Number.isInteger(row.version) || row.version<1 || typeof row.source_current!=='boolean'
      || row.requirement_title!==null && !text(row.requirement_title) || row.session_id!==null && !text(row.session_id)
      || row.requirement_description!==null && typeof row.requirement_description!=='string' || row.conflict_summary!==null && !text(row.conflict_summary)
      || row.related_requirement!==null && (!row.related_requirement||!text(row.related_requirement.title)||typeof row.related_requirement.description!=='string')
      || !['requirement','sprint'].includes(row.source_type)
      || row.source_current && row.source_type==='requirement' && (!text(row.requirement_title)||typeof row.requirement_description!=='string'||!text(row.conflict_summary)||!text(row.session_id))
      || row.source_current && row.source_type==='sprint' && (!row.sprint_source || !Array.isArray(row.sprint_source.snapshot?.actions) || !row.sprint_source.snapshot.actions.some(a=>a.id===row.sprint_source?.action_id && a.text===row.suggestion)) || !date(row.created_at)
      || !Array.isArray(row.reviews) || row.reviews.some(review=>!review || !Number.isInteger(review.version)
        || !['accepted','rejected','implemented'].includes(review.decision) || !text(review.rationale) || !text(review.reviewer) || !date(review.created_at)))
    || data.summary.total!==data.recommendations.length
    || data.summary.current_active!==data.recommendations.filter(row=>['proposed','accepted'].includes(row.status)&&row.source_current).length
    || data.summary.stale_active!==data.recommendations.filter(row=>['proposed','accepted'].includes(row.status)&&!row.source_current).length)
    throw new Error('Recommendations did not match the selected project.');
  return data;
}

export async function generateSprintRecommendations(project:string, workspace:string):Promise<void> {
  const data=await apiRequest<{project_id:string;workspace_id:string;created:number}>(`/projects/${encodeURIComponent(project)}/ai-recommendations/sprint`,{method:'POST'});
  if(data.project_id!==project||data.workspace_id!==workspace||!Number.isInteger(data.created)||data.created<0) throw new Error('Sprint analysis could not be verified.');
}

export async function reviewRecommendation(project:string, workspace:string, id:string, fields:Decision):Promise<void> {
  const data=await apiRequest<{project_id:string;workspace_id:string;recommendation_id:string;replayed:boolean}>(
    `/projects/${encodeURIComponent(project)}/ai-recommendations/${encodeURIComponent(id)}/reviews`,{method:'POST',body:JSON.stringify(fields)});
  if(!data || data.project_id!==project || data.workspace_id!==workspace || data.recommendation_id!==id || typeof data.replayed!=='boolean')
    throw new Error('The review could not be verified. Refresh before retrying.');
}
