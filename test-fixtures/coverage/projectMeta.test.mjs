import assert from 'node:assert/strict';
import { test } from 'node:test';
import { PROJECT_META, PROJECT_KEYS, ALL_PROJECTS_NAME, getProjectKey, buildModuleMap } from '../../src/data/projectMeta.ts';

test('project lookup is exact and never leaks a previous project key', () => {
  assert.equal(ALL_PROJECTS_NAME, 'All Projects');
  assert.equal(PROJECT_KEYS.length, 6);
  for (const key of PROJECT_KEYS) assert.equal(getProjectKey(PROJECT_META[key].name), key);
  for (const name of ['', 'Missing project', 'flowline', 'All Projects']) assert.equal(getProjectKey(name), undefined);
  assert.equal(getProjectKey('FlowLine'), 'flowline');
  assert.equal(getProjectKey('WorkNest'), 'worknest');
  assert.equal(getProjectKey('FlowLine'), 'flowline');
});

test('module routing loads the matching real project cards', async () => {
  // Node requires source extensions; the application bundler supplies them.
  const dir = new URL('../../src/data/qualityCards', import.meta.url).href;
  const map = buildModuleMap(dir, '.ts');
  assert.deepEqual(Object.keys(map), PROJECT_KEYS.map(key => PROJECT_META[key].name));
  for (const key of PROJECT_KEYS) {
    const module = await map[PROJECT_META[key].name]();
    assert.equal(module.default.projectName, PROJECT_META[key].name);
    assert.ok(Array.isArray(module.default.sections));
  }
  assert.equal(map['Missing project'], undefined);
});

test('role-specific routing remains independent of default routing', async () => {
  const dir = new URL('../../src/data/qualityCards', import.meta.url).href;
  const base = buildModuleMap(dir, '.ts');
  const ba = buildModuleMap(dir, '.ba.ts');
  for (const name of Object.keys(base)) {
    const original = await base[name]();
    const variant = await ba[name]();
    assert.equal(variant.default.projectName, name);
    assert.notStrictEqual(variant.default, original.default);
    assert.strictEqual((await base[name]()).default, original.default);
  }
  assert.deepEqual(Object.keys(buildModuleMap(dir)), Object.keys(base));
});
