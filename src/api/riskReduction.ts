import { apiRequest } from './client';

export type MitigationOutcome = { id:string; project_id:string; workspace_id:string; risk_id:string; risk_title:string;
  before_review_id:string; after_review_id:string; before_score:number|null; after_score:number|null;
  action:string; action_completed_at:string; outcome:string; outcome_observed_at:string; recorded_by:string; created_at:string; current:boolean };
type Response = {project_id:string; workspace_id:string; outcomes:MitigationOutcome[]; review_outcome_ids:string[]; next_cursor:string|null; limit:string};
export type OutcomeFields = {risk_id:string; before_review_id:string; after_review_id:string; action:string;
  action_completed_at:string; outcome:string; outcome_observed_at:string; request_id:string};

const text = (value:unknown):value is string => typeof value === 'string' && !!value.trim();
const date = (value:unknown) => typeof value === 'string' && Number.isFinite(Date.parse(value));
const score = (value:unknown) => value === null || Number.isInteger(value) && Number(value) >= 1 && Number(value) <= 25;

export async function getMitigationOutcomes(project:string, workspace:string, signal:AbortSignal, before?:string):Promise<Response> {
  const query=before?`?${new URLSearchParams({before})}`:'';
  const data = await apiRequest<Response>(`/projects/${encodeURIComponent(project)}/risk-reduction${query}`, {signal});
  if (!data || data.project_id !== project || data.workspace_id !== workspace || !Array.isArray(data.outcomes)
      || data.outcomes.length > 50 || !text(data.limit) || new Set(data.outcomes.map(row=>row.id)).size !== data.outcomes.length
      || !Array.isArray(data.review_outcome_ids) || data.review_outcome_ids.length > 500
      || !data.review_outcome_ids.every(text) || new Set(data.review_outcome_ids).size !== data.review_outcome_ids.length
      || data.next_cursor !== null && (!text(data.next_cursor) || data.outcomes.at(-1)?.id !== data.next_cursor)
      || data.outcomes.some(row => !row || row.project_id !== project || row.workspace_id !== workspace
        || ![row.id,row.risk_id,row.risk_title,row.before_review_id,row.after_review_id,row.action,row.outcome,row.recorded_by].every(text)
        || !score(row.before_score) || !score(row.after_score) || !date(row.action_completed_at) || !date(row.outcome_observed_at)
        || !date(row.created_at) || typeof row.current !== 'boolean' || row.current && (row.before_score === null || row.after_score === null))) {
    throw new Error('Mitigation outcomes did not match this project.');
  }
  return data;
}

export async function recordMitigationOutcome(project:string, workspace:string, fields:OutcomeFields):Promise<string> {
  const data = await apiRequest<{project_id:string;workspace_id:string;outcome_id:string;replayed:boolean}>(
    `/projects/${encodeURIComponent(project)}/risk-reduction`, {method:'POST',body:JSON.stringify(fields)});
  if (!data || data.project_id !== project || data.workspace_id !== workspace || !text(data.outcome_id) || typeof data.replayed !== 'boolean')
    throw new Error('The outcome did not match this project. Refresh to verify its result.');
  return data.outcome_id;
}
