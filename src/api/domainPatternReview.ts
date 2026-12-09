import { apiRequest } from './client';

export interface SavedDomainPattern {
  id: string; project_id: string; requirement_id: string; requirement_title: string;
  acceptance_criterion_id: string; analysis_run_id: string; title: string;
  rule: string; category: string; status: string; stale: boolean; created_at: string;
}
export interface DomainPatternReview {
  project_id: string | null; workspace_id: string; read_only: true; calculated_at: string;
  card: { metric: { value: string }; description: string; details: { label: string; value: string }[]; provenance: { source: string } };
  patterns: SavedDomainPattern[]; total: number | null; next_cursor: string | null;
}
export async function getDomainPatternReview(projectId: string | null, workspaceId: string, after: string | undefined, signal: AbortSignal): Promise<DomainPatternReview> {
  const scope = projectId ? `projects/${encodeURIComponent(projectId)}` : `workspaces/${encodeURIComponent(workspaceId)}`;
  const query = after ? `?${new URLSearchParams({ after })}` : '';
  const value = await apiRequest<DomainPatternReview>(`/${scope}/domain-pattern-review${query}`, { signal, cache: 'no-store' });
  if (value.project_id !== projectId || value.workspace_id !== workspaceId || value.read_only !== true
    || typeof value.card?.metric?.value !== 'string' || !Array.isArray(value.card?.details) || typeof value.card?.provenance?.source !== 'string'
    || !Array.isArray(value.patterns) || value.patterns.some(row => (projectId && row.project_id !== projectId)
      || ['id', 'project_id', 'requirement_id', 'requirement_title', 'acceptance_criterion_id', 'analysis_run_id', 'title', 'rule', 'category', 'status', 'created_at'].some(key => typeof row[key as keyof SavedDomainPattern] !== 'string')
      || !['proposed', 'validated', 'rejected', 'archived'].includes(row.status) || typeof row.stale !== 'boolean')) throw new Error('Domain pattern review did not match the selected scope or saved rule format.');
  return value;
}
