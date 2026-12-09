import json
import unittest
from app.pull_request_chat import grounded_pull_request


def snapshot(provider='github', main=None, statuses=None, main_total=None, status_total=None):
    main = main if main is not None else []
    statuses = statuses if statuses is not None else []
    meta={'provider':provider,'repository':'example/repo','number':7,'source_sha':'a'*40,'observed_at':'2026-11-15T00:00:00Z',
          'main_kind':'check runs' if provider=='github' else 'policy evaluations',
          'main_total':len(main) if main_total is None else main_total,'main_returned':len(main),
          'statuses_total':len(statuses) if status_total is None else status_total,'statuses_returned':len(statuses)}
    return '\n'.join(['Selected card: CI Gate Status','Selected pull request evidence: '+json.dumps(meta)]
                     +[('PR check runs: ' if provider=='github' else 'PR policy evaluations: ')+json.dumps(row) for row in main]
                     +['PR status: '+json.dumps(row) for row in statuses])


class PullRequestChatTests(unittest.TestCase):
    def test_failed_checks_are_distinct_from_neutral_and_commit_status(self):
        evidence=snapshot(main=[{'name':'backend','status':'completed','conclusion':'failure'},
                                {'name':'pages','status':'completed','conclusion':'neutral'}],
                          statuses=[{'name':'external','state':'error'}])
        answer=grounded_pull_request('Which checks failed?',evidence)
        self.assertIn('backend: completed · failure',answer)
        self.assertIn('external: error',answer)
        self.assertNotIn('pages: completed',answer)
        self.assertIn('not a merge or release authorization',answer)
        follow=grounded_pull_request('Why did those fail?',evidence,'Which checks failed?')
        self.assertIn('does not include failure causes',follow)

    def test_azure_policy_no_records_does_not_prove_pass(self):
        answer=grounded_pull_request('What is the policy status?',snapshot(provider='azure_devops'))
        self.assertIn('Policy evaluations: none reported',answer)
        self.assertIn('last merge source (may lag)',answer)
        self.assertNotIn('passed',answer.casefold())

    def test_azure_status_history_is_not_claimed_current(self):
        evidence=snapshot(provider='azure_devops',statuses=[{'name':'old build','state':'failed'}])
        answer=grounded_pull_request('Which statuses failed?',evidence)
        self.assertIn('old build: failed',answer)
        self.assertIn('earlier iterations or superseded updates',answer)
        self.assertIn('current applicability is not established',answer)

    def test_missing_and_truncated_do_not_become_zero(self):
        evidence=snapshot(main=[{'name':'tests','status':'completed','conclusion':'success'}],main_total=3)
        answer=grounded_pull_request('Which checks failed?',evidence)
        self.assertIn('Only 1 of 3 check runs are included',answer)
        self.assertIn('no failures among the 1 included',answer)
        unknown=evidence.replace('"statuses_total": 0','"statuses_total": null')
        self.assertIn('Commit statuses: unavailable',grounded_pull_request('Which checks failed?',unknown))

    def test_invalid_snapshot_never_generates_a_result(self):
        evidence=snapshot(main=[{'name':'tests','status':'completed','conclusion':'success'}])
        self.assertIn('invalid',grounded_pull_request('What is the CI status?',evidence.replace('"main_returned": 1','"main_returned": 2')))
        self.assertIn('No selected pull-request evidence',grounded_pull_request('What is the CI status?','Selected card: CI Gate Status\nCard value: N/A'))
        self.assertIsNone(grounded_pull_request('Which sprint items are blocked?',evidence))
        self.assertIsNone(grounded_pull_request('How many commits are in this PR?',evidence))
        self.assertIn('not a merge or release authorization',grounded_pull_request('Is it safe to merge?',evidence))
        contradictory=snapshot(main=[{'name':'tests','status':'in_progress','conclusion':'failure'}])
        self.assertIn('invalid',grounded_pull_request('Which checks failed?',contradictory))
