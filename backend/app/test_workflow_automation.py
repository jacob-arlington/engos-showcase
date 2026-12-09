"""Workflow Automation reports synced workflow definitions and their measured runs only."""
from datetime import datetime, timedelta, timezone
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import IntegrationConnection, IntegrationResource, Project, SourceRecord, User, Workspace
from app.project_card_metrics import live_card_metrics
from app.workflow_automation import workflow_automation_card


class WorkflowAutomationCardTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        names = ['users', 'workspaces', 'projects', 'integration_connections', 'integration_resources', 'integration_sync_runs',
                 'source_records', 'evidence_artifacts']
        Base.metadata.create_all(self.engine, tables=[Base.metadata.tables[name] for name in names])
        self.db = Session(self.engine); self.addCleanup(self.db.close)
        self.now = datetime.now(timezone.utc)
        self.db.add_all([User(id='u', subject='u', display_name='Manager'), Workspace(id='w', name='EngOS', slug='engos')]); self.db.flush()
        self.db.add(Project(id='p', workspace_id='w', name='EngOS', slug='engos')); self.db.flush()
        self.db.add(IntegrationConnection(id='c', workspace_id='w', project_id='p', created_by='u', provider='github',
            external_account_id='fixture', auth_type='github_app', credential_ciphertext='', status='connected')); self.db.flush()
        self.db.add(IntegrationResource(id='repo', connection_id='c', resource_type='repository', external_id='acme/engos', name='engos', selected=True))
        self.db.flush()

    def row(self, id, kind, external_id, title, payload, age=timedelta(days=1)):
        return SourceRecord(id=id, workspace_id='w', project_id='p', connection_id='c', resource_id='repo', object_type=kind,
            external_id=external_id, title=title, payload=payload, source_created_at=self.now - age,
            source_updated_at=self.now - timedelta(minutes=5), ingested_at=self.now)

    def definitions(self):
        return [
            self.row('def-1', 'pipeline_definition', 'acme/engos:1', 'CI', {'source': 'github_actions', 'workflow_id': '1', 'workflow_path': '.github/workflows/ci.yml', 'workflow_state': 'active'}),
            self.row('def-2', 'pipeline_definition', 'acme/engos:2', 'Nightly', {'source': 'github_actions', 'workflow_id': '2', 'workflow_path': '.github/workflows/nightly.yml', 'workflow_state': 'active'}),
            self.row('def-3', 'pipeline_definition', 'acme/engos:3', 'Old', {'source': 'github_actions', 'workflow_id': '3', 'workflow_path': '.github/workflows/old.yml', 'workflow_state': 'disabled_manually'}),
        ]

    def run_row(self, run_id, workflow, conclusion, event='push', age=timedelta(days=1)):
        return self.row('run-' + run_id, 'pipeline_run', run_id, 'run ' + run_id, {
            'source': 'github_actions', 'status': 'completed' if conclusion else 'in_progress', 'conclusion': conclusion,
            'branch': 'main', 'event': event, 'workflow_id': workflow, 'head_sha': 'a' * 40, 'run_attempt': 1}, age)

    def marker(self, ids):
        return self.row('marker', 'github_actions_run_sync', 'acme/engos', 'sync', {'source': 'github_actions', 'status': 'completed',
            'run_ids': ids, 'run_window_complete': True, 'run_history_complete': True, 'runs_seen': len(ids), 'provider_total_count': len(ids)})

    def test_counts_active_definitions_and_their_recent_runs(self):
        runs = [self.run_row('1', '1', 'success'), self.run_row('2', '1', 'failure', 'pull_request'), self.run_row('3', '1', None),
                self.run_row('4', '3', 'success'), self.run_row('5', '1', 'success', age=timedelta(days=45))]
        self.db.add_all(self.definitions() + runs + [self.marker([str(i) for i in range(1, 6)])]); self.db.commit()
        card = live_card_metrics(self.db, self.db.get(Project, 'p'), ['Workflow Automation'])[0]
        self.assertEqual('2', card['metric']['value'])
        self.assertEqual('active workflows', card['metric']['label'])
        details = {item['label']: item['value'] for item in card['details']}
        self.assertEqual('1 of 2', details['Active workflows that ran in the last 30 days'])
        self.assertEqual('3', details['Runs in the last 30 days'])  # disabled workflow and 45-day-old run excluded
        self.assertEqual('1', details['Disabled workflows (not counted)'])
        self.assertIn('3 runs · 1 succeeded · 1 failed · 1 in progress', details['Workflow: CI'])
        self.assertIn('0 runs', details['Workflow: Nightly'])
        self.assertEqual('push 2, pull_request 1', details['Run triggers'])

    def test_na_without_inventory_or_run_window(self):
        rows = []
        self.assertEqual('N/A', workflow_automation_card('Workflow Automation', rows, project_id='p')['metric']['value'])
        self.db.add_all(self.definitions()); self.db.commit()
        card = live_card_metrics(self.db, self.db.get(Project, 'p'), ['Workflow Automation'])[0]
        self.assertEqual('N/A', card['metric']['value'])
        self.assertIn('Sync the selected GitHub repository', card['description'])

    def test_workspace_scope_is_not_combined(self):
        self.assertEqual('N/A', workflow_automation_card('Workflow Automation', [], workspace_id='w')['metric']['value'])


if __name__ == '__main__':
    unittest.main()
