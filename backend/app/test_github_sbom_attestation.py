import copy
import hashlib
import json
import logging
import subprocess
import time
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from httpx import Client, MockTransport, Response

from app.github_sbom_attestation import GITHUB_RELEASE_SIGNER, _redact_release_downloads, download_sbom_release_asset, verify_sbom_release_asset


class GitHubSBOMAttestationTests(unittest.TestCase):
    def setUp(self):
        self.content = json.dumps({"spdxVersion": "SPDX-2.3", "packages": [{"name": "fixture", "SPDXID": "SPDXRef-Fixture"}]}).encode()
        self.digest = hashlib.sha256(self.content).hexdigest()
        self.asset = {"id": 7, "name": "fixture.spdx.json", "size": len(self.content), "digest": "sha256:" + self.digest}
        self.verification = {"verificationResult": {
            "signature": {"certificate": {"certificateIssuer": "GitHub release issuer", "subjectAlternativeName": GITHUB_RELEASE_SIGNER}},
            "verifiedTimestamps": [{"timestamp": "2026-10-27T04:00:00Z"}],
            "statement": {"_type": "https://in-toto.io/Statement/v1", "predicateType": "https://in-toto.io/attestation/release/v0.2",
                "predicate": {"repository": "fixture/repo", "tag": "test-tag", "databaseId": "3"},
                "subject": [{"name": self.asset["name"], "digest": {"sha256": self.digest}}]},
        }}

    def verify(self, **kwargs):
        return verify_sbom_release_asset(kwargs.get("content", self.content), kwargs.get("asset", self.asset), "fixture/repo", kwargs.get("tag", "test-tag"), 3, kwargs.get("token", "secret-fixture-token"), **({"deadline": kwargs["deadline"]} if "deadline" in kwargs else {}))

    def test_verified_metadata_is_digest_bound_and_contains_no_contents_or_token(self):
        with patch("app.github_sbom_attestation.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(self.verification))) as run:
            result = self.verify()
        self.assertEqual(result["sha256"], self.digest)
        self.assertEqual(result["component_count"], 1)
        self.assertEqual(result["signer"], GITHUB_RELEASE_SIGNER)
        self.assertEqual(run.call_args.kwargs["env"]["GH_TOKEN"], "secret-fixture-token")
        self.assertIn("--", run.call_args.args[0])
        self.assertNotIn("secret-fixture-token", json.dumps(result))
        self.assertNotIn("packages", result)

    def test_foreign_repository_tag_release_signer_or_subject_fails(self):
        for key in ("repository", "tag", "release", "signer", "digest", "name", "predicate", "timestamp", "duplicate"):
            with self.subTest(key=key):
                value = copy.deepcopy(self.verification)
                verification = value["verificationResult"]
                statement = verification["statement"]
                if key == "repository": statement["predicate"]["repository"] = "other/repo"
                elif key == "tag": statement["predicate"]["tag"] = "other-tag"
                elif key == "release": statement["predicate"]["databaseId"] = "99"
                elif key == "signer": verification["signature"]["certificate"]["subjectAlternativeName"] = "https://other.example"
                elif key == "digest": statement["subject"][0]["digest"]["sha256"] = "0" * 64
                elif key == "name": statement["subject"][0]["name"] = "other.spdx.json"
                elif key == "predicate": statement["predicateType"] = "https://slsa.dev/provenance/v1"
                elif key == "timestamp": verification["verifiedTimestamps"] = []
                else: statement["subject"].append(copy.deepcopy(statement["subject"][0]))
                with patch("app.github_sbom_attestation.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(value))):
                    with self.assertRaisesRegex(ValueError, "verified_identity_mismatch"):
                        self.verify()

    def test_cyclonedx_uses_the_existing_sbom_parser(self):
        content = json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.6", "components": [{"type": "library", "name": "fixture"}]}).encode()
        digest = hashlib.sha256(content).hexdigest()
        asset = {**self.asset, "size": len(content), "digest": "sha256:" + digest}
        value = copy.deepcopy(self.verification)
        value["verificationResult"]["statement"]["subject"][0]["digest"]["sha256"] = digest
        with patch("app.github_sbom_attestation.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(value))):
            result = self.verify(content=content, asset=asset)
        self.assertEqual(result["sbom_format"], "cyclonedx")
        self.assertEqual(result["component_count"], 1)

    def test_invalid_or_missing_document_and_asset_identity_never_reach_cli(self):
        for content, change in [(b"not json", {}), (b"{}", {}), (self.content, {"id": True}), (self.content, {"name": "../fixture.spdx.json"}), (self.content, {"digest": "sha256:" + "0" * 64}), (self.content, {"size": True})]:
            with self.subTest(change=change), patch("app.github_sbom_attestation.subprocess.run") as run:
                asset = {**self.asset, "size": len(content), "digest": "sha256:" + hashlib.sha256(content).hexdigest(), **change}
                with self.assertRaises(ValueError): self.verify(content=content, asset=asset)
                run.assert_not_called()

    def test_missing_token_expired_budget_cli_failure_and_malformed_output_fail_closed(self):
        for kwargs in ({"token": ""}, {"deadline": 0}):
            with patch("app.github_sbom_attestation.subprocess.run") as run:
                with self.assertRaisesRegex(ValueError, "verification_unavailable"): self.verify(**kwargs)
                run.assert_not_called()
        for result in (SimpleNamespace(returncode=1, stdout=""), SimpleNamespace(returncode=0, stdout="{}"), SimpleNamespace(returncode=0, stdout="not json")):
            with patch("app.github_sbom_attestation.subprocess.run", return_value=result):
                with self.assertRaises(ValueError): self.verify()
        with patch("app.github_sbom_attestation.subprocess.run", side_effect=subprocess.TimeoutExpired("gh", 1)):
            with self.assertRaisesRegex(ValueError, "verification_unavailable"): self.verify()

    def test_signed_download_receives_neither_provider_token_nor_api_cookie(self):
        def api(request):
            self.assertEqual(request.url.host, "api.github.com")
            self.assertEqual(request.headers["authorization"], "Bearer fixture-token")
            return Response(302, headers={"location": "https://release-assets.githubusercontent.com/fixture?signature=hidden", "set-cookie": "api-cookie=private; Path=/"})
        def anonymous(request):
            self.assertNotIn("authorization", request.headers)
            self.assertNotIn("cookie", request.headers)
            return Response(200, content=self.content)
        clients = [Client(transport=MockTransport(api)), Client(transport=MockTransport(anonymous))]
        with patch("app.github_sbom_attestation.httpx.Client", side_effect=clients):
            self.assertEqual(download_sbom_release_asset("fixture/repo", self.asset, "fixture-token"), self.content)

    def test_invalid_download_hosts_and_provider_denial_never_receive_anonymous_requests(self):
        for location in ("https://other.example/file", "http://release-assets.githubusercontent.com/file", "https://user:pass@release-assets.githubusercontent.com/file", "https://release-assets.githubusercontent.com:444/file", "https://release-assets.githubusercontent.com:invalid/file", "https://release-assets.githubusercontent.com/file#fragment"):
            client = Client(transport=MockTransport(lambda request: Response(302, headers={"location": location})))
            with self.subTest(location=location), patch("app.github_sbom_attestation.httpx.Client", return_value=client) as factory:
                with self.assertRaisesRegex(ValueError, "sbom_asset_download_"):
                    download_sbom_release_asset("fixture/repo", self.asset, "fixture-token")
                self.assertEqual(factory.call_count, 1)
        client = Client(transport=MockTransport(lambda request: Response(403)))
        with patch("app.github_sbom_attestation.httpx.Client", return_value=client):
            with self.assertRaisesRegex(ValueError, "download_unavailable"):
                download_sbom_release_asset("fixture/repo", self.asset, "fixture-token")

    def test_downloads_require_exact_size_and_unexpired_budget(self):
        for content in (self.content + b"extra", self.content[:-1]):
            client = Client(transport=MockTransport(lambda request: Response(200, content=content)))
            with patch("app.github_sbom_attestation.httpx.Client", return_value=client):
                with self.assertRaisesRegex(ValueError, "download_size_mismatch"):
                    download_sbom_release_asset("fixture/repo", self.asset, "fixture-token")
        with patch("app.github_sbom_attestation.httpx.Client") as factory:
            with self.assertRaisesRegex(ValueError, "budget_exhausted"):
                download_sbom_release_asset("fixture/repo", self.asset, "fixture-token", deadline=0)
            factory.assert_not_called()

    def test_signed_download_urls_are_redacted_from_httpx_logs(self):
        record = logging.LogRecord("httpx", logging.INFO, "fixture", 1, "GET %s", ("https://release-assets.githubusercontent.com/private?signature=hidden",), None)
        self.assertTrue(_redact_release_downloads(record))
        self.assertNotIn("signature=hidden", record.getMessage())
        self.assertIn("[GitHub release asset download]", record.getMessage())


class GitHubSBOMSourceInventoryTests(unittest.TestCase):
    def setUp(self):
        from app.integration_ingestion import _record
        self.asset = {"id": 7, "name": "fixture.spdx.json", "size": 12, "state": "uploaded"}
        self.release = _record("release_attestation", "123", "Test release", {
            "source": "github_attestation", "tag_name": "test-tag", "status": "verified",
            "verified": True, "verification_method": "gh_release_verify", "verified_at": "2026-10-27T04:00:00Z",
        }, created="2026-10-27T03:00:00Z", updated="2026-10-27T04:00:00Z")
        self.marker = _record("github_release_attestation_sync", "fixture/repo", "Release inventory", {
            "source": "github_attestation", "status": "completed", "verification_inventory_complete": True,
            "checked_release_ids": ["123"], "verified_release_ids": ["123"], "unsigned_release_ids": [],
            "checked_count": 1, "verification_window_limit": 5,
        })
        self.inventory = _record("release_sync", "fixture/repo", "Release inventory", {"source":"github","status":"completed","inventory_complete":True,"release_ids":["123"]})
        self.records = [self.release, self.marker, self.inventory]
        self.metadata = {"source": "github_release_sbom_asset", "status": "verified", "asset_id": "7", "release_id": "123", "sha256": "a" * 64, "verified_at": "2026-10-27T04:00:00Z"}

    def collect(self, assets=None, *, status=200, headers=None, deadline=None, records=None):
        from app.integration_ingestion import _github_sbom_attestation_records
        client = Client(transport=MockTransport(lambda request: Response(status, json=[self.asset] if assets is None else assets, headers=headers or {})))
        with client:
            return _github_sbom_attestation_records(client, "fixture/repo", "secret-fixture-token", self.records if records is None else records, deadline=deadline if deadline is not None else time.monotonic() + 60)

    def test_complete_verified_inventory_retains_metadata_and_exact_asset_ids(self):
        with patch("app.integration_ingestion.download_sbom_release_asset", return_value=b"fixture") as download, patch("app.integration_ingestion.verify_sbom_release_asset", return_value=self.metadata) as verify:
            result = self.collect()
        self.assertEqual(["sbom_attestation", "github_sbom_attestation_sync"], [row.object_type for row in result])
        self.assertEqual("123:7", result[0].external_id)
        self.assertIsNotNone(result[0].source_created_at)
        self.assertEqual(["123:7"], result[-1].payload["verified_asset_ids"])
        self.assertTrue(result[-1].payload["verification_inventory_complete"])
        self.assertEqual(1, download.call_count)
        self.assertEqual(1, verify.call_count)
        self.assertNotIn("secret-fixture-token", json.dumps([row.payload for row in result]))

    def test_complete_empty_and_unrelated_asset_inventories_produce_real_zero(self):
        for assets in ([], [{**self.asset, "name": "application.bin"}]):
            with patch("app.integration_ingestion.download_sbom_release_asset") as download:
                result = self.collect(assets)
            self.assertEqual(1, len(result))
            self.assertEqual("completed", result[-1].payload["status"])
            self.assertEqual(0, result[-1].payload["verified_asset_count"])
            download.assert_not_called()

    def test_explicitly_unsigned_assets_are_excluded_without_cryptographic_claims(self):
        self.release.payload.update(status="unsigned", verified=False, immutable=False, verification_method="github_release_metadata")
        self.marker.payload.update(verified_release_ids=[], unsigned_release_ids=["123"])
        with patch("app.integration_ingestion.download_sbom_release_asset") as download:
            result = self.collect()
        self.assertEqual(0, result[-1].payload["verified_asset_count"])
        self.assertEqual(["123:7"], result[-1].payload["unsigned_asset_ids"])
        self.assertTrue(result[-1].payload["verification_inventory_complete"])
        download.assert_not_called()

    def test_partial_invalid_duplicate_and_over_limit_inventories_are_unavailable(self):
        cases = [([self.asset], {"link": '<https://api.github.com/next>; rel="next"'}),
                 ([self.asset, self.asset], {}), ([{**self.asset, "name": "../fixture.spdx.json"}], {}),
                 ([{**self.asset, "id": number} for number in range(1, 7)], {})]
        for assets, headers in cases:
            with self.subTest(assets=len(assets)), patch("app.integration_ingestion.download_sbom_release_asset") as download:
                result = self.collect(assets, headers=headers)
            self.assertEqual(1, len(result))
            self.assertEqual("unavailable", result[-1].payload["status"])
            self.assertIsNone(result[-1].payload["verified_asset_count"])
            download.assert_not_called()

    def test_missing_parent_denied_provider_and_expired_budget_are_not_zero(self):
        for kwargs in ({"records": []}, {"records": [self.release,self.marker]}, {"status": 403}, {"deadline": 0}):
            result = self.collect(**kwargs)
            self.assertEqual("unavailable", result[-1].payload["status"])
            self.assertIsNone(result[-1].payload["verified_asset_count"])

    def test_failed_second_candidate_does_not_publish_partial_verified_count(self):
        with patch("app.integration_ingestion.download_sbom_release_asset", return_value=b"fixture"), patch("app.integration_ingestion.verify_sbom_release_asset", side_effect=[self.metadata, ValueError("sbom_asset_verification_failed")]):
            result = self.collect([self.asset, {**self.asset, "id": 8, "name": "second.spdx.json"}])
        self.assertEqual(1, len(result))
        self.assertEqual([], result[-1].payload["verified_asset_ids"])
        self.assertIsNone(result[-1].payload["verified_asset_count"])

    def test_all_repository_core_passes_finish_before_sbom_passes(self):
        from app.integration_ingestion import fetch_selected_records
        resources = [SimpleNamespace(id=name, external_id=f"fixture/{name}", resource_type="repository") for name in ("first", "second")]
        events = []
        def core(client, resource, credentials, **kwargs):
            events.append(("core", resource.id))
            return []
        def sbom(client, repo, token, records, **kwargs):
            events.append(("sbom", repo.split("/")[-1]))
            return []
        with patch("app.integration_ingestion._github_records", side_effect=core), patch("app.integration_ingestion._github_sbom_attestation_records", side_effect=sbom):
            fetch_selected_records(SimpleNamespace(provider="github", auth_type="personal_access_token"), resources, {"personal_access_token": "secret"}, verify_github_release_attestations=True)
        self.assertEqual([("core", "first"), ("core", "second"), ("sbom", "first"), ("sbom", "second")], events)

    def test_preview_fetch_does_not_start_sbom_verification(self):
        from app.integration_ingestion import fetch_selected_records
        resource = SimpleNamespace(id="first", external_id="fixture/first", resource_type="repository")
        with patch("app.integration_ingestion._github_records", return_value=[]), patch("app.integration_ingestion._github_sbom_attestation_records") as sbom:
            fetch_selected_records(SimpleNamespace(provider="github", auth_type="personal_access_token"), [resource], {"personal_access_token": "secret"})
        sbom.assert_not_called()


class GitHubSBOMMetricTests(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from app.database import Base
        from app.models import User, Workspace, Project, IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(self.engine, tables=[model.__table__ for model in (User, Workspace, Project, IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord)])
        self.db = Session(self.engine)
        self.now = datetime.now(timezone.utc)
        self.user = User(id="sbom-user", subject="sbom-user", display_name="SBOM reader", role="Admin")
        self.workspace = Workspace(id="sbom-workspace", name="SBOM workspace", slug="sbom-workspace")
        self.db.add_all([self.user, self.workspace])
        self.db.flush()
        self.project, self.connection, self.resource, self.sync, self.parent, self.release, self.marker, self.asset = self.add_project("first", "123", "7")

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def add_project(self, name, release_id, asset_id):
        from app.models import Project, IntegrationConnection, IntegrationResource, IntegrationSyncRun, SourceRecord
        project = Project(id=f"sbom-{name}", workspace_id=self.workspace.id, name=f"SBOM {name}", slug=f"sbom-{name}")
        connection = IntegrationConnection(id=f"sbom-connection-{name}", workspace_id=self.workspace.id, project_id=project.id, created_by=self.user.id, provider="github", external_account_id=f"fixture/{name}", auth_type="github_app", credential_ciphertext="encrypted", status="connected")
        resource = IntegrationResource(id=f"sbom-resource-{name}", connection_id=connection.id, resource_type="repository", external_id=f"fixture/{name}", name=f"fixture/{name}", selected=True, metadata_json={})
        sync = IntegrationSyncRun(id=f"sbom-sync-{name}", connection_id=connection.id, status="completed", started_at=self.now-timedelta(minutes=1), completed_at=self.now+timedelta(seconds=2))
        common = {"workspace_id":self.workspace.id,"project_id":project.id,"connection_id":connection.id,"resource_id":resource.id}
        parent = SourceRecord(**common,id=f"sbom-parent-{name}",object_type="github_release_attestation_sync",external_id=resource.external_id,source_updated_at=self.now,payload={"source":"github_attestation","status":"completed","verification_inventory_complete":True,"checked_release_ids":[release_id],"verified_release_ids":[release_id],"unsigned_release_ids":[],"checked_count":1,"verification_window_limit":5})
        release = SourceRecord(**common,id=f"sbom-release-{name}",object_type="release_attestation",external_id=release_id,source_updated_at=self.now,payload={"source":"github_attestation","status":"verified","verified":True,"verification_method":"gh_release_verify","tag_name":"test-tag","verified_at":self.now.isoformat()})
        key = release_id+":"+asset_id
        marker = SourceRecord(**common,id=f"sbom-marker-{name}",object_type="github_sbom_attestation_sync",external_id=resource.external_id,source_updated_at=self.now+timedelta(seconds=2),payload={"source":"github_release_sbom_asset","status":"completed","verification_inventory_complete":True,"checked_release_ids":[release_id],"candidate_asset_ids":[key],"verified_asset_ids":[key],"unsigned_asset_ids":[],"verified_asset_count":1,"verification_window_limit":5,"asset_inventory_limit":100,"candidate_limit":5,"naming_policy":"declared_json_sbom_names_v1"})
        asset = SourceRecord(**common,id=f"sbom-asset-{name}",object_type="sbom_attestation",external_id=key,source_updated_at=self.now+timedelta(seconds=1),payload={"source":"github_release_sbom_asset","status":"verified","repository":resource.external_id,"tag_name":"test-tag","release_id":release_id,"asset_id":asset_id,"asset_name":"fixture.spdx.json","sha256":"a"*64,"size_bytes":100,"sbom_format":"spdx","format_version":"SPDX-2.3","component_count":1,"verification_method":"gh_release_verify_asset","signer":GITHUB_RELEASE_SIGNER,"predicate_type":"https://in-toto.io/attestation/release/v0.2","verified_at":(self.now+timedelta(seconds=1)).isoformat()})
        self.db.add_all([project,connection,resource,sync,parent,release,marker,asset])
        self.db.add(SourceRecord(**common,id=f"sbom-inventory-{name}",object_type="release_sync",external_id=resource.external_id,source_updated_at=self.now-timedelta(seconds=1),payload={"source":"github","status":"completed","inventory_complete":True,"release_ids":[release_id]}))
        self.db.flush()
        return project,connection,resource,sync,parent,release,marker,asset

    def card(self, workspace=False):
        from app.project_card_metrics import _live_workspace_source_rows, _metric_value, _workspace_metric_value
        self.db.flush()
        return _workspace_metric_value(self.db,self.workspace,"SBOM Attestation") if workspace else _metric_value(self.db,self.project,"SBOM Attestation",_live_workspace_source_rows(self.db,self.workspace.id))

    def test_project_and_workspace_use_only_their_selected_verified_assets(self):
        peer = self.add_project("peer", "124", "8")
        project,workspace = self.card(),self.card(True)
        self.assertEqual("1",project["metric"]["value"])
        self.assertEqual("2",workspace["metric"]["value"])
        self.assertEqual(self.project.id,project["provenance"]["project_id"])
        self.assertIsNone(workspace["provenance"]["project_id"])
        self.assertEqual({self.project.id,peer[0].id},{entry["project_id"] for entry in workspace["sbom_attestations"]})
        self.assertEqual([self.project.id],[entry["project_id"] for entry in project["sbom_attestations"]])
        self.assertIn("not build provenance",project["description"])

    def test_sbom_and_artifact_signing_card_reads_the_same_verified_inventory(self):
        from app.project_card_metrics import _live_workspace_source_rows, _metric_value
        self.db.flush()
        result = _metric_value(self.db,self.project,"SBOM & Artifact Signing",_live_workspace_source_rows(self.db,self.workspace.id))
        self.assertEqual("1",result["metric"]["value"])
        self.assertEqual("signed and verified SBOM release assets",result["metric"]["label"])
        self.assertEqual("SBOM & Artifact Signing",result["title"])
        self.assertEqual([self.project.id],[entry["project_id"] for entry in result["sbom_attestations"]])
        self.assertIn({"label":"Declared unsigned assets","value":"0"},result["details"])
        self.marker.payload = {**self.marker.payload,"status":"unavailable","verification_inventory_complete":False}
        self.assertEqual("N/A",_metric_value(self.db,self.project,"SBOM & Artifact Signing",_live_workspace_source_rows(self.db,self.workspace.id))["metric"]["value"])

    def test_complete_empty_inventory_is_zero_even_with_old_verified_rows(self):
        self.marker.payload = {**self.marker.payload,"candidate_asset_ids":[],"verified_asset_ids":[],"verified_asset_count":0}
        result = self.card()
        self.assertEqual("0",result["metric"]["value"])
        self.assertEqual([],result["sbom_attestations"])

    def test_workspace_incomplete_peer_does_not_poison_the_selected_project(self):
        peer = self.add_project("peer", "124", "8")
        peer[6].payload = {**peer[6].payload,"status":"unavailable","verification_inventory_complete":False}
        self.assertEqual("1",self.card()["metric"]["value"])
        self.assertEqual("N/A",self.card(True)["metric"]["value"])
        peer[1].status = "disconnected"
        self.assertEqual("1",self.card(True)["metric"]["value"])

    def test_incomplete_marker_missing_row_and_failed_latest_sync_never_reuse_old_count(self):
        original = copy.deepcopy(self.marker.payload)
        self.marker.payload = {**original,"status":"unavailable","verification_inventory_complete":False,"verified_asset_count":None}
        self.assertEqual("N/A",self.card()["metric"]["value"])
        self.marker.payload = original
        self.sync.status = "running"
        self.assertEqual("N/A",self.card()["metric"]["value"])
        self.sync.status = "completed"
        self.db.delete(self.asset)
        self.assertEqual("N/A",self.card()["metric"]["value"])

    def test_stale_future_and_mismatched_release_window_are_unavailable(self):
        for date in (self.now-timedelta(days=2),self.now+timedelta(days=1)):
            self.marker.source_updated_at = date
            self.assertEqual("N/A",self.card()["metric"]["value"])
        self.marker.source_updated_at = self.now+timedelta(seconds=2)
        self.marker.payload = {**self.marker.payload,"checked_release_ids":["999"]}
        self.assertEqual("N/A",self.card()["metric"]["value"])

    def test_incomplete_release_inventory_cannot_establish_latest_window(self):
        from app.models import SourceRecord
        inventory = self.db.get(SourceRecord,"sbom-inventory-first")
        inventory.payload = {**inventory.payload,"inventory_complete":False,"status":"partial"}
        self.assertEqual("N/A",self.card()["metric"]["value"])
        self.assertEqual("N/A",self.card(True)["metric"]["value"])

    def test_wrong_identity_scope_or_malformed_receipt_is_not_a_measured_value(self):
        original = copy.deepcopy(self.asset.payload)
        for change in ({"repository":"other/repo"},{"tag_name":"other"},{"asset_id":"99"},{"sha256":"invalid"},{"signer":"https://other.example"},{"asset_name":"application.bin"},{"component_count":True},{"size_bytes":0}):
            with self.subTest(change=change):
                self.asset.payload = {**original,**change}
                self.assertEqual("N/A",self.card()["metric"]["value"])
        self.asset.payload = original
        self.asset.project_id = "foreign-project"
        self.assertEqual("N/A",self.card()["metric"]["value"])

    def test_disconnect_and_deselection_clear_the_metric(self):
        self.connection.status = "disconnected"
        self.assertEqual("N/A",self.card()["metric"]["value"])
        self.connection.status = "connected"
        self.resource.selected = False
        self.assertEqual("N/A",self.card()["metric"]["value"])
