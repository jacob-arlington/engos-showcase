"""Scoped links use only selected, current provider sprint and release evidence."""
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from sqlalchemy import select

from app import test_refinement_review
from app.models import AuditEvent, IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project, SourceRecord, WorkspaceMembership
from app.project_card_metrics import _current_sprint_progress_inventory, _current_team_capacity_inventory, _live_source_rows, _metric_value


class SprintReleaseLinkTests(unittest.TestCase):
    setUp = test_refinement_review.RefinementReviewTests.setUp

    def fixture(self):
        now = datetime.now(timezone.utc)
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u')).role = 'Admin'
        for provider, resource_type, external in [('jira', 'jira_board', 'board'), ('azure_devops', 'ado_team', 'team'), ('github', 'repository', 'owner/repo')]:
            self.db.add(IntegrationConnection(id=provider, workspace_id='w', project_id='p', created_by='u', provider=provider,
                external_account_id=provider, auth_type='oauth', credential_ciphertext='private', settings={}, status='connected'))
            self.db.flush()
            self.db.add(IntegrationResource(id=provider+'-resource', connection_id=provider, resource_type=resource_type,
                external_id=external, name=provider, selected=True, metadata_json={}))
            self.db.add(IntegrationSyncRun(id=provider+'-sync', connection_id=provider, status='completed',
                cursor={'selected_resources': 1}, started_at=now-timedelta(minutes=1), completed_at=now))
            self.db.flush()
            base = dict(workspace_id='w', project_id='p', connection_id=provider, resource_id=provider+'-resource', source_updated_at=now, ingested_at=now)
            if provider == 'github':
                self.db.add(SourceRecord(**base, id='release', object_type='release', external_id='123', title='Release 1',
                    payload={'source': 'github', 'draft': False, 'tag_name': 'v1', 'published_at': now.isoformat()}))
                self.db.add(SourceRecord(**base, id='release-sync', object_type='release_sync', external_id=external, title='Inventory',
                    payload={'source': 'github', 'status': 'completed', 'inventory_complete': True, 'records_seen': 1, 'release_ids': ['123']}))
            else:
                sprint_id = provider+'-sprint'
                self.db.add(SourceRecord(**base, id=sprint_id, object_type='sprint_progress_snapshot', external_id=sprint_id, title=provider+' sprint',
                    payload={'source': provider, 'state': 'active', 'membership_complete': True, 'items': [], 'total_items': 0,
                        'completed_items': 0, 'in_progress_items': 0, 'not_started_items': 0, 'unmapped_items': 0, 'blocked_items': 0,
                        'start_date': (now-timedelta(days=2)).isoformat(), 'end_date': (now+timedelta(days=2)).isoformat()}))
                self.db.add(SourceRecord(**base, id=provider+'-marker', object_type='sprint_progress_sync', external_id=external, title='Inventory',
                    payload={'source': provider, 'status': 'completed', 'inventory_complete': True, 'sprint_ids': [sprint_id]}))
        self.db.commit()
        self.path = '/api/projects/p/sprint-release-links'

    def payload(self, provider='jira'):
        result = self.client.get(self.path)
        self.assertEqual(200, result.status_code, result.text)
        body = result.json()
        sprint = next(x for x in body['sprints'] if x['provider'] == provider)
        release = body['releases'][0]
        return {'sprint_id': sprint['id'], 'release_id': release['id'], 'sprint_fingerprint': sprint['fingerprint'],
                'release_fingerprint': release['fingerprint'], 'request_id': str(uuid4())}

    def test_sprint_membership_stays_bound_to_each_provider_scope(self):
        self.fixture()
        for provider, state, blocked in [('jira', 'in_progress', True), ('azure_devops', 'completed', False)]:
            snapshot = self.db.get(SourceRecord, provider + '-sprint')
            snapshot.payload = {**snapshot.payload,
                'done_mapping_available': True, 'blocked_mapping_available': True,
                'items': [{'id': 'shared-id', 'key': provider + '-key', 'state': state, 'blocked': blocked}],
                'total_items': 1, 'completed_items': int(state == 'completed'),
                'in_progress_items': int(state == 'in_progress'), 'not_started_items': 0,
                'unmapped_items': 0, 'blocked_items': int(blocked)}
        self.db.commit()
        project = self.db.get(Project, 'p')
        progress, reason, _ = _current_sprint_progress_inventory(self.db, project, _live_source_rows(self.db, project.id))
        self.assertIsNone(reason)
        scopes = {row['source']: row for row in progress['sprint_scopes']}
        self.assertEqual({'jira', 'azure_devops'}, set(scopes))
        self.assertEqual('jira-sprint', scopes['jira']['source_record_id'])
        self.assertEqual('azure_devops-sprint', scopes['azure_devops']['source_record_id'])
        self.assertEqual('in_progress', scopes['jira']['items'][0]['state'])
        self.assertTrue(scopes['jira']['items'][0]['blocked'])
        self.assertEqual('completed', scopes['azure_devops']['items'][0]['state'])
        self.assertFalse(scopes['azure_devops']['items'][0]['blocked'])

    def test_azure_iteration_is_not_current_after_inclusive_finish_date(self):
        self.fixture()
        snapshot = self.db.get(SourceRecord, 'azure_devops-sprint')
        now = datetime.now(timezone.utc)
        payload = dict(snapshot.payload)
        payload['start_date'] = (now-timedelta(days=2)).isoformat()
        payload['end_date'] = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        snapshot.payload = payload
        self.db.commit()
        body = self.client.get(self.path).json()
        self.assertTrue(any(row['provider'] == 'azure_devops' for row in body['sprints']))
        payload = dict(snapshot.payload)
        payload['end_date'] = (now-timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        snapshot.payload = payload
        self.db.commit()
        body = self.client.get(self.path).json()
        self.assertEqual([], body['sprints'])
        self.assertIn('outside its scheduled calendar dates', body['sprint_reason'])

    def test_old_or_future_successful_sync_is_not_current_sprint_or_capacity(self):
        self.fixture()
        now = datetime.now(timezone.utc)
        project = self.db.get(Project, 'p')
        jira_sync = self.db.get(IntegrationSyncRun, 'jira-sync')
        jira_sync.started_at = now - timedelta(hours=25, minutes=1)
        jira_sync.completed_at = now - timedelta(hours=25)
        self.db.commit()
        progress, reason, _ = _current_sprint_progress_inventory(self.db, project, _live_source_rows(self.db, project.id))
        self.assertIsNone(progress); self.assertIn('24 hours', reason)
        jira_sync.started_at = now - timedelta(minutes=1)
        jira_sync.completed_at = now + timedelta(hours=1)
        self.db.commit()
        progress, reason, _ = _current_sprint_progress_inventory(self.db, project, _live_source_rows(self.db, project.id))
        self.assertIsNone(progress); self.assertIn('time', reason)
        jira_sync.completed_at = now
        azure_sync = self.db.get(IntegrationSyncRun, 'azure_devops-sync')
        azure_sync.started_at = now - timedelta(hours=25, minutes=1)
        azure_sync.completed_at = now - timedelta(hours=25)
        self.db.commit()
        progress, reason, _ = _current_sprint_progress_inventory(self.db, project, _live_source_rows(self.db, project.id))
        self.assertIsNone(progress); self.assertIn('24 hours', reason)
        capacity, reason, _ = _current_team_capacity_inventory(self.db, project, _live_source_rows(self.db, project.id))
        self.assertEqual([], capacity); self.assertIn('24 hours', reason)

    def test_real_source_selection_create_unlink_and_audit_for_both_providers(self):
        self.fixture()
        for provider in ('jira', 'azure_devops'):
            result = self.client.post(self.path, json=self.payload(provider))
            self.assertEqual(201, result.status_code, result.text)
        saved = self.client.get(self.path).json()
        self.assertEqual(2, len(saved['links']))
        self.assertTrue(all(row['current'] for row in saved['links']))
        self.assertNotIn('private', str(saved))
        self.assertEqual(409, self.client.post(self.path, json=self.payload('jira')).status_code)
        for row in saved['links']:
            self.assertEqual(200, self.client.delete(f"{self.path}/{row['id']}").status_code)
        self.assertEqual([], self.client.get(self.path).json()['links'])
        self.assertEqual(2, len(self.db.scalars(select(AuditEvent).where(AuditEvent.action == 'sprint_release.linked')).all()))
        self.assertEqual(2, len(self.db.scalars(select(AuditEvent).where(AuditEvent.action == 'sprint_release.unlinked')).all()))

    def test_unauthorized_stale_and_foreign_sources_fail_closed(self):
        self.fixture(); payload = self.payload()
        self.assertEqual(404, self.client.get('/api/projects/private/sprint-release-links').status_code)
        self.assertEqual(409, self.client.post(self.path, json={**payload, 'release_id': 'other'}).status_code)
        self.assertEqual(409, self.client.post(self.path, json={**payload, 'sprint_fingerprint': '0'*64}).status_code)
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role = 'Developer'; self.db.commit()
        self.assertFalse(self.client.get(self.path).json()['can_manage'])
        self.assertEqual(403, self.client.post(self.path, json=payload).status_code)
        member.role = 'Admin'; self.db.get(IntegrationResource, 'jira-resource').selected = False; self.db.commit()
        self.assertEqual(409, self.client.post(self.path, json=payload).status_code)
        self.assertEqual([], self.client.get(self.path).json()['links'])

    def test_actual_super_admin_workspace_membership_can_manage_links(self):
        self.fixture()
        member = self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u'))
        member.role = 'Super Admin'; self.db.commit()
        self.assertTrue(self.client.get(self.path).json()['can_manage'])
        self.assertEqual(201, self.client.post(self.path, json=self.payload()).status_code)

    def test_saved_link_is_not_presented_as_current_after_source_failure(self):
        self.fixture(); payload = self.payload()
        self.assertEqual(201, self.client.post(self.path, json=payload).status_code)
        self.db.get(IntegrationConnection, 'github').status = 'disconnected'; self.db.commit()
        row = self.client.get(self.path).json()['links'][0]
        self.assertFalse(row['current']); self.assertIsNone(row['release'])
        self.assertEqual(409, self.client.post(self.path, json={**payload, 'request_id': str(uuid4())}).status_code)

    def test_unreleased_jira_version_is_a_plan_not_a_release_approval(self):
        self.fixture(); now = datetime.now(timezone.utc)
        self.db.add(IntegrationResource(id='jira-project', connection_id='jira', resource_type='board_project',
            external_id='EGVT', name='Test Jira project', selected=True, metadata_json={'key': 'EGVT'}))
        self.db.get(IntegrationSyncRun, 'jira-sync').cursor = {'selected_resources': 2}
        base = dict(workspace_id='w', project_id='p', connection_id='jira', resource_id='jira-project', source_updated_at=now, ingested_at=now)
        self.db.add(SourceRecord(**base, id='jira-version', object_type='release', external_id='42', title='Planned version',
            payload={'source': 'jira', 'released': False, 'archived': False}))
        self.db.add(SourceRecord(**base, id='jira-release-sync', object_type='release_sync', external_id='EGVT', title='Versions',
            payload={'source': 'jira', 'status': 'completed', 'inventory_complete': True, 'records_seen': 1, 'release_ids': ['42']}))
        self.db.commit()
        body = self.client.get(self.path).json()
        sprint = next(row for row in body['sprints'] if row['provider'] == 'azure_devops')
        release = next(row for row in body['releases'] if row['provider'] == 'jira')
        self.assertEqual('unreleased', release['state'])
        payload = {'sprint_id': sprint['id'], 'release_id': release['id'], 'sprint_fingerprint': sprint['fingerprint'],
            'release_fingerprint': release['fingerprint'], 'request_id': str(uuid4())}
        result = self.client.post(self.path, json=payload)
        self.assertEqual(201, result.status_code, result.text)
        from app.models import ReleaseApproval, ReleaseDecision
        self.assertEqual(0, self.db.query(ReleaseApproval).count())
        self.assertEqual(0, self.db.query(ReleaseDecision).count())
        version = self.db.get(SourceRecord, 'jira-version')
        version.payload = {**version.payload, 'archived': True}; self.db.commit()
        after = self.client.get(self.path).json()
        self.assertFalse(after['links'][0]['current'])
        self.assertNotIn('jira-version', [row['id'] for row in after['releases']])

    def test_drafts_archived_versions_and_failed_sync_are_not_linkable(self):
        self.fixture(); payload = self.payload()
        release = self.db.get(SourceRecord, 'release')
        release.payload = {**release.payload, 'draft': True}; self.db.commit()
        self.assertEqual([], self.client.get(self.path).json()['releases'])
        self.assertEqual(409, self.client.post(self.path, json=payload).status_code)
        release.payload = {**release.payload, 'draft': False}; self.db.commit()
        self.db.add(IntegrationSyncRun(id='failed-new-sync', connection_id='github', status='failed', started_at=datetime.now(timezone.utc)))
        self.db.commit()
        result = self.client.get(self.path).json()
        self.assertEqual([], result['releases']); self.assertTrue(result['release_reason'])
        self.assertEqual(409, self.client.post(self.path, json=payload).status_code)

    def test_azure_native_release_is_linkable_only_with_current_complete_inventory(self):
        self.fixture(); now = datetime.now(timezone.utc)
        self.db.add(IntegrationResource(id='ado-project', connection_id='azure_devops', resource_type='ado_project',
            external_id='project-123', name='Azure test project', selected=True, metadata_json={}))
        self.db.get(IntegrationSyncRun, 'azure_devops-sync').cursor = {'selected_resources': 2}
        self.db.flush()
        base = dict(workspace_id='w', project_id='p', connection_id='azure_devops', resource_id='ado-project',
                    source_updated_at=now, ingested_at=now)
        self.db.add(SourceRecord(**base, id='ado-release', object_type='ado_release', external_id='14',
            title='Release-14', payload={'source': 'azure_devops', 'status': 'active'}))
        self.db.add(SourceRecord(**base, id='ado-release-marker', object_type='ado_release_sync', external_id='project-123',
            title='Azure release inventory', payload={'source': 'azure_devops', 'status': 'completed',
                'inventory_complete': True, 'release_ids': ['14'], 'records_seen': 1}))
        self.db.add(SourceRecord(**base, id='ado-release-stale', object_type='ado_release', external_id='15',
            title='Removed Azure release', payload={'source': 'azure_devops', 'status': 'active'}))
        self.db.commit()
        project = self.db.get(Project, 'p')
        timeline = _metric_value(self.db, project, 'Release Timeline', _live_source_rows(self.db, 'p'))
        self.assertEqual('2', timeline['metric']['value'])
        self.assertIn({'label': 'Release-14', 'value': 'Azure DevOps · Active'}, timeline['details'])
        self.assertNotIn('Removed Azure release', str(timeline))
        github_resource = self.db.get(IntegrationResource, 'github-resource')
        github_resource.selected = False
        self.db.flush()
        azure_only = _metric_value(self.db, project, 'Release Timeline', _live_source_rows(self.db, 'p'))
        self.assertEqual('1', azure_only['metric']['value'])
        self.assertIn({'label': 'Release-14', 'value': 'Azure DevOps · Active'}, azure_only['details'])
        github_resource.selected = True
        self.db.flush()
        body = self.client.get(self.path).json()
        sprint = next(row for row in body['sprints'] if row['provider'] == 'azure_devops')
        release = next(row for row in body['releases'] if row['provider'] == 'azure_devops')
        self.assertEqual(('Release-14', 'active'), (release['name'], release['state']))
        payload = {'sprint_id': sprint['id'], 'release_id': release['id'], 'sprint_fingerprint': sprint['fingerprint'],
                   'release_fingerprint': release['fingerprint'], 'request_id': str(uuid4())}
        result = self.client.post(self.path, json=payload)
        self.assertEqual(201, result.status_code, result.text)
        github_sync = self.db.get(IntegrationSyncRun, 'github-sync')
        github_sync.status = 'failed'; self.db.commit()
        mixed = self.client.get(self.path).json()
        self.assertIn('ado-release', [row['id'] for row in mixed['releases']])
        self.assertIn('latest selected Jira/GitHub', mixed['release_reason'])
        github_sync.status = 'completed'; self.db.commit()
        marker = self.db.get(SourceRecord, 'ado-release-marker')
        marker.payload = {**marker.payload, 'inventory_complete': False, 'status': 'partial'}
        self.db.commit()
        incomplete = _metric_value(self.db, project, 'Release Timeline', _live_source_rows(self.db, 'p'))
        self.assertEqual('N/A', incomplete['metric']['value'])
        self.assertIn('Azure DevOps releases are unavailable', incomplete['description'])
        current = self.client.get(self.path).json()
        self.assertNotIn('ado-release', [row['id'] for row in current['releases']])
        self.assertFalse(current['links'][0]['current'])
        self.assertIn('Azure DevOps releases are unavailable', current['release_reason'])
        self.assertEqual(409, self.client.post(self.path, json={**payload, 'request_id': str(uuid4())}).status_code)
