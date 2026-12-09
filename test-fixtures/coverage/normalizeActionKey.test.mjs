import assert from 'node:assert/strict';
import { test } from 'node:test';
import { normalizeActionKey } from '../../src/utils/normalizeActionKey.ts';

test('project prefixes normalize without changing unrelated keys', () => {
  assert.equal(normalizeActionKey('fba-conflict-radar--resolve'), 'ba-conflict-radar--resolve-all');
  assert.equal(normalizeActionKey('urba-bdd-review--browse'), 'ba-bdd-scenarios--browse');
  assert.equal(normalizeActionKey('govgrantsba-meeting-intel--analyse'), 'meeting-intel-analyse');
  assert.equal(normalizeActionKey('unknown-action'), 'unknown-action');
});

test('all supported project prefixes preserve canonical handler suffixes', () => {
  for (const prefix of ['fba-', 'seba-', 'urba-', 'sqtpba-', 'govgrantsba-', 'erpba-', 'flowline-',
    'insightedge-engine-', 'sq-talent-portal-', 'worknest-', 'govgrants-portal-', 'erp-upgrade-q2-']) {
    assert.equal(normalizeActionKey(prefix + 'custom-action'), 'ba-custom-action');
  }
});

test('known variants route to exact canonical handlers and stay idempotent', () => {
  const variants = {
    'conflict-radar--resolve': 'ba-conflict-radar--resolve-all',
    'conflict-radar--explore-graph': 'dependency-graph-explore',
    'bdd-review--browse': 'ba-bdd-scenarios--browse',
    'bdd-review--generate': 'ba-bdd-scenarios--generate',
    'compliance-tags--tag-missing': 'ba-compliance-tags--tag-all',
    'domain-rules--browse': 'domain-patterns-browse',
    'domain-rules--validate': 'domain-patterns-validate',
    'meeting-intel--analyse': 'meeting-intel-analyse',
    'meeting-intel--upload': 'meeting-intel-upload',
    'stakeholder-alignment--send-reminder': 'stakeholder-send-reminder',
    'stakeholder-alignment--schedule-review': 'stakeholder-schedule-review',
  };
  for (const [suffix, expected] of Object.entries(variants)) {
    assert.equal(normalizeActionKey('ba-' + suffix), expected);
    assert.equal(normalizeActionKey('flowline-' + suffix), expected);
    assert.equal(normalizeActionKey(expected), expected);
  }
});

test('empty, unknown and non-leading prefixes are not rewritten', () => {
  for (const key of ['', 'unknown-action', 'prefix-fba-bdd-review--browse', 'FBA-custom-action']) {
    assert.equal(normalizeActionKey(key), key);
  }
});
