import assert from 'node:assert/strict';
import test from 'node:test';

import { mapCardDetailRows } from './cardSeedRows.ts';

test('keeps the original card detail labels and row order when no API details exist', () => {
  const cardRows = [
    { label: 'Complexity', value: '2.8' },
    { label: 'Duplication', value: '8.4%' },
  ];

  assert.deepEqual(mapCardDetailRows(cardRows, undefined, 'N/A'), [
    { label: 'Complexity', value: 'N/A' },
    { label: 'Duplication', value: 'N/A' },
  ]);
});

test('uses API values only when the live detail label matches the existing card label', () => {
  const cardRows = [
    { label: 'Complexity', value: '2.8' },
    { label: 'Duplication', value: '8.4%' },
  ];
  const liveDetails = [
    { label: ' complexity ', value: '7' },
    { label: 'Coverage', value: '92%' },
  ];

  assert.deepEqual(mapCardDetailRows(cardRows, liveDetails, 'N/A'), [
    { label: 'Complexity', value: '7' },
    { label: 'Duplication', value: 'N/A' },
  ]);
});

test('shows an API failure value without replacing labels or leaking fixture values', () => {
  assert.deepEqual(mapCardDetailRows([
    { label: 'Complexity', value: '2.8' },
  ], undefined, 'Live metric unavailable'), [
    { label: 'Complexity', value: 'Live metric unavailable' },
  ]);
});
