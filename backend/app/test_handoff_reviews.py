"""Real scoped handoff lifecycle, provider inventory validation and retained audit history."""
from datetime import timedelta
import unittest
from uuid import uuid4
from sqlalchemy import select,event
from app import test_refinement_review
from app.auth import current_principal
from app.models import (AuditEvent, HandoffReview, HandoffReviewEvent, IntegrationConnection, IntegrationResource,
    IntegrationSyncRun, Project, SourceRecord, User, WorkspaceMembership, now_utc)
from app.schemas import Principal
from app.work_item_semantics import story_classification_fingerprint


def seed_inventory(db, provider='jira'):
    at = now_utc()
    db.add(User(id='qa', subject='review-qa', display_name='Independent QA', role='QA Engineer')); db.flush()
    db.add(WorkspaceMembership(workspace_id='w', user_id='qa', role='QA Engineer'))
    metadata = {'_engos_story_type_aliases':['Story'], '_engos_workflow_phase_mapping':{
        'requirements':['Backlog'],'development':['In Progress'],'qa':['Testing'],'release':['Release'],
        'done':['Done'],'blocked':['Blocked'],'handoff_ready':['Ready'],'not_started':[]}}
    db.add(IntegrationConnection(id='handoff-c', workspace_id='w', project_id='p', created_by='u', provider=provider,
        external_account_id='fixture', auth_type='oauth', credential_ciphertext='PRIVATE SECRET', status='connected')); db.flush()
    db.add(IntegrationResource(id='handoff-r', connection_id='handoff-c', resource_type='board_project' if provider=='jira' else 'ado_project',
        external_id='EGVT', name='Disposable provider project', selected=True, metadata_json=metadata))
    db.add(IntegrationSyncRun(id='handoff-sync', connection_id='handoff-c', status='completed', records_saved=1,
        started_at=at-timedelta(minutes=1), completed_at=at)); db.flush()
    db.add(SourceRecord(id='source-work', workspace_id='w', project_id='p', connection_id='handoff-c', resource_id='handoff-r',
        object_type='work_item', external_id='EGVT-1', title='Disposable mapped work item',
        payload={'source':provider,'issue_type':'Story','status':'Ready','private_field':'PRIVATE PAYLOAD'}, source_updated_at=at))
    db.add(SourceRecord(id='source-marker', workspace_id='w', project_id='p', connection_id='handoff-c', resource_id='handoff-r',
        object_type='work_item_sync', external_id='EGVT', title='Current inventory', payload={'source':provider,'status':'completed',
            'work_item_inventory_complete':True,'work_item_ids':['EGVT-1'],'story_classification_fingerprint':story_classification_fingerprint(metadata)}, source_updated_at=at))
    db.commit()


class HandoffReviewTests(unittest.TestCase):
    def setUp(self):
        test_refinement_review.RefinementReviewTests.setUp(self)
        seed_inventory(self.db)
        self.path='/api/projects/p/handoff-reviews'

    def actor(self, subject='reviewer'):
        self.client.app.dependency_overrides[current_principal]=lambda:Principal(subject=subject, display_name='Account', role='Admin')

    def payload(self):
        response=self.client.get('/api/projects/p/handoff-candidates')
        self.assertEqual(200,response.status_code,response.text)
        self.assertEqual(1,response.json()['total'],response.text)
        source=response.json()['candidates'][0]
        return dict(request_id=str(uuid4()),source_record_id=source['source_record_id'],source_fingerprint=source['fingerprint'],reviewer_id='qa',note='Please review this disposable handoff.')

    def create(self):
        response=self.client.post(self.path,json=self.payload());self.assertEqual(201,response.status_code,response.text)
        return response.json()

    def change(self,row,action,expected=200):
        response=self.client.post(self.path+'/'+row['id']+'/transitions',json={'version':row['version'],'action':action,'note':'Disposable transition note'})
        self.assertEqual(expected,response.status_code,response.text)
        return response.json()

    def test_current_source_candidates_use_actual_mappings_for_both_providers(self):
        self.payload()
        connection=self.db.get(IntegrationConnection,'handoff-c');connection.provider='azure_devops'
        self.db.get(IntegrationResource,'handoff-r').resource_type='ado_project'
        for row in self.db.scalars(select(SourceRecord)).all():row.payload={**row.payload,'source':'azure_devops'}
        self.db.commit();self.payload()
        resource=self.db.get(IntegrationResource,'handoff-r');resource.selected=False;self.db.commit()
        response=self.client.get('/api/projects/p/handoff-candidates').json()
        self.assertEqual([],response['candidates']);self.assertTrue(response['reason'])

    def test_lifecycle_persists_versions_history_and_real_card_totals(self):
        payload=self.payload();row=self.client.post(self.path,json=payload).json()
        self.assertEqual(409,self.client.post(self.path,json=payload).status_code)
        self.assertEqual(409,self.client.post(self.path,json={**payload,'request_id':str(uuid4())}).status_code)
        self.assertEqual('pending',row['status']);self.assertNotIn('accept',row['actions'])
        old=row;row=self.change(row,'pause');self.assertEqual('paused',row['status'])
        self.change(old,'cancel',409)
        row=self.change(row,'resume');self.assertEqual(3,row['version'])
        self.actor('review-qa');row=self.change(row,'accept');self.assertEqual('accepted',row['status'])
        self.change(row,'accept',409)
        self.actor();inventory=self.client.get(self.path).json()
        self.assertEqual({'pending':0,'paused':0,'accepted':1,'returned':0,'cancelled':0},inventory['summary'])
        history=self.client.get(self.path+'/'+row['id']+'/history').json()
        self.assertEqual(['accept','resume','pause','created'],[event['action'] for event in history['events']])
        from app.project_card_metrics import _metric_value,_workspace_metric_value
        from app.models import Workspace
        for card in [_metric_value(self.db,self.db.get(Project,'p'),'Handoff Signals',[]),_workspace_metric_value(self.db,self.db.get(Workspace,'w'),'Handoff Signals')]:
            self.assertEqual('0',card['metric']['value']);self.assertIn('acknowledges receipt only',card['description'])
        self.assertEqual(4,len(self.db.scalars(select(HandoffReviewEvent)).all()))
        audits=self.db.scalars(select(AuditEvent).where(AuditEvent.action.like('handoff_review.%'))).all()
        self.assertEqual(4,len(audits));self.assertNotIn(payload['note'],str([event.details for event in audits]))
        self.assertIsNone(self.db.get(HandoffReview,row['id']).open_key)

    def test_stale_mapping_source_state_and_receiver_loss_disable_resume_or_receipt(self):
        row=self.create();self.actor('review-qa')
        item=self.db.get(SourceRecord,'source-work');item.title='Changed source title';self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['requests'][0]['source_current'])
        self.change(row,'accept',409)
        row=self.change(row,'return');self.assertEqual('returned',row['status'])
        self.actor();row=self.create()
        self.db.get(SourceRecord,'source-work').title='Changed source again';self.db.commit()
        row=self.change(row,'pause')
        self.change(row,'resume',409)
        row=self.change(row,'cancel');self.assertEqual('cancelled',row['status'])
        row=self.create();self.actor('review-qa')
        self.db.get(User,'qa').is_active=False;self.db.commit();self.change(row,'accept',403)
        self.actor();self.assertFalse(self.client.get(self.path).json()['requests'][0]['reviewer_available'])
        self.change(row,'cancel')

    def test_mapping_fingerprint_failed_sync_and_disconnect_fail_closed(self):
        row=self.create();payload=self.payload()
        resource=self.db.get(IntegrationResource,'handoff-r')
        resource.metadata_json={**resource.metadata_json,'_engos_story_type_aliases':['Different type']};self.db.commit()
        response=self.client.get('/api/projects/p/handoff-candidates').json();self.assertTrue(response['reason']);self.assertEqual(0,response['total'])
        self.assertEqual(409,self.client.post(self.path,json={**payload,'request_id':str(uuid4())}).status_code)
        self.db.get(IntegrationConnection,'handoff-c').status='disconnected';self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['requests'][0]['source_current'])
        self.assertEqual(1,self.client.get(self.path).json()['total'])
        self.change(row,'cancel')

    def test_membership_persona_independence_validation_and_no_sensitive_payloads(self):
        payload=self.payload()
        for changes in [{'reviewer_id':'u'},{'reviewer_id':'foreign'},{'source_record_id':'foreign'},{'source_fingerprint':'b'*64},{'note':'   '},{'note':'bad\x00note'},{'unexpected':'ignored'}]:
            response=self.client.post(self.path,json={**payload,**changes})
            self.assertIn(response.status_code,{409,422},response.text)
        member=self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u'));member.role='Stakeholder';self.db.commit()
        self.assertEqual(403,self.client.post(self.path,json=payload).status_code)
        for path in ['/api/projects/private/handoff-reviews','/api/workspaces/foreign-w/handoff-reviews','/api/projects/p2/handoff-reviews/foreign/history']:
            self.assertEqual(404,self.client.get(path).status_code)
        for path in [self.path,'/api/projects/p/handoff-candidates','/api/workspaces/w/handoff-reviews']:
            response=self.client.get(path);self.assertEqual(200,response.status_code,response.text)
            self.assertEqual('no-store, private',response.headers['cache-control']);self.assertNotIn('PRIVATE',response.text)
            self.assertNotIn('email',response.text);self.assertNotIn('credential',response.text)
        member.role='Developer';self.db.commit();row=self.create()
        self.assertEqual(404,self.client.post('/api/projects/p2/handoff-reviews/'+row['id']+'/transitions',json={'version':1,'action':'cancel','note':'Wrong scope'}).status_code)
        self.actor('review-qa');self.change(row,'pause',409)

    def test_empty_scope_reads_and_workspace_view_are_read_only(self):
        before=self.db.query(AuditEvent).count()
        response=self.client.get('/api/projects/p2/handoff-reviews').json()
        self.assertEqual(0,response['total']);self.assertEqual(0,response['candidate_status']['total'])
        workspace=self.client.get('/api/workspaces/w/handoff-reviews').json()
        self.assertTrue(workspace['read_only']);self.assertFalse(workspace['can_request']);self.assertEqual([],workspace['reviewers'])
        self.assertIn('Select a project',workspace['candidate_status']['reason'])
        self.assertEqual(before,self.db.query(AuditEvent).count())

    def test_candidates_requests_and_history_page_without_losing_full_totals(self):
        row=self.create();original=self.db.get(SourceRecord,'source-work');keys=['EGVT-1']
        metadata=self.db.get(IntegrationResource,'handoff-r').metadata_json
        self.db.add(IntegrationResource(id='handoff-r2',connection_id='handoff-c',resource_type='board_project',external_id='SECOND',name='Second fixture project',selected=True,metadata_json=metadata));self.db.flush()
        second_keys=[]
        for index in range(53):
            key=f'EGVT-{index+10}';(keys if index%2==0 else second_keys).append(key)
            self.db.add(SourceRecord(id=f'page-source-{index:03}',workspace_id='w',project_id='p',connection_id='handoff-c',resource_id='handoff-r' if index%2==0 else 'handoff-r2',
                object_type='work_item',external_id=key,title='Another disposable item',payload=dict(original.payload),source_updated_at=now_utc()))
        marker=self.db.get(SourceRecord,'source-marker');marker.payload={**marker.payload,'work_item_ids':keys}
        self.db.add(SourceRecord(id='source-marker2',workspace_id='w',project_id='p',connection_id='handoff-c',resource_id='handoff-r2',object_type='work_item_sync',external_id='SECOND',title='Second complete inventory',payload={**marker.payload,'work_item_ids':second_keys},source_updated_at=now_utc()));self.db.commit()
        reads=[]
        def count_reads(_conn,_cursor,statement,_parameters,_context,_many):
            if statement.startswith('SELECT') and 'FROM integration_resources' in statement:reads.append(statement)
        event.listen(self.engine,'before_cursor_execute',count_reads)
        try:first=self.client.get('/api/projects/p/handoff-candidates').json()
        finally:event.remove(self.engine,'before_cursor_execute',count_reads)
        self.assertEqual(54,first['total'],first);self.assertLess(len(reads),15,'Resource queries must not grow one per interleaved candidate.')
        second=self.client.get('/api/projects/p/handoff-candidates',params={'after':first['next_cursor']}).json()
        self.assertEqual([50,4],[len(first['candidates']),len(second['candidates'])])
        self.assertEqual(54,len({item['source_record_id'] for item in first['candidates']+second['candidates']}))
        at=now_utc()
        for index in range(53):self.db.add(HandoffReview(id=f'page-request-{index:03}',workspace_id='w',project_id='p',request_id=str(uuid4()),
            requested_by='u',reviewer_id='qa',source_record_id=original.id,source_fingerprint='b'*64,snapshot=row['snapshot'],note='Historical synthetic request',
            status='accepted',open_key=None,version=1,created_at=at))
        for version in range(2,57):self.db.add(HandoffReviewEvent(review_id=row['id'],version=version,actor_id='u',actor_name='Fixture',action='pause',note='History page fixture'))
        self.db.commit()
        first=self.client.get(self.path).json();second=self.client.get(self.path,params={'after':first['next_cursor']}).json()
        self.assertEqual(54,first['total']);self.assertEqual([50,4],[len(first['requests']),len(second['requests'])])
        self.assertEqual(54,len({item['id'] for item in first['requests']+second['requests']}))
        history=self.client.get(self.path+'/'+row['id']+'/history').json()
        older=self.client.get(self.path+'/'+row['id']+'/history',params={'before_version':history['next_before_version']}).json()
        self.assertEqual([50,6],[len(history['events']),len(older['events'])]);self.assertEqual(56,len({event['version'] for event in history['events']+older['events']}))
        self.assertEqual(422,self.client.get('/api/projects/p2/handoff-reviews',params={'after':row['id']}).status_code)
        self.assertEqual(422,self.client.get(self.path+'/'+row['id']+'/history',params={'before_version':2147483648}).status_code)
