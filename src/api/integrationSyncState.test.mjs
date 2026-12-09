import assert from 'node:assert/strict';
import test from 'node:test';
import { getIntegrationSyncState } from './integrationSyncState.ts';

const connection = (overrides = {}) => ({
  status: 'connected',
  last_error_code: null,
  resources: [{ selected: true }],
  latest_sync: null,
  ...overrides,
});

test('reports queued and running imports consistently, even if selection changed afterward', () => {
  const current = connection({
    resources: [{ selected: false }],
    latest_sync: { status: 'running' },
  });

  assert.equal(getIntegrationSyncState(current).label, 'Syncing');
  assert.equal(getIntegrationSyncState(current).tone, 'syncing');
});

test('reports no selected resources instead of a previously completed import as ready', () => {
  const current = connection({
    resources: [{ selected: false }],
    latest_sync: { status: 'completed', completed_at: new Date().toISOString(), records_saved: 12 },
  });

  assert.equal(getIntegrationSyncState(current).label, 'Not synced');
  assert.match(getIntegrationSyncState(current).detail, /No source resources are selected/);
});

test('uses the same stale threshold for every integration surface', () => {
  const now = Date.parse('2026-10-09T12:00:00.000Z');
  const current = connection({
    latest_sync: { status: 'completed', completed_at: '2026-10-08T11:59:59.000Z', records_saved: 8 },
  });

  assert.equal(getIntegrationSyncState(current, now).label, 'Stale');
  assert.equal(getIntegrationSyncState(current, now).tone, 'stale');
});

test('surfaces the provider error before any previous successful sync', () => {
  const current = connection({
    status: 'error',
    last_error_code: 'token_revoked',
    latest_sync: { status: 'completed', completed_at: new Date().toISOString(), records_saved: 5 },
  });

  assert.deepEqual(getIntegrationSyncState(current), {
    label: 'Error',
    tone: 'error',
    detail: 'token_revoked',
  });
});

test('a fresh account has no readiness or record count inherited from the previous account', () => {
  const now = Date.parse('2026-10-13T08:00:00Z');
  const oldAccount = connection({latest_sync: {status: 'completed', completed_at: '2026-10-13T07:00:00Z', records_saved: 81}});
  assert.equal(getIntegrationSyncState(oldAccount, now).label, 'Ready');
  const newAccount = connection({resources: [{selected: false}]});
  assert.equal(getIntegrationSyncState(newAccount, now).label, 'Not synced');
  assert.doesNotMatch(getIntegrationSyncState(newAccount, now).detail, /81/);
  assert.equal(getIntegrationSyncState(oldAccount, now).label, 'Ready');
});

test('queued, failed and completed imports are honest including an empty successful snapshot', () => {
  for (const status of ['queued', 'running']) {
    assert.equal(getIntegrationSyncState(connection({latest_sync: {status}})).label, 'Syncing');
  }
  assert.deepEqual(getIntegrationSyncState(connection({latest_sync: {status: 'failed', error_code: 'sync_queue_unavailable'}})), {
    label: 'Error', tone: 'error', detail: 'sync_queue_unavailable',
  });
  const empty = getIntegrationSyncState(connection({latest_sync: {status: 'completed', records_saved: 0}}));
  assert.equal(empty.label, 'Ready');
  assert.match(empty.detail, /0 records saved/);
});

test('new selected resources still need an import and an unknown status is not ready', () => {
  assert.match(getIntegrationSyncState(connection()).detail, /first import/);
  assert.deepEqual(getIntegrationSyncState(connection({latest_sync: {status: 'rate_limited'}})), {
    label: 'rate limited', tone: 'idle', detail: 'No completed import is available yet.',
  });
});
