import { apiRequest } from './client';

export type ReleaseSnapshot = { source_record_id: string; resource_id: string; provider: 'github' | 'jira'; title: string; published_at: string };
export type ReviewOutcome = 'no_follow_up' | 'follow_up';
export type ReleaseCandidate = ReleaseSnapshot & { id: string; fingerprint: string };
export type ReleaseReview = {
  id: string; project_id: string; project_name: string; release: ReleaseSnapshot; source_current: boolean;
  window_start: string; window_end: string; outcome: ReviewOutcome; summary: string; follow_up: string;
  created_by: string | null; created_at: string;
};
export type ReleaseReviewInventory = {
  project_id: string | null; workspace_id: string; can_record: boolean; source: 'persisted_release_retrospectives';
  reviews: ReleaseReview[]; total: number; next_cursor: string | null; releases: ReleaseCandidate[];
  release_total: number; releases_truncated: boolean; source_reason: string | null; calculated_at: string;
};
export type ReleaseReviewInput = {
  source_record_id: string; source_fingerprint: string; request_id: string; window_start: string; window_end: string;
  outcome: ReviewOutcome; summary: string; follow_up: string;
};

export async function getReleaseReviews(projectId: string | null, workspaceId: string | null, signal: AbortSignal, after?: string) {
  if (!projectId && !workspaceId) throw new Error('Select a project or workspace to review releases.');
  const path = projectId ? `/projects/${encodeURIComponent(projectId)}` : `/workspaces/${encodeURIComponent(workspaceId!)}`;
  const result = await apiRequest<ReleaseReviewInventory>(`${path}/release-reviews${after ? `?after=${encodeURIComponent(after)}` : ''}`, { signal });
  const validRelease = (release: ReleaseSnapshot) => release && ['github', 'jira'].includes(release.provider)
    && typeof release.title === 'string' && typeof release.resource_id === 'string' && typeof release.source_record_id === 'string' && Number.isFinite(Date.parse(release.published_at));
  if (!result || result.project_id !== projectId || workspaceId && result.workspace_id !== workspaceId || typeof result.workspace_id !== 'string'
      || result.source !== 'persisted_release_retrospectives' || typeof result.can_record !== 'boolean'
      || !Number.isInteger(result.total) || result.total < 0 || !Array.isArray(result.reviews) || result.reviews.length > 50
      || result.total < result.reviews.length || !Array.isArray(result.releases) || result.releases.length > 100
      || !Number.isInteger(result.release_total) || result.release_total < result.releases.length
      || typeof result.releases_truncated !== 'boolean' || !Number.isFinite(Date.parse(result.calculated_at))
      || result.source_reason !== null && typeof result.source_reason !== 'string'
      || result.next_cursor !== null && typeof result.next_cursor !== 'string'
      || result.reviews.some(row => !row || typeof row.id !== 'string' || typeof row.project_id !== 'string' || typeof row.project_name !== 'string'
        || projectId && row.project_id !== projectId || !validRelease(row.release) || typeof row.source_current !== 'boolean'
        || !['follow_up', 'no_follow_up'].includes(row.outcome) || typeof row.summary !== 'string' || typeof row.follow_up !== 'string'
        || row.created_by !== null && typeof row.created_by !== 'string'
        || !Number.isFinite(Date.parse(row.window_start)) || !Number.isFinite(Date.parse(row.window_end)) || !Number.isFinite(Date.parse(row.created_at)))
      || result.releases.some(row => !validRelease(row) || row.id !== row.source_record_id || typeof row.fingerprint !== 'string' || !/^[a-f0-9]{64}$/.test(row.fingerprint))
      || new Set(result.reviews.map(row => row.id)).size !== result.reviews.length) {
    throw new Error('Release reviews did not match the selected scope or saved review contract.');
  }
  return result;
}

export function recordReleaseReview(projectId: string, payload: ReleaseReviewInput) {
  return apiRequest<{ id: string; project_id: string; workspace_id: string }>(`/projects/${encodeURIComponent(projectId)}/release-reviews`, { method: 'POST', body: JSON.stringify(payload) });
}
