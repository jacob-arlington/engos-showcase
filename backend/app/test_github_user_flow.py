"""Database-backed GitHub personal identity flow with mocked GitHub transport."""
import base64
import hashlib
import runpy
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.auth import current_principal
from app.database import Base, get_db
from app.integration_api import router
from app.models import (AuditEvent, GitHubUserIdentity, IntegrationConnection, IntegrationOAuthAttempt,
                        Project, User, Workspace, WorkspaceMembership)
from app.schemas import Principal


class GitHubUserFlowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        names = ('users', 'workspaces', 'workspace_memberships', 'projects', 'audit_events',
                 'integration_connections', 'integration_oauth_attempts', 'github_user_identities')
        Base.metadata.create_all(self.engine, tables=[Base.metadata.tables[name] for name in names])
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.addCleanup(self.engine.dispose)
        with self.sessions() as db:
            db.add_all([User(id='u', subject='test:user', display_name='Test', role='Developer'),
                        Workspace(id='w', name='Test', slug='test')])
            db.flush()
            db.add_all([Project(id='p', workspace_id='w', name='Test', slug='test'),
                        WorkspaceMembership(id='m', workspace_id='w', user_id='u', role='Developer')])
            db.flush()
            db.add(IntegrationConnection(id='c', workspace_id='w', project_id='p', created_by='u',
                            provider='github', external_account_id='123', external_account_name='Test GitHub',
                            auth_type='github_app', credential_ciphertext='installation-credential', status='connected'))
            db.commit()
        app = FastAPI()
        app.include_router(router)
        def test_db():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = test_db
        app.dependency_overrides[current_principal] = lambda: Principal(subject='test:user', display_name='Test', role='Developer')
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)
        for target, value in (
            ('app.credential_vault.INTEGRATION_ENCRYPTION_KEY', Fernet.generate_key().decode()),
            ('app.integration_api.FRONTEND_PUBLIC_URL', 'https://engos.example'),
        ):
            active = patch(target, value); active.start(); self.addCleanup(active.stop)
        credentials = patch('app.integration_api.effective_group_values', return_value={'user_client_id':'client123', 'user_client_secret':'secret-value'})
        credentials.start(); self.addCleanup(credentials.stop)

    def start(self):
        response = self.client.post('/api/integrations/c/github-user-oauth/start', json={'return_hash':'#/dashboard/test'})
        self.assertEqual(200, response.status_code, response.text)
        query = parse_qs(urlsplit(response.json()['authorization_url']).query)
        return query['state'][0], query['code_challenge'][0]

    def test_real_exchange_and_identity_lifecycle(self):
        state, challenge = self.start()
        def provider(request):
            if request.url.host == 'github.com':
                fields = parse_qs(request.content.decode())
                digest = hashlib.sha256(fields['code_verifier'][0].encode()).digest()
                self.assertEqual(challenge, base64.urlsafe_b64encode(digest).rstrip(b'=').decode())
                return httpx.Response(200, json={'access_token':'user_test_token', 'token_type':'bearer'})
            self.assertEqual('Bearer user_test_token', request.headers['authorization'])
            if request.url.path == '/user': return httpx.Response(200, json={'id':42})
            if request.url.path.endswith('/repositories'): return httpx.Response(200, json={'repositories':[{'id':55}]})
            return httpx.Response(200, json={'installations':[{'id':123}]})
        with patch('app.github_user_oauth._client', side_effect=lambda: httpx.Client(transport=httpx.MockTransport(provider))):
            result = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
        self.assertIn('integration_oauth_status=connected', result.headers['location'])
        self.assertNotIn('provider-code', result.headers['location'])
        listing = self.client.get('/api/projects/p/github-user-identities').json()
        self.assertEqual(True, listing['connections'][0]['verified'])
        self.assertNotIn('user_test_token', str(listing))
        with self.sessions() as db:
            identity = db.scalar(select(GitHubUserIdentity))
            attempt = db.scalar(select(IntegrationOAuthAttempt))
            self.assertEqual(hashlib.sha256(b'github-user:42').hexdigest(), identity.provider_identity_hash)
            self.assertEqual(['55'], identity.authorized_repository_ids)
            self.assertIsNone(attempt.code_verifier_ciphertext)
            self.assertNotIn('user_test_token', str(attempt.context_json))
            self.assertNotIn('secret-value', str([event.details for event in db.scalars(select(AuditEvent)).all()]))
        replay = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
        self.assertIn('state_used', replay.headers['location'])
        self.assertEqual(200, self.client.delete('/api/integrations/c/github-user-identity').status_code)
        self.assertFalse(self.client.get('/api/projects/p/github-user-identities').json()['connections'][0]['verified'])

    def test_denial_invalid_state_and_cancelled_pending_flow(self):
        self.assertIn('invalid_state', self.client.get('/api/integrations/github-user-oauth/callback', params={'state':'unknown'}).headers['location'])
        state, _ = self.start()
        denied = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'error':'access_denied'})
        self.assertIn('integration_oauth_status=cancelled', denied.headers['location'])
        state, _ = self.start()
        self.client.delete('/api/integrations/c/github-user-identity')
        result = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
        self.assertIn('state_used', result.headers['location'])
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(GitHubUserIdentity)))

    def test_expired_state_is_rejected_and_verifier_is_cleared(self):
        state, _ = self.start()
        with self.sessions() as db:
            attempt = db.scalar(select(IntegrationOAuthAttempt))
            attempt.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        with patch('app.integration_api.exchange_user_code') as exchange:
            result = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
        self.assertIn('expired', result.headers['location'])
        exchange.assert_not_called()
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(IntegrationOAuthAttempt)).code_verifier_ciphertext)

    def test_switch_accounts_and_provider_failure_preserve_existing_identity(self):
        def handler_for(user_id, allowed=True):
            def provider(request):
                if request.url.host == 'github.com': return httpx.Response(200, json={'access_token':'user_test_token', 'token_type':'bearer'})
                if request.url.path == '/user': return httpx.Response(200, json={'id':user_id})
                if request.url.path.endswith('/repositories'): return httpx.Response(200, json={'repositories':[{'id':55}]})
                return httpx.Response(200, json={'installations':[{'id':123}] if allowed else []})
            return provider
        for user_id, allowed, expected in ((42, True, 'connected'), (77, False, 'error'), (77, True, 'connected')):
            state, _ = self.start()
            with patch('app.github_user_oauth._client', side_effect=lambda: httpx.Client(transport=httpx.MockTransport(handler_for(user_id, allowed)))):
                result = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
            self.assertIn(f'integration_oauth_status={expected}', result.headers['location'])
            with self.sessions() as db:
                identity = db.scalar(select(GitHubUserIdentity))
                expected_id = 77 if user_id == 77 and allowed else 42
                self.assertEqual(hashlib.sha256(f'github-user:{expected_id}'.encode()).hexdigest(), identity.provider_identity_hash)

    def test_lost_membership_and_changed_installation_prevent_linking(self):
        for changed in ('membership', 'installation'):
            state, _ = self.start()
            def changed_during_provider_read(token, installation_id):
                with self.sessions() as db:
                    if changed == 'membership':
                        db.delete(db.get(WorkspaceMembership, 'm'))
                    else:
                        db.get(IntegrationConnection, 'c').external_account_id = '456'
                    db.commit()
                return 42, ['55']
            with patch('app.integration_api.exchange_user_code', return_value='user_test_token'), \
                    patch('app.integration_api.verify_user_installation', side_effect=changed_during_provider_read):
                result = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
            self.assertIn('workspace_access_changed', result.headers['location'])
            with self.sessions() as db:
                self.assertIsNone(db.scalar(select(GitHubUserIdentity)))
                if changed == 'membership':
                    db.add(WorkspaceMembership(id='m', workspace_id='w', user_id='u', role='Developer'))
                else:
                    db.get(IntegrationConnection, 'c').external_account_id = '123'
                db.commit()

    def test_cancellation_during_provider_check_does_not_restore_link(self):
        state, _ = self.start()
        def cancel_during_provider_read(token, installation_id):
            self.assertEqual(200, self.client.delete('/api/integrations/c/github-user-identity').status_code)
            return 42, ['55']
        with patch('app.integration_api.exchange_user_code', return_value='user_test_token'), \
                patch('app.integration_api.verify_user_installation', side_effect=cancel_during_provider_read):
            result = self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
        self.assertIn('integration_oauth_status=cancelled', result.headers['location'])
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(GitHubUserIdentity)))

    def test_another_workspace_member_can_link_but_cannot_claim_same_github_identity(self):
        def complete(user_id):
            state, _ = self.start()
            with patch('app.integration_api.exchange_user_code', return_value='user_test_token'), \
                    patch('app.integration_api.verify_user_installation', return_value=(user_id, ['55'])):
                return self.client.get('/api/integrations/github-user-oauth/callback', params={'state':state, 'code':'provider-code'})
        self.assertIn('integration_oauth_status=connected', complete(42).headers['location'])
        with self.sessions() as db:
            db.add(User(id='other', subject='test:other', display_name='Other', role='Developer'))
            db.add(WorkspaceMembership(id='other-member', workspace_id='w', user_id='other', role='Developer'))
            db.commit()
        self.client.app.dependency_overrides[current_principal] = lambda: Principal(subject='test:other', display_name='Other', role='Developer')
        self.assertFalse(self.client.get('/api/projects/p/github-user-identities').json()['connections'][0]['verified'])
        self.assertIn('identity_already_linked', complete(42).headers['location'])
        self.assertIn('integration_oauth_status=connected', complete(77).headers['location'])
        with self.sessions() as db:
            identities = db.scalars(select(GitHubUserIdentity)).all()
            self.assertEqual({'u', 'other'}, {identity.user_id for identity in identities})
        self.client.delete('/api/integrations/c/github-user-identity')
        with self.sessions() as db:
            self.assertEqual(['u'], [identity.user_id for identity in db.scalars(select(GitHubUserIdentity)).all()])

    def test_migration_preserves_existing_identity_on_downgrade(self):
        migration = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'migrations' / 'versions' / '0053_github_user_identities.py'))
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        with engine.begin() as connection:
            connection.exec_driver_sql('CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)')
            connection.exec_driver_sql('CREATE TABLE integration_connections (id VARCHAR(36) PRIMARY KEY)')
            with Operations.context(MigrationContext.configure(connection)):
                migration['upgrade']()
                connection.exec_driver_sql("INSERT INTO github_user_identities (id, connection_id, user_id, provider_identity_hash, authorized_repository_ids, verified_at) VALUES ('i', 'c', 'u', '" + 'a' * 64 + "', '[]', '2026-01-01')")
                with self.assertRaises(RuntimeError):
                    migration['downgrade']()
                connection.exec_driver_sql('DELETE FROM github_user_identities')
                migration['downgrade']()


if __name__ == '__main__':
    unittest.main()
