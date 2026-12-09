"""Mappings must identify actual items in exactly one sprint and project."""
import importlib.util
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, select, text, update
from sqlalchemy.orm import Session

from app import test_sprint_qa_evidence, test_sprint_qa_policy
from app.models import (AcceptanceCriterion, AuditEvent, Base, IntegrationResource, Requirement, SourceRecord, SprintQAPolicy,
                        SprintQAItemRequirementLink, WorkspaceMembership)


class SprintQAItemMappingTests(unittest.TestCase):
    setUp = test_sprint_qa_policy.SprintQAPolicyTests.setUp
    fixture = test_sprint_qa_policy.SprintQAPolicyTests.fixture
    criteria = staticmethod(test_sprint_qa_policy.SprintQAPolicyTests.criteria)
    payload = test_sprint_qa_policy.SprintQAPolicyTests.payload

    def prepare(self):
        self.fixture()
        for provider in ('jira', 'azure_devops'):
            snapshot = self.db.get(SourceRecord, provider + '-sprint')
            snapshot.payload = {**snapshot.payload, 'done_mapping_available': True, 'blocked_mapping_available': True,
                'items': [{'id':'same-id', 'key':provider+'-1', 'title':provider+' work', 'state':'in_progress', 'blocked':False}],
                'total_items':1, 'completed_items':0, 'in_progress_items':1, 'not_started_items':0, 'unmapped_items':0, 'blocked_items':0}
        self.db.commit()
        for provider in ('jira', 'azure_devops'):
            sprint = provider + '-sprint'
            result = self.client.put('/api/projects/p/sprint-qa-policies/' + sprint, json=self.payload(sprint))
            self.assertEqual(200, result.status_code, result.text)
        self.path = '/api/projects/p/sprint-qa-policies/jira-sprint/items'

    def request(self):
        result = self.client.get(self.path)
        self.assertEqual(200, result.status_code, result.text)
        body = result.json()
        requirement = next(row for row in body['requirements'] if row['id'] == 'r')
        return {'item_id':'same-id', 'requirement_id':'r', 'requirement_fingerprint':requirement['fingerprint'],
                'sprint_fingerprint':body['sprint']['fingerprint'], 'expected_policy_version':body['policy_version']}

    def test_mapping_is_explicit_per_sprint_and_does_not_mutate_requirements(self):
        self.prepare(); request = self.request()
        created = self.client.post(self.path, json=request)
        self.assertEqual(201, created.status_code, created.text)
        self.assertEqual(409, self.client.post(self.path, json=request).status_code)
        body = self.client.get(self.path)
        self.assertEqual('no-store', body.headers['cache-control'])
        self.assertEqual('jira work', body.json()['items'][0]['title'])
        self.assertTrue(body.json()['links'][0]['item_current'])
        self.assertEqual({'available':True, 'items':1, 'mapped_items':1}, body.json()['mapping_summary'])
        self.assertEqual([], self.client.get('/api/projects/p/sprint-qa-policies/azure_devops-sprint/items').json()['links'])
        self.assertNotIn('PRIVATE', body.text)
        mapping_id = created.json()['id']
        self.assertEqual(200, self.client.delete(self.path + '/' + mapping_id).status_code)
        self.db.expire_all()
        self.assertIsNotNone(self.db.get(Requirement, 'r'))
        self.assertEqual([], self.db.scalars(select(SprintQAItemRequirementLink)).all())
        self.assertEqual(2, len(self.db.scalars(select(AuditEvent).where(AuditEvent.action.in_(['sprint_qa.item_mapped', 'sprint_qa.item_unmapped']))).all()))

    def test_stale_foreign_and_unauthorized_requests_are_rejected(self):
        self.prepare(); request = self.request()
        self.assertEqual(404, self.client.get('/api/projects/private/sprint-qa-policies/jira-sprint/items').status_code)
        self.assertEqual(404, self.client.post(self.path, json={**request, 'requirement_id':'second'}).status_code)
        self.assertEqual(409, self.client.post(self.path, json={**request, 'item_id':'unrelated'}).status_code)
        self.assertEqual(409, self.client.post(self.path, json={**request, 'sprint_fingerprint':'0'*64}).status_code)
        self.assertEqual(409, self.client.post(self.path, json={**request, 'expected_policy_version':2}).status_code)
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role='QA Engineer'; self.db.commit()
        self.assertEqual(403, self.client.post(self.path, json=request).status_code)
        member.role='QA Lead'; self.db.commit()
        self.db.get(Requirement, 'r').title='Changed requirement'; self.db.commit()
        self.assertEqual(409, self.client.post(self.path, json=request).status_code)
        request = self.request()
        self.db.get(IntegrationResource, 'jira-resource').selected=False; self.db.commit()
        self.assertEqual(409, self.client.post(self.path, json=request).status_code)

    def test_removed_item_is_reported_as_historical_not_current(self):
        self.prepare(); self.assertEqual(201, self.client.post(self.path, json=self.request()).status_code)
        row = self.db.get(SourceRecord, 'jira-sprint')
        row.payload = {**row.payload, 'items':[], 'total_items':0, 'in_progress_items':0}
        self.db.commit()
        body = self.client.get(self.path).json()
        self.assertEqual([], body['items'])
        self.assertFalse(body['links'][0]['item_current'])
        self.db.get(IntegrationResource, 'jira-resource').selected = False; self.db.commit()
        unavailable = self.client.get(self.path).json()
        self.assertIsNone(unavailable['links'][0]['item_current'])
        self.assertTrue(unavailable['sprint_reason'])
        self.assertFalse(unavailable['mapping_summary']['available'])

    def test_criterion_review_requires_complete_current_mapping_and_does_not_claim_delivery(self):
        self.prepare()
        self.db.delete(self.db.get(AcceptanceCriterion, 'empty-c'))
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['criterion_review']['available'])
        self.assertEqual(201, self.client.post(self.path, json=self.request()).status_code)
        self.assertFalse(self.client.get(self.path).json()['criterion_review']['available'])
        now = datetime.now(timezone.utc)
        self.db.add_all([
            AcceptanceCriterion(id='ac-one', requirement_id='r', text='First', status='approved', approved_at=now),
            AcceptanceCriterion(id='ac-two', requirement_id='r', text='Second', status='draft'),
        ])
        self.db.commit()
        review = self.client.get(self.path).json()['criterion_review']
        self.assertTrue(review['available'], review)
        self.assertEqual((2, 1), (review['criteria'], review['approved']))
        self.assertIn('does not establish', review['scope'])
        self.assertFalse(self.client.get('/api/projects/p/sprint-qa-policies/azure_devops-sprint/items').json()['criterion_review']['available'])
        self.db.get(AcceptanceCriterion, 'ac-two').status = 'unknown'
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['criterion_review']['available'])
        self.db.get(AcceptanceCriterion, 'ac-two').status = 'draft'
        self.db.get(AcceptanceCriterion, 'ac-one').approved_at = now + timedelta(days=1)
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['criterion_review']['available'])
        self.db.get(IntegrationResource, 'jira-resource').selected = False
        self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['criterion_review']['available'])

    def test_large_sprint_mapping_is_paginated_and_counted_across_all_pages(self):
        self.prepare()
        sprint = self.db.get(SourceRecord, 'jira-sprint')
        items = [{'id':f'item-{index:03}', 'key':f'J-{index}', 'state':'in_progress', 'blocked':False} for index in range(105)]
        sprint.payload = {**sprint.payload, 'items':items, 'total_items':105, 'in_progress_items':105}
        policy = self.db.scalar(select(SprintQAPolicy).where(SprintQAPolicy.sprint_record_id == 'jira-sprint'))
        for index in range(105):
            self.db.add(Requirement(id=f'req-{index:03}', workspace_id='w', project_id='p', created_by='u', title=f'Requirement {index}'))
            self.db.add(SprintQAItemRequirementLink(id=f'link-{index:03}', workspace_id='w', project_id='p',
                policy_id=policy.id, item_id=f'item-{index:03}', requirement_id=f'req-{index:03}', created_by='u'))
        self.db.commit()
        first = self.client.get(self.path).json()
        self.assertTrue(first['items_truncated']); self.assertTrue(first['requirements_truncated']); self.assertTrue(first['links_truncated'])
        self.assertEqual({'available':True, 'items':105, 'mapped_items':105}, first['mapping_summary'])
        second = self.client.get(self.path, params={'item_offset':100, 'requirement_offset':100, 'link_offset':100}).json()
        self.assertEqual(5, len(second['items']))
        self.assertEqual(5, len(second['links']))
        self.assertEqual(7, len(second['requirements']))
        self.assertEqual(first['mapping_summary'], second['mapping_summary'])
        requirement = first['requirements'][0]
        item_id = 'item-001' if requirement['id'] == 'req-000' else 'item-000'
        request = {'item_id':item_id, 'requirement_id':requirement['id'], 'requirement_fingerprint':requirement['fingerprint'],
                   'sprint_fingerprint':first['sprint']['fingerprint'], 'expected_policy_version':first['policy_version']}
        self.assertEqual(201, self.client.post(self.path, json=request).status_code)

    def test_migration_matches_model_and_refuses_to_discard_mappings(self):
        engine = create_engine('sqlite://'); self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name != 'sprint_qa_item_requirement_links'])
        path = Path(__file__).resolve().parent.parent / 'migrations/versions/0047_sprint_qa_item_links.py'
        spec = importlib.util.spec_from_file_location('sprint_qa_item_migration', path)
        migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
        self.assertEqual('0046_sprint_qa_evidence', migration.down_revision)
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)): migration.upgrade()
        expected, actual, name = inspect(self.engine), inspect(engine), 'sprint_qa_item_requirement_links'
        self.assertEqual({(x['name'], x['nullable']) for x in expected.get_columns(name)}, {(x['name'], x['nullable']) for x in actual.get_columns(name)})
        self.assertEqual({(x['name'], tuple(x['column_names'])) for x in expected.get_indexes(name)}, {(x['name'], tuple(x['column_names'])) for x in actual.get_indexes(name)})
        self.assertEqual({(x['name'], tuple(x['column_names'])) for x in expected.get_unique_constraints(name)}, {(x['name'], tuple(x['column_names'])) for x in actual.get_unique_constraints(name)})
        def foreign_keys(inspector):
            return {(tuple(x['constrained_columns']), x['referred_table'], tuple(x['referred_columns']), x.get('options', {}).get('ondelete')) for x in inspector.get_foreign_keys(name)}
        self.assertEqual(foreign_keys(expected), foreign_keys(actual))
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(text("INSERT INTO sprint_qa_item_requirement_links (id, workspace_id, project_id, policy_id, item_id, requirement_id, created_at) VALUES ('l', 'w', 'p', 'policy', 'item', 'r', '2026-11-14 00:00:00')"))
            with self.assertRaisesRegex(RuntimeError, 'Cannot downgrade'): migration.downgrade()


@unittest.skipUnless(os.getenv('ENGOS_TEST_POSTGRES_URL'), 'isolated PostgreSQL test database not provided')
class SprintQAItemPostgresConcurrencyTests(unittest.TestCase):
    setUp = test_sprint_qa_evidence.SprintQAPostgresConcurrencyTests.setUp
    fixture = SprintQAItemMappingTests.fixture
    criteria = staticmethod(SprintQAItemMappingTests.criteria)
    payload = SprintQAItemMappingTests.payload
    prepare = SprintQAItemMappingTests.prepare
    request = SprintQAItemMappingTests.request

    def test_item_mapping_serializes_with_resource_deselection(self):
        from app import sprint_qa_items_api
        self.prepare(); request = self.request()
        locked, release, changed = threading.Event(), threading.Event(), threading.Event()
        result, errors = [], []
        original = sprint_qa_items_api._current_scope

        def paused(db, project, sprint_id):
            locked.set()
            if not release.wait(8): raise RuntimeError('test did not release the mapping request')
            return original(db, project, sprint_id)

        def save():
            try: result.append(self.client.post(self.path, json=request))
            except Exception as error: errors.append(error)

        def deselect():
            try:
                with Session(self.engine) as session:
                    session.execute(update(IntegrationResource).where(IntegrationResource.id == 'jira-resource').values(selected=False))
                    session.commit()
                changed.set()
            except Exception as error: errors.append(error); changed.set()

        with patch.object(sprint_qa_items_api, '_current_scope', side_effect=paused):
            save_thread, change_thread = threading.Thread(target=save), threading.Thread(target=deselect)
            save_thread.start()
            try:
                self.assertTrue(locked.wait(8))
                change_thread.start()
                self.assertFalse(changed.wait(0.3), 'deselection bypassed the item mapping lock')
            finally:
                release.set(); save_thread.join(8)
                if change_thread.ident is not None: change_thread.join(8)
        self.assertFalse(save_thread.is_alive()); self.assertFalse(change_thread.is_alive())
        self.assertEqual([], errors)
        self.assertEqual(201, result[0].status_code, result[0].text)
        self.assertTrue(changed.is_set())
