"""Observability cards read only complete, fresh hourly 7-day Prometheus series."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from app.integration_ingestion import _record
from app.observability_trends import TREND_STEP_SECONDS, TREND_WINDOW_SECONDS, trend_records
from app.project_card_metrics import _metric_value


def matrix(metric_values):
    return {'status': 'success', 'data': {'resultType': 'matrix', 'result': [
        {'metric': {'service': 'engos-api'}, 'values': values} for values in metric_values]}}


class ObservabilityTrendTests(unittest.TestCase):
    def setUp(self):
        self.end = int(datetime.now(timezone.utc).timestamp() // TREND_STEP_SECONDS * TREND_STEP_SECONDS)
        self.start = self.end - TREND_WINDOW_SECONDS
        self.stamps = list(range(self.start, self.end + 1, TREND_STEP_SECONDS))
        self.rows = []

    def add(self, resource_id, metric, value_at, response=None):
        values = [[stamp, str(value_at(stamp))] for stamp in self.stamps]
        for record in trend_records(_record, resource_id, metric, response or matrix([values]), self.start, self.end):
            self.rows.append(SimpleNamespace(id=f'{resource_id}:{record.external_id}', object_type=record.object_type, external_id=record.external_id,
                resource_id=resource_id, title=record.title, payload=record.payload, source_updated_at=record.source_updated_at))

    def card(self, title):
        return _metric_value(None, SimpleNamespace(id='p'), title, self.rows, [])

    def recent(self, stamp):
        return stamp > self.end - 24 * 3600

    def test_trend_and_anomaly_use_last_day_against_prior_six(self):
        self.add('r1', 'engos_api_requests_per_second', lambda stamp: 2.0 if self.recent(stamp) else 1.0 + (stamp % 7200) / 72000)
        trend = self.card('Trend Analysis')
        self.assertTrue(trend['metric']['value'].startswith('+'), trend)
        self.assertEqual('Largest change: engos_api_requests_per_second', trend['status_line'])
        anomaly = self.card('Anomaly Detection')
        self.assertEqual(str(len([s for s in self.stamps if self.recent(s)])), anomaly['metric']['value'])

    def test_scalability_reports_peak_and_latency_in_the_same_hour(self):
        peak = self.stamps[50]
        self.add('r1', 'engos_api_requests_per_second', lambda stamp: 9.0 if stamp == peak else 1.0)
        self.add('r2', 'engos_api_request_duration_p95_seconds', lambda stamp: 0.4 if stamp == peak else 0.1)
        card = self.card('Scalability Insights')
        self.assertEqual('9/s', card['metric']['value'])
        self.assertIn({'label': 'engos_api_request_duration_p95_seconds at peak', 'value': '400 ms (typical 100 ms)'}, card['details'])

    def test_downtime_and_release_quality_correlate_with_releases(self):
        release_at = self.stamps[100]
        self.rows.append(SimpleNamespace(id='rel', object_type='release', external_id='1', resource_id='repo', title='v1',
            payload={'source': 'github', 'draft': False, 'tag_name': 'v1.0.0', 'published_at': datetime.fromtimestamp(release_at, tz=timezone.utc).isoformat()}))
        self.add('r1', 'engos_api_availability_ratio', lambda stamp: 0.5 if stamp == release_at + 3600 else 1.0)
        self.add('r2', 'engos_api_error_ratio', lambda stamp: 0.05 if stamp >= release_at else 0.01)
        downtime = self.card('Downtime Impact')
        self.assertEqual('1', downtime['metric']['value'])
        self.assertEqual('1 of 1 h followed a release', downtime['status_line'])
        quality = self.card('Release Quality')
        self.assertEqual('1 of 1', quality['metric']['value'])
        self.assertIn({'label': 'v1.0.0', 'value': '5.00% after vs 1.00% before'}, quality['details'])

    def test_scalability_planning_projects_days_to_the_threshold(self):
        day = 86400
        self.add('r1', 'engos_api_capacity_utilization_ratio', lambda stamp: 0.10 + 0.05 * ((stamp - self.start) // day))
        card = self.card('Scalability Planning')
        self.assertEqual('45.0%', card['metric']['value'])
        self.assertTrue(card['status_line'].startswith('At the current trend, peak load reaches 70% in about'), card['status_line'])
        self.assertIn({'label': 'Planning threshold', 'value': '70% of measured capacity'}, card['details'])

    def test_scalability_planning_needs_a_utilization_series(self):
        self.add('r1', 'engos_api_requests_per_second', lambda stamp: 1.0)
        self.assertIn('capacity utilization ratio', self.card('Scalability Planning')['provenance']['reason'])

    def test_incomplete_or_stale_history_is_na(self):
        self.add('r1', 'engos_api_requests_per_second', lambda stamp: 1.0, response={'status': 'error'})
        self.assertEqual('N/A', self.card('Trend Analysis')['metric']['value'])
        self.rows.clear(); self.end -= 6 * 3600; self.start -= 6 * 3600; self.stamps = list(range(self.start, self.end + 1, TREND_STEP_SECONDS))
        self.add('r1', 'engos_api_requests_per_second', lambda stamp: 1.0)
        self.assertIn('older than 3 hours', self.card('Anomaly Detection')['provenance']['reason'])

    def test_workspace_scope_reports_na_without_data(self):
        self.assertEqual('N/A', self.card('Release Quality')['metric']['value'])


if __name__ == '__main__':
    unittest.main()
