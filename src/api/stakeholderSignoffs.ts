import { apiRequest } from './client';

export type SignoffStatus = 'pending' | 'approved' | 'rejected' | 'withdrawn';
export type StakeholderSignoff = { id: string; project_id: string; requirement_id: string; requirement_title: string;
  stakeholder_user_id: string; stakeholder_name: string; stakeholder_available: boolean; due_on: string; status: SignoffStatus;
  decision_note: string; decided_at: string | null; version: number; created_at: string };
export type SignoffInventory = { project_id: string; workspace_id: string; can_manage: boolean; current_user_id: string; limitation: string;
  summary: { approved: number; pending: number; rejected: number; overdue: number };
  requirements: Array<{ id: string; title: string }>; members: Array<{ id: string; name: string; role: string }>; signoffs: StakeholderSignoff[] };

const text = (value: unknown): value is string => typeof value === 'string' && value.length > 0;
const statuses = ['pending', 'approved', 'rejected', 'withdrawn'];

export async function getSignoffs(project: string, signal: AbortSignal): Promise<SignoffInventory> {
  const data = await apiRequest<SignoffInventory>(`/projects/${encodeURIComponent(project)}/stakeholder-signoffs`, { signal });
  if (!data || data.project_id !== project || !text(data.workspace_id) || typeof data.can_manage !== 'boolean' || !text(data.current_user_id)
    || !Array.isArray(data.requirements) || !Array.isArray(data.members) || !Array.isArray(data.signoffs)
    || data.signoffs.some(row => !row || row.project_id !== project || !text(row.id) || !statuses.includes(row.status)
      || !Number.isInteger(row.version) || row.version < 1 || !Number.isFinite(Date.parse(row.due_on))))
    throw new Error('Stakeholder sign-offs did not match this project.');
  return data;
}

const post = <T,>(path: string, body: unknown) => apiRequest<T>(path, { method: 'POST', body: JSON.stringify(body) });
export const requestSignoff = (project: string, requirement_id: string, stakeholder_user_id: string, due_on: string) =>
  post<StakeholderSignoff>(`/projects/${encodeURIComponent(project)}/stakeholder-signoffs`, { requirement_id, stakeholder_user_id, due_on });
export const decideSignoff = (project: string, row: StakeholderSignoff, decision: 'approved' | 'rejected', note: string) =>
  post<StakeholderSignoff>(`/projects/${encodeURIComponent(project)}/stakeholder-signoffs/${encodeURIComponent(row.id)}/decision`, { decision, note, version: row.version });
export const withdrawSignoff = (project: string, row: StakeholderSignoff) =>
  post<{ id: string }>(`/projects/${encodeURIComponent(project)}/stakeholder-signoffs/${encodeURIComponent(row.id)}/withdraw`, { version: row.version });
