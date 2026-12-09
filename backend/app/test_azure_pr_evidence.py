import unittest
import httpx
from app.azure_pr_evidence import AzurePullRequestEvidenceError, read_azure_pull_request_evidence

PROJECT='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
REPO='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
SHA='c'*40
ARTIFACT=f'vstfs:///CodeReview/CodeReviewId/{PROJECT}/7'


class AzurePullRequestEvidenceTests(unittest.TestCase):
    def snapshot(self, *, changed=False, policy_denied=False, status_denied=False, truncated=False):
        requests=[]
        def handler(request):
            requests.append(request)
            self.assertEqual('dev.azure.com', request.url.host)
            if request.url.path.endswith('/pullRequests/7'):
                sha='d'*40 if changed and sum(r.url.path.endswith('/pullRequests/7') for r in requests)>1 else SHA
                return httpx.Response(200,json={'pullRequestId':7,'status':'active','repository':{'id':REPO},'lastMergeSourceCommit':{'commitId':sha}})
            if request.url.path.endswith('/policy/evaluations'):
                if policy_denied:return httpx.Response(403)
                self.assertEqual(ARTIFACT,request.url.params['artifactId'])
                rows=[{'artifactId':ARTIFACT,'status':'rejected','configuration':{'isBlocking':True,'type':{'displayName':'Build validation'}}}]
                return httpx.Response(200,json={'count':len(rows),'value':rows},headers={'x-ms-continuationtoken':'more'} if truncated else {})
            if request.url.path.endswith('/statuses'):
                if status_denied:return httpx.Response(403)
                return httpx.Response(200,json={'count':1,'value':[{'context':{'name':'Integration','genre':'ci'},'state':'succeeded'}]})
            return httpx.Response(404)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result=read_azure_pull_request_evidence(client,'https://dev.azure.com/test-org',PROJECT,REPO,7,'secret-token')
        self.assertNotIn('secret-token',str(result))
        return result

    def test_real_provider_evidence_and_blocking_policy(self):
        result=self.snapshot()
        self.assertEqual(SHA,result['head_sha'])
        self.assertEqual([{'name':'Build validation','status':'rejected','blocking':True}],result['policies'])
        self.assertEqual([{'name':'Integration','genre':'ci','state':'succeeded'}],result['statuses'])

    def test_incomplete_or_denied_policy_is_not_a_zero(self):
        for mode in ('policy_denied','truncated'):
            with self.subTest(mode=mode):
                result=self.snapshot(**{mode:True})
                self.assertEqual([],result['policies'])
                self.assertIsNotNone(result['policy_reason'])

    def test_head_race_fails_closed(self):
        with self.assertRaisesRegex(AzurePullRequestEvidenceError,'changed'):
            self.snapshot(changed=True)

    def test_missing_status_inventory_preserves_policy_and_does_not_claim_zero(self):
        result=self.snapshot(status_denied=True)
        self.assertEqual('rejected',result['policies'][0]['status'])
        self.assertEqual([],result['statuses'])
        self.assertIsNotNone(result['status_reason'])

    def test_untrusted_organization_is_rejected_before_network(self):
        with httpx.Client(transport=httpx.MockTransport(lambda request:self.fail('unexpected network'))) as client:
            for base in ('https://dev.azure.com.evil.test/org','https://dev.azure.com/org/other','https://dev.azure.com/org?x=1'):
                with self.subTest(base=base), self.assertRaises(AzurePullRequestEvidenceError):
                    read_azure_pull_request_evidence(client,base,PROJECT,REPO,7,'token')
