"""Real session history scope, paging, card parity and data minimization."""
import unittest
from datetime import datetime, timezone
from sqlalchemy import select
from app import test_refinement_review
from app.models import AnalysisRun, AuditEvent, ChatMessage, Project, Requirement, RISession, User, Workspace
from app.project_card_metrics import _metric_value, _workspace_metric_value


class RIHistoryTests(unittest.TestCase):
    def setUp(self):
        test_refinement_review.RefinementReviewTests.setUp(self)
        self.path = '/api/projects/p/ri-session-history'

    def test_real_inventory_and_card_totals_agree_and_no_data_is_invented(self):
        self.db.get(RISession, 'met-s').status = 'archived'
        self.db.add(ChatMessage(session_id='s', role='user', content='PRIVATE MESSAGE'))
        self.db.commit()
        for state, expected in [('all', 2), ('active', 1)]:
            response = self.client.get(self.path, params={'state': state})
            self.assertEqual(200, response.status_code, response.text)
            data = response.json()
            self.assertEqual((2, 1, expected), (data['total'], data['active_total'], data['filtered_total']))
            self.assertTrue(data['read_only']); self.assertEqual(expected, len(data['sessions']))
            self.assertEqual('no-store, private', response.headers['cache-control'])
            for key in ['PRIVATE MESSAGE', 'error_message', 'result', 'cost', 'approved_by', 'description']:
                self.assertNotIn(key, response.text)
        row = next(r for r in self.client.get(self.path).json()['sessions'] if r['id'] == 's')
        self.assertEqual((1,1), (row['message_count'], row['analysis_run_count']))
        for title, total in [('Active Sessions', 1), ('Session History', 2)]:
            self.assertEqual(str(total), _metric_value(self.db,self.db.get(Project,'p'),title,[])['metric']['value'])

    def test_membership_and_active_account_apply_to_every_route(self):
        for suffix in ['', '/s', '/s/activity', '/s/activity?section=audit']:
            self.assertEqual(404, self.client.get('/api/workspaces/foreign-w/ri-session-history'+suffix).status_code)
            self.assertEqual(404, self.client.get('/api/projects/private/ri-session-history'+suffix).status_code)
        self.db.get(User, 'u').is_active = False; self.db.commit()
        for suffix in ['', '/s', '/s/activity']:
            self.assertEqual(403, self.client.get(self.path+suffix).status_code)

    def test_workspace_inventory_does_not_escape_scope_or_miscount_empty(self):
        self.db.add(RISession(id='second-s', workspace_id='w', project_id='p2', requirement_id='second', created_by='u', title='Other project'))
        self.db.add(RISession(id='private-s', workspace_id='foreign-w', project_id='private', requirement_id='private-r', created_by='u', title='PRIVATE SESSION'))
        self.db.add(Project(id='empty',workspace_id='w',name='Empty',slug='empty'));self.db.commit()
        response=self.client.get('/api/workspaces/w/ri-session-history');data=response.json()
        self.assertEqual(3,data['total']);self.assertNotIn('PRIVATE',response.text)
        self.assertEqual('3',_workspace_metric_value(self.db,self.db.get(Workspace,'w'),'Session History')['metric']['value'])
        self.assertEqual(404,self.client.get(self.path+'/second-s').status_code)
        empty=self.client.get('/api/projects/empty/ri-session-history').json()
        self.assertEqual((0,0,[]),(empty['total'],empty['active_total'],empty['sessions']))

    def test_keyset_pages_cover_more_than_legacy_one_hundred_limit(self):
        moment=datetime(2026,10,25,tzinfo=timezone.utc)
        for index in range(105):
            rid=f'history-r-{index:03}';sid=f'history-s-{index:03}'
            self.db.add(Requirement(id=rid,workspace_id='w',project_id='p',created_by='u',title='Recorded',description='PRIVATE NARRATIVE'))
            self.db.flush();self.db.add(RISession(id=sid,workspace_id='w',project_id='p',requirement_id=rid,created_by='u',title=f'Session {index}',updated_at=moment))
        self.db.commit();rows=[];cursor=None
        while True:
            response=self.client.get(self.path,params={'before':cursor} if cursor else {});self.assertEqual(200,response.status_code,response.text)
            data=response.json();self.assertEqual(107,data['total']);rows.extend(data['sessions']);cursor=data['next_cursor']
            if not cursor:break
        self.assertEqual(107,len({r['id'] for r in rows}));self.assertEqual(107,len(rows))
        self.assertEqual(404,self.client.get('/api/projects/p2/ri-session-history',params={'before':'s'}).status_code)
        self.db.get(RISession,'s').updated_at=datetime(2000,1,1,tzinfo=timezone.utc);self.db.commit()
        normal=self.client.get('/api/ri/sessions',params={'project_id':'p'}).json()
        self.assertEqual(100,len(normal));self.assertNotIn('s',{r['id'] for r in normal})
        selected=self.client.get('/api/ri/sessions',params={'project_id':'p','include_session_id':'s'})
        self.assertEqual(200,selected.status_code,selected.text)
        self.assertEqual(101,len(selected.json()));self.assertIn('s',{r['id'] for r in selected.json()})
        self.assertEqual(404,self.client.get('/api/ri/sessions',params={'project_id':'p2','include_session_id':'s'}).status_code)
        self.assertEqual(422,self.client.get('/api/ri/sessions',params={'include_session_id':'s'}).status_code)

    def test_detail_and_both_activity_pages_exclude_raw_outputs_and_foreign_records(self):
        self.db.get(AnalysisRun,'failed').error_message='PRIVATE PROVIDER ERROR'
        self.db.get(AnalysisRun,'failed').result={'token':'PRIVATE RESULT'}
        for index in range(55):
            run=AnalysisRun(id=f'run-{index:03}',session_id='s',requirement_id='r',status='completed',result={'secret':'PRIVATE RESULT'})
            self.db.add(run)
            self.db.add(AuditEvent(id=f'event-{index:03}',actor_name='Recorded reviewer',action='ri.analysis.completed',entity_type='analysis_run',entity_id=run.id,details={'token':'PRIVATE AUDIT'}))
        self.db.add_all([AuditEvent(actor_name='PRIVATE ACTOR',action='ri.session.created',entity_type='ri_session',entity_id='met-s'),
                         AuditEvent(actor_name='PRIVATE ACTOR',action='ri.session.created',entity_type='other',entity_id='s')]);self.db.commit()
        detail=self.client.get(self.path+'/s').json()
        self.assertEqual('r',detail['requirement']['id']);self.assertEqual(56,detail['session']['analysis_run_count'])
        for section,total in [('analysis',56),('audit',55)]:
            first=self.client.get(self.path+'/s/activity',params={'section':section});self.assertEqual(200,first.status_code,first.text)
            data=first.json();self.assertEqual(total,data['total']);self.assertEqual(50,len(data['items']))
            self.assertNotIn('PRIVATE',first.text)
            second=self.client.get(self.path+'/s/activity',params={'section':section,'before':data['next_cursor']}).json()
            self.assertEqual(total,len({r['id'] for r in data['items']+second['items']}))
        self.assertEqual(404,self.client.get(self.path+'/s/activity',params={'before':'completed'}).status_code)
        self.assertEqual(422,self.client.get(self.path,params={'state':'running'}).status_code)

    def test_broken_requirement_link_fails_closed_and_reads_do_not_write(self):
        before=self.db.query(AuditEvent).count()
        self.assertEqual(200,self.client.get(self.path).status_code)
        self.assertEqual(200,self.client.get(self.path+'/s').status_code)
        self.assertEqual(before,self.db.query(AuditEvent).count())
        self.assertEqual(405,self.client.post(self.path,json={'pause':True}).status_code)
        self.db.get(RISession,'s').requirement_id='private-r';self.db.commit()
        for suffix in ['/s','/s/activity']:
            response=self.client.get(self.path+suffix);self.assertEqual(409,response.status_code,response.text)
            self.assertNotIn('PRIVATE SOURCE',response.text)
        for path in ['/api/ri/sessions?project_id=p&include_session_id=s','/api/ri/sessions/s?project_id=p']:
            response=self.client.get(path);self.assertEqual(409,response.status_code,response.text)
            self.assertNotIn('PRIVATE SOURCE',response.text)
