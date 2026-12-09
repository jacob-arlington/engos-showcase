"""Saved post-release observations, never approval or deployment-quality inference."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from sqlalchemy import select
from app import test_refinement_review
from app.models import AuditEvent, IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord, User, WorkspaceMembership


class ReleaseReviewTests(unittest.TestCase):
    setUp=test_refinement_review.RefinementReviewTests.setUp

    def fixture(self):
        now=datetime.now(timezone.utc)
        member=self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u'))
        member.role='Release Manager'
        self.db.add_all([
            IntegrationConnection(id='review-connection',workspace_id='w',project_id='p',created_by='u',provider='github',external_account_id='test',external_account_name='Test',auth_type='github_app',credential_ciphertext='SECRET',settings={},status='connected'),
            IntegrationResource(id='review-resource',connection_id='review-connection',resource_type='repository',external_id='test/repository',name='Test repository',selected=True,metadata_json={}),
            IntegrationSyncRun(id='review-sync',connection_id='review-connection',status='completed',started_at=now-timedelta(minutes=2),completed_at=now-timedelta(minutes=1)),
            SourceRecord(id='release',workspace_id='w',project_id='p',connection_id='review-connection',resource_id='review-resource',object_type='release',external_id='123',title='Disposable v1',payload={'source':'github','draft':False,'published_at':(now-timedelta(days=3)).isoformat(),'secret':'PRIVATE'},ingested_at=now-timedelta(seconds=30)),
            SourceRecord(id='release-marker',workspace_id='w',project_id='p',connection_id='review-connection',resource_id='review-resource',object_type='release_sync',external_id='test/repository',title='Inventory',payload={'source':'github','status':'completed','inventory_complete':True,'release_ids':['123'],'records_seen':1},source_updated_at=now-timedelta(seconds=30),ingested_at=now-timedelta(seconds=30)),
        ]);self.db.commit()
        return now

    def payload(self, now):
        response=self.client.get('/api/projects/p/release-reviews')
        self.assertEqual(200,response.status_code,response.text)
        candidate=response.json()['releases'][0]
        return dict(source_record_id=candidate['id'],source_fingerprint=candidate['fingerprint'],request_id=str(uuid4()),
            window_start=(now-timedelta(days=2)).isoformat(),window_end=(now-timedelta(days=1)).isoformat(),
            outcome='follow_up',summary='Disposable retrospective based on observed test behavior.',follow_up='Review the test failure with the owner.')

    def test_saved_review_is_project_scoped_audited_and_not_an_approval(self):
        now=self.fixture();payload=self.payload(now)
        response=self.client.post('/api/projects/p/release-reviews',json=payload)
        self.assertEqual(201,response.status_code,response.text)
        body=self.client.get('/api/projects/p/release-reviews').json()
        self.assertEqual(1,body['total']);self.assertEqual('follow_up',body['reviews'][0]['outcome'])
        self.assertEqual(payload['summary'],body['reviews'][0]['summary']);self.assertTrue(body['reviews'][0]['source_current'])
        workspace=self.client.get('/api/workspaces/w/release-reviews').json()
        self.assertEqual(1,workspace['total']);self.assertFalse(workspace['can_record']);self.assertIsNone(workspace['project_id'])
        from app.project_card_metrics import _metric_value
        from app.models import Project, Workspace
        metric=_metric_value(self.db,self.db.get(Project,'p'),'Release Review',[])
        self.assertEqual('1',metric['metric']['value']);self.assertIn('manual',metric['description'].lower())
        from app.project_card_metrics import _workspace_metric_value
        self.assertEqual('1',_workspace_metric_value(self.db,self.db.get(Workspace,'w'),'Release Review')['metric']['value'])
        events=self.db.scalars(select(AuditEvent).where(AuditEvent.action=='release.review_recorded')).all()
        self.assertEqual(1,len(events));self.assertNotIn(payload['summary'],json.dumps(events[0].details))
        self.assertNotIn('PRIVATE',json.dumps(body));self.assertNotIn('SECRET',json.dumps(body))
        from app.models import ReleaseApproval, ReleaseDecision
        self.assertEqual(0,self.db.query(ReleaseApproval).count());self.assertEqual(0,self.db.query(ReleaseDecision).count())

    def test_duplicate_or_changed_source_is_not_silently_resubmitted(self):
        now=self.fixture();payload=self.payload(now)
        self.assertEqual(201,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        self.assertEqual(409,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        payload['request_id']=str(uuid4());payload['source_fingerprint']='0'*64
        self.assertEqual(409,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        self.db.get(IntegrationResource,'review-resource').selected=False;self.db.commit()
        self.assertEqual(409,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        archived=self.client.get('/api/projects/p/release-reviews').json()
        self.assertFalse(archived['reviews'][0]['source_current']);self.assertEqual(1,archived['total'])

    def test_window_and_outcome_validation_fail_before_persistence(self):
        now=self.fixture();payload=self.payload(now)
        invalid=[{'window_start':(now-timedelta(days=4)).isoformat()},
                 {'window_end':(now+timedelta(days=1)).isoformat()},
                 {'window_end':payload['window_start']}, {'window_start':'2026-01-01T00:00:00'},
                 {'outcome':'approved'},{'summary':'   '},{'summary':'bad\u0000text'}, {'request_id':'not-a-uuid'}]
        for change in invalid:
            with self.subTest(change=change):self.assertEqual(422,self.client.post('/api/projects/p/release-reviews',json={**payload,**change}).status_code)
        self.assertEqual(0,self.client.get('/api/projects/p/release-reviews').json()['total'])

    def test_actual_membership_not_persona_controls_write_and_read_is_private(self):
        now=self.fixture();payload=self.payload(now)
        member=self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u'));member.role='Developer';self.db.commit()
        self.assertFalse(self.client.get('/api/projects/p/release-reviews').json()['can_record'])
        self.assertEqual(403,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        for path in ['/api/projects/private/release-reviews','/api/workspaces/foreign-w/release-reviews']:
            self.assertEqual(404,self.client.get(path).status_code)
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get('/api/projects/p/release-reviews').status_code)

    def test_missing_inventory_and_draft_are_not_offered_as_published_releases(self):
        empty=self.client.get('/api/projects/p/release-reviews')
        self.assertEqual(200,empty.status_code,empty.text);self.assertEqual([],empty.json()['releases']);self.assertEqual(0,empty.json()['total'])
        now=self.fixture();record=self.db.get(SourceRecord,'release');record.payload={**record.payload,'draft':True};self.db.commit()
        self.assertEqual([],self.client.get('/api/projects/p/release-reviews').json()['releases'])

    def test_paging_keeps_full_counts_with_ties_and_rejects_foreign_cursor(self):
        from app.models import ReleaseReview
        now=self.fixture();payload=self.payload(now)
        self.assertEqual(201,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        template=self.db.scalar(select(ReleaseReview));self.db.refresh(template)
        for index in range(52):
            self.db.add(ReleaseReview(id=f'review-{index:03}',workspace_id='w',project_id='p',created_by='u',request_id=str(uuid4()),source_record_id=template.source_record_id,source_fingerprint=template.source_fingerprint,release_snapshot=template.release_snapshot,window_start=template.window_start,window_end=template.window_end,outcome='no_follow_up',summary='Saved review',follow_up='',created_at=now))
        self.db.add(ReleaseReview(id='other-project-review',workspace_id='w',project_id='p2',created_by='u',request_id=str(uuid4()),source_record_id=template.source_record_id,source_fingerprint=template.source_fingerprint,release_snapshot=template.release_snapshot,window_start=template.window_start,window_end=template.window_end,outcome='no_follow_up',summary='Second project',follow_up=''))
        self.db.commit()
        first=self.client.get('/api/projects/p/release-reviews').json()
        second=self.client.get('/api/projects/p/release-reviews',params={'after':first['next_cursor']}).json()
        self.assertEqual(53,first['total']);self.assertEqual(50,len(first['reviews']));self.assertEqual(3,len(second['reviews']))
        self.assertEqual(53,len({row['id'] for row in first['reviews']+second['reviews']}))
        self.assertEqual(422,self.client.get('/api/projects/p/release-reviews?after=other-project-review').status_code)
        self.assertEqual(54,self.client.get('/api/workspaces/w/release-reviews').json()['total'])

    def test_failed_inventory_deselection_and_disconnect_do_not_enable_new_reviews(self):
        now=self.fixture();payload=self.payload(now)
        self.db.add(IntegrationSyncRun(id='new-failure',connection_id='review-connection',status='failed',started_at=now,completed_at=now));self.db.commit()
        self.assertEqual([],self.client.get('/api/projects/p/release-reviews').json()['releases'])
        self.assertEqual(409,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        self.db.delete(self.db.get(IntegrationSyncRun,'new-failure'));self.db.commit()
        self.assertEqual(201,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        self.db.get(IntegrationConnection,'review-connection').status='disconnected';self.db.commit()
        saved=self.client.get('/api/projects/p/release-reviews').json()
        self.assertEqual(1,saved['total']);self.assertFalse(saved['reviews'][0]['source_current'])
        self.assertEqual(409,self.client.post('/api/projects/p/release-reviews',json={**payload,'request_id':str(uuid4())}).status_code)

    def test_pending_import_discloses_wait_without_losing_saved_reviews(self):
        now=self.fixture();payload=self.payload(now)
        self.assertEqual(201,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        run=IntegrationSyncRun(id='pending-import',connection_id='review-connection',status='queued',started_at=now)
        self.db.add(run);self.db.commit()
        for status in ['queued','running','failed','completed']:
            with self.subTest(status=status):
                run.status=status;self.db.commit()
                data=self.client.get('/api/projects/p/release-reviews').json()
                self.assertEqual(1,data['total'])
                self.assertEqual([],data['releases'])
                self.assertTrue(data['reviews'][0]['source_current'])
                self.assertNotIn('release frequency',data['source_reason'])
                if status in {'queued','running'}:
                    self.assertIn('Wait for it to finish',data['source_reason'])
                    self.assertNotIn('retry',data['source_reason'])
                elif status=='failed':
                    self.assertIn('Project Settings',data['source_reason'])
                else:
                    self.assertIn('does not match',data['source_reason'])
                self.assertEqual(409,self.client.post('/api/projects/p/release-reviews',json={**payload,'request_id':str(uuid4())}).status_code)
        self.db.delete(run);self.db.commit()
        restored=self.client.get('/api/projects/p/release-reviews').json()
        self.assertEqual(1,len(restored['releases']))
        self.assertTrue(restored['reviews'][0]['source_current'])

    def test_approval_is_not_a_retrospective_and_old_reviews_remain_only_in_history(self):
        from app.models import ReleaseApproval, ReleaseReview, Project
        from app.project_card_metrics import _metric_value
        now=self.fixture()
        self.db.add(ReleaseApproval(workspace_id='w',project_id='p',release_reference='Disposable v1',gate_name='Approval',approver_user_id='u',requested_by_user_id='u',due_at=now,status='approved'))
        self.db.commit()
        self.assertEqual('0',_metric_value(self.db,self.db.get(Project,'p'),'Release Review',[])['metric']['value'])
        payload=self.payload(now);self.assertEqual(201,self.client.post('/api/projects/p/release-reviews',json=payload).status_code)
        row=self.db.scalar(select(ReleaseReview));row.created_at=now-timedelta(days=31);self.db.commit()
        self.assertEqual('0',_metric_value(self.db,self.db.get(Project,'p'),'Release Review',[])['metric']['value'])
        self.assertEqual(1,self.client.get('/api/projects/p/release-reviews').json()['total'])
