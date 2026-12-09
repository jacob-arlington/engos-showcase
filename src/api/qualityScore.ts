import { apiRequest } from './client';

export type QualitySource = 'quality_trend'|'test_coverage';
export type QualityDefinition = {inputs:Array<{source:QualitySource;weight:number;baseline:number;target:number;max_age_hours:number}>;low_max:number;high_min:number};
type Scope = {project_id:string|null;workspace_id:string};
export type QualityPolicy = Scope & {id:string;version:number;name:string;rationale:string;definition:QualityDefinition;approved_by:string;created_at:string};
export type QualitySnapshot = {score:number|null;band:'low'|'medium'|'high'|null;inputs:Array<{source:QualitySource;value:number;weight:number;normalized:number;observed_at:string}>;missing:QualitySource[]};
export type QualityEvaluation = Scope & {id:string;policy:QualityPolicy;source_fingerprint:string;snapshot:QualitySnapshot;recorded_by:string;created_at:string;stale:boolean};
export type QualityProject = Scope & {project_id:string;can_manage:boolean;limit:string;policy:QualityPolicy|null;source_fingerprint:string|null;preview:QualitySnapshot;reason:string|null;latest:QualityEvaluation|null};
export type QualityWorkspace = Scope & {project_id:null;can_manage:false;limit:string;reason:string};

const text=(value:unknown):value is string=>typeof value==='string'&&value.trim().length>0;
const time=(value:unknown)=>typeof value==='string'&&Number.isFinite(Date.parse(value));
const fingerprint=(value:unknown)=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
const scoped=(value:Scope,project:string|null,workspace:string|null)=>!!value&&value.project_id===project&&text(value.workspace_id)&&(!workspace||value.workspace_id===workspace);
const validDefinition=(value:QualityDefinition)=>!!value&&Array.isArray(value.inputs)&&value.inputs.length===2
  && new Set(value.inputs.map(row=>row.source)).size===2&&value.inputs.every(row=>row&&['quality_trend','test_coverage'].includes(row.source)
    && Number.isInteger(row.weight)&&row.weight>=1&&row.weight<=100&&Number.isFinite(row.baseline)&&row.baseline>=0&&row.baseline<=100
    && Number.isFinite(row.target)&&row.target>=0&&row.target<=100&&row.target!==row.baseline
    && Number.isInteger(row.max_age_hours)&&row.max_age_hours>=1&&row.max_age_hours<=720)
  && value.inputs.reduce((sum,row)=>sum+row.weight,0)===100&&Number.isInteger(value.low_max)&&value.low_max>=0
  && Number.isInteger(value.high_min)&&value.high_min<=100&&value.high_min>value.low_max+1;
const validPolicy=(value:QualityPolicy,project:string,workspace:string)=>!!value&&scoped(value,project,workspace)&&text(value.id)
  && Number.isInteger(value.version)&&value.version>0&&text(value.name)&&text(value.rationale)&&text(value.approved_by)&&time(value.created_at)&&validDefinition(value.definition);
function validSnapshot(value:QualitySnapshot,policy:QualityPolicy|null):boolean {
  if(!value||!Array.isArray(value.inputs)||!Array.isArray(value.missing)||value.inputs.length>2||value.missing.length>2)return false;
  if(!policy)return value.score===null&&value.band===null&&!value.inputs.length&&!value.missing.length;
  const ids=[...value.inputs.map(row=>row.source),...value.missing];
  if(ids.length!==2||new Set(ids).size!==2||ids.some(id=>!['quality_trend','test_coverage'].includes(id)))return false;
  for(const row of value.inputs){
    const rule=policy.definition.inputs.find(item=>item.source===row.source);
    if(!rule||!Number.isFinite(row.value)||row.value<0||row.value>100||row.weight!==rule.weight||!time(row.observed_at)||!Number.isFinite(row.normalized))return false;
    const expected=Math.min(100,Math.max(0,(row.value-rule.baseline)/(rule.target-rule.baseline)*100));
    if(Math.abs(row.normalized-expected)>.011)return false;
  }
  if(value.missing.length)return value.score===null&&value.band===null;
  const expected=value.inputs.reduce((sum,row)=>sum+row.normalized*row.weight/100,0);
  if(typeof value.score!=='number'||!Number.isFinite(value.score)||Math.abs(value.score-expected)>.011)return false;
  return value.band===(value.score<=policy.definition.low_max?'low':value.score>=policy.definition.high_min?'high':'medium');
}
const validEvaluation=(value:QualityEvaluation,project:string,workspace:string)=>!!value&&scoped(value,project,workspace)&&text(value.id)
  && validPolicy(value.policy,project,workspace)&&fingerprint(value.source_fingerprint)&&validSnapshot(value.snapshot,value.policy)
  && value.snapshot.score!==null&&text(value.recorded_by)&&time(value.created_at)&&typeof value.stale==='boolean';

export async function getQualityScore(project:string|null,workspace:string|null,signal:AbortSignal):Promise<QualityProject|QualityWorkspace>{
  if(!project&&!workspace)throw new Error('Select an authorized project or workspace.');
  const data=await apiRequest<QualityProject|QualityWorkspace>(`/${project?'projects/'+encodeURIComponent(project):'workspaces/'+encodeURIComponent(workspace!)}/quality-score`,{signal});
  if(!scoped(data,project,workspace)||typeof data.limit!=='string'||typeof data.can_manage!=='boolean')throw new Error('Quality evidence did not match this scope.');
  if(!project){if(data.can_manage!==false||!text((data as QualityWorkspace).reason))throw new Error('Workspace quality evidence is invalid.');return data;}
  const row=data as QualityProject;
  if(row.policy!==null&&!validPolicy(row.policy,project,row.workspace_id)||!validSnapshot(row.preview,row.policy)
    || row.source_fingerprint!==null&&!fingerprint(row.source_fingerprint)||row.reason!==null&&typeof row.reason!=='string'
    || row.latest!==null&&!validEvaluation(row.latest,project,row.workspace_id)
    || row.latest&&!row.latest.stale&&(!row.policy||row.latest.policy.id!==row.policy.id||row.latest.source_fingerprint!==row.source_fingerprint||row.preview.score===null
      ||row.latest.snapshot.score!==row.preview.score||row.latest.snapshot.band!==row.preview.band
      ||row.latest.snapshot.inputs.some(saved=>{const observed=row.preview.inputs.find(item=>item.source===saved.source);return !observed||saved.value!==observed.value||saved.weight!==observed.weight||saved.normalized!==observed.normalized||saved.observed_at!==observed.observed_at;})))
    throw new Error('Quality evidence did not match this project or policy.');
  return row;
}
export async function saveQualityPolicy(project:string,workspace:string,version:number,name:string,rationale:string,definition:QualityDefinition){
  const data=await apiRequest<Scope&{policy:QualityPolicy}>(`/projects/${encodeURIComponent(project)}/quality-score/policies`,{method:'POST',body:JSON.stringify({expected_version:version,name,rationale,definition})});
  if(!scoped(data,project,workspace)||!validPolicy(data.policy,project,workspace)||data.policy.version!==version+1
    || data.policy.definition.inputs.some((row,index)=>{const expected=definition.inputs[index];return !expected||row.source!==expected.source||row.weight!==expected.weight||row.baseline!==expected.baseline||row.target!==expected.target||row.max_age_hours!==expected.max_age_hours;})
    ||data.policy.definition.low_max!==definition.low_max||data.policy.definition.high_min!==definition.high_min)
    throw new Error('The saved policy did not match this project. Refresh to verify its outcome.');
  return data.policy;
}
export async function recordQualityEvaluation(project:string,workspace:string,policy:QualityPolicy,source:string,requestId:string){
  const data=await apiRequest<Scope&{evaluation:QualityEvaluation;replayed:boolean}>(`/projects/${encodeURIComponent(project)}/quality-score/evaluations`,{method:'POST',body:JSON.stringify({request_id:requestId,policy_version:policy.version,source_fingerprint:source})});
  if(!scoped(data,project,workspace)||!validEvaluation(data.evaluation,project,workspace)||data.evaluation.policy.id!==policy.id
    ||data.evaluation.source_fingerprint!==source||typeof data.replayed!=='boolean')throw new Error('The saved evaluation did not match this evidence. Refresh to verify its outcome.');
  return data.evaluation;
}
export async function getQualityHistory(project:string,workspace:string,signal:AbortSignal,before?:string){
  const data=await apiRequest<Scope&{evaluations:QualityEvaluation[];next_cursor:string|null}>(`/projects/${encodeURIComponent(project)}/quality-score/history${before?'?before='+encodeURIComponent(before):''}`,{signal});
  if(!scoped(data,project,workspace)||!Array.isArray(data.evaluations)||data.evaluations.length>50||data.evaluations.some(row=>!validEvaluation(row,project,workspace))
    ||new Set(data.evaluations.map(row=>row.id)).size!==data.evaluations.length||data.next_cursor!==null&&(!text(data.next_cursor)||data.evaluations.at(-1)?.id!==data.next_cursor))
    throw new Error('Quality history did not match this project.');
  return data;
}
