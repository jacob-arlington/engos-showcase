import unittest
from unittest.mock import patch

import httpx

from app.integration_connectors import verify_and_discover


class GitLabOAuthConnectorTests(unittest.TestCase):
    def test_gitlab_oauth_bearer_discovers_only_gitlab_com_projects(self):
        requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.path == "/api/v4/user":
                return httpx.Response(200, json={"id": 42, "username": "eng-user"})
            if request.url.path == "/api/v4/projects":
                return httpx.Response(200, json=[{
                    "id": 501,
                    "path_with_namespace": "eng-user/engos",
                    "web_url": "https://gitlab.com/eng-user/engos",
                }])
            return httpx.Response(404)

        factory = lambda: httpx.Client(transport=httpx.MockTransport(respond))
        with patch("app.integration_connectors._client", factory):
            verified = verify_and_discover("gitlab_ci", {
                "access_token": "server-only-access-token",
                "base_url": "https://gitlab.com",
            })

        self.assertEqual("42", verified.external_id)
        self.assertEqual("eng-user", verified.name)
        self.assertEqual("https://gitlab.com", verified.safe_settings["base_url"])
        self.assertEqual("eng-user/engos", verified.resources[0].name)
        self.assertTrue(requests)
        self.assertTrue(all(request.headers["authorization"] == "Bearer server-only-access-token" for request in requests))


if __name__ == "__main__":
    unittest.main()
