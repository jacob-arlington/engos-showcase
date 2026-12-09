import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
from urllib.parse import parse_qs, urlparse
import httpx
from fastapi import HTTPException

from app.integration_api import (
    _integration_oauth_result_redirect,
    _connection_dict,
    IntegrationConnectInput,
    IntegrationOAuthCancelInput,
    IntegrationOAuthStartInput,
    cancel_integration_oauth,
    complete_integration_oauth,
    connect_project_integration,
    disconnect_project_integration,
    get_integration_catalog,
    discover_integration_resource,
    queue_integration_sync,
    start_integration_oauth,
    verify_project_integration,
)
from app.models import IntegrationConnection, IntegrationOAuthAttempt
from app.provider_oauth import OAuthProviderError


class IntegrationOAuthApiTests(unittest.TestCase):

    def test_ado_start_discovers_and_persists_organization_directory(self):
        tenant = "30772cba-acfb-469a-bfd0-655310cec7fb"
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(302, headers={
                "x-vss-resourcetenant": tenant,
                "location": "https://untrusted.example/ignored",
            })

        db = Mock()
        payload = IntegrationOAuthStartInput(
            return_hash="#/release/test?integration_oauth_nonce=nonce-1234567890",
            context={"organization_url": "https://dev.azure.com/example"},
        )
        with patch("app.integration_api._project_access", return_value=(
                    SimpleNamespace(id="user-1", is_active=True),
                    SimpleNamespace(id="project-1", workspace_id="workspace-1"), None)), \
                patch("app.integration_api.credential_encryption_ready", return_value=True), \
                patch("app.provider_oauth._resolved_pair", return_value=("test-client", "test-secret")), \
                patch("app.provider_oauth.FRONTEND_PUBLIC_URL", "https://engos.example"), \
                patch("app.provider_oauth._client", side_effect=lambda: httpx.Client(transport=httpx.MockTransport(handler))), \
                patch("app.integration_api.encrypt_credentials", return_value="encrypted-verifier"):
            response = start_integration_oauth("project-1", "azure_devops", payload, principal=object(), db=db)
        self.assertEqual(f"/{tenant}/oauth2/v2.0/authorize", urlparse(response["authorization_url"]).path)
        self.assertEqual(tenant, db.add.call_args.args[0].context_json["tenant_id"])
        self.assertEqual(1, len(requests))
        self.assertEqual("https://dev.azure.com/example/_apis/connectionData", str(requests[0].url))
        self.assertNotIn("authorization", requests[0].headers)
        self.assertNotIn("cookie", requests[0].headers)
    def test_legacy_personal_token_is_reported_as_reconnect_required_and_not_synced(self):
        connection = SimpleNamespace(
            id="legacy-figma-connection",
            project_id="project-1",
            provider="figma",
            auth_type="personal_access_token",
            status="connected",
            settings={},
            last_error_code=None,
            external_account_id="legacy-account",
            external_account_name="Legacy account",
            last_verified_at=None,
            last_sync_at=None,
            credential_ciphertext="preserved-encrypted-credential",
        )
        db = Mock()
        db.scalars.return_value.all.return_value = []
        db.scalar.return_value = None

        with patch("app.integration_api.connection_unavailable_reason", return_value="integration_auth_method_unsupported"):
            response = _connection_dict(db, connection)

        self.assertEqual("error", response["status"])
        self.assertEqual("integration_auth_method_unsupported", response["last_error_code"])
        self.assertNotIn("preserved-encrypted-credential", repr(response))

        db.get.return_value = connection
        with patch("app.integration_api._project_access", return_value=(object(), object(), None)), \
                patch("app.integration_api.connection_unavailable_reason", return_value="integration_auth_method_unsupported"):
            with self.assertRaises(HTTPException) as raised:
                queue_integration_sync("legacy-figma-connection", principal=object(), db=db)

        self.assertEqual(409, raised.exception.status_code)
        self.assertEqual("integration_auth_method_unsupported", raised.exception.detail["code"])
        db.add.assert_not_called()
        self.assertEqual("preserved-encrypted-credential", connection.credential_ciphertext)

        with patch("app.integration_api._project_access", return_value=(object(), object(), None)), \
                patch("app.integration_api.connection_unavailable_reason", return_value="integration_auth_method_unsupported"), \
                patch("app.integration_api.decrypt_credentials") as decrypt:
            with self.assertRaises(HTTPException) as verify_raised:
                verify_project_integration("legacy-figma-connection", principal=object(), db=db)

        self.assertEqual(409, verify_raised.exception.status_code)
        decrypt.assert_not_called()

    def test_posthog_discovery_persists_selected_project_metadata_without_returning_credentials(self):
        connection = SimpleNamespace(
            id="posthog-connection",
            project_id="project-1",
            provider="posthog",
            auth_type="oauth_authorization_code",
            status="connected",
            credential_ciphertext="encrypted-server-credentials",
            settings={"base_url": "https://us.posthog.com"},
        )
        resource = SimpleNamespace(
            id="posthog-resource",
            connection_id=connection.id,
            resource_type="posthog_project",
            external_id="123",
            metadata_json={"event_inventory_status": "not_loaded", "event_names": []},
        )
        db = Mock()
        db.get.return_value = connection
        db.scalar.return_value = resource
        metadata = {
            "event_names": ["product_view"],
            "event_inventory_status": "complete",
            "event_inventory_complete": True,
            "event_property_names": ["content_id"],
            "event_property_inventory_status": "complete",
        }
        credentials = {"access_token": "server-only-posthog-token", "base_url": "https://us.posthog.com"}

        with patch("app.integration_api._project_access", return_value=(object(), object(), None)), \
                patch("app.integration_api.decrypt_credentials", return_value=json.dumps(credentials)), \
                patch("app.integration_api.refresh_credentials", return_value=credentials), \
                patch("app.integration_api.posthog_project_analytics_metadata", return_value=metadata) as discover, \
                patch("app.integration_api._connection_dict", return_value={"id": connection.id, "resources": []}):
            result = discover_integration_resource(
                connection.id, resource.id, principal=object(), db=db,
            )

        discover.assert_called_once_with("https://us.posthog.com", "123", "server-only-posthog-token")
        self.assertEqual("complete", resource.metadata_json["event_inventory_status"])
        self.assertEqual(["product_view"], resource.metadata_json["event_names"])
        self.assertEqual({"connection": {"id": connection.id, "resources": []}}, result)
        self.assertNotIn("server-only-posthog-token", repr(result))
        db.commit.assert_called_once()

    def test_manual_credential_provider_is_rejected_for_customer_connections(self):
        user = SimpleNamespace(id="user-1")
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        payload = IntegrationConnectInput(provider="posthog", credentials={"personal_api_key": "unit-test-secret"})

        with patch("app.integration_api._project_access", return_value=(user, project, None)):
            with self.assertRaises(HTTPException) as raised:
                connect_project_integration("project-1", payload, principal=object(), db=Mock())

        self.assertEqual(422, raised.exception.status_code)
        self.assertNotIn("unit-test-secret", str(raised.exception.detail))

    def test_oauth_connection_rejects_credentials_submitted_from_browser(self):
        user = SimpleNamespace(id="user-1")
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        payload = IntegrationConnectInput(provider="jira", credentials={"access_token": "unit-test-secret"})

        with patch("app.integration_api._project_access", return_value=(user, project, None)):
            with self.assertRaises(HTTPException) as raised:
                connect_project_integration("project-1", payload, principal=object(), db=Mock())

        self.assertEqual(422, raised.exception.status_code)
        self.assertNotIn("unit-test-secret", str(raised.exception.detail))

    def test_posthog_oauth_start_rejects_region_without_engos_app_setup(self):
        user = SimpleNamespace(id="user-1", is_active=True)
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        payload = IntegrationOAuthStartInput(
            return_hash="#/insights?integration_oauth_nonce=nonce-1234567890",
            context={"base_url": "https://eu.posthog.com"},
        )

        with patch("app.integration_api._project_access", return_value=(user, project, None)), \
                patch("app.integration_api.credential_encryption_ready", return_value=True), \
                patch("app.integration_api.provider_is_configured", return_value=False) as configured:
            with self.assertRaises(HTTPException) as raised:
                start_integration_oauth("project-1", "posthog", payload, principal=object(), db=Mock())

        self.assertEqual(503, raised.exception.status_code)
        self.assertIn("OAuth setup is unavailable", str(raised.exception.detail))
        configured.assert_called_once_with("posthog", {"base_url": "https://eu.posthog.com"})

    def test_project_catalog_reports_live_connection_and_reconnect_states(self):
        db = Mock()
        db.scalars.return_value.all.return_value = [
            SimpleNamespace(provider="jira", status="error", auth_type="oauth_authorization_code", settings={}),
            SimpleNamespace(provider="slack", status="connected", auth_type="oauth_authorization_code", settings={}),
            SimpleNamespace(provider="figma", status="connected", auth_type="personal_access_token", settings={}),
        ]
        providers = [
            {"id": "jira", "connect_available": True, "status": "ready_to_connect"},
            {"id": "slack", "connect_available": True, "status": "unavailable"},
            {"id": "posthog", "connect_available": False, "status": "unavailable"},
            {"id": "figma", "connect_available": True, "status": "unavailable"},
        ]

        def connection_reason(provider_id, auth_type, _settings):
            return "integration_auth_method_unsupported" if provider_id == "figma" and auth_type != "oauth_authorization_code" else None

        with patch("app.integration_api._project_access", return_value=(object(), object(), None)), \
                patch("app.integration_api.public_catalog", return_value=providers), \
                patch("app.integration_api.connection_unavailable_reason", side_effect=connection_reason):
            result = get_integration_catalog("project-1", object(), db)

        status_by_provider = {provider["id"]: provider["status"] for provider in result["providers"]}
        self.assertEqual("reconnect_required", status_by_provider["jira"])
        self.assertEqual("connected", status_by_provider["slack"])
        self.assertEqual("unavailable", status_by_provider["posthog"])
        self.assertEqual("reconnect_required", status_by_provider["figma"])
        self.assertEqual(1, result["providers"][0]["connection_count"])

    def test_non_popup_callback_keeps_normal_return_route(self):
        with patch("app.integration_api.FRONTEND_PUBLIC_URL", "https://engos.example"):
            response = _integration_oauth_result_redirect("#/admin/test", "slack", "connected")
        self.assertEqual("/", urlparse(response.headers["location"]).path)
        self.assertTrue(urlparse(response.headers["location"]).fragment.startswith("/admin/test?"))

    def test_popup_cancel_and_error_use_closing_completion_page(self):
        for result in ("cancelled", "error"):
            with self.subTest(result=result), patch("app.integration_api.FRONTEND_PUBLIC_URL", "https://engos.example"):
                response = _integration_oauth_result_redirect(
                    "#/admin/test?integration_oauth_nonce=nonce-1234567890", "slack", result,
                    project_id="project-1", reason="user_denied",
                )
                self.assertEqual("/integration-oauth-complete.html", urlparse(response.headers["location"]).path)
                self.assertIn(f"integration_oauth_status={result}", response.headers["location"])
                self.assertEqual("no-store", response.headers["cache-control"])

    def _attempt(self, **overrides):
        values = {
            "id": "attempt-1",
            "status": "pending",
            "consumed_at": None,
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
            "project_id": "project-1",
            "user_id": "user-1",
            "workspace_id": "workspace-1",
            "provider": "slack",
            "return_hash": "#/release/flowline?integration_oauth_nonce=nonce-1234567890",
            "context_json": {},
            "code_verifier_ciphertext": None,
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def test_start_stores_hashed_state_and_encrypted_pkce_verifier(self):
        user = SimpleNamespace(id="user-1", is_active=True)
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        db = Mock()
        payload = IntegrationOAuthStartInput(
            return_hash="#/release/flowline?integration_oauth_nonce=nonce-1234567890",
            context={},
        )

        def authorization_url(provider, state, _context, challenge):
            self.assertEqual("figma", provider)
            self.assertEqual("pkce-challenge", challenge)
            return f"https://www.figma.com/oauth?state={state}&code_challenge={challenge}"

        with patch("app.integration_api._project_access", return_value=(user, project, None)), \
                patch("app.integration_api.credential_encryption_ready", return_value=True), \
                patch("app.integration_api.provider_is_configured", return_value=True), \
                patch("app.integration_api.new_pkce_pair", return_value=("pkce-verifier", "pkce-challenge")), \
                patch("app.integration_api.encrypt_credentials", return_value="encrypted-verifier") as encrypt, \
                patch("app.integration_api.provider_oauth_authorization_url", side_effect=authorization_url):
            response = start_integration_oauth(
                "project-1", "figma", payload, principal=object(), db=db,
            )

        query = parse_qs(urlparse(response["authorization_url"]).query)
        state = query["state"][0]
        attempt = db.add.call_args.args[0]
        self.assertIsInstance(attempt, IntegrationOAuthAttempt)
        self.assertEqual(hashlib.sha256(state.encode("utf-8")).hexdigest(), attempt.state_hash)
        self.assertNotEqual(state, attempt.state_hash)
        self.assertEqual("encrypted-verifier", attempt.code_verifier_ciphertext)
        self.assertEqual("#/release/flowline?integration_oauth_nonce=nonce-1234567890", attempt.return_hash)
        encrypt.assert_called_once_with("pkce-verifier")
        db.commit.assert_called_once()

    def test_callback_saves_verified_account_and_redirects_without_tokens(self):
        state = "callback-state"
        attempt = self._attempt()
        user = SimpleNamespace(id="user-1", is_active=True)
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        membership = SimpleNamespace(id="membership-1")
        verified = SimpleNamespace(
            external_id="team-1",
            name="Example workspace",
            safe_settings={"team_id": "team-1"},
            resources=(),
        )
        db = Mock()
        db.scalar.side_effect = [attempt, membership, attempt, None]
        db.get.side_effect = [user, project]
        db.flush.side_effect = lambda: setattr(db.add.call_args.args[0], "id", "connection-1")

        with patch("app.integration_api.exchange_authorization_code", return_value={
                    "access_token": "sensitive-access-token",
                    "refresh_token": "sensitive-refresh-token",
                    "team_id": "team-1",
                }) as exchange, \
                patch("app.integration_api.verify_and_discover", return_value=verified), \
                patch("app.integration_api.credential_encryption_ready", return_value=True), \
                patch("app.integration_api.encrypt_credentials", return_value="encrypted-token-payload"), \
                patch("app.integration_api._upsert_resources"), \
                patch("app.integration_api.record_audit"), \
                patch("app.integration_api.FRONTEND_PUBLIC_URL", "https://engos.example"):
            response = complete_integration_oauth("slack", state, "one-time-code", None, db)

        connection = next(call.args[0] for call in db.add.call_args_list if isinstance(call.args[0], IntegrationConnection))
        location = response.headers["location"]
        self.assertEqual("/integration-oauth-complete.html", urlparse(location).path)
        fragment = urlparse(location).fragment
        callback_query = parse_qs(fragment.split("?", 1)[1])
        self.assertEqual("connected", attempt.status)
        self.assertEqual("oauth_authorization_code", connection.auth_type)
        self.assertEqual("encrypted-token-payload", connection.credential_ciphertext)
        self.assertEqual("connection-1", callback_query["integration_oauth_connection_id"][0])
        self.assertEqual("connected", callback_query["integration_oauth_status"][0])
        self.assertNotIn("sensitive-access-token", location)
        self.assertNotIn("sensitive-refresh-token", location)
        self.assertNotIn("one-time-code", location)
        exchange.assert_called_once_with("slack", "one-time-code", {}, None)
        self.assertEqual("no-store", response.headers["cache-control"])

    def test_denial_cancels_attempt_without_exchanging_code(self):
        attempt = self._attempt()
        db = Mock()
        db.scalar.return_value = attempt
        with patch("app.integration_api.exchange_authorization_code") as exchange:
            response = complete_integration_oauth("slack", "callback-state", None, "access_denied", db)

        self.assertEqual("cancelled", attempt.status)
        exchange.assert_not_called()
        self.assertIn("integration_oauth_status=cancelled", response.headers["location"])
        self.assertIn("integration_oauth_reason=user_denied", response.headers["location"])

    def test_callback_replay_does_not_exchange_code_twice(self):
        attempt = self._attempt(status="connected", consumed_at=datetime.now(timezone.utc))
        db = Mock()
        db.scalar.return_value = attempt
        with patch("app.integration_api.exchange_authorization_code") as exchange:
            response = complete_integration_oauth("slack", "callback-state", "replayed-code", None, db)

        exchange.assert_not_called()
        self.assertIn("integration_oauth_reason=state_used", response.headers["location"])

    def test_cancel_marks_pending_attempt_consumed(self):
        attempt = self._attempt()
        user = SimpleNamespace(id="user-1")
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        db = Mock()
        db.scalar.return_value = attempt

        with patch("app.integration_api._project_access", return_value=(user, project, None)):
            response = cancel_integration_oauth(
                "project-1", IntegrationOAuthCancelInput(state="cancel-this-oauth-state"),
                principal=object(), db=db,
            )

        self.assertEqual("cancelled", response["status"])
        self.assertEqual("cancelled", attempt.status)
        self.assertIsNotNone(attempt.consumed_at)
        db.commit.assert_called_once()

    def test_disconnect_cancels_pending_oauth_attempt_and_clears_token(self):
        connection = SimpleNamespace(
            id="connection-1", project_id="project-1", provider="slack",
            status="connected", credential_ciphertext="encrypted-token", last_error_code=None,
            external_account_id="old-team-id", external_account_name="Old Slack workspace",
            auth_type="oauth", settings={"team_id": "old-team-id"},
            last_verified_at=datetime.now(timezone.utc), last_sync_at=datetime.now(timezone.utc),
        )
        attempt = self._attempt(context_json={"tenant": "old-team-id"}, code_verifier_ciphertext="encrypted-verifier")
        user = SimpleNamespace(id="user-1")
        db = Mock()
        db.get.return_value = connection
        db.scalar.return_value = None
        db.scalars.side_effect = [
            SimpleNamespace(all=lambda: [attempt]),
        ]

        with patch("app.integration_api._project_access", return_value=(user, object(), None)), \
                patch("app.integration_api.record_audit"), \
                patch("app.integration_api.decrypt_credentials", return_value='{"bot_token":"xoxb-unit-test-token"}'), \
                patch("app.integration_api.revoke_slack_access_token", return_value=True) as revoke:
            response = disconnect_project_integration("connection-1", principal=object(), db=db)

        self.assertEqual({"status": "disconnected", "provider_revocation": "revoked"}, response)
        revoke.assert_called_once_with("xoxb-unit-test-token")
        self.assertEqual("", connection.credential_ciphertext)
        self.assertEqual("disconnected", connection.status)
        self.assertEqual("reset:connection-1", connection.external_account_id)
        self.assertEqual("", connection.external_account_name)
        self.assertEqual("", connection.auth_type)
        self.assertEqual({}, connection.settings)
        self.assertIsNone(connection.last_verified_at)
        self.assertIsNone(connection.last_sync_at)
        delete_sql = [str(item.args[0]).lower() for item in db.execute.call_args_list]
        for table in (
            "provider_evidence_links", "automation_execution_links", "source_records",
            "provider_identity_mappings", "integration_sync_runs", "integration_resources",
        ):
            self.assertTrue(any(f"delete from {table}" in statement for statement in delete_sql), table)
        self.assertEqual("cancelled", attempt.status)
        self.assertIsNotNone(attempt.consumed_at)
        self.assertEqual({}, attempt.context_json)
        self.assertIsNone(attempt.code_verifier_ciphertext)

    def test_disconnect_does_not_revoke_slack_installation_used_by_another_project(self):
        connection = SimpleNamespace(
            id="connection-1", project_id="project-1", provider="slack",
            status="connected", credential_ciphertext="encrypted-token", last_error_code=None,
            external_account_id="shared-team-id", external_account_name="Shared workspace",
            auth_type="oauth", settings={"team_id": "shared-team-id"},
            last_verified_at=datetime.now(timezone.utc), last_sync_at=datetime.now(timezone.utc),
        )
        user = SimpleNamespace(id="user-1")
        db = Mock()
        db.get.return_value = connection
        db.scalar.return_value = "another-project-connection"
        db.scalars.side_effect = [
            SimpleNamespace(all=lambda: []),
        ]

        with patch("app.integration_api._project_access", return_value=(user, object(), None)), \
                patch("app.integration_api.record_audit"), \
                patch("app.integration_api.decrypt_credentials", return_value='{"bot_token":"xoxb-unit-test-token"}'), \
                patch("app.integration_api.revoke_slack_access_token") as revoke:
            response = disconnect_project_integration("connection-1", principal=object(), db=db)

        self.assertEqual({"status": "disconnected", "provider_revocation": "retained"}, response)
        revoke.assert_not_called()
        self.assertEqual("reset:connection-1", connection.external_account_id)
        self.assertEqual("", connection.credential_ciphertext)
        self.assertEqual({}, connection.settings)

    def test_disconnect_does_not_revoke_gitlab_account_used_by_another_project(self):
        connection = SimpleNamespace(
            id="connection-gitlab-1", project_id="project-1", provider="gitlab_ci",
            status="connected", credential_ciphertext="encrypted-gitlab-token", last_error_code=None,
            external_account_id="gitlab-user-42", external_account_name="Eng User", auth_type="oauth_authorization_code",
            settings={"base_url": "https://gitlab.com"}, last_verified_at=None, last_sync_at=None,
        )
        user = SimpleNamespace(id="user-1")
        db = Mock()
        db.get.return_value = connection
        db.scalar.return_value = "connection-gitlab-2"
        db.scalars.return_value.all.return_value = []

        with patch("app.integration_api._project_access", return_value=(user, object(), None)), \
                patch("app.integration_api.record_audit"), \
                patch("app.provider_oauth.revoke_gitlab_access_token") as revoke:
            response = disconnect_project_integration("connection-gitlab-1", principal=object(), db=db)

        self.assertEqual({"status": "disconnected", "provider_revocation": "retained"}, response)
        revoke.assert_not_called()
        self.assertEqual("disconnected", connection.status)
        self.assertEqual("reset:connection-gitlab-1", connection.external_account_id)
        self.assertEqual("", connection.credential_ciphertext)
        self.assertEqual({}, connection.settings)

    def test_disconnect_clears_slack_state_even_when_provider_revocation_is_unconfirmed(self):
        connection = SimpleNamespace(
            id="connection-1", project_id="project-1", provider="slack",
            status="connected", credential_ciphertext="encrypted-token", last_error_code=None,
            external_account_id="old-team-id", external_account_name="Old Slack workspace",
            auth_type="oauth", settings={"team_id": "old-team-id"},
            last_verified_at=datetime.now(timezone.utc), last_sync_at=datetime.now(timezone.utc),
        )
        user = SimpleNamespace(id="user-1")
        db = Mock()
        db.get.return_value = connection
        db.scalar.return_value = None
        db.scalars.side_effect = [
            SimpleNamespace(all=lambda: []),
        ]

        with patch("app.integration_api._project_access", return_value=(user, object(), None)), \
                patch("app.integration_api.record_audit"), \
                patch("app.integration_api.decrypt_credentials", return_value='{"bot_token":"xoxb-unit-test-token"}'), \
                patch("app.integration_api.revoke_slack_access_token", side_effect=OAuthProviderError("provider_unavailable")):
            response = disconnect_project_integration("connection-1", principal=object(), db=db)

        self.assertEqual({"status": "disconnected", "provider_revocation": "not_confirmed"}, response)
        self.assertEqual("", connection.credential_ciphertext)
        self.assertEqual("disconnected", connection.status)
        self.assertEqual({}, connection.settings)

    def test_disconnect_does_not_revoke_slack_token_without_workspace_identity(self):
        connection = SimpleNamespace(
            id="connection-1", project_id="project-1", provider="slack",
            status="connected", credential_ciphertext="encrypted-token", last_error_code=None,
            external_account_id="", external_account_name="Unidentified workspace",
            auth_type="oauth", settings={"team_id": ""},
            last_verified_at=None, last_sync_at=None,
        )
        user = SimpleNamespace(id="user-1")
        db = Mock()
        db.get.return_value = connection
        db.scalar.return_value = None
        db.scalars.side_effect = [
            SimpleNamespace(all=lambda: []),
        ]

        with patch("app.integration_api._project_access", return_value=(user, object(), None)), \
                patch("app.integration_api.record_audit"), \
                patch("app.integration_api.decrypt_credentials", return_value='{"bot_token":"xoxb-unit-test-token"}'), \
                patch("app.integration_api.revoke_slack_access_token") as revoke:
            response = disconnect_project_integration("connection-1", principal=object(), db=db)

        self.assertEqual({"status": "disconnected", "provider_revocation": "not_confirmed"}, response)
        revoke.assert_not_called()
        self.assertEqual("disconnected", connection.status)
        self.assertEqual({}, connection.settings)

    def test_disconnect_resets_all_provider_state_and_does_not_keep_legacy_selection(self):
        connection = SimpleNamespace(
            id="connection-jira", project_id="project-1", provider="jira",
            status="connected", credential_ciphertext="encrypted-token", last_error_code="old_error",
            external_account_id="old-site-id", external_account_name="Old Jira site",
            auth_type="oauth_authorization_code", settings={"base_url": "https://old.atlassian.net"},
            last_verified_at=datetime.now(timezone.utc), last_sync_at=datetime.now(timezone.utc),
        )
        user = SimpleNamespace(id="user-1")
        db = Mock()
        db.get.return_value = connection
        db.scalars.return_value.all.return_value = []

        with patch("app.integration_api._project_access", return_value=(user, object(), None)), \
                patch("app.integration_api.record_audit"):
            response = disconnect_project_integration("connection-jira", principal=object(), db=db)

        self.assertEqual({"status": "disconnected", "provider_revocation": "not_available"}, response)
        self.assertEqual("disconnected", connection.status)
        self.assertEqual("reset:connection-jira", connection.external_account_id)
        self.assertEqual("", connection.external_account_name)
        self.assertEqual("", connection.auth_type)
        self.assertEqual("", connection.credential_ciphertext)
        self.assertEqual({}, connection.settings)
        self.assertIsNone(connection.last_verified_at)
        self.assertIsNone(connection.last_sync_at)
        delete_sql = [str(item.args[0]).lower() for item in db.execute.call_args_list]
        self.assertTrue(any("delete from source_records" in statement for statement in delete_sql))
        self.assertTrue(any("delete from integration_resources" in statement for statement in delete_sql))
        self.assertTrue(any("delete from integration_sync_runs" in statement for statement in delete_sql))

    def test_callback_does_not_save_connection_if_attempt_is_cancelled_during_exchange(self):
        attempt = self._attempt()
        user = SimpleNamespace(id="user-1", is_active=True)
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        membership = SimpleNamespace(id="membership-1")
        verified = SimpleNamespace(
            external_id="team-1", name="Example workspace",
            safe_settings={"team_id": "team-1"}, resources=(),
        )
        db = Mock()
        db.scalar.side_effect = [attempt, membership, attempt]
        db.get.side_effect = [user, project]

        def exchange(*_args):
            attempt.status = "cancelled"
            attempt.consumed_at = datetime.now(timezone.utc)
            return {"access_token": "sensitive-access-token", "team_id": "team-1"}

        with patch("app.integration_api.exchange_authorization_code", side_effect=exchange), \
                patch("app.integration_api.verify_and_discover", return_value=verified), \
                patch("app.integration_api.encrypt_credentials") as encrypt, \
                patch("app.integration_api.FRONTEND_PUBLIC_URL", "https://engos.example"):
            response = complete_integration_oauth("slack", "callback-state", "one-time-code", None, db)

        self.assertEqual("cancelled", attempt.status)
        self.assertIn("integration_oauth_status=cancelled", response.headers["location"])
        self.assertIn("integration_oauth_reason=cancelled", response.headers["location"])
        self.assertFalse(any(isinstance(call.args[0], IntegrationConnection) for call in db.add.call_args_list))
        encrypt.assert_not_called()

    def test_callback_provider_mismatch_consumes_attempt_without_exchange(self):
        attempt = self._attempt()
        db = Mock()
        db.scalar.return_value = attempt
        with patch("app.integration_api.exchange_authorization_code") as exchange:
            response = complete_integration_oauth("figma", "callback-state", "one-time-code", None, db)

        self.assertEqual("failed", attempt.status)
        exchange.assert_not_called()
        self.assertIn("integration_oauth_reason=provider_mismatch", response.headers["location"])


if __name__ == "__main__":
    unittest.main()
