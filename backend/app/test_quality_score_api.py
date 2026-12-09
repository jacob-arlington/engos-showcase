"""Quality Score uses authorized policies and current selected CI reports."""
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import current_principal
from app.database import Base, get_db
from app.models import AuditEvent, IntegrationConnection, QualityScoreEvaluation, SourceRecord, User, WorkspaceMembership
from app.project_card_metrics import live_card_metrics
from app.quality_score_api import quality_score_card, router
from app.schemas import Principal
from app.test_quality_score_evidence import QualityScoreEvidenceTests


class QualityScoreApiTests(QualityScoreEvidenceTests):
    def setUp(self):
        super().setUp()
        Base.metadata.create_all(self.engine,tables=[Base.metadata.tables[name] for name in
            ['workspace_memberships','audit_events','evidence_artifacts','quality_score_policies','quality_score_evaluations']])
        self.db.add(User(id='viewer',subject='viewer',display_name='Viewer'))
        self.db.add_all([WorkspaceMembership(workspace_id='w',user_id='u',role='Admin'),
                         WorkspaceMembership(workspace_id='w',user_id='viewer',role='Developer')]);self.db.commit()
        self.subject='u'
        app=FastAPI();app.include_router(router)
        def database():
            with Session(self.engine,expire_on_commit=False) as session:yield session
        app.dependency_overrides[get_db]=database
        app.dependency_overrides[current_principal]=lambda:Principal(subject=self.subject,display_name='Test',role='Admin')
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.path='/api/projects/p/quality-score'

    def definition(self):
        return {'inputs':[{'source':'quality_trend','weight':50,'baseline':0,'target':100,'max_age_hours':24},
                          {'source':'test_coverage','weight':50,'baseline':0,'target':100,'max_age_hours':24}],
                'low_max':40,'high_min':80}

    def policy(self,version=0):
        response=self.client.post(self.path+'/policies',json={'expected_version':version,'name':'Test quality policy',
            'rationale':'Explicit test quality baseline','definition':self.definition()})
        self.assertEqual(200,response.status_code,response.text)
        return response.json()['policy']

    def evaluate(self):
        data=self.client.get(self.path).json()
        payload={'request_id':str(uuid4()),'policy_version':data['policy']['version'],'source_fingerprint':data['source_fingerprint']}
        response=self.client.post(self.path+'/evaluations',json=payload)
        self.assertEqual(200,response.status_code,response.text)
        return response.json(),payload

    def test_live_score_requires_policy_and_recorded_current_evidence(self):
        data=self.client.get(self.path).json();self.assertIsNone(data['policy']);self.assertIsNone(data['preview']['score'])
        self.assertEqual('N/A',quality_score_card(self.db,'Quality Score',project_id='p')['metric']['value'])
        self.policy();data=self.client.get(self.path).json();self.assertEqual(77.5,data['preview']['score'])
        self.assertEqual('N/A',quality_score_card(self.db,'Quality Score',project_id='p')['metric']['value'])
        result,_=self.evaluate();self.assertEqual(77.5,result['evaluation']['snapshot']['score'])
        self.db.expire_all();card=quality_score_card(self.db,'Quality Score',project_id='p')
        self.assertEqual('77.5/100',card['metric']['value']);self.assertIn('not whole-repository',card['description'])
        self.assertEqual(card['metric'],live_card_metrics(self.db,self.project,['Quality Score'])[0]['metric'])
        self.assertEqual('N/A',quality_score_card(self.db,'Quality Score',workspace_id='w')['metric']['value'])

    def test_changed_source_policy_or_disconnection_makes_score_stale(self):
        self.policy();self.evaluate()
        report=self.db.get(SourceRecord,'coverage');report.payload={**report.payload,'covered_lines':80};self.db.commit()
        self.assertTrue(self.client.get(self.path).json()['latest']['stale'])
        self.assertEqual('N/A',quality_score_card(self.db,'Quality Score',project_id='p')['metric']['value'])
        self.evaluate();self.policy(version=1)
        self.assertTrue(self.client.get(self.path).json()['latest']['stale'])
        connection=self.db.get(IntegrationConnection,'c');connection.status='disconnected';self.db.commit()
        result=self.client.get(self.path).json();self.assertIsNone(result['preview']['score']);self.assertTrue(result['latest']['stale'])

    def test_membership_and_persona_do_not_grant_management(self):
        self.subject='viewer';self.assertEqual(200,self.client.get(self.path).status_code)
        response=self.client.post(self.path+'/policies',json={'expected_version':0,'name':'Policy','rationale':'Explicit approval rationale','definition':self.definition()})
        self.assertEqual(403,response.status_code)
        self.subject='outsider';self.assertEqual(404,self.client.get(self.path).status_code)

    def test_idempotent_evaluation_and_conflicting_request(self):
        self.policy();first,payload=self.evaluate();again=self.client.post(self.path+'/evaluations',json=payload)
        self.assertEqual(200,again.status_code,again.text);self.assertTrue(again.json()['replayed'])
        self.assertEqual(first['evaluation']['id'],again.json()['evaluation']['id'])
        response=self.client.post(self.path+'/evaluations',json={**payload,'source_fingerprint':'f'*64})
        self.assertEqual(409,response.status_code)
        self.db.expire_all();self.assertEqual(1,len(self.db.query(QualityScoreEvaluation).all()))

    def test_missing_source_cannot_be_recorded_and_history_is_scoped(self):
        self.policy();first,payload=self.evaluate();self.db.delete(self.db.get(SourceRecord,'coverage'));self.db.commit()
        response=self.client.post(self.path+'/evaluations',json={**payload,'request_id':str(uuid4())})
        self.assertEqual(409,response.status_code)
        history=self.client.get(self.path+'/history').json();self.assertEqual(1,len(history['evaluations']))
        self.assertTrue(history['evaluations'][0]['stale'])
        self.assertEqual(400,self.client.get(self.path+'/history?before=foreign').status_code)
        audit=self.db.query(AuditEvent).all();self.assertTrue(all('Explicit test quality baseline' not in str(row.details) for row in audit))


if __name__=='__main__':
    import unittest
    unittest.main()
