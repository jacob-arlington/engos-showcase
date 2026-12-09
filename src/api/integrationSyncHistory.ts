import { apiRequest } from './client';

export type IntegrationSyncRun = {
  id: string; provider: string; status: string; records_seen: number; records_saved: number;
  error_code: string | null; started_at: string | null; completed_at: string | null;
};

export async function getIntegrationSyncHistory(projectId: string, signal: AbortSignal): Promise<IntegrationSyncRun[]> {
  const data = await apiRequest<{runs: unknown}>(`/projects/${encodeURIComponent(projectId)}/sync-runs`, {signal});
  if (!Array.isArray(data.runs) || data.runs.length > 100) throw new Error('Sync history is invalid. Refresh and try again.');
  const rows = data.runs as IntegrationSyncRun[];
  const validTime = (value: unknown) => value === null || typeof value === 'string' && Number.isFinite(Date.parse(value));
  if (rows.some(row => !row || typeof row.id !== 'string' || !row.id || typeof row.provider !== 'string' || !row.provider ||
      typeof row.status !== 'string' || !row.status || !Number.isSafeInteger(row.records_seen) || row.records_seen < 0 ||
      !Number.isSafeInteger(row.records_saved) || row.records_saved < 0 || !validTime(row.started_at) || !validTime(row.completed_at) ||
      !(row.error_code === null || typeof row.error_code === 'string' && /^[a-z0-9_]{1,80}$/i.test(row.error_code))) ||
      new Set(rows.map(row=>row.id)).size !== rows.length) throw new Error('Sync history is invalid. Refresh and try again.');
  return rows;
}
