"""Sprint QA policy configuration stays scoped, versioned and non-evaluating."""
import unittest
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select, text

from app.models import AuditEvent, Base, IntegrationResource, IntegrationSyncRun, Project, SourceRecord, SprintQAPolicy, WorkspaceMembership
from app.project_card_metrics import _live_source_rows, _metric_value
from app.test_sprint_release_links import SprintReleaseLinkTests


class SprintQAPolicyTests(unittest.TestCase):
    setUp = SprintReleaseLinkTests.setUp
    fixture = SprintReleaseLinkTests.fixture

    @staticmethod
    def criteria():
        return {"max_blocked_items": 0, "minimum_test_pass_percent": 90.0,
                "minimum_accepted_criteria_percent": 100.0, "max_open_security_findings": 0,
                "require_uat_signoff": True, "require_compliance_evidence": True}

    def payload(self, sprint_id="jira-sprint", version=0):
        response = self.client.get("/api/projects/p/sprint-qa-policies")
        self.assertEqual(200, response.status_code, response.text)
        sprint = next(row for row in response.json()["sprints"] if row["id"] == sprint_id)
        return {"expected_version": version, "sprint_fingerprint": sprint["fingerprint"], "criteria": self.criteria()}

    def test_save_update_conflict_and_scope(self):
        self.fixture()
        path = "/api/projects/p/sprint-qa-policies/jira-sprint"
        before = self.db.get(SourceRecord, "jira-sprint").payload.copy()
        request = self.payload()
        created = self.client.put(path, json=request)
        self.assertEqual(200, created.status_code, created.text)
        self.assertEqual(1, created.json()["version"])
        self.assertFalse(created.json()["evaluation_available"])
        self.assertEqual(409, self.client.put(path, json=request).status_code)
        updated = self.client.put(path, json=self.payload(version=1))
        self.assertEqual(200, updated.status_code, updated.text)
        self.assertEqual(2, updated.json()["version"])
        self.db.expire_all()
        self.assertEqual(before, self.db.get(SourceRecord, "jira-sprint").payload)
        self.assertEqual(1, len(self.db.scalars(select(SprintQAPolicy)).all()))
        self.assertEqual(2, len(self.db.scalars(select(AuditEvent).where(AuditEvent.action == "sprint_qa.policy_updated")).all()))
        self.assertEqual(404, self.client.get("/api/projects/private/sprint-qa-policies").status_code)
        self.assertEqual(404, self.client.put("/api/projects/p2/sprint-qa-policies/jira-sprint", json=request).status_code)

    def test_permissions_validation_and_changed_sprint_fail_closed(self):
        self.fixture()
        path = "/api/projects/p/sprint-qa-policies/jira-sprint"
        request = self.payload()
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == "u"))
        member.role = "QA Engineer"; self.db.commit()
        self.assertEqual(403, self.client.put(path, json=request).status_code)
        member.role = "QA Lead"; self.db.commit()
        for change in ({"max_blocked_items": -1}, {"max_blocked_items": True},
                       {"minimum_test_pass_percent": 101}, {"require_uat_signoff": "yes"},
                       {"unexpected": 1}):
            malformed = {**request, "criteria": {**request["criteria"], **change}}
            self.assertEqual(422, self.client.put(path, json=malformed).status_code)
        snapshot = self.db.get(SourceRecord, "jira-sprint")
        snapshot.payload = {**snapshot.payload, "items": [{"id": "1", "state": "in_progress", "blocked": False}],
            "total_items": 1, "in_progress_items": 1}
        self.db.commit()
        self.assertEqual(409, self.client.put(path, json=request).status_code)
        refreshed = self.payload()
        self.db.get(IntegrationResource, "jira-resource").selected = False; self.db.commit()
        self.assertEqual(409, self.client.put(path, json=refreshed).status_code)
        self.assertEqual([], self.db.scalars(select(SprintQAPolicy)).all())

    def test_sprint_qa_card_reports_saved_policy_without_claiming_a_verdict(self):
        self.fixture()
        project = self.db.get(Project, 'p')
        card = _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        self.assertIn({'label': 'Current sprint criteria configured', 'value': '0 / 2'}, card['details'])
        path = '/api/projects/p/sprint-qa-policies/jira-sprint'
        self.assertEqual(200, self.client.put(path, json=self.payload()).status_code)
        card = _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        self.assertEqual('N/A', card['metric']['value'])
        self.assertIn({'label': 'Current sprint criteria configured', 'value': '1 / 2'}, card['details'])
        self.assertIn('evaluation', card['status_line'].lower())
        self.assertNotIn('No sprint-bound QA gate policy', card['description'])
        self.assertNotIn('PASSED', card['status_line'])

    def test_blocked_limit_breach_is_reported_without_claiming_other_checks_passed(self):
        self.fixture()
        sprint = self.db.get(SourceRecord, 'jira-sprint')
        sprint.payload = {**sprint.payload, 'done_mapping_available': True, 'blocked_mapping_available': True,
            'items': [{'id': 'issue-1', 'state': 'in_progress', 'blocked': True}],
            'total_items': 1, 'completed_items': 0, 'in_progress_items': 1, 'not_started_items': 0,
            'unmapped_items': 0, 'blocked_items': 1}
        self.db.commit()
        path = '/api/projects/p/sprint-qa-policies/jira-sprint'
        self.assertEqual(200, self.client.put(path, json=self.payload()).status_code)
        project = self.db.get(Project, 'p')
        def card():
            return _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        result = card()
        self.assertEqual('Blocked', result['metric']['value'])
        self.assertIn('1 sprint exceeds', result['status_line'])
        self.assertIn('other', result['description'].lower())
        self.assertIn('not evaluated', result['description'].lower())
        self.assertTrue(any('1' in row['value'] and '0' in row['value'] for row in result['details'] if row['label'] == 'Blocked-item limit exceeded'))
        policy = self.db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.sprint_record_id == 'jira-sprint'))
        policy.criteria = {**policy.criteria, 'max_blocked_items': 1}
        self.db.commit()
        self.assertEqual('N/A', card()['metric']['value'])
        policy.criteria = {**policy.criteria, 'max_blocked_items': True}
        self.db.commit()
        self.assertEqual('N/A', card()['metric']['value'])
        policy.criteria = {**policy.criteria, 'max_blocked_items': 0}
        sprint.payload = {**sprint.payload, 'blocked_mapping_available': False}
        self.db.commit()
        self.assertEqual('N/A', card()['metric']['value'])
        sprint.payload = {**sprint.payload, 'blocked_mapping_available': True}
        sync = self.db.get(IntegrationSyncRun, 'jira-sync')
        sync.started_at = datetime.now(timezone.utc) - timedelta(hours=25, minutes=1)
        sync.completed_at = datetime.now(timezone.utc) - timedelta(hours=25)
        self.db.commit()
        self.assertEqual('N/A', card()['metric']['value'])
        sync.started_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        sync.completed_at = datetime.now(timezone.utc)
        sprint.source_updated_at = datetime.now(timezone.utc) + timedelta(days=1)
        self.db.commit()
        self.assertEqual('N/A', card()['metric']['value'])

    def test_migration_matches_model_and_will_not_discard_policies(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine, tables=[table for table in Base.metadata.sorted_tables if table.name != "sprint_qa_policies"])
        path = Path(__file__).resolve().parent.parent / "migrations/versions/0045_sprint_qa_policies.py"
        spec = importlib.util.spec_from_file_location("sprint_qa_policy_migration", path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.assertEqual("0044_sprint_release_links", migration.down_revision)
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        expected, actual = inspect(self.engine), inspect(engine)
        name = "sprint_qa_policies"
        self.assertEqual({(x["name"], x["nullable"]) for x in expected.get_columns(name)}, {(x["name"], x["nullable"]) for x in actual.get_columns(name)})
        self.assertEqual({(x["name"], tuple(x["column_names"])) for x in expected.get_indexes(name)}, {(x["name"], tuple(x["column_names"])) for x in actual.get_indexes(name)})
        self.assertEqual({x["name"] for x in expected.get_check_constraints(name)}, {x["name"] for x in actual.get_check_constraints(name)})
        self.assertEqual({(x["name"], tuple(x["column_names"])) for x in expected.get_unique_constraints(name)}, {(x["name"], tuple(x["column_names"])) for x in actual.get_unique_constraints(name)})
        def foreign_keys(inspector):
            return {(tuple(x["constrained_columns"]), x["referred_table"], tuple(x["referred_columns"]), x.get("options", {}).get("ondelete")) for x in inspector.get_foreign_keys(name)}
        self.assertEqual(foreign_keys(expected), foreign_keys(actual))
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(text("INSERT INTO sprint_qa_policies (id, workspace_id, project_id, sprint_record_id, criteria, version, updated_at) VALUES ('policy', 'w', 'p', 's', '{}', 1, '2026-11-14 00:00:00')"))
            with self.assertRaisesRegex(RuntimeError, "Cannot downgrade"):
                migration.downgrade()


if __name__ == "__main__":
    unittest.main()
