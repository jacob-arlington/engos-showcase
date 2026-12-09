import unittest
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import ChatMessage, Project, Requirement, RISession, User, Workspace
from app.project_card_metrics import _metric_value, _workspace_metric_value


class RIActivityCardTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://');Base.metadata.create_all(self.engine);self.db=Session(self.engine)
        self.addCleanup(self.engine.dispose);self.addCleanup(self.db.close)
        self.db.add_all([User(id='u',subject='u',display_name='Tester',role='Admin'),Workspace(id='w',name='W',slug='w'),Workspace(id='foreign-w',name='Foreign',slug='foreign')]);self.db.flush()
        self.projects=[Project(id='p1',workspace_id='w',name='P1',slug='p1'),Project(id='p2',workspace_id='w',name='P2',slug='p2'),Project(id='p3',workspace_id='foreign-w',name='P3',slug='p3')]
        self.db.add_all(self.projects);self.db.flush()
        for i,p in enumerate(self.projects):
            self.db.add(Requirement(id=f'r{i}',workspace_id=p.workspace_id,project_id=p.id,created_by='u',title='Private title',description='Private narrative'));self.db.flush()
            self.db.add(RISession(id=f's{i}',workspace_id=p.workspace_id,project_id=p.id,requirement_id=f'r{i}',created_by='u',title='Private session'));self.db.flush()
        self.db.add(Requirement(id='corrupt-r',workspace_id='foreign-w',project_id='p3',created_by='u',title='Foreign',description='Foreign'));self.db.flush()
        self.db.add(RISession(id='corrupt-session',workspace_id='w',project_id='p3',requirement_id='corrupt-r',created_by='u',title='Invalid scope'));self.db.flush()
        now=datetime.now(timezone.utc)
        self.db.add_all([ChatMessage(session_id='s0',role='user',content='private question',created_at=now-timedelta(hours=2)),
                         ChatMessage(session_id='s0',role='assistant',content='private reply',created_at=now-timedelta(hours=1)),
                         ChatMessage(session_id='s0',role='user',content='old',created_at=now-timedelta(days=31)),
                         ChatMessage(session_id='s1',role='user',content='other project',created_at=now-timedelta(hours=1)),
                         ChatMessage(session_id='s2',role='assistant',content='foreign',created_at=now-timedelta(hours=1)),
                         ChatMessage(session_id='corrupt-session',role='user',content='must not be counted',created_at=now-timedelta(hours=1))]);self.db.commit()

    def test_project_and_workspace_counts_are_scoped_without_claiming_roi_or_people(self):
        for title in ('Value Realization','Engineering ROI'):
            project=_metric_value(self.db,self.projects[0],title,[]);workspace=_workspace_metric_value(self.db,self.db.get(Workspace,'w'),title)
            self.assertEqual('N/A',project['metric']['value']);self.assertEqual('ROI not measured',project['metric']['label'])
            self.assertEqual(['1','1','1','N/A · not measured'],[row['value'] for row in project['details']])
            self.assertEqual(['2','1','2','N/A · not measured'],[row['value'] for row in workspace['details']])
            self.assertEqual('p1',project['provenance']['project_id']);self.assertIsNone(workspace['provenance']['project_id'])
            self.assertIn('deleted messages',project['description']);self.assertNotIn('private question',str(project));self.assertNotIn('foreign',str(workspace))

