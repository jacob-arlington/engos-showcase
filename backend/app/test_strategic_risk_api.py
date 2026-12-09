"""Strategic business risks require their own explicit policy and review history."""
from datetime import timedelta
from uuid import uuid4

from app.models import Project, now_utc
from app.project_card_metrics import live_card_metrics
from app.test_risk_assessment_api import RiskAssessmentApiTests


class StrategicRiskTests(RiskAssessmentApiTests):
    def test_strategic_and_general_registers_have_independent_policies_and_risks(self):
        self.policy()
        general_id, _ = self.create()
        self.review(general_id)
        strategic = self.path + '?domain=strategic'
        baseline = self.client.get(strategic)
        self.assertEqual(200, baseline.status_code, baseline.text)
        self.assertEqual('strategic', baseline.json()['domain'])
        self.assertIsNone(baseline.json()['policy'])
        self.assertEqual([], baseline.json()['risks'])
        self.db.expire_all()
        self.assertEqual('N/A', live_card_metrics(self.db, self.db.get(Project, 'p'), ['Strategic Risk Assessment'])[0]['metric']['value'])
        policy = self.client.post(self.path + '/policies?domain=strategic', json={
            'expected_version':0, 'name':'Business impact policy', 'rationale':'Explicit strategic thresholds',
            'definition':self.definition()})
        self.assertEqual(200, policy.status_code, policy.text)
        self.assertEqual('strategic', policy.json()['policy']['domain'])
        created = self.client.post(strategic, json={'request_id':str(uuid4()),
            'title':'Test market dependency', 'description':'Disposable test business risk',
            'owner_id':'o', 'source_record_id':None})
        self.assertEqual(200, created.status_code, created.text)
        risk_id = created.json()['risk_id']
        self.assertEqual(404, self.client.get(f'{self.path}/{risk_id}/reviews').status_code)
        self.assertEqual(404, self.client.put(f'{self.path}/{risk_id}', json={
            'expected_version':1, 'title':'Altered', 'description':'Not in general register',
            'owner_id':'o', 'source_record_id':None, 'status':'open'}).status_code)
        reviewed = self.client.post(f'{self.path}/{risk_id}/reviews?domain=strategic', json={
            'request_id':str(uuid4()), 'expected_version':1, 'policy_version':1,
            'impact':3, 'likelihood':5, 'rationale':'Explicit business review', 'mitigation_plan':'Monitor',
            'due_at':(now_utc()+timedelta(days=7)).isoformat()})
        self.assertEqual(200, reviewed.status_code, reviewed.text)
        self.assertEqual([risk_id], [row['id'] for row in self.client.get(strategic).json()['risks']])
        self.assertEqual([general_id], [row['id'] for row in self.client.get(self.path).json()['risks']])
        self.db.expire_all()
        card = live_card_metrics(self.db, self.db.get(Project, 'p'), ['Strategic Risk Assessment'])[0]
        self.assertEqual('High', card['metric']['value'])
        self.assertIn('strategic', card['description'].lower())
        changed = self.client.post(self.path + '/policies?domain=strategic', json={
            'expected_version':1, 'name':'Revised strategic policy', 'rationale':'Review update',
            'definition':self.definition()})
        self.assertEqual(200, changed.status_code, changed.text)
        self.db.expire_all()
        self.assertEqual('N/A', live_card_metrics(self.db, self.db.get(Project, 'p'), ['Strategic Risk Assessment'])[0]['metric']['value'])
        self.assertEqual('High', live_card_metrics(self.db, self.db.get(Project, 'p'), ['Risk Assessment'])[0]['metric']['value'])
        self.assertEqual(404, self.client.get('/api/projects/private/risk-assessments?domain=strategic').status_code)

    def test_invalid_domain_is_rejected_and_review_permission_is_unchanged(self):
        self.assertEqual(422, self.client.get(self.path + '?domain=unknown').status_code)
        self.subject = 'developer'
        response = self.client.post(self.path + '/policies?domain=strategic', json={
            'expected_version':0, 'name':'Policy', 'rationale':'Approval', 'definition':self.definition()})
        self.assertEqual(403, response.status_code)
