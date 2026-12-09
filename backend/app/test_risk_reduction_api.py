"""Mitigation outcomes require comparable source-linked reviews and actual recorded observations."""
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.models import AuditEvent, IntegrationSyncRun, Project, RiskAssessmentItem, RiskAssessmentReview, RiskMitigationOutcome, SourceRecord, now_utc
from app.risk_reduction_api import risk_reduction_card, router, utc
from app.test_risk_assessment_api import RiskAssessmentApiTests


class RiskReductionTests(RiskAssessmentApiTests):
    def setUp(self):
        super().setUp()
        RiskMitigationOutcome.__table__.create(self.engine)
        self.client.app.include_router(router)
        self.outcomes_path = '/api/projects/p/risk-reduction'

    def comparison(self):
        self.policy()
        risk_id, _ = self.create()
        before, _ = self.review(risk_id)
        response = self.client.post(f'{self.path}/{risk_id}/reviews', json={
            'request_id':str(uuid4()), 'expected_version':before['version'], 'policy_version':1,
            'impact':2, 'likelihood':2, 'rationale':'Observed lower severity',
            'mitigation_plan':'Continue monitoring', 'due_at':(now_utc()+timedelta(days=7)).isoformat()})
        self.assertEqual(200,response.status_code,response.text)
        after = response.json()['review']
        payload = {'request_id':str(uuid4()), 'risk_id':risk_id, 'before_review_id':before['id'],
            'after_review_id':after['id'], 'action':'Recorded test mitigation', 'action_completed_at':before['created_at'],
            'outcome':'Recorded test observation', 'outcome_observed_at':after['created_at']}
        return risk_id, before, after, payload

    def test_recorded_comparison_is_not_inferred_and_is_idempotent(self):
        risk_id, before, after, payload = self.comparison()
        self.db.expire_all()
        self.assertEqual('N/A', risk_reduction_card(self.db,'Risk Reduction',project_id='p')['metric']['value'])
        response = self.client.post(self.outcomes_path,json=payload)
        self.assertEqual(200,response.status_code,response.text)
        again = self.client.post(self.outcomes_path,json=payload)
        self.assertTrue(again.json()['replayed'])
        self.assertEqual(response.json()['outcome_id'],again.json()['outcome_id'])
        self.assertEqual(409,self.client.post(self.outcomes_path,json={**payload,'action':'Different'}).status_code)
        self.db.expire_all()
        card = risk_reduction_card(self.db,'Risk Reduction',project_id='p')
        self.assertEqual('1',card['metric']['value'])
        from app.project_card_metrics import live_card_metrics
        self.assertEqual(card['metric'],live_card_metrics(self.db,self.db.get(Project,'p'),['Risk Reduction'])[0]['metric'])
        self.assertIn('do not establish causation',card['description'])
        result = self.client.get(self.outcomes_path).json()['outcomes'][0]
        self.assertEqual((before['score'],after['score'],True),(result['before_score'],result['after_score'],result['current']))
        audit = self.db.scalars(select(AuditEvent)).all()
        self.assertNotIn('Recorded test observation',str([event.details for event in audit]))

    def test_scope_permissions_dates_and_source_are_enforced(self):
        risk_id, before, after, payload = self.comparison()
        self.subject = 'developer'
        self.assertEqual(403,self.client.post(self.outcomes_path,json=payload).status_code)
        self.assertEqual(404,self.client.get('/api/projects/private/risk-reduction').status_code)
        self.subject = 'owner'
        self.assertEqual(409,self.client.post(self.outcomes_path,json={**payload,'before_review_id':after['id']}).status_code)
        self.assertEqual(422,self.client.post(self.outcomes_path,json={**payload,'action_completed_at':
            (now_utc()+timedelta(days=1)).isoformat()}).status_code)
        self.assertEqual(200,self.client.post(self.outcomes_path,json=payload).status_code)
        self.db.get(IntegrationSyncRun,'sync').status='failed';self.db.commit();self.db.expire_all()
        self.assertFalse(self.client.get(self.outcomes_path).json()['outcomes'][0]['current'])
        self.assertEqual('N/A',risk_reduction_card(self.db,'Risk Reduction',project_id='p')['metric']['value'])

    def test_source_disconnect_and_new_review_leave_history_but_remove_current_count(self):
        risk_id, before, after, payload = self.comparison()
        self.assertEqual(200,self.client.post(self.outcomes_path,json=payload).status_code)
        self.db.delete(self.db.get(SourceRecord,'s'));self.db.commit();self.db.expire_all()
        self.assertFalse(self.client.get(self.outcomes_path).json()['outcomes'][0]['current'])
        self.assertEqual('N/A',risk_reduction_card(self.db,'Risk Reduction',project_id='p')['metric']['value'])
        self.assertEqual(1,len(self.client.get(self.outcomes_path).json()['outcomes']))

    def test_comparison_cannot_skip_an_intervening_review(self):
        risk_id, before, after, payload = self.comparison()
        response = self.client.post(f'{self.path}/{risk_id}/reviews',json={
            'request_id':str(uuid4()),'expected_version':after['version'],'policy_version':1,
            'impact':2,'likelihood':2,'rationale':'No further change','mitigation_plan':'Monitor',
            'due_at':(now_utc()+timedelta(days=7)).isoformat()})
        self.assertEqual(200,response.status_code,response.text)
        latest=response.json()['review']
        changed={**payload,'after_review_id':latest['id'],'outcome_observed_at':latest['created_at']}
        self.assertEqual(409,self.client.post(self.outcomes_path,json=changed).status_code)
        changed.update(before_review_id=after['id'],action_completed_at=after['created_at'])
        self.assertEqual(200,self.client.post(self.outcomes_path,json=changed).status_code)

    def test_workspace_does_not_combine_different_risk_policies(self):
        self.db.expire_all()
        card = risk_reduction_card(self.db,'Risk Reduction',workspace_id='w')
        self.assertEqual('N/A',card['metric']['value'])
        self.assertIn('not aggregated',card['description'])

    def test_large_history_is_paginated_and_does_not_block_current_evidence_or_new_outcomes(self):
        risk_id, before, after, payload = self.comparison()
        self.assertEqual(200, self.client.post(self.outcomes_path, json=payload).status_code)
        self.db.expire_all()
        risk = self.db.get(RiskAssessmentItem, risk_id)
        before_row, previous = self.db.get(RiskAssessmentReview, before['id']), self.db.get(RiskAssessmentReview, after['id'])
        base = now_utc() - timedelta(minutes=30)
        self.db.get(SourceRecord, 's').source_updated_at = base - timedelta(minutes=1)
        before_row.created_at, previous.created_at = base, base + timedelta(seconds=1)
        self.db.flush()
        for i in range(501):
            current = RiskAssessmentReview(id=str(uuid4()), workspace_id='w', project_id='p', risk_id=risk_id,
                policy_id=previous.policy_id, request_id=str(uuid4()), request_fingerprint='a'*64,
                version=previous.version + 1, owner_id=previous.owner_id, owner_name=previous.owner_name,
                source_record_id='s', source_was_linked=True, reviewed_by=previous.reviewed_by,
                reviewed_by_name=previous.reviewed_by_name, impact=2, likelihood=2, score=4, band='low',
                rationale='Test', mitigation_plan='Test', created_at=base+timedelta(seconds=i+2),
                due_at=now_utc()+timedelta(days=1))
            self.db.add(current)
            self.db.add(RiskMitigationOutcome(id=str(uuid4()),workspace_id='w',project_id='p',risk_id=risk_id,
                before_review_id=previous.id,after_review_id=current.id,source_record_id='s',request_id=str(uuid4()),
                request_fingerprint='b'*64,action='Test mitigation',action_completed_at=previous.created_at,
                outcome='Test observation',outcome_observed_at=current.created_at,recorded_by='m',recorded_by_name='Manager',
                created_at=base+timedelta(seconds=1000)))
            previous = current
        risk.version = previous.version
        self.db.commit(); self.db.expire_all()
        first = self.client.get(self.outcomes_path)
        self.assertEqual(200, first.status_code, first.text)
        seen = set(); page = first.json()
        self.assertIn(previous.id, page['review_outcome_ids'])
        while True:
            self.assertLessEqual(len(page['outcomes']), 50)
            ids = {row['id'] for row in page['outcomes']}
            self.assertTrue(seen.isdisjoint(ids)); seen.update(ids)
            if not page['next_cursor']: break
            result = self.client.get(self.outcomes_path, params={'before': page['next_cursor']})
            self.assertEqual(200, result.status_code, result.text); page = result.json()
        self.assertEqual(502, len(seen))
        self.assertEqual(400, self.client.get(self.outcomes_path, params={'before':'foreign-cursor'}).status_code)
        self.db.expire_all()
        self.assertEqual('0', risk_reduction_card(self.db, 'Risk Reduction', project_id='p')['metric']['value'])
        response = self.client.post(f'{self.path}/{risk_id}/reviews', json={
            'request_id':str(uuid4()), 'expected_version':previous.version, 'policy_version':1,
            'impact':2, 'likelihood':2, 'rationale':'Current review', 'mitigation_plan':'Monitor',
            'due_at':(now_utc()+timedelta(days=1)).isoformat()})
        self.assertEqual(200, response.status_code, response.text)
        latest = response.json()['review']
        new_payload = {**payload, 'request_id':str(uuid4()), 'before_review_id':previous.id,
            'after_review_id':latest['id'], 'action_completed_at':utc(previous.created_at).isoformat(),
            'outcome_observed_at':latest['created_at']}
        saved = self.client.post(self.outcomes_path, json=new_payload)
        self.assertEqual(200, saved.status_code, saved.text)
