import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.project_card_metrics import _metric_value


class PipelineRunScopeTests(unittest.TestCase):
    def github_rows(self, resource, observed, total):
        now = datetime(2026, 11, 15, tzinfo=timezone.utc)
        ids = [f'{resource}-{index}' for index in range(observed)]
        marker = SimpleNamespace(object_type='github_actions_run_sync', external_id=resource,
            resource_id=resource, source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions', 'status': 'completed', 'run_ids': ids,
                     'run_window_complete': True, 'run_history_complete': observed == total,
                     'runs_seen': observed, 'provider_total_count': total})
        runs = [SimpleNamespace(object_type='pipeline_run', external_id=run_id, resource_id=resource,
                title='CI', source_updated_at=now,
                payload={'source': 'github_actions', 'status': 'completed', 'conclusion': 'success', 'event': 'push'})
                for run_id in ids]
        return [marker, *runs]

    def test_truncated_github_history_is_labeled_as_bounded(self):
        rows = self.github_rows('repo', 100, 435)
        for title in ('CI Pipeline Status', 'Pipeline Status', 'Pipeline Runs'):
            with self.subTest(title=title):
                result = _metric_value(None, SimpleNamespace(id='project'), title, rows)
                self.assertEqual('100', result['metric']['value'])
                self.assertEqual('observed pipeline runs', result['metric']['label'])
                self.assertIn('100 of 435', result['description'])
                self.assertIn({'label': 'GitHub workflow runs observed / provider total', 'value': '100 / 435'}, result['details'])

    def test_multiple_repositories_report_github_scope_without_counting_other_providers(self):
        rows = self.github_rows('first', 100, 435) + self.github_rows('second', 2, 2)
        result = _metric_value(None, SimpleNamespace(id='project'), 'Pipeline Status', rows)
        self.assertEqual('102', result['metric']['value'])
        self.assertIn('102 of 437', result['description'])
        self.assertIn({'label': 'GitHub workflow runs observed / provider total', 'value': '102 / 437'}, result['details'])

    def test_mixed_azure_and_github_keeps_provider_totals_separate(self):
        rows = self.github_rows('repo', 100, 435)
        now = datetime(2026, 11, 15, tzinfo=timezone.utc)
        rows.extend([
            SimpleNamespace(object_type='azure_pipeline_sync', external_id='ado', resource_id='ado', source_updated_at=now,
                            payload={'source': 'azure_pipelines', 'status': 'completed', 'build_ids': ['201'],
                                     'build_inventory_complete': True}),
            SimpleNamespace(object_type='pipeline_run', external_id='201', resource_id='ado', title='Azure CI',
                            source_updated_at=now, payload={'source': 'azure_pipelines', 'status': 'completed', 'result': 'succeeded'}),
        ])
        result = _metric_value(None, SimpleNamespace(id='project'), 'Pipeline Status', rows)
        self.assertEqual('101', result['metric']['value'])
        self.assertIn('100 of 435', result['description'])
        self.assertIn({'label': 'GitHub workflow runs observed / provider total', 'value': '100 / 435'}, result['details'])

    def test_active_count_discloses_the_bounded_window(self):
        rows = self.github_rows('repo', 100, 435)
        rows[-1].payload.update(status='in_progress', conclusion=None)
        result = _metric_value(None, SimpleNamespace(id='project'), 'Pipeline Run Status', rows)
        self.assertEqual('1', result['metric']['value'])
        self.assertEqual('observed active pipeline runs', result['metric']['label'])
        self.assertIn('100 of 435', result['description'])
        self.assertIn({'label': 'GitHub workflow runs observed / provider total', 'value': '100 / 435'}, result['details'])

    def test_zero_active_runs_still_discloses_all_selected_github_windows(self):
        rows = self.github_rows('first', 100, 435) + self.github_rows('second', 2, 2)
        result = _metric_value(None, SimpleNamespace(id='project'), 'Pipeline Run Status', rows)
        self.assertEqual('0', result['metric']['value'])
        self.assertEqual('observed active pipeline runs', result['metric']['label'])
        self.assertIn('102 of 437', result['description'])
        self.assertIn({'label': 'GitHub workflow runs observed / provider total', 'value': '102 / 437'}, result['details'])

    def test_complete_github_history_keeps_existing_label(self):
        result = _metric_value(None, SimpleNamespace(id='project'), 'Pipeline Status', self.github_rows('repo', 2, 2))
        self.assertEqual('2', result['metric']['value'])
        self.assertEqual('pipeline runs', result['metric']['label'])

    def test_test_pass_rate_is_distinct_from_pipeline_outcomes_even_with_no_active_runs(self):
        rows = self.github_rows('repo', 2, 2)
        rows[-1].payload['conclusion'] = 'failure'
        with patch('app.project_card_metrics._pipeline_test_quality_rate', return_value='99.95%'):
            for title in ('CI Pipeline Status', 'Pipeline Run Status', 'Pipeline Runs'):
                with self.subTest(title=title):
                    result = _metric_value(None, SimpleNamespace(id='project'), title, rows)
                    details = {item['label']: item['value'] for item in result['details']}
                    self.assertEqual('99.95%', details['Test pass rate (Quality Trends)'])
                    self.assertNotIn('Last pass rate', details)
                    if title == 'Pipeline Run Status':
                        self.assertEqual('0', result['metric']['value'])
                    elif title == 'CI Pipeline Status':
                        self.assertEqual('1', details['Passing runs'])
                        self.assertEqual('1', details['Failed runs'])
                    else:
                        self.assertEqual('2', details['Triggered runs'])
                        self.assertEqual('0', details['Provider-generated runs (trigger unspecified)'])
