import { test } from 'node:test';
import assert from 'node:assert/strict';
import { hasValidTestQueue } from './testQueueEvidence.ts';

const item = { id: '7', source_record_id: 'source-7', project_id: 'p1', workspace_id: 'w1', title: 'Case', project: 'Same name', status: 'Design', provider: 'azure_devops', url: null };
const card = { title: 'My Test Queue', metric: { value: '1', label: 'open' }, provenance: { project_id: 'p1', workspace_id: 'w1' }, test_cases: [item] };

test('accepts complete project evidence including project-only selections', () => {
  assert.equal(hasValidTestQueue(card, 'p1', 'w1'), true);
  assert.equal(hasValidTestQueue(card, 'p1', null), true);
  assert.equal(hasValidTestQueue(card, null, null), false);
});

test('rejects foreign, duplicate or incomplete rows', () => {
  assert.equal(hasValidTestQueue({...card, test_cases: [{...item, workspace_id: 'w2'}]}, 'p1', 'w1'), false);
  assert.equal(hasValidTestQueue({...card, test_cases: [{...item, project_id: 'p2'}]}, 'p1', 'w1'), false);
  assert.equal(hasValidTestQueue({...card, test_cases: []}, 'p1', 'w1'), false);
  assert.equal(hasValidTestQueue({...card, metric: {...card.metric, value: '2'}, test_cases: [item,item]}, 'p1', 'w1'), false);
});

test('workspace evidence keeps identically named projects distinct', () => {
  const workspaceCard = {...card, provenance: {workspace_id: 'w1'}, metric: {...card.metric,value:'2'}, test_cases: [item,{...item, source_record_id:'source-8',project_id:'p2'}]};
  assert.equal(hasValidTestQueue(workspaceCard, null, 'w1'), true);
  assert.equal(hasValidTestQueue(workspaceCard, null, 'w2'), false);
});
