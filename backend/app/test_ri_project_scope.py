"""RI project selection must be identity-based, scoped and fail closed."""
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import router
from app.auth import current_principal
from app.database import Base, get_db
from app.models import Project, Requirement, RISession, User, Workspace, WorkspaceMembership
from app.schemas import Principal


class RIProjectScopeTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.principal = Principal(subject='ri-scope-user', display_name='RI scope user', role='Admin')
        with self.sessions() as db:
            db.add_all([User(id='u',subject=self.principal.subject,display_name=self.principal.display_name,role='Admin'),
                        Workspace(id='w',name='First workspace',slug='first'),
                        Workspace(id='w2',name='Second workspace',slug='second'),
                        Workspace(id='foreign',name='Foreign workspace',slug='foreign')])
            db.flush()
            db.add_all([WorkspaceMembership(id='m',workspace_id='w',user_id='u',role='Admin'),
                        WorkspaceMembership(id='m2',workspace_id='w2',user_id='u',role='Admin')])
            for pid,wid in [('p1','w'),('p2','w2'),('private','foreign')]:
                db.add(Project(id=pid,workspace_id=wid,name='Same project',slug='same-project'))
                db.flush()
                db.add(Requirement(id=f'r-{pid}',workspace_id=wid,project_id=pid,created_by='u',title=f'Source {pid}',description=f'Private source for {pid}'))
                db.flush()
                db.add(RISession(id=f's-{pid}',workspace_id=wid,project_id=pid,requirement_id=f'r-{pid}',created_by='u',title=f'Session {pid}'))
            db.commit()
        app=FastAPI(); app.include_router(router)
        app.dependency_overrides[current_principal]=lambda:self.principal
        def database():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db]=database
        self.client=TestClient(app); self.addCleanup(self.client.close)

    def create(self,project_id='p2',**values):
        return self.client.post('/api/ri/sessions',json={'project_id':project_id,
            'workspace_name':'First workspace','project_name':'Same project',
            'title':'Disposable scoped requirement','description':'Must use the exact chosen project.',**values})

    def test_list_filters_by_exact_project_before_limiting(self):
        result=self.client.get('/api/ri/sessions?project_id=p1')
        self.assertEqual(200,result.status_code,result.text)
        self.assertEqual(['s-p1'],[item['id'] for item in result.json()])
        self.assertEqual({'s-p1','s-p2'},{item['id'] for item in self.client.get('/api/ri/sessions').json()})

    def test_foreign_missing_and_invalid_scope_does_not_return_other_sessions(self):
        for pid in ['private','missing']:
            self.assertEqual(404,self.client.get(f'/api/ri/sessions?project_id={pid}').status_code)
            self.assertEqual(404,self.create(pid).status_code)
        self.assertEqual(422,self.client.get('/api/ri/sessions?project_id=').status_code)
        with self.sessions() as db:
            self.assertEqual(3,db.scalar(select(func.count()).select_from(Requirement)))

    def test_create_uses_project_id_not_a_stale_or_duplicate_name(self):
        result=self.create()
        self.assertEqual(201,result.status_code,result.text)
        self.assertEqual('p2',result.json()['project_id'])
        self.assertEqual('w2',result.json()['workspace_id'])
        with self.sessions() as db:
            self.assertEqual(3,db.scalar(select(func.count()).select_from(Project)))
            created=db.get(Requirement,result.json()['requirement_id'])
            self.assertEqual(('w2','p2'),(created.workspace_id,created.project_id))

    def test_explicit_scope_never_falls_back_to_creating_a_named_project(self):
        self.assertEqual(404,self.create('missing',workspace_name='New workspace',project_name='New project').status_code)
        with self.sessions() as db:
            self.assertEqual(3,db.scalar(select(func.count()).select_from(Workspace)))
            self.assertEqual(3,db.scalar(select(func.count()).select_from(Project)))

    def test_detail_rejects_a_session_from_another_selected_project(self):
        result=self.client.get('/api/ri/sessions/s-p1?project_id=p2')
        self.assertEqual(404,result.status_code)
        self.assertNotIn('Private source',result.text)
        self.assertEqual(200,self.client.get('/api/ri/sessions/s-p1?project_id=p1').status_code)

    def test_inactive_user_cannot_read_or_create_scoped_sessions(self):
        with self.sessions() as db:
            db.get(User,'u').is_active=False; db.commit()
        self.assertEqual(403,self.client.get('/api/ri/sessions?project_id=p1').status_code)
        self.assertEqual(403,self.create().status_code)
