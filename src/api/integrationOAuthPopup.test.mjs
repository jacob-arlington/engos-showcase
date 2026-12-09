import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import {
  integrationOAuthChannelName,
  completeGitHubAppPopup,
  parseIntegrationOAuthCallback,
  parseIntegrationOAuthMessage,
} from './integrationOAuthPopup.ts';

const nonce = 'test-attempt-1234567890';
const callback = {
  status: 'connected', provider: 'slack', projectId: 'project-1',
  connectionId: 'connection-1', reason: '', popupNonce: nonce,
};
const message = { type: 'engos:integration-oauth', ...callback };
const bridge = readFileSync(new URL('../../public/integration-oauth-complete.js', import.meta.url), 'utf8');

test('GitHub completion works without an opener and relays only callback metadata', () => {
  const original = globalThis.BroadcastChannel;
  const events = [], timers = [];
  globalThis.BroadcastChannel = class {
    constructor(name) { events.push(['channel', name]); }
    postMessage(data) { events.push(['message', data]); }
    close() { events.push(['channel-close']); }
  };
  try {
    const params = new URLSearchParams({ github_app_status: 'connected', github_app_popup_nonce: nonce,
      github_app_project_id: 'project-1', github_app_connection_id: 'connection-1',
      access_token: 'must-not-be-relayed', code: 'must-not-be-relayed' });
    assert.equal(completeGitHubAppPopup({ location: { hash: `#/dashboard?${params}`, origin: 'https://engos.example' },
      opener: null, setTimeout: (fn, delay) => timers.push({ fn, delay }), close: () => events.push(['window-close']) }), true);
    assert.deepEqual(events[0], ['channel', `engos:github-app-install:${nonce}`]);
    assert.deepEqual(events[1][1], { type: 'engos:github-app-install', status: 'connected', popupNonce: nonce,
      projectId: 'project-1', connectionId: 'connection-1', reason: '' });
    assert.equal(timers[0].delay, 1200); timers[0].fn();
    assert.deepEqual(events.at(-1), ['window-close']);
  } finally { globalThis.BroadcastChannel = original; }
});

test('GitHub completion rejects missing or malformed callback correlation', () => {
  for (const hash of ['#/dashboard', '#/dashboard?github_app_status=unknown',
    '#/dashboard?github_app_status=connected&github_app_popup_nonce=short']) {
    assert.equal(completeGitHubAppPopup({ location: { hash } }), false);
  }
});

test('GitHub completion tolerates unavailable channel and failed opener', () => {
  const original = globalThis.BroadcastChannel;
  globalThis.BroadcastChannel = undefined;
  let timer;
  try {
    assert.equal(completeGitHubAppPopup({ location: { origin: 'https://engos.example',
      hash: `#/dashboard?github_app_status=cancelled&github_app_popup_nonce=${nonce}` },
      opener: { postMessage: () => { throw Error('severed'); } },
      setTimeout: fn => { timer = fn; }, close: () => { throw Error('blocked'); } }), true);
    assert.doesNotThrow(() => timer());
  } finally { globalThis.BroadcastChannel = original; }
});

function runBridge({ status = 'connected', popupNonce = nonce, opener = true, channel = true,
  provider = 'slack', projectId = 'project-1', extra = {} } = {}) {
  const events = [];
  const timers = [];
  const resultText = { textContent: '' };
  const params = new URLSearchParams({
    integration_oauth_status: status,
    integration_oauth_provider: provider,
    integration_oauth_project_id: projectId,
    integration_oauth_connection_id: 'connection-1',
    integration_oauth_nonce: popupNonce,
    ...extra,
  });
  const window = {
    location: { origin: 'https://engos.example', hash: `#/admin/test?${params}` },
    opener: opener ? { closed: false, postMessage: (data, origin) => events.push(['opener', data, origin]) } : null,
    setTimeout: (fn, delay) => timers.push({ fn, delay }),
    close: () => events.push(['close']),
  };
  vm.runInNewContext(bridge, {
    window, URLSearchParams,
    document: { getElementById: () => resultText },
    ...(channel ? { BroadcastChannel: class {
      constructor(name) { events.push(['channel', name]); }
      postMessage(data) { events.push(['broadcast', data]); }
      close() { events.push(['channel-close']); }
    } } : {}),
  });
  return { events, timers, resultText };
}

test('callback metadata is parsed without provider tokens or authorization codes', () => {
  const params = new URLSearchParams({
    integration_oauth_status: 'connected', integration_oauth_provider: 'slack',
    integration_oauth_project_id: 'project-1', integration_oauth_connection_id: 'connection-1',
    integration_oauth_nonce: nonce, access_token: 'must-not-be-relayed', code: 'must-not-be-relayed',
  });
  assert.deepEqual(parseIntegrationOAuthCallback(`#/admin/test?${params}`), callback);
});

test('parent only accepts completion messages matching its active attempt nonce and message type', () => {
  assert.deepEqual(parseIntegrationOAuthMessage(message, nonce), callback);
  assert.equal(parseIntegrationOAuthMessage(message, 'other-attempt'), null);
  assert.equal(parseIntegrationOAuthMessage(message, null), null);
  assert.equal(parseIntegrationOAuthMessage({ ...message, type: 'other-message' }, nonce), null);
  assert.equal(parseIntegrationOAuthMessage({ ...message, status: 'unknown' }, nonce), null);
  assert.equal(parseIntegrationOAuthMessage({ ...message, connectionId: 7 }, nonce), null);
});

test('completion bridge sends the same-origin result and closes without loading or redirecting into EngOS', () => {
  const { events, timers } = runBridge({ extra: { access_token: 'never-share', code: 'never-share' } });
  assert.deepEqual(JSON.parse(JSON.stringify(events.find(item => item[0] === 'opener'))), ['opener', message, 'https://engos.example']);
  assert.equal(events.find(item => item[0] === 'channel')[1], integrationOAuthChannelName(nonce));
  assert.equal(JSON.stringify(events).includes('never-share'), false);
  assert.equal(timers.length, 1);
  timers[0].fn();
  assert.equal(events.at(-1)[0], 'close');
});

test('completion reaches the original window even when Slack removes the opener', () => {
  const { events, timers } = runBridge({ opener: false });
  assert.deepEqual(JSON.parse(JSON.stringify(events.find(item => item[0] === 'broadcast')[1])), message);
  timers[0].fn();
  assert.equal(events.at(-1)[0], 'close');
});

test('cancelled and failed approval also notify the parent and close', () => {
  for (const status of ['cancelled', 'error']) {
    const { events, timers } = runBridge({ status });
    assert.equal(events.find(item => item[0] === 'broadcast')[1].status, status);
    timers[0].fn();
    assert.equal(events.at(-1)[0], 'close');
  }
});

test('unmatched callback does not notify another attempt or close an unrelated user window', () => {
  for (const options of [{ popupNonce: '' }, { popupNonce: '<script>' }, { status: 'unknown' }]) {
    const { events, timers } = runBridge(options);
    assert.deepEqual(events, []);
    assert.deepEqual(timers, []);
  }
});

test('browser without BroadcastChannel retains callback URL long enough for parent polling and still closes', () => {
  const { events, timers } = runBridge({ channel: false });
  assert.equal(events[0][0], 'opener');
  assert.equal(timers[0].delay >= 1200, true);
  timers[0].fn();
  assert.equal(events.at(-1)[0], 'close');
});

test('completion page has no React application mount or dashboard assets', () => {
  const html = readFileSync(new URL('../../public/integration-oauth-complete.html', import.meta.url), 'utf8');
  assert.match(html, /integration-oauth-complete\.js/);
  assert.doesNotMatch(html, /id="root"|src\/main|\/assets\//);
});

test('success, denial and failure preserve provider/project identity for each consent window', () => {
  for (const provider of ['slack', 'jira', 'azure_devops', 'gmail', 'figma', 'gitlab_ci']) {
    for (const status of ['connected', 'cancelled', 'error']) {
      const {events, timers} = runBridge({provider, status, projectId: 'new-project'});
      const received = JSON.parse(JSON.stringify(events.find(event => event[0] === 'broadcast')[1]));
      assert.equal(received.provider, provider);
      assert.equal(received.projectId, 'new-project');
      assert.equal(received.status, status);
      assert.deepEqual(parseIntegrationOAuthMessage(received, nonce), receivedWithoutType(received));
      timers[0].fn();
      assert.equal(events.at(-1)[0], 'close');
    }
  }
});

function receivedWithoutType({type, ...result}) { return result; }

test('late completion from a closed consent window cannot complete the new attempt', () => {
  const previous = runBridge();
  const late = JSON.parse(JSON.stringify(previous.events.find(event => event[0] === 'broadcast')[1]));
  const nextNonce = 'next-attempt-0987654321';
  assert.equal(parseIntegrationOAuthMessage(late, nextNonce), null);
  const next = runBridge({popupNonce: nextNonce, provider: 'jira', projectId: 'next-project'});
  const received = JSON.parse(JSON.stringify(next.events.find(event => event[0] === 'broadcast')[1]));
  assert.equal(parseIntegrationOAuthMessage(received, nextNonce).projectId, 'next-project');
  assert.notEqual(integrationOAuthChannelName(nonce), integrationOAuthChannelName(nextNonce));
});
