import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.project_card_metrics import _metric_value, _security_compliance_result, _security_compliance_workspace_value


class SecurityComplianceSnapshotTests(unittest.TestCase):
    def test_real_provider_evidence_and_missing_sources_remain_separate(self):
        now = datetime.now(timezone.utc)
        dependabot = SimpleNamespace(object_type='github_dependabot_alert_sync', resource_id='repo', external_id='example/repo',
            source_updated_at=now, ingested_at=now,
            payload={'source': 'github_dependabot', 'status': 'completed', 'alert_ids': [],
                     'alert_inventory_complete': True, 'alerts_seen': 0})
        scan = SimpleNamespace(object_type='sarif_scan', resource_id='repo', external_id='run-1',
            source_created_at=now, source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'run_attempt': '1',
                     'summary': {'findings_total': 25, 'suppressed_findings': 0,
                                 'by_severity': {'critical': 0, 'high': 25, 'medium': 0, 'low': 0}}})
        marker = SimpleNamespace(object_type='github_sarif_sync', resource_id='repo', external_id='example/repo',
            source_updated_at=now, ingested_at=now,
            payload={'source': 'github_actions_sarif', 'status': 'completed', 'scan_ids': ['run-1'],
                     'sarif_inventory_complete': True, 'scans_seen': 1})
        project = SimpleNamespace(id='p', workspace_id='w', configuration={})
        card = _metric_value(None, project, 'Security & Compliance', [dependabot, scan, marker], [])
        details = {d['label']: d['value'] for d in card['details']}
        self.assertEqual({'value': '2/4', 'label': 'evidence categories available'}, card['metric'])
        self.assertEqual('0 open Dependabot alerts', details['Security findings'])
        self.assertEqual('25 findings in latest CI SARIF report', details['Static analysis'])
        self.assertTrue(details['Secret scanning'].startswith('N/A'))
        self.assertTrue(details['Control mappings'].startswith('N/A'))
        self.assertIn('Categories may share evidence', card['description'])
        self.assertIn('not a security or compliance verdict', card['description'])
        marker.payload['sarif_inventory_complete'] = False
        card = _metric_value(None, project, 'Security & Compliance', [dependabot, scan, marker], [])
        self.assertEqual('1/4', card['metric']['value'])
        self.assertIn('Static analysis: unavailable', card['description'])

    def test_no_data_is_na_and_workspace_requires_each_project(self):
        missing = {'metric': {'value': 'N/A'}, 'description': 'No evidence'}
        zero = {'metric': {'value': '0', 'label': 'alerts'}}
        categories = ('Security findings', 'Static analysis', 'Secret scanning', 'Control mappings')
        card = _security_compliance_result('Security & Compliance', '', '',
            {name: [missing] for name in categories}, project_id='p')
        self.assertEqual('N/A', card['metric']['value'])
        self.assertEqual(4, len(card['details']))
        components = {name: [zero, missing] for name in categories}
        components['Security findings'] = [zero, zero]
        card = _security_compliance_result('Security & Compliance', '', '', components, workspace_id='w', project_count=2)
        self.assertEqual('1/4', card['metric']['value'])
        details = {d['label']: d['value'] for d in card['details']}
        self.assertEqual('Available in 2 of 2 projects', details['Security findings'])
        self.assertEqual('Available in 1 of 2 projects', details['Static analysis'])
        self.assertIn('not treated as zero', card['status_line'])

    def test_workspace_reads_each_project_separately_and_preserves_partial_coverage(self):
        projects = [SimpleNamespace(id='p1'), SimpleNamespace(id='p2')]
        db = Mock()
        db.scalars.side_effect = [Mock(all=lambda: projects), Mock(all=lambda: []), Mock(all=lambda: [])]
        def metric(_db, project, title, rows, _evidence):
            self.assertEqual([project.id], rows)
            if title == 'Security Findings' or project.id == 'p1':
                return {'metric': {'value': '0', 'label': 'alerts'}}
            return {'metric': {'value': 'N/A'}, 'description': 'No source'}
        with patch('app.project_card_metrics._live_source_rows', side_effect=lambda _db, project_id: [project_id]), \
             patch('app.project_card_metrics._metric_value', side_effect=metric):
            card = _security_compliance_workspace_value(db, SimpleNamespace(id='w'), 'Security & Compliance', '', '')
        self.assertEqual('1/4', card['metric']['value'])
        self.assertIn({'label': 'Security findings', 'value': 'Available in 2 of 2 projects'}, card['details'])
        self.assertIn({'label': 'Static analysis', 'value': 'Available in 1 of 2 projects'}, card['details'])


if __name__ == '__main__':
    unittest.main()
