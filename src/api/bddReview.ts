import { apiRequest } from './client';

export interface SavedBDDScenario {
  id: string; project_id: string; requirement_id: string; requirement_title: string;
  acceptance_criterion_id: string; analysis_run_id: string; title: string;
  given: string; when: string; then: string; status: string; stale: boolean; created_at: string;
}
export interface BDDReview {
  project_id: string | null; workspace_id: string; read_only: true; calculated_at: string;
  card: { metric: { value: string }; description: string; details: { label: string; value: string }[]; provenance: { source: string } };
  scenarios: SavedBDDScenario[]; total: number | null; next_cursor: string | null;
}
export async function getBDDReview(projectId: string | null, workspaceId: string, after: string | undefined, signal: AbortSignal): Promise<BDDReview> {
  const scope = projectId ? `projects/${encodeURIComponent(projectId)}` : `workspaces/${encodeURIComponent(workspaceId)}`;
  const query = after ? `?${new URLSearchParams({ after })}` : '';
  const value = await apiRequest<BDDReview>(`/${scope}/bdd-review${query}`, { signal, cache: 'no-store' });
  if (value.project_id !== projectId || value.workspace_id !== workspaceId || value.read_only !== true
    || typeof value.card?.metric?.value !== 'string' || !Array.isArray(value.card?.details) || typeof value.card?.provenance?.source !== 'string'
    || !Array.isArray(value.scenarios) || value.scenarios.some(row => (projectId && row.project_id !== projectId)
      || ['id', 'project_id', 'requirement_id', 'requirement_title', 'acceptance_criterion_id', 'analysis_run_id', 'title', 'given', 'when', 'then', 'status', 'created_at'].some(key => typeof row[key as keyof SavedBDDScenario] !== 'string')
      || typeof row.stale !== 'boolean')) throw new Error('BDD review did not match the selected scope or saved scenario format.');
  return value;
}
