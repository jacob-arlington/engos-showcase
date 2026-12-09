"""Real signed identity tokens through the browser callback, session and invitation APIs."""
import hashlib
import json
import time
import unittest
from http.cookies import SimpleCookie
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from redis import RedisError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import auth, browser_auth, browser_auth_api
from app.database import Base, get_db
from app.models import User, Workspace, WorkspaceInvitation, WorkspaceMembership, Project
from app.integration_api import get_live_card_metrics
from app.workspace_admin_api import router as invitations


class MemoryCache:
    def __init__(self):
        self.data = {}
    def set(self, key, value, ex):
        self.data[key] = value
    def get(self, key):
        return self.data.get(key)
    def getdel(self, key):
        return self.data.pop(key, None)
    def delete(self, key):
        self.data.pop(key, None)


class BrowserSignInTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cls.signing_key.public_key()))
        cls.jwk.update(kid='browser-fixture-key', alg='RS256', use='sig')

    def setUp(self):
        self.cache = MemoryCache()
        cache = patch.object(browser_auth, 'cache', return_value=self.cache)
        cache.start(); self.addCleanup(cache.stop)
        jwks = patch.object(auth, '_jwks', return_value={'keys': [self.jwk]})
        jwks.start(); self.addCleanup(jwks.stop)
        provider = patch.object(browser_auth_api.httpx, 'post')
        self.provider = provider.start(); self.addCleanup(provider.stop)
        engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(engine, expire_on_commit=False)
        app = FastAPI()
        app.include_router(browser_auth_api.router)
        app.include_router(invitations)
        app.add_api_route('/api/cards/live', get_live_card_metrics, methods=['POST'])
        def database():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = database
        @app.api_route('/api/probe', methods=['GET', 'POST'])
        def probe(principal=Depends(auth.current_principal)):
            return principal.model_dump()
        self.client = TestClient(app, base_url='https://engos.projectdemo.space', follow_redirects=False)
        self.addCleanup(self.client.close)
        self.origin = {'Origin': 'https://engos.projectdemo.space'}

    def start(self):
        response = self.client.get('/api/auth/login', params={'return_to': '#/insights/test'})
        self.assertEqual(303, response.status_code)
        self.assertIn('no-store', response.headers['cache-control'])
        return parse_qs(urlsplit(response.headers['location']).query)

    def finish(self, request=None, **claims):
        query = request or self.start()
        payload = {'sub': 'recipient', 'iss': auth.OIDC_ISSUER_URL, 'aud': browser_auth_api.OIDC_BROWSER_CLIENT_ID,
            'exp': int(time.time()) + 300, 'nonce': query['nonce'][0], 'name': 'Test Recipient',
            'email': 'recipient@example.invalid', 'email_verified': True, **claims}
        token = jwt.encode(payload, self.signing_key, algorithm='RS256', headers={'kid': 'browser-fixture-key'})
        self.provider.return_value = httpx.Response(200, request=httpx.Request('POST', browser_auth_api.OIDC_TOKEN_URL),
            json={'id_token': token, 'access_token': 'fixture-access-never-retained', 'refresh_token': 'fixture-refresh-never-retained'})
        response = self.client.get('/api/auth/callback', params={'state': query['state'][0], 'code': 'fixture-one-time-code'})
        return response, query

    def test_pkce_nonce_cookie_binding_private_session_and_no_provider_token_storage(self):
        response, query = self.finish()
        self.assertEqual('https://engos.projectdemo.space/#/insights/test', response.headers['location'])
        self.assertEqual('S256', query['code_challenge_method'][0])
        cookie = response.headers['set-cookie']
        for flag in ('HttpOnly', 'Secure', 'SameSite=lax', 'Path=/api'):
            self.assertIn(flag, cookie)
        retained = repr(self.cache.data)
        for secret in ('fixture-access-never-retained', 'fixture-refresh-never-retained', 'fixture-one-time-code', 'id_token'):
            self.assertNotIn(secret, retained)
            self.assertNotIn(secret, response.text)
        data = self.provider.call_args.kwargs['data']
        challenge = __import__('base64').urlsafe_b64encode(hashlib.sha256(data['code_verifier'].encode()).digest()).decode().rstrip('=')
        self.assertEqual(query['code_challenge'][0], challenge)
        metadata = self.client.get('/api/auth/session')
        self.assertEqual(True, metadata.json()['authenticated'])
        self.assertEqual('recipient', metadata.json()['user']['subject'])
        self.assertEqual(True, metadata.json()['user']['email_verified'])
        self.assertIn('no-store', metadata.headers['cache-control'])

    def test_wrong_state_binding_denial_and_replay_never_create_a_new_session(self):
        query = self.start()
        denied = self.client.get('/api/auth/callback', params={'state': query['state'][0], 'error': 'access_denied'})
        self.assertIn('signin-failed', denied.headers['location'])
        self.provider.assert_not_called()
        self.assertEqual({}, self.cache.data)
        query = self.start()
        self.client.cookies.clear()
        wrong, _ = self.finish(query)
        self.assertIn('signin-failed', wrong.headers['location'])
        self.provider.assert_not_called()
        self.cache.data.clear()
        _, query = self.finish()
        calls = self.provider.call_count
        replay, _ = self.finish(query)
        self.assertIn('signin-failed', replay.headers['location'])
        self.assertEqual(calls, self.provider.call_count)
        self.assertEqual(1, len(self.cache.data))

    def test_wrong_audience_nonce_azp_and_expiration_fail_closed(self):
        for claims in ({'aud': 'foreign-client'}, {'nonce': 'wrong'}, {'azp': 'foreign-client'},
                       {'aud': ['engos-web', 'foreign-client']}, {'exp': int(time.time()) - 1}):
            with self.subTest(claims=claims):
                self.client.cookies.clear(); self.cache.data.clear()
                response, _ = self.finish(**claims)
                self.assertIn('signin-failed', response.headers['location'])
                self.assertFalse(any(':session:' in key for key in self.cache.data))

    def test_session_cookie_overrides_dev_persona_and_csrf_blocks_foreign_or_missing_origins(self):
        self.finish()
        identity = self.client.get('/api/probe', headers={'X-Dev-User': 'Fake Admin', 'X-Dev-Role': 'Admin'})
        self.assertEqual('recipient', identity.json()['subject'])
        for headers in ({}, {'Origin': 'https://attacker.invalid'}, {**self.origin, 'Sec-Fetch-Site': 'cross-site'}):
            self.assertEqual(403, self.client.post('/api/probe', headers=headers).status_code)
            self.assertEqual(403, self.client.post('/api/auth/logout', headers=headers).status_code)
        self.assertEqual(200, self.client.post('/api/probe', headers=self.origin).status_code)
        self.assertEqual(401, self.client.get('/api/probe', headers={'Authorization': 'Bearer invalid',
            'X-Dev-User': 'Fake Admin', 'X-Dev-Role': 'Admin'}).status_code)

    def test_logout_invalidates_server_session_and_expiry_does_not_fall_back_to_dev(self):
        self.finish()
        result = self.client.post('/api/auth/logout', headers=self.origin)
        self.assertEqual(True, result.json()['provider_session_retained'])
        self.assertEqual({}, self.cache.data)
        self.assertFalse(self.client.get('/api/auth/session').json()['authenticated'])
        self.finish()
        for key, raw in self.cache.data.items():
            data = json.loads(raw); data['expires_at'] = time.time() - 1; self.cache.data[key] = json.dumps(data)
        self.assertEqual(401, self.client.get('/api/probe', headers={'X-Dev-User': 'Fake', 'X-Dev-Role': 'Admin'}).status_code)
        expired = self.client.get('/api/auth/session')
        self.assertTrue(expired.json()['session_expired'])
        self.assertIn('Max-Age=0', expired.headers['set-cookie'])

    def sessions_ttl(self):
        return [json.loads(raw)['expires_at'] - time.time() for name, raw in self.cache.data.items() if ':session:' in name]

    def test_default_session_is_short_and_bound_to_the_id_token(self):
        response, _ = self.finish(exp=int(time.time()) + 3600)
        [remaining] = self.sessions_ttl()
        self.assertLessEqual(remaining, 900)
        self.assertIn('Max-Age=900', response.headers['set-cookie'])
        metadata = self.client.get('/api/auth/session')
        self.assertNotIn('set-cookie', metadata.headers)

    def test_extended_dev_session_outlives_id_token_and_slides_on_use(self):
        month = 30 * 24 * 3600
        with patch.object(browser_auth, 'BROWSER_SESSION_EXTENDED', True), \
                patch.object(browser_auth, 'BROWSER_SESSION_TTL_SECONDS', month):
            response, _ = self.finish()  # ID token lives for only 300 seconds.
            [remaining] = self.sessions_ttl()
            self.assertGreater(remaining, month - 60)
            self.assertIn(f'Max-Age={month}', response.headers['set-cookie'])
            for name, raw in self.cache.data.items():
                if ':session:' in name:
                    data = json.loads(raw); data['expires_at'] = time.time() + 7200; self.cache.data[name] = json.dumps(data)
            metadata = self.client.get('/api/auth/session')
            self.assertTrue(metadata.json()['authenticated'])
            self.assertIn(f'Max-Age={month}', metadata.headers['set-cookie'])
            [remaining] = self.sessions_ttl()
            self.assertGreater(remaining, month - 60)
            self.assertNotIn('fixture-refresh-never-retained', repr(self.cache.data))
            for name, raw in self.cache.data.items():
                data = json.loads(raw); data['expires_at'] = time.time() - 1; self.cache.data[name] = json.dumps(data)
            self.assertTrue(self.client.get('/api/auth/session').json()['session_expired'])
        with patch.object(browser_auth, 'BROWSER_SESSION_EXTENDED', True):
            expired, _ = self.finish(exp=int(time.time()) - 1)
            self.assertIn('signin-failed', expired.headers['location'])

    def test_provider_and_cache_errors_do_not_leak_or_fall_back(self):
        query = self.start()
        self.provider.side_effect = httpx.ConnectError('sensitive-fixture-provider-diagnostic')
        response = self.client.get('/api/auth/callback', params={'state': query['state'][0], 'code': 'fixture-code'})
        self.assertIn('signin-failed', response.headers['location'])
        self.assertNotIn('sensitive-fixture', response.text)
        with patch.object(browser_auth, 'cache', side_effect=RedisError('secret redis diagnostic')):
            failed = self.client.get('/api/auth/login')
        self.assertEqual(503, failed.status_code)
        self.assertIn('no-store', failed.headers['cache-control'])
        self.assertNotIn('secret redis', failed.text)

    def test_return_paths_cannot_redirect_off_site(self):
        for path in ('https://attacker.invalid', '//attacker.invalid', '#/\r\nwrong', '#/\\wrong', '#/\twrong', '#/\x00wrong', '#/😀'):
            response = self.client.get('/api/auth/login', params={'return_to': path})
            self.assertEqual(422, response.status_code)
            self.assertIn('no-store', response.headers['cache-control'])

    def test_popup_reauthentication_uses_bound_callback_and_rotates_only_short_session(self):
        self.finish()
        previous = self.client.cookies.get(browser_auth.SESSION_COOKIE)
        nonce = 'fixture-renewal-window-12345678'
        response = self.client.get('/api/auth/login', params={'return_to': '#/insights/test', 'popup_nonce': nonce})
        query = parse_qs(urlsplit(response.headers['location']).query)
        completed, _ = self.finish(query)
        target = urlsplit(completed.headers['location'])
        self.assertEqual('/api/auth/complete', target.path)
        self.assertEqual({'nonce': [nonce], 'status': ['complete']}, parse_qs(target.fragment))
        self.assertNotIn(browser_auth.key('session', previous), self.cache.data)
        sessions = [json.loads(raw) for name, raw in self.cache.data.items() if ':session:' in name]
        self.assertEqual(1, len(sessions))
        self.assertLessEqual(sessions[0]['expires_at'] - time.time(), 300)
        self.assertNotIn('refresh', repr(sessions))
        self.assertNotIn('access_token', repr(sessions))
        cookie = next(value for value in completed.headers.get_list('set-cookie') if value.startswith(browser_auth.SESSION_COOKIE + '='))
        age = int(SimpleCookie(cookie)[browser_auth.SESSION_COOKIE]['max-age'])
        self.assertGreater(age, 0)
        self.assertLessEqual(age, 300)

    def test_popup_denial_returns_only_bound_completion_metadata_and_wrong_binding_does_not(self):
        nonce = 'fixture-renewal-window-12345678'
        def start_popup():
            response = self.client.get('/api/auth/login', params={'popup_nonce': nonce})
            return parse_qs(urlsplit(response.headers['location']).query)
        query = start_popup()
        denied = self.client.get('/api/auth/callback', params={'state': query['state'][0], 'error': 'private-provider-error'})
        self.assertEqual('/api/auth/complete', urlsplit(denied.headers['location']).path)
        self.assertEqual(['error'], parse_qs(urlsplit(denied.headers['location']).fragment)['status'])
        self.assertNotIn('private-provider-error', repr(denied.headers))
        self.provider.assert_not_called()
        query = start_popup(); self.client.cookies.clear()
        invalid, _ = self.finish(query)
        self.assertIn('signin-failed', invalid.headers['location'])
        self.assertNotIn(nonce, repr(invalid.headers))
        self.assertFalse(any(':session:' in name for name in self.cache.data))

    def test_popup_nonce_is_bounded_and_cannot_be_a_redirect_or_script(self):
        for nonce in ('short', '../other', 'https://attacker.invalid', '<script>1234567890</script>', 'a' * 81):
            with self.subTest(nonce=nonce):
                response = self.client.get('/api/auth/login', params={'popup_nonce': nonce})
                self.assertEqual(422, response.status_code)
                self.assertIn('no-store', response.headers['cache-control'])
        self.assertEqual({}, self.cache.data)

    def popup_attempt(self, label):
        nonce = f'concurrent-{label}-window-12345678'
        response = self.client.get('/api/auth/login', params={'popup_nonce': nonce})
        self.assertEqual(303, response.status_code)
        return parse_qs(urlsplit(response.headers['location']).query), nonce

    def test_concurrent_popup_callbacks_complete_in_creation_order(self):
        first, first_nonce = self.popup_attempt('first')
        second, second_nonce = self.popup_attempt('second')
        for query, nonce in [(first, first_nonce), (second, second_nonce)]:
            completed, _ = self.finish(query)
            self.assertEqual({'nonce': [nonce], 'status': ['complete']}, parse_qs(urlsplit(completed.headers['location']).fragment))
        self.assertEqual(2, self.provider.call_count)
        self.assertEqual('recipient', self.client.get('/api/probe').json()['subject'])

    def test_concurrent_popup_callbacks_complete_in_reverse_order(self):
        first, first_nonce = self.popup_attempt('first')
        second, second_nonce = self.popup_attempt('second')
        for query, nonce in [(second, second_nonce), (first, first_nonce)]:
            completed, _ = self.finish(query)
            self.assertEqual({'nonce': [nonce], 'status': ['complete']}, parse_qs(urlsplit(completed.headers['location']).fragment))
        self.assertEqual(2, self.provider.call_count)

    def test_concurrent_popup_denial_clears_only_its_own_binding(self):
        first, first_nonce = self.popup_attempt('first')
        second, second_nonce = self.popup_attempt('second')
        denied = self.client.get('/api/auth/callback', params={'state': first['state'][0], 'error': 'access_denied'})
        self.assertEqual({'nonce': [first_nonce], 'status': ['error']}, parse_qs(urlsplit(denied.headers['location']).fragment))
        self.provider.assert_not_called()
        completed, _ = self.finish(second)
        self.assertEqual({'nonce': [second_nonce], 'status': ['complete']}, parse_qs(urlsplit(completed.headers['location']).fragment))

    def test_unknown_callback_state_does_not_delete_pending_binding_cookies(self):
        first, nonce = self.popup_attempt('first')
        bindings = dict(self.client.cookies)
        for state in ('short', 'x' * 43):
            response = self.client.get('/api/auth/callback', params={'state': state, 'code': 'fixture-code'})
            self.assertIn('signin-failed', response.headers['location'])
            self.assertEqual(bindings, dict(self.client.cookies))
        completed, _ = self.finish(first)
        self.assertEqual([nonce], parse_qs(urlsplit(completed.headers['location']).fragment)['nonce'])

    def test_wrong_attempt_binding_cannot_authenticate_or_clear_another_popup(self):
        first, _ = self.popup_attempt('first')
        second, second_nonce = self.popup_attempt('second')
        cookie_name = browser_auth.LOGIN_COOKIE + '_' + hashlib.sha256(first['state'][0].encode()).hexdigest()
        self.client.cookies.set(cookie_name, 'x' * 43, domain='engos.projectdemo.space', path='/api/auth')
        rejected, _ = self.finish(first)
        self.assertIn('signin-failed', rejected.headers['location'])
        self.provider.assert_not_called()
        completed, _ = self.finish(second)
        self.assertEqual([second_nonce], parse_qs(urlsplit(completed.headers['location']).fragment)['nonce'])

    def test_pending_popup_cookies_are_bounded_and_a_completed_attempt_frees_a_slot(self):
        pending = [self.popup_attempt(str(index))[0] for index in range(8)]
        rejected = self.client.get('/api/auth/login', params={'popup_nonce': 'concurrent-ninth-window-12345678'})
        self.assertEqual(429, rejected.status_code)
        self.assertIn('no-store', rejected.headers['cache-control'])
        self.assertEqual(8, len([name for name in self.cache.data if ':login:' in name]))
        self.finish(pending[0])
        self.popup_attempt('replacement')
        self.assertEqual(8, len([name for name in self.client.cookies if name.startswith(browser_auth.LOGIN_COOKIE + '_')]))

    def test_per_attempt_binding_cookie_is_short_lived_private_and_host_only(self):
        response = self.client.get('/api/auth/login')
        cookies = SimpleCookie(response.headers['set-cookie'])
        self.assertEqual(1, len(cookies))
        name = next(iter(cookies))
        self.assertRegex(name, '^' + browser_auth.LOGIN_COOKIE + r'_[a-f0-9]{64}$')
        cookie = cookies[name]
        self.assertEqual('300', cookie['max-age'])
        self.assertEqual('/api/auth', cookie['path'])
        self.assertTrue(cookie['secure'] and cookie['httponly'])
        self.assertEqual('lax', cookie['samesite'])
        self.assertFalse(cookie['domain'])

    def test_matching_legacy_inflight_cookie_and_new_popup_can_both_complete(self):
        first, first_nonce = self.popup_attempt('legacy')
        cookie_name = next(iter(self.client.cookies))
        binding = self.client.cookies.get(cookie_name)
        self.client.cookies.clear()
        self.client.cookies.set(browser_auth.LOGIN_COOKIE, binding, domain='engos.projectdemo.space', path='/api/auth')
        second, second_nonce = self.popup_attempt('new')
        for query, nonce in [(first, first_nonce), (second, second_nonce)]:
            completed, _ = self.finish(query)
            self.assertEqual([nonce], parse_qs(urlsplit(completed.headers['location']).fragment)['nonce'])
        self.assertNotIn(browser_auth.LOGIN_COOKIE, self.client.cookies)

    def test_concurrent_different_accounts_use_only_the_last_verified_session(self):
        first, _ = self.popup_attempt('first')
        second, _ = self.popup_attempt('second')
        self.finish(first, sub='account-first')
        self.assertEqual('account-first', self.client.get('/api/probe').json()['subject'])
        self.finish(second, sub='account-second')
        self.assertEqual('account-second', self.client.get('/api/probe').json()['subject'])

    def test_completion_document_contains_no_identity_and_has_private_restrictive_headers(self):
        response = self.client.get('/api/auth/complete')
        self.assertEqual(200, response.status_code)
        self.assertIn('no-store', response.headers['cache-control'])
        self.assertEqual('no-referrer', response.headers['referrer-policy'])
        self.assertEqual('DENY', response.headers['x-frame-options'])
        self.assertIn("default-src 'none'", response.headers['content-security-policy'])
        self.assertIn("script-src 'self'", response.headers['content-security-policy'])
        self.assertIn('/session-complete.js?v=1', response.text)
        self.assertNotIn('recipient', response.text)
        self.assertNotIn('Set-Cookie', response.headers)

    def test_authorization_revision_is_stable_but_changes_when_same_persona_loses_workspace_access(self):
        with self.sessions() as db:
            db.add(User(id='recipient', subject='recipient', display_name='Recipient', role='Stakeholder'))
            db.add_all([Workspace(id='first', name='First private workspace', slug='first'),
                        Workspace(id='second', name='Second private workspace', slug='second')])
            db.flush()
            db.add_all([WorkspaceMembership(user_id='recipient', workspace_id='first', role='Release Manager'),
                        WorkspaceMembership(user_id='recipient', workspace_id='second', role='Release Manager')])
            db.commit()
        self.finish()
        first = self.client.get('/api/auth/session').json()
        self.assertRegex(first['authorization_revision'], r'^[a-f0-9]{64}$')
        self.assertEqual(first, self.client.get('/api/auth/session').json())
        self.assertNotIn('workspace', json.dumps(first))
        with self.sessions() as db:
            db.delete(db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.workspace_id == 'second')))
            db.commit()
        second = self.client.get('/api/auth/session').json()
        self.assertEqual(first['user']['role'], second['user']['role'])
        self.assertNotEqual(first['authorization_revision'], second['authorization_revision'])

    def test_reauthentication_rotates_session_and_inactive_users_do_not_restore_ui(self):
        self.finish()
        previous = self.client.cookies.get(browser_auth.SESSION_COOKIE)
        self.finish()
        self.assertNotEqual(previous, self.client.cookies.get(browser_auth.SESSION_COOKIE))
        self.assertNotIn(browser_auth.key('session', previous), self.cache.data)
        self.assertEqual(1, len(self.cache.data))
        with self.sessions() as db:
            db.add(User(subject='recipient', display_name='Inactive test account', role='Developer', is_active=False))
            db.commit()
        self.assertEqual(403, self.client.get('/api/auth/session').status_code)
        self.assertEqual(403, self.client.get('/api/probe').status_code)
        self.client.cookies.clear()
        bearer = jwt.encode({'sub': 'recipient', 'iss': auth.OIDC_ISSUER_URL, 'aud': auth.OIDC_AUDIENCE,
            'exp': int(time.time()) + 300}, self.signing_key, algorithm='RS256', headers={'kid': 'browser-fixture-key'})
        self.assertEqual(403, self.client.get('/api/probe', headers={'Authorization': 'Bearer ' + bearer}).status_code)
        with self.sessions() as db:
            db.add(User(subject='dev:inactive', display_name='Inactive development identity', role='Admin', is_active=False))
            db.commit()
        with patch.object(auth, 'DEV_AUTH_ENABLED', True):
            self.assertEqual(403, self.client.get('/api/probe', headers={'X-Dev-User': 'Inactive', 'X-Dev-Role': 'Admin'}).status_code)

    def test_signed_verified_recipient_can_review_accept_once_and_get_membership_persona(self):
        with self.sessions() as db:
            db.add_all([User(id='operator', subject='operator', display_name='Operator', role='Admin'),
                Workspace(id='w', name='Invited workspace', slug='invited')])
            db.flush()
            db.add(WorkspaceInvitation(id='invite', workspace_id='w', email='recipient@example.invalid', role='Developer',
                token_hash=hashlib.sha256(b'fixture-private-invitation-code').hexdigest(), status='pending',
                created_by='operator', expires_at=datetime.now(timezone.utc)+timedelta(days=1)))
            db.commit()
        self.finish(email_verified=False)
        payload = {'token': 'fixture-private-invitation-code'}
        self.assertEqual(403, self.client.post('/api/invitations/accept', json=payload, headers=self.origin).status_code)
        self.finish(email_verified=True)
        preview = self.client.post('/api/invitations/preview', json=payload, headers=self.origin)
        self.assertEqual('w', preview.json()['workspace']['id'])
        accepted = self.client.post('/api/invitations/accept', json=payload, headers=self.origin)
        self.assertEqual(200, accepted.status_code)
        self.assertEqual(410, self.client.post('/api/invitations/accept', json=payload, headers=self.origin).status_code)
        self.assertEqual('Developer', self.client.get('/api/auth/session').json()['user']['role'])
        with self.sessions() as db:
            self.assertEqual(1, len(list(db.scalars(select(WorkspaceMembership)))))
        # A refreshed UI and its authenticated API requests must see the same
        # membership-derived persona, not the original default token role.
        self.assertEqual('Developer', self.client.get('/api/probe').json()['role'])

    def test_browser_membership_role_updates_without_replacing_session_or_platform_grant(self):
        self.finish()
        cookie = self.client.cookies.get(browser_auth.SESSION_COOKIE)
        with self.sessions() as db:
            user = User(id='recipient', subject='recipient', display_name='Recipient', role='Stakeholder')
            db.add_all([user, Workspace(id='w', name='Test', slug='test')])
            db.flush()
            membership = WorkspaceMembership(user_id=user.id, workspace_id='w', role='Release Manager')
            db.add(membership)
            db.add(Project(id='p', workspace_id='w', name='Test', slug='test'))
            db.commit()
        self.assertEqual('Release Manager', self.client.get('/api/auth/session').json()['user']['role'])
        principal = self.client.get('/api/probe').json()
        self.assertEqual('Release Manager', principal['role'])
        self.assertFalse(principal['is_platform_admin'])
        cards = {'project_id':'p', 'workspace_id':'w', 'view':'release',
            'role':'Release Manager', 'card_titles':['Go / No-Go Decision']}
        self.assertEqual(200, self.client.post('/api/cards/live',json=cards,headers=self.origin).status_code)
        self.assertEqual(403, self.client.post('/api/cards/live',json={**cards,'role':'Admin'},headers=self.origin).status_code)
        with self.sessions() as db:
            db.scalar(select(WorkspaceMembership)).role = 'Developer'
            db.commit()
        self.assertEqual('Developer', self.client.get('/api/probe').json()['role'])
        self.assertEqual('Developer', self.client.get('/api/auth/session').json()['user']['role'])
        self.assertEqual(403, self.client.post('/api/cards/live',json=cards,headers=self.origin).status_code)
        self.assertEqual(200, self.client.post('/api/cards/live',json={**cards,'role':'Developer'},headers=self.origin).status_code)
        with self.sessions() as db:
            db.delete(db.scalar(select(WorkspaceMembership)))
            db.commit()
        self.assertEqual('Stakeholder', self.client.get('/api/probe').json()['role'])
        self.assertEqual(404, self.client.post('/api/cards/live',json={**cards,'role':'Stakeholder'},headers=self.origin).status_code)
        self.assertEqual(cookie, self.client.cookies.get(browser_auth.SESSION_COOKIE))

    def test_platform_admin_session_role_matches_live_card_role(self):
        self.finish(realm_access={'roles': ['default-roles-engos', auth.PLATFORM_ADMIN_REALM_ROLE]})
        with self.sessions() as db:
            user = User(id='recipient', subject='recipient', display_name='Recipient', role='Stakeholder')
            db.add_all([user, Workspace(id='w', name='Test', slug='test')])
            db.flush()
            db.add(WorkspaceMembership(user_id=user.id, workspace_id='w', role='Admin'))
            db.add(Project(id='p', workspace_id='w', name='Test', slug='test'))
            db.commit()
        self.assertEqual('Super Admin', self.client.get('/api/auth/session').json()['user']['role'])
        principal = self.client.get('/api/probe').json()
        self.assertEqual('Super Admin', principal['role'])
        self.assertTrue(principal['is_platform_admin'])
        cards = {'project_id': 'p', 'workspace_id': 'w', 'view': 'dashboard',
            'role': 'Super Admin', 'card_titles': ['System Status']}
        self.assertEqual(200, self.client.post('/api/cards/live', json=cards, headers=self.origin).status_code)
        self.assertEqual(403, self.client.post('/api/cards/live', json={**cards, 'role': 'Admin'}, headers=self.origin).status_code)


if __name__ == '__main__':
    unittest.main()
