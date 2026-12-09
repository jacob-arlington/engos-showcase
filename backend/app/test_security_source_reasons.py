import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.project_card_metrics import _metric_value


class SecuritySourceReasonTests(unittest.TestCase):
    code_reason = 'GitHub Code Scanning is unavailable; check its read-only permission.'

    def metric(self, dependency_error, dependency_selected=True, code_error=code_reason):
        with patch('app.project_card_metrics._current_github_dependabot_inventory', return_value=([], dependency_error, dependency_selected, 1)), \
             patch('app.project_card_metrics._current_github_security_inventory', return_value=([], code_error, True, 1)):
            return _metric_value(None, SimpleNamespace(id='reason-test'), 'Security Findings', [], [])

    def test_unavailable_selected_sources_preserve_both_failure_reasons(self):
        for reason in ('Dependabot evidence is stale or syncing; wait for the current import.',
                       'Dependabot inventory references missing alerts.', 'Dependabot alerts are unavailable.'):
            with self.subTest(reason=reason):
                card = self.metric(reason)
                self.assertEqual('N/A', card['metric']['value'])
                self.assertIn(reason, card['provenance']['reason'])
                self.assertIn(self.code_reason, card['provenance']['reason'])
                self.assertTrue(card['description'].startswith('Dependabot:'))

    def test_no_selected_dependabot_does_not_invent_an_alternative(self):
        card = self.metric(None, dependency_selected=False)
        self.assertEqual(self.code_reason, card['provenance']['reason'])

    def test_complete_dependabot_zero_still_works_when_code_scanning_unavailable(self):
        card = self.metric(None)
        self.assertEqual('0', card['metric']['value'])
        self.assertEqual('selected_github_dependabot_alerts', card['provenance']['source'])

    def test_complete_code_scanning_zero_is_not_hidden_by_dependabot_failure(self):
        card = self.metric('Dependabot evidence is syncing.', code_error=None)
        self.assertEqual('0', card['metric']['value'])
        self.assertEqual('selected_github_code_scanning_alerts', card['provenance']['source'])
