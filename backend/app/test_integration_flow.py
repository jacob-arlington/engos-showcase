"""HTTP/SQL regression flows; only provider transport and the task broker are mocked.

SQLite checks persistence/isolation, not PostgreSQL row-lock concurrency semantics.
No deployment database, provider credentials or real account is used.
"""
import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import Base, get_db
from app.integration_api import router
from app.integration_connectors import ConnectorError, DiscoveredResource, VerifiedAccount
from app.integration_ingestion import IngestedRecord
from app.models import (AuditEvent, GitHubAppInstallAttempt, GitHubUserIdentity, IntegrationConnection,
    IntegrationResource, IntegrationSyncRun, Project, ProviderIdentityMapping,
    SourceRecord, User, Workspace, WorkspaceMembership)
from app.schemas import Principal
from app.worker import celery_app, expire_abandoned_integration_syncs, poll_github_artifacts, sync_integration


class IntegrationFlowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        tables = [Base.metadata.tables[name] for name in (
            "users", "workspaces", "workspace_memberships", "projects", "audit_events",
            "github_app_install_attempts", "integration_oauth_attempts", "integration_connections",
            "integration_resources", "integration_sync_runs", "provider_identity_mappings",
            "github_user_identities",
            "source_records", "provider_evidence_links", "automation_execution_links")]
        Base.metadata.create_all(self.engine, tables=tables)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self.addCleanup(self.engine.dispose)
        with self.sessions() as db:
            db.add_all([User(id="u", subject="test:owner", display_name="Fixture", role="Admin"),
                Workspace(id="w", name="Fixture", slug="fixture"),
                Project(id="p", workspace_id="w", name="Fixture", slug="fixture"),
                Project(id="other", workspace_id="w", name="Other", slug="other"),
                WorkspaceMembership(workspace_id="w", user_id="u", role="Admin")])
            db.commit()
        app = FastAPI()
        app.include_router(router)
        def test_db():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = test_db
        app.dependency_overrides[current_principal] = lambda: Principal(
            subject="test:owner", display_name="Fixture", role="Admin")
        self.app = app
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)
        for target, kwargs in (
            ("app.credential_vault.INTEGRATION_ENCRYPTION_KEY", {"new": Fernet.generate_key().decode()}),
            ("app.integration_api.require_github_app_configuration", {"return_value": None}),
            ("app.integration_api.create_app_jwt", {"return_value": "test-only-jwt"}),
            ("app.integration_api.resolve_platform_values", {"return_value": {"slug": "fixture"}}),
            ("app.integration_api.installation_authorization_url", {"side_effect": lambda slug, state, account: f"https://github.com/apps/{slug}/installations/new?state={state}"}),
            ("app.integration_api.connection_unavailable_reason", {"return_value": None}),
            ("app.integration_catalog.connection_unavailable_reason", {"return_value": None}),
            ("app.worker.SessionLocal", {"new": self.sessions}),
            ("app.worker.sync_integration.delay", {"return_value": None}),
            ("app.github_app.credentials_for_selected_repositories", {"side_effect": lambda credentials, repos, **_: credentials}),
        ):
            mock = patch(target, **kwargs)
            mock.start()
            self.addCleanup(mock.stop)

    def start(self, project="p"):
        response = self.client.post(f"/api/projects/{project}/integrations/github-app/install",
            json={"return_hash": "#/quality/fixture"})
        self.assertEqual(200, response.status_code, response.text)
        return parse_qs(urlparse(response.json()["authorization_url"]).query)["state"][0]

    def connect(self, account="one", project="p"):
        state = self.start(project)
        verified = VerifiedAccount(account, account, (
            DiscoveredResource("repository", f"{account}/repo", "repo"),), {})
        with patch("app.integration_api.discover_installation", return_value=verified):
            response = self.client.get("/api/integrations/github-app/setup", params={
                "state": state, "installation_id": account, "setup_action": "install"})
        self.assertEqual(302, response.status_code)
        self.assertIn("github_app_status=connected", response.headers["location"])
        response = self.client.get(f"/api/projects/{project}/integrations")
        connection = next(c for c in response.json()["connections"] if c["status"] == "connected")
        self.assertFalse(connection["resources"][0]["selected"])
        self.assertNotIn("credential_ciphertext", connection)
        return connection

    def select_and_queue(self, connection):
        selected = self.client.patch(f"/api/integrations/{connection['id']}/resources",
            json={"resource_ids": [connection["resources"][0]["id"]]})
        self.assertEqual(200, selected.status_code, selected.text)
        response = self.client.post(f"/api/integrations/{connection['id']}/sync")
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["run"]["id"]

    def test_unmatched_email_assignee_can_be_explicitly_mapped(self):
        from app.integration_ingestion import _email_identity_hash
        from app.integration_api import _assignee_identity_candidates
        from app.project_card_metrics import _assignee_matches_principal, _provider_identity_mapping_state

        with self.sessions() as db:
            db.add(User(id="other-user", subject="test:other", display_name="Other", email="other@example.test", role="Developer"))
            db.add(WorkspaceMembership(workspace_id="w", user_id="other-user", role="Developer"))
            db.add(IntegrationConnection(id="ado", workspace_id="w", project_id="p", created_by="u", provider="azure_devops", external_account_id="fixture", auth_type="oauth", credential_ciphertext="fixture"))
            rows = [SourceRecord(id=record_id, workspace_id="w", project_id="p", connection_id="ado", object_type="work_item", external_id=record_id, title="Test", payload={"assignee": "Test assignee", "assignee_identity_hash": _email_identity_hash(email), "assignee_provider_identity_hash": identity}) for record_id, email, identity in (("unmatched", "unmatched@example.test", "a" * 64), ("matched", "other@example.test", "b" * 64), ("conflicting", "unmatched@example.test", "b" * 64), ("email-only", "other@example.test", None))]
            db.add_all(rows)
            db.commit()
        with patch("app.integration_api._current_provider_assignee_records", return_value=(rows, None, None)):
            listing = self.client.get("/api/integrations/ado/assignee-identities")
            self.assertEqual(200, listing.status_code, listing.text)
            self.assertEqual(["unmatched"], [item["source_record_id"] for item in listing.json()["identities"]])
            self.assertEqual(0, listing.json()["unmappable_assignment_count"])
            rejected = self.client.put("/api/integrations/ado/assignee-identities", json={"source_record_id": "matched", "user_id": "u", "identity_index": 0})
            self.assertEqual(409, rejected.status_code)
            conflict = self.client.put("/api/integrations/ado/assignee-identities", json={"source_record_id": "conflicting", "user_id": "u", "identity_index": 0})
            self.assertEqual(409, conflict.status_code)
            saved = self.client.put("/api/integrations/ado/assignee-identities", json={"source_record_id": "unmatched", "user_id": "u", "identity_index": 0})
            self.assertEqual(200, saved.status_code, saved.text)
        with self.sessions() as db:
            row = db.get(SourceRecord, "unmatched")
            self.assertTrue(_assignee_matches_principal(row, _provider_identity_mapping_state(db, [row]), owner_email_hash=None, principal_user_id="u"))
            db.get(User, "u").email = "unmatched@example.test"
            db.commit()
            self.assertTrue(_assignee_matches_principal(row, _provider_identity_mapping_state(db, [row]), owner_email_hash=_email_identity_hash("unmatched@example.test"), principal_user_id="u"))
            db.get(User, "other-user").email = "unmatched@example.test"
            db.commit()
            state = _provider_identity_mapping_state(db, [row])
            self.assertIsNone(_assignee_matches_principal(row, state, owner_email_hash=None, principal_user_id="u"))
            self.assertIsNone(_assignee_matches_principal(row, state, owner_email_hash=_email_identity_hash("unmatched@example.test"), principal_user_id="other-user"))
            _, ambiguous, _ = _assignee_identity_candidates(db, db.get(IntegrationConnection, "ado"), [row])
            self.assertEqual(1, ambiguous)
        with patch("app.integration_api._current_provider_assignee_records", return_value=(rows, None, None)):
            identities = self.client.get("/api/integrations/ado/assignee-identities").json()["identities"]
            conflict = next(item for item in identities if item["source_record_id"] == "unmatched")
            self.assertTrue(conflict["automatic_email_match"])
            self.assertTrue(conflict["mapping_id"])
            self.assertEqual(409, self.client.put("/api/integrations/ado/assignee-identities", json={"source_record_id": "unmatched", "user_id": "u", "identity_index": 0}).status_code)
            self.assertEqual(200, self.client.delete(f"/api/integrations/ado/assignee-identities/{conflict['mapping_id']}").status_code)
        with self.sessions() as db:
            db.get(User, "u").email = "unmatched@example.test"
            db.commit()
            row = db.get(SourceRecord, "unmatched")
            state = _provider_identity_mapping_state(db, [row])
            self.assertIsNone(_assignee_matches_principal(row, state, owner_email_hash=_email_identity_hash("unmatched@example.test"), principal_user_id="u"))
            self.assertIsNone(_assignee_matches_principal(row, state, owner_email_hash=_email_identity_hash("unmatched@example.test"), principal_user_id="other-user"))
            db.get(User, "u").email = None
            db.commit()
            row = db.get(SourceRecord, "unmatched")
            self.assertTrue(_assignee_matches_principal(row, _provider_identity_mapping_state(db, [row]), owner_email_hash=_email_identity_hash("unmatched@example.test"), principal_user_id="other-user"))
            self.assertIsNone(_assignee_matches_principal(row, _provider_identity_mapping_state(db, [row]), owner_email_hash=None, principal_user_id="u"))

    def test_my_story_pages_are_personal_scoped_and_revision_bound(self):
        from app.integration_ingestion import _email_identity_hash

        principal = Principal(subject="test:owner", display_name="Fixture", email="owner@example.test", email_verified=True, role="Admin")
        self.app.dependency_overrides[current_principal] = lambda: principal
        now = datetime.now(timezone.utc)
        rows = [SourceRecord(id=f"item-{n}", workspace_id="w", project_id="p", connection_id="ado", object_type="work_item", external_id=f"EG-{n}", title=f"Assigned story {n}", external_url=f"https://example.atlassian.net/browse/EG-{n}", payload={"source": "jira", "status": "Open", "assignee": "Owner", "assignee_identity_hash": _email_identity_hash("owner@example.test")}, source_updated_at=now) for n in range(23)]
        rows.append(SourceRecord(id="other-item", workspace_id="w", project_id="p", connection_id="ado", object_type="work_item", external_id="EG-OTHER", title="Other person's item", payload={"source": "jira", "status": "Open", "assignee": "Other", "assignee_identity_hash": _email_identity_hash("other@example.test")}, source_updated_at=now))
        with self.sessions() as db:
            db.add(IntegrationConnection(id="ado", workspace_id="w", project_id="p", created_by="u", provider="jira", external_account_id="fixture", auth_type="oauth", credential_ciphertext="fixture"))
            db.add_all(rows)
            db.commit()
        rows[1].external_url = "https://attacker.example/browse/EG-1?token=private"
        with patch("app.project_card_metrics._current_work_item_inventory", return_value=(rows, None, 1)):
            body = {"project_id": "p", "workspace_id": "w", "offset": 0, "limit": 20}
            response = self.client.post("/api/cards/my-story-items", json=body)
            self.assertEqual(200, response.status_code, response.text)
            first = response.json()
            self.assertTrue(first["available"])
            self.assertEqual((23, 20), (first["total"], len(first["items"])))
            self.assertNotIn("Other person's item", str(first))
            self.assertNotIn(_email_identity_hash("owner@example.test"), str(first))
            all_items = list(first["items"])
            self.assertEqual(422, self.client.post("/api/cards/my-story-items", json={**body, "offset": 20}).status_code)
            response = self.client.post("/api/cards/my-story-items", json={**body, "offset": 20, "revision": first["revision"]})
            self.assertEqual(200, response.status_code, response.text)
            second = response.json()
            self.assertEqual(3, len(second["items"]))
            all_items += second["items"]
            self.assertIsNone(next(item["url"] for item in all_items if item["id"] == "item-1"))
            self.assertEqual("https://example.atlassian.net/browse/EG-2", next(item["url"] for item in all_items if item["id"] == "item-2"))
            workspace = self.client.post("/api/cards/my-story-items", json={"workspace_id": "w", "limit": 20})
            self.assertEqual((200, 23), (workspace.status_code, workspace.json()["total"]))
            self.assertFalse({item["id"] for item in first["items"]} & {item["id"] for item in second["items"]})
            rows[0].title = "Updated story"
            self.assertEqual(409, self.client.post("/api/cards/my-story-items", json={**body, "offset": 20, "revision": first["revision"]}).status_code)
            self.assertEqual(404, self.client.post("/api/cards/my-story-items", json={**body, "workspace_id": "foreign"}).status_code)
            principal.email_verified = False
            self.assertFalse(self.client.post("/api/cards/my-story-items", json=body).json()["available"])
            principal.email_verified = True
            with patch("app.project_card_metrics._current_work_item_inventory", return_value=([], "Selected inventory is incomplete.", 0)):
                unavailable = self.client.post("/api/cards/my-story-items", json=body).json()
                self.assertFalse(unavailable["available"])
                self.assertIn("incomplete", unavailable["reason"])
            self.app.dependency_overrides[current_principal] = lambda: Principal(subject="outsider", display_name="Outsider", role="Developer")
            self.assertIn(self.client.post("/api/cards/my-story-items", json=body).status_code, (403, 404))

    def test_story_inbox_pages_complete_selected_open_inventory_without_leaking_scope(self):
        now = datetime.now(timezone.utc)
        ids = [f'EG-{n}' for n in range(23)] + ['EG-99', 'EG-100', 'EG-101']
        with self.sessions() as db:
            db.add(IntegrationConnection(id='jira', workspace_id='w', project_id='p', created_by='u', provider='jira',
                external_account_id='fixture', auth_type='oauth', credential_ciphertext='private-token', status='connected',
                settings={'base_url': 'https://example.atlassian.net'}))
            db.add(IntegrationResource(id='jira-resource', connection_id='jira', resource_type='board_project', external_id='eg', name='EG', selected=True, metadata_json={'key': 'EG'}))
            db.add(IntegrationSyncRun(id='jira-sync', connection_id='jira', status='completed', started_at=now - timedelta(minutes=1)))
            for n, key in enumerate(ids):
                db.add(SourceRecord(id=f'jira-item-{n}', workspace_id='w', project_id='p', connection_id='jira', resource_id='jira-resource',
                    object_type='work_item', external_id=key, title=f'Test story {n}', source_updated_at=now,
                    external_url=f'https://example.atlassian.net/browse/{key}',
                    payload={'source': 'jira', 'status': {'EG-99': 'Done', 'EG-100': ' Removed ', 'EG-101': 'Cancelled'}.get(key, 'To Do'), 'description': f'Description {n}', 'private': 'never-return'}))
            db.add(SourceRecord(id='jira-marker', workspace_id='w', project_id='p', connection_id='jira', resource_id='jira-resource',
                object_type='work_item_sync', external_id='eg', title='Inventory', source_updated_at=now,
                payload={'source': 'jira', 'status': 'completed', 'work_item_ids': ids, 'work_item_inventory_complete': True}))
            db.commit()
        body = {'project_id': 'p', 'workspace_id': 'w', 'limit': 20}
        first_response = self.client.post('/api/cards/story-inbox-items', json=body)
        self.assertEqual(200, first_response.status_code, first_response.text)
        first = first_response.json()
        self.assertEqual((True, 23, 20), (first['available'], first['total'], len(first['items'])))
        self.assertNotIn('never-return', str(first))
        self.assertNotIn('private-token', str(first))
        self.assertNotIn('Description 0', str(first))
        self.assertEqual('https://example.atlassian.net/browse/EG-0', next(i['url'] for i in first['items'] if i['key'] == 'EG-0'))
        draft_body = {'project_id': 'p', 'workspace_id': 'w', 'source_record_id': 'jira-item-0', 'revision': first['revision']}
        draft = self.client.post('/api/cards/story-inbox-item-draft', json=draft_body)
        self.assertEqual(200, draft.status_code, draft.text)
        self.assertEqual(('EG-0', 'Test story 0', 'Description 0'), (draft.json()['key'], draft.json()['title'], draft.json()['description']))
        self.assertTrue(draft.json()['description_available'])
        self.assertFalse(draft.json()['description_truncated'])
        self.assertNotIn('never-return', str(draft.json()))
        self.assertEqual(404, self.client.post('/api/cards/story-inbox-item-draft', json={**draft_body, 'source_record_id': 'jira-item-23'}).status_code)
        self.assertEqual(404, self.client.post('/api/cards/story-inbox-item-draft', json={**draft_body, 'workspace_id': 'foreign'}).status_code)
        with self.sessions() as db:
            item = db.get(SourceRecord, 'jira-item-0')
            item.payload = {**item.payload, 'description': 'x' * 12001}
            db.commit()
        long_revision = self.client.post('/api/cards/story-inbox-items', json=body).json()['revision']
        long_copy = self.client.post('/api/cards/story-inbox-item-draft', json={**draft_body, 'revision': long_revision}).json()
        self.assertEqual(12000, len(long_copy['description']))
        self.assertTrue(long_copy['description_truncated'])
        with self.sessions() as db:
            item = db.get(SourceRecord, 'jira-item-0')
            item.payload = {**item.payload, 'description': ''}
            db.commit()
        empty_revision = self.client.post('/api/cards/story-inbox-items', json=body).json()['revision']
        empty_copy = self.client.post('/api/cards/story-inbox-item-draft', json={**draft_body, 'revision': empty_revision}).json()
        self.assertFalse(empty_copy['description_available'])
        with self.sessions() as db:
            item = db.get(SourceRecord, 'jira-item-0')
            item.payload = {**item.payload, 'description': 'Description 0'}
            db.commit()
        from app.project_card_metrics import _live_source_rows, _metric_value
        with self.sessions() as db:
            project = db.get(Project, 'p')
            card = _metric_value(db, project, 'Story Inbox', _live_source_rows(db, project.id), [])
            self.assertEqual(str(first['total']), card['metric']['value'])
        self.assertEqual(422, self.client.post('/api/cards/story-inbox-items', json={**body, 'offset': 20}).status_code)
        second_response = self.client.post('/api/cards/story-inbox-items', json={**body, 'offset': 20, 'revision': first['revision']})
        self.assertEqual(200, second_response.status_code)
        self.assertEqual(3, len(second_response.json()['items']))
        self.assertFalse({i['id'] for i in first['items']} & {i['id'] for i in second_response.json()['items']})
        workspace = self.client.post('/api/cards/story-inbox-items', json={'workspace_id': 'w'})
        self.assertEqual((200, 23), (workspace.status_code, workspace.json()['total']))
        self.assertEqual(404, self.client.post('/api/cards/story-inbox-items', json={**body, 'workspace_id': 'foreign'}).status_code)
        with self.sessions() as db:
            item = db.get(SourceRecord, 'jira-item-0')
            item.payload = {**item.payload, 'description': 'Changed source text'}
            db.commit()
        self.assertEqual(409, self.client.post('/api/cards/story-inbox-item-draft', json=draft_body).status_code)
        with self.sessions() as db:
            db.get(SourceRecord, 'jira-item-0').title = 'Changed story'
            db.commit()
        self.assertEqual(409, self.client.post('/api/cards/story-inbox-items', json={**body, 'offset': 20, 'revision': first['revision']}).status_code)
        self.assertEqual(409, self.client.post('/api/cards/story-inbox-item-draft', json=draft_body).status_code)
        with self.sessions() as db:
            item = db.get(SourceRecord, 'jira-item-0')
            item.payload = {**item.payload, 'status': ''}
            db.commit()
        missing_state = self.client.post('/api/cards/story-inbox-items', json=body).json()
        self.assertFalse(missing_state['available'])
        self.assertIn('no workflow state', missing_state['reason'])
        with self.sessions() as db:
            marker = db.get(SourceRecord, 'jira-marker')
            marker.payload = {**marker.payload, 'work_item_inventory_complete': False}
            db.commit()
        self.assertFalse(self.client.post('/api/cards/story-inbox-items', json=body).json()['available'])
        self.app.dependency_overrides[current_principal] = lambda: Principal(subject='outsider', display_name='Outsider', role='Developer')
        self.assertIn(self.client.post('/api/cards/story-inbox-items', json=body).status_code, (403, 404))
        self.assertIn(self.client.post('/api/cards/story-inbox-item-draft', json=draft_body).status_code, (403, 404))

    def test_story_inbox_links_require_the_selected_site_project_and_item(self):
        from types import SimpleNamespace
        from app.integration_api import _story_item_url
        jira = SimpleNamespace(id='c', provider='jira', settings={'base_url': 'https://example.atlassian.net'})
        resource = SimpleNamespace(id='r', external_id='100', name='Example', metadata_json={'key': 'EG'})
        row = SimpleNamespace(connection_id='c', resource_id='r', external_id='EG-1', payload={'source': 'jira'},
                              external_url='https://example.atlassian.net/browse/EG-1')
        self.assertEqual(row.external_url, _story_item_url(row, resource, jira))
        for bad in ('https://other.atlassian.net/browse/EG-1', 'https://example.atlassian.net/browse/EG-2',
                    'https://example.atlassian.net/browse/EG-1?token=secret'):
            row.external_url = bad
            self.assertIsNone(_story_item_url(row, resource, jira))
        row.external_url = 'https://example.atlassian.net/browse/EG-1'
        resource.metadata_json = {'key': 'OTHER'}
        self.assertIsNone(_story_item_url(row, resource, jira))
        azure = SimpleNamespace(id='c', provider='azure_devops', settings={'organization_url': 'https://dev.azure.com/our-org'})
        resource = SimpleNamespace(id='r', external_id='project-id', name='Test Project', metadata_json={})
        row = SimpleNamespace(connection_id='c', resource_id='r', external_id='4', payload={'source': 'azure_devops'},
                              external_url='https://dev.azure.com/our-org/project-id/_workitems/edit/4')
        self.assertEqual(row.external_url, _story_item_url(row, resource, azure))
        row.external_url = 'https://dev.azure.com/our-org/Test%20Project/_workitems/edit/4'
        self.assertEqual(row.external_url, _story_item_url(row, resource, azure))
        for bad in ('https://dev.azure.com/other-org/project-id/_workitems/edit/4',
                    'https://dev.azure.com/our-org/other-project/_workitems/edit/4',
                    'https://dev.azure.com/our-org/project-id/_workitems/edit/5'):
            row.external_url = bad
            self.assertIsNone(_story_item_url(row, resource, azure))
        row.external_url = 'https://dev.azure.com/our-org/project-id/_workitems/edit/4'
        row.connection_id = 'different'
        self.assertIsNone(_story_item_url(row, resource, azure))

    def test_gitlab_story_inbox_links_and_drafts_match_selected_project(self):
        now = datetime.now(timezone.utc)
        with self.sessions() as db:
            db.add(IntegrationConnection(id='gl', workspace_id='w', project_id='p', created_by='u', provider='gitlab_ci',
                external_account_id='fixture', auth_type='oauth', credential_ciphertext='private-token', status='connected',
                settings={'base_url': 'https://gitlab.com'}))
            db.add(IntegrationResource(id='gl-resource', connection_id='gl', resource_type='gitlab_project', external_id='278964',
                name='gitlab-org/gitlab', url='https://gitlab.com/gitlab-org/gitlab', selected=True, metadata_json={}))
            db.add(IntegrationSyncRun(id='gl-sync', connection_id='gl', status='completed', started_at=now - timedelta(minutes=1)))
            db.add(SourceRecord(id='gl-item', workspace_id='w', project_id='p', connection_id='gl', resource_id='gl-resource',
                object_type='work_item', external_id='210547655', title='GitLab story', source_updated_at=now,
                external_url='https://gitlab.com/gitlab-org/gitlab/-/work_items/640283',
                payload={'source':'gitlab', 'status':'opened', 'issue_iid':'640283', 'issue_project_id':'278964', 'description':'Test description'}))
            db.add(SourceRecord(id='gl-marker', workspace_id='w', project_id='p', connection_id='gl', resource_id='gl-resource',
                object_type='work_item_sync', external_id='278964', title='Inventory', source_updated_at=now,
                payload={'source':'gitlab', 'status':'completed', 'work_item_ids':['210547655'], 'work_item_inventory_complete':True}))
            db.commit()
        body = {'project_id':'p', 'workspace_id':'w'}
        result = self.client.post('/api/cards/story-inbox-items', json=body).json()
        self.assertTrue(result['available'], result)
        item = result['items'][0]
        self.assertEqual(('#640283', '640283', 'https://gitlab.com/gitlab-org/gitlab/-/work_items/640283'),
                         (item['key'], item['issue_iid'], item['url']))
        draft = self.client.post('/api/cards/story-inbox-item-draft', json={**body, 'source_record_id':'gl-item', 'revision':result['revision']})
        self.assertEqual((200, '#640283'), (draft.status_code, draft.json()['key']))
        with self.sessions() as db:
            row = db.get(SourceRecord, 'gl-item')
            row.payload = {**row.payload, 'issue_project_id':'other-project'}
            db.commit()
        changed = self.client.post('/api/cards/story-inbox-items', json=body).json()
        self.assertIsNone(changed['items'][0]['url'])
        self.assertEqual('210547655', changed['items'][0]['key'])
        self.assertEqual(409, self.client.post('/api/cards/story-inbox-item-draft', json={**body, 'source_record_id':'gl-item', 'revision':result['revision']}).status_code)

    def test_gitlab_story_link_rejects_wrong_project_or_issue(self):
        from types import SimpleNamespace
        from app.integration_api import _story_item_url
        conn = SimpleNamespace(id='c', provider='gitlab_ci', settings={'base_url':'https://gitlab.com'})
        res = SimpleNamespace(id='r', resource_type='gitlab_project', external_id='278964', name='gitlab-org/gitlab', url='https://gitlab.com/gitlab-org/gitlab')
        row = SimpleNamespace(connection_id='c', resource_id='r', payload={'source':'gitlab','issue_iid':'640283','issue_project_id':'278964'}, external_url='https://gitlab.com/gitlab-org/gitlab/-/work_items/640283')
        self.assertEqual(row.external_url, _story_item_url(row, res, conn))
        row.external_url = 'https://gitlab.com/gitlab-org/gitlab/-/issues/640283'
        self.assertEqual(row.external_url, _story_item_url(row, res, conn))
        for url in ('https://gitlab.com/other/gitlab/-/issues/640283', 'https://gitlab.com/gitlab-org/gitlab/-/issues/4', 'https://gitlab.com/gitlab-org/gitlab/-/issues/640283?token=x', 'https://evil.test/gitlab-org/gitlab/-/issues/640283'):
            row.external_url = url
            self.assertIsNone(_story_item_url(row, res, conn))
        row.external_url = 'https://gitlab.com/gitlab-org/gitlab/-/issues/640283'
        res.external_id = 'different'
        self.assertIsNone(_story_item_url(row, res, conn))

    def test_connect_select_import_disconnect_and_switch_account(self):
        other = self.connect("unrelated", "other")
        first = self.connect()
        self.assertEqual(409, self.client.post(f"/api/integrations/{first['id']}/sync").status_code)
        run = self.select_and_queue(first)
        item = IngestedRecord("fixture", "one", "Old account", None, {"account": "one"})
        with patch("app.integration_ingestion.fetch_selected_records", return_value={first["resources"][0]["id"]: [item]}):
            result = sync_integration.run(run)
        self.assertEqual("completed", result["status"])
        with self.sessions() as db:
            db.add(ProviderIdentityMapping(workspace_id="w", project_id="p", connection_id=first["id"],
                provider_identity_hash="fixture-hash", user_id="u"))
            db.add(GitHubUserIdentity(connection_id=first["id"], user_id="u", provider_identity_hash="a" * 64,
                                      authorized_repository_ids=["55"]))
            db.commit()
            self.assertEqual(1, db.scalar(select(func.count()).select_from(SourceRecord)))
        response = self.client.delete(f"/api/integrations/{first['id']}")
        self.assertEqual(200, response.status_code, response.text)
        with self.sessions() as db:
            old = db.get(IntegrationConnection, first["id"])
            self.assertEqual(("disconnected", "", {}, ""), (old.status, old.credential_ciphertext, old.settings, old.auth_type))
            for model in (SourceRecord, IntegrationResource, IntegrationSyncRun, ProviderIdentityMapping, GitHubUserIdentity):
                self.assertEqual(0, db.scalar(select(func.count()).select_from(model).where(model.connection_id == old.id)))
            self.assertEqual("connected", db.get(IntegrationConnection, other["id"]).status)
        second = self.connect("two")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual("two/repo", second["resources"][0]["external_id"])
        run = self.select_and_queue(second)
        item = IngestedRecord("fixture", "two", "New account", None, {"account": "two"})
        with patch("app.integration_ingestion.fetch_selected_records", return_value={second["resources"][0]["id"]: [item]}):
            self.assertEqual("completed", sync_integration.run(run)["status"])
        with self.sessions() as db:
            rows = db.scalars(select(SourceRecord).where(SourceRecord.project_id == "p")).all()
            self.assertEqual(["two"], [row.payload["account"] for row in rows])
            self.assertEqual({second["id"]}, {row.connection_id for row in rows})
            self.assertNotIn("installation_id", json.dumps([event.details for event in db.scalars(select(AuditEvent))]))

    def test_cancel_then_late_callback_and_retry(self):
        state = self.start()
        response = self.client.post("/api/projects/p/integrations/github-app/cancel", json={"state": state})
        self.assertEqual({"status": "cancelled"}, response.json())
        with patch("app.integration_api.discover_installation") as discover:
            response = self.client.get("/api/integrations/github-app/setup", params={
                "state": state, "installation_id": "one", "setup_action": "install"})
        discover.assert_not_called()
        self.assertIn("state_used", response.headers["location"])
        self.assertEqual("one", self.connect()["account_name"])

    def test_invalid_expired_and_replayed_callback(self):
        response = self.client.get("/api/integrations/github-app/setup", params={"state": "unknown"})
        self.assertIn("invalid_state", response.headers["location"])
        state = self.start()
        with self.sessions() as db:
            attempt = db.scalar(select(GitHubAppInstallAttempt).where(
                GitHubAppInstallAttempt.state_hash == hashlib.sha256(state.encode()).hexdigest()))
            attempt.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        response = self.client.get("/api/integrations/github-app/setup", params={"state": state})
        self.assertIn("expired", response.headers["location"])
        response = self.client.get("/api/integrations/github-app/setup", params={"state": state})
        self.assertIn("state_used", response.headers["location"])

    def test_missing_encryption_configuration_fails_before_persisting_attempt(self):
        with patch("app.credential_vault.INTEGRATION_ENCRYPTION_KEY", ""):
            response = self.client.post("/api/projects/p/integrations/github-app/install", json={})
        self.assertEqual(503, response.status_code)
        with self.sessions() as db:
            self.assertEqual(0, db.scalar(select(func.count()).select_from(GitHubAppInstallAttempt)))

    def test_foreign_resource_and_project_are_rejected(self):
        first, other = self.connect(), self.connect("other", "other")
        response = self.client.patch(f"/api/integrations/{first['id']}/resources",
            json={"resource_ids": [other["resources"][0]["id"]]})
        self.assertEqual(422, response.status_code)
        self.app.dependency_overrides[current_principal] = lambda: Principal(subject="test:outsider", display_name="Outsider")
        self.assertEqual(404, self.client.post("/api/projects/p/integrations/github-app/install", json={}).status_code)

    def test_provider_import_failure_and_retry(self):
        connection = self.connect()
        run = self.select_and_queue(connection)
        with patch("app.integration_ingestion.fetch_selected_records", side_effect=ConnectorError("token_revoked", "Reconnect")):
            self.assertEqual("failed", sync_integration.run(run)["status"])
        response = self.client.get("/api/projects/p/integrations")
        current = next(c for c in response.json()["connections"] if c["id"] == connection["id"])
        self.assertEqual("token_revoked", current["last_error_code"])
        self.assertEqual("failed", current["latest_sync"]["status"])
        run = self.select_and_queue(connection)
        with patch("app.integration_ingestion.fetch_selected_records", return_value={}):
            self.assertEqual("completed", sync_integration.run(run)["status"])

    def test_pending_sbom_is_automatically_resumed_without_overlapping_imports(self):
        schedule = celery_app.conf.beat_schedule["github-pending-sbom"]
        self.assertEqual(30.0, schedule["schedule"])
        self.assertEqual({"pending_sbom_only": True}, schedule["kwargs"])
        connection = self.connect()
        resource_id = connection["resources"][0]["id"]
        run = self.select_and_queue(connection)
        report_id = "4bab1a7e-da63-4828-9488-44e0e01a7c1b"
        pending = IngestedRecord("github_dependency_graph", "one/repo", "SBOM", None,
            {"status": "pending", "report_id": report_id})
        with patch("app.integration_ingestion.fetch_selected_records", return_value={resource_id: [pending]}):
            self.assertEqual("completed", sync_integration.run(run)["status"])
        with patch("app.worker.sync_integration.delay") as queue:
            self.assertEqual({"queued": 1}, poll_github_artifacts.run(pending_sbom_only=True))
            next_run = queue.call_args.args[0]
            self.assertEqual({"queued": 0}, poll_github_artifacts.run(pending_sbom_only=True))
            self.assertEqual(1, queue.call_count)
        completed = IngestedRecord("github_dependency_graph", "one/repo", "SBOM", None,
            {"status": "completed", "component_count": 2})
        with patch("app.integration_ingestion.fetch_selected_records", return_value={resource_id: [completed]}) as fetch:
            self.assertEqual("completed", sync_integration.run(next_run)["status"])
            self.assertEqual({resource_id: report_id}, fetch.call_args.kwargs["pending_github_sbom_report_ids"])
        self.assertEqual({"queued": 0}, poll_github_artifacts.run(pending_sbom_only=True))
        with self.sessions() as db:
            row = db.scalar(select(SourceRecord).where(SourceRecord.connection_id == connection["id"]))
            self.assertEqual(2, row.payload["component_count"])

    def test_dependency_graph_sync_records_change_history_between_completed_graphs(self):
        connection = self.connect()
        resource_id = connection["resources"][0]["id"]

        def graph(*packages):
            return IngestedRecord("github_dependency_graph", "one/repo", "SBOM", None, {
                "source": "github", "status": "completed", "dependency_graph": {
                    "schema_version": 1, "node_count": len(packages), "edge_count": 0, "relationships_declared": True,
                    "nodes": [{"id": f"n{index}", "name": name, "version": version, "type": "library", "group": "", "ecosystem": "npm"}
                              for index, (name, version) in enumerate(packages)],
                    "edges": [], "nodes_truncated": False, "edges_truncated": False}})

        for record in (graph(("react", "18.3.1")), graph(("react", "19.0.0"), ("vite", "7.0.0"))):
            run = self.select_and_queue(connection)
            with patch("app.integration_ingestion.fetch_selected_records", return_value={resource_id: [record]}):
                self.assertEqual("completed", sync_integration.run(run)["status"])
        with self.sessions() as db:
            row = db.scalar(select(SourceRecord).where(SourceRecord.connection_id == connection["id"],
                SourceRecord.object_type == "github_dependency_graph"))
            history = row.payload["graph_history"]
        self.assertEqual(1, history["comparisons"])
        self.assertEqual(["vite (npm)"], history["entries"][0]["added"])
        self.assertEqual([{"package": "react (npm)", "from": "18.3.1", "to": "19.0.0"}], history["entries"][0]["version_changed"])

    def test_pending_sbom_scheduler_ignores_unselected_and_disconnected_sources(self):
        connection = self.connect()
        with self.sessions() as db:
            db.add(SourceRecord(workspace_id="w", project_id="p", connection_id=connection["id"],
                resource_id=connection["resources"][0]["id"], object_type="github_dependency_graph",
                external_id="one/repo", title="SBOM", payload={"status": "pending", "report_id": "test-only-id"}))
            db.commit()
        self.assertEqual({"queued": 0}, poll_github_artifacts.run(pending_sbom_only=True))
        self.assertEqual(200, self.client.delete(f"/api/integrations/{connection['id']}").status_code)
        self.assertEqual({"queued": 0}, poll_github_artifacts.run(pending_sbom_only=True))

    def test_abandoned_syncs_expire_without_deleting_evidence_or_recent_runs(self):
        connection = self.connect()
        run = self.select_and_queue(connection)
        with self.sessions() as db:
            old = db.get(IntegrationSyncRun, run)
            old.status = 'running'
            old.started_at = datetime.now(timezone.utc) - timedelta(hours=2)
            db.add_all([IntegrationSyncRun(id='recent', connection_id=connection['id'], status='running'),
                IntegrationSyncRun(id='old-queued', connection_id=connection['id'], status='queued',
                    started_at=datetime.now(timezone.utc) - timedelta(hours=2)),
                SourceRecord(workspace_id='w', project_id='p', connection_id=connection['id'],
                    resource_id=connection['resources'][0]['id'], object_type='fixture', external_id='kept', title='Kept')])
            db.commit()
        self.assertEqual({'expired': 2}, expire_abandoned_integration_syncs.run())
        self.assertEqual({'expired': 0}, expire_abandoned_integration_syncs.run())
        with self.sessions() as db:
            self.assertEqual(('failed', 'sync_abandoned'), (db.get(IntegrationSyncRun, run).status, db.get(IntegrationSyncRun, run).error_code))
            self.assertEqual('running', db.get(IntegrationSyncRun, 'recent').status)
            self.assertEqual(1, db.scalar(select(func.count()).select_from(SourceRecord)))
            event = db.scalar(select(AuditEvent).where(AuditEvent.action == 'integration.sync_abandoned'))
            self.assertNotIn('credential', json.dumps(event.details))
        self.assertEqual(60.0, celery_app.conf.beat_schedule['integration-sync-recovery']['schedule'])

    def test_expired_worker_cannot_publish_late_results_or_errors(self):
        for late_error in (False, True):
            connection = self.connect('late-' + str(late_error))
            run = self.select_and_queue(connection)
            def expire_while_fetching(*args, **kwargs):
                with self.sessions() as db:
                    db.get(IntegrationSyncRun, run).started_at = datetime.now(timezone.utc) - timedelta(hours=2)
                    db.commit()
                self.assertEqual({'expired': 1}, expire_abandoned_integration_syncs.run())
                with self.sessions() as db:
                    db.get(IntegrationConnection, connection['id']).last_error_code = 'newer-run-marker'
                    db.commit()
                if late_error:
                    raise ConnectorError('late-error', 'Late provider error')
                return {connection['resources'][0]['id']: [IngestedRecord('fixture', 'late', 'Late', None, {})]}
            with patch('app.integration_ingestion.fetch_selected_records', side_effect=expire_while_fetching):
                self.assertEqual('cancelled', sync_integration.run(run)['status'])
            with self.sessions() as db:
                self.assertEqual('sync_abandoned', db.get(IntegrationSyncRun, run).error_code)
                self.assertEqual('newer-run-marker', db.get(IntegrationConnection, connection['id']).last_error_code)
                self.assertEqual(0, db.scalar(select(func.count()).select_from(SourceRecord)))
            with patch('app.worker.sync_integration.delay') as queue:
                poll_github_artifacts.run()
                self.assertTrue(queue.called)
            self.assertEqual(200, self.client.delete(f"/api/integrations/{connection['id']}").status_code)

    def test_disconnect_consumes_processing_approval_before_late_callback(self):
        connection = self.connect()
        state = self.start()
        with self.sessions() as db:
            attempt = db.scalar(select(GitHubAppInstallAttempt).where(
                GitHubAppInstallAttempt.state_hash == hashlib.sha256(state.encode()).hexdigest()))
            attempt.status = "processing"
            db.commit()
        self.assertEqual(200, self.client.delete(f"/api/integrations/{connection['id']}").status_code)
        with self.sessions() as db:
            self.assertEqual("cancelled", db.get(GitHubAppInstallAttempt, attempt.id).status)
        with patch("app.integration_api.discover_installation") as discover:
            response = self.client.get("/api/integrations/github-app/setup", params={
                "state": state, "installation_id": "one", "setup_action": "install"})
        self.assertIn("state_used", response.headers["location"])
        discover.assert_not_called()

    def test_disconnect_during_import_does_not_restore_old_records(self):
        connection = self.connect()
        run = self.select_and_queue(connection)
        def disconnect_while_fetching(*args, **kwargs):
            self.assertEqual(200, self.client.delete(f"/api/integrations/{connection['id']}").status_code)
            return {connection["resources"][0]["id"]: [IngestedRecord("fixture", "late", "Late", None, {})]}
        with patch("app.integration_ingestion.fetch_selected_records", side_effect=disconnect_while_fetching):
            self.assertEqual("cancelled", sync_integration.run(run)["status"])
        with self.sessions() as db:
            self.assertEqual(0, db.scalar(select(func.count()).select_from(SourceRecord)))
            self.assertIsNone(db.get(IntegrationSyncRun, run))

    def test_queue_failure_is_persisted_and_can_be_retried(self):
        connection = self.connect()
        self.client.patch(f"/api/integrations/{connection['id']}/resources",
            json={"resource_ids": [connection["resources"][0]["id"]]})
        with patch("app.worker.sync_integration.delay", side_effect=RuntimeError("broker unavailable")):
            response = self.client.post(f"/api/integrations/{connection['id']}/sync")
        self.assertEqual(503, response.status_code)
        with self.sessions() as db:
            run = db.scalar(select(IntegrationSyncRun))
            self.assertEqual(("failed", "sync_queue_unavailable"), (run.status, run.error_code))
        self.assertTrue(self.select_and_queue(connection))

    def test_unconfigured_oauth_provider_does_not_accept_customer_secrets(self):
        with patch("app.integration_api.provider_is_configured", return_value=False):
            response = self.client.post("/api/projects/p/integrations/slack/oauth/start", json={})
        self.assertEqual(503, response.status_code)
        response = self.client.post("/api/projects/p/integrations/slack/oauth/start",
            json={"context": {"client_secret": "test-only-secret"}})
        self.assertEqual(422, response.status_code)
