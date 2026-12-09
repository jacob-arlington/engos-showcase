"""Versioned rubric observations, strict missing inputs, scope, replay and stale history."""
from uuid import uuid4
import unittest
from sqlalchemy import select
from app import test_refinement_review as fixtures
from app.models import ConfidenceRubric, ConfidenceEvaluation, TraceabilityLink, WorkspaceMembership, AcceptanceCriterion, AuditEvent, Requirement, User, Project


class ConfidenceTests(unittest.TestCase):
    def setUp(self):
        fixtures.RefinementReviewTests.setUp(self)
        self.path='/api/projects/p/confidence'

    def promote(self):
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u',WorkspaceMembership.workspace_id=='w')).role='Admin'
        self.db.commit()

    def approve(self,expected=0,weights=None):
        response=self.client.post(self.path+'/rubrics',json=dict(expected_version=expected,name='Disposable evidence rubric',rationale='Explicit test policy: structural requirement evidence only.',weights=weights or dict(traceability=50,criteria=50,bdd=0,security=0,compliance=0)))
        self.assertEqual(200,response.status_code,response.text);return response.json()['rubric']

    def evaluation(self,preview=None,request_id=None):
        preview=preview or self.client.get(self.path).json()
        response=self.client.post(self.path+'/evaluations',json=dict(request_id=request_id or str(uuid4()),rubric_version=preview['rubric']['version'],source_fingerprint=preview['source_fingerprint']))
        self.assertEqual(200,response.status_code,response.text);return response.json()['evaluation']

    def test_missing_model_never_creates_sample_scores_or_history(self):
        response=self.client.get(self.path);self.assertEqual(200,response.status_code,response.text)
        data=response.json();self.assertIsNone(data['rubric']);self.assertIsNone(data['preview']['score']);self.assertIsNone(data['latest'])
        self.assertEqual('no-store, private',response.headers['cache-control'])
        self.assertEqual([],self.client.get(self.path+'/history').json()['evaluations'])
        self.assertFalse(data['can_manage']);self.assertNotIn('PRIVATE',response.text)

    def test_saved_weights_real_denominators_card_parity_and_immutable_history(self):
        self.promote();rubric=self.approve()
        self.db.add(TraceabilityLink(requirement_id='met',acceptance_criterion_id='met-c'));self.db.commit()
        preview=self.client.get(self.path).json();self.assertEqual(50,preview['preview']['score'])
        self.assertEqual(2,preview['preview']['inputs'][0]['denominator'])
        self.assertEqual(1,preview['preview']['inputs'][0]['numerator'])
        recorded=self.evaluation(preview);self.assertEqual(50,recorded['snapshot']['score']);self.assertFalse(recorded['stale'])
        from app.confidence_api import confidence_card
        card=confidence_card(self.db,'Confidence Scoring',project_id='p');self.assertEqual('50/100',card['metric']['value'])
        self.assertEqual(rubric['id'],card['provenance']['rubric_id']);self.assertIn('not a calibrated',card['description'])
        self.assertEqual(recorded,self.client.get(self.path+'/history').json()['evaluations'][0])
        self.assertEqual(404,self.client.delete(self.path+'/evaluations/'+recorded['id']).status_code)
        self.assertEqual(recorded['snapshot'],self.db.get(ConfidenceEvaluation,recorded['id']).snapshot)
        audits=self.db.scalars(select(AuditEvent).where(AuditEvent.action.like('confidence.%'))).all()
        self.assertEqual(2,len(audits));self.assertNotIn('Explicit test policy',str([row.details for row in audits]))

    def test_missing_weighted_input_never_renormalizes_or_invents_security(self):
        self.promote();self.approve(weights=dict(traceability=0,criteria=50,bdd=0,security=50,compliance=0))
        preview=self.client.get(self.path).json();self.assertIsNone(preview['preview']['score']);self.assertIn('security',preview['preview']['reason'])
        row=self.evaluation(preview);self.assertIsNone(row['snapshot']['score']);self.assertFalse(row['stale'])
        self.assertIsNone(preview['preview']['inputs'][3]['numerator'])
        self.assertNotIn('sign-off completed',str(row))

    def test_source_edits_and_new_rubric_stale_old_results_without_rewriting_them(self):
        self.promote();self.approve();saved=self.evaluation()
        self.db.get(AcceptanceCriterion,'met-c').text='Changed real criterion';self.db.commit()
        current=self.client.get(self.path).json();self.assertTrue(current['latest']['stale'])
        self.assertEqual(saved['snapshot'],current['latest']['snapshot'])
        self.assertEqual(409,self.client.post(self.path+'/evaluations',json=dict(request_id=str(uuid4()),rubric_version=1,source_fingerprint=saved['source_fingerprint'])).status_code)
        self.approve(1);current=self.client.get(self.path).json();self.assertTrue(current['latest']['stale'])
        self.assertEqual(1,self.client.get(self.path+'/history').json()['evaluations'][0]['rubric']['version'])

    def test_idempotent_evaluations_version_conflicts_and_strict_validation(self):
        self.promote();self.approve();preview=self.client.get(self.path).json();rid=str(uuid4())
        first=self.evaluation(preview,rid);second=self.evaluation(preview,rid);self.assertEqual(first['id'],second['id'])
        self.assertEqual(1,self.db.query(ConfidenceEvaluation).count())
        invalid=dict(expected_version=0,name='Test',rationale='A test approval rationale',weights=dict(traceability=50,criteria=51,bdd=0,security=0,compliance=0))
        self.assertEqual(422,self.client.post(self.path+'/rubrics',json=invalid).status_code)
        invalid['weights']['criteria']=50;self.assertEqual(409,self.client.post(self.path+'/rubrics',json=invalid).status_code)
        invalid['expected_version']=1;invalid['weights']['criteria']=True;self.assertEqual(422,self.client.post(self.path+'/rubrics',json=invalid).status_code)
        self.assertEqual(1,self.db.query(ConfidenceRubric).count())

    def test_membership_not_persona_scope_inactive_users_and_workspace_read_only(self):
        self.assertEqual(403,self.client.post(self.path+'/rubrics',json=dict(expected_version=0,name='Test',rationale='Explicit test approval',weights=dict(traceability=100,criteria=0,bdd=0,security=0,compliance=0))).status_code)
        self.assertEqual(404,self.client.get('/api/projects/private/confidence').status_code)
        self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/confidence').status_code)
        workspace=self.client.get('/api/workspaces/w/confidence').json();self.assertTrue(workspace['read_only']);self.assertIsNone(workspace['project_id']);self.assertNotIn('score',workspace)
        self.db.get(User,'u').is_active=False;self.db.commit();self.assertEqual(403,self.client.get(self.path).status_code)

    def test_history_paging_scope_cursors_and_empty_denominators(self):
        self.promote();rubric=self.approve();preview=self.client.get(self.path).json()
        for i in range(52):self.db.add(ConfidenceEvaluation(workspace_id='w',project_id='p',rubric_id=rubric['id'],request_id=str(uuid4()),source_fingerprint=preview['source_fingerprint'],snapshot=preview['preview'],recorded_by='u',recorded_by_name='Fixture'))
        self.db.commit();first=self.client.get(self.path+'/history').json();second=self.client.get(self.path+'/history',params={'before':first['next_cursor']}).json()
        self.assertEqual(50,len(first['evaluations']));self.assertEqual(2,len(second['evaluations']));self.assertEqual(52,len({row['id'] for row in first['evaluations']+second['evaluations']}))
        self.assertEqual(400,self.client.get('/api/projects/p2/confidence/history',params={'before':first['next_cursor']}).status_code)
        self.db.add(Project(id='empty-confidence',workspace_id='w',name='Empty',slug='empty-confidence'));self.db.commit()
        empty=self.client.get('/api/projects/empty-confidence/confidence').json();self.assertIsNone(empty['preview']['inputs'][0]['percent'])

    def test_invalid_saved_rubrics_and_evaluations_fail_closed_without_breaking_other_cards(self):
        self.promote();rubric=self.approve();saved=self.evaluation()
        model=self.db.get(ConfidenceRubric,rubric['id']);definition=model.definition
        model.definition={**definition,'engine':'unknown_scoring_engine'};self.db.commit()
        self.assertEqual(409,self.client.get(self.path).status_code)
        from app.confidence_api import confidence_card
        self.assertEqual('N/A',confidence_card(self.db,'Confidence Scoring',project_id='p')['metric']['value'])
        model.definition=definition;self.db.commit();row=self.db.get(ConfidenceEvaluation,saved['id'])
        row.snapshot={**row.snapshot,'score':87};self.db.commit();self.assertEqual(409,self.client.get(self.path).status_code)
        self.assertEqual('N/A',confidence_card(self.db,'Confidence Scoring',project_id='p')['metric']['value'])

    def test_measured_zero_is_distinct_from_missing_and_rubric_changes_preserve_prior_weights(self):
        self.promote();first=self.approve(weights=dict(traceability=100,criteria=0,bdd=0,security=0,compliance=0));row=self.evaluation()
        self.assertEqual(0,row['snapshot']['score'])
        self.approve(1,weights=dict(traceability=0,criteria=100,bdd=0,security=0,compliance=0))
        historical=self.client.get(self.path+'/history').json()['evaluations'][0]
        self.assertTrue(historical['stale']);self.assertEqual(100,historical['rubric']['definition']['weights']['traceability'])

    def test_bdd_coverage_uses_validated_current_generation_and_detects_stale_or_incomplete_runs(self):
        from app import test_bdd_review as bdd_fixtures
        from app.models import AnalysisRun
        from app.test_generation import RI_ARTIFACT_GENERATION_VERSION
        self.promote();self.approve(weights=dict(traceability=0,criteria=0,bdd=100,security=0,compliance=0))
        bdd_fixtures.BDDReviewTests.scenario(self)
        preview=self.client.get(self.path).json();self.assertEqual(100,preview['preview']['score'])
        self.assertEqual((1,1),(preview['preview']['inputs'][2]['numerator'],preview['preview']['inputs'][2]['denominator']))
        saved=self.evaluation(preview);self.assertEqual(100,saved['snapshot']['score'])
        self.db.get(Requirement,'met').description='A changed narrative invalidates generated BDD';self.db.commit()
        current=self.client.get(self.path).json();self.assertTrue(current['latest']['stale']);self.assertEqual(0,current['preview']['score'])
        self.db.get(AnalysisRun,'completed').result={'ri_artifact_version':RI_ARTIFACT_GENERATION_VERSION,'bdd_scenario_count':2};self.db.commit()
        missing=self.client.get(self.path).json();self.assertIsNone(missing['preview']['score']);self.assertIsNone(missing['preview']['inputs'][2]['percent'])
