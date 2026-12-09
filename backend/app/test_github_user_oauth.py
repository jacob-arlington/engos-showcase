import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx

from app.github_app import GitHubAppError
from app.github_user_oauth import exchange_user_code, user_authorization_url, verify_user_installation
from app.provider_oauth import new_pkce_pair


class GitHubUserOAuthTests(unittest.TestCase):
    def client(self, handler):
        return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)

    def test_authorization_uses_pkce_and_account_picker(self):
        verifier, challenge = new_pkce_pair()
        url = user_authorization_url('client123', 'https://engos.example/api/github/user/callback', 's' * 43, challenge)
        parsed = urlsplit(url)
        self.assertEqual(('https', 'github.com', '/login/oauth/authorize'), (parsed.scheme, parsed.netloc, parsed.path))
        query = parse_qs(parsed.query)
        self.assertEqual([challenge], query['code_challenge'])
        self.assertEqual(['S256'], query['code_challenge_method'])
        self.assertEqual(['select_account'], query['prompt'])
        self.assertNotIn(verifier, url)
        self.assertIn('client_id=Iv1.test123', user_authorization_url('Iv1.test123', 'https://engos.example/callback', 's' * 43, challenge))
        for redirect in ('http://engos.example/callback', 'https://evil@engos.example/callback', 'https://engos.example/callback?code=x'):
            with self.assertRaises(GitHubAppError):
                user_authorization_url('client123', redirect, 's' * 43, challenge)

    def test_code_exchange_is_direct_and_errors_do_not_disclose_secrets(self):
        def handler(request):
            self.assertEqual('https://github.com/login/oauth/access_token', str(request.url))
            self.assertEqual('POST', request.method)
            self.assertIn(b'code_verifier=', request.content)
            return httpx.Response(200, json={'access_token': 'user_test_token', 'token_type': 'bearer'})
        with patch('app.github_user_oauth._client', return_value=self.client(handler)):
            self.assertEqual('user_test_token', exchange_user_code('client123', 'secret-value', 'code-value', 'https://engos.example/callback', 'v' * 43))
        for response in (httpx.Response(200, json={'error': 'secret-value'}), httpx.Response(302), httpx.Response(200, text='secret-value')):
            with patch('app.github_user_oauth._client', return_value=self.client(lambda _: response)):
                with self.assertRaises(GitHubAppError) as error:
                    exchange_user_code('client123', 'secret-value', 'code-value', 'https://engos.example/callback', 'v' * 43)
                self.assertNotIn('secret-value', str(error.exception))

    def test_identity_requires_selected_installation_and_complete_pagination(self):
        def handler(request):
            self.assertEqual('Bearer user_test_token', request.headers['authorization'])
            if request.url.path == '/user':
                return httpx.Response(200, json={'id': 42})
            if request.url.path.endswith('/repositories'):
                return httpx.Response(200, json={'repositories': [{'id': 55}]})
            if request.url.params['page'] == '1':
                return httpx.Response(200, json={'installations': [{'id': n} for n in range(1, 101)]})
            return httpx.Response(200, json={'installations': [{'id': 123}]})
        with patch('app.github_user_oauth._client', return_value=self.client(handler)):
            self.assertEqual((42, ['55']), verify_user_installation('user_test_token', '123'))
        with patch('app.github_user_oauth._client', return_value=self.client(handler)):
            with self.assertRaises(GitHubAppError) as error:
                verify_user_installation('user_test_token', '999')
            self.assertEqual('github_user_installation_unavailable', error.exception.code)

    def test_invalid_user_or_installation_list_fails_closed(self):
        for user in ({'id': True}, {'id': -1}, {}):
            with patch('app.github_user_oauth._client', return_value=self.client(lambda _: httpx.Response(200, json=user))):
                with self.assertRaises(GitHubAppError):
                    verify_user_installation('user_test_token', '123')
        def malformed(request):
            return httpx.Response(200, json={'id': 42} if request.url.path == '/user' else {'installations': [{'id': True}]})
        with patch('app.github_user_oauth._client', return_value=self.client(malformed)):
            with self.assertRaises(GitHubAppError):
                verify_user_installation('user_test_token', '123')
        with patch('app.github_user_oauth._client') as client:
            with self.assertRaises(GitHubAppError):
                verify_user_installation('bad\r\ntoken', '123')
            client.assert_not_called()

    def test_installation_lookup_is_bounded(self):
        def handler(request):
            return httpx.Response(200, json={'id': 42} if request.url.path == '/user' else {'installations': [{'id': n} for n in range(1, 101)]})
        with patch('app.github_user_oauth._client', return_value=self.client(handler)):
            with self.assertRaises(GitHubAppError) as error:
                verify_user_installation('user_test_token', '123')
            self.assertEqual('github_user_installation_incomplete', error.exception.code)


if __name__ == '__main__':
    unittest.main()
