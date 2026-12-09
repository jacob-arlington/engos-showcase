import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from app.artifact_ingestion import parse_evidence
from app.project_card_metrics import _metric_value


class JunitExecutionPerformanceTests(unittest.TestCase):
    def report(self, name, xml, created_at):
        return SimpleNamespace(kind='test_result', artifact_format='junit', file_name=name,
                               created_at=created_at,
                               summary_json=parse_evidence('junit', name, xml)['summary'])

    def test_latest_complete_report_shows_real_case_durations(self):
        report = self.report('timings.xml', b'''<testsuite name="Suite">
            <testcase classname="suite" name="fast" time="0.0002"/>
            <testcase classname="suite" name="medium" time="0.08"/>
            <testcase classname="suite" name="slow" time="1"/>
            </testsuite>''', datetime(2026, 11, 15, tzinfo=timezone.utc))
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', [], [report])
        self.assertEqual('0.4 sec', result['metric']['value'])
        self.assertEqual('avg test-case duration', result['metric']['label'])
        self.assertEqual('uploaded_junit_test_case_durations', result['provenance']['source'])
        self.assertIn({'label': 'P95 test-case duration', 'value': '1.0 sec'}, result['details'])
        self.assertIn({'label': 'Slowest test case', 'value': 'suite.slow · 1.0 sec'}, result['details'])
        self.assertIn('not elapsed suite time', str(result['details']).lower())

    def test_newest_report_missing_timing_cannot_fall_back_to_older_data(self):
        old = self.report('old.xml', b'<testsuite><testcase name="a" time="1"/></testsuite>',
                          datetime(2026, 11, 14, tzinfo=timezone.utc))
        newest = self.report('new.xml', b'<testsuite><testcase name="b"/></testsuite>',
                             datetime(2026, 11, 15, tzinfo=timezone.utc))
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', [], [old, newest])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('duration', result['provenance']['reason'].lower())

    def test_truncated_case_inventory_cannot_produce_a_partial_average(self):
        report = self.report('truncated.xml', b'<testsuite><testcase name="a" time="1"/></testsuite>',
                             datetime(2026, 11, 15, tzinfo=timezone.utc))
        report.summary_json.update(tests=2, test_cases_truncated=1)
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', [], [report])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertIn('complete', result['provenance']['reason'].lower())

    def test_short_positive_duration_does_not_round_to_zero(self):
        report = self.report('fast.xml', b'<testsuite><testcase name="quick" time="0.0002"/></testsuite>',
                             datetime(2026, 11, 15, tzinfo=timezone.utc))
        result = _metric_value(None, SimpleNamespace(id='project'), 'Execution Performance', [], [report])
        self.assertEqual('<1 ms', result['metric']['value'])
        self.assertIn({'label': 'P95 test-case duration', 'value': '<1 ms'}, result['details'])
