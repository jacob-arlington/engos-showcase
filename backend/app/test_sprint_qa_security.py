"""Sprint security findings require current source evidence and explicit review."""
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select, text

from app import test_sprint_qa_test_set
from app.models import AcceptanceCriterion, Base, IntegrationResource, Project, Requirement, SourceRecord, SprintQAPolicy, SprintQASecurityDeclaration, WorkspaceMembership
from app.project_card_metrics import _live_source_rows, _metric_value


class SprintQASecurityTests(unittest.TestCase):
    setUp = test_sprint_qa_test_set.SprintQATestSetTests.setUp
    fixture = test_sprint_qa_test_set.SprintQATestSetTests.fixture
    criteria = staticmethod(test_sprint_qa_test_set.SprintQATestSetTests.criteria)
    payload = test_sprint_qa_test_set.SprintQATestSetTests.payload
    prepare = test_sprint_qa_test_set.SprintQATestSetTests.prepare
    request_for = test_sprint_qa_test_set.SprintQATestSetTests.request_for
    ready_report = test_sprint_qa_test_set.SprintQATestSetTests.ready_report
    declaration = test_sprint_qa_test_set.SprintQATestSetTests.declaration

    def add_finding(self):
        now = datetime.now(timezone.utc)
        self.db.add_all([
            SourceRecord(id='finding', workspace_id='w', project_id='p', connection_id='github', resource_id='github-resource',
                object_type='security_finding', external_id='dependabot:7', title='Fixture package',
                source_updated_at=now-timedelta(minutes=2), ingested_at=now,
                payload={'source':'github_dependabot','state':'open','package_name':'fixture','package_ecosystem':'npm'}),
            SourceRecord(id='finding-marker', workspace_id='w', project_id='p', connection_id='github', resource_id='github-resource',
                object_type='github_dependabot_alert_sync', external_id='owner/repo', title='Finding inventory',
                source_updated_at=now, ingested_at=now, payload={'source':'github_dependabot','status':'completed',
                    'alert_inventory_complete':True,'alert_ids':['dependabot:7'],'alerts_seen':1})])
        self.db.commit()

    def test_explicit_review_scopes_current_open_findings_and_fails_closed(self):
        self.ready_report(); self.add_finding()
        request = self.request_for('security_provider', 'finding')
        self.assertEqual(201, self.client.post(self.path, json=request).status_code)
        security_path = self.path.rsplit('/evidence',1)[0] + '/security-set'
        def observation(): return self.client.get(self.path).json()['security_set']
        def card():
            project = self.db.get(Project, 'p')
            return _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        value = observation()
        self.assertTrue(value['available'], value)
        self.assertEqual((1, 1, False), (value['open_findings'], value['linked_findings'], value['declared']))
        self.assertEqual((1, 1), (value['current_sources'], value['unavailable_sources']))
        self.assertEqual('N/A', card()['metric']['value'])
        payload = {'expected_policy_version':1, 'fingerprint':value['fingerprint'], 'findings_relevant':True}
        self.assertEqual(422, self.client.put(security_path, json={**payload,'findings_relevant':False}).status_code)
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role = 'QA Engineer'; self.db.commit()
        self.assertEqual(403, self.client.put(security_path, json=payload).status_code)
        self.assertEqual(404, self.client.put('/api/projects/private/sprint-qa-policies/jira-sprint/security-set', json=payload).status_code)
        member.role = 'QA Lead'; self.db.commit()
        self.assertEqual(409, self.client.put(security_path, json={**payload,'fingerprint':'0'*64}).status_code)
        self.assertEqual(200, self.client.put(security_path, json=payload).status_code)
        self.assertEqual('Blocked', card()['metric']['value'])
        self.assertTrue(any(row['label']=='Reviewed open security findings above limit' for row in card()['details']))
        requirement = self.db.get(Requirement, 'r')
        requirement.title = 'Changed sprint requirement'; self.db.commit()
        self.assertFalse(observation()['declared'])
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertEqual(200, self.client.put(security_path, json={**payload,'fingerprint':observation()['fingerprint']}).status_code)
        finding = self.db.get(SourceRecord, 'finding')
        finding.payload = {**finding.payload, 'state':'fixed'}
        self.db.commit()
        self.assertFalse(observation()['declared'])
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertEqual(409, self.client.put(security_path, json=payload).status_code)
        value = observation()
        self.assertEqual(0, value['open_findings'])
        self.assertEqual(200, self.client.put(security_path, json={**payload,'fingerprint':value['fingerprint']}).status_code)
        self.assertEqual('N/A', card()['metric']['value'])
        marker = self.db.get(SourceRecord, 'finding-marker')
        marker.payload = {**marker.payload, 'alert_inventory_complete':False}
        self.db.commit()
        self.assertFalse(observation()['available'])
        self.assertEqual('N/A', card()['metric']['value'])
        self.assertEqual(200, self.client.delete(security_path).status_code)
        self.db.expire_all()
        self.assertEqual([], self.db.scalars(select(SprintQASecurityDeclaration)).all())

    def test_all_sprint_checks_require_complete_current_declared_scopes(self):
        self.ready_report(); self.add_finding()
        now=datetime.now(timezone.utc)
        self.db.get(SourceRecord,'finding').payload={**self.db.get(SourceRecord,'finding').payload,'state':'fixed'}
        self.db.add(SourceRecord(id='code-marker',workspace_id='w',project_id='p',connection_id='github',resource_id='github-resource',
            object_type='github_code_scanning_alert_sync',external_id='owner/repo',title='Code scanning inventory',
            source_updated_at=now,ingested_at=now,payload={'source':'github_code_scanning','status':'completed',
                'alert_inventory_complete':True,'alert_ids':[],'alerts_seen':0}))
        criterion=self.db.get(AcceptanceCriterion,'empty-c');criterion.status='approved';criterion.approved_at=now-timedelta(minutes=1)
        self.db.get(Requirement,'r').updated_at=now-timedelta(minutes=2)
        self.db.get(SourceRecord,'test-work').source_updated_at=now-timedelta(minutes=2)
        policy=self.db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.sprint_record_id=='jira-sprint'))
        policy.criteria={**policy.criteria,'minimum_test_pass_percent':50,'require_uat_signoff':False,'require_compliance_evidence':False}
        self.db.commit()
        project=self.db.get(Project,'p')
        def card(): return _metric_value(self.db,project,'Sprint QA Gate',_live_source_rows(self.db,project.id))
        def security(): return self.client.get(self.path).json()['security_set']
        acceptance_path=self.path.rsplit('/evidence',1)[0]+'/acceptance'
        a=self.client.get(acceptance_path).json()['criteria'][0]
        self.assertEqual(200,self.client.put(acceptance_path+'/empty-c',json={'expected_policy_version':1,
            'fingerprint':a['fingerprint'],'decision':'accepted'}).status_code)
        self.assertEqual(200,self.client.put(self.test_path,json=self.declaration()).status_code)
        path=self.path.rsplit('/evidence',1)[0]+'/security-set'
        s=security();self.assertTrue(s['complete_scope_available'],s)
        payload={'expected_policy_version':1,'fingerprint':s['fingerprint'],'findings_relevant':True}
        self.assertEqual(200,self.client.put(path,json=payload).status_code)
        self.assertFalse(security()['complete_scope'])
        self.assertEqual('N/A',card()['metric']['value'])
        self.assertEqual(200,self.client.put(path,json={**payload,'complete_scope':True}).status_code)
        self.assertTrue(security()['complete_scope'])
        self.assertEqual('N/A',card()['metric']['value'], 'Another selected sprint has no policy')
        self.db.get(IntegrationResource,'azure_devops-resource').selected=False;self.db.commit()
        result=card();self.assertEqual('Checks met',result['metric']['value'])
        self.assertIn('not independently verified',result['description'])
        policy.criteria={**policy.criteria,'require_uat_signoff':True};self.db.commit()
        self.assertEqual('N/A',card()['metric']['value'], 'Required UAT cannot be inferred')
        policy.criteria={**policy.criteria,'require_uat_signoff':False,'require_compliance_evidence':True};self.db.commit()
        self.assertEqual('N/A',card()['metric']['value'], 'Required compliance evidence cannot be inferred')
        policy.criteria={**policy.criteria,'require_compliance_evidence':False};self.db.commit()
        self.assertEqual('Checks met',card()['metric']['value'])
        marker=self.db.get(SourceRecord,'code-marker');marker.payload={**marker.payload,'alert_inventory_complete':False};self.db.commit()
        self.assertFalse(security()['complete_scope_available'])
        self.assertFalse(security()['complete_scope'])
        self.assertEqual('N/A',card()['metric']['value'])
        self.assertEqual(409,self.client.put(path,json={**payload,'fingerprint':security()['fingerprint'],'complete_scope':True}).status_code)

    def test_migration_matches_model_and_refuses_to_destroy_reviews(self):
        engine = create_engine('sqlite://'); self.addCleanup(engine.dispose)
        name = 'sprint_qa_security_declarations'
        Base.metadata.create_all(engine, tables=[table for table in Base.metadata.sorted_tables if table.name != name])
        path = Path(__file__).resolve().parent.parent / 'migrations/versions/0050_sprint_qa_security.py'
        spec = importlib.util.spec_from_file_location('sprint_qa_security_migration', path)
        migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
        self.assertEqual('0049_sprint_qa_acceptance', migration.down_revision)
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        expected, actual = inspect(self.engine), inspect(engine)
        self.assertEqual({(c['name'],c['nullable']) for c in expected.get_columns(name) if c['name'] != 'complete_scope'}, {(c['name'],c['nullable']) for c in actual.get_columns(name)})
        self.assertEqual({(i['name'],tuple(i['column_names'])) for i in expected.get_indexes(name)}, {(i['name'],tuple(i['column_names'])) for i in actual.get_indexes(name)})
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(text("INSERT INTO sprint_qa_security_declarations (id,workspace_id,project_id,policy_id,fingerprint,declared_at) VALUES ('d','w','p','s','hash','2026-11-14 00:00:00')"))
            with self.assertRaisesRegex(RuntimeError, 'Cannot downgrade'):
                migration.downgrade()

    def test_complete_scope_migration_preserves_partial_reviews_and_guards_complete_reviews(self):
        engine=create_engine('sqlite://');self.addCleanup(engine.dispose)
        path=Path(__file__).resolve().parent.parent/'migrations/versions/0052_sprint_qa_complete_scope.py'
        spec=importlib.util.spec_from_file_location('sprint_qa_complete_scope_migration',path)
        migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
        self.assertEqual('0051_sprint_qa_compliance',migration.down_revision)
        with engine.begin() as connection:
            connection.execute(text('CREATE TABLE sprint_qa_security_declarations (id varchar(36) PRIMARY KEY)'))
            connection.execute(text("INSERT INTO sprint_qa_security_declarations (id) VALUES ('old')"))
            with Operations.context(MigrationContext.configure(connection)): migration.upgrade()
            self.assertEqual(0,connection.scalar(text("SELECT complete_scope FROM sprint_qa_security_declarations WHERE id='old'")))
            connection.execute(text("UPDATE sprint_qa_security_declarations SET complete_scope=true WHERE id='old'"))
            with Operations.context(MigrationContext.configure(connection)):
                with self.assertRaisesRegex(RuntimeError,'Cannot downgrade'): migration.downgrade()
            connection.execute(text("UPDATE sprint_qa_security_declarations SET complete_scope=false WHERE id='old'"))
            with Operations.context(MigrationContext.configure(connection)): migration.downgrade()
            self.assertEqual('old',connection.scalar(text('SELECT id FROM sprint_qa_security_declarations')))


if __name__ == '__main__':
    unittest.main()
