"""Persisted traceability integrity and bounded read-only review regressions."""
import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.database import Base
from app.database import get_db
from app.auth import current_principal
from app.schemas import Principal
from app.models import User, Workspace, Project, Requirement, AcceptanceCriterion, TraceabilityLink, WorkspaceMembership, RISession, AuditEvent
from app.project_card_metrics import _metric_value, _workspace_metric_value


class TraceabilityIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool); self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db=Session(self.engine); self.addCleanup(self.db.close)
        self.workspace=Workspace(id='w',name='Review',slug='review')
        self.project=Project(id='p',workspace_id='w',name='Review',slug='review')
        self.db.add_all([User(id='u',subject='review-user',display_name='Fixture',role='Admin'),self.workspace,Workspace(id='other',name='Other',slug='other'),self.project,Project(id='foreign',workspace_id='other',name='Other',slug='other')]);self.db.flush()
        self.db.add_all([Requirement(id='r',workspace_id='w',project_id='p',created_by='u',title='Saved requirement',description='Original source'),Requirement(id='empty',workspace_id='w',project_id='p',created_by='u',title='Missing criteria',description='Original source'),Requirement(id='foreign-r',workspace_id='other',project_id='foreign',created_by='u',title='Private foreign title',description='Private source')]);self.db.flush()
        self.db.add_all([AcceptanceCriterion(id='c',requirement_id='r',text='Saved draft criterion'),AcceptanceCriterion(id='foreign-c',requirement_id='foreign-r',text='Private foreign criterion')]);self.db.flush()

    def test_cross_requirement_and_unrecognized_links_never_inflate_project_or_workspace_coverage(self):
        self.db.add_all([TraceabilityLink(requirement_id='r',acceptance_criterion_id='foreign-c'),TraceabilityLink(requirement_id='r',acceptance_criterion_id='c',relation_type='unrecognized')]);self.db.flush()
        for title in ['Freshness & Coverage','Traceability Summary','Traceability Matrix']:
            for card in [_metric_value(self.db,self.project,title,[],[]),_workspace_metric_value(self.db,self.workspace,title)]:
                with self.subTest(title=title):
                    self.assertEqual('0%',card['metric']['value'])
                    self.assertEqual('0 of 2 requirements linked',card['metric']['label'])


class TraceabilityReviewApiTests(TraceabilityIntegrityTests):
    def setUp(self):
        super().setUp()
        self.db.add_all([WorkspaceMembership(workspace_id='w',user_id='u',role='Developer'),RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Saved requirement')]);self.db.commit()
        from app.traceability_api import router
        app=FastAPI();app.include_router(router)
        app.dependency_overrides[current_principal]=lambda:Principal(subject='review-user',display_name='Fixture',role='Admin')
        def dependency():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=dependency
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.path='/api/projects/p/traceability-review'

    def test_summary_and_saved_rows_are_real_and_do_not_imply_freshness_or_approval(self):
        self.db.add(TraceabilityLink(requirement_id='r',acceptance_criterion_id='c'));self.db.commit()
        response=self.client.get(self.path);self.assertEqual(200,response.status_code,response.text)
        value=response.json();self.assertEqual('p',value['project_id']);self.assertEqual('w',value['workspace_id'])
        self.assertEqual({'requirements':2,'requirements_with_criteria':1,'linked_requirements':1,'criteria':1,'approved_criteria':0,'valid_links':1,'invalid_links':0,'requirements_without_criteria':1,'unlinked_criteria':0,'coverage_percent':50},value['summary'])
        self.assertFalse(value['freshness_available']);self.assertTrue(value['read_only'])
        row=next(row for row in value['requirements'] if row['id']=='r');self.assertEqual('s',row['session_id'])
        self.assertNotIn('Private',response.text);self.assertNotIn('description',response.text)

    def test_corrupt_links_are_reported_without_exposing_foreign_criterion_content(self):
        self.db.add_all([TraceabilityLink(requirement_id='r',acceptance_criterion_id='foreign-c'),TraceabilityLink(requirement_id='r',acceptance_criterion_id='c',relation_type='other')]);self.db.commit()
        value=self.client.get(self.path).json();self.assertEqual(2,value['summary']['invalid_links']);self.assertEqual(0,value['summary']['valid_links'])
        self.assertEqual(1,value['summary']['unlinked_criteria']);self.assertEqual(0,value['summary']['coverage_percent'])
        self.assertNotIn('foreign-c',str(value));self.assertNotIn('Private',str(value))

    def test_gaps_filter_is_not_a_new_denominator(self):
        self.db.add(TraceabilityLink(requirement_id='r',acceptance_criterion_id='c'));self.db.commit()
        value=self.client.get(self.path,params={'gaps_only':True}).json()
        self.assertEqual(['empty'],[row['id'] for row in value['requirements']]);self.assertEqual(2,value['summary']['requirements'])
        self.assertEqual(50,value['summary']['coverage_percent'])

    def test_paging_does_not_truncate_full_totals_or_duplicate_rows(self):
        for index in range(51):self.db.add(Requirement(id=f'page-{index:03}',workspace_id='w',project_id='p',created_by='u',title=f'Requirement {index}',description='Fixture'))
        self.db.commit()
        first=self.client.get(self.path).json();second=self.client.get(self.path,params={'after':first['next_cursor']}).json()
        self.assertEqual(53,first['summary']['requirements']);self.assertEqual(50,len(first['requirements']));self.assertEqual(3,len(second['requirements']))
        self.assertEqual(53,len({row['id'] for row in first['requirements']+second['requirements']}))

    def test_unauthorized_and_inactive_accounts_are_denied_even_with_admin_persona(self):
        self.assertEqual(404,self.client.get('/api/projects/foreign/traceability-review').status_code)
        self.assertEqual(404,self.client.get('/api/workspaces/other/traceability-review').status_code)
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get(self.path).status_code)
        self.assertEqual(403,self.client.get('/api/workspaces/w/traceability-review').status_code)

    def test_workspace_scope_uses_full_requirement_totals_not_average_project_percentages(self):
        self.db.add(Project(id='second',workspace_id='w',name='Second',slug='second'));self.db.flush()
        self.db.add(Requirement(id='second-r',workspace_id='w',project_id='second',created_by='u',title='Another requirement',description='Fixture'))
        self.db.add(TraceabilityLink(requirement_id='r',acceptance_criterion_id='c'));self.db.commit()
        response=self.client.get('/api/workspaces/w/traceability-review');self.assertEqual(200,response.status_code,response.text)
        value=response.json();self.assertIsNone(value['project_id']);self.assertEqual('w',value['workspace_id'])
        self.assertEqual(3,value['summary']['requirements']);self.assertEqual(33,value['summary']['coverage_percent'])
        self.assertEqual({'p','second'},{row['project_id'] for row in value['requirements']});self.assertNotIn('Private',response.text)

    def test_empty_project_has_no_percentage_and_refresh_never_resolves_or_mutates(self):
        self.db.add(Project(id='empty-project',workspace_id='w',name='Empty',slug='empty'));self.db.commit()
        value=self.client.get('/api/projects/empty-project/traceability-review').json()
        self.assertEqual(0,value['summary']['requirements']);self.assertIsNone(value['summary']['coverage_percent'])
        before=self.db.query(AuditEvent).count()
        for _ in range(2):self.assertEqual(200,self.client.get(self.path).status_code)
        self.assertEqual(before,self.db.query(AuditEvent).count());self.assertEqual(0,self.db.query(TraceabilityLink).count())
        self.assertEqual(405,self.client.post(self.path,json={'resolve_all':True}).status_code)
