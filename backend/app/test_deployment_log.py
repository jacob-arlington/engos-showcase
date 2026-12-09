import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.project_card_metrics import _metric_value


class DeploymentLogTests(unittest.TestCase):
    def test_history_is_bounded_ordered_and_contains_only_safe_selected_fields(self):
        now = datetime(2026, 10, 21, tzinfo=timezone.utc)
        rows = [SimpleNamespace(
            project_id='project-a', resource_id='resource-a', external_id=str(index),
            object_type='argocd_deployment_event', source_updated_at=now + timedelta(minutes=index),
            payload={'source': 'argocd', 'application': 'test-target', 'revision': f'sha-{index}',
                     'credential': 'must-not-appear', 'provider_logs': 'must-not-appear'},
        ) for index in range(55)]
        marker = SimpleNamespace(object_type='argocd_deployment_history_sync', external_id='target',
            payload={'source': 'argocd', 'application': 'test-target', 'inventory_complete': True,
                     'event_ids': [row.external_id for row in rows]})
        result = _metric_value(None, SimpleNamespace(id='project-a', configuration={}), 'Recent Deployments', [marker, *rows])
        history = result['deployment_history']
        self.assertEqual(55, history['total'])
        self.assertTrue(history['truncated'])
        self.assertEqual(50, len(history['entries']))
        self.assertEqual('54', history['entries'][0]['deployment_id'])
        self.assertEqual('5', history['entries'][-1]['deployment_id'])
        self.assertEqual({'project_id', 'resource_id', 'source', 'deployment_id', 'target', 'observed_at', 'revision', 'status'}, set(history['entries'][0]))
        self.assertNotIn('must-not-appear', str(result))
        self.assertIsNone(history['entries'][0]['status'])

    def test_incomplete_inventory_never_returns_old_log_rows(self):
        result = _metric_value(None, SimpleNamespace(id='project-a', configuration={}), 'Recent Deployments', [
            SimpleNamespace(object_type='argocd_deployment_history_sync', external_id='target',
                payload={'source': 'argocd', 'inventory_complete': False, 'event_ids': []})])
        self.assertEqual('N/A', result['metric']['value'])
        self.assertNotIn('deployment_history', result)


if __name__ == '__main__':
    unittest.main()
