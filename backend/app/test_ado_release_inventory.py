"""Azure release imports remain bounded and independent of other project data."""
import unittest
from types import SimpleNamespace

import httpx

from app.integration_ingestion import _ado_release_records


class AzureReleaseInventoryTests(unittest.TestCase):
    def setUp(self):
        self.resource = SimpleNamespace(external_id='12345678-abcd-1234-abcd-123456789abc')
        self.credentials = {'organization_url': 'https://dev.azure.com/test-org', 'access_token': 'test-only'}

    def fetch(self, handler):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            return _ado_release_records(client, self.resource, self.credentials)

    def test_imports_only_release_metadata_from_official_endpoint(self):
        def respond(request):
            self.assertEqual('vsrm.dev.azure.com', request.url.host)
            self.assertIn('/test-org/12345678-abcd-1234-abcd-123456789abc/_apis/release/releases', request.url.path)
            self.assertEqual('101', request.url.params['$top'])
            return httpx.Response(200, json={'count': 1, 'value': [{
                'id': 14, 'name': 'Release-14', 'status': 'active',
                'createdOn': '2026-10-30T01:00:00Z', 'variables': {'secret': 'never store'},
            }]})
        records = self.fetch(respond)
        self.assertEqual(['ado_release', 'ado_release_sync'], [r.object_type for r in records])
        self.assertEqual({'source': 'azure_devops', 'status': 'active'}, records[0].payload)
        self.assertTrue(records[1].payload['inventory_complete'])
        self.assertEqual(['14'], records[1].payload['release_ids'])
        self.assertNotIn('never store', str(records))

    def test_denied_or_paginated_inventory_is_not_complete(self):
        denied = self.fetch(lambda req: httpx.Response(401, json={'message': 'denied'}))
        self.assertEqual('unavailable', denied[-1].payload['status'])
        page = self.fetch(lambda req: httpx.Response(200, headers={'x-ms-continuationtoken': 'next'},
            json={'count': 1, 'value': [{'id': 1, 'name': 'Release-1', 'status': 'draft'}]}))
        self.assertEqual('partial', page[-1].payload['status'])
        self.assertFalse(page[-1].payload['inventory_complete'])

    def test_non_azure_host_does_not_receive_credentials(self):
        self.credentials['organization_url'] = 'https://not-azure.example/org'
        result = self.fetch(lambda req: self.fail('Unexpected request'))
        self.assertEqual('unavailable', result[-1].payload['status'])
