import { apiRequest } from './client';

export type CIPolicyDefinition = { branch: string; required_workflows: string[]; window_days: number };
export type CIPolicy = { id: string; project_id: string; workspace_id: string; version: number; name: string; rationale: string;
  definition: CIPolicyDefinition; approved_by: string; created_at: string };
export type CIWorkflow = { id: string; name: string; path: string | null; state: string | null };
export type CIPolicyPreview = { counts: { compliant: number; failed: number; missing: number; pending: number }; evaluated: number; since: string };
export type CIPolicyProject = { project_id: string; workspace_id: string; can_manage: boolean; policy: CIPolicy | null;
  workflows: CIWorkflow[]; preview: CIPolicyPreview | null; reason: string | null; limitation: string };

const text = (value: unknown): value is string => typeof value === 'string' && value.trim().length > 0;
const count = (value: unknown) => Number.isInteger(value) && (value as number) >= 0;
const workflowId = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+:[0-9]{1,20}$/;
const validDefinition = (value: CIPolicyDefinition) => !!value && text(value.branch) && Array.isArray(value.required_workflows)
  && value.required_workflows.length > 0 && value.required_workflows.every(item => workflowId.test(item))
  && Number.isInteger(value.window_days) && value.window_days >= 1 && value.window_days <= 90;

export async function getCIPolicy(project: string, signal: AbortSignal): Promise<CIPolicyProject> {
  const data = await apiRequest<CIPolicyProject>(`/projects/${encodeURIComponent(project)}/ci-policy`, { signal });
  if (!data || data.project_id !== project || !text(data.workspace_id) || typeof data.can_manage !== 'boolean'
    || !Array.isArray(data.workflows) || data.workflows.some(row => !row || !workflowId.test(row.id) || !text(row.name))
    || data.policy !== null && (!data.policy || data.policy.project_id !== project || !Number.isInteger(data.policy.version)
      || data.policy.version < 1 || !text(data.policy.name) || !text(data.policy.approved_by) || !validDefinition(data.policy.definition))
    || data.preview !== null && (!data.preview || !count(data.preview.evaluated) || !data.preview.counts
      || !['compliant', 'failed', 'missing', 'pending'].every(key => count(data.preview!.counts[key as keyof CIPolicyPreview['counts']])))
    || data.reason !== null && typeof data.reason !== 'string')
    throw new Error('CI policy evidence did not match this project.');
  return data;
}

export async function saveCIPolicy(project: string, version: number, name: string, rationale: string, definition: CIPolicyDefinition) {
  return apiRequest<{ policy: CIPolicy }>(`/projects/${encodeURIComponent(project)}/ci-policy`, {
    method: 'POST', body: JSON.stringify({ expected_version: version, name, rationale, definition }),
  });
}
