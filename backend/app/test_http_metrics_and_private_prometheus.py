"""EngOS exposes its own request metrics privately; Prometheus connects only on private networks."""
import socket
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.http_metrics import metrics_middleware, router
from app.integration_catalog import PROVIDER_BY_ID, connection_unavailable_reason
from app.integration_connectors import ConnectorError, _prometheus_private_url


def resolving(*addresses):
    return patch('socket.getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 0)) for address in addresses])


class HttpMetricsTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI(); app.include_router(router); app.middleware('http')(metrics_middleware)

        @app.get('/api/items/{item_id}')
        def item(item_id: str):
            return {'id': item_id}
        self.client = TestClient(app); self.addCleanup(self.client.close)

    def test_route_templates_not_ids_become_labels(self):
        self.client.get('/api/items/secret-id-123')
        body = self.client.get('/metrics').text
        self.assertIn('engos_http_requests_total{method="GET",route="/api/items/{item_id}",status="2xx"}', body)
        self.assertIn('engos_http_request_duration_seconds_bucket{method="GET",route="/api/items/{item_id}",le="+Inf"}', body)
        self.assertNotIn('secret-id-123', body)

    def test_proxied_requests_cannot_read_metrics(self):
        self.assertEqual(404, self.client.get('/metrics', headers={'X-Forwarded-For': '203.0.113.9'}).status_code)


class PrivatePrometheusTests(unittest.TestCase):
    def test_private_and_loopback_hosts_are_accepted(self):
        with resolving('172.18.0.5'):
            self.assertEqual('http://prometheus:9090', _prometheus_private_url('http://prometheus:9090/'))
        with resolving('127.0.0.1'):
            self.assertEqual('https://localhost:9443', _prometheus_private_url('https://localhost:9443'))

    def test_public_metadata_and_mixed_addresses_are_refused(self):
        for addresses in [('8.8.8.8',), ('169.254.169.254',), ('10.0.0.4', '93.184.216.34'), ('0.0.0.0',)]:
            with self.subTest(addresses=addresses), resolving(*addresses), self.assertRaises(ConnectorError):
                _prometheus_private_url('http://prometheus.example:9090')

    def test_paths_credentials_and_other_schemes_are_refused(self):
        for url in ['http://user:pass@prometheus:9090', 'http://prometheus:9090/api', 'ftp://prometheus', 'http://prometheus:9090?x=1', '']:
            with self.subTest(url=url), resolving('172.18.0.5'), self.assertRaises(ConnectorError):
                _prometheus_private_url(url)

    def test_catalog_offers_a_secretless_private_url_connection(self):
        spec = PROVIDER_BY_ID['prometheus']
        self.assertEqual('private_url', spec.auth_type)
        self.assertEqual(['base_url'], [field.key for field in spec.fields])
        with patch('app.credential_vault.credential_encryption_ready', return_value=True):
            public = spec.public_dict()
            self.assertTrue(public['connect_available'])
            self.assertEqual('private_url', public['auth_method'])
            self.assertIsNone(connection_unavailable_reason('prometheus', 'private_url'))
            self.assertEqual('integration_auth_method_unsupported', connection_unavailable_reason('prometheus', 'bearer_token'))


if __name__ == '__main__':
    unittest.main()
