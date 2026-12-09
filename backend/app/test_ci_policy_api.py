"""A project CI policy names synced workflows; the card scores real pushes against it."""
from datetime import datetime, timedelta, timezone
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.ci_policy_api import ci_policy_card, router
from app.database import Base, get_db
from app.models import (AuditEvent, IntegrationConnection, IntegrationResource, Project, SourceRecord, User,
                        Workspace, WorkspaceMembership)
from app.project_card_metrics import live_card_metrics
from app.schemas import Principal

SHA_A, SHA_B, SHA_C, SHA_D = 'a' * 40, 'b' * 40, 'c' * 40, 'd' * 40


class CIPolicyApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        names = ['users', 'workspaces', 'projects', 'integration_connections', 'integration_resources', 'integration_sync_runs',
                 'source_records', 'workspace_memberships', 'audit_events', 'ci_policies', 'evidence_artifacts']
        Base.metadata.create_all(self.engine, tables=[Base.metadata.tables[name] for name in names])
        self.db = Session(self.engine); self.addCleanup(self.db.close)
        self.now = datetime.now(timezone.utc)
        self.db.add_all([User(id='u', subject='u', display_name='Manager'), User(id='viewer', subject='viewer', display_name='Viewer'),
                         Workspace(id='w', name='EngOS', slug='engos')]); self.db.flush()
        self.db.add(Project(id='p', workspace_id='w', name='EngOS', slug='engos')); self.db.flush()
        self.db.add_all([WorkspaceMembership(workspace_id='w', user_id='u', role='Admin'),
                         WorkspaceMembership(workspace_id='w', user_id='viewer', role='Developer')])
        self.db.add(IntegrationConnection(id='c', workspace_id='w', project_id='p', created_by='u', provider='github',
            external_account_id='fixture', auth_type='github_app', credential_ciphertext='', status='connected')); self.db.flush()
        self.db.add(IntegrationResource(id='repo', connection_id='c', resource_type='repository', external_id='acme/engos', name='engos', selected=True))
        self.db.flush()
        runs = [
            ('1', '1', SHA_A, 'success'), ('2', '2', SHA_A, 'success'),   # compliant
            ('3', '1', SHA_B, 'success'), ('4', '2', SHA_B, 'failure'),   # failed
            ('5', '1', SHA_C, 'success'),                                 # missing workflow 2
            ('6', '1', SHA_D, 'success'), ('7', '2', SHA_D, None),        # still running
        ]
        rows = [self.row('def-1', 'pipeline_definition', 'acme/engos:1', 'CI', {'source': 'github_actions', 'workflow_id': '1', 'workflow_path': '.github/workflows/ci.yml', 'workflow_state': 'active'}),
                self.row('def-2', 'pipeline_definition', 'acme/engos:2', 'Coverage', {'source': 'github_actions', 'workflow_id': '2', 'workflow_path': '.github/workflows/coverage.yml', 'workflow_state': 'active'})]
        for run_id, workflow, sha, conclusion in runs:
            rows.append(self.row('run-' + run_id, 'pipeline_run', run_id, 'run ' + run_id, {
                'source': 'github_actions', 'status': 'completed' if conclusion else 'in_progress', 'conclusion': conclusion,
                'branch': 'main', 'event': 'push', 'workflow_id': workflow, 'head_sha': sha, 'run_attempt': 1}))
        rows.append(self.row('run-pr', 'pipeline_run', '8', 'pr run', {'source': 'github_actions', 'status': 'completed', 'conclusion': 'failure',
            'branch': 'feature', 'event': 'pull_request', 'workflow_id': '1', 'head_sha': 'e' * 40}))
        ids = [str(i) for i in range(1, 9)]
        rows.append(self.row('marker', 'github_actions_run_sync', 'acme/engos', 'sync', {'source': 'github_actions', 'status': 'completed',
            'run_ids': ids, 'run_window_complete': True, 'run_history_complete': True, 'runs_seen': 8, 'provider_total_count': 8}))
        self.db.add_all(rows); self.db.commit()
        self.subject = 'u'
        app = FastAPI(); app.include_router(router)

        def database():
            with Session(self.engine, expire_on_commit=False) as session:
                yield session
        app.dependency_overrides[get_db] = database
        app.dependency_overrides[current_principal] = lambda: Principal(subject=self.subject, display_name='Test', role='Admin')
        self.client = TestClient(app); self.addCleanup(self.client.close)

    def row(self, id, kind, external_id, title, payload):
        return SourceRecord(id=id, workspace_id='w', project_id='p', connection_id='c', resource_id='repo', object_type=kind,
            external_id=external_id, title=title, payload=payload, source_created_at=self.now - timedelta(days=1),
            source_updated_at=self.now - timedelta(minutes=5), ingested_at=self.now)

    def save(self, workflows, version=0):
        return self.client.post('/api/projects/p/ci-policy', json={'expected_version': version, 'name': 'EngOS main CI',
            'rationale': 'Every push to main must pass CI and coverage.',
            'definition': {'branch': 'main', 'required_workflows': workflows, 'window_days': 30}})

    def test_card_is_na_until_a_manager_approves_a_policy_of_synced_workflows(self):
        self.assertEqual('N/A', ci_policy_card(self.db, 'Policy Compliance Score', [], project_id='p')['metric']['value'])
        data = self.client.get('/api/projects/p/ci-policy').json()
        self.assertIsNone(data['policy']); self.assertTrue(data['can_manage'])
        self.assertEqual(['acme/engos:1', 'acme/engos:2'], sorted(item['id'] for item in data['workflows']))
        self.subject = 'viewer'
        self.assertEqual(403, self.save(['acme/engos:1']).status_code)
        self.subject = 'u'
        self.assertEqual(422, self.save(['acme/engos:99']).status_code)
        self.assertEqual(200, self.save(['acme/engos:1', 'acme/engos:2']).status_code)
        self.assertEqual(409, self.save(['acme/engos:1']).status_code)
        self.assertEqual(1, len(self.db.scalars(select(AuditEvent).where(AuditEvent.action == 'ci_policy.approved')).all()))

    def test_card_scores_only_pushes_to_the_policy_branch(self):
        self.assertEqual(200, self.save(['acme/engos:1', 'acme/engos:2']).status_code)
        self.db.expire_all()
        card = live_card_metrics(self.db, self.db.get(Project, 'p'), ['Policy Compliance Score'])[0]
        self.assertEqual('33%', card['metric']['value'])
        self.assertIn({'label': 'Commits meeting the policy', 'value': '1 of 3'}, card['details'])
        self.assertIn({'label': 'A required workflow failed', 'value': '1'}, card['details'])
        self.assertIn({'label': 'A required workflow did not run', 'value': '1'}, card['details'])
        self.assertIn({'label': 'Still running (not scored)', 'value': '1'}, card['details'])
        self.assertIn('exceptions are not applied', card['description'])
        preview = self.client.get('/api/projects/p/ci-policy').json()['preview']
        self.assertEqual({'compliant': 1, 'failed': 1, 'missing': 1, 'pending': 1}, preview['counts'])

    def test_runs_without_commit_tracking_or_a_removed_workflow_stay_na(self):
        self.assertEqual(200, self.save(['acme/engos:1']).status_code)
        run = self.db.get(SourceRecord, 'run-1'); run.payload = {**run.payload, 'head_sha': None}; self.db.commit()
        self.assertEqual('N/A', ci_policy_card(self.db, 'Policy Compliance Score', self.db.scalars(select(SourceRecord)).all(), project_id='p')['metric']['value'])
        self.db.delete(self.db.get(SourceRecord, 'def-1')); self.db.commit()
        card = ci_policy_card(self.db, 'Policy Compliance Score', self.db.scalars(select(SourceRecord)).all(), project_id='p')
        self.assertIn('no longer in the synced workflow inventory', card['provenance']['reason'])

    def test_workspace_scope_is_not_averaged(self):
        self.assertIn('Select a project', ci_policy_card(self.db, 'Policy Compliance Score', [], workspace_id='w')['provenance']['reason'])


if __name__ == '__main__':
    unittest.main()
