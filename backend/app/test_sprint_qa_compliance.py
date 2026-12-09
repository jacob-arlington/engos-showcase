"""Sprint control evidence is selected explicitly and does not imply compliance."""
import importlib.util
from pathlib import Path
import unittest
from datetime import datetime, timedelta, timezone

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select, text

from app import test_sprint_qa_test_set
from app.models import Base, EvidenceArtifact, IntegrationResource, Project, Requirement, SourceRecord, SprintQAComplianceDeclaration, SprintQAPolicy, WorkspaceMembership
from app.project_card_metrics import _live_source_rows, _metric_value


class SprintQAComplianceTests(unittest.TestCase):
    setUp = test_sprint_qa_test_set.SprintQATestSetTests.setUp
    fixture = test_sprint_qa_test_set.SprintQATestSetTests.fixture
    criteria = staticmethod(test_sprint_qa_test_set.SprintQATestSetTests.criteria)
    payload = test_sprint_qa_test_set.SprintQATestSetTests.payload
    prepare = test_sprint_qa_test_set.SprintQATestSetTests.prepare
    request_for = test_sprint_qa_test_set.SprintQATestSetTests.request_for
    ready_report = test_sprint_qa_test_set.SprintQATestSetTests.ready_report

    def test_current_github_dependency_graph_can_support_selected_sbom_control(self):
        self.ready_report()
        project=self.db.get(Project,'p')
        project.configuration={'compliance':['Test Framework'],'complianceControlMappings':[
            {'framework':'Test Framework','controlId':'SBOM','title':'Dependency inventory','evidenceSource':'sbom'}]}
        now=datetime.now(timezone.utc)
        self.db.add(SourceRecord(id='current-graph',workspace_id='w',project_id='p',connection_id='github',resource_id='github-resource',
            object_type='github_dependency_graph',external_id='owner/repo',title='Fixture dependency graph',
            source_updated_at=now-timedelta(seconds=1),ingested_at=now,
            payload={'source':'github','status':'completed','component_count':0,'report_created_at':(now-timedelta(seconds=1)).isoformat(),
                     'dependency_graph':{'schema_version':1,'nodes':[],'edges':[]}}))
        self.db.commit()
        candidate=self.request_for('security_provider','current-graph')
        self.assertEqual(201,self.client.post(self.path,json=candidate).status_code)
        view=self.client.get(self.path).json()
        self.assertTrue(view['links'][0]['compliance_provider_observation']['available'])
        control=view['compliance_set']['controls'][0]
        self.assertTrue(control['evidence_present'])
        policy_path=self.path.rsplit('/evidence',1)[0]
        payload={'expected_policy_version':1,'fingerprint':view['compliance_set']['fingerprint'],
                 'control_keys':[control['key']],'evidence_relevant':True}
        self.assertEqual(200,self.client.put(policy_path+'/compliance-set',json=payload).status_code)
        self.assertTrue(self.client.get(self.path).json()['compliance_set']['declared'])
        self.db.get(IntegrationResource,'github-resource').selected=False;self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['compliance_set']['available'])

    def test_reviewed_control_evidence_is_scoped_and_not_compliance_certification(self):
        self.ready_report()
        project = self.db.get(Project, 'p')
        project.configuration = {'compliance':['Test Framework'], 'complianceControlMappings':[
            {'framework':'Test Framework','controlId':'T-1','title':'Scanner evidence','evidenceSource':'sarif_report'},
            {'framework':'Test Framework','controlId':'T-2','title':'Provider inventory','evidenceSource':'github_code_scanning'}]}
        artifact = self.db.get(EvidenceArtifact, 'security-file')
        artifact.summary_json = {'findings_total':0}
        self.db.commit()
        policy = self.db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.sprint_record_id == 'jira-sprint'))
        path = self.path.rsplit('/evidence',1)[0] + '/compliance-set'
        def observation(): return self.client.get(self.path).json()['compliance_set']
        def card(): return _metric_value(self.db, project, 'Sprint QA Gate', _live_source_rows(self.db, project.id))
        view = observation()
        self.assertTrue(view['available'], view)
        supported = next(row for row in view['controls'] if row['controlId']=='T-1')
        unsupported = next(row for row in view['controls'] if row['controlId']=='T-2')
        self.assertFalse(supported['evidence_present']); self.assertFalse(unsupported['supported'])
        payload = {'expected_policy_version':1,'fingerprint':view['fingerprint'],
                   'control_keys':[supported['key']],'evidence_relevant':True}
        self.assertEqual(422, self.client.put(path,json={**payload,'evidence_relevant':False}).status_code)
        self.assertEqual(422, self.client.put(path,json={**payload,'control_keys':[unsupported['key']]}).status_code)
        member=self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u'))
        member.role='QA Engineer';self.db.commit()
        self.assertEqual(403,self.client.put(path,json=payload).status_code)
        member.role='QA Lead';self.db.commit()
        self.assertEqual(200,self.client.put(path,json=payload).status_code)
        self.assertEqual((True,1), (observation()['declared'],observation()['missing_controls']))
        self.assertEqual('Blocked',card()['metric']['value'])
        self.assertTrue(any(row['label']=='Selected controls missing evidence' for row in card()['details']))
        policy.criteria={**policy.criteria,'require_compliance_evidence':False};self.db.commit()
        self.assertEqual('N/A',card()['metric']['value'])
        policy.criteria={**policy.criteria,'require_compliance_evidence':True};self.db.commit()
        self.assertEqual('Blocked',card()['metric']['value'])
        self.assertEqual(201,self.client.post(self.path,json=self.request_for('compliance_upload','security-file')).status_code)
        view=observation();self.assertFalse(view['declared']);self.assertEqual(0,view['missing_controls'])
        self.assertEqual('N/A',card()['metric']['value'])
        self.assertEqual(409,self.client.put(path,json=payload).status_code)
        payload['fingerprint']=view['fingerprint']
        self.assertEqual(200,self.client.put(path,json=payload).status_code)
        self.assertEqual(0,observation()['missing_controls'])
        self.assertEqual('N/A',card()['metric']['value'])
        requirement=self.db.get(Requirement,'r');requirement.title='Changed requirement';self.db.commit()
        self.assertFalse(observation()['declared'])
        self.assertEqual(200,self.client.delete(path).status_code)
        self.db.expire_all();self.assertEqual([],self.db.scalars(select(SprintQAComplianceDeclaration)).all())

    def test_migration_matches_model_and_refuses_to_destroy_reviews(self):
        engine=create_engine('sqlite://');self.addCleanup(engine.dispose)
        name='sprint_qa_compliance_declarations'
        Base.metadata.create_all(engine,tables=[table for table in Base.metadata.sorted_tables if table.name != name])
        path=Path(__file__).resolve().parent.parent/'migrations/versions/0051_sprint_qa_compliance.py'
        spec=importlib.util.spec_from_file_location('sprint_qa_compliance_migration',path)
        migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
        self.assertEqual('0050_sprint_qa_security',migration.down_revision)
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        expected,actual=inspect(self.engine),inspect(engine)
        self.assertEqual({(c['name'],c['nullable']) for c in expected.get_columns(name)},{(c['name'],c['nullable']) for c in actual.get_columns(name)})
        self.assertEqual({(i['name'],tuple(i['column_names'])) for i in expected.get_indexes(name)},{(i['name'],tuple(i['column_names'])) for i in actual.get_indexes(name)})
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(text("INSERT INTO sprint_qa_compliance_declarations (id,workspace_id,project_id,policy_id,control_keys,fingerprint,declared_at) VALUES ('d','w','p','s','[]','hash','2026-11-14 00:00:00')"))
            with self.assertRaisesRegex(RuntimeError,'Cannot downgrade'): migration.downgrade()


if __name__ == '__main__': unittest.main()
