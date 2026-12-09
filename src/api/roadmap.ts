import { apiRequest } from './client';

export type RoadmapStatus = 'planned' | 'active' | 'completed' | 'cancelled';
export type RoadmapPriority = 'critical' | 'high' | 'medium' | 'low';
export type RoadmapInput = {
  title: string; owner_id: string; strategic_outcome: string; outcome_reference: string;
  priority: RoadmapPriority; position: number; target_start: string; target_end: string; status: RoadmapStatus;
  kind: 'product' | 'digital_transformation'; outcome_metric: string | null; outcome_unit: string | null;
  baseline_value: number | null; target_value: number | null; actual_value: number | null;
};
export type RoadmapInitiative = Omit<RoadmapInput, 'owner_id'> & {
  id: string; project_id: string; project_name: string; workspace_id: string; version: number;
  owner_id: string | null; owner_available: boolean; owner_name: string; created_at: string; updated_at: string;
};
export type RoadmapInventory = {
  project_id: string | null; workspace_id: string; source: 'persisted_product_roadmap'; can_manage: boolean;
  initiatives: RoadmapInitiative[]; total: number; summary: Partial<Record<RoadmapStatus, number>>;
  members: Array<{ id: string; name: string; role: string }>; next_cursor: string | null; calculated_at: string;
};
export type RoadmapHistory = {
  project_id: string; initiative_id: string; next_before_version: number | null;
  revisions: Array<{ version: number; changed_by: string | null; created_at: string; snapshot: Omit<RoadmapInput, 'owner_id'> & { owner_id: string | null } }>;
};

const statuses = ['planned', 'active', 'completed', 'cancelled'];
const validDate = (value: unknown) => typeof value === 'string' && Number.isFinite(Date.parse(value));
const validSnapshot = (row: RoadmapHistory['revisions'][number]['snapshot']) => row
  && typeof row.title === 'string' && (row.owner_id === null || typeof row.owner_id === 'string')
  && typeof row.strategic_outcome === 'string' && typeof row.outcome_reference === 'string'
  && ['critical', 'high', 'medium', 'low'].includes(row.priority) && statuses.includes(row.status)
  && Number.isInteger(row.position) && row.position >= 0 && validDate(row.target_start) && validDate(row.target_end);

export async function getRoadmap(projectId: string | null, workspaceId: string | null, signal: AbortSignal, after?: string) {
  if (!projectId && !workspaceId) throw new Error('Select a project or workspace to view its roadmap.');
  const path = projectId ? `/projects/${encodeURIComponent(projectId)}` : `/workspaces/${encodeURIComponent(workspaceId!)}`;
  const data = await apiRequest<RoadmapInventory>(`${path}/roadmap${after ? `?after=${encodeURIComponent(after)}` : ''}`, { signal });
  if (!data || data.project_id !== projectId || typeof data.workspace_id !== 'string' || workspaceId && data.workspace_id !== workspaceId
      || data.source !== 'persisted_product_roadmap' || typeof data.can_manage !== 'boolean' || !Number.isInteger(data.total) || data.total < 0
      || !Array.isArray(data.initiatives) || data.initiatives.length > 50 || data.total < data.initiatives.length
      || !Array.isArray(data.members) || data.members.some(member => !member || typeof member.id !== 'string' || typeof member.name !== 'string' || typeof member.role !== 'string')
      || !data.summary || Object.entries(data.summary).some(([status, value]) => !statuses.includes(status) || !Number.isInteger(value) || value < 0)
      || Object.values(data.summary).reduce((sum, count) => sum + (count ?? 0), 0) !== data.total
      || data.next_cursor !== null && typeof data.next_cursor !== 'string' || !validDate(data.calculated_at)
      || new Set(data.initiatives.map(row => row.id)).size !== data.initiatives.length
      || data.initiatives.some(row => !validSnapshot(row) || typeof row.id !== 'string' || typeof row.project_name !== 'string'
        || typeof row.project_id !== 'string' || projectId && row.project_id !== projectId || row.workspace_id !== data.workspace_id
        || !Number.isInteger(row.version) || row.version < 1 || typeof row.owner_available !== 'boolean' || typeof row.owner_name !== 'string' || !validDate(row.created_at) || !validDate(row.updated_at))) {
    throw new Error('Roadmap data did not match the selected scope or planning-record contract.');
  }
  return data;
}

export async function getRoadmapHistory(projectId: string, id: string, signal: AbortSignal, before?: number) {
  const data = await apiRequest<RoadmapHistory>(`/projects/${encodeURIComponent(projectId)}/roadmap/${encodeURIComponent(id)}/history${before ? `?before_version=${before}` : ''}`, { signal });
  if (!data || data.project_id !== projectId || data.initiative_id !== id || !Array.isArray(data.revisions) || data.revisions.length > 50
      || data.revisions.some(row => !Number.isInteger(row.version) || row.version < 1 || !validSnapshot(row.snapshot) || !validDate(row.created_at))
      || data.next_before_version !== null && (!Number.isInteger(data.next_before_version) || data.next_before_version < 1)) {
    throw new Error('Roadmap history did not match this initiative and project.');
  }
  return data;
}

export function saveRoadmap(projectId: string, payload: RoadmapInput, target: { id: string; version: number } | null, requestId: string) {
  return apiRequest<RoadmapInitiative>(`/projects/${encodeURIComponent(projectId)}/roadmap${target ? `/${encodeURIComponent(target.id)}` : ''}`, {
    method: target ? 'PUT' : 'POST', body: JSON.stringify({ ...payload, ...(target ? { version: target.version } : { request_id: requestId }) }),
  });
}
