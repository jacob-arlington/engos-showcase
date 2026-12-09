"""Display bounds must not truncate aggregate sync-health calculations."""
import unittest
from types import SimpleNamespace
from app.project_card_metrics import _integration_sync_card


class SyncHealthReportingTests(unittest.TestCase):
    def card(self, statuses, metric='integration_health', scope='project'):
        providers=['github','slack','jira','azure_devops','gitlab_ci','figma','zoom','bamboohr','posthog']
        connections=[SimpleNamespace(id=str(i),provider=providers[i]) for i in range(len(statuses))]
        syncs={str(i):SimpleNamespace(status=status,records_saved=3) for i,status in enumerate(statuses) if status is not None}
        return _integration_sync_card(title='Integration Health',metric_id=metric,formula='latest outcomes',
            source='integration_sync',label='completed latest syncs',scope=scope,scope_id='test-scope',
            connections=connections,latest_syncs=syncs)

    def test_ninth_success_counts_even_when_only_eight_source_rows_are_displayed(self):
        for scope in ['project','workspace']:
            with self.subTest(scope=scope):
                card=self.card(['completed']*9,scope=scope)
                self.assertEqual('9/9',card['metric']['value'])
                self.assertEqual(9,card['provenance']['record_count'])
                self.assertEqual(9,len(card['details']))
                self.assertEqual({'label':'Additional connected sources','value':'1'},card['details'][-1])

    def test_late_success_and_nonterminal_states_do_not_become_false_failures_or_successes(self):
        card=self.card(['failed','queued','running',None,'invalid','failed','queued','running','completed'])
        self.assertEqual('1/9',card['metric']['value'])
        self.assertIn({'label':'Jira Cloud','value':'Running'},card['details'])
        self.assertIn('Never synced',{row['value'] for row in card['details']})
        self.assertEqual('1 of 9 connected sources have a successful latest sync.',card['status_line'])

    def test_connected_source_count_and_status_line_are_consistent(self):
        card=self.card(['completed']*9,metric='connected_integrations')
        self.assertEqual('9',card['metric']['value'])
        self.assertEqual('9 of 9 connected sources have a successful latest sync.',card['status_line'])
