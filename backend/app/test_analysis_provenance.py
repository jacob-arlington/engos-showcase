"""RI analysis provenance must reflect the exact bounded, project-scoped inputs."""
from datetime import timedelta
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.analysis_provenance import ANALYSIS_INPUT_VERSION, analysis_input_is_current, analysis_source_context, analysis_source_fingerprint, recommendation_source_fingerprint
from app.database import Base
from app.models import AIRecommendation, AgentTaskRun, AnalysisRun, Conflict, Project, Requirement, RISession, User, Workspace, now_utc
from app.provider import ProviderUsage


class AnalysisProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine, tables=[Base.metadata.tables[name] for name in ('users','workspaces','projects','requirements','ri_sessions','analysis_runs')])
        self.db = Session(self.engine); self.addCleanup(self.db.close)
        self.db.add_all([User(id='u',subject='u',display_name='Test'),Workspace(id='w',name='Test',slug='test'),Workspace(id='other-w',name='Other',slug='other')]);self.db.flush()
        self.db.add_all([Project(id='p',workspace_id='w',name='Project',slug='p'),Project(id='foreign',workspace_id='other-w',name='Private',slug='foreign')]);self.db.flush()
        stamp=now_utc()
        self.db.add(Requirement(id='target',workspace_id='w',project_id='p',title='Target',description='Source',created_by='u',updated_at=stamp))
        for i in range(22):
            self.db.add(Requirement(id=f'related-{i:02}',workspace_id='w',project_id='p',title=f'Related {i}',description='Context',created_by='u',updated_at=stamp-timedelta(seconds=i)))
        self.db.add(Requirement(id='foreign-r',workspace_id='other-w',project_id='foreign',title='Private',description='Private',created_by='u',updated_at=stamp))
        self.db.commit()

    def context(self):
        return analysis_source_context(self.db,self.db.get(Project,'p'),self.db.get(Requirement,'target'))

    def test_context_is_project_scoped_deterministic_and_bounded(self):
        context=self.context()
        self.assertEqual(ANALYSIS_INPUT_VERSION,context['version'])
        self.assertEqual(20,len(context['related']))
        self.assertNotIn('Private',str(context))
        self.assertEqual(analysis_source_fingerprint(context),analysis_source_fingerprint(self.context()))
        with self.assertRaises(ValueError):
            analysis_source_context(self.db,self.db.get(Project,'p'),self.db.get(Requirement,'foreign-r'))

    def test_changed_source_or_related_selection_changes_fingerprint(self):
        before=analysis_source_fingerprint(self.context())
        self.db.get(Requirement,'target').description='Changed source';self.db.flush()
        self.assertNotEqual(before,analysis_source_fingerprint(self.context()))

    def test_completed_analysis_is_current_only_when_its_exact_context_matches(self):
        self.db.add(RISession(id='s',workspace_id='w',project_id='p',requirement_id='target',created_by='u',title='Session'));self.db.flush()
        run=AnalysisRun(id='run',session_id='s',requirement_id='target',status='completed',result={})
        self.db.add(run);self.db.flush()
        self.assertFalse(analysis_input_is_current(self.db,run))
        context=self.context()
        run.result={'analysis_input_version':ANALYSIS_INPUT_VERSION,'analysis_input_fingerprint':analysis_source_fingerprint(context),
                    'analysis_related_count':len(context['related'])};self.db.flush()
        self.assertTrue(analysis_input_is_current(self.db,run))
        self.db.get(Requirement,'target').title='Changed';self.db.flush()
        self.assertFalse(analysis_input_is_current(self.db,run))
        before=analysis_source_fingerprint(self.context())
        self.db.get(Requirement,'related-21').updated_at=now_utc()+timedelta(seconds=1);self.db.flush()
        self.assertNotEqual(before,analysis_source_fingerprint(self.context()))
        before=analysis_source_fingerprint(self.context())
        self.db.get(Project,'p').name='Renamed';self.db.flush()
        self.assertNotEqual(before,analysis_source_fingerprint(self.context()))


class AnalysisWorkerProvenanceTests(unittest.TestCase):
    def test_model_suggestion_creates_a_separate_source_linked_recommendation(self):
        engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        self.addCleanup(engine.dispose);Base.metadata.create_all(engine)
        sessions=sessionmaker(engine,expire_on_commit=False)
        with sessions() as db:
            db.add_all([User(id='u',subject='u',display_name='Test'),Workspace(id='w',name='Test',slug='test')]);db.flush()
            db.add(Project(id='p',workspace_id='w',name='Project',slug='p'));db.flush()
            db.add(Requirement(id='r',workspace_id='w',project_id='p',title='Source',description='Test requirement',created_by='u'));db.flush()
            db.add(RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Session'));db.flush()
            db.add(AnalysisRun(id='run',session_id='s',requirement_id='r',status='queued'))
            db.add(AgentTaskRun(id='task',workspace_id='w',project_id='p',requested_by_user_id='u',task_type='ri_analysis',source_id='run'))
            db.commit()
        result=({'acceptance_criteria':[], 'conflicts':[{'summary':'A conflict','recommendation':'  Review the rule  '},
                   {'summary':'Missing suggestion','recommendation':None}], 'test_cases':[]}, ProviderUsage(1,1,2,'reported'))
        with patch('app.worker.SessionLocal',sessions), patch('app.worker.complete_json_with_usage',return_value=result):
            from app.worker import analyze_requirement
            self.assertEqual('completed',analyze_requirement('run')['status'])
        with sessions() as db:
            rows=db.scalars(select(AIRecommendation)).all();self.assertEqual(1,len(rows))
            self.assertEqual('Review the rule',rows[0].suggestion);self.assertEqual('proposed',rows[0].status)
            conflict=db.get(Conflict,rows[0].conflict_id)
            self.assertEqual(recommendation_source_fingerprint(db.get(AnalysisRun,'run').result['analysis_input_fingerprint'],conflict),rows[0].source_fingerprint)
            self.assertEqual('run',conflict.analysis_run_id)

    def test_changed_requirement_during_model_response_discards_proposals(self):
        engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        self.addCleanup(engine.dispose);Base.metadata.create_all(engine)
        sessions=sessionmaker(engine,expire_on_commit=False)
        with sessions() as db:
            db.add_all([User(id='u',subject='u',display_name='Test'),Workspace(id='w',name='Test',slug='test')]);db.flush()
            db.add(Project(id='p',workspace_id='w',name='Project',slug='p'));db.flush()
            db.add(Requirement(id='r',workspace_id='w',project_id='p',title='Original',description='Original content',created_by='u'));db.flush()
            db.add(RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Session'));db.flush()
            db.add(AnalysisRun(id='run',session_id='s',requirement_id='r',status='queued'))
            db.add(AgentTaskRun(id='task',workspace_id='w',project_id='p',requested_by_user_id='u',task_type='ri_analysis',source_id='run'))
            db.commit()
        def changed(*args,**kwargs):
            with sessions() as db:
                db.get(Requirement,'r').description='Changed while model replied';db.commit()
            return ({'acceptance_criteria':[], 'conflicts':[{'summary':'Old conflict','recommendation':'Old suggestion'}], 'test_cases':[]},
                    ProviderUsage(1,1,2,'reported'))
        with patch('app.worker.SessionLocal',sessions), patch('app.worker.complete_json_with_usage',side_effect=changed):
            from app.worker import analyze_requirement
            result=analyze_requirement('run')
        self.assertEqual({'status':'failed'},result)
        with sessions() as db:
            self.assertEqual('failed',db.get(AnalysisRun,'run').status)
            self.assertEqual('Changed while model replied',db.get(Requirement,'r').description)
            self.assertEqual([],db.scalars(select(Conflict)).all())
            self.assertEqual([],db.scalars(select(AIRecommendation)).all())
