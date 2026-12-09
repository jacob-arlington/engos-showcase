"""BDD browsing shares the card's source/version/count validation; never executes tests."""
from datetime import datetime, timezone
import unittest
from app import test_refinement_review
from app.models import AnalysisRun, GeneratedBDDScenario, Requirement, AuditEvent
from app.test_generation import RI_ARTIFACT_GENERATION_VERSION, test_case_source_fingerprint


class BDDReviewTests(unittest.TestCase):
    setUp = test_refinement_review.RefinementReviewTests.setUp

    def scenario(self, sid='bdd-1', **changes):
        self.db.get(AnalysisRun,'completed').completed_at=datetime.now(timezone.utc)
        self.db.get(AnalysisRun,'completed').result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'bdd_scenario_count':1}
        requirement=self.db.get(Requirement,'met')
        fields=dict(id=sid,workspace_id='w',project_id='p',requirement_id='met',acceptance_criterion_id='met-c',analysis_run_id='completed',generation_version=RI_ARTIFACT_GENERATION_VERSION,source_fingerprint=test_case_source_fingerprint(requirement.title,requirement.description,'Manual non-empty criterion'),title='Saved disabled account scenario',given_clause='a disabled account',when_clause='sign-in is attempted',then_clause='access is refused',status='draft')
        fields.update(changes);self.db.add(GeneratedBDDScenario(**fields));self.db.commit()

    def test_saved_clauses_and_card_parity_in_project_and_workspace(self):
        self.scenario()
        for path,project in [('/api/projects/p/bdd-review','p'),('/api/workspaces/w/bdd-review',None)]:
            response=self.client.get(path);self.assertEqual(200,response.status_code,response.text);body=response.json()
            self.assertEqual(project,body['project_id']);self.assertEqual('w',body['workspace_id']);self.assertTrue(body['read_only'])
            self.assertEqual('1',body['card']['metric']['value']);self.assertEqual(1,body['total']);row=body['scenarios'][0]
            self.assertEqual('a disabled account',row['given']);self.assertEqual('draft',row['status']);self.assertFalse(row['stale'])
            self.assertNotIn('passing',response.text);self.assertNotIn('PRIVATE',response.text);self.assertNotIn('source_fingerprint',row)

    def test_unknown_incomplete_inventory_never_substitutes_fake_scenarios(self):
        body=self.client.get('/api/projects/p/bdd-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['card']['details']);self.assertEqual([],body['scenarios']);self.assertIsNone(body['total'])
        self.scenario();self.db.get(AnalysisRun,'completed').result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'bdd_scenario_count':2};self.db.commit()
        body=self.client.get('/api/projects/p/bdd-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['scenarios'])

    def test_source_edits_mark_old_drafts_stale_without_executing_or_mutating(self):
        self.scenario();self.db.get(Requirement,'met').description='Changed saved source';self.db.commit();before=self.db.query(AuditEvent).count()
        body=self.client.get('/api/projects/p/bdd-review').json();self.assertEqual('0',body['card']['metric']['value']);self.assertTrue(body['scenarios'][0]['stale']);self.assertEqual('draft',body['scenarios'][0]['status'])
        self.assertEqual(before,self.db.query(AuditEvent).count());self.assertEqual(405,self.client.post('/api/projects/p/bdd-review',json={'generate':True}).status_code)

    def test_pagination_keeps_full_count_and_never_returns_superseded_runs(self):
        self.scenario()
        for index in range(52):self.scenario(f'bdd-{index+2:03}')
        self.db.get(AnalysisRun,'completed').result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'bdd_scenario_count':53};self.db.commit()
        first=self.client.get('/api/projects/p/bdd-review').json();second=self.client.get('/api/projects/p/bdd-review',params={'after':first['next_cursor']}).json()
        self.assertEqual(53,first['total']);self.assertEqual(50,len(first['scenarios']));self.assertEqual(3,len(second['scenarios']));self.assertEqual(53,len({r['id'] for r in first['scenarios']+second['scenarios']}))

    def test_foreign_scope_and_inactive_account_are_denied(self):
        self.assertEqual(404,self.client.get('/api/projects/private/bdd-review').status_code);self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/bdd-review').status_code)
        from app.models import User
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get('/api/projects/p/bdd-review').status_code);self.assertEqual(403,self.client.get('/api/workspaces/w/bdd-review').status_code)

    def test_newer_completed_empty_analysis_excludes_old_scenarios(self):
        self.scenario()
        from datetime import timedelta
        self.db.add(AnalysisRun(id='new-analysis',session_id='met-s',requirement_id='met',status='completed',completed_at=datetime.now(timezone.utc)+timedelta(seconds=1),result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'bdd_scenario_count':0}));self.db.commit()
        body=self.client.get('/api/projects/p/bdd-review').json();self.assertEqual('0',body['card']['metric']['value']);self.assertEqual(0,body['total']);self.assertEqual([],body['scenarios'])

    def test_broken_clause_or_cross_scope_artifact_fails_closed(self):
        self.scenario(then_clause=' ')
        body=self.client.get('/api/projects/p/bdd-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['scenarios'])
        row=self.db.get(GeneratedBDDScenario,'bdd-1');row.then_clause='access is refused';row.project_id='private';self.db.commit()
        body=self.client.get('/api/projects/p/bdd-review').json();self.assertEqual('N/A',body['card']['metric']['value']);self.assertEqual([],body['scenarios'])
