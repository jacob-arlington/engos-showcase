import assert from 'node:assert/strict';
import test from 'node:test';
import {
  GITHUB_PROJECT_SPRINT_MAPPING_KEY,
  emptyGitHubProjectSprintMapping,
  githubProjectFieldsFromMetadata,
  githubProjectSprintMappingError,
  githubProjectSprintMappingFromMetadata,
  githubProjectSprintMappingPayload,
  githubProjectStatusCategory,
  withGitHubProjectStatusCategory,
  withGitHubProjectStatusField,
} from './githubProjectSprintMapping.ts';

const metadata = {
  fields: {
    iteration: [{ id: 'PVTIF_sprint', name: 'Sprint' }],
    single_select: [
      { id: 'PVTSSF_status', name: 'Status', options: [{ id: 'todo', name: 'Todo' }, { id: 'prog', name: 'In Progress' }, { id: 'done', name: 'Done' }] },
      { id: 'PVTSSF_priority', name: 'Priority', options: [{ id: 'p1', name: 'P1' }] },
    ],
    number: [{ id: 'PVTF_points', name: 'Points' }, { bogus: true }],
  },
};

test('reads discovered fields and a saved mapping without inventing values', () => {
  const fields = githubProjectFieldsFromMetadata(metadata);
  assert.deepEqual(fields.number, [{ id: 'PVTF_points', name: 'Points' }]);
  assert.equal(fields.single_select[0].options.length, 3);
  assert.deepEqual(githubProjectSprintMappingFromMetadata({}), emptyGitHubProjectSprintMapping());
  const saved = githubProjectSprintMappingFromMetadata({
    [GITHUB_PROJECT_SPRINT_MAPPING_KEY]: { iteration_field_id: 'PVTIF_sprint', done_option_ids: ['done', 7], estimate_unit: 'Hours' },
  });
  assert.deepEqual(saved.done_option_ids, ['done']);
  assert.equal(saved.estimate_unit, '');
});

test('status options map to exactly one category and reset when the Status field changes', () => {
  let mapping = { ...emptyGitHubProjectSprintMapping(), iteration_field_id: 'PVTIF_sprint' };
  mapping = withGitHubProjectStatusField(mapping, 'PVTSSF_status');
  mapping = withGitHubProjectStatusCategory(mapping, 'done', 'done');
  mapping = withGitHubProjectStatusCategory(mapping, 'prog', 'blocked');
  mapping = withGitHubProjectStatusCategory(mapping, 'prog', 'in_progress');
  assert.equal(githubProjectStatusCategory(mapping, 'prog'), 'in_progress');
  assert.deepEqual(mapping.blocked_option_ids, []);
  assert.equal(githubProjectSprintMappingError(mapping, githubProjectFieldsFromMetadata(metadata), 'EngOS'), null);
  const reset = withGitHubProjectStatusField(mapping, 'PVTSSF_priority');
  assert.deepEqual(reset.done_option_ids, []);
  assert.match(githubProjectSprintMappingError(reset, githubProjectFieldsFromMetadata(metadata), 'EngOS'), /as Done/);
});

test('validation requires iteration, done, and an explicit unit for a mapped estimate field', () => {
  const fields = githubProjectFieldsFromMetadata(metadata);
  assert.match(githubProjectSprintMappingError(emptyGitHubProjectSprintMapping(), fields, 'EngOS'), /Iteration field/);
  assert.match(
    githubProjectSprintMappingError(emptyGitHubProjectSprintMapping(), githubProjectFieldsFromMetadata({ fields: {} }), 'EngOS'),
    /has no Iteration field/,
  );
  const base = {
    ...emptyGitHubProjectSprintMapping(),
    iteration_field_id: 'PVTIF_sprint', status_field_id: 'PVTSSF_status', done_option_ids: ['done'],
  };
  assert.match(githubProjectSprintMappingError({ ...base, estimate_field_id: 'PVTF_points' }, fields, 'EngOS'), /Story Points, Effort, or Size/);
  assert.equal(githubProjectSprintMappingError({ ...base, estimate_field_id: 'PVTF_points', estimate_unit: 'SP' }, fields, 'EngOS'), null);
  assert.match(githubProjectSprintMappingError({ ...base, done_option_ids: ['gone'] }, fields, 'EngOS'), /no longer exist/);
  assert.equal(githubProjectSprintMappingPayload({ ...base, estimate_unit: 'SP' }).estimate_unit, '');
});
