import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.compliance_review_api import router
from app.database import Base, get_db
from app.models import EvidenceArtifact, Project, User, Workspace, WorkspaceMembership
from app.schemas import Principal


class ComplianceReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        self.addCleanup(self.engine.dispose);Base.metadata.create_all(self.engine)
        self.db=Session(self.engine);self.addCleanup(self.db.close)
        self.db.add_all([User(id='u',subject='user',display_name='Tester',role='Admin'),Workspace(id='w',name='Workspace',slug='workspace'),Workspace(id='other',name='Other',slug='other')]);self.db.flush()
        config={'compliance':['Test'], 'complianceControlMappings':[{'framework':'Test','controlId':f'C{i:02}','title':f'Control {i}','evidenceSource':'sarif_report' if i%2==0 else 'sbom'} for i in range(15)]}
        self.db.add_all([WorkspaceMembership(workspace_id='w',user_id='u',role='Developer'),Project(id='p',workspace_id='w',name='Test project',slug='test',configuration=config),Project(id='foreign',workspace_id='other',name='Private',slug='foreign',configuration=config)]);self.db.flush()
        self.db.add(EvidenceArtifact(id='artifact',workspace_id='w',project_id='p',uploaded_by='u',artifact_format='sarif',kind='security_scan',file_name='sensitive-name.sarif',sha256='a'*64,byte_size=123,summary_json={'findings_total':0,'private':'must not leak'}));self.db.commit()
        app=FastAPI();app.include_router(router)
        app.dependency_overrides[current_principal]=lambda:Principal(subject='user',display_name='Tester',role='Admin')
        def dependency():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=dependency
        self.client=TestClient(app);self.addCleanup(self.client.close)

    def test_full_control_list_uses_saved_project_evidence_without_raw_artifacts(self):
        response=self.client.get('/api/projects/p/compliance-review');self.assertEqual(200,response.status_code,response.text)
        value=response.json();self.assertEqual(('p','w',True),(value['project_id'],value['workspace_id'],value['read_only']))
        project=value['projects'][0];self.assertEqual(15,len(project['controls']));self.assertEqual('8',project['metric']['value'])
        self.assertEqual([True,False],[item['evidence_present'] for item in project['controls'][:2]])
        self.assertIn('not control effectiveness',value['boundary']);self.assertNotIn('sensitive-name',response.text);self.assertNotIn('must not leak',response.text)
        self.assertEqual({'private','no-store'},{part.strip() for part in response.headers['cache-control'].split(',')})
        self.assertEqual(405,self.client.post('/api/projects/p/compliance-review',json={}).status_code)

    def test_workspace_paging_is_scoped_and_missing_or_invalid_mappings_are_not_zero(self):
        self.db.get(Project,'p').configuration={'compliance':['Test'],'complianceControlMappings':[{'bad':True}]}
        for i in range(21):self.db.add(Project(id=f'z{i:02}',workspace_id='w',name=f'Project {i}',slug=f'project-{i}',configuration={}))
        self.db.commit()
        first=self.client.get('/api/workspaces/w/compliance-review').json();self.assertEqual(20,len(first['projects']));self.assertIsNotNone(first['next_cursor'])
        second=self.client.get('/api/workspaces/w/compliance-review',params={'after':first['next_cursor']}).json();self.assertEqual(2,len(second['projects']))
        all_projects=first['projects']+second['projects'];self.assertEqual(22,len({p['project_id'] for p in all_projects}));self.assertNotIn('Private',str(all_projects))
        bad=next(p for p in all_projects if p['project_id']=='p');self.assertEqual('N/A',bad['metric']['value']);self.assertIn('invalid',bad['description'])
        empty=next(p for p in all_projects if p['project_id']=='z00');self.assertEqual('N/A',empty['metric']['value']);self.assertEqual([],empty['controls'])

    def test_workspace_membership_and_active_account_required(self):
        self.assertEqual(404,self.client.get('/api/projects/foreign/compliance-review').status_code)
        self.assertEqual(404,self.client.get('/api/workspaces/other/compliance-review').status_code)
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get('/api/projects/p/compliance-review').status_code)
        self.assertEqual(403,self.client.get('/api/workspaces/w/compliance-review').status_code)

