"""Real API authorization, immutable snapshots, bounded history and schedules."""
import unittest
from datetime import datetime,timedelta,timezone
from uuid import uuid4
from unittest.mock import patch
from sqlalchemy import func,select
from app import test_refinement_review
from app.models import AuditEvent,EvidenceReport,EvidenceReportSchedule,Project,User,Workspace,WorkspaceMembership
from app.evidence_reports import REPORT_CARDS,process_due_reports
from app.project_card_metrics import CARD_METRIC_RULES,normalize_title,_metric_value,_workspace_metric_value


class EvidenceReportTests(unittest.TestCase):
    setUp=test_refinement_review.RefinementReviewTests.setUp

    def manager(self):
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u')).role='Eng Manager'
        self.db.commit()

    def payload(self,**changes):
        return {'title':'Executive evidence Δ','note':'Operator note <script> stays text.','request_id':str(uuid4()),**changes}

    def observations(self,db,project,titles,workspace=None,**kwargs):
        return [{'id':'metric','title':title,'metric':{'value':0 if index==0 else '99.9%' if index==2 else 'N/A','label':'observed'},
            'description':'Measured source' if index in (0,2) else 'Source unavailable',
            'details':[{'label':'Passed / total','value':'1432 / 1433'}],
            'provenance':{'project_id':project.id if project else None,'workspace_id':project.workspace_id if project else workspace.id,
                'source':'fixture_source','formula':'passed / tests','credential':'NEVER_INCLUDE_CREDENTIAL'},
            'raw_provider_payload':{'token':'NEVER_INCLUDE_CREDENTIAL'}} for index,title in enumerate(titles)]

    def create(self,**changes):
        self.manager()
        with patch('app.evidence_reports.live_card_metrics',side_effect=self.observations):
            response=self.client.post('/api/projects/p/executive-reports',json=self.payload(**changes))
        self.assertEqual(201,response.status_code,response.text)
        return response.json()

    def test_actual_membership_inactive_accounts_and_foreign_scopes(self):
        self.assertFalse(self.client.get('/api/projects/p/executive-reports').json()['can_manage'])
        self.assertEqual(403,self.client.post('/api/projects/p/executive-reports',json=self.payload()).status_code)
        self.assertEqual(404,self.client.get('/api/projects/private/executive-reports').status_code)
        self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/executive-reports').status_code)
        self.manager();self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get('/api/projects/p/executive-reports').status_code)

    def test_real_card_calculations_capture_missing_sources_without_mock_values(self):
        self.manager()
        self.assertTrue(all(normalize_title(title) in CARD_METRIC_RULES for title in REPORT_CARDS))
        response=self.client.post('/api/projects/p/executive-reports',json=self.payload())
        self.assertEqual(201,response.status_code,response.text)
        sections=response.json()['snapshot']['sections']
        self.assertEqual(list(REPORT_CARDS),[row['title'] for row in sections])
        self.assertTrue(any(row['value']=='N/A' and not row['available'] for row in sections))

    def test_snapshot_keeps_zero_unavailable_provenance_and_does_not_return_provider_payloads(self):
        row=self.create();snapshot=row['snapshot']
        self.assertEqual('0',snapshot['sections'][0]['value'])
        self.assertTrue(snapshot['sections'][0]['available'])
        self.assertEqual(2,snapshot['measured_sections'])
        self.assertEqual(12,snapshot['total_sections'])
        self.assertEqual('N/A',snapshot['sections'][1]['value'])
        self.assertIn('passed / tests',str(snapshot))
        self.assertNotIn('NEVER_INCLUDE_CREDENTIAL',str(row))
        self.assertEqual(row,self.client.get('/api/projects/p/executive-reports/'+row['id']).json())
        self.assertEqual(404,self.client.get('/api/projects/p2/executive-reports/'+row['id']).status_code)
        self.assertEqual(200,self.client.get('/api/workspaces/w/executive-reports/'+row['id']).status_code)
        audit=self.db.scalar(select(AuditEvent).where(AuditEvent.action=='evidence_report.created'))
        self.assertNotIn('Operator note',str(audit.details))
        self.assertNotIn('1432',str(audit.details))
        self.assertEqual(row['fingerprint'],audit.details['fingerprint'])
        self.assertEqual('1',_metric_value(self.db,self.db.get(Project,'p'),'Executive Summary',[])['metric']['value'])
        self.assertEqual('0',_metric_value(self.db,self.db.get(Project,'p2'),'Executive Summary',[])['metric']['value'])
        self.assertEqual('1',_workspace_metric_value(self.db,self.db.get(Workspace,'w'),'Executive Summary')['metric']['value'])

    def test_replayed_request_is_rejected_and_source_scope_mismatch_does_not_persist(self):
        request=str(uuid4());row=self.create(request_id=request)
        self.assertEqual(409,self.client.post('/api/projects/p/executive-reports',json=self.payload(request_id=request)).status_code)
        cards=self.observations(None,self.db.get(Project,'p2'),list(REPORT_CARDS))
        with patch('app.evidence_reports.live_card_metrics',return_value=cards):
            invalid=self.client.post('/api/projects/p/executive-reports',json=self.payload())
        self.assertEqual(503,invalid.status_code,invalid.text)
        self.assertEqual(1,self.db.scalar(select(func.count()).select_from(EvidenceReport)))
        self.assertEqual(1,len(self.client.get('/api/projects/p/executive-reports').json()['reports']))

    def test_paging_keeps_total_and_scope_bound_cursors(self):
        row=self.create();snapshot=row['snapshot']
        for index in range(51):
            self.db.add(EvidenceReport(workspace_id='w',project_id='p',title=f'Snapshot {index}',snapshot=snapshot,fingerprint=row['fingerprint']))
        self.db.commit()
        first=self.client.get('/api/projects/p/executive-reports').json()
        second=self.client.get('/api/projects/p/executive-reports',params={'before':first['next_cursor']}).json()
        self.assertEqual(52,first['total']);self.assertEqual(50,len(first['reports']));self.assertEqual(2,len(second['reports']))
        self.assertEqual(52,len({item['id'] for item in first['reports']+second['reports']}))
        self.assertEqual(404,self.client.get('/api/projects/p2/executive-reports',params={'before':first['next_cursor']}).status_code)

    def test_pdf_export_uses_saved_snapshot_and_is_private(self):
        row=self.create()
        response=self.client.get('/api/projects/p/executive-reports/'+row['id']+'/pdf')
        self.assertEqual(200,response.status_code,response.text[:100] if response.status_code!=200 else '')
        self.assertTrue(response.content.startswith(b'%PDF-'))
        self.assertEqual('application/pdf',response.headers['content-type'])
        self.assertEqual('no-store, private',response.headers['cache-control'])
        self.assertNotIn(b'/JavaScript',response.content)
        self.assertEqual(row['snapshot'],self.client.get('/api/projects/p/executive-reports/'+row['id']).json()['snapshot'])
        self.assertEqual(404,self.client.get('/api/projects/private/executive-reports/'+row['id']+'/pdf').status_code)

    def schedule(self):
        self.manager()
        response=self.client.post('/api/projects/p/report-schedules',json=self.payload(cadence='daily',
            next_run_at=(datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat()))
        self.assertEqual(201,response.status_code,response.text)
        return response.json()

    def test_due_schedule_is_atomic_deduplicated_and_skips_missed_intervals(self):
        schedule=self.schedule();due=datetime.fromisoformat(schedule['next_run_at'])
        with patch('app.evidence_reports.live_card_metrics',side_effect=self.observations):
            result=process_due_reports(self.db,due+timedelta(days=3,seconds=1));self.db.commit()
        self.assertEqual({'generated':1,'paused':0,'failed':0},result)
        self.assertEqual(1,self.db.scalar(select(func.count()).select_from(EvidenceReport)))
        row=self.db.get(EvidenceReportSchedule,schedule['id'])
        self.assertEqual(due+timedelta(days=4),row.next_run_at.replace(tzinfo=timezone.utc))
        self.assertEqual(0,process_due_reports(self.db,due+timedelta(days=3,seconds=1))['generated'])

    def test_schedule_revalidates_owner_and_failure_retains_no_partial_report(self):
        schedule=self.schedule();due=datetime.fromisoformat(schedule['next_run_at'])
        def fail(*args,**kwargs):
            self.db.add(EvidenceReport(workspace_id='w',project_id='p',title='Partial',snapshot={},fingerprint='x'))
            self.db.flush();raise RuntimeError('UNSAFE_PROVIDER_RESPONSE')
        with patch('app.evidence_reports.capture_report',side_effect=fail):
            self.assertEqual(1,process_due_reports(self.db,due)['failed']);self.db.commit()
        self.assertEqual(0,self.db.scalar(select(func.count()).select_from(EvidenceReport)))
        row=self.db.get(EvidenceReportSchedule,schedule['id'])
        self.assertEqual('generation_failed',row.last_error)
        self.assertEqual(0,process_due_reports(self.db,due+timedelta(minutes=1))['failed'])
        self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(1,process_due_reports(self.db,due+timedelta(minutes=16))['paused']);self.db.commit()
        self.assertEqual('paused',row.status);self.assertEqual('owner_not_authorized',row.last_error)

    def test_schedule_edits_status_and_validation_are_versioned(self):
        row=self.schedule();path='/api/projects/p/report-schedules/'+row['id']
        self.assertEqual(200,self.client.put(path+'/status',json={'version':1,'status':'paused'}).status_code)
        self.assertEqual(409,self.client.put(path+'/status',json={'version':1,'status':'active'}).status_code)
        payload={key:row[key] for key in ('title','note','cadence','next_run_at')}
        changed=self.client.put(path,json={**payload,'version':2,'title':'Updated snapshot'})
        self.assertEqual(200,changed.status_code,changed.text)
        self.assertEqual(3,changed.json()['version'])
        for patch_values in ({'title':'   '},{'cadence':'hourly'},{'next_run_at':'2026-01-01T00:00:00'},
                             {'next_run_at':'2020-01-01T00:00:00Z'},{'unknown':'bad'}):
            invalid=self.client.post('/api/projects/p/report-schedules',json=self.payload(cadence='daily',
                next_run_at=(datetime.now(timezone.utc)+timedelta(minutes=2)).isoformat())|patch_values)
            self.assertEqual(422,invalid.status_code,invalid.text)

    def test_resume_rechecks_original_owner_even_after_error_is_cleared(self):
        row=self.schedule()
        schedule=self.db.get(EvidenceReportSchedule,row['id'])
        schedule.created_by=None; schedule.status='paused'; schedule.last_error=None
        self.db.commit()
        response=self.client.put('/api/projects/p/report-schedules/'+row['id']+'/status',json={'version':1,'status':'active'})
        self.assertEqual(409,response.status_code,response.text)
        self.assertEqual('paused',schedule.status)
