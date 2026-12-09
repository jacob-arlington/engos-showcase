"""Delivery decisions are explicit and tied to current sprint evidence."""
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select, text

from app import test_sprint_qa_test_set
from app.models import AcceptanceCriterion, AuditEvent, Base, Project, Requirement, SourceRecord, SprintQACriterionDecision, SprintQAPolicy, WorkspaceMembership
from app.sprint_qa_acceptance import acceptance_observation
from app.project_card_metrics import _live_source_rows, _metric_value


class SprintQAAcceptanceTests(unittest.TestCase):
    setUp = test_sprint_qa_test_set.SprintQATestSetTests.setUp
    fixture = test_sprint_qa_test_set.SprintQATestSetTests.fixture
    criteria = staticmethod(test_sprint_qa_test_set.SprintQATestSetTests.criteria)
    payload = test_sprint_qa_test_set.SprintQATestSetTests.payload
    prepare = test_sprint_qa_test_set.SprintQATestSetTests.prepare
    request_for = test_sprint_qa_test_set.SprintQATestSetTests.request_for
    ready_report = test_sprint_qa_test_set.SprintQATestSetTests.ready_report

    def test_migration_matches_model_and_refuses_to_destroy_decisions(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        name = 'sprint_qa_criterion_decisions'
        Base.metadata.create_all(engine, tables=[table for table in Base.metadata.sorted_tables if table.name != name])
        path = Path(__file__).resolve().parent.parent / 'migrations/versions/0049_sprint_qa_criterion_decisions.py'
        spec = importlib.util.spec_from_file_location('sprint_qa_acceptance_migration', path)
        migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
        self.assertEqual('0048_sprint_qa_test_set', migration.down_revision)
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        expected, actual = inspect(self.engine), inspect(engine)
        self.assertEqual({(c['name'],c['nullable']) for c in expected.get_columns(name)}, {(c['name'],c['nullable']) for c in actual.get_columns(name)})
        self.assertEqual({(i['name'],tuple(i['column_names'])) for i in expected.get_indexes(name)}, {(i['name'],tuple(i['column_names'])) for i in actual.get_indexes(name)})
        self.assertEqual({(u['name'],tuple(u['column_names'])) for u in expected.get_unique_constraints(name)}, {(u['name'],tuple(u['column_names'])) for u in actual.get_unique_constraints(name)})
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(text("INSERT INTO sprint_qa_criterion_decisions (id,workspace_id,project_id,policy_id,criterion_id,fingerprint,decision,decided_at) VALUES ('d','w','p','s','c','hash','accepted','2026-11-14 00:00:00')"))
            with self.assertRaisesRegex(RuntimeError, 'Cannot downgrade'):
                migration.downgrade()

    def test_acceptance_api_checks_membership_freshness_and_scope(self):
        self.ready_report()
        now = datetime.now(timezone.utc)
        self.db.get(Requirement, 'r').updated_at = now - timedelta(minutes=3)
        criterion = self.db.get(AcceptanceCriterion, 'empty-c')
        criterion.status = 'approved'; criterion.approved_at = now - timedelta(minutes=2)
        self.db.get(SourceRecord, 'test-work').source_updated_at = now - timedelta(minutes=3)
        self.db.commit()
        path = '/api/projects/p/sprint-qa-policies/jira-sprint/acceptance'
        listing = self.client.get(path).json()
        self.assertEqual((1, 1), (listing['total'], listing['pending']))
        row = listing['criteria'][0]
        body = {'decision': 'accepted', 'fingerprint': row['fingerprint'], 'expected_policy_version': 1}
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role = 'QA Engineer'; self.db.commit()
        self.assertEqual(403, self.client.put(path + '/empty-c', json=body).status_code)
        member.role = 'QA Lead'; self.db.commit()
        self.assertEqual(404, self.client.put(path + '/met-c', json=body).status_code)
        self.assertEqual(409, self.client.put(path + '/empty-c', json={**body, 'fingerprint':'0'*64}).status_code)
        self.assertEqual(200, self.client.put(path + '/empty-c', json=body).status_code)
        self.assertEqual((1, 0, True), tuple(self.client.get(path).json()[key] for key in ('accepted','pending','complete')))
        project = self.db.get(Project, 'p')
        def card():
            return _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertEqual(200, self.client.put(path + '/empty-c', json={**body, 'decision':'not_accepted'}).status_code)
        self.assertEqual('Blocked', card()['metric']['value'])
        self.assertTrue(any(detail['label'] == 'Delivery acceptance below limit' for detail in card()['details']))
        events = self.db.scalars(select(AuditEvent).where(AuditEvent.action == 'sprint_qa.criterion_decided')).all()
        self.assertEqual(2, len(events))
        self.db.get(SourceRecord, 'test-work').payload = {'source':'jira','description':'Revised source'}
        self.db.commit()
        self.assertTrue(self.client.get(path).json()['criteria'][0]['stale'])
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertEqual(409, self.client.put(path + '/empty-c', json=body).status_code)
        self.assertEqual(404, self.client.get('/api/projects/private/sprint-qa-policies/jira-sprint/acceptance').status_code)

    def test_wording_approval_does_not_accept_delivery_and_source_changes_invalidate_decisions(self):
        self.ready_report()
        now = datetime.now(timezone.utc)
        requirement = self.db.get(Requirement, 'r')
        requirement.updated_at = now - timedelta(minutes=3)
        criterion = self.db.get(AcceptanceCriterion, 'empty-c')
        criterion.status = 'approved'
        criterion.approved_at = now - timedelta(minutes=2)
        work = self.db.get(SourceRecord, 'test-work')
        work.source_updated_at = now - timedelta(minutes=3)
        self.db.commit()
        policy = self.db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.sprint_record_id == 'jira-sprint'))
        project = self.db.get(Project, 'p')
        def observe():
            return acceptance_observation(self.db, project, policy)
        initial = observe()
        self.assertTrue(initial['available'], initial)
        self.assertEqual((0, 1, False), (initial['accepted'], initial['pending'], initial['complete']))
        fingerprint = initial['criteria'][0]['fingerprint']
        decision = SprintQACriterionDecision(workspace_id='w', project_id='p', policy_id=policy.id,
            criterion_id=criterion.id, fingerprint=fingerprint, decision='accepted', decided_by='u', decided_at=now)
        self.db.add(decision); self.db.commit()
        self.assertEqual((1, 0, True), (observe()['accepted'], observe()['pending'], observe()['complete']))
        work.payload = {**work.payload, 'description': 'Changed source'}
        self.db.commit()
        self.assertEqual((0, 1, True), (observe()['accepted'], observe()['pending'], observe()['criteria'][0]['stale']))
        work.payload = {**work.payload, 'description': 'Original test story'}
        decision.decided_at = now + timedelta(days=1)
        self.db.commit()
        self.assertFalse(observe()['complete'])
        decision.decided_at = now
        decision.decision = 'not_accepted'
        self.db.commit()
        self.assertEqual((0, 0, True), (observe()['accepted'], observe()['pending'], observe()['complete']))
        work.source_updated_at = None
        self.db.commit()
        unavailable = observe()['criteria'][0]
        self.assertTrue(unavailable['wording_approved'])
        self.assertIsNone(unavailable['fingerprint'])
        self.assertIn('source update times', unavailable['unavailable_reason'])
        work.source_updated_at = now - timedelta(minutes=3)
        criterion.status = 'draft'; criterion.approved_at = None
        self.db.commit()
        self.assertFalse(observe()['complete'])


if __name__ == '__main__':
    unittest.main()
