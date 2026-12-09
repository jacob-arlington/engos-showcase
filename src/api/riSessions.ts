import { apiRequest } from './client';

export interface RISessionSummary {
  id: string;
  title: string;
  workspace_id: string;
  project_id: string;
  project_name: string;
  status: string;
  updated_at: string;
}

export function assertRISessionScope(value: unknown, projectId: string, workspaceId: string): asserts value is RISessionSummary {
  if (!value || typeof value !== 'object' || !('project_id' in value) || value.project_id !== projectId
      || !('workspace_id' in value) || value.workspace_id !== workspaceId) {
    throw new Error('RI session does not belong to the selected project.');
  }
  const row = value as Record<string, unknown>;
  for (const key of ['id', 'title', 'project_name', 'status', 'updated_at']) {
    if (typeof row[key] !== 'string' || !row[key]) throw new Error('Invalid RI session response.');
  }
}

export async function getRISessions(projectId: string, workspaceId: string, selectedId?: string | null): Promise<RISessionSummary[]> {
  const query=new URLSearchParams({project_id:projectId});if(selectedId)query.set('include_session_id',selectedId);
  const result = await apiRequest<unknown>(`/ri/sessions?${query}`);
  if (!Array.isArray(result)) throw new Error('Invalid RI session list.');
  const ids = new Set<string>();
  for (const item of result) {
    assertRISessionScope(item, projectId, workspaceId);
    if (ids.has(item.id)) throw new Error('Invalid RI session list.');
    ids.add(item.id);
  }
  if(selectedId&&!ids.has(selectedId))throw new Error('The selected RI session was not returned for this project.');
  return result;
}

export async function getRISession<T extends RISessionSummary>(sessionId: string, projectId: string, workspaceId: string): Promise<T> {
  const result = await apiRequest<T>(`/ri/sessions/${encodeURIComponent(sessionId)}?project_id=${encodeURIComponent(projectId)}`);
  assertRISessionScope(result, projectId, workspaceId);
  if (result.id !== sessionId) throw new Error('Unexpected RI session response.');
  return result;
}
