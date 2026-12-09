"""Automation Impact multiplies measured successful runs by a manager-declared baseline."""
from datetime import timedelta
import unittest

from sqlalchemy import select

from app.automation_baseline_api import automation_impact_card, router
from app.models import AgentTaskRun, AuditEvent, Project
from app.project_card_metrics import live_card_metrics
from app.test_ci_policy_api import CIPolicyApiTests


class AutomationBaselineTests(CIPolicyApiTests):
    def setUp(self):
        super().setUp()
        from app.database import Base
        Base.metadata.create_all(self.engine, tables=[Base.metadata.tables[name] for name in ['automation_baselines', 'agent_task_runs']])
        self.client.app.include_router(router)
        self.db.add_all([
            AgentTaskRun(id='t1', workspace_id='w', project_id='p', task_type='ri_analysis', source_id='s1', status='completed', completed_at=self.now - timedelta(days=1)),
            AgentTaskRun(id='t2', workspace_id='w', project_id='p', task_type='ri_analysis', source_id='s2', status='failed', completed_at=self.now - timedelta(days=1)),
            AgentTaskRun(id='t3', workspace_id='w', project_id='p', task_type='ri_analysis', source_id='s3', status='completed', completed_at=self.now - timedelta(days=45)),
        ])
        self.db.commit()

    def approve(self, minutes, version=0):
        return self.client.post('/api/projects/p/automation-baseline', json={'expected_version': version,
            'rationale': 'Manual regression pass and requirement review times.', 'definition': {'minutes': minutes}})

    def test_card_needs_an_approved_baseline_and_counts_only_successful_recent_runs(self):
        self.assertEqual('N/A', automation_impact_card(self.db, 'Automation Impact', [], project_id='p')['metric']['value'])
        listing = self.client.get('/api/projects/p/automation-baseline').json()
        self.assertIn('github_workflow:acme/engos:1', [item['id'] for item in listing['activities']])
        self.subject = 'viewer'
        self.assertEqual(403, self.approve({'engos_task:ri_analysis': 30}).status_code)
        self.subject = 'u'
        self.assertEqual(422, self.approve({'github_workflow:acme/engos:99': 30}).status_code)
        self.assertEqual(422, self.approve({'engos_task:ri_analysis': 0}).status_code)
        self.assertEqual(200, self.approve({'engos_task:ri_analysis': 30, 'github_workflow:acme/engos:1': 45}).status_code)
        self.assertEqual(409, self.approve({'engos_task:ri_analysis': 30}).status_code)
        self.db.expire_all()
        card = live_card_metrics(self.db, self.db.get(Project, 'p'), ['Automation Impact'])[0]
        # One recent completed RI task at 30 min, plus the fixture's four successful workflow-1 runs at 45 min.
        runs = sum(1 for row in ['run-1', 'run-3', 'run-5', 'run-6'])
        self.assertEqual(f"{(30 + runs * 45) / 60:.1f} h", card['metric']['value'])
        self.assertIn('not a cost or ROI figure', card['description'])
        self.assertIn({'label': 'EngOS RI analysis', 'value': '1 successful runs × 30 min'}, card['details'])
        self.assertTrue(self.db.scalar(select(AuditEvent).where(AuditEvent.action == 'automation_baseline.approved')))

    def test_workspace_scope_is_na(self):
        self.assertIn('Select a project', automation_impact_card(self.db, 'Automation Impact', [], workspace_id='w')['provenance']['reason'])


if __name__ == '__main__':
    unittest.main()
