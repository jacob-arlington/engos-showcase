"""Scoped explicit gate-waiver policies, independent decisions and raw-evidence preservation."""
import unittest
import json
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select
from app.auth import current_principal
from app import test_refinement_review
from app.models import (AcceptanceCriterion,AuditEvent,GateOverride,GateOverrideEvent,GateOverridePolicy,
    Project,User,WorkspaceMembership,now_utc)
from app.schemas import Principal


class GateOverrideTests(unittest.TestCase):
    def setUp(self):
        test_refinement_review.RefinementReviewTests.setUp(self)
        self.db.delete(self.db.get(AcceptanceCriterion,'empty-c'))
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u')).role='Admin'
        self.db.add(User(id='waiver-reviewer',subject='override-reviewer',display_name='Independent Reviewer',role='Release Manager'))
        self.db.flush();self.db.add(WorkspaceMembership(workspace_id='w',user_id='waiver-reviewer',role='Release Manager'))
        self.db.commit()
        self.path='/api/projects/p/gate-overrides'

    def actor(self,subject='reviewer'):
        self.client.app.dependency_overrides[current_principal]=lambda:Principal(subject=subject,display_name='Requester' if subject=='reviewer' else 'Independent Reviewer',role='Admin')

    def configure(self,source='ac_coverage',statuses=None,expected=0,rules_enabled=True):
        policies=[dict(name='Explicit disposable quality gate',family='quality',source=source,operator='at_least',threshold=100)]
        response=self.client.put('/api/projects/p/release-gate-policies',json={'policies':policies})
        self.assertEqual(200,response.status_code,response.text)
        inventory=self.client.get(self.path).json()
        rule=dict(gate_fingerprint=inventory['gate_options'][0]['gate_fingerprint'],max_hours=1,statuses=statuses or ['failed'],reviewer_roles=['release manager'])
        payload=dict(expected_version=expected,gate_policy_fingerprint=inventory['gate_policy_fingerprint'],name='Disposable explicit waiver policy',
            rationale='Only this saved gate and evidence state may be reviewed.',rules=[rule] if rules_enabled else [])
        response=self.client.post('/api/projects/p/gate-override-policies',json=payload)
        self.assertEqual(201,response.status_code,response.text)
        return response.json(),payload

    def create(self,reference='test-release',environment='Dev'):
        inventory=self.client.get(self.path).json();self.assertTrue(inventory['candidates'],inventory)
        item=inventory['candidates'][0]
        payload=dict(request_id=str(uuid4()),policy_version=inventory['policy']['version'],gate_fingerprint=item['gate_fingerprint'],
            source_fingerprint=item['snapshot']['source_fingerprint'],reviewer_id='waiver-reviewer',release_reference=reference,
            target_environment=environment,expires_at=(now_utc()+timedelta(minutes=30)).isoformat(),
            rationale='Disposable reviewed waiver request rationale.',compensating_controls='A human review remains required; nothing is deployed.')
        response=self.client.post(self.path,json=payload);self.assertEqual(201,response.status_code,response.text)
        return response.json(),payload

    def change(self,row,action,status=200):
        response=self.client.post(self.path+'/'+row['id']+'/transitions',json={'version':row['version'],'action':action,'note':'Explicit disposable independent decision.'})
        self.assertEqual(status,response.status_code,response.text)
        return response.json()

    def evaluate(self,reference='test-release',environment='Dev'):
        response=self.client.post('/api/projects/p/release-gate-evaluations',json={'release_reference':reference,'target_environment':environment})
        self.assertEqual(201,response.status_code,response.text)
        return response.json()

    def test_empty_inventory_is_real_and_disabled_until_explicit_policy(self):
        response=self.client.get(self.path)
        self.assertEqual(200,response.status_code,response.text)
        body=response.json()
        self.assertIsNone(body['policy'])
        self.assertEqual([],body['requests'])
        self.assertFalse(body['can_request'])
        self.assertNotIn('InsightEdge',response.text)

    def test_independent_lifecycle_applies_only_explicit_scope_without_relabeling_raw_failure(self):
        self.configure();row,payload=self.create();self.assertEqual('pending',row['effective_status'])
        self.assertNotIn('approve',row['actions']);self.change(row,'approve',409)
        self.actor('override-reviewer');approved=self.change(row,'approve');self.assertEqual('active',approved['effective_status'])
        evaluated=self.evaluate()
        self.assertEqual('failed',evaluated['status']);self.assertEqual('waived',evaluated['effective_status'])
        self.assertEqual('failed',evaluated['gates'][0]['status']);self.assertEqual('waived',evaluated['gates'][0]['effective_status'])
        self.assertEqual(row['id'],evaluated['gates'][0]['override_id'])
        self.assertEqual('failed',self.evaluate(environment='Prod')['effective_status'])
        self.assertEqual('failed',self.evaluate(reference='other-release')['effective_status'])
        self.assertEqual('failed',self.evaluate(environment=None)['effective_status'])
        self.actor();inventory=self.client.get(self.path).json();self.assertEqual(1,inventory['summary']['active'])
        from app.project_card_metrics import _metric_value,_workspace_metric_value
        from app.models import Workspace
        self.db.expire_all()
        for title in ['Gate Override Log','Override Signal Log']:
            for card in [_metric_value(self.db,self.db.get(Project,'p'),title,[]),_workspace_metric_value(self.db,self.db.get(Workspace,'w'),title)]:
                self.assertEqual('1',card['metric']['value']);self.assertEqual('persisted_gate_overrides',card['provenance']['source'])
        revoked=self.change(approved,'revoke');self.assertEqual('revoked',revoked['status'])
        self.assertEqual('failed',self.evaluate()['effective_status'])
        history=self.client.get(self.path+'/'+row['id']+'/history').json()
        self.assertEqual(['revoke','approve','requested'],[e['action'] for e in history['events']])
        self.assertNotEqual(history['events'][1]['actor_name'],history['events'][2]['actor_name'])
        audits=self.db.scalars(select(AuditEvent).where(AuditEvent.action.like('gate_override.%'))).all()
        self.assertNotIn(payload['rationale'],json.dumps([e.details for e in audits]))
        self.assertNotIn(payload['compensating_controls'],json.dumps([e.details for e in audits]))

    def test_actual_membership_not_admin_persona_controls_policy_and_request(self):
        self.configure();_,payload=self.create()
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='u')).role='Developer';self.db.commit()
        self.assertEqual(403,self.client.post(self.path,json={**payload,'request_id':str(uuid4()),'release_reference':'another'}).status_code)
        inventory=self.client.get(self.path).json();self.assertFalse(inventory['can_manage'])
        self.assertEqual('authority_unavailable',inventory['requests'][0]['effective_status'])

    def test_policy_versions_are_explicit_disable_old_approvals_and_preserve_history(self):
        first,payload=self.configure();row,_=self.create();self.actor('override-reviewer');self.change(row,'approve');self.actor()
        self.assertEqual(409,self.client.post('/api/projects/p/gate-override-policies',json=payload).status_code)
        disabled=self.client.post('/api/projects/p/gate-override-policies',json={**payload,'expected_version':1,'rules':[]})
        self.assertEqual(201,disabled.status_code,disabled.text)
        body=self.client.get(self.path).json();self.assertFalse(body['can_request']);self.assertEqual('policy_changed',body['requests'][0]['effective_status'])
        self.assertEqual('failed',self.evaluate()['effective_status'])
        history=self.client.get('/api/projects/p/gate-override-policies').json()
        self.assertEqual([2,1],[p['version'] for p in history['policies']]);self.assertEqual(first['id'],history['policies'][1]['id'])

    def test_missing_evidence_requires_explicit_opt_in_and_stays_missing(self):
        _,payload=self.configure(source='quality_trend')
        self.assertEqual([],self.client.get(self.path).json()['candidates'])
        payload['expected_version']=1;payload['rules'][0]['statuses']=['needs_data']
        self.assertEqual(201,self.client.post('/api/projects/p/gate-override-policies',json=payload).status_code)
        row,_=self.create();self.assertIsNone(row['snapshot']['value'])
        self.actor('override-reviewer');self.change(row,'approve')
        result=self.evaluate();self.assertEqual('needs_data',result['status']);self.assertEqual('waived',result['effective_status'])
        self.assertIsNone(result['gates'][0]['value'])

    def test_source_change_invalidates_approval_and_retains_original_snapshot(self):
        self.configure();row,_=self.create();self.actor('override-reviewer');approved=self.change(row,'approve')
        self.db.add(AcceptanceCriterion(id='new-real-criterion',requirement_id='r',text='A newly saved current criterion'));self.db.commit()
        observed=self.client.get(self.path).json()['requests'][0]
        self.assertEqual('source_changed',observed['effective_status']);self.assertEqual(row['snapshot'],observed['snapshot'])
        result=self.evaluate();self.assertEqual('passed',result['status']);self.assertEqual('passed',result['effective_status'])
        self.assertIsNone(result['gates'][0]['override_id'])
        self.assertEqual('revoked',self.change(approved,'revoke')['status'])

    def test_reviewer_loss_and_policy_author_loss_disable_active_waivers(self):
        self.configure();row,_=self.create();self.actor('override-reviewer');self.change(row,'approve')
        member=self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id=='waiver-reviewer'))
        member.role='Developer';self.db.commit()
        self.assertEqual('authority_unavailable',self.client.get(self.path).json()['requests'][0]['effective_status'])
        member.role='Release Manager';self.db.commit();self.actor()
        self.db.get(User,'u').is_active=False;self.db.commit();self.actor('override-reviewer')
        self.assertEqual('authority_unavailable',self.client.get(self.path).json()['requests'][0]['effective_status'])

    def test_expiry_and_duplicate_scope_are_enforced_and_stale_versions_cannot_transition(self):
        self.configure();row,payload=self.create()
        self.assertEqual(409,self.client.post(self.path,json=payload).status_code)
        self.assertEqual(409,self.client.post(self.path,json={**payload,'request_id':str(uuid4())}).status_code)
        self.actor('override-reviewer');approved=self.change(row,'approve');self.change(row,'reject',409)
        self.db.expire_all();saved=self.db.get(GateOverride,row['id'])
        saved.created_at=now_utc()-timedelta(hours=1);saved.expires_at=now_utc()-timedelta(seconds=1);self.db.commit()
        self.assertEqual('expired',self.client.get(self.path).json()['requests'][0]['effective_status'])
        self.assertEqual('failed',self.evaluate()['effective_status']);self.actor()
        fresh,_=self.create();self.assertNotEqual(row['id'],fresh['id'])

    def test_invalid_duration_reviewer_policy_and_source_are_rejected(self):
        _,policy=self.configure();_,payload=self.create()
        for changes in [{'reviewer_id':'u'},{'reviewer_id':'foreign-user'},{'expires_at':(now_utc()+timedelta(hours=2)).isoformat()},
                        {'expires_at':'2026-10-25T23:00:00'},{'rationale':'   '},{'compensating_controls':'   '}]:
            body={**payload,'request_id':str(uuid4()),'release_reference':str(uuid4()),**changes}
            self.assertEqual(422,self.client.post(self.path,json=body).status_code,changes)
        for changes in [{'source_fingerprint':'b'*64},{'policy_version':99}]:
            self.assertEqual(409,self.client.post(self.path,json={**payload,'request_id':str(uuid4()),**changes}).status_code)
        for role in ['developer','owner','arbitrary-admin']:
            invalid={**policy,'expected_version':1,'rules':[{**policy['rules'][0],'reviewer_roles':[role]}]}
            self.assertEqual(422,self.client.post('/api/projects/p/gate-override-policies',json=invalid).status_code)

    def test_scope_workspace_history_and_keyset_paging_do_not_expose_foreign_requests(self):
        self.configure();row,_=self.create()
        self.assertEqual(404,self.client.get('/api/projects/p2/gate-overrides/'+row['id']+'/history').status_code)
        self.assertEqual(422,self.client.get('/api/projects/p2/gate-overrides',params={'after':row['id']}).status_code)
        workspace=self.client.get('/api/workspaces/w/gate-overrides').json()
        self.assertTrue(workspace['read_only']);self.assertFalse(workspace['can_request']);self.assertEqual([],workspace['requests'][0]['actions'])
        response=self.client.get('/api/projects/private/gate-overrides');self.assertIn(response.status_code,(403,404));self.assertNotIn('PRIVATE',response.text)
        self.assertIn('no-store',self.client.get(self.path).headers['cache-control'])

    def test_missing_approval_journal_and_tampered_policy_fail_closed_and_can_be_replaced(self):
        _,policy=self.configure();row,_=self.create();self.actor('override-reviewer');approved=self.change(row,'approve')
        self.db.expire_all();event=self.db.scalar(select(GateOverrideEvent).where(GateOverrideEvent.override_id==row['id'],GateOverrideEvent.version==2))
        self.db.delete(event);self.db.commit()
        self.assertEqual('record_unavailable',self.client.get(self.path).json()['requests'][0]['effective_status'])
        self.assertEqual('failed',self.evaluate()['effective_status']);self.actor()
        stored=self.db.scalar(select(GateOverridePolicy));stored.definition={'rules':[{'unexpected':'PRIVATE'}]};self.db.commit()
        inventory=self.client.get(self.path);self.assertEqual(200,inventory.status_code,inventory.text)
        self.assertFalse(inventory.json()['policy']['current']);self.assertNotIn('PRIVATE',inventory.text)
        from app.gate_overrides import override_card
        self.assertEqual('N/A',override_card(self.db,'Gate Override Log',project_id='p')['metric']['value'])
        repaired=self.client.post('/api/projects/p/gate-override-policies',json={**policy,'expected_version':1})
        self.assertEqual(201,repaired.status_code,repaired.text)

    def test_rejected_and_cancelled_requests_are_terminal_and_allow_fresh_scoped_requests(self):
        self.configure();row,_=self.create();self.actor('override-reviewer');rejected=self.change(row,'reject')
        self.assertEqual('rejected',rejected['status']);self.change(rejected,'approve',409)
        self.actor();fresh,_=self.create();cancelled=self.change(fresh,'cancel');self.assertEqual('cancelled',cancelled['status'])
        self.change(cancelled,'revoke',409)
        self.assertEqual('failed',self.evaluate()['effective_status'])

    def test_decision_changes_invalidate_saved_gate_assessment_until_reevaluated(self):
        self.configure();first=self.evaluate();row,_=self.create();self.actor('override-reviewer');approved=self.change(row,'approve')
        from app.release_gate_evaluation import is_release_gate_evaluation_current
        self.db.expire_all();project=self.db.get(Project,'p');user=self.db.get(User,'waiver-reviewer');event=self.db.get(AuditEvent,first['id'])
        self.assertFalse(is_release_gate_evaluation_current(self.db,project,user,event)[0])
        current=self.evaluate();self.db.expire_all();event=self.db.get(AuditEvent,current['id'])
        self.assertTrue(is_release_gate_evaluation_current(self.db,project,user,event)[0])
        self.change(approved,'revoke');self.db.expire_all()
        self.assertFalse(is_release_gate_evaluation_current(self.db,project,user,event)[0])

    def test_raw_policy_changes_invalidate_waivers_and_archive_original_thresholds(self):
        self.configure();row,_=self.create();self.actor('override-reviewer');self.change(row,'approve');self.actor()
        policy=self.client.get(self.path).json()['gate_options'][0]['policy']
        response=self.client.put('/api/projects/p/release-gate-policies',json={'policies':[{**policy,'threshold':0}]})
        self.assertEqual(200,response.status_code,response.text)
        self.assertEqual('policy_changed',self.client.get(self.path).json()['requests'][0]['effective_status'])
        history=self.client.get('/api/projects/p/gate-override-policies').json()
        self.assertEqual(100,history['policies'][0]['gates_snapshot'][0]['threshold'])
        self.assertFalse(history['policies'][0]['current'])
