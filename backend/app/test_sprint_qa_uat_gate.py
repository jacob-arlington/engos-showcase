"""Sprint UAT checks use explicit, current requirement-bound sign-offs."""
from datetime import datetime, timedelta, timezone
import unittest
from sqlalchemy import select

from app import test_sprint_qa_test_set
from app.models import AcceptanceCriterion, Project, Requirement, SourceRecord, SprintQAPolicy, UATAssignment, UATSession
from app.project_card_metrics import _live_source_rows, _metric_value


class SprintQAUATGateTests(unittest.TestCase):
    setUp = test_sprint_qa_test_set.SprintQATestSetTests.setUp
    fixture = test_sprint_qa_test_set.SprintQATestSetTests.fixture
    criteria = staticmethod(test_sprint_qa_test_set.SprintQATestSetTests.criteria)
    payload = test_sprint_qa_test_set.SprintQATestSetTests.payload
    prepare = test_sprint_qa_test_set.SprintQATestSetTests.prepare
    request_for = test_sprint_qa_test_set.SprintQATestSetTests.request_for
    ready_report = test_sprint_qa_test_set.SprintQATestSetTests.ready_report

    def test_rejected_requirement_signoff_blocks_only_when_current_and_required(self):
        self.ready_report()
        now = datetime.now(timezone.utc)
        requirement = self.db.get(Requirement, 'r')
        requirement.updated_at = now - timedelta(hours=1)
        criterion = self.db.get(AcceptanceCriterion, 'empty-c')
        criterion.status = 'approved'; criterion.approved_at = now - timedelta(minutes=1)
        self.db.get(SourceRecord, 'test-work').source_updated_at = now - timedelta(minutes=2)
        session = self.db.get(UATSession, 'uat')
        session.requirement_id = 'r'; session.status = 'completed'; session.created_at = now - timedelta(minutes=2)
        policy = self.db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.sprint_record_id == 'jira-sprint'))
        policy.criteria = {**policy.criteria, 'require_uat_signoff': True}
        self.db.add(UATAssignment(id='uat-gate-assignment', session_id='uat', user_id='u', assigned_by='u',
            execution_status='failed', executed_at=now-timedelta(seconds=30),
            signoff_decision='rejected', signed_off_at=now-timedelta(seconds=10), created_at=now-timedelta(minutes=2)))
        self.db.commit()
        project = self.db.get(Project, 'p')
        def card():
            return _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertEqual(201, self.client.post(self.path, json=self.request_for('uat', 'uat')).status_code)
        check = self.client.get(self.path).json()['uat_gate']
        self.assertEqual('rejected', check['status'], check)
        self.assertEqual(1, check['rejected_signoffs'])
        self.assertEqual('Blocked', card()['metric']['value'])
        self.assertTrue(any(row['label'] == 'UAT sign-off rejected' for row in card()['details']))
        session.requirement_id = None
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['uat_gate']['available'])
        self.assertEqual('N/A', card()['metric']['value'])
        session.requirement_id = 'r'
        requirement.updated_at = now
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['uat_gate']['available'])
        self.assertEqual('N/A', card()['metric']['value'])
        requirement.updated_at = now - timedelta(hours=1)
        assignment = self.db.get(UATAssignment, 'uat-gate-assignment')
        assignment.signed_off_at = now + timedelta(days=1)
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['uat_gate']['available'])
        self.assertEqual('N/A', card()['metric']['value'])
        assignment.signed_off_at = now - timedelta(seconds=10)
        policy.criteria = {**policy.criteria, 'require_uat_signoff': False}
        self.db.commit()
        self.assertEqual('not_required', self.client.get(self.path).json()['uat_gate']['status'])
        self.assertEqual('N/A', card()['metric']['value'])
        policy.criteria = {**policy.criteria, 'require_uat_signoff': True}
        self.db.commit()
        self.assertEqual('Blocked', card()['metric']['value'])
        work_item = self.db.get(SourceRecord, 'test-work')
        work_item.source_updated_at = now
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['uat_gate']['available'])
        self.assertEqual('N/A', card()['metric']['value'])
        work_item.source_updated_at = now - timedelta(minutes=2)
        assignment.execution_status = 'passed'; assignment.signoff_decision = 'approved'
        self.db.commit()
        self.assertEqual('approved', self.client.get(self.path).json()['uat_gate']['status'])
        self.assertEqual('N/A', card()['metric']['value'])
        session.status = 'active'; assignment.execution_status = 'not_started'; assignment.executed_at = None
        assignment.signoff_decision = None; assignment.signed_off_at = None
        self.db.commit()
        self.assertEqual('pending', self.client.get(self.path).json()['uat_gate']['status'])
        self.assertEqual('N/A', card()['metric']['value'])
        criterion.status = 'draft'; criterion.approved_at = None
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['uat_gate']['available'])
        self.assertEqual('N/A', card()['metric']['value'])


if __name__ == '__main__':
    unittest.main()
