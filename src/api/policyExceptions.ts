import { apiRequest } from './client';

export type PolicyOption = { fingerprint: string; policy: { name: string; family: string; source: string; operator: string; threshold: number } };
export type ExceptionState = 'pending' | 'approved' | 'rejected' | 'revoked' | 'expired' | 'policy_changed' | 'authority_unavailable';
export type PolicyException = {
  id: string; project_id: string; workspace_id: string; project_name: string; policy: PolicyOption['policy']; policy_fingerprint: string;
  requested_by: string | null; owner_id: string | null; approver_id: string | null; release_reference: string | null; rationale: string;
  expires_at: string; status: 'pending' | 'approved' | 'rejected' | 'revoked'; effective_status: ExceptionState;
  decision_note: string; decided_at: string | null; revocation_note: string; revoked_by: string | null; revoked_at: string | null;
  created_at: string; can_decide: boolean; can_revoke: boolean;
};
export type ExceptionInventory = {
  project_id: string | null; workspace_id: string; source: 'persisted_gate_policy_exceptions'; can_request: boolean; read_only: boolean;
  policies: PolicyOption[]; members: { id: string; name: string; role: string }[]; reviewer_ids: string[];
  summary: Record<ExceptionState, number>; total: number; next_cursor: string | null; exceptions: PolicyException[]; calculated_at: string;
};
export type ExceptionInput = { request_id: string; policy_fingerprint: string; owner_id: string; approver_id: string; release_reference: string | null; rationale: string; expires_at: string };
const states: ExceptionState[] = ['pending', 'approved', 'rejected', 'revoked', 'expired', 'policy_changed', 'authority_unavailable'];
const date = (value: unknown) => typeof value === 'string' && Number.isFinite(Date.parse(value));
const nullableText = (value: unknown) => value === null || typeof value === 'string';
const validPolicy = (value: PolicyOption['policy']) => value && typeof value.name === 'string' && typeof value.family === 'string'
  && typeof value.source === 'string' && ['at_least', 'at_most'].includes(value.operator) && Number.isFinite(value.threshold);
const validRow = (row: PolicyException, projectId: string | null, workspaceId: string) => row && typeof row.id === 'string'
  && typeof row.project_id === 'string' && (!projectId || row.project_id === projectId) && row.workspace_id === workspaceId
  && typeof row.project_name === 'string' && validPolicy(row.policy) && /^[a-f0-9]{64}$/.test(row.policy_fingerprint)
  && nullableText(row.requested_by) && nullableText(row.owner_id) && nullableText(row.approver_id) && nullableText(row.release_reference)
  && typeof row.rationale === 'string' && date(row.expires_at) && date(row.created_at) && ['pending', 'approved', 'rejected', 'revoked'].includes(row.status)
  && states.includes(row.effective_status) && typeof row.decision_note === 'string' && (row.decided_at === null || date(row.decided_at))
  && typeof row.revocation_note === 'string' && nullableText(row.revoked_by) && (row.revoked_at === null || date(row.revoked_at))
  && typeof row.can_decide === 'boolean' && typeof row.can_revoke === 'boolean';

export async function getPolicyExceptions(projectId: string | null, workspaceId: string | null, signal: AbortSignal, after?: string) {
  if (!projectId && !workspaceId) throw new Error('Select a project or workspace.');
  const path = projectId ? `/projects/${encodeURIComponent(projectId)}` : `/workspaces/${encodeURIComponent(workspaceId!)}`;
  const result = await apiRequest<ExceptionInventory>(`${path}/policy-exceptions${after ? `?after=${encodeURIComponent(after)}` : ''}`, { signal });
  if (!result || result.project_id !== projectId || typeof result.workspace_id !== 'string' || workspaceId && result.workspace_id !== workspaceId
    || result.source !== 'persisted_gate_policy_exceptions' || typeof result.can_request !== 'boolean' || result.read_only !== !projectId
    || !Number.isInteger(result.total) || result.total < 0 || !Array.isArray(result.exceptions) || result.exceptions.length > 50 || result.exceptions.length > result.total
    || !result.summary || states.some(key => !Number.isInteger(result.summary[key]) || result.summary[key] < 0)
    || states.reduce((total, key) => total + result.summary[key], 0) !== result.total
    || !Array.isArray(result.policies) || result.policies.some(item => !item || !validPolicy(item.policy) || !/^[a-f0-9]{64}$/.test(item.fingerprint))
    || !Array.isArray(result.members) || result.members.some(member => !member || typeof member.id !== 'string' || typeof member.name !== 'string' || typeof member.role !== 'string')
    || !Array.isArray(result.reviewer_ids) || result.reviewer_ids.some(id => !result.members.some(member => member.id === id))
    || !nullableText(result.next_cursor) || !date(result.calculated_at)
    || result.exceptions.some(row => !validRow(row, projectId, result.workspace_id))
    || new Set(result.exceptions.map(row => row.id)).size !== result.exceptions.length) throw new Error('Policy exceptions did not match the selected scope or saved record contract.');
  return result;
}

export async function mutatePolicyException(projectId: string, workspaceId: string, operation: string, payload: ExceptionInput | { decision?: 'approved' | 'rejected'; note: string }) {
  const row = await apiRequest<PolicyException>(`/projects/${encodeURIComponent(projectId)}/policy-exceptions${operation}`, { method: 'POST', body: JSON.stringify(payload) });
  if (!validRow(row, projectId, workspaceId)) throw new Error('The saved exception response did not match its original scope. Refresh history before submitting again.');
  return row;
}
