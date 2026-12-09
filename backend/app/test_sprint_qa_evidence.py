"""Sprint evidence links never grant or imply a QA gate decision."""
import importlib.util
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select, text, update
from sqlalchemy.orm import Session

from app import test_sprint_qa_policy
from app.models import (AuditEvent, Base, EvidenceArtifact, IntegrationConnection, IntegrationResource, IntegrationSyncRun, Requirement,
                        SourceRecord, SprintQAEvidenceLink, SprintQAPolicy, UATAssignment, UATSession, WorkspaceMembership)


class SprintQAEvidenceTests(unittest.TestCase):
    setUp = test_sprint_qa_policy.SprintQAPolicyTests.setUp
    fixture = test_sprint_qa_policy.SprintQAPolicyTests.fixture
    criteria = staticmethod(test_sprint_qa_policy.SprintQAPolicyTests.criteria)
    payload = test_sprint_qa_policy.SprintQAPolicyTests.payload

    def prepare(self):
        self.fixture()
        result = self.client.put('/api/projects/p/sprint-qa-policies/jira-sprint', json=self.payload())
        self.assertEqual(200, result.status_code, result.text)
        self.path = '/api/projects/p/sprint-qa-policies/jira-sprint/evidence'
        self.db.add_all([
            EvidenceArtifact(id='test-file', workspace_id='w', project_id='p', uploaded_by='u',
                artifact_format='junit', kind='test_result', file_name='test.xml', sha256='1'*64, byte_size=10, summary_json={'secret': 'hidden'}),
            EvidenceArtifact(id='foreign-file', workspace_id='w', project_id='p2', uploaded_by='u',
                artifact_format='junit', kind='test_result', file_name='foreign.xml', sha256='2'*64, byte_size=10),
            EvidenceArtifact(id='security-file', workspace_id='w', project_id='p', uploaded_by='u',
                artifact_format='sarif', kind='security_scan', file_name='scan.sarif', sha256='4'*64, byte_size=10),
            SourceRecord(id='test-provider', workspace_id='w', project_id='p', connection_id='github', resource_id='github-resource',
                object_type='test_result', external_id='run-1', title='Provider run', payload={'secret': 'hidden'}),
            SourceRecord(id='security-provider', workspace_id='w', project_id='p', connection_id='github', resource_id='github-resource',
                object_type='security_scan', external_id='scan-1', title='Provider scan', payload={}),
            UATSession(id='uat', workspace_id='w', project_id='p', created_by='u', title='Test session'),
        ])
        self.db.commit()

    def request_for(self, kind, identifier):
        result = self.client.get(self.path)
        self.assertEqual(200, result.status_code, result.text)
        body = result.json()
        candidate = next(row for row in body['candidates'] if row['evidence_kind'] == kind and row['evidence_id'] == identifier)
        return {'evidence_kind': kind, 'evidence_id': identifier, 'evidence_fingerprint': candidate['fingerprint'],
                'sprint_fingerprint': body['sprint']['fingerprint'], 'expected_policy_version': body['policy_version']}

    def test_links_are_scoped_audited_and_do_not_evaluate_or_delete_source(self):
        self.prepare()
        for kind, identifier in [('test_upload', 'test-file'), ('compliance_upload', 'test-file'),
                                 ('security_upload', 'security-file'), ('test_provider', 'test-provider'),
                                 ('security_provider', 'security-provider'), ('requirement', 'r'), ('uat', 'uat')]:
            request = self.request_for(kind, identifier)
            created = self.client.post(self.path, json=request)
            self.assertEqual(201, created.status_code, created.text)
            self.assertEqual('not_evaluated', created.json()['evaluation_status'])
            self.assertEqual(409, self.client.post(self.path, json=request).status_code)
        response = self.client.get(self.path)
        self.assertEqual('no-store', response.headers['cache-control'])
        self.assertFalse(response.json()['evaluation_available'])
        self.assertNotIn('hidden', response.text)
        self.assertEqual(7, len(response.json()['links']))
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role = 'QA Engineer'; self.db.commit()
        self.assertEqual(403, self.client.delete(f"{self.path}/{response.json()['links'][0]['id']}").status_code)
        member.role = 'QA Lead'; self.db.commit()
        for link in response.json()['links']:
            self.assertEqual(200, self.client.delete(f"{self.path}/{link['id']}").status_code)
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(EvidenceArtifact, 'test-file'))
        self.assertIsNotNone(self.db.get(SourceRecord, 'test-provider'))
        self.assertIsNotNone(self.db.get(UATSession, 'uat'))
        self.assertEqual([], self.db.scalars(select(SprintQAEvidenceLink)).all())
        events = self.db.scalars(select(AuditEvent).where(AuditEvent.action.in_(['sprint_qa.evidence_linked', 'sprint_qa.evidence_unlinked']))).all()
        self.assertEqual(14, len(events))
        self.assertNotIn('hidden', str([event.__dict__ for event in events]))

    def test_current_security_findings_can_be_associated_without_a_security_verdict(self):
        self.prepare()
        now = datetime.now(timezone.utc)
        self.db.add_all([
            SourceRecord(id='finding', workspace_id='w', project_id='p', connection_id='github', resource_id='github-resource',
                object_type='security_finding', external_id='dependabot:7', title='Fixture vulnerable package',
                source_updated_at=now-timedelta(minutes=2), ingested_at=now,
                payload={'source':'github_dependabot', 'state':'open', 'package_name':'fixture', 'package_ecosystem':'npm'}),
            SourceRecord(id='finding-marker', workspace_id='w', project_id='p', connection_id='github', resource_id='github-resource',
                object_type='github_dependabot_alert_sync', external_id='owner/repo', title='Dependabot inventory',
                source_updated_at=now, ingested_at=now,
                payload={'source':'github_dependabot', 'status':'completed', 'alert_inventory_complete':True,
                         'alert_ids':['dependabot:7'], 'alerts_seen':1}),
        ])
        self.db.commit()
        request = self.request_for('security_provider', 'finding')
        self.assertEqual(201, self.client.post(self.path, json=request).status_code)
        body = self.client.get(self.path).json()
        link = next(row for row in body['links'] if row['evidence_id'] == 'finding')
        self.assertEqual('open', link['security_observation']['state'])
        self.assertIn('not established', link['security_observation']['scope'])
        self.assertFalse(body['evaluation_available'])
        finding = self.db.get(SourceRecord, 'finding')
        finding.payload = {**finding.payload, 'state':'fixed'}
        self.db.commit()
        self.assertEqual('fixed', self.client.get(self.path).json()['links'][0]['security_observation']['state'])
        marker = self.db.get(SourceRecord, 'finding-marker')
        marker.payload = {**marker.payload, 'alert_inventory_complete':False}
        self.db.commit()
        body = self.client.get(self.path).json()
        self.assertFalse(body['links'][0]['security_observation']['available'])
        self.assertNotIn('finding', [row['evidence_id'] for row in body['candidates']])
        self.assertEqual(404, self.client.post(self.path, json=request).status_code)

    def test_permissions_scope_and_concurrent_changes_fail_closed(self):
        self.prepare()
        request = self.request_for('test_upload', 'test-file')
        self.assertNotIn('foreign-file', self.client.get(self.path).text)
        self.assertEqual(404, self.client.post(self.path, json={**request, 'evidence_id': 'foreign-file'}).status_code)
        self.assertEqual(404, self.client.get('/api/projects/private/sprint-qa-policies/jira-sprint/evidence').status_code)
        self.assertEqual(404, self.client.get('/api/projects/p2/sprint-qa-policies/jira-sprint/evidence').status_code)
        self.assertEqual(409, self.client.post(self.path, json={**request, 'sprint_fingerprint': '0'*64}).status_code)
        self.assertEqual(409, self.client.post(self.path, json={**request, 'expected_policy_version': 2}).status_code)
        self.assertEqual(422, self.client.post(self.path, json={**request, 'evidence_kind': 'other'}).status_code)
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role = 'QA Engineer'; self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['can_manage'])
        self.assertEqual(403, self.client.post(self.path, json=request).status_code)
        member.role = 'QA Lead'; self.db.commit()
        self.db.get(EvidenceArtifact, 'test-file').sha256 = '3'*64; self.db.commit()
        self.assertEqual(409, self.client.post(self.path, json=request).status_code)
        provider_request = self.request_for('test_provider', 'test-provider')
        self.db.get(IntegrationResource, 'github-resource').selected = False; self.db.commit()
        self.assertEqual(404, self.client.post(self.path, json=provider_request).status_code)
        self.assertEqual([], self.client.get(self.path).json()['links'])

    def test_blocked_observation_is_per_sprint_and_is_not_a_gate_verdict(self):
        self.prepare()
        for source, blocked in [('jira', True), ('azure_devops', False)]:
            sprint = self.db.get(SourceRecord, source + '-sprint')
            sprint.payload = {**sprint.payload, 'done_mapping_available': True, 'blocked_mapping_available': True,
                'items': [{'id': 'same-id', 'key': source + '-1', 'state': 'in_progress', 'blocked': blocked}],
                'total_items': 1, 'completed_items': 0, 'in_progress_items': 1, 'not_started_items': 0,
                'unmapped_items': 0, 'blocked_items': int(blocked)}
        self.db.commit()
        body = self.client.get(self.path).json()
        self.assertFalse(body['evaluation_available'])
        self.assertEqual(1, body['blocked_observation']['blocked_items'])
        self.assertFalse(body['blocked_observation']['within_limit'])
        self.assertEqual(0, body['blocked_observation']['maximum'])
        self.assertIn('last sync', body['blocked_observation']['scope'])
        jira = self.db.get(SourceRecord, 'jira-sprint')
        original_time = jira.source_updated_at
        jira.source_updated_at = datetime.now(timezone.utc) + timedelta(days=1)
        self.db.commit()
        future = self.client.get(self.path).json()['blocked_observation']
        self.assertFalse(future['available'])
        self.assertIn('future', future['reason'])
        jira.source_updated_at = original_time
        jira.payload = {**jira.payload, 'blocked_mapping_available': False}
        self.db.commit()
        missing = self.client.get(self.path).json()['blocked_observation']
        self.assertFalse(missing['available'])
        self.assertNotIn('blocked_items', missing)
        policy = self.db.scalar(select(SprintQAPolicy))
        policy.criteria = {**policy.criteria, 'max_blocked_items': -1}
        self.db.commit()
        invalid = self.client.get(self.path).json()['blocked_observation']
        self.assertFalse(invalid['available'])
        self.assertIn('invalid', invalid['reason'])

    def test_only_valid_associated_junit_counts_are_shown_without_claiming_sprint_coverage(self):
        from app.artifact_ingestion import _junit
        self.prepare()
        started = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        xml = f'<testsuite timestamp="{started}"><testcase name="one"/><testcase name="two"><failure/></testcase><testcase name="three"><skipped/></testcase></testsuite>'.encode()
        artifact = self.db.get(EvidenceArtifact, 'test-file')
        artifact.summary_json = _junit(xml)['summary']
        self.db.commit()
        created = self.client.post(self.path, json=self.request_for('test_upload', 'test-file'))
        self.assertEqual(201, created.status_code, created.text)
        body = self.client.get(self.path).json()
        observed = body['links'][0]['test_observation']
        self.assertEqual((3, 1, 1, 1), (observed['tests'], observed['passed'], observed['failed_or_error'], observed['skipped']))
        self.assertIn('coverage has not been established', observed['scope'])
        self.assertFalse(body['evaluation_available'])
        artifact.summary_json = {**artifact.summary_json, 'passed': 99}
        self.db.commit()
        invalid = self.client.get(self.path).json()['links'][0]['test_observation']
        self.assertFalse(invalid['available'])
        self.assertNotIn('passed', invalid)

    def test_associated_github_run_requires_complete_latest_inventory(self):
        self.prepare()
        now = datetime.now(timezone.utc)
        run = self.db.get(SourceRecord, 'test-provider')
        run.external_id = 'owner/repo#42'
        run.payload = {'source':'github_actions', 'state':'completed', 'summary_complete':True,
                       'tests':4, 'passed':2, 'failures':1, 'errors':0, 'skipped':1}
        run.source_updated_at = now - timedelta(seconds=15); run.ingested_at = now
        self.db.add(SourceRecord(id='junit-marker', workspace_id='w', project_id='p', connection_id='github',
            resource_id='github-resource', object_type='github_junit_sync', external_id='owner/repo',
            source_updated_at=now - timedelta(seconds=5), ingested_at=now,
            payload={'source':'github_actions','status':'completed','test_run_ids':['owner/repo#42']}))
        self.db.commit()
        created = self.client.post(self.path, json=self.request_for('test_provider', 'test-provider'))
        self.assertEqual(201, created.status_code, created.text)
        observed = self.client.get(self.path).json()['links'][0]['test_observation']
        self.assertEqual((4, 2, 1, 1), (observed['tests'], observed['passed'], observed['failed_or_error'], observed['skipped']))
        self.assertIn('coverage has not been established', observed['scope'])
        marker = self.db.get(SourceRecord, 'junit-marker')
        marker.payload = {**marker.payload, 'status':'incomplete'}; self.db.commit()
        stale = self.client.get(self.path).json()['links'][0]['test_observation']
        self.assertFalse(stale['available']); self.assertNotIn('passed', stale)
        marker.payload = {**marker.payload, 'status':'completed'}
        run.payload = {**run.payload, 'passed':99}; self.db.commit()
        invalid = self.client.get(self.path).json()['links'][0]['test_observation']
        self.assertFalse(invalid['available']); self.assertNotIn('passed', invalid)

    def test_associated_azure_pipeline_run_requires_complete_latest_inventory(self):
        self.prepare(); now = datetime.now(timezone.utc)
        self.db.add(IntegrationConnection(id='pipeline', workspace_id='w', project_id='p', created_by='u',
            provider='azure_pipelines', external_account_id='test', auth_type='oauth', credential_ciphertext='private', settings={}, status='connected'))
        self.db.flush()
        self.db.add(IntegrationResource(id='pipeline-resource', connection_id='pipeline', resource_type='ado_project',
            external_id='pipeline-project', name='Pipeline project', selected=True, metadata_json={}))
        self.db.add(IntegrationSyncRun(id='pipeline-sync', connection_id='pipeline', status='completed',
            started_at=now-timedelta(minutes=1), completed_at=now, cursor={'selected_resources':1}))
        self.db.flush()
        base = {'workspace_id':'w', 'project_id':'p', 'connection_id':'pipeline', 'resource_id':'pipeline-resource', 'ingested_at':now}
        self.db.add_all([
            SourceRecord(**base, id='pipeline-run', object_type='test_result', external_id='42', title='Azure run',
                source_updated_at=now-timedelta(seconds=10), payload={'source':'azure_pipelines','state':'completed',
                    'automated':True,'summary_complete':True,'tests':3,'passed':2,'failed':1}),
            SourceRecord(**base, id='pipeline-marker', object_type='azure_pipeline_sync', external_id='pipeline-project',
                source_updated_at=now, payload={'source':'azure_pipelines','status':'completed',
                    'test_run_inventory_complete':True,'test_run_ids':['42'],'test_runs_seen':1}),
        ])
        self.db.commit()
        created = self.client.post(self.path, json=self.request_for('test_provider', 'pipeline-run'))
        self.assertEqual(201, created.status_code, created.text)
        observed = self.client.get(self.path).json()['links'][0]['test_observation']
        self.assertEqual((3, 2), (observed['tests'], observed['passed']))
        self.assertEqual('azure_pipelines', observed['source'])
        self.assertNotIn('skipped', observed)
        self.db.get(IntegrationSyncRun, 'pipeline-sync').status = 'failed'; self.db.commit()
        stale = self.client.get(self.path).json()['links'][0]['test_observation']
        self.assertFalse(stale['available']); self.assertNotIn('passed', stale)

    def test_uat_observation_is_session_only_and_rejects_inconsistent_decisions(self):
        self.prepare()
        created = self.client.post(self.path, json=self.request_for('uat', 'uat'))
        self.assertEqual(201, created.status_code, created.text)
        empty = self.client.get(self.path).json()['links'][0]['uat_observation']
        self.assertEqual((0, 0, 0, 0), (empty['participants'], empty['approved'], empty['rejected'], empty['pending']))
        now = datetime.now(timezone.utc)
        assignment = UATAssignment(id='assignment', session_id='uat', user_id='u', assigned_by='u',
            execution_status='passed', executed_at=now-timedelta(minutes=1), signoff_decision='approved', signed_off_at=now)
        self.db.add(assignment); self.db.commit()
        observed = self.client.get(self.path).json()['links'][0]['uat_observation']
        self.assertEqual((1, 1, 0, 0), (observed['participants'], observed['approved'], observed['rejected'], observed['pending']))
        self.assertIn('sprint-wide sign-off has not been established', observed['scope'])
        assignment.execution_status='failed'; self.db.commit()
        invalid = self.client.get(self.path).json()['links'][0]['uat_observation']
        self.assertFalse(invalid['available']); self.assertNotIn('approved', invalid)
        assignment.signoff_decision='rejected'; self.db.commit()
        rejected = self.client.get(self.path).json()['links'][0]['uat_observation']
        self.assertEqual((0, 1), (rejected['approved'], rejected['rejected']))

    def test_migration_matches_model_and_refuses_to_discard_links(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name != 'sprint_qa_evidence_links'])
        path = Path(__file__).resolve().parent.parent / 'migrations/versions/0046_sprint_qa_evidence.py'
        spec = importlib.util.spec_from_file_location('sprint_qa_evidence_migration', path)
        migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
        self.assertEqual('0045_sprint_qa_policies', migration.down_revision)
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        expected, actual = inspect(self.engine), inspect(engine)
        name = 'sprint_qa_evidence_links'
        self.assertEqual({(x['name'], x['nullable']) for x in expected.get_columns(name)}, {(x['name'], x['nullable']) for x in actual.get_columns(name)})
        self.assertEqual({(x['name'], tuple(x['column_names'])) for x in expected.get_indexes(name)}, {(x['name'], tuple(x['column_names'])) for x in actual.get_indexes(name)})
        self.assertEqual({x['name'] for x in expected.get_check_constraints(name)}, {x['name'] for x in actual.get_check_constraints(name)})
        self.assertEqual({(x['name'], tuple(x['column_names'])) for x in expected.get_unique_constraints(name)}, {(x['name'], tuple(x['column_names'])) for x in actual.get_unique_constraints(name)})
        def foreign_keys(inspector):
            return {(tuple(x['constrained_columns']), x['referred_table'], tuple(x['referred_columns']), x.get('options', {}).get('ondelete')) for x in inspector.get_foreign_keys(name)}
        self.assertEqual(foreign_keys(expected), foreign_keys(actual))
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(text("INSERT INTO sprint_qa_evidence_links (id, workspace_id, project_id, policy_id, evidence_kind, evidence_key, artifact_id, created_at) VALUES ('l', 'w', 'p', 'policy', 'test_upload', 'test_upload:a', 'a', '2026-11-14 00:00:00')"))
            with self.assertRaisesRegex(RuntimeError, 'Cannot downgrade'):
                migration.downgrade()


@unittest.skipUnless(os.getenv('ENGOS_TEST_POSTGRES_URL'), 'isolated PostgreSQL test database not provided')
class SprintQAPostgresConcurrencyTests(unittest.TestCase):
    fixture = test_sprint_qa_policy.SprintQAPolicyTests.fixture
    criteria = staticmethod(test_sprint_qa_policy.SprintQAPolicyTests.criteria)
    payload = test_sprint_qa_policy.SprintQAPolicyTests.payload

    def setUp(self):
        engine = create_engine(os.environ['ENGOS_TEST_POSTGRES_URL'])
        with engine.begin() as connection:
            connection.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        from app import test_refinement_review
        with patch.object(test_refinement_review, 'create_engine', return_value=engine):
            test_refinement_review.RefinementReviewTests.setUp(self)

    def test_policy_save_serializes_with_resource_deselection(self):
        from app import sprint_qa_api
        self.fixture()
        request = self.payload()
        locked, release, changed = threading.Event(), threading.Event(), threading.Event()
        result, errors = [], []
        original = sprint_qa_api._candidates

        def paused(db, project):
            locked.set()
            if not release.wait(8):
                raise RuntimeError('test did not release the policy request')
            return original(db, project)

        def save():
            try: result.append(self.client.put('/api/projects/p/sprint-qa-policies/jira-sprint', json=request))
            except Exception as error: errors.append(error)

        def deselect():
            try:
                with Session(self.engine) as session:
                    session.execute(update(IntegrationResource).where(IntegrationResource.id == 'jira-resource').values(selected=False))
                    session.commit()
                changed.set()
            except Exception as error: errors.append(error); changed.set()

        with patch.object(sprint_qa_api, '_candidates', side_effect=paused):
            save_thread = threading.Thread(target=save)
            change_thread = threading.Thread(target=deselect)
            save_thread.start()
            try:
                self.assertTrue(locked.wait(8), 'policy request did not lock the sprint resource')
                change_thread.start()
                self.assertFalse(changed.wait(0.3), 'deselection bypassed the policy resource lock')
            finally:
                release.set()
                save_thread.join(8)
                if change_thread.ident is not None: change_thread.join(8)
        self.assertFalse(save_thread.is_alive())
        self.assertFalse(change_thread.is_alive())
        self.assertEqual([], errors)
        self.assertEqual(200, result[0].status_code, result[0].text)
        self.assertTrue(changed.is_set())
        self.db.expire_all()
        self.assertFalse(self.db.get(IntegrationResource, 'jira-resource').selected)

        # The evidence link must also serialize against deselecting its own source.
        self.db.get(IntegrationResource, 'jira-resource').selected = True
        self.db.add(SourceRecord(id='pg-provider', workspace_id='w', project_id='p', connection_id='github', resource_id='github-resource',
            object_type='test_result', external_id='pg-run', title='Provider run', payload={}))
        self.db.commit()
        path = '/api/projects/p/sprint-qa-policies/jira-sprint/evidence'
        view = self.client.get(path).json()
        candidate = next(row for row in view['candidates'] if row['evidence_id'] == 'pg-provider')
        evidence_request = {'evidence_kind':'test_provider', 'evidence_id':'pg-provider', 'evidence_fingerprint':candidate['fingerprint'],
                            'sprint_fingerprint':view['sprint']['fingerprint'], 'expected_policy_version':view['policy_version']}
        from app import sprint_qa_evidence_api
        original_eligible = sprint_qa_evidence_api._eligible
        locked.clear(); release.clear(); changed.clear(); result.clear(); errors.clear()

        def paused_eligible(db, project, kind, evidence_id, *, lock=False):
            item = original_eligible(db, project, kind, evidence_id, lock=lock)
            if lock:
                locked.set()
                if not release.wait(8): raise RuntimeError('test did not release the evidence request')
            return item

        def link():
            try: result.append(self.client.post(path, json=evidence_request))
            except Exception as error: errors.append(error)

        def deselect_evidence():
            try:
                with Session(self.engine) as session:
                    session.execute(update(IntegrationResource).where(IntegrationResource.id == 'github-resource').values(selected=False))
                    session.commit()
                changed.set()
            except Exception as error: errors.append(error); changed.set()

        with patch.object(sprint_qa_evidence_api, '_eligible', side_effect=paused_eligible):
            link_thread = threading.Thread(target=link)
            change_thread = threading.Thread(target=deselect_evidence)
            link_thread.start()
            try:
                self.assertTrue(locked.wait(8), 'evidence request did not lock its resource')
                change_thread.start()
                self.assertFalse(changed.wait(0.3), 'deselection bypassed the evidence resource lock')
            finally:
                release.set()
                link_thread.join(8)
                if change_thread.ident is not None: change_thread.join(8)
        self.assertFalse(link_thread.is_alive())
        self.assertFalse(change_thread.is_alive())
        self.assertEqual([], errors)
        self.assertEqual(201, result[0].status_code, result[0].text)
        self.assertTrue(changed.is_set())
