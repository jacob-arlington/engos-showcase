import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.auth import current_principal
from app.database import get_db
from app.model_route_api import router
from app.platform_credentials import PlatformCredentialUnavailable
from app.schemas import Principal


class ModelRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.dependency_overrides[current_principal] = lambda: Principal(subject="test", display_name="Test", role="Developer")
        self.app.dependency_overrides[get_db] = lambda: object()
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def test_returns_only_current_safe_metadata_and_never_credentials_or_endpoint(self):
        config = {"api_key": "example-secret", "base_url": "https://api.groq.com/private/path?token=secret", "model": "openai/gpt-oss-20b"}
        with patch("app.model_route_api.resolve_platform_values", return_value=config) as resolver:
            result = self.client.get("/api/model-route")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"provider": "Groq", "model": "openai/gpt-oss-20b", "configured": True})
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertNotIn("secret", result.text)
        self.assertNotIn("api.groq.com", result.text)
        resolver.assert_called_once()

    def test_reports_current_overrides_and_incomplete_configuration(self):
        with patch("app.model_route_api.resolve_platform_values", side_effect=[
            {"api_key": "x", "base_url": "https://opencode.ai/zen/go/v1", "model": "one"},
            {"api_key": "", "base_url": "https://api.openai.com/v1", "model": "two"},
            {"api_key": "", "base_url": "", "model": ""},
        ]):
            self.assertEqual(self.client.get("/api/model-route").json(), {"provider": "OpenCode Go", "model": "one", "configured": True})
            self.assertEqual(self.client.get("/api/model-route").json(), {"provider": "OpenAI", "model": "two", "configured": False})
            self.assertEqual(self.client.get("/api/model-route").json(), {"provider": None, "model": None, "configured": False})

    def test_unreadable_credentials_fail_closed_without_internal_details(self):
        with patch("app.model_route_api.resolve_platform_values", side_effect=PlatformCredentialUnavailable("private detail")):
            response = self.client.get("/api/model-route")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private detail", response.text)

    def test_requires_authentication(self):
        def deny():
            raise HTTPException(401, "Sign in required")
        self.app.dependency_overrides[current_principal] = deny
        self.assertEqual(self.client.get("/api/model-route").status_code, 401)


if __name__ == "__main__":
    unittest.main()
