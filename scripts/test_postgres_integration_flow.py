"""Migration and threaded row-lock regressions against a guarded, disposable PG stack."""
import json
import os
import subprocess
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.auth import current_principal
from app.database import Base, get_db
from app.integration_api import router
from app import integration_api
from app.integration_connectors import VerifiedAccount, DiscoveredResource
from app.integration_ingestion import IngestedRecord
from app.models import (User, Workspace, WorkspaceMembership, Project, IntegrationConnection,
    IntegrationResource, IntegrationSyncRun, SourceRecord, GitHubAppInstallAttempt, AuditEvent)
from app.schemas import Principal
from app.settings import DATABASE_URL
from app.worker import expire_abandoned_integration_syncs, sync_integration


def guard():
    url = make_url(DATABASE_URL)
    if (os.getenv('ENGOS_POSTGRES_REGRESSION') != '1' or url.host != 'postgres-pr4'
            or url.database != 'engos_pr4_test' or url.username != 'engos_pr4_test'):
        raise RuntimeError('Refusing to run outside the dedicated disposable PostgreSQL fixture.')


class PostgresIntegrationTests(unittest.TestCase):
    def test_ai_recommendation_review_serializes_concurrent_decisions(self):
        from app.ai_recommendation_api import router as recommendation_router
        from app.analysis_provenance import ANALYSIS_INPUT_VERSION, analysis_source_context, analysis_source_fingerprint, recommendation_source_fingerprint
        from app.models import AIRecommendation, AIRecommendationReview, AnalysisRun, Conflict, Requirement, RISession
        self.app.include_router(recommendation_router)
        with self.sessions() as db:
            db.add(Requirement(id='r',workspace_id='w',project_id='p',created_by='u',title='Test requirement',description='Disposable content'));db.flush()
            db.add(RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Test'));db.flush()
            context=analysis_source_context(db,db.get(Project,'p'),db.get(Requirement,'r'));source_hash=analysis_source_fingerprint(context)
            db.add(AnalysisRun(id='run',session_id='s',requirement_id='r',status='completed',result={
                'analysis_input_version':ANALYSIS_INPUT_VERSION,'analysis_input_fingerprint':source_hash,'analysis_related_count':len(context['related'])}));db.flush()
            db.add(Conflict(id='conflict',requirement_id='r',analysis_run_id='run',summary='Test conflict',recommendation='Review the rule'));db.flush()
            db.add(AIRecommendation(id='rec',workspace_id='w',project_id='p',requirement_id='r',analysis_run_id='run',conflict_id='conflict',source_fingerprint=recommendation_source_fingerprint(source_hash,db.get(Conflict,'conflict')),suggestion='Review the rule'));db.commit()
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        def post(decision):
            with TestClient(self.app) as client:return client.post('/api/projects/p/ai-recommendations/rec/reviews',json={
                'request_id':str(uuid.uuid4()),'expected_version':1,'decision':decision,'rationale':'Disposable review'})
        replies=[f.result(15) for f in [self.pool.submit(post,'accepted'),self.pool.submit(post,'rejected')]]
        self.assertEqual([200,409],sorted(row.status_code for row in replies),[row.text for row in replies])
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AIRecommendationReview)))
            self.assertEqual(2,db.get(AIRecommendation,'rec').version)

    def test_ai_analysis_discards_suggestions_when_source_changes_during_model_call(self):
        from app.models import AIRecommendation, AgentTaskRun, AnalysisRun, Conflict, Requirement, RISession
        from app.provider import ProviderUsage
        with self.sessions() as db:
            db.add(Requirement(id='r',workspace_id='w',project_id='p',created_by='u',title='Test requirement',description='Original'));db.flush()
            db.add(RISession(id='s',workspace_id='w',project_id='p',requirement_id='r',created_by='u',title='Test'));db.flush()
            db.add(AnalysisRun(id='run',session_id='s',requirement_id='r',status='queued'))
            db.add(AgentTaskRun(id='task',workspace_id='w',project_id='p',requested_by_user_id='u',task_type='ri_analysis',source_id='run'));db.commit()
        def model(*args,**kwargs):
            with self.sessions() as db:
                db.get(Requirement,'r').description='Changed during analysis';db.commit()
            return ({'acceptance_criteria':[],'test_cases':[],'conflicts':[{'summary':'Old','recommendation':'Old suggestion'}]},ProviderUsage(1,1,2,'reported'))
        with patch('app.worker.SessionLocal',self.sessions),patch('app.worker.complete_json_with_usage',side_effect=model):
            from app.worker import analyze_requirement
            self.assertEqual({'status':'failed'},analyze_requirement('run'))
        with self.sessions() as db:
            self.assertEqual('failed',db.get(AnalysisRun,'run').status)
            self.assertEqual(0,db.scalar(select(func.count()).select_from(Conflict)))
            self.assertEqual(0,db.scalar(select(func.count()).select_from(AIRecommendation)))

    def test_risk_mitigation_outcome_is_single_use_under_concurrency(self):
        from app.risk_reduction_api import router as outcome_router
        from app.models import RiskAssessmentPolicyRecord, RiskAssessmentItem, RiskAssessmentReview, RiskMitigationOutcome
        self.app.include_router(outcome_router)
        now=datetime.now(timezone.utc)
        definition={'impact_labels':['I1','I2','I3','I4','I5'],'likelihood_labels':['L1','L2','L3','L4','L5'],
                    'low_max':4,'high_min':15,'max_review_age_days':30}
        with self.sessions() as db:
            db.add(IntegrationConnection(id='risk-c',workspace_id='w',project_id='p',created_by='u',provider='jira',
                external_account_id='fixture',auth_type='test',credential_ciphertext='',status='connected'));db.flush()
            db.add(IntegrationResource(id='risk-source',connection_id='risk-c',resource_type='project',external_id='TEST',name='Test',selected=True));db.flush()
            db.add(IntegrationSyncRun(id='risk-sync',connection_id='risk-c',status='completed',started_at=now-timedelta(minutes=2),completed_at=now))
            db.add(SourceRecord(id='risk-work',workspace_id='w',project_id='p',connection_id='risk-c',resource_id='risk-source',
                object_type='work_item',external_id='TEST-1',title='Test work item',payload={},source_updated_at=now-timedelta(minutes=5),ingested_at=now))
            db.add(RiskAssessmentPolicyRecord(id='risk-policy',workspace_id='w',project_id='p',version=1,name='Test',rationale='Test',definition=definition,approved_by='u',approved_by_name='Test',created_at=now-timedelta(minutes=6)));db.flush()
            db.add(RiskAssessmentItem(id='risk-item',workspace_id='w',project_id='p',request_id=str(uuid.uuid4()),request_fingerprint='x'*64,
                title='Risk',description='Test',owner_id='u',source_record_id='risk-work',created_by='u',status='open',version=3,created_at=now-timedelta(minutes=5),updated_at=now));db.flush()
            for name,version,level,created in [('before',2,4,now-timedelta(minutes=4)),('after',3,2,now-timedelta(minutes=1))]:
                db.add(RiskAssessmentReview(id=name,workspace_id='w',project_id='p',risk_id='risk-item',policy_id='risk-policy',request_id=str(uuid.uuid4()),request_fingerprint='x'*64,
                    version=version,owner_id='u',owner_name='PG fixture',source_record_id='risk-work',source_was_linked=True,reviewed_by='u',reviewed_by_name='PG fixture',
                    impact=level,likelihood=level,score=level*level,band='high' if level==4 else 'low',rationale='Test',mitigation_plan='Test',created_at=created,due_at=now+timedelta(days=1)))
            db.commit()
        payload={'request_id':str(uuid.uuid4()),'risk_id':'risk-item','before_review_id':'before','after_review_id':'after',
            'action':'Disposable test mitigation','action_completed_at':(now-timedelta(minutes=3)).isoformat(),
            'outcome':'Disposable observed result','outcome_observed_at':(now-timedelta(minutes=2)).isoformat()}
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        def post(value):
            with TestClient(self.app) as client:return client.post('/api/projects/p/risk-reduction',json=value)
        replies=[f.result(15) for f in [self.pool.submit(post,payload),self.pool.submit(post,{**payload,'request_id':str(uuid.uuid4())})]]
        self.assertEqual([200,409],sorted(row.status_code for row in replies),[row.text for row in replies])
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(RiskMitigationOutcome)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='risk.mitigation_outcome_recorded')))

    def test_quality_policy_race_and_idempotent_evaluation(self):
        from app import quality_score_api
        from app.models import QualityScorePolicyRecord, QualityScoreEvaluation
        self.app.include_router(quality_score_api.router)
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        base='/api/projects/p/quality-score'
        policy={'expected_version':0,'name':'PG quality policy','rationale':'Explicit disposable CI evidence rubric',
            'definition':{'inputs':[{'source':'quality_trend','weight':50,'baseline':0,'target':100,'max_age_hours':24},
                {'source':'test_coverage','weight':50,'baseline':0,'target':100,'max_age_hours':24}], 'low_max':40,'high_min':80}}
        def post(path,payload):
            with TestClient(self.app) as client:return client.post(path,json=payload)
        def concurrent(path,payload):
            return [future.result(15) for future in [self.pool.submit(post,path,payload),self.pool.submit(post,path,payload)]]
        replies=concurrent(base+'/policies',policy)
        self.assertEqual([200,409],sorted(row.status_code for row in replies),[row.text for row in replies])
        barrier=threading.Barrier(2);now=datetime.now(timezone.utc)
        evidence={key:{'value':value,'complete':True,'observed_at':now} for key,value in [('quality_trend',90),('test_coverage',80)]}
        payload={'request_id':str(uuid.uuid4()),'policy_version':1,'source_fingerprint':'a'*64}
        with patch.object(quality_score_api,'quality_score_evidence',return_value=(evidence,'a'*64,None)):
            replies=concurrent(base+'/evaluations',payload)
        self.assertEqual([200,200],sorted(row.status_code for row in replies),[row.text for row in replies])
        self.assertEqual(replies[0].json()['evaluation']['id'],replies[1].json()['evaluation']['id'])
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(QualityScorePolicyRecord)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(QualityScoreEvaluation)))

    def test_risk_policy_race_and_idempotent_risk_and_review(self):
        from app.risk_assessment_api import router as risk_router
        from app.models import RiskAssessmentPolicyRecord, RiskAssessmentItem, RiskAssessmentReview
        self.app.include_router(risk_router)
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        base='/api/projects/p/risk-assessments'
        policy={'expected_version':0,'name':'PG policy','rationale':'Explicit test ranking',
                'definition':{'impact_labels':['I1','I2','I3','I4','I5'],'likelihood_labels':['L1','L2','L3','L4','L5'],
                              'low_max':4,'high_min':15,'max_review_age_days':30}}
        def post(path,payload):
            with TestClient(self.app) as client:return client.post(path,json=payload)
        def concurrent(path,payload):
            return [future.result(15) for future in [self.pool.submit(post,path,payload),self.pool.submit(post,path,payload)]]
        replies=concurrent(base+'/policies',policy)
        self.assertEqual([200,409],sorted(row.status_code for row in replies),[row.text for row in replies])
        barrier=threading.Barrier(2)
        risk={'request_id':str(uuid.uuid4()),'title':'Disposable PG risk','description':'Test review','owner_id':'u','source_record_id':None}
        replies=concurrent(base,risk)
        self.assertEqual([200,200],sorted(row.status_code for row in replies),[row.text for row in replies])
        self.assertEqual(replies[0].json()['risk_id'],replies[1].json()['risk_id'])
        risk_id=replies[0].json()['risk_id']
        barrier=threading.Barrier(2)
        review={'request_id':str(uuid.uuid4()),'expected_version':1,'policy_version':1,'impact':3,'likelihood':5,
                'rationale':'Observed test evidence','mitigation_plan':'Monitor test risk',
                'due_at':(datetime.now(timezone.utc)+timedelta(days=7)).isoformat()}
        replies=concurrent(base+'/'+risk_id+'/reviews',review)
        self.assertEqual([200,200],sorted(row.status_code for row in replies),[row.text for row in replies])
        self.assertEqual(replies[0].json()['review']['id'],replies[1].json()['review']['id'])
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(RiskAssessmentPolicyRecord)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(RiskAssessmentItem)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(RiskAssessmentReview)))
            self.assertEqual(2,db.get(RiskAssessmentItem,risk_id).version)

    def test_gate_waiver_policy_request_and_independent_decision_races(self):
        from app.gate_override_api import router as override_router
        from app.models import GateOverridePolicy,GateOverride,GateOverrideEvent
        from app.gate_overrides import gate_fingerprint
        from app.release_gate_evaluation import release_gate_policy_fingerprint,normalize_release_gate_policies
        self.app.include_router(override_router)
        gate=normalize_release_gate_policies([dict(name='PG missing-data gate',family='quality',source='quality_trend',operator='at_least',threshold=100)])[0]
        with self.sessions() as db:
            db.get(Project,'p').configuration={'release_gate_policies':[gate]}
            db.add(User(id='reviewer',subject='waiver-reviewer',display_name='Independent PG reviewer',role='Release Manager'));db.flush()
            db.add(WorkspaceMembership(workspace_id='w',user_id='reviewer',role='Release Manager'));db.commit()
        rule=dict(gate_fingerprint=gate_fingerprint(gate),max_hours=1,statuses=['needs_data'],reviewer_roles=['release manager'])
        policy=dict(expected_version=0,gate_policy_fingerprint=release_gate_policy_fingerprint([gate]),name='Explicit PG waiver policy',rationale='Disposable current missing evidence test only',rules=[rule])
        barrier=threading.Barrier(2)
        def requester():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=requester
        def post(path,payload):
            with TestClient(self.app) as client:return client.post('/api/projects/p/'+path,json=payload)
        replies=[f.result(15) for f in [self.pool.submit(post,'gate-override-policies',policy),self.pool.submit(post,'gate-override-policies',policy)]]
        self.assertEqual([201,409],sorted(r.status_code for r in replies),[r.text for r in replies])
        self.app.dependency_overrides[current_principal]=lambda:Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        inventory=self.client.get('/api/projects/p/gate-overrides').json();candidate=inventory['candidates'][0]
        payload=dict(request_id=str(uuid.uuid4()),policy_version=1,gate_fingerprint=candidate['gate_fingerprint'],source_fingerprint=candidate['snapshot']['source_fingerprint'],
            reviewer_id='reviewer',release_reference='pg-release',target_environment='Dev',expires_at=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat(),
            rationale='Disposable reviewed missing-data waiver',compensating_controls='No release execution; retained independent review')
        self.app.dependency_overrides[current_principal]=requester
        replies=[f.result(15) for f in [self.pool.submit(post,'gate-overrides',payload),self.pool.submit(post,'gate-overrides',payload)]]
        self.assertEqual([201,409],sorted(r.status_code for r in replies),[r.text for r in replies])
        row=next(r.json() for r in replies if r.status_code==201)
        def reviewer():
            barrier.wait(5);return Principal(subject='waiver-reviewer',display_name='Independent PG reviewer',role='Release Manager')
        self.app.dependency_overrides[current_principal]=reviewer
        path='gate-overrides/'+row['id']+'/transitions'
        replies=[f.result(15) for f in [self.pool.submit(post,path,dict(version=1,action=action,note='Concurrent independent test decision')) for action in ['approve','reject']]]
        self.assertEqual([200,409],sorted(r.status_code for r in replies),[r.text for r in replies])
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(GateOverridePolicy)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(GateOverride)))
            self.assertEqual(2,db.get(GateOverride,row['id']).version)
            self.assertEqual(2,db.scalar(select(func.count()).select_from(GateOverrideEvent)))
            self.assertEqual(3,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action.like('gate_override.%'))))
    def test_confidence_rubric_version_race_and_evaluation_replay(self):
        from app.confidence_api import router as confidence_router
        from app.models import ConfidenceRubric,ConfidenceEvaluation,Requirement,AcceptanceCriterion
        self.app.include_router(confidence_router)
        with self.sessions() as db:
            db.add(Requirement(id='confidence-r',workspace_id='w',project_id='p',created_by='u',title='Disposable PG evidence',description='Saved narrative'));db.flush()
            db.add(AcceptanceCriterion(id='confidence-c',requirement_id='confidence-r',text='Saved real criterion'));db.commit()
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        payload=dict(expected_version=0,name='PG rubric',rationale='Explicit disposable test coverage policy',weights=dict(traceability=0,criteria=100,bdd=0,security=0,compliance=0))
        def approve():
            with TestClient(self.app) as client:return client.post('/api/projects/p/confidence/rubrics',json=payload)
        responses=[future.result(15) for future in [self.pool.submit(approve),self.pool.submit(approve)]]
        self.assertEqual([200,409],sorted(row.status_code for row in responses))
        self.app.dependency_overrides[current_principal]=lambda:Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        current=self.client.get('/api/projects/p/confidence').json()
        evaluation=dict(request_id=str(uuid.uuid4()),rubric_version=1,source_fingerprint=current['source_fingerprint'])
        self.app.dependency_overrides[current_principal]=actor
        def capture():
            with TestClient(self.app) as client:return client.post('/api/projects/p/confidence/evaluations',json=evaluation)
        responses=[future.result(15) for future in [self.pool.submit(capture),self.pool.submit(capture)]]
        self.assertEqual([200,200],sorted(row.status_code for row in responses));self.assertEqual(responses[0].json()['evaluation']['id'],responses[1].json()['evaluation']['id'])
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(ConfidenceRubric)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(ConfidenceEvaluation)))
            self.assertEqual(2,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action.like('confidence.%'))))

    def seed_handoff_review(self):
        from app.handoff_api import router as handoff_router
        from app.test_handoff_reviews import seed_inventory
        self.app.include_router(handoff_router)
        with self.sessions() as db:seed_inventory(db)
        response=self.client.get('/api/projects/p/handoff-candidates');self.assertEqual(200,response.status_code,response.text)
        source=response.json()['candidates'][0]
        return dict(request_id=str(uuid.uuid4()),source_record_id=source['source_record_id'],source_fingerprint=source['fingerprint'],reviewer_id='qa',note='Disposable PG review request')

    def test_handoff_creation_and_mutations_have_one_winner_and_one_event_per_version(self):
        from app.models import HandoffReview,HandoffReviewEvent
        payload=self.seed_handoff_review();barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        def create():
            with TestClient(self.app) as client:return client.post('/api/projects/p/handoff-reviews',json=payload)
        responses=[future.result(15) for future in [self.pool.submit(create),self.pool.submit(create)]]
        self.assertEqual([201,409],sorted(response.status_code for response in responses))
        row=next(response.json() for response in responses if response.status_code==201)
        barrier=threading.Barrier(2)
        def change(action):
            with TestClient(self.app) as client:return client.post('/api/projects/p/handoff-reviews/'+row['id']+'/transitions',json={'version':1,'action':action,'note':'Concurrent fixture transition'})
        responses=[future.result(15) for future in [self.pool.submit(change,'pause'),self.pool.submit(change,'cancel')]]
        self.assertEqual([200,409],sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertEqual(2,db.get(HandoffReview,row['id']).version)
            self.assertEqual(2,db.scalar(select(func.count()).select_from(HandoffReviewEvent)))
            self.assertEqual(2,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action.like('handoff_review.%'))))

    def test_handoff_independent_receipt_and_return_race_is_atomic(self):
        from app.models import HandoffReview,HandoffReviewEvent
        payload=self.seed_handoff_review();row=self.client.post('/api/projects/p/handoff-reviews',json=payload).json()
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='review-qa',display_name='Independent QA',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        def decide(action):
            with TestClient(self.app) as client:return client.post('/api/projects/p/handoff-reviews/'+row['id']+'/transitions',json={'version':1,'action':action,'note':'Independent receipt observation'})
        responses=[future.result(15) for future in [self.pool.submit(decide,'accept'),self.pool.submit(decide,'return')]]
        self.assertEqual([200,409],sorted(response.status_code for response in responses))
        with self.sessions() as db:
            saved=db.get(HandoffReview,row['id']);self.assertEqual(2,saved.version);self.assertIsNone(saved.open_key)
            self.assertIn(saved.status,{'accepted','returned'});self.assertEqual(2,db.scalar(select(func.count()).select_from(HandoffReviewEvent)))

    def test_handoff_source_deletion_preserves_review_and_journal_but_disables_receipt(self):
        from app.models import HandoffReview,HandoffReviewEvent
        payload=self.seed_handoff_review();row=self.client.post('/api/projects/p/handoff-reviews',json=payload).json()
        with self.sessions() as db:db.delete(db.get(SourceRecord,'source-work'));db.commit()
        with self.sessions() as db:
            self.assertIsNone(db.get(HandoffReview,row['id']).source_record_id)
            self.assertEqual('EGVT-1',db.get(HandoffReview,row['id']).snapshot['external_id'])
            self.assertEqual(1,db.scalar(select(func.count()).select_from(HandoffReviewEvent)))
        data=self.client.get('/api/projects/p/handoff-reviews').json();self.assertFalse(data['requests'][0]['source_current'])

    @staticmethod
    def report_observations(db,project,titles,**kwargs):
        return [{'id':'observed','title':title,'metric':{'value':'0','label':'records'},'description':'Fixture observations',
                 'details':[],'provenance':{'project_id':'p','workspace_id':'w','source':'pg_fixture','formula':'observed count'}} for title in titles]

    def test_evidence_report_request_has_one_winner_and_one_audit(self):
        from app.evidence_report_api import router as report_router
        from app.models import EvidenceReport
        self.app.include_router(report_router)
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        payload={'request_id':str(uuid.uuid4()),'title':'PG evidence summary','note':''}
        def create():
            with TestClient(self.app) as client:return client.post('/api/projects/p/executive-reports',json=payload)
        with patch('app.evidence_reports.live_card_metrics',side_effect=self.report_observations):
            responses=[future.result(15) for future in [self.pool.submit(create),self.pool.submit(create)]]
        self.assertEqual([201,409],sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(EvidenceReport)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='evidence_report.created')))

    def test_evidence_report_scheduler_skips_locked_slot_and_generates_once(self):
        from app.models import EvidenceReport,EvidenceReportSchedule
        from app.evidence_reports import capture_report,process_due_reports
        now=datetime.now(timezone.utc)
        with self.sessions() as db:
            db.add(EvidenceReportSchedule(id='schedule',workspace_id='w',project_id='p',created_by='u',request_id=str(uuid.uuid4()),
                title='Scheduled PG snapshot',note='',cadence='daily',next_run_at=now-timedelta(minutes=1)))
            db.commit()
        entered,release=threading.Event(),threading.Event()
        def slow(*args,**kwargs):
            entered.set();self.assertTrue(release.wait(8));return capture_report(*args,**kwargs)
        def process():
            with self.sessions() as db:
                result=process_due_reports(db,now);db.commit();return result
        with patch('app.evidence_reports.capture_report',side_effect=slow),patch('app.evidence_reports.live_card_metrics',side_effect=self.report_observations):
            first=self.pool.submit(process)
            try:
                self.assertTrue(entered.wait(5));second=self.pool.submit(process)
                self.assertEqual(0,second.result(5)['generated'])
            finally:release.set()
            self.assertEqual(1,first.result(10)['generated'])
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(EvidenceReport)))
            self.assertGreater(db.get(EvidenceReportSchedule,'schedule').next_run_at,now)

    def test_report_schedule_status_change_is_single_winner(self):
        from app.evidence_report_api import router as report_router
        from app.models import EvidenceReportSchedule
        self.app.include_router(report_router)
        schedule_id=str(uuid.uuid4())
        with self.sessions() as db:
            db.add(EvidenceReportSchedule(id=schedule_id,workspace_id='w',project_id='p',created_by='u',request_id=str(uuid.uuid4()),
                title='PG schedule',note='',cadence='daily',next_run_at=datetime.now(timezone.utc)+timedelta(hours=1)))
            db.commit()
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5);return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        def pause():
            with TestClient(self.app) as client:return client.put('/api/projects/p/report-schedules/'+schedule_id+'/status',json={'version':1,'status':'paused'})
        responses=[future.result(15) for future in [self.pool.submit(pause),self.pool.submit(pause)]]
        self.assertEqual([200,409],sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertEqual(2,db.get(EvidenceReportSchedule,schedule_id).version)

    def test_roadmap_creation_and_versioned_updates_are_single_winner(self):
        from app.roadmap_api import router as roadmap_router
        from app.models import RoadmapInitiative, RoadmapRevision
        self.app.include_router(roadmap_router)
        payload={'request_id':str(uuid.uuid4()),'title':'Disposable PG initiative','owner_id':'u',
            'strategic_outcome':'Verify planning history','outcome_reference':'https://example.com/test-strategy',
            'priority':'high','position':0,'target_start':'2026-11-01','target_end':'2026-12-01','status':'planned'}
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5)
            return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        def create():
            with TestClient(self.app) as client:return client.post('/api/projects/p/roadmap',json=payload)
        responses=[future.result(15) for future in [self.pool.submit(create),self.pool.submit(create)]]
        self.assertEqual([201,409],sorted(response.status_code for response in responses))
        row=next(response.json() for response in responses if response.status_code==201)
        barrier=threading.Barrier(2)
        def edit(status):
            with TestClient(self.app) as client:return client.put('/api/projects/p/roadmap/'+row['id'],json={
                **{key:value for key,value in payload.items() if key!='request_id'},'version':1,'status':status})
        responses=[future.result(15) for future in [self.pool.submit(edit,'active'),self.pool.submit(edit,'cancelled')]]
        self.assertEqual([200,409],sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertEqual(2,db.get(RoadmapInitiative,row['id']).version)
            self.assertEqual(2,db.scalar(select(func.count()).select_from(RoadmapRevision)))
            self.assertEqual(2,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action.like('roadmap.%'))))

    def test_traceability_review_aggregates_same_parent_links_in_postgres(self):
        from app.traceability_api import router as traceability_router
        from app.models import Requirement, AcceptanceCriterion, TraceabilityLink
        self.app.include_router(traceability_router)
        with self.sessions() as db:
            db.add_all([Requirement(id='trace-r1',workspace_id='w',project_id='p',created_by='u',title='First',description='Fixture'),Requirement(id='trace-r2',workspace_id='w',project_id='p',created_by='u',title='Second',description='Fixture')]);db.flush()
            db.add_all([AcceptanceCriterion(id='trace-c1',requirement_id='trace-r1',text='First criterion'),AcceptanceCriterion(id='trace-c2',requirement_id='trace-r2',text='Second criterion')]);db.flush()
            db.add_all([TraceabilityLink(requirement_id='trace-r1',acceptance_criterion_id='trace-c1'),TraceabilityLink(requirement_id='trace-r1',acceptance_criterion_id='trace-c2')]);db.commit()
        for path in ['/api/projects/p/traceability-review','/api/workspaces/w/traceability-review']:
            result=self.client.get(path);self.assertEqual(200,result.status_code,result.text)
            summary=result.json()['summary'];self.assertEqual(2,summary['requirements']);self.assertEqual(1,summary['valid_links'])
            self.assertEqual(1,summary['invalid_links']);self.assertEqual(1,summary['unlinked_criteria']);self.assertEqual(50,summary['coverage_percent'])

    def test_meeting_upload_and_process_are_single_winner_under_concurrency(self):
        from app.meeting_api import router as meeting_router
        from app.models import MeetingTranscript, AgentTaskRun
        self.app.include_router(meeting_router)
        content='Disposable transcript: Retain an audit entry for every failed import.'
        def upload():
            with TestClient(self.app) as client:
                return client.post('/api/projects/p/meeting-transcripts',json={'filename':'concurrent.txt','content':content})
        uploads=[future.result(10) for future in [self.pool.submit(upload),self.pool.submit(upload)]]
        self.assertEqual([201,201],[response.status_code for response in uploads])
        identifier=uploads[0].json()['id']; self.assertEqual(identifier,uploads[1].json()['id'])
        barrier=threading.Barrier(2)
        route=({'ready':True,'host':'model.invalid','model':'fixture','fingerprint':'a'*64},('https://model.invalid','fixture'))
        def synchronize():
            barrier.wait(5); return route
        def process():
            with TestClient(self.app) as client:
                return client.post(f'/api/projects/p/meeting-transcripts/{identifier}/process',json={'consent':True,'route_fingerprint':'a'*64})
        with patch('app.meeting_api.model_route',side_effect=synchronize),patch('app.worker.extract_meeting.apply_async') as dispatch:
            replies=[future.result(12) for future in [self.pool.submit(process),self.pool.submit(process)]]
            self.assertEqual([202,409],sorted(response.status_code for response in replies))
            self.assertEqual(1,dispatch.call_count)
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(MeetingTranscript)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AgentTaskRun)))

    def test_concurrent_mode_updates_keep_first_commit_and_unrelated_configuration(self):
        with self.sessions() as db:
            db.get(Project,'p').configuration={'stack':['Preserved']}
            db.commit()
        barrier=threading.Barrier(2)
        original=integration_api._project_access
        def stale_reads(*args,**kwargs):
            result=original(*args,**kwargs)
            barrier.wait(5)
            return result
        def change(mode):
            with TestClient(self.app) as client:
                return client.patch('/api/projects/p/ingestion-mode',json={'mode':mode,'expected_mode':None})
        with patch.object(integration_api,'_project_access',side_effect=stale_reads), ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(change,'forge');b=pool.submit(change,'hybrid')
            replies=[a.result(12),b.result(12)]
        self.assertEqual([200,409],sorted(r.status_code for r in replies))
        winner=next(r.json()['mode'] for r in replies if r.status_code==200)
        with self.sessions() as db:
            self.assertEqual({'stack':['Preserved'],'ingestion_mode':winner},db.get(Project,'p').configuration)
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='project.ingestion_mode.updated')))

    def setUp(self):
        guard()
        self.schema = 'engos_pr4_' + uuid.uuid4().hex
        self.admin = create_engine(DATABASE_URL)
        with self.admin.begin() as db:
            db.execute(text(f'CREATE SCHEMA "{self.schema}"'))
        self.engine = create_engine(DATABASE_URL, connect_args={'options':
            f'-csearch_path={self.schema},public -clock_timeout=5000 -cstatement_timeout=15000'}
        ).execution_options(schema_translate_map={None: self.schema})
        self.sessions = sessionmaker(self.engine, expire_on_commit=False, autoflush=False)
        self.addCleanup(self.cleanup_schema)
        Base.metadata.create_all(self.engine)
        with self.sessions() as db:
            db.add_all([User(id='u', subject='pg-fixture', display_name='PG fixture', role='Admin'),
                Workspace(id='w', name='PG fixture', slug='pg-fixture')])
            db.flush()
            db.add_all([Project(id='p', workspace_id='w', name='PG fixture', slug='pg-fixture'),
                WorkspaceMembership(user_id='u', workspace_id='w', role='Admin')])
            db.commit()
        app = FastAPI()
        app.include_router(router)
        self.app = app
        def test_db():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = test_db
        app.dependency_overrides[current_principal] = lambda: Principal(
            subject='pg-fixture', display_name='PG fixture', role='Admin')
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)
        for target, kwargs in (
            ('app.credential_vault.INTEGRATION_ENCRYPTION_KEY', {'new': Fernet.generate_key().decode()}),
            ('app.integration_api.require_github_app_configuration', {'return_value': None}),
            ('app.integration_api.connection_unavailable_reason', {'return_value': None}),
            ('app.integration_catalog.connection_unavailable_reason', {'return_value': None}),
            ('app.github_app.credentials_for_selected_repositories', {'side_effect': lambda credentials, repos, **_: credentials}),
        ):
            item = patch(target, **kwargs)
            item.start()
            self.addCleanup(item.stop)
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(lambda: self.pool.shutdown(wait=True, cancel_futures=True))

    def test_post_release_review_request_is_single_use_under_concurrency(self):
        from types import SimpleNamespace
        from app.release_review_api import router as review_router
        from app.test_release_reviews import ReleaseReviewTests
        from app.models import ReleaseReview, AuditEvent
        self.app.include_router(review_router)
        with self.sessions() as db:
            now=ReleaseReviewTests.fixture(SimpleNamespace(db=db))
        candidate=self.client.get('/api/projects/p/release-reviews').json()['releases'][0]
        payload=dict(source_record_id=candidate['id'],source_fingerprint=candidate['fingerprint'],request_id=str(uuid.uuid4()),
            window_start=(now-timedelta(days=2)).isoformat(),window_end=(now-timedelta(days=1)).isoformat(),outcome='follow_up',
            summary='Disposable concurrent PostgreSQL retrospective.',follow_up='Review the fixture outcome.')
        barrier=threading.Barrier(2)
        def actor():
            barrier.wait(5)
            return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=actor
        def submit():
            with TestClient(self.app) as client:return client.post('/api/projects/p/release-reviews',json=payload)
        futures=[self.pool.submit(submit),self.pool.submit(submit)]
        responses=[future.result(timeout=15) for future in futures]
        self.assertEqual([201,409],sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(ReleaseReview)))
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action=='release.review_recorded')))

    def test_policy_exception_requests_and_independent_decisions_are_atomic(self):
        from types import SimpleNamespace
        from app.policy_exception_api import router as exception_router
        from app.test_policy_exceptions import PolicyExceptionTests
        from app.models import PolicyException, AuditEvent
        self.app.include_router(exception_router)
        with self.sessions() as db:
            PolicyExceptionTests.fixture(SimpleNamespace(db=db))
        path='/api/projects/p/policy-exceptions'
        payload=PolicyExceptionTests.payload(self,path)
        barrier=threading.Barrier(2)
        def requester():
            barrier.wait(5)
            return Principal(subject='pg-fixture',display_name='PG fixture',role='Admin')
        self.app.dependency_overrides[current_principal]=requester
        def submit():
            with TestClient(self.app) as client:return client.post(path,json=payload)
        responses=[future.result(timeout=15) for future in [self.pool.submit(submit),self.pool.submit(submit)]]
        self.assertEqual([201,409],sorted(response.status_code for response in responses))
        exception_id=next(response.json()['id'] for response in responses if response.status_code==201)
        barrier=threading.Barrier(2)
        def reviewer():
            barrier.wait(5)
            return Principal(subject='independent',display_name='Reviewer',role='Admin')
        self.app.dependency_overrides[current_principal]=reviewer
        def decide(decision):
            with TestClient(self.app) as client:return client.post(path+'/'+exception_id+'/decision',json={'decision':decision,'note':'Independent concurrent fixture'})
        responses=[future.result(timeout=15) for future in [self.pool.submit(decide,'approved'),self.pool.submit(decide,'rejected')]]
        self.assertEqual([200,409],sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertEqual(1,db.scalar(select(func.count()).select_from(PolicyException)))
            for action in ['policy_exception.requested','policy_exception.decided']:
                self.assertEqual(1,db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action==action)))

    def test_project_creation_conflicts_do_not_overwrite_or_duplicate_under_concurrency(self):
        from fastapi import Request
        from app.models import AuditEvent
        barrier = threading.Barrier(2)
        def actor(request: Request):
            barrier.wait(timeout=5)
            return Principal(subject='pg-fixture', display_name='PG fixture', role='Admin')
        self.app.dependency_overrides[current_principal] = actor
        payload = {'workspace_id': 'w', 'workspace_name': 'PG fixture', 'project_name': 'Concurrent private project',
            'description': 'First accepted request only', 'configuration': {}}
        futures = [self.pool.submit(self.client.post, '/api/onboarding/project', json=payload) for _ in range(2)]
        responses = [future.result(timeout=15) for future in futures]
        self.assertEqual([200,409], sorted(response.status_code for response in responses))
        with self.sessions() as db:
            projects = list(db.scalars(select(Project).where(Project.workspace_id=='w', Project.slug=='concurrent-private-project')))
            self.assertEqual(1,len(projects))
            self.assertEqual('First accepted request only', projects[0].description)
            self.assertEqual(1,db.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.entity_id==projects[0].id, AuditEvent.action=='project.created')))
            self.assertEqual(0,db.scalar(select(func.count()).select_from(AuditEvent).where(
                AuditEvent.entity_id==projects[0].id, AuditEvent.action=='project.onboarding_updated')))

    def test_invitation_acceptance_is_single_use_under_real_concurrency(self):
        self._race_invitation(revoke=False)

    def test_invitation_acceptance_and_revocation_cannot_both_succeed(self):
        self._race_invitation(revoke=True)

    def _race_invitation(self, *, revoke):
        from fastapi import Request
        from app.workspace_admin_api import router as invitation_router
        from app.models import WorkspaceInvitation, AuditEvent
        self.app.include_router(invitation_router)
        created = self.client.post('/api/workspaces/w/invitations',
            json={'email': 'recipient@example.invalid', 'role': 'Developer'})
        self.assertEqual(201, created.status_code)
        invitation = created.json()
        with self.sessions() as db:
            db.add(User(id='recipient', subject='pg-recipient', display_name='Disposable recipient',
                email='recipient@example.invalid', role='Stakeholder'))
            db.commit()
        barrier = threading.Barrier(2)
        def actor(request: Request):
            barrier.wait(timeout=5)
            if request.headers.get('X-Fixture-Actor') == 'admin':
                return Principal(subject='pg-fixture', display_name='PG fixture', role='Admin')
            return Principal(subject='pg-recipient', display_name='Disposable recipient', role='Stakeholder',
                email='recipient@example.invalid', email_verified=True)
        self.app.dependency_overrides[current_principal] = actor
        first = self.pool.submit(self.client.post, '/api/invitations/accept', json={'token': invitation['token']})
        second = (self.pool.submit(self.client.delete, f"/api/workspaces/w/invitations/{invitation['id']}",
                    headers={'X-Fixture-Actor': 'admin'}) if revoke else
                  self.pool.submit(self.client.post, '/api/invitations/accept', json={'token': invitation['token']}))
        responses = [future.result(timeout=15) for future in (first, second)]
        codes = sorted(response.status_code for response in responses)
        self.assertIn(codes, ([200, 409], [200, 410]) if revoke else ([200, 410],))
        with self.sessions() as db:
            saved = db.get(WorkspaceInvitation, invitation['id'])
            self.assertIn(saved.status, ('accepted', 'revoked') if revoke else ('accepted',))
            members = db.scalar(select(func.count()).select_from(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == 'w', WorkspaceMembership.user_id == 'recipient'))
            self.assertEqual(int(saved.status == 'accepted'), members)
            events = list(db.scalars(select(AuditEvent).where(AuditEvent.entity_id == invitation['id'])))
            self.assertEqual(2, len(events))
            self.assertEqual(1, sum(event.action == 'workspace.invitation_created' for event in events))
            self.assertEqual(1, sum(event.action in ('workspace.invitation_accepted', 'workspace.invitation_revoked') for event in events))
            self.assertNotIn(invitation['token'], repr([event.__dict__ for event in events]))

    def test_release_approval_decisions_are_atomic_under_real_concurrency(self):
        from sqlalchemy.orm import Session
        from app.models import ReleaseApproval, AuditEvent
        from app.release_governance_api import router as release_router
        self.app.include_router(release_router)
        with self.sessions() as db:
            db.add(User(id='requester', subject='requester', display_name='Test requester', role='Admin'))
            db.flush()
            db.add(ReleaseApproval(id='race-approval', workspace_id='w', project_id='p',
                release_reference='disposable-race', gate_name='Test gate', requested_by_user_id='requester',
                approver_user_id='u', status='pending', due_at=datetime.now(timezone.utc) + timedelta(days=1)))
            db.commit()
        barrier = threading.Barrier(2)
        original = Session.get
        def synchronized_get(session, entity, identity, *args, **kwargs):
            result = original(session, entity, identity, *args, **kwargs)
            if entity is ReleaseApproval and identity == 'race-approval' and result.status == 'pending':
                barrier.wait(timeout=5)
            return result
        with patch.object(Session, 'get', synchronized_get):
            futures = [self.pool.submit(self.client.post, '/api/release-approvals/race-approval/decision',
                json={'decision': decision, 'comment': 'Disposable concurrent test'}) for decision in ('approved', 'rejected')]
            responses = [future.result(timeout=15) for future in futures]
        self.assertEqual([200, 409], sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertIn(db.get(ReleaseApproval, 'race-approval').status, ('approved', 'rejected'))
            self.assertEqual(1, db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == 'release.approval.decided')))

    def test_rollback_verification_is_atomic_under_real_concurrency(self):
        from sqlalchemy.orm import Session
        from app.models import ReleaseRollbackExercise, AuditEvent
        from app.release_governance_api import router as release_router
        self.app.include_router(release_router)
        plan = self.client.post('/api/projects/p/rollback-plans', json={'release_reference': 'disposable-race',
            'target_environment': 'test-only', 'trigger_criteria': 'Simulated failure', 'procedure_steps': ['Simulate only'],
            'success_criteria': 'Record test-only observation', 'status': 'active'})
        self.assertEqual(201, plan.status_code, plan.text)
        exercise = self.client.post(f'/api/projects/p/rollback-plans/{plan.json()["id"]}/exercises',
            json={'outcome': 'passed', 'summary': 'Disposable fixture observation'})
        self.assertEqual(201, exercise.status_code, exercise.text)
        with self.sessions() as db:
            db.add(User(id='tester', subject='tester', display_name='Independent test actor', role='Developer'))
            db.flush()
            db.add(WorkspaceMembership(user_id='tester', workspace_id='w', role='Developer'))
            row = db.get(ReleaseRollbackExercise, exercise.json()['id'])
            row.tested_by_user_id = 'tester'
            db.commit()
        barrier = threading.Barrier(2)
        original = Session.scalar
        def synchronized_scalar(session, *args, **kwargs):
            result = original(session, *args, **kwargs)
            if isinstance(result, ReleaseRollbackExercise) and result.verification_status == 'pending':
                barrier.wait(timeout=5)
            return result
        with patch.object(Session, 'scalar', synchronized_scalar):
            futures = [self.pool.submit(self.client.post,
                f'/api/projects/p/rollback-plans/{plan.json()["id"]}/exercises/{exercise.json()["id"]}/verification',
                json={'decision': decision, 'note': 'Disposable concurrent test'}) for decision in ('verified', 'rejected')]
            responses = [future.result(timeout=15) for future in futures]
        self.assertEqual([200, 409], sorted(response.status_code for response in responses))
        with self.sessions() as db:
            self.assertEqual(1, db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.action == 'release.rollback_exercise.verified')))

    def cleanup_schema(self):
        self.engine.dispose()
        # Only this generated schema in the guarded, memory-backed test database is dropped.
        with self.admin.begin() as db:
            db.execute(text(f'DROP SCHEMA "{self.schema}" CASCADE'))
        self.admin.dispose()

    def seed_connection(self):
        from app.credential_vault import encrypt_credentials
        with self.sessions() as db:
            connection = IntegrationConnection(id='c', workspace_id='w', project_id='p', created_by='u',
                provider='github', external_account_id='81', external_account_name='Old account',
                auth_type='github_app', credential_ciphertext=encrypt_credentials(json.dumps({'installation_id': '81'})),
                status='connected', settings={'old_mapping': 'fixture'})
            db.add(connection)
            db.flush()
            db.add(IntegrationResource(id='r', connection_id='c', resource_type='repository',
                external_id='fixture/repo', name='repo', selected=True))
            db.add(IntegrationSyncRun(id='run', connection_id='c', status='queued'))
            db.commit()

    def assert_cleared(self):
        with self.sessions() as db:
            connection = db.get(IntegrationConnection, 'c')
            self.assertEqual(('disconnected', '', {}), (connection.status, connection.credential_ciphertext, connection.settings))
            for model in (SourceRecord, IntegrationResource, IntegrationSyncRun):
                self.assertEqual(0, db.scalar(select(func.count()).select_from(model).where(model.connection_id == 'c')))

    def record(self):
        return IngestedRecord('fixture', 'late', 'Late provider record', None, {'account': 'old'})

    def test_disconnect_while_provider_fetches_does_not_restore_records(self):
        self.seed_connection()
        entered, release = threading.Event(), threading.Event()
        def fetch(*args, **kwargs):
            entered.set()
            if not release.wait(8):
                raise RuntimeError('fixture release timeout')
            return {'r': [self.record()]}
        with patch('app.worker.SessionLocal', self.sessions), patch('app.integration_ingestion.fetch_selected_records', side_effect=fetch):
            worker = self.pool.submit(sync_integration.run, 'run')
            try:
                self.assertTrue(entered.wait(5))
                response = self.client.delete('/api/integrations/c')
                self.assertEqual(200, response.status_code, response.text)
            finally:
                release.set()
            self.assertEqual('cancelled', worker.result(timeout=8)['status'])
        self.assert_cleared()

    def test_recovery_fences_old_snapshot_after_newer_import_completes(self):
        self.seed_connection()
        entered, release = threading.Event(), threading.Event()
        calls = 0
        def fetch(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                entered.set()
                if not release.wait(8):
                    raise RuntimeError('fixture release timeout')
                return {'r': [IngestedRecord('fixture', 'same', 'Old snapshot', None, {})]}
            return {'r': [IngestedRecord('fixture', 'same', 'New snapshot', None, {})]}
        with patch('app.worker.SessionLocal', self.sessions), patch('app.integration_ingestion.fetch_selected_records', side_effect=fetch):
            old = self.pool.submit(sync_integration.run, 'run')
            try:
                self.assertTrue(entered.wait(5))
                with self.sessions() as db:
                    db.get(IntegrationSyncRun, 'run').started_at = datetime.now(timezone.utc) - timedelta(hours=2)
                    db.commit()
                self.assertEqual({'expired': 1}, expire_abandoned_integration_syncs.run())
                with self.sessions() as db:
                    db.add(IntegrationSyncRun(id='new-run', connection_id='c', status='queued'))
                    db.commit()
                self.assertEqual('completed', sync_integration.run('new-run')['status'])
            finally:
                release.set()
            self.assertEqual('cancelled', old.result(timeout=8)['status'])
        with self.sessions() as db:
            self.assertEqual('New snapshot', db.scalar(select(SourceRecord)).title)
            self.assertEqual('sync_abandoned', db.get(IntegrationSyncRun, 'run').error_code)
            self.assertIsNone(db.get(IntegrationConnection, 'c').last_error_code)

    def test_disconnect_waits_for_final_worker_transaction_then_clears_its_rows(self):
        self.seed_connection()
        entered, release = threading.Event(), threading.Event()
        def worker_session():
            db = self.sessions()
            commit = db.commit
            def gated_commit():
                if any(isinstance(row, SourceRecord) for row in db.new):
                    entered.set()
                    if not release.wait(8):
                        raise RuntimeError('fixture release timeout')
                return commit()
            db.commit = gated_commit
            return db
        with patch('app.worker.SessionLocal', side_effect=worker_session), \
                patch('app.integration_ingestion.fetch_selected_records', return_value={'r': [self.record()]}):
            worker = self.pool.submit(sync_integration.run, 'run')
            try:
                self.assertTrue(entered.wait(5))
                reset = self.pool.submit(self.client.delete, '/api/integrations/c')
                with self.assertRaises(TimeoutError):
                    reset.result(timeout=0.2)
            finally:
                release.set()
            self.assertEqual('completed', worker.result(timeout=8)['status'])
            response = reset.result(timeout=8)
            self.assertEqual(200, response.status_code, response.text)
        self.assert_cleared()

    def test_cancel_during_callback_discovery_and_fresh_reconnect(self):
        self.seed_connection()
        import hashlib
        state = 'postgres-state-only-fixture-12345'
        with self.sessions() as db:
            db.add(GitHubAppInstallAttempt(id='attempt', workspace_id='w', project_id='p', user_id='u',
                state_hash=hashlib.sha256(state.encode()).hexdigest(), return_hash='#/quality/fixture',
                status='pending', expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)))
            db.commit()
        entered, release = threading.Event(), threading.Event()
        verified = VerifiedAccount('81', 'New account', (DiscoveredResource('repository', 'fixture/new', 'new'),), {})
        def discover(*args):
            entered.set()
            if not release.wait(8):
                raise RuntimeError('fixture release timeout')
            return verified
        def callback():
            return self.client.get('/api/integrations/github-app/setup', params={
                'state': state, 'installation_id': '81', 'setup_action': 'install'})
        with patch('app.integration_api.discover_installation', side_effect=discover):
            pending = self.pool.submit(callback)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(200, self.client.delete('/api/integrations/c').status_code)
            finally:
                release.set()
            self.assertIn('github_app_status=cancelled', pending.result(timeout=8).headers['location'])
        self.assert_cleared()
        with self.sessions() as db:
            db.add(GitHubAppInstallAttempt(id='fresh', workspace_id='w', project_id='p', user_id='u',
                state_hash=hashlib.sha256((state + '-fresh').encode()).hexdigest(), return_hash='#/quality/fixture',
                status='pending', expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)))
            db.commit()
        with patch('app.integration_api.discover_installation', return_value=verified):
            response = self.client.get('/api/integrations/github-app/setup', params={
                'state': state + '-fresh', 'installation_id': '81', 'setup_action': 'install'})
        self.assertIn('github_app_status=connected', response.headers['location'])
        with self.sessions() as db:
            new = db.scalar(select(IntegrationConnection).where(IntegrationConnection.status == 'connected'))
            self.assertNotEqual('c', new.id)
            self.assertEqual({}, new.settings)
            resource = db.scalar(select(IntegrationResource).where(IntegrationResource.connection_id == new.id))
            self.assertEqual('fixture/new', resource.external_id)
            self.assertFalse(resource.selected)

    def test_disconnect_waits_for_callback_finalization_without_deadlock(self):
        self.seed_connection()
        import hashlib
        state = 'postgres-finalize-only-fixture-12345'
        with self.sessions() as db:
            db.add(GitHubAppInstallAttempt(id='finalize', workspace_id='w', project_id='p', user_id='u',
                state_hash=hashlib.sha256(state.encode()).hexdigest(), return_hash='#/quality/fixture',
                status='pending', expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)))
            db.commit()
        entered, release = threading.Event(), threading.Event()
        def gated_db():
            with self.sessions() as db:
                commit = db.commit
                def gated_commit():
                    if any(isinstance(row, GitHubAppInstallAttempt) and row.status == 'connected' for row in db.dirty):
                        entered.set()
                        if not release.wait(8):
                            raise RuntimeError('fixture release timeout')
                    return commit()
                db.commit = gated_commit
                yield db
        self.app.dependency_overrides[get_db] = gated_db
        verified = VerifiedAccount('81', 'New account', (DiscoveredResource('repository', 'fixture/new', 'new'),), {})
        with patch('app.integration_api.discover_installation', return_value=verified):
            callback = self.pool.submit(self.client.get, '/api/integrations/github-app/setup', params={
                'state': state, 'installation_id': '81', 'setup_action': 'install'})
            try:
                self.assertTrue(entered.wait(5))
                reset = self.pool.submit(self.client.delete, '/api/integrations/c')
                with self.assertRaises(TimeoutError):
                    reset.result(timeout=0.2)
            finally:
                release.set()
            self.assertIn('github_app_status=connected', callback.result(timeout=8).headers['location'])
            response = reset.result(timeout=8)
            self.assertEqual(200, response.status_code, response.text)
        self.assert_cleared()


if __name__ == '__main__':
    guard()
    # Exercise every migration on a genuinely empty database; a second upgrade must be a no-op.
    check = create_engine(DATABASE_URL)
    with check.connect() as db:
        if db.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")) != 0:
            raise RuntimeError('Fixture database is not fresh; recreate only the disposable test stack.')
    subprocess.run(['alembic', 'upgrade', '0040_risk_mitigation_outcomes'], check=True)
    # Preserve a pre-upgrade policy, risk and review through the domain migration.
    with check.begin() as db:
        db.execute(text("INSERT INTO users (id,subject,display_name,role,is_active,created_at) VALUES ('migration-user','migration-test','Migration test','Admin',true,now())"))
        db.execute(text("INSERT INTO workspaces (id,name,slug,created_at) VALUES ('migration-workspace','Migration workspace','migration-workspace',now())"))
        db.execute(text("INSERT INTO projects (id,workspace_id,name,slug,configuration,created_at) VALUES ('migration-project','migration-workspace','Migration project','migration-project','{}',now())"))
        db.execute(text("INSERT INTO risk_assessment_policies (id,workspace_id,project_id,version,name,definition,rationale,approved_by,approved_by_name,created_at) VALUES ('migration-policy','migration-workspace','migration-project',1,'Existing policy','{}','Existing rationale','migration-user','Migration test',now())"))
        db.execute(text("INSERT INTO risk_assessment_items (id,workspace_id,project_id,request_id,request_fingerprint,title,description,owner_id,created_by,status,version,created_at,updated_at) VALUES ('migration-risk','migration-workspace','migration-project','old-request','hash','Existing risk','Existing description','migration-user','migration-user','open',2,now(),now())"))
        db.execute(text("INSERT INTO risk_assessment_reviews (id,workspace_id,project_id,risk_id,policy_id,request_id,request_fingerprint,version,owner_id,owner_name,source_was_linked,reviewed_by,reviewed_by_name,impact,likelihood,score,band,rationale,mitigation_plan,due_at,created_at) VALUES ('migration-review','migration-workspace','migration-project','migration-risk','migration-policy','old-review','hash',2,'migration-user','Migration test',false,'migration-user','Migration test',2,2,4,'low','Existing review','Existing mitigation',now()+interval '1 day',now())"))
    subprocess.run(['alembic', 'upgrade', 'head'], check=True)
    with check.begin() as db:
        assert db.execute(text("SELECT domain,name FROM risk_assessment_policies WHERE id='migration-policy'")).one() == ('general','Existing policy')
        assert db.execute(text("SELECT domain,title FROM risk_assessment_items WHERE id='migration-risk'")).one() == ('general','Existing risk')
        assert db.scalar(text("SELECT rationale FROM risk_assessment_reviews WHERE id='migration-review'")) == 'Existing review'
        db.execute(text("INSERT INTO risk_assessment_policies (id,workspace_id,project_id,domain,version,name,definition,rationale,approved_by_name,created_at) VALUES ('migration-strategic-policy','migration-workspace','migration-project','strategic',1,'Strategic policy','{}','Strategic rationale','Migration test',now())"))
        assert db.scalar(text("SELECT count(*) FROM risk_assessment_policies WHERE project_id='migration-project' AND version=1")) == 2
        db.execute(text("DELETE FROM workspaces WHERE id='migration-workspace'"))
        db.execute(text("DELETE FROM users WHERE id='migration-user'"))
    subprocess.run(['alembic', 'upgrade', 'head'], check=True)
    subprocess.run(['alembic', 'check'], check=True)
    with check.connect() as db:
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        assert db.scalar(text('SELECT version_num FROM alembic_version')) == ScriptDirectory.from_config(Config('alembic.ini')).get_current_head()
    check.dispose()
    print('Fresh PostgreSQL migrations, repeated upgrade and schema comparison passed.', flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PostgresIntegrationTests))
    raise SystemExit(not result.wasSuccessful())
