"""Scope, saved evidence and paging checks for the real conflict review."""
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.database import Base, get_db
from app.auth import current_principal
from app.schemas import Principal
from app.models import User, Workspace, Project, Requirement, RISession, AnalysisRun, Conflict, WorkspaceMembership, AuditEvent, now_utc
from app.analysis_provenance import ANALYSIS_INPUT_VERSION, analysis_source_context, analysis_source_fingerprint


class ConflictReviewTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine);self.db=Session(self.engine);self.addCleanup(self.db.close)
        self.db.add_all([User(id='u',subject='reviewer',display_name='Reviewer',role='Admin'),Workspace(id='w',name='Test',slug='test'),Workspace(id='foreign-w',name='Private',slug='private')]);self.db.flush()
        self.db.add_all([Project(id='p',workspace_id='w',name='Test project',slug='p'),Project(id='p2',workspace_id='w',name='Other test project',slug='p2'),Project(id='foreign-p',workspace_id='foreign-w',name='Private project',slug='fp'),WorkspaceMembership(workspace_id='w',user_id='u',role='Developer')]);self.db.flush()
        self.db.add_all([Requirement(id='r',workspace_id='w',project_id='p',created_by='u',title='Saved source',description='Source'),Requirement(id='r2',workspace_id='w',project_id='p2',created_by='u',title='Other source',description='Other'),Requirement(id='foreign-r',workspace_id='foreign-w',project_id='foreign-p',created_by='u',title='Private source',description='Private')]);self.db.flush()
        self.db.add_all([RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Saved source'),Conflict(id='open',requirement_id='r',related_requirement_id='foreign-r',summary='Manual open conflict',severity='high',recommendation='Review saved source'),Conflict(id='resolved',requirement_id='r',summary='Manual resolved conflict',status='resolved',resolution='Explicit saved resolution',resolved_at=now_utc()),Conflict(id='other',requirement_id='r2',summary='Other test conflict'),Conflict(id='foreign',requirement_id='foreign-r',summary='PRIVATE CONFLICT')]);self.db.commit()
        from app.main import app
        def database():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=database
        app.dependency_overrides[current_principal]=lambda:Principal(subject='reviewer',display_name='Reviewer',role='Admin')
        self.addCleanup(app.dependency_overrides.clear);self.client=TestClient(app);self.addCleanup(self.client.close)
        self.path='/api/projects/p/conflict-review'

    def test_saved_counts_resolution_and_session_without_invented_actor_or_foreign_relation(self):
        response=self.client.get(self.path);self.assertEqual(200,response.status_code,response.text)
        body=response.json();self.assertEqual({'total':2,'open':1,'resolved':1,'other':0},body['summary'])
        self.assertEqual('p',body['project_id']);self.assertEqual('w',body['workspace_id']);self.assertTrue(body['read_only'])
        self.assertEqual(['open'],[row['id'] for row in body['conflicts']]);self.assertEqual('s',body['conflicts'][0]['session_id'])
        self.assertIsNone(body['conflicts'][0]['related_requirement_id']);self.assertNotIn('Private',response.text);self.assertNotIn('foreign-r',response.text)
        resolved=self.client.get(self.path,params={'status':'resolved'}).json()['conflicts'][0]
        self.assertEqual('Explicit saved resolution',resolved['resolution']);self.assertIsNotNone(resolved['resolved_at']);self.assertNotIn('resolved_by',resolved)

    def test_workspace_totals_include_only_authorized_workspace(self):
        response=self.client.get('/api/workspaces/w/conflict-review',params={'status':'all'});self.assertEqual(200,response.status_code,response.text)
        body=response.json();self.assertIsNone(body['project_id']);self.assertEqual({'total':3,'open':2,'resolved':1,'other':0},body['summary'])
        self.assertEqual({'p','p2'},{row['project_id'] for row in body['conflicts']});self.assertNotIn('PRIVATE',response.text)

    def test_filters_paging_and_counts_are_independent(self):
        for index in range(52):self.db.add(Conflict(id=f'page-{index:03}',requirement_id='r',summary=f'Saved conflict {index}'))
        self.db.commit();first=self.client.get(self.path).json();second=self.client.get(self.path,params={'after':first['next_cursor']}).json()
        self.assertEqual(54,first['summary']['total']);self.assertEqual(50,len(first['conflicts']));self.assertEqual(3,len(second['conflicts']))
        self.assertEqual(53,len({row['id'] for row in first['conflicts']+second['conflicts']}));self.assertEqual(54,second['summary']['total'])
        self.assertEqual(422,self.client.get(self.path,params={'status':'invented'}).status_code)

    def test_unknown_status_remains_visible_and_no_read_mutates_resolution(self):
        self.db.add(Conflict(id='unknown',requirement_id='r',summary='Unknown status',status='deferred'));self.db.commit()
        before=self.db.query(AuditEvent).count()
        for _ in range(2):
            response=self.client.get(self.path,params={'status':'all'});self.assertEqual(200,response.status_code,response.text)
            self.assertEqual(1,response.json()['summary']['other'])
        self.db.expire_all();self.assertEqual('open',self.db.get(Conflict,'open').status);self.assertEqual(before,self.db.query(AuditEvent).count())
        self.assertEqual(405,self.client.post(self.path,json={'resolve_all':True}).status_code)

    def test_missing_scope_and_inactive_accounts_are_denied_even_with_admin_persona(self):
        self.assertEqual(404,self.client.get('/api/projects/foreign-p/conflict-review').status_code)
        self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/conflict-review').status_code)
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get(self.path).status_code);self.assertEqual(403,self.client.get('/api/workspaces/w/conflict-review').status_code)

    def test_empty_inventory_is_a_saved_zero_not_proof_of_no_undiscovered_conflicts(self):
        self.db.query(Conflict).filter(Conflict.requirement_id=='r').delete();self.db.commit()
        response=self.client.get(self.path);self.assertEqual(200,response.status_code,response.text)
        self.assertEqual(0,response.json()['summary']['total']);self.assertEqual([],response.json()['conflicts'])

    def test_inactive_member_cannot_resolve_through_the_existing_ri_form(self):
        self.db.get(User,'u').is_active=False;self.db.commit()
        response=self.client.post('/api/ri/conflicts/open/resolve',json={'resolution':'Explicit fixture decision'})
        self.assertEqual(403,response.status_code,response.text);self.db.expire_all();self.assertEqual('open',self.db.get(Conflict,'open').status)

    def test_whitespace_is_not_a_resolution_and_foreign_conflicts_remain_inaccessible(self):
        self.assertEqual(422,self.client.post('/api/ri/conflicts/open/resolve',json={'resolution':'   '}).status_code)
        self.assertEqual(404,self.client.post('/api/ri/conflicts/foreign/resolve',json={'resolution':'Explicit fixture decision'}).status_code)
        self.db.expire_all();self.assertEqual('open',self.db.get(Conflict,'open').status)

    def test_analysis_source_status_distinguishes_current_changed_and_unrecorded_inputs(self):
        conflict=self.db.get(Conflict,'open')
        self.assertEqual('not_recorded',self.client.get(self.path).json()['conflicts'][0]['analysis_input_status'])
        run=AnalysisRun(id='model-run',session_id='s',requirement_id='r',status='completed',result={})
        self.db.add(run);self.db.flush();conflict.analysis_run_id=run.id;self.db.commit()
        self.assertEqual('changed_or_unknown',self.client.get(self.path).json()['conflicts'][0]['analysis_input_status'])
        context=analysis_source_context(self.db,self.db.get(Project,'p'),self.db.get(Requirement,'r'))
        run.result={'analysis_input_version':ANALYSIS_INPUT_VERSION,'analysis_input_fingerprint':analysis_source_fingerprint(context),
                    'analysis_related_count':len(context['related'])};self.db.commit()
        self.assertEqual('current',self.client.get(self.path).json()['conflicts'][0]['analysis_input_status'])
        session=self.client.get('/api/ri/sessions/s');self.assertEqual(200,session.status_code,session.text)
        self.assertEqual('current',next(row for row in session.json()['conflicts'] if row['id']=='open')['analysis_input_status'])
        self.db.get(Requirement,'r').description='Changed source';self.db.commit()
        self.assertEqual('changed_or_unknown',self.client.get(self.path).json()['conflicts'][0]['analysis_input_status'])
        session=self.client.get('/api/ri/sessions/s');self.assertEqual(200,session.status_code,session.text)
        self.assertEqual('changed_or_unknown',next(row for row in session.json()['conflicts'] if row['id']=='open')['analysis_input_status'])
