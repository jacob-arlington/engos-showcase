"""Project-owned KPI configuration and live source evaluation tests."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import Base, get_db
from app.integration_api import router as integration_router
from app.models import AuditEvent, EvidenceArtifact, IntegrationConnection, IntegrationResource, Project, SourceRecord, User, Workspace, WorkspaceMembership
import app.project_card_metrics as card_metrics_module
from app.project_card_metrics import CARD_DATA_REQUIREMENTS, CARD_METRIC_RULES, _evaluate_project_kpis, _workspace_metric_value, live_card_metrics, normalize_title
from app.schemas import Principal


class ProjectKpiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine, tables=[
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            AuditEvent.__table__, EvidenceArtifact.__table__,
        ])
        with Session(self.engine) as db:
            db.add_all([
                User(id="kpi-user", subject="dev:kpi-user", display_name="KPI Owner", role="Admin"),
                Workspace(id="kpi-workspace", name="KPI Workspace", slug="kpi-workspace"),
                Workspace(id="kpi-other-workspace", name="Other Workspace", slug="kpi-other-workspace"),
            ])
            db.flush()
            db.add_all([
                Project(id="kpi-project", workspace_id="kpi-workspace", name="KPI Project", slug="kpi-project"),
                Project(id="kpi-other-project", workspace_id="kpi-other-workspace", name="Other Project", slug="other-project"),
                WorkspaceMembership(id="kpi-membership", workspace_id="kpi-workspace", user_id="kpi-user", role="Admin"),
            ])
            db.commit()

        self.principal = Principal(subject="dev:kpi-user", display_name="KPI Owner", role="Admin")
        app = FastAPI()
        app.include_router(integration_router)
        app.dependency_overrides[current_principal] = lambda: self.principal

        def override_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        self.engine.dispose()

    @staticmethod
    def _definitions() -> list[dict[str, object]]:
        return [
            {"name": "Pass rate", "source": "quality_trend", "operator": "at_least", "target": 80},
            {"name": "Open defects", "source": "open_defects", "operator": "at_most", "target": 2},
            {"name": "AC coverage", "source": "ac_coverage", "operator": "at_least", "target": 75},
        ]

    def test_kpi_api_persists_validates_and_audits_project_definitions(self) -> None:
        response = self.client.put("/api/projects/kpi-project/kpis", json={"definitions": self._definitions()})
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(3, len(response.json()["definitions"]))

        loaded = self.client.get("/api/projects/kpi-project/kpis")
        self.assertEqual(200, loaded.status_code)
        self.assertEqual(self._definitions(), loaded.json()["definitions"])
        self.assertEqual(
            {
                "requirements_readiness", "quality_trend", "pipeline_success_rate", "deployment_success_rate",
                "test_coverage", "ac_coverage", "open_defects", "open_conflicts", "security_findings",
            },
            {item["id"] for item in loaded.json()["sources"]},
        )
        with Session(self.engine) as db:
            project = db.get(Project, "kpi-project")
            self.assertEqual(self._definitions(), project.configuration["kpi_definitions"])
            event = db.scalar(select(AuditEvent).where(AuditEvent.action == "project.kpi_targets_updated"))
            self.assertIsNotNone(event)
            self.assertEqual(3, event.details["definition_count"])
            self.assertNotIn("Pass rate", str(event.details))

    def test_kpi_api_rejects_duplicate_names_unknown_sources_and_invalid_units(self) -> None:
        duplicate_names = [
            {"name": "Quality", "source": "quality_trend", "operator": "at_least", "target": 80},
            {"name": " quality ", "source": "test_coverage", "operator": "at_least", "target": 70},
        ]
        cases = [
            duplicate_names,
            [{"name": "Unknown", "source": "made_up", "operator": "at_least", "target": 1}],
            [{"name": "Too high", "source": "quality_trend", "operator": "at_least", "target": 101}],
            [{"name": "Fractional count", "source": "open_defects", "operator": "at_most", "target": 1.5}],
        ]
        for definitions in cases:
            with self.subTest(definitions=definitions):
                response = self.client.put("/api/projects/kpi-project/kpis", json={"definitions": definitions})
                self.assertEqual(422, response.status_code)

    def test_kpi_api_is_workspace_scoped_and_inactive_accounts_cannot_edit(self) -> None:
        outsider = self.client.get("/api/projects/kpi-other-project/kpis")
        self.assertEqual(404, outsider.status_code)
        with Session(self.engine) as db:
            db.get(User, "kpi-user").is_active = False
            db.commit()
        inactive = self.client.put("/api/projects/kpi-project/kpis", json={"definitions": self._definitions()})
        self.assertEqual(403, inactive.status_code)

    def test_onboarding_workspace_catalog_includes_only_member_projects_without_cache(self) -> None:
        response = self.client.get("/api/onboarding/workspaces")

        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual({
            "workspaces": [{
                "id": "kpi-workspace",
                "name": "KPI Workspace",
                "can_manage_projects": True,
                "projects": [{
                    "id": "kpi-project",
                    "name": "KPI Project",
                    "slug": "kpi-project",
                }],
            }],
        }, response.json())
        self.assertIn("no-store", response.headers.get("cache-control", ""))

    def test_card_readiness_uses_registered_live_metrics_and_returns_only_diagnostics(self) -> None:
        def calculate_readiness(_db, _project, titles, **_kwargs):
            return [{
                "title": title,
                "metric": {"value": "N/A" if title == "story inbox" else "0", "label": "open work items"},
                "description": "No current source inventory is available.",
                "provenance": {
                    "source": "complete_work_item_inventory",
                    "formula": "count the latest complete selected inventory",
                    "reason": "No selected work-item inventory has completed." if title == "story inbox" else None,
                },
                "details": [{"label": "private detail", "value": "must not be returned"}],
            } for title in titles]

        with patch("app.integration_api.live_card_metrics", side_effect=calculate_readiness) as calculator:
            response = self.client.get("/api/projects/kpi-project/card-readiness")

        self.assertEqual(200, response.status_code, response.text)
        payload = response.json()
        self.assertEqual(len(CARD_METRIC_RULES), payload["total"])
        self.assertEqual(len(CARD_METRIC_RULES) - 1, payload["measured"])
        self.assertEqual(1, payload["needs_data"])
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        self.assertEqual(sorted(CARD_METRIC_RULES), calculator.call_args.args[2])
        story = next(card for card in payload["cards"] if card["title"] == "story inbox")
        self.assertEqual("needs_data", story["status"])
        self.assertEqual("No selected work-item inventory has completed.", story["reason"])
        self.assertNotIn("value", story)
        self.assertNotIn("details", story)

    def test_card_readiness_post_covers_unmapped_ui_titles_without_exposing_metric_values(self) -> None:
        def calculate_readiness(_db, _project, titles, **_kwargs):
            return [{
                "title": title,
                "metric": {"value": 0 if title == "story inbox" else "N/A", "label": "open work items"},
                "description": "No explicit metric definition or source mapping is registered for this card yet.",
                "provenance": {
                    "source": (
                        "complete_work_item_inventory" if title == "story inbox"
                        else CARD_METRIC_RULES["bottleneck analysis"][2] if title == "Bottleneck Analysis"
                        else CARD_METRIC_RULES["business sign-off"][2] if title == "Business Sign-off"
                        else CARD_METRIC_RULES["portfolio overview"][2] if title == "Portfolio Overview"
                        else "unmapped" if title == "Data Quality Score"
                        else "no_selected_project_or_workspace"
                    ),
                    "formula": (
                        "count the latest complete selected inventory" if title == "story inbox"
                        else CARD_METRIC_RULES["bottleneck analysis"][1] if title == "Bottleneck Analysis"
                        else CARD_METRIC_RULES["business sign-off"][1] if title == "Business Sign-off"
                        else CARD_METRIC_RULES["portfolio overview"][1] if title == "Portfolio Overview"
                        else "" if title != "Data Quality Score"
                        else None
                    ),
                    "reason": (
                        None if title == "story inbox"
                        else "Complete selected story history is required." if title == "Bottleneck Analysis"
                        else "No exact Business Sign-off gate is configured." if title == "Business Sign-off"
                        else "No authorized workspace project inventory is available." if title == "Portfolio Overview"
                        else f"No metric calculation is registered. Required data: {CARD_DATA_REQUIREMENTS['data quality score']}" if title == "Data Quality Score"
                        else "No explicit metric definition or source mapping is registered for this card yet."
                    ),
                    "data_requirement": CARD_DATA_REQUIREMENTS["data quality score"] if title == "Data Quality Score" else None,
                },
                "details": [{"label": "private detail", "value": "must not be returned"}],
            } for title in titles]

        with patch("app.integration_api.live_card_metrics", side_effect=calculate_readiness) as calculator:
            response = self.client.post("/api/projects/kpi-project/card-readiness", json={
                "card_titles": ["story inbox", "Requirements Inventory", "Bottleneck Analysis", "Business Sign-off", "Portfolio Overview", "Data Quality Score", "story inbox"],
            })

        self.assertEqual(200, response.status_code, response.text)
        payload = response.json()
        self.assertEqual(6, payload["total"])
        self.assertEqual(1, payload["measured"])
        self.assertEqual(4, payload["needs_data"])
        self.assertEqual(5, payload["mapped"])
        self.assertEqual(1, payload["unmapped"])
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        self.assertEqual(["story inbox", "Requirements Inventory", "Bottleneck Analysis", "Business Sign-off", "Portfolio Overview", "Data Quality Score"], calculator.call_args.args[2])

        inventory = next(card for card in payload["cards"] if card["title"] == "Requirements Inventory")
        self.assertEqual("needs_data", inventory["status"])
        self.assertEqual("mapped", inventory["mapping_status"])
        bottleneck = next(card for card in payload["cards"] if card["title"] == "Bottleneck Analysis")
        self.assertEqual("needs_data", bottleneck["status"])
        self.assertEqual("mapped", bottleneck["mapping_status"])
        self.assertEqual(CARD_METRIC_RULES["bottleneck analysis"][2], bottleneck["source"])
        self.assertEqual(CARD_METRIC_RULES["bottleneck analysis"][1], bottleneck["formula"])
        self.assertEqual("Complete selected story history is required.", bottleneck["reason"])
        self.assertNotIn("value", bottleneck)
        self.assertNotIn("details", bottleneck)
        business_signoff = next(card for card in payload["cards"] if card["title"] == "Business Sign-off")
        self.assertEqual("needs_data", business_signoff["status"])
        self.assertEqual("mapped", business_signoff["mapping_status"])
        self.assertEqual(CARD_METRIC_RULES["business sign-off"][2], business_signoff["source"])
        self.assertEqual(CARD_METRIC_RULES["business sign-off"][1], business_signoff["formula"])
        self.assertEqual("No exact Business Sign-off gate is configured.", business_signoff["reason"])
        self.assertNotIn("value", business_signoff)
        self.assertNotIn("details", business_signoff)
        portfolio = next(card for card in payload["cards"] if card["title"] == "Portfolio Overview")
        self.assertEqual("needs_data", portfolio["status"])
        self.assertEqual("mapped", portfolio["mapping_status"])
        self.assertEqual(CARD_METRIC_RULES["portfolio overview"][2], portfolio["source"])
        self.assertEqual(CARD_METRIC_RULES["portfolio overview"][1], portfolio["formula"])
        self.assertEqual("No authorized workspace project inventory is available.", portfolio["reason"])
        self.assertNotIn("value", portfolio)
        self.assertNotIn("details", portfolio)
        anomaly = next(card for card in payload["cards"] if card["title"] == "Data Quality Score")
        self.assertEqual("unmapped", anomaly["status"])
        self.assertEqual("unmapped", anomaly["mapping_status"])
        self.assertEqual(CARD_DATA_REQUIREMENTS["data quality score"], anomaly["data_requirement"])
        self.assertIn(CARD_DATA_REQUIREMENTS["data quality score"], anomaly["reason"])
        self.assertEqual("unmapped", anomaly["source"])

    def test_card_readiness_post_rejects_titles_outside_catalog_bounds(self) -> None:
        too_long = self.client.post("/api/projects/kpi-project/card-readiness", json={
            "card_titles": ["x" * 161],
        })
        self.assertEqual(422, too_long.status_code)

        control_character = self.client.post("/api/projects/kpi-project/card-readiness", json={
            "card_titles": ["story\ninbox"],
        })
        self.assertEqual(422, control_character.status_code)

        too_many = self.client.post("/api/projects/kpi-project/card-readiness", json={
            "card_titles": [f"Card {index}" for index in range(401)],
        })
        self.assertEqual(422, too_many.status_code)

    def test_card_readiness_returns_actual_source_requirement_for_unmapped_card(self) -> None:
        Base.metadata.create_all(self.engine, tables=[
            IntegrationConnection.__table__, IntegrationResource.__table__, SourceRecord.__table__,
        ])
        response = self.client.post("/api/projects/kpi-project/card-readiness", json={
            "card_titles": ["Data Quality Score"],
        })

        self.assertEqual(200, response.status_code, response.text)
        card = response.json()["cards"][0]
        self.assertEqual("unmapped", card["status"])
        self.assertEqual("unmapped", card["mapping_status"])
        self.assertEqual("unmapped", card["source"])
        self.assertEqual(CARD_DATA_REQUIREMENTS["data quality score"], card["data_requirement"])
        self.assertIn(CARD_DATA_REQUIREMENTS["data quality score"], card["reason"])
        self.assertNotIn("value", card)
        self.assertNotIn("details", card)

    def test_card_readiness_requires_active_workspace_admin(self) -> None:
        with Session(self.engine) as db:
            membership = db.scalar(select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == "kpi-workspace",
                WorkspaceMembership.user_id == "kpi-user",
            ))
            membership.role = "Developer"
            db.commit()

        response = self.client.get("/api/projects/kpi-project/card-readiness")
        self.assertEqual(403, response.status_code)
        post_response = self.client.post("/api/projects/kpi-project/card-readiness", json={
            "card_titles": ["story inbox"],
        })
        self.assertEqual(403, post_response.status_code)

    def test_onboarding_updates_preserve_server_managed_kpi_definitions(self) -> None:
        initial = self.client.put("/api/projects/kpi-project/kpis", json={"definitions": self._definitions()})
        self.assertEqual(200, initial.status_code, initial.text)
        response = self.client.post("/api/onboarding/project", json={
            "workspace_id": "kpi-workspace",
            "project_id": "kpi-project",
            "workspace_name": "KPI Workspace",
            "project_name": "KPI Project",
            "description": "Updated onboarding description",
            "configuration": {
                "stack": ["Python"],
                "compliance": ["SOC 2"],
                "complianceControlMappings": [{
                    "framework": "SOC 2",
                    "controlId": "CC7.1",
                    "title": "Vulnerability monitoring",
                    "evidenceSource": "github_code_scanning",
                }],
                "kpi_definitions": [{"name": "Forged", "source": "open_defects", "operator": "at_most", "target": 0}],
            },
        })
        self.assertEqual(200, response.status_code, response.text)
        with Session(self.engine) as db:
            project = db.get(Project, "kpi-project")
            self.assertEqual(self._definitions(), project.configuration["kpi_definitions"])
            self.assertEqual(["Python"], project.configuration["stack"])
            self.assertEqual("CC7.1", project.configuration["complianceControlMappings"][0]["controlId"])

    def test_onboarding_rejects_invalid_compliance_control_mappings(self) -> None:
        mappings = [
            [{"framework": "SOC 2", "controlId": "CC7.1", "title": "Vulnerability monitoring", "evidenceSource": "unknown"}],
            [{"framework": "ISO 27001", "controlId": "A.8.8", "title": "Vulnerability management", "evidenceSource": "github_dependabot"}],
            [
                {"framework": "SOC 2", "controlId": "CC7.1", "title": "Vulnerability monitoring", "evidenceSource": "github_code_scanning"},
                {"framework": "SOC 2", "controlId": "cc7.1", "title": "Duplicate control", "evidenceSource": "github_dependabot"},
            ],
        ]
        for control_mappings in mappings:
            with self.subTest(control_mappings=control_mappings):
                response = self.client.post("/api/onboarding/project", json={
                    "workspace_id": "kpi-workspace",
            "project_id": "kpi-project",
                    "workspace_name": "KPI Workspace",
                    "project_name": "KPI Project",
                    "description": "Invalid compliance mapping",
                    "configuration": {
                        "compliance": ["SOC 2"],
                        "complianceControlMappings": control_mappings,
                    },
                })
                self.assertEqual(422, response.status_code)

    def test_onboarding_persists_validated_ingestion_mode_and_preserves_it_when_omitted(self) -> None:
        response = self.client.post("/api/onboarding/project", json={
            "workspace_id": "kpi-workspace",
            "project_id": "kpi-project",
            "workspace_name": "KPI Workspace",
            "project_name": "KPI Project",
            "description": "Configured for hybrid ingestion",
            "configuration": {"ingestion_mode": " Hybrid "},
        })
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("hybrid", response.json()["project"]["configuration"]["ingestion_mode"])

        update = self.client.post("/api/onboarding/project", json={
            "workspace_id": "kpi-workspace",
            "project_id": "kpi-project",
            "workspace_name": "KPI Workspace",
            "project_name": "KPI Project",
            "description": "Description-only onboarding update",
            "configuration": {"stack": ["Python"]},
        })
        self.assertEqual(200, update.status_code, update.text)
        self.assertEqual("hybrid", update.json()["project"]["configuration"]["ingestion_mode"])

    def test_onboarding_rejects_unsupported_ingestion_mode(self) -> None:
        response = self.client.post("/api/onboarding/project", json={
            "workspace_id": "kpi-workspace",
            "project_id": "kpi-project",
            "workspace_name": "KPI Workspace",
            "project_name": "KPI Project",
            "description": "Invalid mode must not persist",
            "configuration": {"ingestion_mode": "automatic"},
        })
        self.assertEqual(422, response.status_code, response.text)
        with Session(self.engine) as db:
            project = db.get(Project, "kpi-project")
            self.assertNotIn("ingestion_mode", project.configuration)

    def test_onboarding_validates_preserves_and_clears_dependency_license_policy(self) -> None:
        initial = self.client.post("/api/onboarding/project", json={
            "workspace_id": "kpi-workspace",
            "project_id": "kpi-project",
            "workspace_name": "KPI Workspace",
            "project_name": "KPI Project",
            "description": "Configure dependency license policy",
            "configuration": {"licensePolicy": {
                "mode": "allowlist", "allow": [" MIT ", "Apache-2.0"], "deny": [],
            }},
        })
        self.assertEqual(200, initial.status_code, initial.text)
        self.assertEqual({
            "version": 1, "mode": "allowlist", "allow": ["MIT", "Apache-2.0"], "deny": [],
        }, initial.json()["project"]["configuration"]["licensePolicy"])

        update = self.client.post("/api/onboarding/project", json={
            "workspace_id": "kpi-workspace",
            "project_id": "kpi-project",
            "workspace_name": "KPI Workspace",
            "project_name": "KPI Project",
            "description": "Policy remains when unrelated onboarding fields change",
            "configuration": {"stack": ["Python"]},
        })
        self.assertEqual(200, update.status_code, update.text)
        self.assertEqual(initial.json()["project"]["configuration"]["licensePolicy"], update.json()["project"]["configuration"]["licensePolicy"])

        for invalid_policy in (
            {"mode": "allowlist", "allow": [], "deny": []},
            {"mode": "denylist", "deny": ["GPL-3.0-only", "gpl-3.0-only"]},
            {"mode": "allowlist", "allow": ["MIT", "contains\ncontrol"]},
        ):
            with self.subTest(invalid_policy=invalid_policy):
                invalid = self.client.post("/api/onboarding/project", json={
                    "workspace_id": "kpi-workspace",
                    "project_id": "kpi-project",
                    "workspace_name": "KPI Workspace",
                    "project_name": "KPI Project",
                    "description": "Invalid license policy",
                    "configuration": {"licensePolicy": invalid_policy},
                })
                self.assertEqual(422, invalid.status_code)

        cleared = self.client.post("/api/onboarding/project", json={
            "workspace_id": "kpi-workspace",
                    "project_id": "kpi-project",
            "workspace_name": "KPI Workspace",
            "project_name": "KPI Project",
            "description": "Clear dependency license policy",
            "configuration": {"licensePolicy": None},
        })
        self.assertEqual(200, cleared.status_code, cleared.text)
        self.assertNotIn("licensePolicy", cleared.json()["project"]["configuration"])

    def test_kpi_evaluation_uses_numeric_api_values_and_discloses_unavailable_sources(self) -> None:
        definitions = self._definitions()
        project = SimpleNamespace(
            id="metric-project",
            name="Metric Project",
            workspace_id="metric-workspace",
            configuration={"kpi_definitions": definitions},
        )

        def source_card(_db, _project, title, *_args, **_kwargs):
            values = {
                "Quality Trends": {"metric": {"value": "81.5%"}, "provenance": {"source": "junit"}},
                "Open Defects": {"metric": {"value": "3"}, "provenance": {"source": "jira"}},
                "AC Coverage": {"metric": {"value": "N/A"}, "provenance": {"reason": "No persisted acceptance criteria."}},
            }
            return values[title]

        with patch("app.project_card_metrics._metric_value", side_effect=source_card):
            evaluation = _evaluate_project_kpis(None, project, [], [])

        self.assertEqual(3, len(evaluation["definitions"]))
        self.assertEqual(2, evaluation["evaluated"])
        self.assertEqual(1, evaluation["met"])
        self.assertIn("Above target", evaluation["details"][1]["value"])
        self.assertIn("N/A · AC Coverage", evaluation["details"][2]["value"])

    def test_kpi_performance_card_uses_project_owned_targets_and_current_metric_sources(self) -> None:
        titles = ["KPI Performance", "Business Metrics"]
        for title in titles:
            with self.subTest(title=title):
                self.assertIn(normalize_title(title), CARD_METRIC_RULES)
                self.assertEqual("portfolio_kpi", CARD_METRIC_RULES[normalize_title(title)][0])

        saved = self.client.put("/api/projects/kpi-project/kpis", json={"definitions": self._definitions()})
        self.assertEqual(200, saved.status_code, saved.text)

        source_cards = {
            "Quality Trends": {"metric": {"value": "81.5%"}, "provenance": {"source": "junit"}},
            "Open Defects": {"metric": {"value": "3"}, "provenance": {"source": "jira"}},
            "AC Coverage": {"metric": {"value": "N/A"}, "provenance": {"reason": "No persisted acceptance criteria."}},
        }
        original_metric_value = card_metrics_module._metric_value

        def metric_or_configured_source(db, project, card_title, *args, **kwargs):
            if card_title in titles:
                return original_metric_value(db, project, card_title, *args, **kwargs)
            return source_cards[card_title]

        with Session(self.engine) as db:
            project = db.get(Project, "kpi-project")
            with patch("app.project_card_metrics._live_source_rows", return_value=[]), \
                 patch("app.project_card_metrics._metric_value", side_effect=metric_or_configured_source):
                cards = live_card_metrics(db, project, titles)

        self.assertEqual(titles, [card["title"] for card in cards])
        for card in cards:
            with self.subTest(title=card["title"]):
                self.assertEqual("50%", card["metric"]["value"])
                self.assertEqual("evaluable KPIs meeting target", card["metric"]["label"])
                self.assertEqual("project_kpi_definitions_and_selected_metric_sources", card["provenance"]["source"])
                details = {item["label"]: item["value"] for item in card["details"]}
                self.assertIn("81.5% actual", details["Pass rate"])
                self.assertIn("On target", details["Pass rate"])
                self.assertIn("3 actual", details["Open defects"])
                self.assertIn("N/A · AC Coverage", details["AC coverage"])
                self.assertNotIn("Revenue Growth", str(card))
                self.assertNotIn("Customer Satisfaction", str(card))
                self.assertNotIn("User Satisfaction", str(card))

    def test_workspace_kpi_card_aggregates_only_definitions_in_that_workspace(self) -> None:
        with Session(self.engine) as db:
            for project_id in ("kpi-project", "kpi-other-project"):
                project = db.get(Project, project_id)
                project.configuration = {"kpi_definitions": [self._definitions()[0]]}
            db.commit()
            workspace = db.get(Workspace, "kpi-workspace")

            def source_card(_db, _project, title, *_args, **_kwargs):
                self.assertEqual("Quality Trends", title)
                return {"metric": {"value": "95%"}, "provenance": {"source": "junit"}}

            with patch("app.project_card_metrics._live_source_rows", return_value=[]), \
                 patch("app.project_card_metrics._metric_value", side_effect=source_card):
                metric = _workspace_metric_value(db, workspace, "Portfolio KPI Health")

        self.assertEqual("100%", metric["metric"]["value"])
        self.assertEqual(1, metric["provenance"]["record_count"])
        self.assertEqual(1, len([item for item in metric["details"] if item["label"] == "KPI Project · Pass rate"]))


if __name__ == "__main__":
    unittest.main()
