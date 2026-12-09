"""A declared sprint test set is scoped, explicit and invalidated by change."""
from datetime import datetime, timedelta, timezone
import importlib.util
import os
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select, text, update
from sqlalchemy.orm import Session

from app import test_sprint_qa_evidence
from app.artifact_ingestion import _junit
from app.models import (AcceptanceCriterion, Base, EvidenceArtifact, IntegrationResource, IntegrationSyncRun, Project, Requirement, SourceRecord,
                        SprintQAItemRequirementLink, SprintQAPolicy, SprintQATestSetDeclaration, WorkspaceMembership)
from app.project_card_metrics import _live_source_rows, _metric_value


class SprintQATestSetTests(unittest.TestCase):
    setUp = test_sprint_qa_evidence.SprintQAEvidenceTests.setUp
    fixture = test_sprint_qa_evidence.SprintQAEvidenceTests.fixture
    criteria = staticmethod(test_sprint_qa_evidence.SprintQAEvidenceTests.criteria)
    payload = test_sprint_qa_evidence.SprintQAEvidenceTests.payload
    prepare = test_sprint_qa_evidence.SprintQAEvidenceTests.prepare
    request_for = test_sprint_qa_evidence.SprintQAEvidenceTests.request_for

    def ready_report(self):
        self.prepare()
        sprint = self.db.get(SourceRecord, 'jira-sprint')
        sprint.payload = {**sprint.payload, 'done_mapping_available': True, 'blocked_mapping_available': True,
            'items': [{'id': 'J-1', 'key': 'J-1', 'title': 'Test story', 'state': 'in_progress', 'blocked': False}],
            'total_items': 1, 'completed_items': 0, 'in_progress_items': 1, 'not_started_items': 0,
            'unmapped_items': 0, 'blocked_items': 0}
        started = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self.db.get(EvidenceArtifact, 'test-file').summary_json = _junit(
            f'<testsuite timestamp="{started}"><testcase name="a"/><testcase name="b"><failure/></testcase></testsuite>'.encode())['summary']
        self.db.get(AcceptanceCriterion, 'empty-c').text = 'Disposable test criterion'
        policy = self.db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.sprint_record_id == 'jira-sprint'))
        self.db.add(SprintQAItemRequirementLink(id='test-item-link', workspace_id='w', project_id='p', policy_id=policy.id,
            item_id='J-1', requirement_id='r', created_by='u'))
        now = datetime.now(timezone.utc)
        self.db.get(IntegrationSyncRun, 'jira-sync').cursor = {'selected_resources': 2}
        self.db.add(IntegrationResource(id='jira-project', connection_id='jira', resource_type='board_project',
            external_id='project', name='Test project', selected=True, metadata_json={}))
        self.db.flush()
        common = {'workspace_id':'w', 'project_id':'p', 'connection_id':'jira', 'resource_id':'jira-project',
                  'source_updated_at':now, 'ingested_at':now}
        self.db.add_all([
            SourceRecord(**common, id='test-work', object_type='work_item', external_id='J-1', title='Test story',
                         payload={'source':'jira', 'description':'Original test story'}),
            SourceRecord(**common, id='test-work-marker', object_type='work_item_sync', external_id='project', title='Inventory',
                         payload={'source':'jira', 'status':'completed', 'work_item_inventory_complete':True, 'work_item_ids':['J-1']})])
        self.db.commit()
        self.assertEqual(201, self.client.post(self.path, json=self.request_for('test_upload', 'test-file')).status_code)
        self.test_path = self.path.rsplit('/evidence', 1)[0] + '/test-set'

    def declaration(self):
        evidence = self.client.get(self.path).json()
        return {'expected_policy_version': evidence['policy_version'], 'fingerprint': evidence['test_set']['fingerprint'],
                'complete_and_nonoverlapping': True}

    def test_declaration_is_explicit_scoped_and_invalidated_by_changes(self):
        self.ready_report()
        initial = self.client.get(self.path).json()['test_set']
        self.assertTrue(initial['available'], initial)
        self.assertEqual((2, 1, False), (initial['tests'], initial['passed'], initial['declared']))
        request = self.declaration()
        self.assertEqual(422, self.client.put(self.test_path, json={**request, 'complete_and_nonoverlapping': False}).status_code)
        self.assertEqual(409, self.client.put(self.test_path, json={**request, 'fingerprint': '0'*64}).status_code)
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role = 'QA Engineer'; self.db.commit()
        self.assertEqual(403, self.client.put(self.test_path, json=request).status_code)
        member.role = 'QA Lead'; self.db.commit()
        self.assertEqual(200, self.client.put(self.test_path, json=request).status_code)
        self.assertTrue(self.client.get(self.path).json()['test_set']['declared'])
        requirement = self.db.get(Requirement, 'r')
        old_title = requirement.title
        requirement.title = 'Revised requirement'
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['test_set']['declared'])
        requirement.title = old_title
        self.db.commit()
        self.assertTrue(self.client.get(self.path).json()['test_set']['declared'])
        work_item = self.db.get(SourceRecord, 'test-work')
        work_item.payload = {**work_item.payload, 'description': 'Changed test story'}
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['test_set']['declared'])
        sprint = self.db.get(SourceRecord, 'jira-sprint')
        sprint.payload = {**sprint.payload, 'items': [{'id': 'J-2', 'state': 'in_progress', 'blocked': False}]}
        self.db.commit()
        changed = self.client.get(self.path).json()['test_set']
        self.assertFalse(changed['declared'])
        self.assertTrue(changed['has_declaration'])
        self.assertEqual(409, self.client.put(self.test_path, json=request).status_code)
        self.assertEqual(200, self.client.delete(self.test_path).status_code)
        self.assertEqual([], self.db.scalars(select(SprintQATestSetDeclaration)).all())

    def test_test_rate_blocks_only_after_current_declaration(self):
        self.ready_report()
        project = self.db.get(Project, 'p')
        def card():
            return _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertEqual(200, self.client.put(self.test_path, json=self.declaration()).status_code)
        result = card()
        self.assertEqual('Blocked', result['metric']['value'])
        self.assertTrue(any(row['label'] == 'Test pass rate below limit' and '50' in row['value'] for row in result['details']))
        self.assertIn('other', result['description'].lower())
        artifact = self.db.get(EvidenceArtifact, 'test-file')
        original = artifact.summary_json.copy()
        artifact.summary_json = {**original, 'passed': 2, 'failures': 0}
        self.db.commit()
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertFalse(self.client.get(self.path).json()['test_set']['declared'])
        artifact.summary_json = original
        self.db.commit()
        self.db.get(IntegrationResource, 'jira-resource').selected = False
        self.db.commit()
        self.assertEqual('N/A', card()['metric']['value'])

    def test_reports_without_execution_time_cannot_be_declared(self):
        self.ready_report()
        artifact = self.db.get(EvidenceArtifact, 'test-file')
        artifact.summary_json = {**artifact.summary_json, 'execution_started_at': None}
        self.db.commit()
        result = self.client.get(self.path).json()['test_set']
        self.assertFalse(result['available'])
        self.assertFalse(result['declared'])

    def test_declaration_requires_current_item_inventory_and_identifiable_author(self):
        self.ready_report()
        self.assertEqual(200, self.client.put(self.test_path, json=self.declaration()).status_code)
        declaration = self.db.scalar(select(SprintQATestSetDeclaration))
        declaration.declared_by = None
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['test_set']['declared'])
        work_item = self.db.get(SourceRecord, 'test-work')
        work_item.ingested_at = datetime.now(timezone.utc) - timedelta(days=2)
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['test_set']['available'])

    def test_provider_runs_require_current_complete_inventory(self):
        self.ready_report()
        now = datetime.now(timezone.utc)
        run = self.db.get(SourceRecord, 'test-provider')
        run.external_id = 'owner/repo#42'
        run.payload = {'source':'github_actions', 'state':'completed', 'summary_complete':True,
                       'tests':4, 'passed':2, 'failures':1, 'errors':0, 'skipped':1}
        run.source_updated_at = now - timedelta(seconds=15)
        run.ingested_at = now
        self.db.add(SourceRecord(id='test-set-junit-marker', workspace_id='w', project_id='p', connection_id='github',
            resource_id='github-resource', object_type='github_junit_sync', external_id='owner/repo',
            source_updated_at=now - timedelta(seconds=5), ingested_at=now,
            payload={'source':'github_actions', 'status':'completed', 'test_run_ids':['owner/repo#42']}))
        self.db.commit()
        self.assertEqual(201, self.client.post(self.path, json=self.request_for('test_provider', 'test-provider')).status_code)
        observation = self.client.get(self.path).json()['test_set']
        self.assertTrue(observation['available'], observation)
        self.assertEqual((2, 6, 3), (observation['reports'], observation['tests'], observation['passed']))
        self.assertEqual(200, self.client.put(self.test_path, json=self.declaration()).status_code)
        marker = self.db.get(SourceRecord, 'test-set-junit-marker')
        marker.payload = {**marker.payload, 'status':'incomplete'}
        self.db.commit()
        invalid = self.client.get(self.path).json()['test_set']
        self.assertFalse(invalid['available'])
        self.assertTrue(invalid['has_declaration'])
        self.assertFalse(invalid['declared'])

    def test_migration_matches_model_and_preserves_declarations(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine, tables=[table for table in Base.metadata.sorted_tables if table.name != 'sprint_qa_test_set_declarations'])
        path = Path(__file__).resolve().parent.parent / 'migrations/versions/0048_sprint_qa_test_set.py'
        spec = importlib.util.spec_from_file_location('sprint_qa_test_set_migration', path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.assertEqual('0047_sprint_qa_item_links', migration.down_revision)
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        name = 'sprint_qa_test_set_declarations'
        expected, actual = inspect(self.engine), inspect(engine)
        self.assertEqual({(x['name'], x['nullable']) for x in expected.get_columns(name)}, {(x['name'], x['nullable']) for x in actual.get_columns(name)})
        self.assertEqual({(x['name'], tuple(x['column_names'])) for x in expected.get_indexes(name)}, {(x['name'], tuple(x['column_names'])) for x in actual.get_indexes(name)})
        self.assertEqual({(x['name'], tuple(x['column_names'])) for x in expected.get_unique_constraints(name)},
                         {(x['name'], tuple(x['column_names'])) for x in actual.get_unique_constraints(name)})
        def foreign_keys(inspector):
            return {(tuple(x['constrained_columns']), x['referred_table'], tuple(x['referred_columns']), x.get('options', {}).get('ondelete'))
                    for x in inspector.get_foreign_keys(name)}
        self.assertEqual(foreign_keys(expected), foreign_keys(actual))
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(text("INSERT INTO sprint_qa_test_set_declarations (id,workspace_id,project_id,policy_id,fingerprint,declared_at) VALUES ('d','w','p','s','hash','2026-11-14 00:00:00')"))
            with self.assertRaisesRegex(RuntimeError, 'Cannot downgrade'):
                migration.downgrade()


@unittest.skipUnless(os.getenv('ENGOS_TEST_POSTGRES_URL'), 'isolated PostgreSQL test database not provided')
class SprintQATestSetPostgresConcurrencyTests(unittest.TestCase):
    setUp = test_sprint_qa_evidence.SprintQAPostgresConcurrencyTests.setUp
    fixture = SprintQATestSetTests.fixture
    criteria = staticmethod(SprintQATestSetTests.criteria)
    payload = SprintQATestSetTests.payload
    prepare = SprintQATestSetTests.prepare
    request_for = SprintQATestSetTests.request_for
    ready_report = SprintQATestSetTests.ready_report
    declaration = SprintQATestSetTests.declaration

    def test_declaration_serializes_with_work_item_resource_deselection(self):
        from app import sprint_qa_evidence_api
        self.ready_report()
        request = self.declaration()
        locked, release, changed = threading.Event(), threading.Event(), threading.Event()
        result, errors = [], []
        original = sprint_qa_evidence_api.test_set_observation

        def paused(db, project, policy):
            locked.set()
            if not release.wait(8):
                raise RuntimeError('test did not release the declaration request')
            return original(db, project, policy)

        def declare():
            try: result.append(self.client.put(self.test_path, json=request))
            except Exception as error: errors.append(error)

        def deselect():
            try:
                with Session(self.engine) as session:
                    session.execute(update(IntegrationResource).where(IntegrationResource.id == 'jira-project').values(selected=False))
                    session.commit()
                changed.set()
            except Exception as error: errors.append(error); changed.set()

        with patch.object(sprint_qa_evidence_api, 'test_set_observation', side_effect=paused):
            save_thread, change_thread = threading.Thread(target=declare), threading.Thread(target=deselect)
            save_thread.start()
            try:
                self.assertTrue(locked.wait(8), 'declaration did not acquire the source locks')
                change_thread.start()
                self.assertFalse(changed.wait(0.3), 'work-item resource deselection bypassed the declaration lock')
            finally:
                release.set()
                save_thread.join(8)
                if change_thread.ident is not None: change_thread.join(8)
        self.assertFalse(save_thread.is_alive())
        self.assertFalse(change_thread.is_alive())
        self.assertEqual([], errors)
        self.assertEqual(200, result[0].status_code, result[0].text)
        self.assertTrue(changed.is_set())
        self.assertFalse(self.client.get(self.path).json()['test_set']['available'])


if __name__ == '__main__':
    unittest.main()
