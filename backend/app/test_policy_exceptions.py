"""Recorded exceptions retain scoped policy/authority checks without granting gate bypass."""
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from unittest.mock import patch
from sqlalchemy import select, func
from app import test_refinement_review
from app.auth import current_principal
from app.schemas import Principal
from app.models import User, WorkspaceMembership, Project, AuditEvent, ReleaseApproval, ReleaseDecision


class PolicyExceptionTests(unittest.TestCase):
    setUp = test_refinement_review.RefinementReviewTests.setUp

    def fixture(self):
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u')).role = 'Admin'
        self.db.get(Project, 'p').configuration = {'release_gate_policies': [dict(name='Security findings', family='security', source='security_findings', operator='at_most', threshold=0)]}
        self.db.add(User(id='v', subject='independent', display_name='Reviewer', role='Release Manager'))
        self.db.flush()
        self.db.add(WorkspaceMembership(workspace_id='w', user_id='v', role='Release Manager'))
        self.db.commit()
        return '/api/projects/p/policy-exceptions'

    def actor(self, subject='reviewer'):
        from app.main import app
        app.dependency_overrides[current_principal] = lambda: Principal(subject=subject, display_name='Fixture', role='Admin')

    def payload(self, path):
        response = self.client.get(path)
        self.assertEqual(200, response.status_code, response.text)
        return dict(request_id=str(uuid4()), policy_fingerprint=response.json()['policies'][0]['fingerprint'], owner_id='u', approver_id='v',
            release_reference='disposable-test-release', rationale='Private rationale for a recorded test exception.', expires_at=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())

    def created(self):
        path = self.fixture()
        response = self.client.post(path, json=self.payload(path))
        self.assertEqual(201, response.status_code, response.text)
        return path, response.json()

    def test_policy_inventory_is_scoped_and_uses_actual_membership(self):
        path = self.fixture()
        response = self.client.get(path)
        self.assertEqual(200, response.status_code, response.text)
        body = response.json()
        self.assertTrue(body['can_request']); self.assertEqual(['v'], body['reviewer_ids'])
        self.assertEqual('Security findings', body['policies'][0]['policy']['name'])
        self.assertNotIn('email', response.text); self.assertNotIn('subject', response.text)
        self.assertEqual(404, self.client.get('/api/projects/private/policy-exceptions').status_code)
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u')).role='Developer'; self.db.commit()
        self.assertFalse(self.client.get(path).json()['can_request'])
        self.assertEqual(403, self.client.post(path,json=self.payload(path)).status_code)

    def test_independent_approval_counts_records_without_mutating_gates_or_release_decisions(self):
        path, row = self.created()
        request = path + '/' + row['id'] + '/decision'
        self.assertEqual(403, self.client.post(request,json={'decision':'approved','note':'Requester denied'}).status_code)
        self.actor('independent')
        response=self.client.post(request,json={'decision':'approved','note':'Independent manual decision'})
        self.assertEqual(200,response.status_code,response.text);self.assertEqual('approved',response.json()['effective_status'])
        self.assertEqual(409,self.client.post(request,json={'decision':'rejected','note':'Do not overwrite'}).status_code)
        self.assertEqual(1,self.client.get(path).json()['summary']['approved'])
        from app.policy_exceptions import exception_card
        self.assertEqual('1',exception_card(self.db,'Policy Exceptions',project_id='p')['metric']['value'])
        self.assertEqual('1',exception_card(self.db,'Policy Exceptions',workspace_id='w')['metric']['value'])
        for scope in [{'project_id':'p'},{'workspace_id':'w'}]:
            response=self.client.post('/api/cards/live',json={**scope,'role':'Admin','view':'release','card_titles':['Policy Exceptions','Audit Trail']})
            self.assertEqual(200,response.status_code,response.text)
            card=response.json()['cards'][0]
            self.assertEqual('1',card['metric']['value']);self.assertEqual('persisted_gate_policy_exceptions',card['provenance']['source'])
            self.assertEqual('2',response.json()['cards'][1]['metric']['value'])
        self.assertEqual(0,self.db.scalar(select(func.count()).select_from(ReleaseApproval)))
        self.assertEqual(0,self.db.scalar(select(func.count()).select_from(ReleaseDecision)))
        events=self.db.scalars(select(AuditEvent).where(AuditEvent.entity_id==row['id']).order_by(AuditEvent.created_at)).all()
        self.assertEqual(['policy_exception.requested','policy_exception.decided'],[event.action for event in events])
        self.assertEqual(['u','v'],[event.actor_user_id for event in events])
        self.assertNotIn('Private rationale',str([event.details for event in events]))

    def test_replay_creates_only_one_request_and_audit(self):
        path=self.fixture();payload=self.payload(path)
        self.assertEqual(201,self.client.post(path,json=payload).status_code)
        self.assertEqual(409,self.client.post(path,json=payload).status_code)
        self.assertEqual(1,self.client.get(path).json()['total'])
        self.assertEqual(1,len(self.db.scalars(select(AuditEvent).where(AuditEvent.action=='policy_exception.requested')).all()))

    def test_changed_policy_cannot_be_approved_or_counted_as_current(self):
        path,row=self.created()
        self.db.get(Project,'p').configuration={'release_gate_policies':[dict(name='Security findings',family='security',source='security_findings',operator='at_most',threshold=2)]};self.db.commit()
        self.actor('independent')
        self.assertEqual('policy_changed',self.client.get(path).json()['exceptions'][0]['effective_status'])
        self.assertEqual(409,self.client.post(path+'/'+row['id']+'/decision',json={'decision':'approved','note':'Stale policy'}).status_code)
        self.assertEqual(0,self.client.get(path).json()['summary']['approved'])

    def test_expired_request_fails_closed_and_stays_in_history(self):
        path,row=self.created();self.actor('independent')
        future=datetime.now(timezone.utc)+timedelta(days=2)
        with patch('app.policy_exceptions.now_utc',return_value=future),patch('app.policy_exception_api.now_utc',return_value=future):
            self.assertEqual('expired',self.client.get(path).json()['exceptions'][0]['effective_status'])
            self.assertEqual(409,self.client.post(path+'/'+row['id']+'/decision',json={'decision':'approved','note':'Too late'}).status_code)

    def test_demoted_or_inactive_reviewer_cannot_use_claimed_admin_persona(self):
        path,row=self.created();self.actor('independent')
        membership=self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='v'));membership.role='Developer';self.db.commit()
        self.assertEqual('authority_unavailable',self.client.get(path).json()['exceptions'][0]['effective_status'])
        self.assertEqual(403,self.client.post(path+'/'+row['id']+'/decision',json={'decision':'approved','note':'No permission'}).status_code)
        membership.role='Release Manager';self.db.get(User,'v').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get(path).status_code)

    def test_inactive_owner_prevents_approval(self):
        path,row=self.created();self.actor('independent');self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual('authority_unavailable',self.client.get(path).json()['exceptions'][0]['effective_status'])
        self.assertEqual(409,self.client.post(path+'/'+row['id']+'/decision',json={'decision':'approved','note':'Owner gone'}).status_code)

    def test_revocation_preserves_independent_decision_and_stops_active_count(self):
        path,row=self.created();self.actor('independent')
        self.assertEqual(200,self.client.post(path+'/'+row['id']+'/decision',json={'decision':'approved','note':'Independent decision'}).status_code)
        self.actor();response=self.client.post(path+'/'+row['id']+'/revocation',json={'note':'Withdraw disposable test exception'})
        self.assertEqual(200,response.status_code,response.text);self.assertEqual('revoked',response.json()['effective_status'])
        self.assertEqual('Independent decision',response.json()['decision_note'])
        self.assertEqual(409,self.client.post(path+'/'+row['id']+'/revocation',json={'note':'Replay'}).status_code)
        self.assertEqual(0,self.client.get(path).json()['summary']['approved'])

    def test_foreign_project_and_workspace_cannot_read_or_decide(self):
        path,row=self.created()
        self.assertEqual(404,self.client.post('/api/projects/p2/policy-exceptions/'+row['id']+'/decision',json={'decision':'approved','note':'Wrong project'}).status_code)
        self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/policy-exceptions').status_code)
        body=self.client.get('/api/workspaces/w/policy-exceptions').json()
        self.assertTrue(body['read_only']);self.assertFalse(body['can_request']);self.assertFalse(body['exceptions'][0]['can_decide']);self.assertFalse(body['exceptions'][0]['can_revoke'])

    def test_invalid_expiry_owner_reviewer_and_notes_are_rejected(self):
        path=self.fixture();valid=self.payload(path)
        for update in [{'expires_at':'2026-01-01T00:00:00'}, {'expires_at':(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()},
                {'expires_at':(datetime.now(timezone.utc)+timedelta(days=100)).isoformat()}, {'owner_id':'foreign'}, {'approver_id':'u'},
                {'approver_id':'foreign'}, {'owner_id':'v','approver_id':'v'}, {'rationale':'  '}, {'request_id':'not-uuid'}, {'policy_fingerprint':'a'*64}]:
            with self.subTest(update=update):
                self.assertIn(self.client.post(path,json={**valid,**update}).status_code,[409,422])
        self.assertEqual(0,self.client.get(path).json()['total'])

    def test_expiry_and_policy_changes_remove_previously_approved_records_from_count(self):
        path,row=self.created();self.actor('independent')
        self.assertEqual(200,self.client.post(path+'/'+row['id']+'/decision',json={'decision':'approved','note':'Reviewed current policy'}).status_code)
        future=datetime.now(timezone.utc)+timedelta(days=2)
        with patch('app.policy_exceptions.now_utc',return_value=future),patch('app.policy_exception_api.now_utc',return_value=future):
            self.assertEqual(0,self.client.get(path).json()['summary']['approved'])
        self.db.get(Project,'p').configuration={'release_gate_policies':[]};self.db.commit()
        response=self.client.get(path).json()
        self.assertEqual('approved',response['exceptions'][0]['status']);self.assertEqual('policy_changed',response['exceptions'][0]['effective_status'])
        self.assertEqual(0,response['summary']['approved'])

    def test_paging_keeps_full_summary_and_rejects_foreign_cursor(self):
        from app.models import PolicyException
        path,row=self.created();saved=self.db.get(PolicyException,row['id'])
        for index in range(52):
            self.db.add(PolicyException(workspace_id='w',project_id='p',request_id=str(uuid4()),requested_by='u',owner_id='u',approver_id='v',
                policy_fingerprint=saved.policy_fingerprint,policy_snapshot=saved.policy_snapshot,rationale='Manual paging fixture',expires_at=saved.expires_at,
                status='pending',created_at=datetime.now(timezone.utc)-timedelta(minutes=index+1)))
        self.db.commit()
        first=self.client.get(path).json();second=self.client.get(path,params={'after':first['next_cursor']}).json()
        self.assertEqual(53,first['total']);self.assertEqual(53,first['summary']['pending']);self.assertEqual(50,len(first['exceptions']));self.assertEqual(3,len(second['exceptions']))
        self.assertEqual(53,len({item['id'] for item in first['exceptions']+second['exceptions']}))
        self.assertEqual(422,self.client.get('/api/projects/p2/policy-exceptions',params={'after':row['id']}).status_code)

    def test_requester_can_withdraw_after_demotion_but_cannot_decide(self):
        path,row=self.created()
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u')).role='Developer';self.db.commit()
        self.assertEqual(200,self.client.post(path+'/'+row['id']+'/revocation',json={'note':'Requester withdraws test request'}).status_code)
        self.assertEqual('revoked',self.client.get(path).json()['exceptions'][0]['status'])

    def test_invalid_saved_policy_is_unavailable_instead_of_a_false_zero(self):
        path,row=self.created()
        self.db.get(Project,'p').configuration={'release_gate_policies':[{'name':'Malformed policy'}]};self.db.commit()
        self.assertEqual(409,self.client.get(path).status_code)
        from app.policy_exceptions import exception_card
        self.assertEqual('N/A',exception_card(self.db,'Policy Exceptions',project_id='p')['metric']['value'])
        self.assertEqual(200,self.client.post(path+'/'+row['id']+'/revocation',json={'note':'Withdraw despite invalid policy configuration'}).status_code)

    def test_rejection_is_final_and_stays_distinct_from_revocation(self):
        path,row=self.created();self.actor('independent')
        response=self.client.post(path+'/'+row['id']+'/decision',json={'decision':'rejected','note':'Insufficient evidence'})
        self.assertEqual(200,response.status_code,response.text)
        self.actor()
        self.assertEqual(409,self.client.post(path+'/'+row['id']+'/revocation',json={'note':'Cannot rewrite rejection'}).status_code)
        self.assertEqual('rejected',self.client.get(path).json()['exceptions'][0]['status'])
