"""Validation and API-backed package-license audit coverage."""

import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.artifact_ingestion import parse_evidence
from app.database import Base
from app.dependency_license_policy import classify_package_license, normalize_license_policy
from app.models import EvidenceArtifact, IntegrationConnection, IntegrationResource, IntegrationSyncRun, Project, SourceRecord, User, Workspace
from app.project_card_metrics import CARD_METRIC_RULES, _metric_value, _workspace_metric_value, normalize_title


class DependencyLicensePolicyTests(unittest.TestCase):
    def test_policy_requires_one_explicit_nonempty_list_and_normalizes_entries(self):
        self.assertEqual(
            {"version": 1, "mode": "allowlist", "allow": ["MIT", "Apache-2.0"], "deny": []},
            normalize_license_policy({"mode": " ALLOWLIST ", "allow": [" MIT ", "Apache-2.0"], "deny": []}),
        )
        self.assertIsNone(normalize_license_policy(None))
        for invalid in (
            {"mode": "allowlist", "allow": [], "deny": []},
            {"mode": "denylist", "deny": ["GPL-3.0-only", "gpl-3.0-only"]},
            {"mode": "allowlist", "allow": ["MIT\nApache-2.0"]},
            {"allow": ["MIT"]},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize_license_policy(invalid)

    def test_classification_fails_closed_for_missing_or_compound_license_evidence(self):
        allow = normalize_license_policy({"mode": "allowlist", "allow": ["MIT"]})
        deny = normalize_license_policy({"mode": "denylist", "deny": ["GPL-3.0-only"]})
        classify = lambda licenses, policy, **kwargs: classify_package_license(
            licenses,
            licenses_truncated=kwargs.get("truncated", False),
            license_evidence_missing=kwargs.get("missing", False),
            policy=policy,
        )
        self.assertEqual("aligned", classify(["MIT"], allow))
        self.assertEqual("review", classify(["Apache-2.0"], allow))
        self.assertEqual("restricted", classify(["GPL-3.0-only"], deny))
        self.assertEqual("review", classify(["GPL-3.0-only", "MIT"], deny))
        self.assertEqual("aligned", classify(["MIT"], deny))
        self.assertEqual("review", classify(["MIT OR Apache-2.0"], deny))
        self.assertEqual("review", classify([], allow))
        self.assertEqual("review", classify(["MIT"], allow, truncated=True))
        self.assertEqual("review", classify(["MIT"], allow, missing=True))

    def test_dependency_audit_uses_current_sbom_package_licenses_and_saved_policy(self):
        document = {
            "bomFormat": "CycloneDX",
            "components": [
                {"type": "library", "bom-ref": "pkg:npm/allowed@1.0.0", "name": "allowed", "version": "1.0.0", "licenses": [{"license": {"id": "MIT"}}]},
                {"type": "library", "bom-ref": "pkg:npm/restricted@2.0.0", "name": "restricted", "version": "2.0.0", "licenses": [{"license": {"id": "GPL-3.0-only"}}]},
                {"type": "library", "bom-ref": "pkg:npm/unknown@3.0.0", "name": "unknown", "version": "3.0.0"},
            ],
        }
        parsed = parse_evidence("cyclonedx", "project-bom.json", json.dumps(document).encode())
        artifact = SimpleNamespace(
            kind="sbom_component",
            artifact_format="cyclonedx",
            file_name="project-bom.json",
            created_at=datetime.now(timezone.utc),
            summary_json=parsed["summary"],
        )
        project = SimpleNamespace(
            id="license-project",
            workspace_id="license-workspace",
            configuration={"licensePolicy": {"version": 1, "mode": "denylist", "allow": [], "deny": ["GPL-3.0-only"]}},
        )

        result = _metric_value(None, project, "Dependency Audit", [], [artifact])

        self.assertEqual("2", result["metric"]["value"])
        self.assertEqual("restricted / review packages", result["metric"]["label"])
        self.assertIn({"label": "Restricted packages", "value": "1"}, result["details"])
        self.assertIn({"label": "Needs license review", "value": "1"}, result["details"])
        self.assertEqual("uploaded_sbom_package_licenses", result["provenance"]["source"])
        self.assertEqual("license-project", result["provenance"]["project_id"])
        project_without_policy = SimpleNamespace(
            id="license-project", workspace_id="license-workspace", configuration={},
        )
        self.assertEqual("N/A", _metric_value(None, project_without_policy, "Dependency Audit", [], [artifact])["metric"]["value"])

    def test_dependency_audit_requires_v2_license_index_and_rule_is_registered(self):
        self.assertIn(normalize_title("Dependency Audit"), CARD_METRIC_RULES)
        self.assertEqual("dependency_license_audit", CARD_METRIC_RULES[normalize_title("Dependency Audit")][0])
        legacy = SimpleNamespace(
            kind="sbom_component", artifact_format="spdx", file_name="legacy.json",
            created_at=datetime.now(timezone.utc),
            summary_json={"dependency_graph": {
                "schema_version": 1, "node_count": 1, "nodes": [{"id": "sha256:a", "name": "legacy", "version": "1", "type": "library"}],
                "edges": [], "relationships_declared": False, "nodes_truncated": False, "edges_truncated": False,
            }},
        )
        project = SimpleNamespace(
            id="legacy-project", workspace_id="legacy-workspace",
            configuration={"licensePolicy": {"mode": "denylist", "allow": [], "deny": ["GPL-3.0-only"]}},
        )
        result = _metric_value(None, project, "Dependency Audit", [], [legacy])
        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("predates per-package license indexing", result["provenance"]["reason"])

    def test_workspace_dependency_audit_fails_closed_when_any_project_has_no_policy(self):
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, EvidenceArtifact.__table__,
            IntegrationConnection.__table__, IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        try:
            with Session(engine) as db:
                workspace = Workspace(id="license-audit-workspace", name="License Audit", slug="license-audit")
                db.add(workspace)
                db.flush()
                db.add(Project(
                    id="license-audit-project", workspace_id=workspace.id, name="No policy", slug="no-policy",
                    configuration={},
                ))
                db.commit()

                result = _workspace_metric_value(db, workspace, "Dependency Audit")

                self.assertEqual("N/A", result["metric"]["value"])
                self.assertIn("No policy", result["provenance"]["reason"])
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
