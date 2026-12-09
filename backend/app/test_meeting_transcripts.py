"""Real persistence, scoped API and deterministic provider-boundary tests; no outbound calls."""
import json
import unittest
from datetime import timedelta
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.auth import current_principal
from app.schemas import Principal
from app.meeting_api import router
from app.meeting_transcripts import clean_signals, clean_transcript, extract_transcript, expire_attempt
from app.models import User, Workspace, WorkspaceMembership, Project, Requirement, MeetingTranscript, MeetingSignalLink, AgentTaskRun, AuditEvent, now_utc
from app.provider import ProviderError, ProviderUsage

ROUTE = ({"ready": True, "host": "model.invalid", "model": "test-model", "fingerprint": "a"*64}, ("https://model.invalid", "test-model"))
TEXT = 'Alex: The service must retain an audit entry for every failed import.\nSam: Review this proposal next sprint.'


class MeetingTranscriptTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        with self.factory() as db:
            db.add_all([User(id='u', subject='dev:meeting', display_name='Fixture', role='Admin'), Workspace(id='w', name='Meeting', slug='meeting'), Workspace(id='x', name='Other', slug='other')]); db.flush()
            db.add_all([Project(id='p', workspace_id='w', name='Project', slug='project'), Project(id='p2', workspace_id='w', name='Project 2', slug='project2'), Project(id='hidden', workspace_id='x', name='Hidden', slug='hidden'), WorkspaceMembership(workspace_id='w', user_id='u', role='Developer')]); db.flush()
            db.add_all([Requirement(id='r', workspace_id='w', project_id='p', created_by='u', title='Saved requirement', description='Original source'), Requirement(id='r2', workspace_id='w', project_id='p2', created_by='u', title='Other requirement', description='Other source')]); db.commit()
        app = FastAPI(); app.include_router(router)
        app.dependency_overrides[current_principal] = lambda: Principal(subject='dev:meeting', display_name='Fixture', role='Admin')
        def dependency():
            with self.factory() as db:
                yield db
        app.dependency_overrides[get_db] = dependency
        self.client = TestClient(app); self.addCleanup(self.client.close)
        self.route = patch('app.meeting_api.model_route', return_value=ROUTE).start()
        self.addCleanup(patch.stopall)
        self.dispatch = patch('app.worker.extract_meeting.apply_async').start()
        self.root = '/api/projects/p/meeting-transcripts'

    def upload(self, root=None):
        response = self.client.post(root or self.root, json={'filename':'fixture.txt', 'content':TEXT})
        self.assertEqual(201, response.status_code, response.text)
        return response.json()['id']

    def queue(self, identifier):
        response = self.client.post(f'{self.root}/{identifier}/process', json={'consent':True, 'route_fingerprint':'a'*64})
        self.assertEqual(202, response.status_code, response.text)
        with self.factory() as db:
            return db.get(MeetingTranscript, identifier).attempt_id

    def extract(self, identifier, attempt, result=None, error=None):
        value = result if result is not None else {'signals':[{'kind':'requirement','summary':'Proposed failed-import audit trail','quote':'The service must retain an audit entry for every failed import.'}]}
        with patch('app.meeting_transcripts.model_route', return_value=ROUTE), patch('app.meeting_transcripts.complete_json_with_usage', side_effect=error, return_value=(value, ProviderUsage(10,10,20,'reported'))) as completion, patch('app.llm_usage.resolve_platform_values', return_value={'model':'test-model'}):
            extract_transcript(identifier, attempt, self.factory)
            return completion.call_count

    def test_upload_is_idempotent_and_never_dispatches_or_returns_transcript(self):
        identifier = self.upload(); self.assertEqual(identifier, self.upload())
        page = self.client.get(self.root).json()
        self.assertEqual(1,len(page['transcripts'])); self.assertEqual('uploaded',page['transcripts'][0]['status'])
        self.assertNotIn(TEXT,json.dumps(page)); self.dispatch.assert_not_called()
        with self.factory() as db:
            self.assertEqual(TEXT, db.get(MeetingTranscript,identifier).transcript)
            self.assertNotIn(TEXT, json.dumps([event.details for event in db.scalars(select(AuditEvent)).all()]))

    def test_validation_rejects_binary_media_short_large_and_extra_fields(self):
        for filename,content in [('audio.wav',TEXT),('t.txt','short'),('t.txt',TEXT+'\x00'),('t.txt',TEXT+'\ud800'),('t.txt','a'*24001)]:
            with self.subTest(filename=filename, size=len(content)):
                self.assertEqual(422,self.client.post(self.root,content=json.dumps({'filename':filename,'content':content}),headers={'Content-Type':'application/json'}).status_code)
        self.assertEqual(422,self.client.post(self.root,json={'filename':'t.txt','content':TEXT,'api_key':'forbidden'}).status_code)
        self.assertEqual('test.txt',clean_transcript('../test.txt','\ufeff'+TEXT)[0])

    def test_project_and_active_membership_guards_precede_writes_and_reads(self):
        identifier = self.upload()
        self.assertEqual(404,self.client.get('/api/projects/hidden/meeting-transcripts').status_code)
        self.assertEqual(404,self.client.get(f'/api/projects/p2/meeting-transcripts/{identifier}').status_code)
        with self.factory() as db:
            db.get(User,'u').is_active=False; db.commit()
        self.assertEqual(403,self.client.get(self.root).status_code)
        self.assertEqual(403,self.client.post(self.root,json={'filename':'t.txt','content':TEXT}).status_code)

    def test_consent_route_missing_configuration_and_duplicate_processing(self):
        identifier = self.upload(); path=f'{self.root}/{identifier}/process'
        for consent,fingerprint in [(False,'a'*64),(True,'b'*64)]:
            self.assertEqual(409,self.client.post(path,json={'consent':consent,'route_fingerprint':fingerprint}).status_code)
        with patch('app.meeting_api.model_route',return_value=({**ROUTE[0],'ready':False},ROUTE[1])):
            self.assertEqual(503,self.client.post(path,json={'consent':True,'route_fingerprint':'a'*64}).status_code)
        self.queue(identifier)
        self.assertEqual(409,self.client.post(path,json={'consent':True,'route_fingerprint':'a'*64}).status_code)
        self.assertEqual(1,self.dispatch.call_count)
        with self.factory() as db:
            self.assertEqual(1,len(db.scalars(select(AgentTaskRun)).all()))

    def test_worker_success_is_source_quoted_and_delivery_is_idempotent(self):
        identifier=self.upload(); attempt=self.queue(identifier)
        self.assertEqual(1,self.extract(identifier,attempt)); self.assertEqual(0,self.extract(identifier,attempt))
        detail=self.client.get(f'{self.root}/{identifier}').json()
        self.assertEqual('completed',detail['status']); self.assertEqual(1,detail['signal_count'])
        signal=detail['signals'][0]
        self.assertEqual(signal['quote'],TEXT[signal['start']:signal['end']]); self.assertEqual('proposed',signal['status'])
        with self.factory() as db:
            self.assertEqual('completed',db.get(AgentTaskRun,attempt).status)
            self.assertEqual('Original source',db.get(Requirement,'r').description)

    def test_ungrounded_output_and_provider_failure_persist_honest_failure(self):
        for output,error in [({'signals':[{'kind':'decision','summary':'Invented','quote':'This does not appear anywhere'}]},None),(None,ProviderError('secret upstream body'))]:
            identifier=self.upload(); attempt=self.queue(identifier)
            self.extract(identifier,attempt,output,error)
            detail=self.client.get(f'{self.root}/{identifier}').json()
            self.assertEqual('failed',detail['status']); self.assertEqual([],detail['signals'])
            self.assertNotIn('secret',json.dumps(detail))

    def test_route_change_or_revoked_membership_prevents_outbound_model_call(self):
        identifier=self.upload(); attempt=self.queue(identifier)
        with patch('app.meeting_transcripts.model_route',return_value=({**ROUTE[0],'fingerprint':'b'*64},ROUTE[1])), patch('app.meeting_transcripts.complete_json_with_usage') as completion:
            extract_transcript(identifier,attempt,self.factory); completion.assert_not_called()
        attempt=self.queue(identifier)
        with self.factory() as db:
            member=db.scalar(select(WorkspaceMembership)); db.delete(member); db.commit()
        self.assertEqual(0,self.extract(identifier,attempt))

    def test_queue_failure_preserves_upload_and_marks_task_failed(self):
        identifier=self.upload(); self.dispatch.side_effect=RuntimeError('broker secret')
        response=self.client.post(f'{self.root}/{identifier}/process',json={'consent':True,'route_fingerprint':'a'*64})
        self.assertEqual(503,response.status_code); self.assertNotIn('broker secret',response.text)
        self.assertEqual('failed',self.client.get(f'{self.root}/{identifier}').json()['status'])

    def test_links_persist_are_idempotent_and_never_cross_projects(self):
        identifier=self.upload(); self.extract(identifier,self.queue(identifier))
        signal=self.client.get(f'{self.root}/{identifier}').json()['signals'][0]['id']
        path=f'{self.root}/{identifier}/signals/{signal}/links'
        self.assertEqual(404,self.client.post(path,json={'requirement_id':'r2'}).status_code)
        for _ in range(2):
            self.assertEqual(201,self.client.post(path,json={'requirement_id':'r'}).status_code)
        links=self.client.get(f'{self.root}/{identifier}').json()['links']; self.assertEqual(1,len(links))
        self.assertEqual(200,self.client.delete(f'{self.root}/{identifier}/links/{links[0]["id"]}').status_code)
        self.assertEqual([],self.client.get(f'{self.root}/{identifier}').json()['links'])

    def test_expired_worker_cannot_overwrite_retry(self):
        identifier=self.upload(); attempt=self.queue(identifier)
        with self.factory() as db:
            row=db.get(MeetingTranscript,identifier); row.updated_at=now_utc()-timedelta(minutes=11); db.commit()
            expire_attempt(db,row); db.commit(); self.assertEqual('failed',row.status)
        retry=self.queue(identifier); self.assertNotEqual(attempt,retry)
        self.assertEqual(0,self.extract(identifier,attempt)); self.assertEqual(1,self.extract(identifier,retry))

    def test_strict_signal_shape_and_empty_success(self):
        for value in [{},{'signals':'bad'},{'signals':[{}]},{'signals':[],'invented':True}]:
            with self.assertRaises(ValueError): clean_signals(value,TEXT)
        identifier=self.upload(); self.extract(identifier,self.queue(identifier),{'signals':[]})
        self.assertEqual('completed',self.client.get(f'{self.root}/{identifier}').json()['status'])

    def test_metadata_keyset_pages_do_not_repeat_rows(self):
        for index in range(23):
            self.client.post(self.root,json={'filename':f'{index}.txt','content':TEXT+str(index)})
        first=self.client.get(self.root).json(); second=self.client.get(self.root,params={'before':first['next_cursor']}).json()
        self.assertEqual('22.txt',first['transcripts'][0]['filename'])
        self.assertEqual(20,len(first['transcripts'])); self.assertEqual(3,len(second['transcripts']))
        self.assertEqual(23,len({row['id'] for row in first['transcripts']+second['transcripts']}))

    def test_card_metrics_show_saved_processing_status_in_exact_project_and_workspace(self):
        from app.project_card_metrics import _metric_value, _workspace_metric_value
        identifier=self.upload(); self.extract(identifier,self.queue(identifier),error=ProviderError('unavailable'))
        with self.factory() as db:
            for title in ['Meeting Intelligence','Team Standup Sync','Design & Dev Sync']:
                project=_metric_value(db,db.get(Project,'p'),title,[],[])
                workspace=_workspace_metric_value(db,db.get(Workspace,'w'),title)
                for card in (project,workspace):
                    self.assertEqual('1',card['metric']['value']); self.assertEqual('uploaded text transcripts',card['metric']['label'])
                    self.assertIn('1 failed',card['status_line'])
                other=_metric_value(db,db.get(Project,'p2'),title,[],[])
                self.assertEqual('N/A',other['metric']['value'])
