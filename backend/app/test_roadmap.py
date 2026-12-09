"""Real API scope, manual planning semantics, optimistic edits and card parity."""
import unittest
from uuid import uuid4
from sqlalchemy import select
from app import test_refinement_review
from app.models import AuditEvent, Project, RoadmapInitiative, RoadmapRevision, User, WorkspaceMembership
from app.project_card_metrics import _metric_value, _workspace_metric_value


class RoadmapTests(unittest.TestCase):
    setUp = test_refinement_review.RefinementReviewTests.setUp

    def manager(self):
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u')).role = 'BA / PO'
        self.db.commit()

    def payload(self, **changes):
        values = dict(title='Disposable product initiative', owner_id='u', strategic_outcome='Reduce duplicate requirement entry',
            outcome_reference='https://example.com/test-strategy', priority='high', position=1,
            target_start='2026-11-01', target_end='2026-12-01', status='planned', request_id=str(uuid4()))
        values.update(changes)
        return values

    def create(self):
        self.manager(); response = self.client.post('/api/projects/p/roadmap', json=self.payload())
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def edit_payload(self, row, **changes):
        return {key: value for key, value in {**row, **changes}.items() if key in {
            'title','owner_id','strategic_outcome','outcome_reference','priority','position','target_start','target_end','status','version'}}

    def test_actual_membership_controls_writes_not_persona(self):
        self.assertFalse(self.client.get('/api/projects/p/roadmap').json()['can_manage'])
        self.assertEqual(403, self.client.post('/api/projects/p/roadmap', json=self.payload()).status_code)
        self.manager(); self.assertTrue(self.client.get('/api/projects/p/roadmap').json()['can_manage'])
        for path in ['/api/projects/private/roadmap', '/api/workspaces/foreign-w/roadmap']:
            self.assertEqual(404, self.client.get(path).status_code)
        self.db.get(User, 'u').is_active = False; self.db.commit()
        self.assertEqual(403, self.client.get('/api/projects/p/roadmap').status_code)

    def test_create_replay_audit_and_card_parity(self):
        self.manager(); payload = self.payload()
        created = self.client.post('/api/projects/p/roadmap', json=payload)
        self.assertEqual(201, created.status_code, created.text)
        self.assertEqual(409, self.client.post('/api/projects/p/roadmap', json=payload).status_code)
        inventory = self.client.get('/api/projects/p/roadmap').json()
        self.assertEqual(1, inventory['total']); self.assertEqual({'planned':1}, inventory['summary'])
        card = _metric_value(self.db, self.db.get(Project,'p'), 'Product Roadmap', [])
        self.assertEqual('1', card['metric']['value'])
        self.assertIn('not an AI-generated strategy', card['description'])
        audit = self.db.scalar(select(AuditEvent).where(AuditEvent.action=='roadmap.initiative_created'))
        self.assertEqual('p', audit.details['project_id'])
        self.assertNotIn(payload['strategic_outcome'], str(audit.details))
        self.assertNotIn(payload['outcome_reference'], str(audit.details))
        self.assertEqual(1, len(self.db.scalars(select(RoadmapRevision)).all()))

    def test_invalid_dates_owner_reference_and_control_text_fail_without_write(self):
        self.manager()
        for change in [{'target_end':'2026-10-01'}, {'owner_id':'foreign-member'}, {'title':'   '},
            {'title':'bad\x00title'}, {'outcome_reference':'javascript:alert(1)'}, {'outcome_reference':'https://user:secret@example.com'},
            {'outcome_reference':'https://[invalid'}, {'position':True}, {'priority':'urgent'}, {'unknown_field':'ignored'}]:
            with self.subTest(change=change):
                response=self.client.post('/api/projects/p/roadmap',json={**self.payload(),**change})
                self.assertEqual(422,response.status_code,response.text)
        self.assertEqual(0,self.client.get('/api/projects/p/roadmap').json()['total'])

    def test_edit_conflict_cancellation_restore_and_history(self):
        row=self.create(); path=f"/api/projects/p/roadmap/{row['id']}"
        payload=self.edit_payload(row,status='cancelled')
        changed=self.client.put(path,json=payload);self.assertEqual(200,changed.status_code,changed.text)
        self.assertEqual(2,changed.json()['version'])
        self.assertEqual(409,self.client.put(path,json=payload).status_code)
        self.assertEqual('0',_metric_value(self.db,self.db.get(Project,'p'),'Product Roadmap',[])['metric']['value'])
        restored=self.client.put(path,json=self.edit_payload(changed.json(),status='active'))
        self.assertEqual(200,restored.status_code,restored.text)
        self.assertEqual('1',_metric_value(self.db,self.db.get(Project,'p'),'Product Roadmap',[])['metric']['value'])
        history=self.client.get(path+'/history').json()['revisions']
        self.assertEqual([3,2,1],[item['version'] for item in history])
        self.assertEqual(['active','cancelled','planned'],[item['snapshot']['status'] for item in history])
        self.assertEqual(3,len(self.db.scalars(select(AuditEvent).where(AuditEvent.action.like('roadmap.%'))).all()))

    def test_cross_project_edits_history_and_cursors_are_rejected(self):
        row=self.create()
        self.assertEqual(404,self.client.put(f"/api/projects/p2/roadmap/{row['id']}",json=self.edit_payload(row)).status_code)
        self.assertEqual(404,self.client.get(f"/api/projects/p2/roadmap/{row['id']}/history").status_code)
        self.assertEqual(422,self.client.get('/api/projects/p2/roadmap',params={'after':row['id']}).status_code)
        self.assertEqual([],self.client.get('/api/projects/p2/roadmap').json()['initiatives'])
        workspace=self.client.get('/api/workspaces/w/roadmap').json()
        self.assertFalse(workspace['can_manage']);self.assertEqual(1,workspace['total'])

    def test_lost_owner_is_disclosed_and_requires_reassignment_for_edit(self):
        row=self.create()
        self.db.add(User(id='owner',subject='owner',display_name='Owner',role='Developer'));self.db.flush()
        self.db.add(WorkspaceMembership(workspace_id='w',user_id='owner',role='Developer'));self.db.commit()
        updated=self.client.put(f"/api/projects/p/roadmap/{row['id']}",json=self.edit_payload(row,owner_id='owner')).json()
        self.db.get(User,'owner').is_active=False;self.db.commit()
        inventory=self.client.get('/api/projects/p/roadmap').json()
        self.assertFalse(inventory['initiatives'][0]['owner_available'])
        card=_metric_value(self.db,self.db.get(Project,'p'),'Product Roadmap',[])
        self.assertIn({'label':'Owner reassignment required','value':'1'},card['details'])
        self.assertEqual(422,self.client.put(f"/api/projects/p/roadmap/{row['id']}",json=self.edit_payload(updated,status='active')).status_code)

    def test_zero_is_recorded_inventory_not_inferred_strategy(self):
        card=_metric_value(self.db,self.db.get(Project,'p'),'Product Roadmap',[])
        self.assertEqual('0',card['metric']['value'])
        unscoped=_metric_value(None,self.db.get(Project,'p'),'Product Roadmap',[])
        self.assertEqual('N/A',unscoped['metric']['value'])

    def test_oversized_versions_and_history_cursors_are_rejected_before_sql(self):
        row=self.create();path=f"/api/projects/p/roadmap/{row['id']}"
        self.assertEqual(422,self.client.put(path,json=self.edit_payload(row,version=2**100)).status_code)
        self.assertEqual(422,self.client.get(path+'/history',params={'before_version':2**100}).status_code)
        self.assertEqual(1,self.db.get(RoadmapInitiative,row['id']).version)

    def test_paging_does_not_truncate_totals_and_history_is_keyset_paged(self):
        row=self.create()
        for index in range(52):
            response=self.client.post('/api/projects/p/roadmap',json={**self.payload(),'title':f'Initiative {index}'})
            self.assertEqual(201,response.status_code,response.text)
        first=self.client.get('/api/projects/p/roadmap').json()
        second=self.client.get('/api/projects/p/roadmap',params={'after':first['next_cursor']}).json()
        self.assertEqual(53,first['total']);self.assertEqual(50,len(first['initiatives']));self.assertEqual(3,len(second['initiatives']))
        self.assertEqual(53,len({item['id'] for item in first['initiatives']+second['initiatives']}))
        self.assertEqual('53',_metric_value(self.db,self.db.get(Project,'p'),'Product Roadmap',[])['metric']['value'])
        for version in range(1,53):
            changed=self.client.put(f"/api/projects/p/roadmap/{row['id']}",json=self.edit_payload(row,version=version,title=f'Version {version+1}'))
            self.assertEqual(200,changed.status_code,changed.text)
        first=self.client.get(f"/api/projects/p/roadmap/{row['id']}/history").json()
        second=self.client.get(f"/api/projects/p/roadmap/{row['id']}/history",params={'before_version':first['next_before_version']}).json()
        self.assertEqual(list(range(53,0,-1)),[item['version'] for item in first['revisions']+second['revisions']])


class DigitalTransformationTests(RoadmapTests):
    def transformation(self, **changes):
        values = dict(title='Fill every dashboard card from real data', kind='digital_transformation',
            outcome_metric='Cards with real data', outcome_unit='cards', baseline_value=0, target_value=50)
        values.update(changes)
        return self.payload(**values)

    def test_transformation_needs_measured_outcome_and_stays_off_the_product_roadmap(self):
        self.manager()
        card = _metric_value(self.db, self.db.get(Project, 'p'), 'Digital Transformation', [])
        self.assertEqual('N/A', card['metric']['value'])
        self.assertEqual(422, self.client.post('/api/projects/p/roadmap', json=self.transformation(target_value=0)).status_code)
        self.assertEqual(422, self.client.post('/api/projects/p/roadmap', json=self.transformation(outcome_unit='')).status_code)
        self.assertEqual(422, self.client.post('/api/projects/p/roadmap', json=self.payload(outcome_metric='x')).status_code)
        created = self.client.post('/api/projects/p/roadmap', json=self.transformation(actual_value=10, status='active'))
        self.assertEqual(201, created.status_code, created.text)
        self.assertEqual('digital_transformation', created.json()['kind'])
        self.assertEqual(201, self.client.post('/api/projects/p/roadmap', json=self.payload()).status_code)
        self.db.expire_all()
        card = _metric_value(self.db, self.db.get(Project, 'p'), 'Digital Transformation', [])
        self.assertEqual('1', card['metric']['value'])
        self.assertIn('20% of the way from baseline to target', card['details'][0]['value'])
        self.assertEqual('1 with a recorded actual · 0 at or past target', card['status_line'])
        self.assertEqual('1', _metric_value(self.db, self.db.get(Project, 'p'), 'Product Roadmap', [])['metric']['value'])
