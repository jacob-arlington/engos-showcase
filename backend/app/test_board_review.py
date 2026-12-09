"""Read-only board import status, never simulated outbound pushes or raw credentials."""
import unittest
from app import test_refinement_review
from app.models import IntegrationConnection, IntegrationSyncRun, IntegrationResource, User, AuditEvent

class BoardReviewTests(unittest.TestCase):
    setUp=test_refinement_review.RefinementReviewTests.setUp

    def connection(self, identifier='jira', project='p', workspace='w', provider='jira', status='connected'):
        row=IntegrationConnection(id=identifier,workspace_id=workspace,project_id=project,created_by='u',provider=provider,external_account_id='account-'+identifier,external_account_name='Test board account',auth_type='oauth_authorization_code',credential_ciphertext='SECRET',settings={'secret':'PRIVATE SETTINGS'},status=status)
        self.db.add(row);self.db.commit();return row

    def test_real_metadata_and_import_history_without_secret_or_outbound_claims(self):
        self.connection();self.db.add_all([IntegrationResource(connection_id='jira',resource_type='project',external_id='private-resource',name='Selected',selected=True),IntegrationSyncRun(id='sync',connection_id='jira',status='failed',records_seen=4,records_saved=2,error_code='SECRET ERROR',cursor={'token':'SECRET'})]);self.db.commit()
        for section in ['connections','history']:
            response=self.client.get('/api/projects/p/board-review',params={'section':section});self.assertEqual(200,response.status_code,response.text);body=response.json()
            self.assertTrue(body['read_only']);self.assertFalse(body['outbound_enabled']);self.assertEqual(1,body['total']);self.assertNotIn('SECRET',response.text);self.assertNotIn('private-resource',response.text);self.assertNotIn('PRIVATE SETTINGS',response.text)
            row=body['items'][0];self.assertEqual('jira',row['provider'])
            if section=='connections':self.assertEqual(1,row['selected_resources'])
            else:self.assertEqual('failed',row['status']);self.assertEqual(2,row['records_saved']);self.assertTrue(row['has_error']);self.assertNotIn('error_code',row)

    def test_project_workspace_scope_and_non_board_sources(self):
        self.connection();self.connection('ado','p2',provider='azure_devops');self.connection('private','private','foreign-w');self.connection('slack',provider='slack');self.connection('gone',status='disconnected')
        project=self.client.get('/api/projects/p/board-review').json();workspace=self.client.get('/api/workspaces/w/board-review').json()
        self.assertEqual(1,project['total']);self.assertEqual(2,workspace['total']);self.assertIsNone(workspace['project_id']);self.assertNotIn('private',str(workspace));self.assertNotIn('slack',str(workspace));self.assertNotIn('gone',str(workspace))

    def test_gitlab_connection_and_import_are_scoped_and_read_only(self):
        self.connection('gitlab',provider='gitlab_ci')
        self.connection('other-gitlab','private','foreign-w',provider='gitlab_ci')
        self.db.add_all([IntegrationResource(connection_id='gitlab',resource_type='gitlab_project',external_id='project-id',name='Selected',selected=True),
                         IntegrationSyncRun(id='gl-sync',connection_id='gitlab',status='completed',records_seen=7,records_saved=7),
                         IntegrationSyncRun(id='foreign-sync',connection_id='other-gitlab',status='failed')]);self.db.commit()
        for section in ('connections','history'):
            response=self.client.get('/api/projects/p/board-review',params={'section':section})
            self.assertEqual(200,response.status_code,response.text)
            body=response.json();self.assertEqual(1,body['total']);self.assertEqual('gitlab_ci',body['items'][0]['provider'])
            self.assertFalse(body['outbound_enabled']);self.assertNotIn('SECRET',response.text);self.assertNotIn('foreign',response.text)
        self.assertEqual(1,self.client.get('/api/workspaces/w/board-review').json()['total'])

    def test_pages_preserve_totals(self):
        for index in range(53):self.connection(f'board-{index:03}')
        first=self.client.get('/api/projects/p/board-review').json();second=self.client.get('/api/projects/p/board-review',params={'after':first['next_cursor']}).json()
        self.assertEqual(53,first['total']);self.assertEqual(50,len(first['items']));self.assertEqual(3,len(second['items']));self.assertEqual(53,len({r['id'] for r in first['items']+second['items']}))

    def test_missing_board_is_empty_without_fake_connection_or_history(self):
        for section in ['connections','history']:
            body=self.client.get('/api/projects/p/board-review',params={'section':section}).json();self.assertEqual(0,body['total']);self.assertEqual([],body['items']);self.assertFalse(body['outbound_enabled'])

    def test_history_pages_by_saved_time_with_ties_and_rejects_foreign_cursor(self):
        from datetime import datetime, timezone, timedelta
        self.connection();self.connection('foreign-board','private','foreign-w')
        for index in range(53):self.db.add(IntegrationSyncRun(id=f'run-{index:03}',connection_id='jira',status='completed',started_at=datetime(2026,10,1,tzinfo=timezone.utc)+timedelta(days=index//2)))
        self.db.add(IntegrationSyncRun(id='foreign-run',connection_id='foreign-board',status='failed'));self.db.commit()
        first=self.client.get('/api/projects/p/board-review?section=history').json();second=self.client.get('/api/projects/p/board-review',params={'section':'history','after':first['next_cursor']}).json()
        self.assertEqual(53,first['total']);self.assertEqual('run-052',first['items'][0]['id']);self.assertEqual(50,len(first['items']));self.assertEqual(3,len(second['items']));self.assertEqual(53,len({r['id'] for r in first['items']+second['items']}))
        self.assertEqual(422,self.client.get('/api/projects/p/board-review?section=history&after=foreign-run').status_code)

    def test_private_inactive_invalid_and_write_requests_fail_closed(self):
        self.assertEqual(404,self.client.get('/api/projects/private/board-review').status_code);self.assertEqual(404,self.client.get('/api/workspaces/foreign-w/board-review').status_code)
        self.assertEqual(422,self.client.get('/api/projects/p/board-review?section=push').status_code);self.assertEqual(405,self.client.post('/api/projects/p/board-review',json={'push_all':True}).status_code)
        before=self.db.query(AuditEvent).count();self.db.get(User,'u').is_active=False;self.db.commit()
        self.assertEqual(403,self.client.get('/api/projects/p/board-review').status_code);self.assertEqual(403,self.client.get('/api/workspaces/w/board-review').status_code);self.assertEqual(before,self.db.query(AuditEvent).count())
