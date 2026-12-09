import json
import hashlib
import time
import unittest
from collections import deque
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
import jwt

from app import github_app
from app.integration_api import (
    GitHubAppInstallInput,
    _github_app_result_redirect,
    _github_return_hash,
    complete_github_app_install,
    start_github_app_install,
    cancel_github_app_install,
    IntegrationOAuthCancelInput,
)


class GitHubAppTests(unittest.TestCase):
    def test_cancel_invalidates_only_the_callers_pending_or_processing_attempt(self):
        for status in ("pending", "processing"):
            attempt = SimpleNamespace(project_id="p", workspace_id="w", user_id="u", status=status, consumed_at=None)
            db = Mock()
            db.scalar.return_value = attempt
            with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="u"), SimpleNamespace(id="p", workspace_id="w"), None)):
                result = cancel_github_app_install("p", IntegrationOAuthCancelInput(state="one-time-state-123456"), principal=object(), db=db)
            self.assertEqual("cancelled", result["status"])
            self.assertEqual("cancelled", attempt.status)
            self.assertIsNotNone(attempt.consumed_at)
            db.commit.assert_called_once()

    def test_cancel_does_not_touch_another_user_workspace_project_or_completed_grant(self):
        for field in ("user_id", "workspace_id", "project_id"):
            attempt = SimpleNamespace(project_id="p", workspace_id="w", user_id="u", status="pending", consumed_at=None)
            setattr(attempt, field, "other")
            db = Mock()
            db.scalar.return_value = attempt
            with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="u"), SimpleNamespace(id="p", workspace_id="w"), None)):
                cancel_github_app_install("p", IntegrationOAuthCancelInput(state="one-time-state-123456"), principal=object(), db=db)
            self.assertEqual("pending", attempt.status)
            db.commit.assert_not_called()
        attempt = SimpleNamespace(project_id="p", workspace_id="w", user_id="u", status="connected")
        db = Mock()
        db.scalar.return_value = attempt
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="u"), SimpleNamespace(id="p", workspace_id="w"), None)):
            result = cancel_github_app_install("p", IntegrationOAuthCancelInput(state="one-time-state-123456"), principal=object(), db=db)
        self.assertEqual("connected", result["status"])
        db.commit.assert_not_called()

    def test_late_callback_after_cancellation_cannot_create_a_connection(self):
        attempt = SimpleNamespace(status="cancelled", consumed_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5), return_hash="#/quality/test", project_id="p")
        db = Mock()
        db.scalar.return_value = attempt
        with patch("app.integration_api.discover_installation") as discover:
            result = complete_github_app_install(state="old-state", installation_id="81", setup_action="install", db=db)
        self.assertIn("state_used", result.headers["location"])
        discover.assert_not_called()
        db.add.assert_not_called()

    def test_cancellation_during_discovery_cannot_create_a_connection(self):
        attempt = SimpleNamespace(status="pending", consumed_at=None, user_id="u", workspace_id="w", project_id="p",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5), return_hash="#/quality/test")
        db = Mock()
        db.scalar.side_effect = [attempt, SimpleNamespace(id="membership")]
        db.get.side_effect = [SimpleNamespace(id="u", is_active=True), SimpleNamespace(id="p", workspace_id="w")]
        def cancel_during_discovery(_installation):
            attempt.status = "cancelled"
            return SimpleNamespace(external_id="81")
        with patch("app.integration_api.require_github_app_configuration"), \
                patch("app.integration_api.discover_installation", side_effect=cancel_during_discovery), \
                patch("app.integration_api.encrypt_credentials") as encrypt:
            result = complete_github_app_install(state="state", installation_id="81", setup_action="install", db=db)
        self.assertIn("github_app_status=cancelled", result.headers["location"])
        encrypt.assert_not_called()
        db.add.assert_not_called()

    def setUp(self):
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.private_pem = self.private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")
        self.patches = [
            patch.object(github_app, "GITHUB_APP_ID", "4242"),
            patch.object(github_app, "GITHUB_APP_SLUG", "engos"),
            patch.object(github_app, "GITHUB_APP_PRIVATE_KEY", self.private_pem),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        resolver = patch.object(github_app, "resolve_platform_values", side_effect=lambda _group, fallback, _db=None: dict(fallback))
        resolver.start()
        self.addCleanup(resolver.stop)

    def _client_factory(self, handler):
        return lambda: httpx.Client(transport=httpx.MockTransport(handler))

    def test_app_jwt_is_short_lived_and_signed_for_the_configured_app(self):
        now = int(time.time())
        token = github_app.create_app_jwt(now)
        claims = jwt.decode(token, self.private_key.public_key(), algorithms=["RS256"], issuer="4242")
        self.assertEqual("4242", claims["iss"])
        self.assertEqual(now - 30, claims["iat"])
        self.assertEqual(now + 540, claims["exp"])

    def test_installation_must_belong_to_the_configured_app(self):
        def handler(request):
            self.assertEqual("/app/installations/81", request.url.path)
            return httpx.Response(200, json={
                "id": 81,
                "app_id": 99,
                "account": {"id": 51, "login": "sample-org", "type": "Organization"},
            })

        with patch.object(github_app, "_client", self._client_factory(handler)):
            with self.assertRaises(github_app.GitHubAppError) as raised:
                github_app.get_installation("81")
        self.assertEqual("github_installation_not_found", raised.exception.code)

    def test_installation_token_is_limited_to_selected_repository_names(self):
        def handler(request):
            self.assertEqual("POST", request.method)
            self.assertEqual("/app/installations/81/access_tokens", request.url.path)
            self.assertEqual({"repositories": ["private-repo"]}, json.loads(request.content))
            return httpx.Response(201, json={"token": "test-only-installation-token"})

        with patch.object(github_app, "get_installation", return_value={"account": {"login": "sample-org"}}), patch.object(github_app, "_client", self._client_factory(handler)):
            credentials = {"auth_type": "github_app", "installation_id": "81"}
            scoped = github_app.credentials_for_selected_repositories(credentials, ["sample-org/private-repo"])
        self.assertEqual("test-only-installation-token", scoped["personal_access_token"])
        self.assertNotIn("personal_access_token", credentials)

    def test_repository_scope_rejects_another_owner_before_minting(self):
        with patch.object(github_app, "get_installation", return_value={"account": {"login": "sample-org"}}), patch.object(github_app, "_client") as client:
            with self.assertRaises(github_app.GitHubAppError) as raised:
                github_app.mint_installation_access_token("81", ["another-org/private-repo"])
        self.assertEqual("github_repository_scope_invalid", raised.exception.code)
        client.assert_not_called()

    def test_repository_scope_rejects_empty_or_malformed_names(self):
        with self.assertRaises(github_app.GitHubAppError) as empty:
            github_app.mint_installation_access_token("81", [])
        self.assertEqual("github_repository_scope_invalid", empty.exception.code)

        with self.assertRaises(github_app.GitHubAppError) as malformed:
            github_app.mint_installation_access_token("81", ["https://github.com/sample-org/repo"])
        self.assertEqual("github_repository_scope_invalid", malformed.exception.code)

    def test_return_route_rejects_external_redirects_and_controls(self):
        self.assertEqual("#/release/flowline", _github_return_hash("#/release/flowline?tab=overview"))
        for unsafe in ("https://attacker.example", "#//attacker.example", r"#/release\attacker", "#/release\nattacker"):
            with self.subTest(unsafe=unsafe):
                with self.assertRaises(HTTPException):
                    _github_return_hash(unsafe)

    def test_return_route_preserves_only_a_valid_popup_nonce(self):
        nonce = "b82ac1bb-2813-4f32-a857-a6816a2d54bf"
        route = _github_return_hash(f"#/release/flowline?github_app_popup_nonce={nonce}")
        self.assertEqual(f"#/release/flowline?github_app_popup_nonce={nonce}", route)
        for unsafe in (
            f"#/release/flowline?github_app_popup_nonce={nonce}&tab=overview",
            "#/release/flowline?github_app_popup_nonce=short",
            f"#/release/flowline?github_app_popup_nonce={nonce}&github_app_popup_nonce={nonce}",
        ):
            with self.subTest(unsafe=unsafe):
                with self.assertRaises(HTTPException):
                    _github_return_hash(unsafe)

    def test_callback_redirect_retains_popup_nonce_for_parent_polling(self):
        nonce = "b82ac1bb-2813-4f32-a857-a6816a2d54bf"
        with patch("app.integration_api.FRONTEND_PUBLIC_URL", "https://engos.example"):
            response = _github_app_result_redirect(
                f"#/release/flowline?github_app_popup_nonce={nonce}",
                "connected",
                project_id="project-1",
                connection_id="connection-1",
            )
        self.assertIn(f"github_app_popup_nonce={nonce}&github_app_status=connected", response.headers["location"])
        self.assertIn("github_app_connection_id=connection-1", response.headers["location"])

    def test_existing_installation_update_callback_connects_project(self):
        nonce = "b82ac1bb-2813-4f32-a857-a6816a2d54bf"
        now = datetime.now(timezone.utc)
        attempt = SimpleNamespace(
            status="pending",
            consumed_at=None,
            expires_at=now + timedelta(minutes=10),
            project_id="project-1",
            user_id="user-1",
            workspace_id="workspace-1",
            return_hash=f"#/release/flowline?github_app_popup_nonce={nonce}",
        )
        user = SimpleNamespace(id="user-1", is_active=True)
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        membership = SimpleNamespace(id="membership-1")
        connection = SimpleNamespace(id="connection-1")
        verified = SimpleNamespace(
            external_id="169067918",
            name="jacob-arlington",
            safe_settings={"repository_count": 1},
            resources=[],
        )
        db = Mock()
        db.scalar.side_effect = [attempt, membership, connection]
        db.get.side_effect = [user, project]

        with patch("app.integration_api.require_github_app_configuration"), \
                patch("app.integration_api.discover_installation", return_value=verified), \
                patch("app.integration_api.encrypt_credentials", return_value="encrypted-installation"), \
                patch("app.integration_api._upsert_resources"), \
                patch("app.integration_api.record_audit"), \
                patch("app.integration_api.FRONTEND_PUBLIC_URL", "https://engos.example"):
            response = complete_github_app_install(
                state="one-time-state",
                installation_id="169067918",
                setup_action="update",
                db=db,
            )

        self.assertEqual("connected", attempt.status)
        self.assertEqual("connected", connection.status)
        self.assertIn(f"github_app_popup_nonce={nonce}&github_app_status=connected", response.headers["location"])

    def test_callback_redirect_keeps_result_inside_the_app_hash_route(self):
        with patch("app.integration_api.FRONTEND_PUBLIC_URL", "https://engos.example"):
            response = _github_app_result_redirect(
                "#/release/flowline",
                "connected",
                project_id="project-1",
                connection_id="connection-1",
            )
        self.assertTrue(response.headers["location"].startswith(
            "https://engos.example/#/release/flowline?github_app_status=connected",
        ))
        self.assertEqual("no-store", response.headers["cache-control"])
        self.assertEqual("no-referrer", response.headers["referrer-policy"])

    def test_install_start_returns_app_url_and_stores_only_hashed_state(self):
        user = SimpleNamespace(id="user-1", is_active=True)
        project = SimpleNamespace(id="project-1", workspace_id="workspace-1")
        db = Mock()

        with patch("app.integration_api._project_access", return_value=(user, project, None)), \
                patch("app.integration_api.credential_encryption_ready", return_value=True), \
                patch("app.integration_api.GITHUB_APP_SLUG", "engos"), \
                patch("app.integration_api.resolve_platform_values", side_effect=lambda _group, fallback, _db=None: dict(fallback)), \
                patch("app.integration_api.create_app_jwt") as sign:
            response = start_github_app_install(
                "project-1",
                GitHubAppInstallInput(return_hash="#/admin/test"),
                principal=object(),
                db=db,
            )

        parsed = urlparse(response["authorization_url"])
        self.assertEqual("github.com", parsed.netloc)
        self.assertEqual("/apps/engos/installations/new", parsed.path)
        state = parse_qs(parsed.query)["state"][0]
        attempt = db.add.call_args.args[0]
        self.assertEqual(hashlib.sha256(state.encode("utf-8")).hexdigest(), attempt.state_hash)
        self.assertNotEqual(state, attempt.state_hash)
        self.assertEqual("#/admin/test", attempt.return_hash)
        sign.assert_called_once_with()

    def test_existing_installation_review_uses_public_account_not_old_credentials(self):
        def handler(request):
            self.assertEqual("https://api.github.com/users/sample-org", str(request.url))
            self.assertNotIn("Authorization", request.headers)
            return httpx.Response(200, json={"id": 51})
        with patch.object(github_app, "_client", self._client_factory(handler)):
            url = github_app.installation_authorization_url("engos", "fresh-state", "sample-org")
        parsed = urlparse(url)
        self.assertEqual("/apps/engos/installations/new/permissions", parsed.path)
        self.assertEqual({"state": ["fresh-state"], "suggested_target_id": ["51"]}, parse_qs(parsed.query))
        self.assertNotIn("installation_id", parsed.query)

    def test_existing_installation_account_validation_fails_closed(self):
        for response in (httpx.Response(404), httpx.Response(429), httpx.Response(500),
                         httpx.Response(200, json={"id": True}), httpx.Response(200, json={"id": -1}),
                         httpx.Response(200, text="invalid JSON")):
            with patch.object(github_app, "_client", self._client_factory(lambda request: response)):
                with self.assertRaises(github_app.GitHubAppError):
                    github_app.installation_authorization_url("engos", "state", "sample-org")
        with patch.object(github_app, "_client") as client:
            for account in ("https://github.com/sample-org", "../sample", "-sample", "a" * 40):
                with self.assertRaises(github_app.GitHubAppError):
                    github_app.installation_authorization_url("engos", "state", account)
            client.assert_not_called()

    def test_install_start_passes_optional_account_without_creating_connection(self):
        db = Mock()
        with patch("app.integration_api._project_access", return_value=(SimpleNamespace(id="u", is_active=True), SimpleNamespace(id="p", workspace_id="w"), None)), \
                patch("app.integration_api.credential_encryption_ready", return_value=True), \
                patch("app.integration_api.create_app_jwt"), \
                patch("app.integration_api.resolve_platform_values", return_value={"slug": "engos"}), \
                patch("app.integration_api.installation_authorization_url", return_value="https://github.com/review") as review:
            response = start_github_app_install("p", GitHubAppInstallInput(account_login="sample-org"), principal=object(), db=db)
        self.assertEqual("sample-org", review.call_args.args[2])
        self.assertEqual("https://github.com/review", response["authorization_url"])
        self.assertEqual("pending", db.add.call_args.args[0].status)
        db.scalar.assert_not_called()

    def test_discovery_persists_only_bounded_repository_metadata(self):
        responses = deque([
            httpx.Response(200, json={
                "id": 81,
                "app_id": 4242,
                "target_type": "Organization",
                "repository_selection": "selected",
                "account": {"id": 51, "login": "sample-org", "type": "Organization"},
                "permissions": {"contents": "read", "pull_requests": "read"},
                "suspended_at": None,
            }),
            httpx.Response(201, json={
                "token": "test-only-installation-token",
                "expires_at": "2026-10-07T01:00:00Z",
            }),
            httpx.Response(200, json={
                "total_count": 1,
                "repositories": [{
                    "id": 123,
                    "name": "private-repo",
                    "full_name": "sample-org/private-repo",
                    "html_url": "https://github.com/sample-org/private-repo",
                    "default_branch": "main",
                    "owner": {"login": "sample-org"},
                }],
            }),
            # The installation lacks the organization Projects permission; repositories still verify.
            httpx.Response(200, json={
                "errors": [{"type": "FORBIDDEN", "message": "Resource not accessible by integration"}],
                "data": {"organization": None},
            }),
        ])
        seen_authorization = []

        def handler(request):
            if request.url.path == "/installation/repositories":
                seen_authorization.append(request.headers["authorization"])
            return responses.popleft()

        with patch.object(github_app, "_client", self._client_factory(handler)):
            verified = github_app.discover_installation("81")

        self.assertEqual("81", verified.external_id)
        self.assertEqual("sample-org (Organization)", verified.name)
        self.assertEqual(1, len(verified.resources))
        self.assertEqual("repository", verified.resources[0].resource_type)
        self.assertEqual("sample-org/private-repo", verified.resources[0].external_id)
        self.assertEqual(123, verified.resources[0].metadata["repository_id"])
        self.assertEqual(1, verified.safe_settings["repository_count"])
        self.assertEqual("unavailable", verified.safe_settings["project_discovery_status"])
        self.assertEqual(0, verified.safe_settings["project_count"])
        self.assertNotIn("token", json.dumps(verified.safe_settings).lower())
        self.assertEqual(["Bearer test-only-installation-token"], seen_authorization)


if __name__ == "__main__":
    unittest.main()
