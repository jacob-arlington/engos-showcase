"""Persisted risk assessments respect explicit policy, ownership and source scope."""
from datetime import timedelta
import unittest
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import Base, get_db
from app.models import (AuditEvent, IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project,
                        RiskAssessmentItem, RiskAssessmentPolicyRecord, RiskAssessmentReview, SourceRecord,
                        User, Workspace, WorkspaceMembership, now_utc)
from app.risk_assessment_api import risk_assessment_card, router
from app.schemas import Principal


class RiskAssessmentApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        event.listen(self.engine, 'connect', lambda connection, _: connection.execute('PRAGMA foreign_keys=ON'))
        names = ('users', 'workspaces', 'workspace_memberships', 'projects', 'audit_events',
                 'integration_connections', 'integration_resources', 'integration_sync_runs', 'source_records', 'evidence_artifacts',
                 'risk_assessment_policies', 'risk_assessment_items', 'risk_assessment_reviews')
        Base.metadata.create_all(self.engine, tables=[Base.metadata.tables[name] for name in names])
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.db = self.sessions()
        self.addCleanup(self.db.close)
        self.db.add_all([User(id='m', subject='manager', display_name='Manager'),
                         User(id='o', subject='owner', display_name='Owner'),
                         User(id='d', subject='developer', display_name='Developer'),
                         User(id='x', subject='outsider', display_name='Outsider'),
                         User(id='i', subject='inactive', display_name='Inactive', is_active=False),
                         Workspace(id='w', name='Test workspace', slug='test'),
                         Workspace(id='foreign', name='Foreign workspace', slug='foreign')])
        self.db.flush()
        self.db.add_all([Project(id='p', workspace_id='w', name='Project', slug='p'),
                         Project(id='p2', workspace_id='w', name='Other project', slug='p2'),
                         Project(id='private', workspace_id='foreign', name='Private project', slug='private'),
                         WorkspaceMembership(workspace_id='w', user_id='m', role='Admin'),
                         WorkspaceMembership(workspace_id='w', user_id='o', role='Developer'),
                         WorkspaceMembership(workspace_id='w', user_id='d', role='Developer'),
                         WorkspaceMembership(workspace_id='w', user_id='i', role='Developer'),
                         WorkspaceMembership(workspace_id='foreign', user_id='x', role='Admin')])
        self.db.flush()
        self.db.add(IntegrationConnection(id='c', workspace_id='w', project_id='p', created_by='m',
                    provider='jira', external_account_id='fixture', auth_type='test', credential_ciphertext=''))
        self.db.flush()
        self.db.add_all([IntegrationResource(id='selected', connection_id='c', resource_type='project',
                           external_id='TEST', name='Test', selected=True),
                         IntegrationResource(id='unselected', connection_id='c', resource_type='project',
                           external_id='OTHER', name='Other', selected=False)])
        self.db.flush()
        now = now_utc()
        self.db.add(IntegrationSyncRun(id='sync', connection_id='c', status='completed',
                    started_at=now - timedelta(minutes=1), completed_at=now))
        self.db.add_all([SourceRecord(id='s', workspace_id='w', project_id='p', connection_id='c', resource_id='selected',
                         object_type='work_item', external_id='TEST-1', title='Selected item',
                         source_updated_at=now - timedelta(minutes=2), ingested_at=now),
                         SourceRecord(id='hidden', workspace_id='w', project_id='p', connection_id='c', resource_id='unselected',
                         object_type='work_item', external_id='OTHER-1', title='Unselected item',
                         source_updated_at=now - timedelta(minutes=2), ingested_at=now)])
        self.db.commit()
        self.subject = 'manager'
        app = FastAPI()
        app.include_router(router)
        def database():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = database
        app.dependency_overrides[current_principal] = lambda: Principal(subject=self.subject, display_name=self.subject.capitalize(), role='Admin')
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.path = '/api/projects/p/risk-assessments'

    def definition(self):
        return {'impact_labels': ['I1', 'I2', 'I3', 'I4', 'I5'], 'likelihood_labels': ['L1', 'L2', 'L3', 'L4', 'L5'],
                'low_max': 4, 'high_min': 15, 'max_review_age_days': 30}

    def policy(self, version=0):
        response = self.client.post(self.path + '/policies', json={'expected_version': version, 'name': 'Test policy',
            'rationale': 'Explicit test approval', 'definition': self.definition()})
        self.assertEqual(200, response.status_code, response.text)
        return response.json()['policy']

    def create(self, *, source='s'):
        payload = {'request_id': str(uuid4()), 'title': 'Recorded risk', 'description': 'Explicit risk description',
                   'owner_id': 'o', 'source_record_id': source}
        response = self.client.post(self.path, json=payload)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()['risk_id'], payload

    def review(self, risk_id, version=1, policy_version=1):
        payload = {'request_id': str(uuid4()), 'expected_version': version, 'policy_version': policy_version,
                   'impact': 3, 'likelihood': 5, 'rationale': 'Observed impact and likelihood',
                   'mitigation_plan': 'Documented mitigation', 'due_at': (now_utc() + timedelta(days=7)).isoformat()}
        response = self.client.post(f'{self.path}/{risk_id}/reviews', json=payload)
        self.assertEqual(200, response.status_code, response.text)
        return response.json()['review'], payload

    def test_no_policy_or_review_never_invents_a_risk_level(self):
        risk_id, _ = self.create()
        response = self.client.get(self.path)
        self.assertEqual(200, response.status_code, response.text)
        data = response.json()
        self.assertIsNone(data['policy'])
        self.assertEqual({'recorded_open': 1, 'current_reviews': 0, 'needs_review': 1, 'highest_band': None}, data['summary'])
        self.assertEqual(risk_id, data['risks'][0]['id'])
        self.assertIsNone(data['risks'][0]['review'])
        self.assertIn('no-store', response.headers['cache-control'])
        self.assertIn('private', response.headers['cache-control'])

    def test_recorded_owner_review_uses_the_approved_thresholds_and_audit_metadata(self):
        self.policy()
        risk_id, _ = self.create()
        self.subject = 'owner'
        row, _ = self.review(risk_id)
        self.assertEqual((15, 'high', 'Owner'), (row['score'], row['band'], row['owner_name']))
        data = self.client.get(self.path).json()
        self.assertEqual({'recorded_open': 1, 'current_reviews': 1, 'needs_review': 0, 'highest_band': 'high'}, data['summary'])
        self.assertTrue(data['risks'][0]['review_current'])
        self.assertFalse(data['can_manage'])
        history = self.client.get(f'{self.path}/{risk_id}/reviews').json()
        self.assertEqual('Documented mitigation', history['reviews'][0]['mitigation_plan'])
        events = self.db.scalars(select(AuditEvent)).all()
        self.assertNotIn('Documented mitigation', str([event.details for event in events]))
        self.assertNotIn('Observed impact', str([event.details for event in events]))

    def test_workspace_membership_not_persona_controls_writes_and_foreign_scopes(self):
        self.subject = 'developer'
        self.assertEqual(403, self.client.post(self.path + '/policies', json={'expected_version': 0, 'name': 'Test',
                         'rationale': 'Test', 'definition': self.definition()}).status_code)
        self.assertEqual(403, self.client.post(self.path, json={'request_id': str(uuid4()), 'title': 'Risk',
                         'description': 'Description', 'owner_id': 'd'}).status_code)
        self.assertEqual(404, self.client.get('/api/projects/private/risk-assessments').status_code)
        self.assertEqual(404, self.client.get('/api/projects/not-present/risk-assessments').status_code)
        self.subject = 'manager'
        for owner in ('x', 'i', 'missing'):
            response = self.client.post(self.path, json={'request_id': str(uuid4()), 'title': 'Risk',
                                        'description': 'Description', 'owner_id': owner})
            self.assertEqual(422, response.status_code, response.text)
        self.db.get(User, 'm').is_active = False
        self.db.commit()
        self.assertEqual(403, self.client.get(self.path).status_code)

    def test_only_selected_fresh_source_items_are_exposed_or_linkable(self):
        result = self.client.get(self.path + '/source-options').json()
        self.assertEqual(['s'], [row['id'] for row in result['sources']])
        self.assertEqual(400, self.client.get(self.path + '/source-options', params={'after': 'hidden'}).status_code)
        response = self.client.post(self.path, json={'request_id': str(uuid4()), 'title': 'Risk',
                                    'description': 'Description', 'owner_id': 'o', 'source_record_id': 'hidden'})
        self.assertEqual(422, response.status_code, response.text)
        self.db.get(IntegrationSyncRun, 'sync').status = 'failed'
        self.db.commit()
        self.assertEqual([], self.client.get(self.path + '/source-options').json()['sources'])

    def test_replays_conflicts_and_policy_changes_do_not_reuse_stale_assessments(self):
        self.policy()
        risk_id, create_payload = self.create(source=None)
        again = self.client.post(self.path, json=create_payload)
        self.assertTrue(again.json()['replayed'])
        self.assertEqual(risk_id, again.json()['risk_id'])
        self.assertEqual(409, self.client.post(self.path, json={**create_payload, 'title': 'Different'}).status_code)
        row, review_payload = self.review(risk_id)
        replay = self.client.post(f'{self.path}/{risk_id}/reviews', json=review_payload)
        self.assertTrue(replay.json()['replayed'])
        self.assertEqual(row['id'], replay.json()['review']['id'])
        self.assertEqual(409, self.client.post(f'{self.path}/{risk_id}/reviews', json={**review_payload, 'impact': 2}).status_code)
        self.policy(version=1)
        data = self.client.get(self.path).json()
        self.assertIsNone(data['summary']['highest_band'])
        self.assertIn('older policy', data['risks'][0]['review_reason'])

    def test_owner_or_risk_changes_require_a_new_review(self):
        self.policy()
        risk_id, _ = self.create(source=None)
        self.review(risk_id)
        update = {'expected_version': 2, 'title': 'Updated risk', 'description': 'Changed scope',
                  'owner_id': 'd', 'source_record_id': None, 'status': 'open'}
        response = self.client.put(f'{self.path}/{risk_id}', json=update)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(409, self.client.put(f'{self.path}/{risk_id}', json=update).status_code)
        data = self.client.get(self.path).json()
        self.assertIsNone(data['summary']['highest_band'])
        self.assertIn('changed', data['risks'][0]['review_reason'])
        self.subject = 'owner'
        review = {'request_id': str(uuid4()), 'expected_version': 3, 'policy_version': 1, 'impact': 3, 'likelihood': 2,
                  'rationale': 'Review', 'mitigation_plan': 'Mitigation', 'due_at': (now_utc() + timedelta(days=1)).isoformat()}
        self.assertEqual(403, self.client.post(f'{self.path}/{risk_id}/reviews', json=review).status_code)
        self.subject = 'developer'
        self.assertEqual(200, self.client.post(f'{self.path}/{risk_id}/reviews', json=review).status_code)

    def test_disconnect_or_changed_source_invalidates_linked_review_without_deleting_history(self):
        self.policy()
        risk_id, _ = self.create()
        self.review(risk_id)
        self.db.get(SourceRecord, 's').source_updated_at = now_utc() + timedelta(minutes=1)
        self.db.commit()
        self.assertIn('changed', self.client.get(self.path).json()['risks'][0]['review_reason'])
        self.db.delete(self.db.get(SourceRecord, 's'))
        self.db.commit()
        self.db.expire_all()
        data = self.client.get(self.path).json()
        self.assertIsNone(data['summary']['highest_band'])
        self.assertIn('no longer available', data['risks'][0]['review_reason'])
        self.assertIsNone(data['risks'][0]['source_record_id'])
        self.assertEqual(1, len(self.client.get(f'{self.path}/{risk_id}/reviews').json()['reviews']))

    def test_expired_review_and_corrupt_policy_fail_closed_but_policy_can_be_replaced(self):
        self.policy()
        risk_id, _ = self.create(source=None)
        review, _ = self.review(risk_id)
        row = self.db.get(RiskAssessmentReview, review['id'])
        row.created_at, row.due_at = now_utc() - timedelta(days=31), now_utc() - timedelta(days=1)
        self.db.commit()
        self.assertIn('past', self.client.get(self.path).json()['risks'][0]['review_reason'])
        saved = self.db.scalar(select(RiskAssessmentPolicyRecord).where(RiskAssessmentPolicyRecord.project_id == 'p'))
        saved.definition = {}
        self.db.commit()
        self.assertEqual(409, self.client.get(self.path).status_code)
        self.policy(version=1)
        self.assertEqual(200, self.client.get(self.path).status_code)

    def test_project_and_workspace_cards_require_complete_current_policy_coverage(self):
        self.policy()
        risk_id, _ = self.create(source=None)
        self.review(risk_id)
        self.db.expire_all()
        project = risk_assessment_card(self.db, 'Risk Assessment', project_id='p')
        self.assertEqual('High', project['metric']['value'])
        from app.project_card_metrics import live_card_metrics
        dispatched = live_card_metrics(self.db, self.db.get(Project, 'p'), ['Risk Assessment'])[0]
        self.assertEqual(project['metric'], dispatched['metric'])
        self.assertEqual('w', project['provenance']['workspace_id'])
        workspace = self.client.get('/api/workspaces/w/risk-assessments')
        self.assertEqual(200, workspace.status_code, workspace.text)
        self.assertEqual((1, 2), (workspace.json()['summary']['configured_projects'], workspace.json()['summary']['projects']))
        self.db.expire_all()
        self.assertEqual('N/A', risk_assessment_card(self.db, 'Risk Assessment', workspace_id='w')['metric']['value'])
        response = self.client.post('/api/projects/p2/risk-assessments/policies', json={'expected_version': 0,
            'name': 'Other policy', 'rationale': 'Explicit project approval', 'definition': self.definition()})
        self.assertEqual(200, response.status_code, response.text)
        self.db.expire_all()
        card = risk_assessment_card(self.db, 'Risk Assessment', workspace_id='w')
        self.assertEqual({'value': '1', 'label': 'recorded open risks'}, card['metric'])
        dispatched = live_card_metrics(self.db, None, ['Risk Assessment'], workspace=self.db.get(Workspace, 'w'))[0]
        self.assertEqual(card['metric'], dispatched['metric'])
        self.assertIn('policies may differ', str(card['details']))
        self.assertEqual(404, self.client.get('/api/workspaces/foreign/risk-assessments').status_code)

    def test_source_options_page_without_exposing_unselected_records(self):
        now = now_utc()
        self.db.add_all([SourceRecord(id=f'page-{i:03}', workspace_id='w', project_id='p', connection_id='c',
            resource_id='selected', object_type='work_item', external_id=f'TEST-{i+2}', title=f'Selected {i}',
            source_updated_at=now - timedelta(minutes=1), ingested_at=now) for i in range(52)])
        self.db.commit()
        first = self.client.get(self.path + '/source-options').json()
        second = self.client.get(self.path + '/source-options', params={'after': first['next_cursor']}).json()
        rows = first['sources'] + second['sources']
        self.assertEqual(53, len(rows))
        self.assertEqual(53, len({row['id'] for row in rows}))
        self.assertNotIn('hidden', {row['id'] for row in rows})
        self.assertIsNone(second['next_cursor'])

    def test_review_history_pages_and_rejects_a_foreign_cursor(self):
        policy = self.policy()
        risk_id, _ = self.create(source=None)
        now = now_utc()
        self.db.add_all([RiskAssessmentReview(workspace_id='w', project_id='p', risk_id=risk_id,
            policy_id=policy['id'], request_id=str(uuid4()), request_fingerprint='a' * 64, version=i + 2,
            owner_id='o', owner_name='Owner', source_record_id=None, source_was_linked=False,
            reviewed_by='m', reviewed_by_name='Manager', impact=2, likelihood=2, score=4, band='low',
            rationale='Saved review', mitigation_plan='Saved plan', created_at=now,
            due_at=now + timedelta(days=1)) for i in range(52)])
        self.db.commit()
        first = self.client.get(f'{self.path}/{risk_id}/reviews').json()
        second = self.client.get(f'{self.path}/{risk_id}/reviews', params={'before': first['next_cursor']}).json()
        self.assertEqual((50, 2), (len(first['reviews']), len(second['reviews'])))
        self.assertEqual(52, len({row['id'] for row in first['reviews'] + second['reviews']}))
        self.assertEqual(400, self.client.get(f'{self.path}/{risk_id}/reviews', params={'before': 'foreign'}).status_code)


if __name__ == '__main__':
    unittest.main()
