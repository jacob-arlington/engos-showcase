import base64
import json
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import httpx

from app.integration_catalog import PROVIDER_BY_ID
from app import provider_oauth


class ProviderOAuthTests(unittest.TestCase):
    def setUp(self):
        resolver = patch.object(provider_oauth, "_resolved_pair", side_effect=lambda _group, fallback: fallback)
        resolver.start()
        self.addCleanup(resolver.stop)

    def _client_factory(self, handler):
        return lambda: httpx.Client(transport=httpx.MockTransport(handler))

    def test_slack_catalog_exposes_callback_without_exposing_client_credentials(self):
        with patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"slack": ("slack-client-id", "slack-client-secret")}), \
                patch("app.credential_vault.credential_encryption_ready", return_value=True):
            slack = PROVIDER_BY_ID["slack"].public_dict()

        self.assertTrue(slack["oauth_configured"])
        self.assertTrue(slack["connect_available"])
        self.assertEqual("oauth", slack["auth_method"])
        self.assertEqual("available", slack["availability_status"])
        self.assertEqual(
            "https://engos.example/api/integrations/oauth/slack/callback",
            slack["oauth_redirect_uri"],
        )
        self.assertNotIn("slack-client-id", repr(slack))
        self.assertNotIn("slack-client-secret", repr(slack))

    def test_slack_catalog_rejects_access_token_in_client_secret_setting(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"slack": ("slack-client-id", "xoxb-not-a-client-secret")}), \
                patch("app.credential_vault.credential_encryption_ready", return_value=True):
            slack = PROVIDER_BY_ID["slack"].public_dict()

        self.assertFalse(slack["oauth_configured"])
        self.assertFalse(slack["connect_available"])
        self.assertEqual("unavailable", slack["availability_status"])

    def test_catalog_does_not_expose_manual_credential_fields_or_offer_fake_connect(self):
        posthog = PROVIDER_BY_ID["posthog"].public_dict()
        self.assertEqual("oauth", posthog["auth_method"])
        self.assertFalse(posthog["connect_available"])
        self.assertEqual("unavailable", posthog["status"])
        self.assertEqual([], posthog["fields"])

    def test_testrail_catalog_explains_why_no_key_form_or_connect_button_is_offered(self):
        testrail = PROVIDER_BY_ID["testrail"].public_dict()

        self.assertFalse(testrail["connect_available"])
        self.assertEqual("unavailable", testrail["auth_method"])
        self.assertEqual([], testrail["fields"])
        self.assertIn("read-only boundary", testrail["availability_reason"])
        self.assertIn("No API key form", testrail["availability_reason"])

    def test_posthog_catalog_only_lists_engos_configured_regions(self):
        with patch.object(provider_oauth, "_POSTHOG_CLIENT_CREDENTIALS", {
            "us.posthog.com": ("posthog-us-client", "posthog-us-secret"),
            "eu.posthog.com": ("", ""),
        }), patch("app.credential_vault.credential_encryption_ready", return_value=True), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            posthog = PROVIDER_BY_ID["posthog"].public_dict()

        self.assertTrue(posthog["connect_available"])
        self.assertEqual("oauth", posthog["auth_method"])
        self.assertEqual([{
            "key": "base_url",
            "label": "PostHog Cloud region",
            "secret": False,
            "required": True,
            "placeholder": "https://us.posthog.com",
            "options": [{"value": "https://us.posthog.com", "label": "US Cloud"}],
        }], posthog["fields"])
        self.assertNotIn("posthog-us-secret", repr(posthog))

    def test_posthog_region_readiness_is_checked_against_selected_cloud(self):
        with patch.object(provider_oauth, "_POSTHOG_CLIENT_CREDENTIALS", {
            "us.posthog.com": ("posthog-us-client", "posthog-us-secret"),
            "eu.posthog.com": ("", ""),
        }):
            self.assertTrue(provider_oauth.provider_is_configured("posthog", {"base_url": "https://us.posthog.com"}))
            self.assertFalse(provider_oauth.provider_is_configured("posthog", {"base_url": "https://eu.posthog.com"}))
            self.assertFalse(provider_oauth.provider_is_configured("posthog", {"base_url": "https://attacker.example"}))

    def test_oauth_catalog_hides_optional_context_when_engos_app_is_not_configured(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"azure_devops": ("", "")}), \
                patch("app.credential_vault.credential_encryption_ready", return_value=True):
            azure_devops = PROVIDER_BY_ID["azure_devops"].public_dict()

        self.assertFalse(azure_devops["connect_available"])
        self.assertEqual("unavailable", azure_devops["status"])
        self.assertEqual([], azure_devops["fields"])

    def test_gitlab_catalog_is_oauth_only_when_engos_app_and_encryption_are_ready(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"gitlab_ci": ("gitlab-client", "gitlab-secret")}), \
                patch("app.credential_vault.credential_encryption_ready", return_value=True), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            gitlab = PROVIDER_BY_ID["gitlab_ci"].public_dict()

        self.assertTrue(gitlab["connect_available"])
        self.assertEqual("oauth", gitlab["auth_method"])
        self.assertEqual([], gitlab["fields"])
        self.assertEqual(
            "https://engos.example/api/integrations/oauth/gitlab_ci/callback",
            gitlab["oauth_redirect_uri"],
        )
        self.assertNotIn("gitlab-secret", repr(gitlab))

    def test_slack_oauth_start_rejects_access_token_as_client_secret(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"slack": ("slack-client-id", "xoxb-not-a-client-secret")}):
            self.assertFalse(provider_oauth.provider_is_configured("slack"))

    def test_slack_access_token_revocation_uses_bearer_auth_without_echoing_token(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={"ok": True, "revoked": True})

        with patch.object(provider_oauth, "_client", self._client_factory(handler)):
            revoked = provider_oauth.revoke_slack_access_token("xoxb-unit-test-token")

        self.assertTrue(revoked)
        self.assertEqual("POST", requests[0].method)
        self.assertEqual("https://slack.com/api/auth.revoke", str(requests[0].url))
        self.assertEqual("Bearer xoxb-unit-test-token", requests[0].headers["authorization"])

    def test_slack_access_token_revocation_rejects_provider_errors_without_echoing_them(self):
        def handler(_request):
            return httpx.Response(200, json={"ok": False, "error": "private-provider-error"})

        with patch.object(provider_oauth, "_client", self._client_factory(handler)):
            with self.assertRaises(provider_oauth.OAuthProviderError) as raised:
                provider_oauth.revoke_slack_access_token("xoxb-unit-test-token")

        self.assertEqual("token_rejected", raised.exception.code)
        self.assertNotIn("private-provider-error", str(raised.exception))
        self.assertNotIn("xoxb-unit-test-token", str(raised.exception))

    def test_authorization_urls_use_provider_redirect_state_scopes_and_pkce(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"gmail": ("google-client", "google-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            verifier, challenge = provider_oauth.new_pkce_pair()
            url = provider_oauth.authorization_url("gmail", "one-time-state", {}, challenge)

        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        self.assertEqual("accounts.google.com", parsed.netloc)
        self.assertEqual("one-time-state", query["state"][0])
        self.assertEqual(challenge, query["code_challenge"][0])
        self.assertEqual("S256", query["code_challenge_method"][0])
        self.assertEqual("https://engos.example/api/integrations/oauth/gmail/callback", query["redirect_uri"][0])
        self.assertIn("offline", query["access_type"])
        self.assertNotIn(verifier, url)

    def test_jira_code_exchange_uses_atlassian_json_contract_and_keeps_tokens_server_side(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "jira-access-token",
                "refresh_token": "jira-refresh-token",
                "expires_in": 3600,
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"jira": ("jira-client", "jira-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code("jira", "one-use-code", {}, None)

        request = requests[0]
        body = json.loads(request.content.decode("utf-8"))
        self.assertEqual("https://auth.atlassian.com/oauth/token", str(request.url))
        self.assertEqual("application/json", request.headers["content-type"])
        self.assertEqual("authorization_code", body["grant_type"])
        self.assertEqual("jira-client", body["client_id"])
        self.assertEqual("jira-secret", body["client_secret"])
        self.assertEqual("one-use-code", body["code"])
        self.assertEqual("https://engos.example/api/integrations/oauth/jira/callback", body["redirect_uri"])
        self.assertEqual("jira-access-token", credentials["access_token"])
        self.assertEqual("jira-refresh-token", credentials["refresh_token"])
        self.assertNotIn("jira-secret", repr(credentials))

    def test_gitlab_authorization_uses_read_api_scope_and_pkce(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"gitlab_ci": ("gitlab-client", "gitlab-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            _, challenge = provider_oauth.new_pkce_pair()
            url = provider_oauth.authorization_url("gitlab_ci", "gitlab-state", {}, challenge)

        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        self.assertEqual("gitlab.com", parsed.netloc)
        self.assertEqual("/oauth/authorize", parsed.path)
        self.assertEqual("gitlab-state", query["state"][0])
        self.assertEqual("read_api", query["scope"][0])
        self.assertEqual(challenge, query["code_challenge"][0])
        self.assertEqual("S256", query["code_challenge_method"][0])
        self.assertEqual(
            "https://engos.example/api/integrations/oauth/gitlab_ci/callback",
            query["redirect_uri"][0],
        )

    def test_posthog_authorization_uses_configured_region_read_scopes_and_pkce(self):
        credentials = {
            "us.posthog.com": ("posthog-us-client", "posthog-us-secret"),
            "eu.posthog.com": ("", ""),
        }
        with patch.object(provider_oauth, "_POSTHOG_CLIENT_CREDENTIALS", credentials), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            _, challenge = provider_oauth.new_pkce_pair()
            url = provider_oauth.authorization_url(
                "posthog", "posthog-state", {"base_url": "https://us.posthog.com"}, challenge,
            )

        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        self.assertEqual("us.posthog.com", parsed.netloc)
        self.assertEqual("/oauth/authorize/", parsed.path)
        self.assertEqual("posthog-state", query["state"][0])
        self.assertEqual("posthog-us-client", query["client_id"][0])
        self.assertEqual(challenge, query["code_challenge"][0])
        self.assertEqual("S256", query["code_challenge_method"][0])
        self.assertIn("project:read", query["scope"][0])
        self.assertIn("event_definition:read", query["scope"][0])
        self.assertIn("property_definition:read", query["scope"][0])
        self.assertIn("feature_flag:read", query["scope"][0])
        self.assertIn("query:read", query["scope"][0])

    def test_posthog_code_exchange_keeps_region_and_tokens_server_side(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "posthog-access-token",
                "refresh_token": "posthog-refresh-token",
                "expires_in": 36000,
                "scope": "openid project:read event_definition:read feature_flag:read property_definition:read query:read",
            })

        with patch.object(provider_oauth, "_POSTHOG_CLIENT_CREDENTIALS", {
            "us.posthog.com": ("posthog-client", "posthog-secret"),
            "eu.posthog.com": ("", ""),
        }), patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code(
                "posthog", "one-use-code", {"base_url": "https://us.posthog.com"}, "posthog-pkce-verifier",
            )

        form = parse_qs(requests[0].content.decode("utf-8"))
        self.assertEqual("https://us.posthog.com/oauth/token/", str(requests[0].url))
        self.assertEqual("posthog-pkce-verifier", form["code_verifier"][0])
        self.assertEqual("posthog-secret", form["client_secret"][0])
        self.assertEqual("posthog-access-token", credentials["access_token"])
        self.assertEqual("posthog-refresh-token", credentials["refresh_token"])
        self.assertEqual("https://us.posthog.com", credentials["base_url"])
        self.assertNotIn("posthog-secret", repr(credentials))

    def test_bamboohr_authorization_uses_company_and_report_access(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"bamboohr": ("bamboo-client", "bamboo-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            url = provider_oauth.authorization_url(
                "bamboohr", "bamboo-state", {"company_domain": "ExampleCo"}, None,
            )

        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        self.assertEqual("exampleco.bamboohr.com", parsed.netloc)
        self.assertEqual("/authorize.php", parsed.path)
        self.assertEqual("authorize", query["request"][0])
        self.assertEqual("bamboo-client", query["client_id"][0])
        self.assertIn("report", query["scope"][0])
        self.assertEqual("https://engos.example/api/integrations/oauth/bamboohr/callback", query["redirect_uri"][0])

    def test_bamboohr_code_exchange_keeps_company_and_tokens_server_side(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "bamboo-access-token",
                "refresh_token": "bamboo-refresh-token",
                "expires_in": 36000,
                "scope": "report offline_access",
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"bamboohr": ("bamboo-client", "bamboo-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code(
                "bamboohr", "bamboo-code", {"company_domain": "exampleco"}, None,
            )

        self.assertEqual("https://exampleco.bamboohr.com/token.php?request=token", str(requests[0].url))
        self.assertEqual("application/json", requests[0].headers["content-type"])
        body = json.loads(requests[0].content.decode("utf-8"))
        self.assertEqual("bamboo-client", body["client_id"])
        self.assertEqual("bamboo-secret", body["client_secret"])
        self.assertEqual("bamboo-code", body["code"])
        self.assertEqual("authorization_code", body["grant_type"])
        self.assertEqual("bamboo-access-token", credentials["access_token"])
        self.assertEqual("bamboo-refresh-token", credentials["refresh_token"])
        self.assertEqual("exampleco", credentials["company_domain"])
        self.assertNotIn("bamboo-secret", repr(credentials))

    def test_slack_authorization_does_not_pin_workspace_to_the_current_account(self):
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"slack": ("slack-client", "slack-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            url = provider_oauth.authorization_url("slack", "slack-state", {}, None)

        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        self.assertEqual("slack.com", parsed.netloc)
        self.assertEqual("/oauth/v2/authorize", parsed.path)
        self.assertNotIn("team", query)
        self.assertEqual("slack-state", query["state"][0])

    def test_additional_provider_authorization_urls_keep_redirect_and_state(self):
        configured = {
            "surveymonkey": ("survey-client", "survey-secret"),
            "zoom": ("zoom-client", "zoom-secret"),
            "google_meet": ("google-client", "google-secret"),
        }
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, configured), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"):
            survey_url = provider_oauth.authorization_url("surveymonkey", "survey-state", {}, None)
            zoom_url = provider_oauth.authorization_url("zoom", "zoom-state", {}, None)
            meet_url = provider_oauth.authorization_url("google_meet", "meet-state", {}, "meet-challenge")

        survey = urlparse(survey_url)
        zoom = urlparse(zoom_url)
        meet = parse_qs(urlparse(meet_url).query)
        self.assertEqual("api.surveymonkey.com", survey.netloc)
        self.assertEqual("/oauth/authorize", survey.path)
        self.assertEqual("survey-state", parse_qs(survey.query)["state"][0])
        self.assertEqual("zoom.us", zoom.netloc)
        self.assertEqual("zoom-state", parse_qs(zoom.query)["state"][0])
        self.assertIn("https://www.googleapis.com/auth/meetings.space.readonly", meet["scope"][0])
        self.assertEqual("meet-challenge", meet["code_challenge"][0])
        self.assertEqual("https://engos.example/api/integrations/oauth/google_meet/callback", meet["redirect_uri"][0])

    def test_provider_context_rejects_untrusted_hosts_and_malformed_ids(self):
        with self.assertRaises(provider_oauth.OAuthProviderError) as invalid_ado:
            provider_oauth.provider_context("azure_devops", {"organization_url": "https://dev.azure.com.evil.example/org"})
        self.assertEqual("invalid_context", invalid_ado.exception.code)

        with self.assertRaises(provider_oauth.OAuthProviderError) as invalid_figma:
            provider_oauth.provider_context("figma", {"team_id": "../../secrets"})
        self.assertEqual("invalid_context", invalid_figma.exception.code)

    def test_ado_tenant_authority_is_consistent_for_authorize_exchange_and_refresh(self):
        tenant = "30772cba-acfb-469a-bfd0-655310cec7fb"
        context = provider_oauth.provider_context("azure_devops", {
            "organization_url": "https://dev.azure.com/example", "tenant_id": tenant.upper(),
        })
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={"access_token": "test-access", "refresh_token": "test-refresh", "expires_in": 3600})

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"azure_devops": ("entra-client", "entra-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            url = provider_oauth.authorization_url("azure_devops", "test-state", context, "test-challenge")
            credentials = provider_oauth.exchange_authorization_code("azure_devops", "test-code", context, "test-verifier")
            credentials["token_expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
            provider_oauth.refresh_credentials("azure_devops", credentials)
        self.assertEqual(tenant, context["tenant_id"])
        self.assertEqual(f"/{tenant}/oauth2/v2.0/authorize", urlparse(url).path)
        self.assertEqual("test-challenge", parse_qs(urlparse(url).query)["code_challenge"][0])
        self.assertEqual("select_account", parse_qs(urlparse(url).query)["prompt"][0])
        self.assertEqual({"openid", "profile", "offline_access", *(
            f"https://app.vssps.visualstudio.com/{scope}"
            for scope in ("vso.profile", "vso.project", "vso.work", "vso.release", "vso.code")
        )}, set(parse_qs(urlparse(url).query)["scope"][0].split()))
        self.assertEqual(tenant, credentials["oauth_authority"])
        self.assertEqual(2, len(requests))
        for request in requests:
            self.assertEqual(f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token", str(request.url))
        self.assertEqual("test-verifier", parse_qs(requests[0].content.decode())["code_verifier"][0])
        self.assertEqual(provider_oauth._ADO_SCOPE, parse_qs(requests[0].content.decode())["scope"][0])
        self.assertEqual(provider_oauth._ADO_SCOPE, parse_qs(requests[1].content.decode())["scope"][0])

    def test_ado_tenant_authority_rejects_paths_and_defaults_to_organizations(self):
        context = {"organization_url": "https://dev.azure.com/example"}
        self.assertEqual("organizations", provider_oauth._ado_authority(context))
        self.assertNotIn("tenant_id", provider_oauth.provider_context("azure_devops", context))
        for tenant in ("common", "consumers", "../common", "example.com", "https://evil.example", "00000000-0000-0000-0000-000000000000/token"):
            with self.subTest(tenant=tenant), self.assertRaises(provider_oauth.OAuthProviderError):
                provider_oauth.provider_context("azure_devops", {**context, "tenant_id": tenant})

    def test_ado_refresh_preserves_legacy_connection_scope(self):
        legacy_scope = "openid profile offline_access https://app.vssps.visualstudio.com/.default"
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={"access_token": "new-access", "expires_in": 3600})
        credentials = {
            "access_token": "old-access", "refresh_token": "refresh",
            "oauth_scope": legacy_scope, "oauth_authority": "organizations",
            "token_expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        }
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"azure_devops": ("client", "secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            provider_oauth.refresh_credentials("azure_devops", credentials)
        self.assertEqual(legacy_scope, parse_qs(requests[0].content.decode())["scope"][0])

    def test_ado_directory_discovery_accepts_only_single_nonzero_tenant_header(self):
        tenant = "30772cba-acfb-469a-bfd0-655310cec7fb"
        for organization in ("https://dev.azure.com/example", "https://example.visualstudio.com"):
            for status in (200, 302, 401, 403):
                with self.subTest(organization=organization, status=status), patch.object(
                    provider_oauth, "_client", self._client_factory(lambda request: httpx.Response(
                        status, headers={"x-vss-resourcetenant": tenant.upper()}))
                ):
                    self.assertEqual(tenant, provider_oauth.resolve_authorization_context(
                        "azure_devops", {"organization_url": organization})["tenant_id"])
        for header in ("", "organizations", "common", "00000000-0000-0000-0000-000000000000",
                       tenant + ", " + tenant, tenant + "/token", "https://untrusted.example"):
            with self.subTest(header=header), patch.object(provider_oauth, "_client", self._client_factory(
                lambda request: httpx.Response(302, headers={"x-vss-resourcetenant": header,
                    "www-authenticate": f"Bearer authorization_uri=https://login.microsoftonline.com/{tenant}",
                    "location": "https://untrusted.example"})
            )):
                self.assertNotIn("tenant_id", provider_oauth.resolve_authorization_context(
                    "azure_devops", {"organization_url": "https://dev.azure.com/example"}))

    def test_ado_directory_lookup_is_bounded_and_falls_back_on_unavailable_routing(self):
        context = {"organization_url": "https://dev.azure.com/example"}
        requests = []

        def timeout(request):
            requests.append(request)
            raise httpx.ReadTimeout("test timeout", request=request)

        with patch.object(provider_oauth, "_client", self._client_factory(timeout)):
            self.assertEqual(context, provider_oauth.resolve_authorization_context("azure_devops", context))
        self.assertEqual(1, len(requests))
        self.assertEqual({"connect": 3.0, "read": 5.0, "write": 5.0, "pool": 5.0}, requests[0].extensions["timeout"])
        with patch.object(provider_oauth, "_client", self._client_factory(lambda request: httpx.Response(
            500, headers={"x-vss-resourcetenant": "30772cba-acfb-469a-bfd0-655310cec7fb"}))) :
            self.assertEqual(context, provider_oauth.resolve_authorization_context("azure_devops", context))

    def test_ado_directory_override_and_other_providers_never_probe_organization(self):
        context = {"organization_url": "https://dev.azure.com/example",
                   "tenant_id": "30772cba-acfb-469a-bfd0-655310cec7fb"}
        with patch.object(provider_oauth, "_client") as client:
            self.assertEqual(context, provider_oauth.resolve_authorization_context("azure_devops", context))
            self.assertEqual({}, provider_oauth.resolve_authorization_context("slack", {}))
        client.assert_not_called()

    def test_ado_directory_probe_rejects_untrusted_hosts_and_encoded_paths(self):
        for organization in ("https://untrusted.example/example", "https://dev.azure.com.evil/example",
                             "http://dev.azure.com/example", "https://dev.azure.com/a%2fb",
                             "https://dev.azure.com/a%3fb", "https://user@dev.azure.com/example"):
            with self.subTest(organization=organization), patch.object(provider_oauth, "_client") as client:
                with self.assertRaises(provider_oauth.OAuthProviderError):
                    provider_oauth.resolve_authorization_context("azure_devops", {"organization_url": organization})
                client.assert_not_called()

    def test_microsoft_code_exchange_uses_pkce_and_keeps_tokens_server_side(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "server-only-access-token",
                "refresh_token": "rotating-refresh-token",
                "expires_in": 3600,
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"microsoft_teams": ("entra-client", "entra-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code(
                "microsoft_teams", "one-use-code", {}, "pkce-verifier",
            )

        body = parse_qs(requests[0].content.decode("utf-8"))
        self.assertEqual("pkce-verifier", body["code_verifier"][0])
        self.assertEqual("https://engos.example/api/integrations/oauth/microsoft_teams/callback", body["redirect_uri"][0])
        self.assertEqual("server-only-access-token", credentials["access_token"])
        self.assertEqual("rotating-refresh-token", credentials["refresh_token"])
        self.assertEqual("common", credentials["oauth_authority"])
        self.assertIn("token_expires_at", credentials)

    def test_gitlab_code_exchange_keeps_tokens_and_instance_server_side(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "gitlab-access-token",
                "refresh_token": "gitlab-refresh-token",
                "expires_in": 7200,
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"gitlab_ci": ("gitlab-client", "gitlab-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code(
                "gitlab_ci", "gitlab-one-use-code", {}, "gitlab-pkce-verifier",
            )

        body = parse_qs(requests[0].content.decode("utf-8"))
        self.assertEqual("https://gitlab.com/oauth/token", str(requests[0].url))
        self.assertEqual("authorization_code", body["grant_type"][0])
        self.assertEqual("gitlab-pkce-verifier", body["code_verifier"][0])
        self.assertEqual("gitlab-secret", body["client_secret"][0])
        self.assertEqual("https://gitlab.com", credentials["base_url"])
        self.assertEqual("gitlab-access-token", credentials["access_token"])
        self.assertEqual("gitlab-refresh-token", credentials["refresh_token"])
        self.assertIn("token_expires_at", credentials)

    def test_gitlab_revocation_sends_token_only_to_gitlab(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={})

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"gitlab_ci": ("gitlab-client", "gitlab-secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            revoked = provider_oauth.revoke_gitlab_access_token("gitlab-access-token")

        body = parse_qs(requests[0].content.decode("utf-8"))
        self.assertTrue(revoked)
        self.assertEqual("https://gitlab.com/oauth/revoke", str(requests[0].url))
        self.assertEqual("gitlab-access-token", body["token"][0])

    def test_slack_exchange_maps_api_error_envelope_to_token_rejected(self):
        def handler(_request):
            return httpx.Response(200, json={"ok": False, "error": "invalid_client_secret"})

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"slack": ("slack-client-id", "slack-client-secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            with self.assertRaises(provider_oauth.OAuthProviderError) as raised:
                provider_oauth.exchange_authorization_code("slack", "one-use-code", {}, None)

        self.assertEqual("token_rejected", raised.exception.code)
        self.assertNotIn("invalid_client_secret", str(raised.exception))

    def test_slack_exchange_accepts_success_envelope(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "ok": True,
                "access_token": "xoxb-test-access-token",
                "team": {"id": "T123", "name": "EngOS"},
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"slack": ("slack-client-id", "slack-client-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code("slack", "one-use-code", {}, None)

        body = parse_qs(requests[0].content.decode("utf-8"))
        self.assertEqual("https://engos.example/api/integrations/oauth/slack/callback", body["redirect_uri"][0])
        self.assertEqual("xoxb-test-access-token", credentials["bot_token"])
        self.assertEqual("T123", credentials["team_id"])
        self.assertEqual("EngOS", credentials["team_name"])

    def test_surveymonkey_exchange_validates_and_preserves_provider_region(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "survey-access-token",
                "access_url": "https://api.eu.surveymonkey.com/v3",
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"surveymonkey": ("survey-client", "survey-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code("surveymonkey", "survey-code", {}, None)

        body = parse_qs(requests[0].content.decode("utf-8"))
        self.assertEqual("https://api.eu.surveymonkey.com", credentials["base_url"])
        self.assertEqual("survey-access-token", credentials["access_token"])
        self.assertEqual("survey-secret", body["client_secret"][0])
        self.assertEqual("authorization_code", body["grant_type"][0])

    def test_surveymonkey_exchange_rejects_untrusted_region_url(self):
        def handler(_request):
            return httpx.Response(200, json={
                "access_token": "survey-access-token",
                "access_url": "https://api.surveymonkey.com.attacker.example",
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"surveymonkey": ("survey-client", "survey-secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            with self.assertRaises(provider_oauth.OAuthProviderError) as raised:
                provider_oauth.exchange_authorization_code("surveymonkey", "survey-code", {}, None)

        self.assertEqual("invalid_response", raised.exception.code)

    def test_zoom_exchange_uses_confidential_client_and_captures_rotating_tokens(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "zoom-access-token",
                "refresh_token": "zoom-refresh-token",
                "expires_in": 3600,
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"zoom": ("zoom-client", "zoom-secret")}), \
                patch.object(provider_oauth, "FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            credentials = provider_oauth.exchange_authorization_code("zoom", "zoom-code", {}, None)

        body = parse_qs(requests[0].content.decode("utf-8"))
        self.assertEqual("https://zoom.us/oauth/token", str(requests[0].url))
        encoded_credentials = requests[0].headers["authorization"].split(" ", 1)[1]
        self.assertEqual("zoom-client:zoom-secret", base64.b64decode(encoded_credentials).decode("utf-8"))
        self.assertEqual("authorization_code", body["grant_type"][0])
        self.assertEqual("zoom-refresh-token", credentials["refresh_token"])
        self.assertIn("token_expires_at", credentials)

    def test_zoom_refresh_uses_latest_refresh_token(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "rotated-access-token",
                "refresh_token": "rotated-refresh-token",
                "expires_in": 3600,
            })

        credentials = {
            "access_token": "expired-access-token",
            "refresh_token": "previous-refresh-token",
            "token_expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        }
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"zoom": ("zoom-client", "zoom-secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            refreshed = provider_oauth.refresh_credentials("zoom", credentials)

        refresh_auth = requests[0].headers["authorization"].split(" ", 1)[1]
        self.assertEqual("zoom-client:zoom-secret", base64.b64decode(refresh_auth).decode("utf-8"))
        self.assertEqual("previous-refresh-token", parse_qs(requests[0].content.decode("utf-8"))["refresh_token"][0])
        self.assertEqual("rotated-refresh-token", refreshed["refresh_token"])
        self.assertEqual("rotated-access-token", refreshed["access_token"])

    def test_oauth_token_error_never_returns_provider_body(self):
        def handler(_request):
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "private provider detail"})

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"figma": ("figma-client", "figma-secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            with self.assertRaises(provider_oauth.OAuthProviderError) as raised:
                provider_oauth.exchange_authorization_code("figma", "bad-code", {}, "verifier")

        self.assertEqual("token_rejected", raised.exception.code)
        self.assertEqual("invalid_grant", raised.exception.provider_error)
        self.assertEqual("authorization_code", raised.exception.provider_error_category)
        self.assertEqual("application/json", raised.exception.response_type)
        self.assertEqual(400, raised.exception.http_status)
        self.assertNotIn("private provider detail", str(raised.exception))

    def test_oauth_token_error_classifies_private_client_description_without_echoing_it(self):
        def handler(_request):
            return httpx.Response(401, json={
                "error": "private-provider-code",
                "error_description": "Client secret rejected: private diagnostic detail",
            })

        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"jira": ("jira-client", "jira-secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            with self.assertRaises(provider_oauth.OAuthProviderError) as raised:
                provider_oauth.exchange_authorization_code("jira", "test-code", {}, None)

        self.assertIsNone(raised.exception.provider_error)
        self.assertEqual("client_authentication", raised.exception.provider_error_category)
        self.assertEqual(401, raised.exception.http_status)
        self.assertNotIn("private-provider-code", str(raised.exception))
        self.assertNotIn("private diagnostic detail", str(raised.exception))

    def test_refresh_rotates_refresh_token_before_returning_credentials(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "access_token": "new-access-token",
                "refresh_token": "new-refresh-token",
                "expires_in": 3600,
            })

        credentials = {
            "access_token": "expired-access-token",
            "refresh_token": "old-refresh-token",
            "token_expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        }
        with patch.dict(provider_oauth._CLIENT_CREDENTIALS, {"gmail": ("google-client", "google-secret")}), \
                patch.object(provider_oauth, "_client", self._client_factory(handler)):
            refreshed = provider_oauth.refresh_credentials("gmail", credentials)

        body = parse_qs(requests[0].content.decode("utf-8"))
        self.assertEqual("old-refresh-token", body["refresh_token"][0])
        self.assertEqual("new-access-token", refreshed["access_token"])
        self.assertEqual("new-refresh-token", refreshed["refresh_token"])
        self.assertNotEqual(credentials["refresh_token"], refreshed["refresh_token"])

    def test_jira_accessible_resources_reject_external_sites(self):
        def handler(_request):
            return httpx.Response(200, json=[
                {"id": "12345678-1234-5678-1234-567812345678", "name": "Allowed", "url": "https://example.atlassian.net"},
                {"id": "12345678-1234-5678-1234-567812345679", "name": "Bad", "url": "https://evil.atlassian.net.attacker.example"},
            ])

        with patch.object(provider_oauth, "_client", self._client_factory(handler)):
            sites = provider_oauth.jira_accessible_resources("temporary-token")

        self.assertEqual(1, len(sites))
        self.assertEqual("12345678-1234-5678-1234-567812345678", sites[0]["cloud_id"])
        self.assertEqual("https://example.atlassian.net", sites[0]["base_url"])


if __name__ == "__main__":
    unittest.main()
