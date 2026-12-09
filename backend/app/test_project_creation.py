"""Create-only project identity and explicit, authorized onboarding updates."""
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import Base, get_db
from app.integration_api import router
from app.models import AuditEvent, Project, User, Workspace, WorkspaceMembership
from app.schemas import Principal


class ProjectCreationTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine, tables=[User.__table__, Workspace.__table__, WorkspaceMembership.__table__,
            Project.__table__, AuditEvent.__table__])
        self.sessions = sessionmaker(engine, expire_on_commit=False)
        with self.sessions() as db:
            db.add_all([User(id='u', subject='creator', display_name='Creator', role='Admin'),
                Workspace(id='w', name='Creation workspace', slug='creation'),
                Workspace(id='foreign', name='Other workspace', slug='other')])
            db.flush()
            db.add_all([WorkspaceMembership(id='m', workspace_id='w', user_id='u', role='Admin'),
                Project(id='existing', workspace_id='w', name='Existing project', slug='existing-project',
                    description='Must be preserved', configuration={'stack': ['Original']}),
                Project(id='foreign-project', workspace_id='foreign', name='Foreign', slug='foreign')])
            db.commit()
        self.principal = Principal(subject='creator', display_name='Creator', role='Admin')
        app = FastAPI(); app.include_router(router)
        def database():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = database
        app.dependency_overrides[current_principal] = lambda: self.principal
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def save(self, **values):
        return self.client.post('/api/onboarding/project', json={'workspace_id': 'w',
            'workspace_name': 'Creation workspace', 'project_name': 'Fresh project',
            'description': 'Disposable creation test', 'configuration': {}, **values})

    def test_project_modes_inventory_and_narrow_update_preserve_other_configuration(self):
        inventory=self.client.get('/api/workspaces/w/project-modes')
        self.assertEqual(200,inventory.status_code)
        self.assertTrue(inventory.json()['can_manage'])
        self.assertEqual(['existing'],[p['id'] for p in inventory.json()['projects']])
        updated=self.client.patch('/api/projects/existing/ingestion-mode',json={'mode':'hybrid','expected_mode':None})
        self.assertEqual(200,updated.status_code,updated.text)
        with self.sessions() as db:
            self.assertEqual({'stack':['Original'],'ingestion_mode':'hybrid'},db.get(Project,'existing').configuration)
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='project.ingestion_mode.updated')))
        self.assertEqual(409,self.client.patch('/api/projects/existing/ingestion-mode',json={'mode':'forge','expected_mode':None}).status_code)
        same=self.client.patch('/api/projects/existing/ingestion-mode',json={'mode':'hybrid','expected_mode':'hybrid'})
        self.assertFalse(same.json()['updated'])
        cleared=self.client.patch('/api/projects/existing/ingestion-mode',json={'mode':None,'expected_mode':'hybrid'})
        self.assertEqual(200,cleared.status_code)
        with self.sessions() as db:
            self.assertEqual({'stack':['Original']},db.get(Project,'existing').configuration)

    def test_project_modes_follow_membership_not_persona_and_reject_invalid_input(self):
        self.assertEqual(404,self.client.get('/api/workspaces/foreign/project-modes').status_code)
        self.assertEqual(404,self.client.patch('/api/projects/foreign-project/ingestion-mode',json={'mode':'forge','expected_mode':None}).status_code)
        self.assertEqual(422,self.client.patch('/api/projects/existing/ingestion-mode',json={'mode':'auto','expected_mode':None}).status_code)
        self.assertEqual(422,self.client.patch('/api/projects/existing/ingestion-mode',json={'mode':'forge'}).status_code)
        with self.sessions() as db:
            db.get(WorkspaceMembership,'m').role='Release Manager'
            db.commit()
        self.assertFalse(self.client.get('/api/workspaces/w/project-modes').json()['can_manage'])
        self.assertEqual(403,self.client.patch('/api/projects/existing/ingestion-mode',json={'mode':'forge','expected_mode':None}).status_code)
        with self.sessions() as db:
            self.assertEqual({'stack':['Original']},db.get(Project,'existing').configuration)
            self.assertEqual(0,db.scalar(select(func.count()).select_from(AuditEvent)))

    def test_create_never_overwrites_an_existing_name_or_slug(self):
        response = self.save(project_name='Existing project')
        self.assertEqual(409, response.status_code)
        with self.sessions() as db:
            original = db.get(Project, 'existing')
            self.assertEqual('Must be preserved', original.description)
            self.assertEqual({'stack': ['Original']}, original.configuration)
            self.assertEqual(0, db.scalar(select(func.count()).select_from(AuditEvent)))

    def test_fresh_project_has_an_explicit_create_result_without_inheriting_another_configuration(self):
        response = self.save()
        self.assertEqual(200, response.status_code, response.text)
        self.assertTrue(response.json()['created'])
        self.assertNotEqual('existing', response.json()['project']['id'])
        self.assertEqual({'testFrameworks': [], 'testFrameworkLanguages': {}, 'complianceControlMappings': []},
            response.json()['project']['configuration'])
        repeated = self.save()
        self.assertEqual(409, repeated.status_code)
        with self.sessions() as db:
            self.assertEqual(1, db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == 'project.created')))

    def test_existing_project_update_requires_exact_id_and_preserves_its_route_slug(self):
        response = self.save(project_id='existing', project_name='Renamed project', configuration={'stack': ['New']})
        self.assertEqual(200, response.status_code, response.text)
        self.assertFalse(response.json()['created'])
        self.assertEqual('existing', response.json()['project']['id'])
        self.assertEqual('existing-project', response.json()['project']['slug'])
        self.assertEqual(409, self.save(project_name='Renamed project').status_code)
        self.assertEqual(409, self.save(workspace_id=None).status_code)
        self.assertEqual(404, self.save(project_id='foreign-project').status_code)
        self.assertEqual(404, self.save(project_id='missing').status_code)
        self.assertEqual(422, self.save(project_id='existing', workspace_id=None).status_code)

    def test_membership_not_persona_authorizes_creation_and_configuration(self):
        with self.sessions() as db:
            db.get(WorkspaceMembership, 'm').role = 'Developer'; db.commit()
        self.assertEqual(403, self.save().status_code)
        self.assertEqual(403, self.save(project_id='existing').status_code)
        inventory = self.client.get('/api/onboarding/workspaces').json()['workspaces']
        self.assertFalse(inventory[0]['can_manage_projects'])
        self.assertEqual(404, self.save(workspace_id='foreign').status_code)
        with self.sessions() as db:
            db.get(User, 'u').is_active = False; db.commit()
        self.assertEqual(403, self.save().status_code)

    def test_new_private_workspace_creator_becomes_its_admin_without_platform_authority(self):
        self.principal = Principal(subject='new-developer', display_name='New developer', role='Developer')
        response = self.save(workspace_id=None, workspace_name='New private workspace')
        self.assertEqual(200, response.status_code, response.text)
        with self.sessions() as db:
            user = db.scalar(select(User).where(User.subject == 'new-developer'))
            membership = db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == user.id))
            self.assertEqual('Admin', membership.role)
            self.assertEqual('Developer', user.role)
            created = db.scalar(select(AuditEvent).where(AuditEvent.action=='workspace.created'))
            self.assertEqual({'owner_role':'Admin'}, created.details)
        self.assertFalse(self.principal.is_platform_admin)

    def test_whitespace_identity_is_rejected_before_creating_a_workspace(self):
        for values in ({'project_name': '   '}, {'workspace_id': None, 'workspace_name': '   '}):
            self.assertEqual(422, self.save(**values).status_code)
        with self.sessions() as db:
            self.assertEqual(2, db.scalar(select(func.count()).select_from(Workspace)))


if __name__ == '__main__':
    unittest.main()
