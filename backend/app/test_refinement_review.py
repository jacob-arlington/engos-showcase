"""Real refinement queue semantics, scope, paging and card parity."""
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.database import Base, get_db
from app.auth import current_principal
from app.schemas import Principal
from app.models import User, Workspace, WorkspaceMembership, Project, Requirement, RISession, AcceptanceCriterion, AnalysisRun, Conflict, AuditEvent


class RefinementReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine);self.db=Session(self.engine);self.addCleanup(self.db.close)
        self.db.add_all([User(id='u',subject='reviewer',display_name='Fixture',role='Admin'),Workspace(id='w',name='Test',slug='test'),Workspace(id='foreign-w',name='Private',slug='private')]);self.db.flush()
        self.db.add_all([WorkspaceMembership(workspace_id='w',user_id='u',role='Developer'),Project(id='p',workspace_id='w',name='Project',slug='p'),Project(id='p2',workspace_id='w',name='Second',slug='p2'),Project(id='private',workspace_id='foreign-w',name='PRIVATE',slug='private')]);self.db.flush()
        for rid,pid,wid,title,description in [('r','p','w','Manual source','   '),('met','p','w','Saved checks met','Source'),('second','p2','w','Other source','Source'),('private-r','private','foreign-w','PRIVATE SOURCE','Private')]:
            self.db.add(Requirement(id=rid,workspace_id=wid,project_id=pid,created_by='u',title=title,description=description))
        self.db.flush()
        self.db.add_all([RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Manual source'),RISession(id='met-s',workspace_id='w',project_id='p',requirement_id='met',created_by='u',title='Saved checks met')]);self.db.flush()
        self.db.add_all([AcceptanceCriterion(id='empty-c',requirement_id='r',text='  '),AcceptanceCriterion(id='met-c',requirement_id='met',text='Manual non-empty criterion'),AnalysisRun(id='failed',session_id='s',requirement_id='r',status='failed'),AnalysisRun(id='completed',session_id='met-s',requirement_id='met',status='completed'),Conflict(id='open-c',requirement_id='r',summary='Manual saved conflict')]);self.db.commit()
        from app.main import app
        def database():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=database
        app.dependency_overrides[current_principal]=lambda:Principal(subject='reviewer',display_name='Fixture',role='Admin')
        self.addCleanup(app.dependency_overrides.clear);self.client=TestClient(app);self.addCleanup(self.client.close)
        self.path='/api/projects/p/refinement-review'

    def test_queue_reports_real_gaps_without_quality_or_approval_inference(self):
        response=self.client.get(self.path);self.assertEqual(200,response.status_code,response.text);body=response.json()
        self.assertEqual({'requirements':2,'queued':1,'missing_narrative':1,'missing_criteria':1,'missing_analysis':1,'with_open_conflicts':1},body['summary'])
        self.assertTrue(body['read_only']);self.assertTrue(body['gaps_only']);row=body['requirements'][0]
        self.assertEqual('r',row['id']);self.assertEqual('s',row['session_id']);self.assertEqual(['Missing title or narrative','No non-empty acceptance criteria','RI analysis not completed','Open RI conflict'],row['gaps'])
        self.assertNotIn('PRIVATE',response.text);self.assertNotIn('description',row);self.assertNotIn('score',row)

    def test_all_records_retains_totals_without_relabeling_met_checks_as_approval(self):
        response=self.client.get(self.path,params={'gaps_only':False});self.assertEqual(200,response.status_code,response.text)
        row=next(row for row in response.json()['requirements'] if row['id']=='met');self.assertEqual([],row['gaps']);self.assertEqual('draft',row['status'])
        self.assertEqual(1,response.json()['summary']['queued'])

    def test_filters_keyset_pages_keep_full_totals(self):
        for index in range(52):self.db.add(Requirement(id=f'page-{index:03}',workspace_id='w',project_id='p',created_by='u',title=f'Source {index}',description='Saved'))
        self.db.commit();first=self.client.get(self.path).json();second=self.client.get(self.path,params={'after':first['next_cursor']}).json()
        self.assertEqual(54,first['summary']['requirements']);self.assertEqual(53,first['summary']['queued']);self.assertEqual(50,len(first['requirements']));self.assertEqual(3,len(second['requirements']))
        self.assertEqual(53,len({row['id'] for row in first['requirements']+second['requirements']}))

    def test_scope_membership_and_active_account_not_admin_persona_control_access(self):
        self.assertEqual(404,self.client.get('/api/projects/private/refinement-review').status_code);self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/refinement-review').status_code)
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get(self.path).status_code);self.assertEqual(403,self.client.get('/api/workspaces/w/refinement-review').status_code)

    def test_workspace_and_project_cards_agree_with_full_queue(self):
        from app.project_card_metrics import _metric_value, _workspace_metric_value
        for path,card in [(self.path,_metric_value(self.db,self.db.get(Project,'p'),'Enhancement Queue',[],[])),('/api/workspaces/w/refinement-review',_workspace_metric_value(self.db,self.db.get(Workspace,'w'),'Enhancement Queue'))]:
            response=self.client.get(path);self.assertEqual(200,response.status_code,response.text)
            self.assertEqual(str(response.json()['summary']['queued']),card['metric']['value']);self.assertNotIn('PRIVATE',response.text)

    def test_reads_never_auto_fix_approve_or_audit_and_missing_inventory_is_empty(self):
        before=self.db.query(AuditEvent).count()
        for _ in range(2):self.assertEqual(200,self.client.get(self.path).status_code)
        self.assertEqual(before,self.db.query(AuditEvent).count());self.assertEqual('  ',self.db.get(AcceptanceCriterion,'empty-c').text)
        self.assertEqual(405,self.client.post(self.path,json={'auto_fix_all':True}).status_code)
        self.db.add(Project(id='empty',workspace_id='w',name='Empty',slug='empty'));self.db.commit()
        empty=self.client.get('/api/projects/empty/refinement-review').json();self.assertEqual(0,empty['summary']['requirements']);self.assertEqual([],empty['requirements'])

    def test_inactive_member_cannot_edit_through_existing_source_workflow(self):
        self.db.get(User,'u').is_active=False;self.db.commit()
        response=self.client.put('/api/ri/requirements/r',json={'title':'Changed title','description':'Changed source'})
        self.assertEqual(403,response.status_code,response.text);self.db.expire_all();self.assertEqual('Manual source',self.db.get(Requirement,'r').title)

    def test_inactive_member_cannot_queue_model_analysis(self):
        self.db.get(User,'u').is_active=False;self.db.commit();before=self.db.query(AnalysisRun).count()
        with patch('app.api.analyze_requirement.delay') as dispatch:
            response=self.client.post('/api/ri/sessions/s/analysis')
        self.assertEqual(403,response.status_code,response.text);self.assertFalse(dispatch.called);self.assertEqual(before,self.db.query(AnalysisRun).count())
