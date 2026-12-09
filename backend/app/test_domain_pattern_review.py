"""Persisted business rule proposals are neither trained models nor enforced policies."""
from datetime import datetime, timezone, timedelta
import unittest
from app import test_refinement_review
from app.models import AnalysisRun, DomainPattern, Requirement, AuditEvent, User
from app.test_generation import RI_ARTIFACT_GENERATION_VERSION, test_case_source_fingerprint


class DomainPatternReviewTests(unittest.TestCase):
    setUp = test_refinement_review.RefinementReviewTests.setUp

    def pattern(self, identifier='pattern-1', **changes):
        run=self.db.get(AnalysisRun,'completed');run.completed_at=datetime.now(timezone.utc)
        run.result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'domain_pattern_count':1}
        requirement=self.db.get(Requirement,'met')
        fields=dict(id=identifier,workspace_id='w',project_id='p',requirement_id='met',acceptance_criterion_id='met-c',analysis_run_id='completed',generation_version=RI_ARTIFACT_GENERATION_VERSION,source_fingerprint=test_case_source_fingerprint(requirement.title,requirement.description,'Manual non-empty criterion'),title='Saved disabled account rule',rule_text='Disabled accounts cannot establish a session.',pattern_category='security',status='proposed')
        fields.update(changes);self.db.add(DomainPattern(**fields));self.db.commit()

    def test_saved_rule_and_card_parity_in_project_and_workspace(self):
        self.pattern()
        for path,project in [('/api/projects/p/domain-pattern-review','p'),('/api/workspaces/w/domain-pattern-review',None)]:
            response=self.client.get(path);self.assertEqual(200,response.status_code,response.text);body=response.json()
            self.assertEqual(project,body['project_id']);self.assertEqual('w',body['workspace_id']);self.assertTrue(body['read_only']);self.assertEqual('1',body['card']['metric']['value'])
            row=body['patterns'][0];self.assertEqual('proposed',row['status']);self.assertEqual('security',row['category']);self.assertFalse(row['stale']);self.assertEqual('Disabled accounts cannot establish a session.',row['rule'])
            self.assertNotIn('confidence',response.text);self.assertNotIn('source_fingerprint',row);self.assertNotIn('PRIVATE',response.text)

    def test_missing_or_mismatched_inventory_is_unavailable_not_empty_success(self):
        body=self.client.get('/api/projects/p/domain-pattern-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['card']['details']);self.assertIsNone(body['total']);self.assertEqual([],body['patterns'])
        self.pattern();self.db.get(AnalysisRun,'completed').result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'domain_pattern_count':2};self.db.commit()
        body=self.client.get('/api/projects/p/domain-pattern-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['patterns'])

    def test_stale_validated_rule_is_labeled_not_automatically_revalidated(self):
        self.pattern(status='validated');self.db.get(Requirement,'met').description='Changed saved source';self.db.commit()
        body=self.client.get('/api/projects/p/domain-pattern-review').json();self.assertEqual('0',body['card']['metric']['value']);self.assertTrue(body['patterns'][0]['stale']);self.assertEqual('validated',body['patterns'][0]['status'])

    def test_pages_keep_full_count_and_superseded_runs_never_leak(self):
        for index in range(53):self.pattern(f'pattern-{index:03}')
        self.db.get(AnalysisRun,'completed').result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'domain_pattern_count':53};self.db.commit()
        first=self.client.get('/api/projects/p/domain-pattern-review').json();second=self.client.get('/api/projects/p/domain-pattern-review',params={'after':first['next_cursor']}).json()
        self.assertEqual(53,first['total']);self.assertEqual(50,len(first['patterns']));self.assertEqual(3,len(second['patterns']));self.assertEqual(53,len({row['id'] for row in first['patterns']+second['patterns']}))
        self.db.add(AnalysisRun(id='new',session_id='met-s',requirement_id='met',status='completed',completed_at=datetime.now(timezone.utc)+timedelta(seconds=1),result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'domain_pattern_count':0}));self.db.commit()
        body=self.client.get('/api/projects/p/domain-pattern-review').json();self.assertEqual('0',body['card']['metric']['value']);self.assertEqual([],body['patterns'])

    def test_foreign_and_inactive_accounts_cannot_read(self):
        self.assertEqual(404,self.client.get('/api/projects/private/domain-pattern-review').status_code);self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/domain-pattern-review').status_code)
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get('/api/projects/p/domain-pattern-review').status_code);self.assertEqual(403,self.client.get('/api/workspaces/w/domain-pattern-review').status_code)

    def test_blank_rule_and_cross_project_links_fail_closed(self):
        self.pattern(rule_text=' ')
        body=self.client.get('/api/projects/p/domain-pattern-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['patterns'])
        row=self.db.get(DomainPattern,'pattern-1');row.rule_text='Saved valid rule';row.project_id='private';self.db.commit()
        body=self.client.get('/api/projects/p/domain-pattern-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['patterns'])

    def test_reads_do_not_train_validate_audit_or_change_saved_status(self):
        self.pattern();before=self.db.query(AuditEvent).count()
        for _ in range(2):self.assertEqual(200,self.client.get('/api/projects/p/domain-pattern-review').status_code)
        self.assertEqual(before,self.db.query(AuditEvent).count());self.assertEqual('proposed',self.db.get(DomainPattern,'pattern-1').status)
        self.assertEqual(405,self.client.post('/api/projects/p/domain-pattern-review',json={'validate_all':True}).status_code)
