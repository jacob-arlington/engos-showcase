"""Saved AI suggestions must remain scoped, traceable and explicitly reviewed."""
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.analysis_provenance import ANALYSIS_INPUT_VERSION, analysis_source_context, analysis_source_fingerprint, recommendation_source_fingerprint
from app.auth import current_principal
from app.database import Base, get_db
from app.models import (AIRecommendation, AIRecommendationReview, AnalysisRun, Conflict, Project,
                        Requirement, RISession, User, Workspace, WorkspaceMembership)
from app.schemas import Principal


class AIRecommendationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        self.db.add_all([User(id='u', subject='reviewer', display_name='Reviewer'), Workspace(id='w', name='Test', slug='test'),
                         Workspace(id='foreign-w', name='Other', slug='other')]); self.db.flush()
        self.db.add_all([Project(id='p', workspace_id='w', name='Project', slug='p'),
                         Project(id='foreign-p', workspace_id='foreign-w', name='Other project', slug='other'),
                         WorkspaceMembership(workspace_id='w', user_id='u', role='Admin')]); self.db.flush()
        self.db.add(Requirement(id='r', workspace_id='w', project_id='p', created_by='u', title='Fixture', description='Source'))
        self.db.flush()
        self.db.add(RISession(id='s', workspace_id='w', project_id='p', requirement_id='r', created_by='u', title='Fixture'))
        self.db.flush()
        context = analysis_source_context(self.db, self.db.get(Project, 'p'), self.db.get(Requirement, 'r'))
        self.source_hash = analysis_source_fingerprint(context)
        self.db.add(AnalysisRun(id='run', session_id='s', requirement_id='r', status='completed',
            result={'analysis_input_version': ANALYSIS_INPUT_VERSION, 'analysis_input_fingerprint': self.source_hash,
                    'analysis_related_count': len(context['related'])})); self.db.flush()
        self.db.add(Conflict(id='conflict', requirement_id='r', analysis_run_id='run', summary='Contradiction', recommendation='Review the two rules'))
        self.db.flush()
        self.db.add(AIRecommendation(id='rec', workspace_id='w', project_id='p', conflict_id='conflict', analysis_run_id='run',
            requirement_id='r', source_fingerprint=recommendation_source_fingerprint(self.source_hash,self.db.get(Conflict,'conflict')), suggestion='Review the two rules'))
        self.db.commit()
        from app.main import app
        def database():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = database
        app.dependency_overrides[current_principal] = lambda: Principal(subject='reviewer', display_name='Reviewer', role='Admin')
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app); self.addCleanup(self.client.close)
        self.path = '/api/projects/p/ai-recommendations'

    def decision(self, action, version=1, request_id=None, note='Reviewed source'):
        return self.client.post(self.path + '/rec/reviews', json={'request_id': str(request_id or uuid4()),
            'expected_version': version, 'decision': action, 'rationale': note})

    def test_lifecycle_is_scoped_auditable_and_idempotent(self):
        initial = self.client.get(self.path).json()
        self.assertEqual({'current_active': 1, 'stale_active': 0, 'total': 1}, initial['summary'])
        self.assertTrue(initial['recommendations'][0]['source_current'])
        self.assertEqual(404, self.client.get('/api/projects/foreign-p/ai-recommendations').status_code)
        request_id = uuid4()
        self.assertEqual(200, self.decision('accepted', request_id=request_id).status_code)
        self.assertTrue(self.decision('accepted', request_id=request_id).json()['replayed'])
        self.assertEqual(409, self.decision('rejected', request_id=request_id).status_code)
        self.assertEqual(409, self.decision('implemented', version=1).status_code)
        self.assertEqual(200, self.decision('implemented', version=2, note='Change verified in test').status_code)
        data = self.client.get(self.path).json()
        self.assertEqual(0, data['summary']['current_active'])
        self.assertEqual(['accepted', 'implemented'], [r['decision'] for r in data['recommendations'][0]['reviews']])
        self.assertEqual(409, self.decision('accepted', version=3).status_code)
        self.assertEqual(2, self.db.query(AIRecommendationReview).count())

    def test_sprint_generation_is_source_bound_and_rejects_invented_actions(self):
        from unittest.mock import patch
        from app.provider import ProviderUsage
        snapshot = {'version':'sprint_review_v1', 'project_id':'p', 'workspace_id':'w',
                    'actions':[{'id':'1','label':'Azure DevOps: test iteration','text':'Review overdue unfinished work.'}],
                    'coverage':{'label':'Evidence coverage','value':'3 total work items; unfinished count unavailable'}, 'sprints':[]}
        route = self.path + '/sprint'
        with patch('app.ai_recommendation_api.sprint_snapshot', return_value=snapshot), \
             patch('app.provider.complete_json_with_usage', return_value=({'selected_ids':['bogus']},ProviderUsage(None,None,None,'unavailable'))):
            self.assertEqual(502,self.client.post(route).status_code)
            self.assertEqual(1,self.db.query(AIRecommendation).count())
        with patch('app.ai_recommendation_api.sprint_snapshot', return_value=snapshot), \
             patch('app.provider.complete_json_with_usage', return_value=({'selected_ids':['1']},ProviderUsage(None,None,None,'unavailable'))):
            self.assertEqual(1,self.client.post(route).json()['created'])
            self.assertEqual(0,self.client.post(route).json()['created'])
            data=self.client.get(self.path).json()
            row=next(item for item in data['recommendations'] if item['source_type']=='sprint')
            self.assertTrue(row['source_current']); self.assertEqual('Review overdue unfinished work.',row['suggestion'])
            self.assertEqual(200,self.client.post(self.path+'/'+row['id']+'/reviews', json={'request_id':str(uuid4()),
                'expected_version':1,'decision':'accepted','rationale':'Reviewed the source.'}).status_code)
        with patch('app.ai_recommendation_api.sprint_snapshot',return_value={**snapshot,'actions':[]}):
            row=next(item for item in self.client.get(self.path).json()['recommendations'] if item['source_type']=='sprint')
            self.assertFalse(row['source_current'])

    def test_stale_context_cannot_be_accepted_or_marked_implemented(self):
        self.db.get(Requirement, 'r').description = 'Changed'; self.db.commit()
        data = self.client.get(self.path).json()
        self.assertEqual({'current_active': 0, 'stale_active': 1, 'total': 1}, data['summary'])
        self.assertEqual(409, self.decision('accepted').status_code)
        self.assertEqual(200, self.decision('rejected').status_code)
        self.assertFalse(self.client.get(self.path).json()['recommendations'][0]['source_current'])

    def test_workspace_role_controls_review_and_inactive_users_are_denied(self):
        self.db.query(WorkspaceMembership).filter_by(user_id='u', workspace_id='w').one().role = 'Super Admin'; self.db.commit()
        self.assertTrue(self.client.get(self.path).json()['can_review'])
        self.db.query(WorkspaceMembership).filter_by(user_id='u', workspace_id='w').one().role = 'Developer'; self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['can_review'])
        self.assertEqual(403, self.decision('accepted').status_code)
        self.db.get(User, 'u').is_active = False; self.db.commit()
        self.assertEqual(403, self.client.get(self.path).status_code)

    def test_source_and_suggestion_mismatch_fail_closed(self):
        self.db.get(Conflict, 'conflict').summary = 'Changed conflict evidence'; self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['recommendations'][0]['source_current'])
        self.assertEqual(409, self.decision('accepted').status_code)

    def test_card_reports_only_recorded_source_backed_active_suggestions(self):
        from app.ai_recommendation_api import recommendation_card
        card = recommendation_card(self.db, 'AI Recommendations', project_id='p')
        self.assertEqual('1', card['metric']['value'])
        self.assertNotIn('15%', str(card))
        self.db.get(Requirement, 'r').description = 'Changed'; self.db.commit()
        card = recommendation_card(self.db, 'AI Recommendations', project_id='p')
        self.assertEqual('0', card['metric']['value'])
        self.assertIn('1 active suggestions need updated', card['status_line'])
        self.assertEqual('N/A', recommendation_card(self.db, 'AI Recommendations', workspace_id='w')['metric']['value'])
