"""Data Integrity reconciles a project's own synced GitHub inventories."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from app.data_integrity import data_integrity_card
from app.project_card_metrics import _metric_value


class DataIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.counter = 0

    def row(self, kind, external_id, payload, created=None):
        self.counter += 1
        created = created or self.now - timedelta(days=2)
        return SimpleNamespace(id=f'r{self.counter}', object_type=kind, external_id=external_id, resource_id='repo', title=str(external_id),
                               payload=payload, source_created_at=created, source_updated_at=self.now - timedelta(minutes=5),
                               ingested_at=self.now - timedelta(minutes=5))

    def rows(self, pr_sha_ok=True, orphan=False, untracked=False):
        sha_a, sha_b = 'a' * 40, 'b' * 40
        runs = [
            self.row('pipeline_run', '1', {'source': 'github_actions', 'status': 'completed', 'conclusion': 'success', 'branch': 'main',
                     'event': 'push', 'workflow_id': '10', 'head_sha': sha_a}, self.now - timedelta(days=3)),
            self.row('pipeline_run', '2', {'source': 'github_actions', 'status': 'completed', 'conclusion': 'success', 'branch': 'main',
                     'event': 'push', 'workflow_id': '99' if orphan else '10', 'head_sha': sha_b if pr_sha_ok else 'c' * 40}),
        ]
        prs = [
            self.row('pull_request', '501', {'source': 'github', 'number': 81, 'merged_at': (self.now - timedelta(days=2)).isoformat(),
                     'base_branch': 'main', 'merge_commit_sha': None if untracked else sha_b}),
            self.row('pull_request', '502', {'source': 'github', 'number': 80, 'merged_at': (self.now - timedelta(days=30)).isoformat(),
                     'base_branch': 'main', 'merge_commit_sha': 'd' * 40}),
            self.row('pull_request', '503', {'source': 'github', 'number': 82, 'merged_at': None, 'base_branch': 'main', 'merge_commit_sha': None}),
        ]
        markers = [
            self.row('github_actions_run_sync', 'acme/engos', {'source': 'github_actions', 'status': 'completed', 'run_ids': ['1', '2'],
                     'run_window_complete': True, 'run_history_complete': True, 'runs_seen': 2, 'provider_total_count': 2}),
            self.row('github_pull_request_sync', 'acme/engos', {'source': 'github', 'status': 'completed', 'pull_request_ids': ['501', '502', '503'],
                     'pull_request_inventory_complete': True}),
            self.row('github_actions_workflow_sync', 'acme/engos', {'source': 'github_actions', 'workflow_inventory_complete': True}),
            self.row('pipeline_definition', 'acme/engos:10', {'source': 'github_actions', 'workflow_id': '10'}),
        ]
        return runs + prs + markers

    def details(self, card):
        return {row['label']: row['value'] for row in card['details']}

    def test_all_checks_pass_on_reconciled_inventories(self):
        card = _metric_value(None, SimpleNamespace(id='p'), 'Data Integrity', self.rows(), [])
        self.assertEqual('4 of 4', card['metric']['value'])
        self.assertEqual('Pass · 1 of 1 merged PRs have a push run on their merge commit',
                         self.details(card)['Every merged PR has a CI run on its merge commit'])
        self.assertIn('engos-data-integrity-v1', card['status_line'])

    def test_missing_ci_and_orphan_runs_are_gaps(self):
        card = data_integrity_card('Data Integrity', self.rows(pr_sha_ok=False, orphan=True), project_id='p')
        self.assertEqual('2 of 4', card['metric']['value'])
        details = self.details(card)
        self.assertEqual('Gap · 0 of 1 merged PRs have a push run on their merge commit; missing: #81', details['Every merged PR has a CI run on its merge commit'])
        self.assertTrue(details['Every run belongs to a synced workflow'].startswith('Gap · 1 workflow id(s)'))

    def test_untracked_merges_are_not_counted_as_passing(self):
        card = data_integrity_card('Data Integrity', self.rows(untracked=True), project_id='p')
        self.assertEqual('3 of 3', card['metric']['value'])
        self.assertTrue(self.details(card)['Every merged PR has a CI run on its merge commit'].startswith('Not run ·'))

    def test_without_github_data_or_project_it_is_na(self):
        self.assertEqual('N/A', data_integrity_card('Data Integrity', [], project_id='p')['metric']['value'])
        self.assertEqual('N/A', data_integrity_card('Data Integrity', self.rows(), workspace_id='w')['metric']['value'])


if __name__ == '__main__':
    unittest.main()
