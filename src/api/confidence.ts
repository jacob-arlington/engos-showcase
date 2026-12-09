import { apiRequest } from './client';

export const confidenceDimensions = {
  traceability: 'Requirements with structurally valid criterion links',
  criteria: 'Requirements with non-empty acceptance criteria',
  bdd: 'Non-empty criteria with current generated BDD scenarios',
  security: 'Approved security-review coverage (not integrated)',
  compliance: 'Compliance-classification coverage (not integrated)',
} as const;
export type Dimension = keyof typeof confidenceDimensions;
export type RubricWeights = Record<Dimension, number>;
export const emptyWeights = (): RubricWeights => ({ traceability: 0, criteria: 0, bdd: 0, security: 0, compliance: 0 });
type Input = { key: Dimension; label: string; numerator: number | null; denominator: number; percent: number | null; reason: string | null };
type Snapshot = { score: number | null; reason: string | null; inputs: Input[] };
export type ConfidenceRubric = { id: string; project_id: string; workspace_id: string; version: number; name: string; rationale: string; approved_by_name: string; created_at: string; definition: { engine: 'evidence_coverage_v1'; missing_policy: 'require_all_weighted_inputs'; weights: RubricWeights } };
export type ConfidenceEvaluation = { id: string; project_id: string; workspace_id: string; rubric: ConfidenceRubric; source_fingerprint: string; snapshot: Snapshot; stale: boolean; recorded_by_name: string; created_at: string };
type Scope = { project_id: string | null; workspace_id: string; can_manage: boolean; read_only: boolean; limitation: string };
export type ConfidenceData = Scope & { rubric?: ConfidenceRubric | null; source_fingerprint?: string; preview?: Snapshot; latest?: ConfidenceEvaluation | null; reason?: string };
const keys = Object.keys(confidenceDimensions) as Dimension[];
const hash = (value: string) => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const date = (value: string) => typeof value === 'string' && Number.isFinite(Date.parse(value));
const count = (value: number) => Number.isInteger(value) && value >= 0;
const nullableText = (value: string | null) => value === null || typeof value === 'string';
const rubricValid = (row: ConfidenceRubric) => row && typeof row.id === 'string' && typeof row.project_id === 'string' && typeof row.workspace_id === 'string' && Number.isInteger(row.version) && row.version > 0
  && typeof row.name === 'string' && typeof row.rationale === 'string' && typeof row.approved_by_name === 'string' && date(row.created_at)
  && row.definition?.engine === 'evidence_coverage_v1' && row.definition.missing_policy === 'require_all_weighted_inputs'
  && row.definition.weights && keys.every(key => count(row.definition.weights[key]) && row.definition.weights[key] <= 100)
  && Object.keys(row.definition.weights).length === keys.length && Object.values(row.definition.weights).reduce((a,b) => a+b,0) === 100;
function snapshotValid(row: Snapshot, rubric: ConfidenceRubric | null) {
  if (!row || !nullableText(row.reason) || !Array.isArray(row.inputs) || row.inputs.length !== keys.length
    || new Set(row.inputs.map(input => input.key)).size !== keys.length || row.inputs.some(input => !input || !keys.includes(input.key)
      || input.label !== confidenceDimensions[input.key] || !count(input.denominator) || !nullableText(input.reason)
      || (input.numerator !== null && (!count(input.numerator) || input.numerator > input.denominator))
      || (input.percent !== null && (!Number.isFinite(input.percent) || input.numerator === null || input.denominator === 0
        || Math.abs(input.percent - input.numerator*100/input.denominator) > .0001)))) return false;
  const measured = rubric && row.inputs.every(input => rubric.definition.weights[input.key] === 0 || input.percent !== null);
  const weighted = measured ? row.inputs.reduce((sum,input) => sum + Math.round((input.percent ?? 0)*10000)*rubric!.definition.weights[input.key],0) : 0;
  const expected = measured ? Math.floor((weighted+5000)/10000)/100 : null;
  return row.score === expected && (row.score === null ? typeof row.reason === 'string' : row.reason === null);
}
function evaluationValid(row: ConfidenceEvaluation) {
  return row && typeof row.id === 'string' && rubricValid(row.rubric) && row.project_id === row.rubric.project_id && row.workspace_id === row.rubric.workspace_id && hash(row.source_fingerprint)
    && snapshotValid(row.snapshot,row.rubric) && typeof row.stale === 'boolean' && typeof row.recorded_by_name === 'string' && date(row.created_at);
}
function scopeValid(row: Pick<Scope,'project_id'|'workspace_id'>, project: string | null, workspace: string | null) {
  return row && row.project_id === project && typeof row.workspace_id === 'string' && (!workspace || row.workspace_id === workspace);
}
export async function getConfidence(project: string | null, workspace: string | null, signal: AbortSignal) {
  if (!project && !workspace) throw new Error('Select an authorized project or workspace.');
  const data = await apiRequest<ConfidenceData>(`/${project ? 'projects/'+encodeURIComponent(project) : 'workspaces/'+encodeURIComponent(workspace!)}/confidence`,{signal});
  if (!scopeValid(data,project,workspace) || typeof data.can_manage !== 'boolean' || data.read_only !== !data.can_manage || typeof data.limitation !== 'string'
    || (project ? !hash(data.source_fingerprint!) || (data.rubric !== null && (!rubricValid(data.rubric!) || !scopeValid(data.rubric!,project,data.workspace_id)))
      || !snapshotValid(data.preview!,data.rubric!) || (data.latest !== null && (!evaluationValid(data.latest!) || !scopeValid(data.latest!,project,data.workspace_id)
        || !data.latest!.stale && (data.latest!.source_fingerprint !== data.source_fingerprint || data.latest!.rubric.id !== data.rubric?.id)))
      : data.can_manage || typeof data.reason !== 'string' || data.preview !== undefined || data.latest !== undefined)) throw new Error('Confidence evidence did not match the selected scope or rubric format.');
  return data;
}
export async function saveConfidenceRubric(project: string, workspace: string, expected: number, name: string, rationale: string, weights: RubricWeights) {
  const data = await apiRequest<Scope & {rubric: ConfidenceRubric}>(`/projects/${encodeURIComponent(project)}/confidence/rubrics`,{method:'POST',body:JSON.stringify({expected_version:expected,name,rationale,weights})});
  if (!scopeValid(data,project,workspace) || !rubricValid(data.rubric) || !scopeValid(data.rubric,project,workspace) || data.rubric.version !== expected+1
    || keys.some(key => data.rubric.definition.weights[key] !== weights[key])) throw new Error('Saved rubric did not match this project or version. Refresh to verify its outcome.');
  return data.rubric;
}
export async function recordConfidenceEvaluation(project: string, workspace: string, rubric: ConfidenceRubric, fingerprint: string, requestId: string) {
  const data = await apiRequest<Scope & {evaluation: ConfidenceEvaluation}>(`/projects/${encodeURIComponent(project)}/confidence/evaluations`,{method:'POST',body:JSON.stringify({request_id:requestId,rubric_version:rubric.version,source_fingerprint:fingerprint})});
  if (!scopeValid(data,project,workspace) || !evaluationValid(data.evaluation) || !scopeValid(data.evaluation,project,workspace) || data.evaluation.rubric.id !== rubric.id
    || data.evaluation.rubric.version !== rubric.version || data.evaluation.source_fingerprint !== fingerprint) throw new Error('Saved evaluation did not match this evidence. Refresh to verify its outcome.');
  return data.evaluation;
}
export async function getConfidenceHistory(project: string, workspace: string, signal: AbortSignal, before?: string) {
  const data = await apiRequest<Scope & {evaluations: ConfidenceEvaluation[]; next_cursor: string | null}>(`/projects/${encodeURIComponent(project)}/confidence/history${before?'?before='+encodeURIComponent(before):''}`,{signal});
  if (!scopeValid(data,project,workspace) || !Array.isArray(data.evaluations) || data.evaluations.length > 50 || data.evaluations.some(row => !evaluationValid(row) || !scopeValid(row,project,workspace))
    || new Set(data.evaluations.map(row => row.id)).size !== data.evaluations.length || (data.next_cursor !== null && typeof data.next_cursor !== 'string')) throw new Error('Confidence history did not match the selected project or response format.');
  return data;
}
