import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from app.integration_ingestion import fetch_selected_records
from app.project_card_metrics import _metric_value


class AzureFlakyEvidenceTests(unittest.TestCase):
    def fetch_run(self, stats):
        def respond(request):
            path = request.url.path.lower()
            if path.endswith('/_apis/build/definitions') or path.endswith('/_apis/build/builds'):
                return httpx.Response(200, json={'count': 0, 'value': []})
            if path.endswith('/_apis/test/runs'):
                return httpx.Response(200, json={'count': 1, 'value': [{
                    'id': 301, 'name': 'Test run', 'isAutomated': True, 'state': 'Completed',
                    'totalTests': 3, 'passedTests': 2, 'unanalyzedTests': 1,
                    'startedDate': '2026-11-14T09:00:00Z', 'completedDate': '2026-11-14T09:05:00Z',
                    'runStatistics': stats,
                }]})
            if path.endswith('/_apis/test/runs/301/results'):
                return httpx.Response(200, json={'count': 3, 'value': [
                    {'id': i, 'outcome': 'Passed', 'state': 'Completed'} for i in range(1, 4)
                ]})
            raise AssertionError(f'Unexpected request: {path}')

        resource = SimpleNamespace(id='resource', resource_type='ado_project',
                                   external_id='58be0c5d-1252-4a62-86e7-a625db4e5082',
                                   name='Test', url=None, metadata_json={})
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch('app.integration_ingestion.httpx.Client', return_value=client):
            records = fetch_selected_records(SimpleNamespace(provider='azure_pipelines'), [resource],
                                             {'organization_url': 'https://dev.azure.com/test',
                                              'personal_access_token': 'test-only'})[resource.id]
        run = next(row for row in records if row.object_type == 'test_result')
        # The importer returns records before persistence; attach the resource identity normally
        # assigned by the sync before passing them to the project card calculation.
        rows = [SimpleNamespace(object_type=row.object_type, external_id=row.external_id,
                                resource_id=resource.id, payload=row.payload, title=row.title,
                                source_updated_at=datetime(2026, 11, 14, 9, 5, tzinfo=timezone.utc),
                                source_created_at=datetime(2026, 11, 14, 9, 0, tzinfo=timezone.utc))
                for row in records]
        result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', rows)
        return run.payload, result

    def test_complete_statistics_count_and_zero(self):
        for stats, expected in [([{'count': 2}, {'count': 1, 'resultMetadata': 'flaky'}], 1),
                                ([{'count': 3}], 0)]:
            with self.subTest(stats=stats):
                payload, card = self.fetch_run(stats)
                self.assertTrue(payload['flaky_metadata_available'])
                self.assertEqual(expected, payload['explicit_flaky_count'])
                self.assertEqual(str(expected), card['metric']['value'])

    def test_malformed_statistics_do_not_claim_zero_or_partial_count(self):
        for stats in [[{'count': 2}, {'resultMetadata': 'flaky'}],
                      [{'count': 3}, None],
                      [{'count': 3}, {'count': -1, 'resultMetadata': 'flaky'}],
                      [{'count': 4, 'resultMetadata': 'flaky'}],
                      [{'count': 2, 'resultMetadata': 'flaky'}, {'count': 2, 'resultMetadata': 'flaky'}],
                      [{'count': 1, 'resultMetadata': {'unexpected': True}}],
                      [{'count': 1, 'resultMetadata': 'unrecognized'}],
                      [{'count': True}], [], None]:
            with self.subTest(stats=stats):
                payload, card = self.fetch_run(stats)
                self.assertFalse(payload['flaky_metadata_available'])
                self.assertIsNone(payload['explicit_flaky_count'])
                self.assertEqual('N/A', card['metric']['value'])

    def test_prevalidation_import_requires_resync(self):
        old_run = SimpleNamespace(
            object_type='test_result', external_id='legacy', resource_id='resource', title='Legacy run',
            source_updated_at=datetime(2026, 11, 14, 9, 5, tzinfo=timezone.utc),
            payload={'source': 'azure_pipelines', 'state': 'completed', 'automated': True,
                     'flaky_metadata_available': True, 'explicit_flaky_count': 0},
        )
        marker = SimpleNamespace(object_type='azure_pipeline_sync', external_id='project', resource_id='resource',
                                 source_updated_at=datetime(2026, 11, 14, 9, 5, tzinfo=timezone.utc),
                                 payload={'source': 'azure_pipelines', 'status': 'completed',
                                          'test_run_inventory_complete': True, 'test_run_inventory_validation_version': 1, 'test_run_ids': ['legacy']})
        result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', [old_run, marker])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('Sync Azure Pipelines again', str(result))

    def test_partial_or_missing_inventory_cannot_claim_latest_run(self):
        run = SimpleNamespace(
            object_type='test_result', external_id='301', resource_id='resource', title='Imported run',
            source_updated_at=datetime(2026, 11, 14, 9, 5, tzinfo=timezone.utc),
            payload={'source': 'azure_pipelines', 'state': 'completed', 'automated': True,
                     'flaky_metadata_available': True, 'flaky_statistics_validation_version': 1,
                     'explicit_flaky_count': 1},
        )
        marker = SimpleNamespace(object_type='azure_pipeline_sync', external_id='project', resource_id='resource',
                                 source_updated_at=datetime(2026, 11, 14, 9, 6, tzinfo=timezone.utc),
                                 payload={'source': 'azure_pipelines', 'status': 'completed',
                                          'test_run_inventory_complete': False, 'test_run_inventory_validation_version': 1, 'test_run_ids': ['301']})
        for rows in ([run, marker], [run], [marker]):
            with self.subTest(rows=rows):
                result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', rows)
                self.assertEqual('N/A', result['metric']['value'])
                self.assertIn('inventory', result['provenance']['reason'].casefold())

    def test_old_or_incomplete_inventory_does_not_feed_other_execution_cards(self):
        run = SimpleNamespace(object_type='test_result', external_id='301', resource_id='resource', title='Run',
                              source_updated_at=datetime(2026, 11, 14, 9, 5, tzinfo=timezone.utc),
                              payload={'source': 'azure_pipelines', 'state': 'completed', 'automated': True,
                                       'summary_complete': True, 'tests': 2, 'passed': 2, 'duration_seconds': 10})
        marker = SimpleNamespace(object_type='azure_pipeline_sync', external_id='project', resource_id='resource',
                                 source_updated_at=datetime(2026, 11, 14, 9, 6, tzinfo=timezone.utc),
                                 payload={'source': 'azure_pipelines', 'status': 'completed',
                                          'test_run_inventory_complete': True, 'test_run_ids': ['301']})
        for state in ('legacy', 'incomplete'):
            if state == 'incomplete':
                marker.payload.update(test_run_inventory_validation_version=1, test_run_inventory_complete=False)
            for title in ('Flaky Test Register', 'Automated Execution', 'Quality Trends', 'Execution Performance'):
                with self.subTest(state=state, title=title):
                    result = _metric_value(None, SimpleNamespace(id='project'), title, [run, marker])
                    self.assertEqual('N/A', result['metric']['value'])
                    self.assertIn('inventory', result['provenance']['reason'].casefold())

    def test_latest_inventory_requires_all_listed_runs_and_ignores_older_partial_marker(self):
        timestamp = datetime(2026, 11, 14, 9, 5, tzinfo=timezone.utc)
        run = SimpleNamespace(
            object_type='test_result', external_id='301', resource_id='resource', title='Imported run',
            source_updated_at=timestamp,
            payload={'source': 'azure_pipelines', 'state': 'completed', 'automated': True,
                     'flaky_metadata_available': True, 'flaky_statistics_validation_version': 1,
                     'explicit_flaky_count': 1},
        )
        old = SimpleNamespace(object_type='azure_pipeline_sync', external_id='old', resource_id='resource',
                              source_updated_at=timestamp,
                              payload={'source': 'azure_pipelines', 'status': 'completed',
                                       'test_run_inventory_complete': False, 'test_run_inventory_validation_version': 1, 'test_run_ids': []})
        current = SimpleNamespace(object_type='azure_pipeline_sync', external_id='current', resource_id='resource',
                                  source_updated_at=datetime(2026, 11, 14, 9, 6, tzinfo=timezone.utc),
                                  payload={'source': 'azure_pipelines', 'status': 'completed',
                                           'test_run_inventory_complete': True, 'test_run_inventory_validation_version': 1, 'test_run_ids': ['301']})
        result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', [old, current, run])
        self.assertEqual('1', result['metric']['value'])
        current.payload['test_run_ids'].append('missing-run')
        result = _metric_value(None, SimpleNamespace(id='project'), 'Flaky Test Register', [old, current, run])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('missing imported runs', result['provenance']['reason'])

    def test_complete_per_test_results_and_inventory_markers_survive_resource_limit(self):
        def respond(request):
            path = request.url.path.lower()
            if path.endswith('/_apis/build/definitions'):
                return httpx.Response(200, json={'count': 1, 'value': [{'id': 42, 'name': 'CI', 'revision': 1}]})
            if path.endswith('/_apis/build/builds/201/artifacts'):
                return httpx.Response(200, json=[{'id': 31, 'name': 'drop', 'resource': {'type': 'Container'}}])
            if path.endswith('/_apis/build/builds'):
                return httpx.Response(200, json={'count': 1, 'value': [{'id': 201, 'status': 'completed',
                    'result': 'succeeded', 'definition': {'id': 42}, 'finishTime': '2026-11-14T09:00:00Z'}]})
            if path.endswith('/_apis/test/runs'):
                if int(request.url.params['$skip']) > 0:
                    return httpx.Response(200, json={'count': 0, 'value': []})
                return httpx.Response(200, json={'count': 1, 'value': [{'id': 301, 'isAutomated': True,
                    'state': 'Completed', 'totalTests': 3, 'passedTests': 3, 'unanalyzedTests': 0,
                    'completedDate': '2026-11-14T09:05:00Z', 'build': {'id': 201},
                    'runStatistics': [{'count': 3}]}]})
            if path.endswith('/_apis/test/runs/301/results'):
                offset, size = int(request.url.params['$skip']), int(request.url.params['$top'])
                results = [{'id': i, 'outcome': 'Passed', 'state': 'Completed',
                            'testCaseTitle': f'Test {i}'} for i in range(1, 4)][offset:offset + size]
                return httpx.Response(200, json={'count': len(results), 'value': results})
            raise AssertionError(f'Unexpected request: {path}')

        resource = SimpleNamespace(id='resource', resource_type='ado_project',
                                   external_id='58be0c5d-1252-4a62-86e7-a625db4e5082',
                                   name='Test', url=None, metadata_json={})
        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch('app.integration_ingestion.httpx.Client', return_value=client), \
             patch('app.integration_ingestion.MAX_RECORDS_PER_RESOURCE', 1), \
             patch('app.integration_ingestion.MAX_AZURE_PIPELINE_TEST_RUNS', 1), \
             patch('app.integration_ingestion.MAX_AZURE_PIPELINE_DEFINITIONS', 1), \
             patch('app.integration_ingestion.MAX_PIPELINE_ARTIFACTS_PER_RESOURCE', 1), \
             patch('app.integration_ingestion.MAX_AZURE_TEST_CASE_RESULTS_PER_PROJECT', 3), \
             patch('app.integration_ingestion.AZURE_TEST_CASE_RESULTS_PER_PAGE', 2):
            records = fetch_selected_records(SimpleNamespace(provider='azure_pipelines'), [resource],
                                             {'organization_url': 'https://dev.azure.com/test',
                                              'personal_access_token': 'test-only'})[resource.id]
        self.assertEqual(3, sum(row.object_type == 'test_case_result' for row in records))
        self.assertEqual(1, sum(row.object_type == 'azure_pipeline_test_case_result_sync' for row in records))
        self.assertEqual(1, sum(row.object_type == 'azure_pipeline_sync' for row in records))
        case_marker = next(row for row in records if row.object_type == 'azure_pipeline_test_case_result_sync')
        run_marker = next(row for row in records if row.object_type == 'azure_pipeline_sync')
        self.assertTrue(case_marker.payload['test_case_result_inventory_complete'])
        self.assertTrue(run_marker.payload['test_run_inventory_complete'])
        self.assertEqual(3, len(case_marker.payload['test_case_result_ids']))

    def test_test_run_inventory_pages_and_detects_the_cap(self):
        for total, complete, expected_count, offsets, duplicate in [(3, True, 3, [0, 2], False),
                                                                    (4, True, 4, [0, 2, 4], False),
                                                                    (5, False, 4, [0, 2, 4], False),
                                                                    (3, False, 3, [0, 2], True)]:
            with self.subTest(total=total, duplicate=duplicate):
                requested = []
                all_runs = [{'id': 301 + i, 'isAutomated': True, 'state': 'Completed',
                             'totalTests': 0, 'passedTests': 0, 'unanalyzedTests': 0,
                             'completedDate': '2026-11-14T09:05:00Z', 'runStatistics': []}
                            for i in range(total)]
                if duplicate:
                    all_runs[-1]['id'] = all_runs[0]['id']
                def respond(request):
                    path = request.url.path.lower()
                    if path.endswith('/_apis/build/definitions') or path.endswith('/_apis/build/builds'):
                        return httpx.Response(200, json={'count': 0, 'value': []})
                    if path.endswith('/_apis/test/runs'):
                        offset, size = int(request.url.params['$skip']), int(request.url.params['$top'])
                        requested.append(offset)
                        page = all_runs[offset:offset + size]
                        return httpx.Response(200, json={'count': len(page), 'value': page})
                    raise AssertionError(f'Unexpected request: {path}')
                resource = SimpleNamespace(id='resource', resource_type='ado_project',
                                           external_id='58be0c5d-1252-4a62-86e7-a625db4e5082',
                                           name='Test', url=None, metadata_json={})
                client = httpx.Client(transport=httpx.MockTransport(respond))
                with patch('app.integration_ingestion.httpx.Client', return_value=client), \
                     patch('app.integration_ingestion.MAX_RECORDS_PER_RESOURCE', 2), \
                     patch('app.integration_ingestion.MAX_AZURE_PIPELINE_TEST_RUNS', 4), \
                     patch('app.integration_ingestion.MAX_AZURE_TEST_CASE_RESULT_RUNS_PER_PROJECT', 0):
                    records = fetch_selected_records(SimpleNamespace(provider='azure_pipelines'), [resource],
                        {'organization_url': 'https://dev.azure.com/test', 'personal_access_token': 'test-only'})[resource.id]
                marker = next(row for row in records if row.object_type == 'azure_pipeline_sync')
                self.assertEqual(offsets, requested)
                self.assertEqual(complete, marker.payload['test_run_inventory_complete'])
                self.assertEqual(expected_count, len(marker.payload['test_run_ids']))
                self.assertEqual(expected_count, sum(row.object_type == 'test_result' for row in records))


if __name__ == '__main__':
    unittest.main(verbosity=2)
