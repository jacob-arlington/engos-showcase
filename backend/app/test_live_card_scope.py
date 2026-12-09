import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.integration_api import LiveCardMetricsInput, get_live_card_metrics
from app.models import IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project, User, Workspace, WorkspaceMembership
from app.schemas import Principal


class LiveCardScopeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.principal = Principal(subject='scope-user', display_name='Scope test', role='Admin')
        self.db.add_all([
            User(id='scope-user', subject='scope-user', display_name='Scope test', role='Admin'),
            Workspace(id='scope-workspace', name='Scope workspace', slug='scope-workspace'),
            Workspace(id='other-workspace', name='Other workspace', slug='other-workspace'),
        ])
        self.db.flush()
        self.db.add_all([
            Project(id='scope-project', workspace_id='scope-workspace', name='Scope project', slug='scope-project'),
            Project(id='other-project', workspace_id='other-workspace', name='Other project', slug='other-project'),
            WorkspaceMembership(user_id='scope-user', workspace_id='scope-workspace', role='Admin'),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def request(self, project_id='scope-project', workspace_id=None, instances=None):
        return get_live_card_metrics(LiveCardMetricsInput(
            project_id=project_id, workspace_id=workspace_id, view='insights', role='Admin',
            card_titles=['Shared Dependency Map', 'Quality Trends'] if instances is None else [],
            card_instances=instances or [],
        ), self.principal, self.db)

    def test_unavailable_project_cards_keep_reason_and_authorized_scope(self):
        response = self.request()
        for card in response['cards']:
            self.assertEqual('N/A', card['metric']['value'])
            self.assertTrue(card['provenance']['reason'])
            self.assertEqual('scope-project', card['provenance']['project_id'])
            self.assertEqual('scope-workspace', card['provenance']['workspace_id'])

    def test_quality_retry_is_scoped_to_selected_running_github_sync(self):
        connection = IntegrationConnection(id='github-connection', workspace_id='scope-workspace', project_id='scope-project',
            created_by='scope-user', provider='github', external_account_id='test', external_account_name='test',
            auth_type='github_app', credential_ciphertext='encrypted', settings={}, status='connected')
        resource = IntegrationResource(id='github-resource', connection_id=connection.id, resource_type='repository',
            external_id='test/repo', name='Test repository', selected=True)
        run = IntegrationSyncRun(id='github-run', connection_id=connection.id, status='running')
        self.db.add_all([connection, resource, run]); self.db.commit()
        self.assertEqual(10, self.request()['retry_after_seconds'])
        self.assertEqual(10, self.request(instances=[{'id': 'coverage', 'title': 'Test Coverage'}])['retry_after_seconds'])
        review = self.request(instances=[{'id': 'review', 'title': 'Code Review Queue'}])
        self.assertIn('import is in progress; wait', review['cards'][0]['description'])
        self.assertEqual(10, review['retry_after_seconds'])
        # Any unavailable card retries while a selected sync in the same scope is importing.
        self.assertEqual(10, self.request(instances=[{'id': 'other', 'title': 'Shared Dependency Map'}])['retry_after_seconds'])
        self.assertEqual(10, self.request(None, 'scope-workspace')['retry_after_seconds'])
        resource.selected=False; self.db.commit()
        self.assertIsNone(self.request(instances=[{'id': 'review', 'title': 'Code Review Queue'}])['retry_after_seconds'])
        resource.selected=True; self.db.commit()
        run.status='failed'; self.db.commit()
        self.assertIsNone(self.request(instances=[{'id': 'review', 'title': 'Code Review Queue'}])['retry_after_seconds'])
        run.status='completed'; self.db.commit()
        self.assertIsNone(self.request()['retry_after_seconds'])

    def test_unavailable_workspace_cards_do_not_claim_one_child_project(self):
        response = self.request(None, 'scope-workspace')
        for card in response['cards']:
            self.assertEqual('scope-workspace', card['provenance']['workspace_id'])
            self.assertIsNone(card['provenance'].get('project_id'))

    def test_instance_cards_receive_scope_without_losing_instance_identity_or_formula(self):
        response = self.request(instances=[{'id': 'scope-instance', 'title': 'Quality Trends'}])
        card = response['cards'][0]
        self.assertEqual('scope-instance', card['card_instance_id'])
        self.assertEqual('scope-project', card['provenance']['project_id'])
        self.assertTrue(card['provenance']['formula'])
        self.assertEqual('N/A', card['metric']['value'])

    def test_no_selection_does_not_invent_scope(self):
        response = self.request(None)
        self.assertIsNone(response['project_id'])
        self.assertIsNone(response['workspace_id'])
        for card in response['cards']:
            self.assertIsNone(card['provenance'].get('project_id'))
            self.assertIsNone(card['provenance'].get('workspace_id'))

    def test_foreign_membership_and_project_workspace_mismatch_fail_before_metrics(self):
        with patch('app.integration_api.live_card_metrics') as calculate:
            for project, workspace in [('other-project', None), (None, 'other-workspace'),
                                       ('scope-project', 'other-workspace')]:
                with self.subTest(project=project, workspace=workspace), self.assertRaises(HTTPException) as error:
                    self.request(project, workspace)
                self.assertEqual(404, error.exception.status_code)
            calculate.assert_not_called()

    def test_system_status_details_keep_authorized_scope_and_instance(self):
        for project, workspace in [('scope-project', None), (None, 'scope-workspace')]:
            with self.subTest(project=project), patch('app.project_card_metrics._redis_service_ready', return_value=False):
                response = self.request(project, workspace, [{'id': 'status-card', 'title': 'System Status'}])
            card = response['cards'][0]
            self.assertEqual('Degraded', card['metric']['value'])
            self.assertEqual('status-card', card['card_instance_id'])
            self.assertEqual(project, card['provenance'].get('project_id'))
            self.assertEqual('scope-workspace', card['provenance']['workspace_id'])
            self.assertEqual('Unavailable', {row['label']: row['value'] for row in card['details']}['Redis queue/cache'])

    def test_denied_system_status_requests_never_probe_or_return_health(self):
        with patch('app.project_card_metrics._redis_service_ready') as probe:
            for project, workspace in [('other-project', None), (None, 'other-workspace'), ('scope-project', 'other-workspace')]:
                with self.subTest(project=project, workspace=workspace), self.assertRaises(HTTPException) as error:
                    self.request(project, workspace, [{'id': 'status-card', 'title': 'System Status'}])
                self.assertEqual(404, error.exception.status_code)
            probe.assert_not_called()

    def test_mismatched_metric_scope_is_rejected_not_relabelled(self):
        for field, foreign in [('project_id', 'other-project'), ('workspace_id', 'other-workspace')]:
            card = {'title': 'Quality Trends', 'metric': {'value': '75%', 'label': 'rate'},
                    'provenance': {field: foreign, 'source': 'test-only-source'}}
            with self.subTest(field=field), patch('app.integration_api.live_card_metrics', return_value=[card]):
                with self.assertRaises(HTTPException) as error:
                    self.request(instances=[{'id': 'scope-instance', 'title': 'Quality Trends'}])
                self.assertEqual(500, error.exception.status_code)
                self.assertNotIn(foreign, str(error.exception.detail))
                self.assertEqual(foreign, card['provenance'][field])
