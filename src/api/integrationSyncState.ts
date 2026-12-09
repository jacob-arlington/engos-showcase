const STALE_AFTER_MS = 24 * 60 * 60 * 1000;

export type IntegrationSyncState = {
  label: 'Error' | 'Syncing' | 'Not synced' | 'Stale' | 'Ready' | string;
  tone: 'error' | 'syncing' | 'idle' | 'stale' | 'ready';
  detail: string;
};

export const getIntegrationSyncState = (
  connection: {
    status: string;
    last_error_code?: string | null;
    resources: ReadonlyArray<{ selected: boolean }>;
    latest_sync?: {
      status: string;
      error_code?: string | null;
      completed_at?: string | null;
      records_saved: number;
    } | null;
  },
  now = Date.now(),
): IntegrationSyncState => {
  if (connection.status === 'error') {
    return { label: 'Error', tone: 'error', detail: connection.last_error_code || 'Reconnect and verify access.' };
  }

  const latest = connection.latest_sync;
  const syncStatus = latest?.status.toLocaleLowerCase();
  if (syncStatus === 'queued' || syncStatus === 'running') {
    return { label: 'Syncing', tone: 'syncing', detail: 'EngOS is importing the selected resources.' };
  }

  const selectedCount = connection.resources.filter(resource => resource.selected).length;
  if (selectedCount === 0) {
    return { label: 'Not synced', tone: 'idle', detail: 'No source resources are selected. Choose resources to start an import.' };
  }
  if (!latest) {
    return { label: 'Not synced', tone: 'idle', detail: 'Choose resources to start the first import.' };
  }
  if (syncStatus === 'failed') {
    return { label: 'Error', tone: 'error', detail: latest.error_code || 'The latest import failed.' };
  }
  if (syncStatus === 'completed') {
    const completedAt = latest.completed_at ? Date.parse(latest.completed_at) : NaN;
    if (Number.isFinite(completedAt) && now - completedAt > STALE_AFTER_MS) {
      return { label: 'Stale', tone: 'stale', detail: `Last successful import was ${new Date(completedAt).toLocaleString()}.` };
    }
    const completedLabel = latest.completed_at ? new Date(latest.completed_at).toLocaleString() : 'recently';
    return { label: 'Ready', tone: 'ready', detail: `Last import completed ${completedLabel} - ${latest.records_saved} records saved.` };
  }
  return { label: latest.status.replaceAll('_', ' '), tone: 'idle', detail: 'No completed import is available yet.' };
};
