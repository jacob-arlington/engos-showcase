import assert from 'node:assert/strict';
import { test } from 'node:test';
import { boundedTest } from './browser-test-timeout.mjs';

test('each ordinary browser case receives its own timeout and callback', () => {
  const callback = () => {};
  const register = (...args) => args;
  assert.deepEqual(boundedTest(register)('case', callback), ['case', { timeout: 45000 }, callback]);
});
test('explicit shorter case timeout and other Node options are preserved', () => {
  const callback = () => {};
  assert.deepEqual(boundedTest((...args) => args)('case', { timeout: 10000, skip: true }, callback),
    ['case', { timeout: 10000, skip: true }, callback]);
});
test('a caller supplied default still bounds option-form cases', () => {
  const callback = () => {};
  assert.deepEqual(boundedTest((...args) => args, 250)('case', { concurrency: false }, callback),
    ['case', { timeout: 250, concurrency: false }, callback]);
});

test('two CI shards cover all 899 registrations exactly once without weakening timeouts', () => {
  const selected = [];
  for (const index of [1, 2]) {
    const rows = [];
    const register = boundedTest((...args) => rows.push(args), 45000,
      { ENGOS_BROWSER_SHARD_INDEX: String(index), ENGOS_BROWSER_SHARD_COUNT: '2' });
    for (let n = 0; n < 899; n++) register(`case ${n}`, () => {});
    assert.equal(rows.length, index === 1 ? 450 : 449);
    assert.ok(rows.every(row => row[1].timeout === 45000 && typeof row[2] === 'function'));
    selected.push(...rows.map(row => row[0]));
  }
  assert.equal(selected.length, 899);
  assert.equal(new Set(selected).size, 899);
});

test('sharding preserves explicit case options and the callback', () => {
  const callback = () => {}, rows = [];
  const register = boundedTest((...args) => rows.push(args), 45000,
    { ENGOS_BROWSER_SHARD_INDEX: '2', ENGOS_BROWSER_SHARD_COUNT: '2' });
  register('first', callback);
  register('second', { timeout: 10000, concurrency: false }, callback);
  assert.deepEqual(rows, [['second', { timeout: 10000, concurrency: false }, callback]]);
});

test('partial or invalid shard configuration fails before registering any tests', () => {
  for (const [index, count] of [[undefined, '2'], ['1', undefined], ['0', '2'], ['3', '2'],
    ['1', '17'], ['1.5', '2'], ['1', 'bad'], ['', ''], ['01', '2']]) {
    assert.throws(() => boundedTest(() => assert.fail('registered invalid shard'), 45000,
      { ENGOS_BROWSER_SHARD_INDEX: index, ENGOS_BROWSER_SHARD_COUNT: count }), /Browser shards require/);
  }
});
