"""Security and dynamic-runtime tests for the EngOS platform credential center."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app import auth, platform_credentials
from app.auth import current_principal
from app.database import Base, get_db
from app.models import AuditEvent, PlatformCredentialConfig, User
from app.platform_credentials import resolve_platform_values, save_group_override
from app.platform_credentials_api import router
from app.provider import complete_with_usage
from app.provider_oauth import _ADO_SCOPE, _client_credentials
from app.schemas import Principal


class PlatformCredentialCenterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.engine = create_engine(
            f"sqlite+pysqlite:///{Path(self.temp_dir.name) / 'platform-credentials.db'}",
            connect_args={"check_same_thread": False},
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine, tables=[User.__table__, AuditEvent.__table__, PlatformCredentialConfig.__table__])
        self.db = Session(self.engine, expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.key = Fernet.generate_key().decode("ascii")
        self.key_patch = patch.object(platform_credentials.settings, "PLATFORM_CREDENTIALS_ENCRYPTION_KEY", self.key)
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)
        self.principal = Principal(subject="operator-1", display_name="Platform Operator", role="Admin", is_platform_admin=True)
        self.app = FastAPI()
        self.app.include_router(router)

        def db_override():
            yield self.db

        self.app.dependency_overrides[get_db] = db_override
        self.app.dependency_overrides[auth.current_principal] = lambda: self.principal
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def test_microsoft_setup_lists_the_current_azure_devops_scopes(self) -> None:
        response = self.client.get("/api/admin/platform-credentials")
        self.assertEqual(200, response.status_code)
        microsoft = next(group for group in response.json()["groups"] if group["id"] == "microsoft")
        self.assertIn(f"Azure DevOps: {_ADO_SCOPE}", microsoft["permissions"])

    def test_github_user_credentials_are_optional_for_existing_installations_and_secret(self) -> None:
        save_group_override(self.db, 'github_app', {'app_id':'123', 'slug':'engos',
            'private_key':'-----BEGIN PRIVATE KEY-----\nfixture\n-----END PRIVATE KEY-----'}, 'test')
        self.db.commit()
        with patch.object(platform_credentials.settings, 'FRONTEND_PUBLIC_URL', 'https://engos.example'):
            group = next(item for item in self.client.get('/api/admin/platform-credentials').json()['groups'] if item['id'] == 'github_app')
        self.assertEqual('ready_to_connect', group['status'])
        self.assertEqual('https://engos.example/api/integrations/github-user-oauth/callback', group['callback_urls']['github_user'])
        save_group_override(self.db, 'github_app', {'user_client_id':'client123', 'user_client_secret':'private-test-secret'}, 'test')
        self.db.commit()
        snapshot = self.client.get('/api/admin/platform-credentials').json()
        self.assertNotIn('private-test-secret', str(snapshot))
        values = platform_credentials.effective_group_values('github_app', self.db)
        self.assertEqual('private-test-secret', values['user_client_secret'])
        self.assertEqual('123', values['app_id'])

    def test_workspace_admin_is_denied_even_when_their_workspace_role_is_admin(self) -> None:
        self.principal = Principal(subject="workspace-admin", display_name="Workspace Admin", role="Admin")
        response = self.client.get("/api/admin/platform-credentials")
        self.assertEqual(403, response.status_code)
        self.assertNotIn("groups", response.text)

    def test_development_platform_admin_allowlist_is_exact_and_separate_from_workspace_role(self) -> None:
        with patch.object(auth, "DEV_AUTH_ENABLED", True), \
                patch.object(auth, "DEV_AUTH_PLATFORM_ADMIN_PERSONAS_ENABLED", False), \
                patch.object(auth, "DEV_PLATFORM_ADMIN_USERS", frozenset({"operator@example.test"})):
            workspace_admin = current_principal(authorization=None, x_dev_user="other@example.test", x_dev_role="Admin")
            platform_admin = current_principal(authorization=None, x_dev_user="Operator@example.test", x_dev_role="Developer")
            selected_admin = current_principal(authorization=None, x_dev_user="other@example.test", x_dev_role="Admin")
        self.assertFalse(workspace_admin.is_platform_admin)
        self.assertTrue(platform_admin.is_platform_admin)
        self.assertFalse(selected_admin.is_platform_admin)

        with patch.object(auth, "DEV_AUTH_ENABLED", True), \
                patch.object(auth, "DEV_AUTH_PLATFORM_ADMIN_PERSONAS_ENABLED", True), \
                patch.object(auth, "DEV_PLATFORM_ADMIN_USERS", frozenset()):
            local_admin = current_principal(authorization=None, x_dev_user="local@example.test", x_dev_role="Admin")
            local_super_admin = current_principal(authorization=None, x_dev_user="local@example.test", x_dev_role="Super Admin")
            local_developer = current_principal(authorization=None, x_dev_user="local@example.test", x_dev_role="Developer")
        self.assertTrue(local_admin.is_platform_admin)
        self.assertTrue(local_super_admin.is_platform_admin)
        self.assertFalse(local_developer.is_platform_admin)

        with patch.object(auth, "DEV_AUTH_ENABLED", False), \
                patch.object(auth, "DEV_AUTH_PLATFORM_ADMIN_PERSONAS_ENABLED", True):
            with self.assertRaises(HTTPException) as raised:
                current_principal(authorization=None, x_dev_user="local@example.test", x_dev_role="Super Admin")
        self.assertEqual(401, raised.exception.status_code)

    def test_secret_is_encrypted_at_rest_and_never_returned_or_audited(self) -> None:
        secret = "unit-test-opencode-secret-do-not-return"
        response = self.client.put("/api/admin/platform-credentials/opencode", json={
            "values": {"api_key": secret, "base_url": "https://opencode.ai/zen/go/v1", "model": "deepseek-v4.1-flash"},
        })
        self.assertEqual(200, response.status_code, response.text)
        self.assertNotIn(secret, response.text)
        self.assertFalse(any(field.get("secret") and "value" in field for field in response.json()["groups"][0]["fields"]))

        stored = self.db.get(PlatformCredentialConfig, "opencode")
        self.assertIsNotNone(stored)
        self.assertNotIn(secret, stored.encrypted_values)
        self.assertEqual({"api_key", "base_url", "model"}, set(json.loads(platform_credentials._fernet().decrypt(stored.encrypted_values.encode()).decode())))
        audit = self.db.scalars(select(AuditEvent)).all()
        self.assertTrue(audit)
        self.assertNotIn(secret, json.dumps([event.details for event in audit]))

    def test_blank_secret_keeps_saved_value_and_clear_falls_back_to_deployment(self) -> None:
        secret = "persisted-test-key"
        first = self.client.put("/api/admin/platform-credentials/opencode", json={
            "values": {"api_key": secret, "base_url": "https://opencode.ai/zen/go/v1", "model": "deepseek-v4.1-flash"},
        })
        self.assertEqual(200, first.status_code, first.text)
        second = self.client.put("/api/admin/platform-credentials/opencode", json={
            "values": {"api_key": "", "model": "deepseek-v4.2-flash"},
        })
        self.assertEqual(200, second.status_code, second.text)
        runtime = resolve_platform_values("opencode", {"api_key": "deployment-key", "model": "deployment-model"}, self.db)
        self.assertEqual(secret, runtime["api_key"])
        self.assertEqual("deepseek-v4.2-flash", runtime["model"])

        cleared = self.client.delete("/api/admin/platform-credentials/opencode")
        self.assertEqual(200, cleared.status_code, cleared.text)
        fallback = resolve_platform_values("opencode", {"api_key": "deployment-key", "model": "deployment-model"}, self.db)
        self.assertEqual("deployment-key", fallback["api_key"])
        self.assertEqual("deployment-model", fallback["model"])
        self.assertIsNone(self.db.get(PlatformCredentialConfig, "opencode"))

    def test_redacted_secret_is_rejected_without_overwriting_saved_value(self) -> None:
        save_group_override(self.db, "atlassian", {"client_id": "test-id", "client_secret": "real-test-secret"}, "test")
        self.db.commit()
        for placeholder in ("<redacted>", "[REDACTED]", "********", "\u2022\u2022\u2022\u2022"):
            with self.subTest(placeholder=placeholder):
                response = self.client.put("/api/admin/platform-credentials/atlassian", json={"values": {"client_secret": placeholder}})
                self.assertEqual(422, response.status_code)
                self.assertEqual("real-test-secret", resolve_platform_values("atlassian", {}, self.db)["client_secret"])

    def test_existing_placeholder_is_not_reported_ready_or_used_at_runtime(self) -> None:
        self.db.add(PlatformCredentialConfig(
            group_id="atlassian", encrypted_values=platform_credentials._fernet().encrypt(
                json.dumps({"client_id": "test-id", "client_secret": "<redacted>"}).encode()).decode(),
            updated_by="test", version=1,
        ))
        self.db.commit()
        self.assertEqual("", resolve_platform_values("atlassian", {}, self.db)["client_secret"])
        snapshot = self.client.get("/api/admin/platform-credentials").json()
        group = next(item for item in snapshot["groups"] if item["id"] == "atlassian")
        self.assertEqual("incomplete", group["status"])

    def test_oauth_configuration_is_reported_ready_but_not_claimed_verified(self) -> None:
        response = self.client.put("/api/admin/platform-credentials/atlassian", json={
            "values": {"client_id": "engos-client-id", "client_secret": "engos-client-secret"},
        })
        self.assertEqual(200, response.status_code, response.text)
        validation = self.client.post("/api/admin/platform-credentials/atlassian/validate")
        self.assertEqual(200, validation.status_code, validation.text)
        self.assertEqual("ready_to_connect", validation.json()["status"])
        self.assertIn("first user sign-in", validation.json()["message"])

    def test_oauth_runtime_uses_new_encrypted_values_without_module_restart(self) -> None:
        self.db.add(PlatformCredentialConfig(
            group_id="atlassian",
            encrypted_values=platform_credentials._fernet().encrypt(json.dumps({"client_id": "vault-id", "client_secret": "vault-secret"}).encode()).decode(),
            updated_by="test", version=1,
        ))
        self.db.commit()
        factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with patch.object(platform_credentials, "SessionLocal", factory), patch.dict(
            "app.provider_oauth._CLIENT_CREDENTIALS", {"jira": ("deployment-id", "deployment-secret")},
        ):
            self.assertEqual(("vault-id", "vault-secret"), _client_credentials("jira"))
            save_group_override(self.db, "atlassian", {"client_secret": "rotated-secret"}, "test")
            self.db.commit()
            self.assertEqual(("vault-id", "rotated-secret"), _client_credentials("jira"))

    def test_model_requests_and_route_description_pick_up_saved_changes_immediately(self) -> None:
        self.db.add(PlatformCredentialConfig(
            group_id="opencode",
            encrypted_values=platform_credentials._fernet().encrypt(json.dumps({
                "api_key": "first-vault-key", "base_url": "https://opencode.ai/zen/go/v1", "model": "first-model",
            }).encode()).decode(),
            updated_by="test", version=1,
        ))
        self.db.commit()
        factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={"choices": [{"message": {"content": "OK"}}]},
            )

        with patch.object(platform_credentials, "SessionLocal", factory), \
                patch("app.provider.LLM_API_KEY", "deployment-key"), \
                patch("app.provider.LLM_BASE_URL", "https://opencode.ai/zen/go/v1"), \
                patch("app.provider.LLM_MODEL", "deployment-model"), \
                patch("app.provider.httpx.post", side_effect=fake_post), \
                patch("app.api.LLM_BASE_URL", "https://opencode.ai/zen/go/v1"), \
                patch("app.api.LLM_MODEL", "deployment-model"):
            complete_with_usage([{"role": "user", "content": "hello"}], session_id="unit-test")
            from app.api import model_route_context
            self.assertIn("first-model", model_route_context())
            self.assertEqual("https://opencode.ai/zen/go/v1/chat/completions", calls[-1][0])
            self.assertEqual("first-model", calls[-1][1]["json"]["model"])
            self.assertEqual("Bearer first-vault-key", calls[-1][1]["headers"]["Authorization"])

            save_group_override(self.db, "opencode", {"api_key": "rotated-vault-key", "model": "rotated-model"}, "test")
            self.db.commit()
            complete_with_usage([{"role": "user", "content": "hello again"}], session_id="unit-test")
            self.assertIn("rotated-model", model_route_context())
            self.assertEqual("rotated-model", calls[-1][1]["json"]["model"])
            self.assertEqual("Bearer rotated-vault-key", calls[-1][1]["headers"]["Authorization"])

    def test_invalid_route_and_missing_encryption_key_fail_closed(self) -> None:
        invalid = self.client.put("/api/admin/platform-credentials/opencode", json={
            "values": {"api_key": "secret-value", "base_url": "http://attacker.example/v1", "model": "deepseek-v4.1-flash"},
        })
        self.assertEqual(422, invalid.status_code)
        self.assertNotIn("secret-value", invalid.text)
        with patch.object(platform_credentials.settings, "PLATFORM_CREDENTIALS_ENCRYPTION_KEY", ""):
            unavailable = self.client.put("/api/admin/platform-credentials/opencode", json={"values": {"api_key": "secret-value"}})
        self.assertEqual(503, unavailable.status_code)
        self.assertNotIn("secret-value", unavailable.text)


    def test_groq_route_uses_only_its_own_key_and_preserves_opencode_key(self) -> None:
        save_group_override(self.db, "opencode", {
            "api_key": "opencode-secret", "base_url": "https://opencode.ai/zen/go/v1", "model": "original-model",
        }, "test")
        self.db.commit()
        save_group_override(self.db, "opencode", {
            "base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-20b",
        }, "test")
        self.db.commit()
        with patch.object(platform_credentials.settings, "GROQ_API_KEY", ""):
            values = resolve_platform_values("opencode", {}, self.db)
            self.assertEqual("", values["api_key"])
            from app.platform_credentials_api import _configured
            self.assertFalse(_configured(platform_credentials.effective_group_values("opencode", self.db), "opencode"))
            save_group_override(self.db, "opencode", {"groq_api_key": "groq-secret"}, "test")
            self.db.commit()
            values = resolve_platform_values("opencode", {}, self.db)
            self.assertEqual("groq-secret", values["api_key"])
            self.assertTrue(_configured(platform_credentials.effective_group_values("opencode", self.db), "opencode"))
            factory = sessionmaker(bind=self.engine, expire_on_commit=False)
            fake_response = Mock()
            fake_response.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
            with patch.object(platform_credentials, "SessionLocal", factory), patch("app.provider.httpx.post", return_value=fake_response) as post:
                self.assertEqual("OK", complete_with_usage([{"role": "user", "content": "test"}], session_id="private-session").content)
                self.assertEqual("https://api.groq.com/openai/v1/chat/completions", post.call_args.args[0])
                self.assertEqual("Bearer groq-secret", post.call_args.kwargs["headers"]["Authorization"])
                self.assertNotIn("x-opencode-session", post.call_args.kwargs["headers"])
            from app.platform_credentials_api import _test_opencode
            with patch("app.platform_credentials_api.httpx.post", return_value=fake_response) as post:
                status, message = _test_opencode(platform_credentials.effective_group_values("opencode", self.db))
                self.assertEqual("verified", status)
                self.assertIn("Groq", message)
                self.assertEqual("Bearer groq-secret", post.call_args.kwargs["headers"]["Authorization"])
                self.assertNotIn("x-opencode-session", post.call_args.kwargs["headers"])
            response = self.client.get("/api/admin/platform-credentials")
            self.assertEqual(200, response.status_code)
            self.assertNotIn("groq-secret", response.text)
            self.assertNotIn("opencode-secret", response.text)
            self.assertEqual("https://console.groq.com/keys", response.json()["groups"][0]["setup_url"])
            save_group_override(self.db, "opencode", {"base_url": "https://opencode.ai/zen/go/v1"}, "test")
            self.db.commit()
            self.assertEqual("opencode-secret", resolve_platform_values("opencode", {}, self.db)["api_key"])

    def test_groq_route_rejects_similar_untrusted_hosts(self) -> None:
        for url in ("https://api.groq.com.attacker.test/openai/v1", "https://api.groq.com/openai/v1?x=1", "http://api.groq.com/openai/v1"):
            with self.subTest(url=url):
                response = self.client.put("/api/admin/platform-credentials/opencode", json={"values": {"base_url": url}})
                self.assertEqual(422, response.status_code)

    def test_groq_redacted_deployment_key_is_not_used(self) -> None:
        with patch.object(platform_credentials.settings, "GROQ_API_KEY", "<redacted>"), \
             patch.object(platform_credentials, "get_platform_override", return_value={}):
            values = resolve_platform_values("opencode", {
                "base_url": "https://api.groq.com/openai/v1", "api_key": "opencode-secret",
            })
        self.assertEqual("", values["api_key"])

    def test_groq_invalid_port_is_rejected_as_invalid_configuration(self) -> None:
        with self.assertRaises(platform_credentials.PlatformCredentialError):
            platform_credentials.validate_values("opencode", {"base_url": "https://api.groq.com:bad/openai/v1"})

    def test_equivalent_groq_urls_never_select_the_opencode_key(self) -> None:
        for url in ("https://API.GROQ.COM/openai/v1", "https://api.groq.com:443/openai/v1/"):
            with self.subTest(url=url), patch.object(platform_credentials.settings, "GROQ_API_KEY", "groq-test-key"), \
                 patch.object(platform_credentials, "get_platform_override", return_value={}):
                values = resolve_platform_values("opencode", {"base_url": url, "api_key": "opencode-secret"})
                self.assertEqual("https://api.groq.com/openai/v1", values["base_url"])
                self.assertEqual("groq-test-key", values["api_key"])
                normalized = platform_credentials.validate_values("opencode", {"base_url": url})
                self.assertEqual("https://api.groq.com/openai/v1", normalized["base_url"])

    def test_invalid_groq_deployment_url_never_receives_opencode_key(self) -> None:
        with patch.object(platform_credentials.settings, "GROQ_API_KEY", "groq-test-key"), \
             patch.object(platform_credentials, "get_platform_override", return_value={}):
            values = resolve_platform_values("opencode", {
                "base_url": "https://api.groq.com/openai/v1?unexpected=1", "api_key": "opencode-secret",
            })
        self.assertEqual("", values["api_key"])

    def test_groq_admin_configuration_reaches_model_route_and_mocked_completion(self) -> None:
        from app.model_route_api import router as model_route_router

        self.app.include_router(model_route_router)
        factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with patch.object(platform_credentials.settings, "GROQ_API_KEY", ""), \
             patch.object(platform_credentials, "SessionLocal", factory):
            response = self.client.put("/api/admin/platform-credentials/opencode", json={"values": {
                "base_url": "https://API.GROQ.COM:443/openai/v1/",
                "model": "openai/gpt-oss-20b", "groq_api_key": "groq-flow-secret",
            }})
            self.assertEqual(200, response.status_code, response.text)
            self.assertNotIn("groq-flow-secret", response.text)
            route = self.client.get("/api/model-route")
            self.assertEqual({"provider": "Groq", "model": "openai/gpt-oss-20b", "configured": True}, route.json())
            fake_response = Mock()
            fake_response.json.return_value = {"choices": [{"message": {"content": "OK"}}]}
            with patch("app.provider.httpx.post", return_value=fake_response) as post:
                self.assertEqual("OK", complete_with_usage([{"role": "user", "content": "test"}], session_id="test").content)
                self.assertEqual("https://api.groq.com/openai/v1/chat/completions", post.call_args.args[0])
                self.assertEqual("Bearer groq-flow-secret", post.call_args.kwargs["headers"]["Authorization"])


if __name__ == "__main__":
    unittest.main()
