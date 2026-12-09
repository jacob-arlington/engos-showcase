"""A queued/running/failed analysis cannot establish a measured zero."""
import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import AcceptanceCriterion, AnalysisRun, Project, Requirement, RISession, User, Workspace
from app.project_card_metrics import _metric_value, _workspace_metric_value


class RIAnalysisEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://')
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db=Session(self.engine); self.addCleanup(self.db.close)
        self.workspace=Workspace(id='w',name='RI evidence',slug='ri-evidence')
        self.project=Project(id='p',workspace_id='w',name='RI evidence',slug='ri-evidence')
        self.db.add_all([User(id='u',subject='ri-evidence-user',display_name='Fixture',role='Admin'),self.workspace,self.project])
        self.db.flush()
        self.db.add(Requirement(id='r',workspace_id='w',project_id='p',created_by='u',title='Fixture requirement',description='Fixture source'))
        self.db.flush()
        self.db.add(RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Fixture session'))
        self.db.flush()
        self.run=AnalysisRun(id='run',session_id='s',requirement_id='r',status='failed')
        self.db.add(self.run); self.db.flush()

    def cards(self,title):
        return [_metric_value(self.db,self.project,title,[],[]),_workspace_metric_value(self.db,self.workspace,title)]

    def test_noncompleted_runs_never_establish_zero_conflicts_or_zero_pending_criteria(self):
        for state in ['queued','running','failed']:
            self.run.status=state; self.db.flush()
            for title in ['Conflict Radar','AC Review Queue']:
                with self.subTest(state=state,title=title):
                    for card in self.cards(title):
                        self.assertEqual('N/A',card['metric']['value'])

    def test_completed_analysis_makes_a_real_empty_inventory_distinct_from_unavailable(self):
        self.run.status='completed'; self.db.flush()
        for title in ['Conflict Radar','AC Review Queue']:
            with self.subTest(title=title):
                for card in self.cards(title):
                    self.assertEqual('0',card['metric']['value'])

    def test_saved_manual_draft_criteria_do_not_require_a_successful_model_run_to_be_counted(self):
        self.db.add_all([AcceptanceCriterion(id='manual-a',requirement_id='r',text='Manual saved draft A'),AcceptanceCriterion(id='manual-b',requirement_id='r',text='Manual saved draft B')]);self.db.flush()
        for card in self.cards('AC Review Queue'):
            self.assertEqual('2',card['metric']['value'])
