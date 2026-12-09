import unittest

import httpx

from app.github_pr_ci import GitHubPullRequestCIError, read_pull_request_ci


class GitHubPullRequestCITests(unittest.TestCase):
    def run_snapshot(self, *, changed=False, truncated=False, denied=False, wrong_sha=False, contradictory=False):
        sha = 'a' * 40
        calls = []

        def handle(request):
            calls.append(request)
            self.assertEqual('api.github.com', request.url.host)
            if '/pulls/7' in request.url.path:
                head = 'b' * 40 if changed and sum('/pulls/7' in r.url.path for r in calls) > 1 else sha
                return httpx.Response(200, json={'number': 7, 'state': 'open', 'head': {'sha': head}, 'base': {'repo': {'full_name': 'example/repo'}}})
            if request.url.path.endswith('/check-runs'):
                if denied:
                    return httpx.Response(403)
                return httpx.Response(200, json={'total_count': 101 if truncated else 1, 'check_runs': [
                    {'name': 'Tests', 'status': 'in_progress' if contradictory else 'completed', 'conclusion': 'success', 'head_sha': 'b' * 40 if wrong_sha else sha},
                ]})
            if request.url.path.endswith('/statuses'):
                return httpx.Response(200, json=[{'context': 'lint', 'state': 'failure'}, {'context': 'lint', 'state': 'success'}])
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            result = read_pull_request_ci(client, 'example/repo', 7, 'secret-test-token')
        self.assertNotIn('secret-test-token', str(result))
        return result, calls

    def test_exact_head_and_latest_status(self):
        result, calls = self.run_snapshot()
        self.assertEqual('a' * 40, result['head_sha'])
        self.assertEqual([{'name': 'Tests', 'status': 'completed', 'conclusion': 'success'}], result['checks'])
        self.assertEqual([{'name': 'lint', 'state': 'failure'}], result['statuses'])
        self.assertIsNone(result['check_reason'])
        self.assertEqual(4, len(calls))

    def test_partial_denied_and_wrong_sha_fail_closed(self):
        for case in ('truncated', 'denied', 'wrong_sha', 'contradictory'):
            with self.subTest(case=case):
                result, _ = self.run_snapshot(**{case: True})
                self.assertEqual([], result['checks'])
                self.assertIsNotNone(result['check_reason'])
                self.assertEqual('failure', result['statuses'][0]['state'])

    def test_head_change_rejects_entire_snapshot(self):
        with self.assertRaisesRegex(GitHubPullRequestCIError, 'head changed'):
            self.run_snapshot(changed=True)

    def test_untrusted_repository_is_rejected_before_network(self):
        with httpx.Client(transport=httpx.MockTransport(lambda request: self.fail('unexpected network'))) as client:
            with self.assertRaises(GitHubPullRequestCIError):
                read_pull_request_ci(client, 'example/repo/../../other', 7, 'token')
