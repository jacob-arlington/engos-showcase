import unittest
from unittest.mock import patch
import httpx
from app.provider import ProviderError, complete_with_usage


class ProviderReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.config = patch('app.provider.resolve_platform_values', return_value={
            'api_key': 'private-test-key', 'base_url': 'https://opencode.ai/zen/go/v1', 'model': 'deepseek-v4.1-flash'})
        self.config.start()
        self.addCleanup(self.config.stop)
        self.sleep = patch('app.provider.sleep', create=True)
        self.sleep.start()
        self.addCleanup(self.sleep.stop)

    def response(self, status=200, **kwargs):
        return httpx.Response(status, request=httpx.Request('POST', 'https://opencode.ai/zen/go/v1/chat/completions'),
            json=kwargs.pop('json', {'choices': [{'finish_reason': 'stop', 'message': {'content': 'Saved evidence answer'}}]}), **kwargs)

    def call(self, **kwargs):
        return complete_with_usage([{'role': 'user', 'content': 'private-test-prompt'}], session_id='general-test', **kwargs)

    def test_chat_has_bounded_output_and_no_deepseek_default_reasoning(self):
        with patch('app.provider.httpx.post', return_value=self.response()) as post:
            self.call()
        payload = post.call_args.kwargs['json']
        self.assertEqual(4096, payload['max_tokens'])
        self.assertEqual({'type': 'disabled'}, payload['thinking'])
        self.assertLess(post.call_args.kwargs['timeout'].read, 90)

    def test_transient_errors_retry_same_request_once(self):
        for first in [self.response(502), self.response(503), self.response(504), self.response(429), httpx.ReadTimeout('private-error'), httpx.ConnectError('private-error')]:
            with self.subTest(first=type(first).__name__), patch('app.provider.httpx.post', side_effect=[first, self.response()]) as post:
                self.assertEqual('Saved evidence answer', self.call().content)
                self.assertEqual(2, post.call_count)
                self.assertEqual(post.call_args_list[0].kwargs['json'], post.call_args_list[1].kwargs['json'])

    def test_permanent_auth_and_request_errors_are_not_retried(self):
        for status in [400, 401, 403, 404]:
            with patch('app.provider.httpx.post', return_value=self.response(status)) as post:
                with self.assertRaises(ProviderError):
                    self.call()
                self.assertEqual(1, post.call_count)

    def test_exhausted_transient_failure_is_classified_and_secret_free(self):
        with patch('app.provider.httpx.post', side_effect=httpx.ReadTimeout('private-test-key private-test-prompt')), self.assertLogs('app.provider', level='WARNING') as logs:
            with self.assertRaises(ProviderError) as caught:
                self.call()
        self.assertEqual('timeout', caught.exception.category)
        self.assertNotIn('private-test', str(caught.exception) + str(logs.output))

    def test_large_retry_after_is_not_ignored_or_slept(self):
        with patch('app.provider.httpx.post', return_value=self.response(429, headers={'Retry-After': '120'})) as post:
            with self.assertRaises(ProviderError):
                self.call()
            self.assertEqual(1, post.call_count)

    def test_truncated_or_invalid_response_is_not_presented_as_an_answer(self):
        for data in [{'choices': [{'finish_reason': 'length', 'message': {'content': 'partial'}}]}, {'choices': []}]:
            with patch('app.provider.httpx.post', return_value=self.response(json=data)):
                with self.assertRaises(ProviderError):
                    self.call()

    def test_structured_analysis_keeps_existing_reasoning_and_timeout(self):
        with patch('app.provider.httpx.post', return_value=self.response()) as post:
            self.call(json_mode=True)
        payload = post.call_args.kwargs['json']
        self.assertNotIn('thinking', payload)
        self.assertNotIn('max_tokens', payload)
        self.assertEqual({'type': 'json_object'}, payload['response_format'])
        self.assertEqual(90, post.call_args.kwargs['timeout'].read)

    def test_retry_does_not_start_without_sufficient_remaining_budget(self):
        with patch('app.provider.monotonic', side_effect=[0, 0, 80]), patch('app.provider.httpx.post', side_effect=httpx.ReadTimeout('synthetic')) as post:
            with self.assertRaises(ProviderError):
                self.call()
            self.assertEqual(1, post.call_count)

    def test_other_models_do_not_receive_deepseek_specific_options(self):
        with patch('app.provider.resolve_platform_values', return_value={'api_key':'test', 'base_url':'https://example.test/v1', 'model':'other-model'}), patch('app.provider.httpx.post', return_value=self.response()) as post:
            self.call()
        self.assertNotIn('thinking', post.call_args.kwargs['json'])

    def test_groq_gpt_oss_uses_bounded_reasoning_in_both_response_modes(self):
        config = {'api_key': 'test', 'base_url': 'https://api.groq.com/openai/v1', 'model': 'openai/gpt-oss-20b'}
        with patch('app.provider.resolve_platform_values', return_value=config), patch('app.provider.httpx.post', return_value=self.response()) as post:
            for json_mode in (False, True):
                self.call(json_mode=json_mode)
                self.assertEqual('low', post.call_args.kwargs['json']['reasoning_effort'])
                if json_mode:
                    self.assertEqual('hidden', post.call_args.kwargs['json']['reasoning_format'])
                else:
                    self.assertNotIn('reasoning_format', post.call_args.kwargs['json'])
        with patch('app.provider.resolve_platform_values', return_value={**config, 'model': 'another-model'}), patch('app.provider.httpx.post', return_value=self.response()) as post:
            self.call()
            self.assertNotIn('reasoning_effort', post.call_args.kwargs['json'])

    def test_subscription_denial_requires_operator_action_without_retry_or_secret_echo(self):
        response=self.response(403,json={'error':{'code':'Account.Disabled','message':'An active OpenCode Go subscription is required to use Go models.','private':'private-test-key private-test-prompt'}})
        with patch('app.provider.httpx.post',return_value=response) as post,self.assertLogs('app.provider',level='WARNING') as logs:
            with self.assertRaises(ProviderError) as caught:self.call(json_mode=True)
        self.assertEqual('provider_subscription_required',caught.exception.category)
        self.assertIn('platform operator',str(caught.exception));self.assertNotIn('retry',str(caught.exception).lower())
        self.assertNotIn('private-test',str(caught.exception)+str(logs.output));self.assertEqual(1,post.call_count)

    def test_region_denial_never_changes_region_or_echoes_workspace_link(self):
        response=self.response(403,json={'type':'RegionError','message':'The latest version of this model is only available hosted in China and requires explicit opt in: https://opencode.ai/workspace/private-workspace/go'})
        with patch('app.provider.httpx.post',return_value=response) as post:
            with self.assertRaises(ProviderError) as caught:self.call()
        self.assertEqual('provider_region_restricted',caught.exception.category);self.assertNotIn('private-workspace',str(caught.exception));self.assertEqual(1,post.call_count)

    def test_platform_probe_uses_session_header_and_bounded_deepseek_output(self):
        from app.platform_credentials_api import _test_opencode
        with patch('app.platform_credentials_api.httpx.post',return_value=self.response()) as post:
            result=_test_opencode({'api_key':'private-test-key','base_url':'https://opencode.ai/zen/go/v1','model':'deepseek-v4.1-flash'})
        self.assertEqual('verified',result[0]);self.assertTrue(post.call_args.kwargs['headers'].get('x-opencode-session'))
        self.assertEqual({'type':'disabled'},post.call_args.kwargs['json']['thinking']);self.assertLessEqual(post.call_args.kwargs['json']['max_tokens'],128)

    def test_platform_probe_subscription_error_is_actionable_but_not_verified(self):
        from app.platform_credentials_api import _test_opencode
        with patch('app.platform_credentials_api.httpx.post',return_value=self.response(403,json={'error':{'code':'Account.Disabled','message':'An active OpenCode Go subscription is required to use Go models.'}})):
            result=_test_opencode({'api_key':'private-test-key','base_url':'https://opencode.ai/zen/go/v1','model':'deepseek-v4.1-flash'})
        self.assertEqual('failed',result[0]);self.assertIn('platform operator',result[1]);self.assertNotIn('private-test-key',result[1])

    def test_unknown_malformed_oversized_or_foreign_denials_remain_generic(self):
        from app.provider_denials import provider_denial
        bodies=[self.response(403,json={'error':{'message':'subscription private-test-key'}}),self.response(403,content='private-test-key'),self.response(403,json={'error':{'message':'An active OpenCode Go subscription is required','padding':'x'*32769}}),httpx.Response(403,request=httpx.Request('POST','https://other.example/v1/chat/completions'),json={'error':{'message':'An active OpenCode Go subscription is required'}})]
        for response in bodies:self.assertIsNone(provider_denial(response))

    def test_other_model_platform_probe_has_no_deepseek_option_or_secret_in_message(self):
        from app.platform_credentials_api import _test_opencode
        with patch('app.platform_credentials_api.httpx.post',return_value=self.response()) as post:
            result=_test_opencode({'api_key':'private-test-key','base_url':'https://opencode.ai/zen/go/v1','model':'other-model'})
        self.assertNotIn('thinking',post.call_args.kwargs['json']);self.assertNotIn('private-test-key',str(result))
