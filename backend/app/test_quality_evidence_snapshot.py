import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import project_card_metrics


class QualityEvidenceSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.project = SimpleNamespace(
            id="quality-evidence-project",
            workspace_id="quality-evidence-workspace",
            name="Quality Evidence Project",
            configuration={},
        )

    @staticmethod
    def _component(value: str, label: str, description: str = "Current API evidence") -> dict:
        return {
            "metric": {"value": value, "label": label},
            "description": description,
            "provenance": {"record_count": 1},
        }

    def _project_snapshot(self, metrics: dict[str, dict]) -> dict:
        original_metric_value = project_card_metrics._metric_value

        def return_component(db, project, title, source_rows, evidence_rows=None, **kwargs):
            if title in metrics:
                return metrics[title]
            return original_metric_value(db, project, title, source_rows, evidence_rows, **kwargs)

        with patch("app.project_card_metrics._metric_value", side_effect=return_component):
            return original_metric_value(
                Mock(),
                self.project,
                "Quality Evidence Snapshot",
                [],
                [],
            )

    def test_project_snapshot_counts_positive_categories_and_preserves_measured_zero(self) -> None:
        result = self._project_snapshot({
            "Traceability Summary": self._component("60%", "requirements linked"),
            "Automated Execution": self._component("0", "test executions"),
            "Regulatory Compliance": self._component("2", "mapped controls with evidence"),
            "UAT Results & Sign-off": self._component("1", "recorded sign-offs"),
        })

        self.assertEqual({"value": "3/4", "label": "verified evidence categories"}, result["metric"])
        self.assertEqual("project_quality_evidence_component_cards", result["provenance"]["source"])
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertIn("60%", details["Requirement traceability"])
        self.assertIn("0 test executions", details["Automated QA execution"])
        self.assertIn("No positive evidence", details["Automated QA execution"])
        self.assertIn("Evidence present", details["UAT & human sign-off"])

    def test_project_snapshot_is_na_when_any_component_is_not_measurable(self) -> None:
        result = self._project_snapshot({
            "Traceability Summary": self._component("60%", "requirements linked"),
            "Automated Execution": self._component("3", "test executions"),
            "Regulatory Compliance": self._component("0", "mapped controls with evidence"),
            "UAT Results & Sign-off": self._component("N/A", "recorded sign-offs", "No persisted UAT sessions exist."),
        })

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("all four evidence categories", result["description"].casefold())
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertIn("N/A", details["UAT & human sign-off"])
        self.assertIn("No persisted UAT sessions", details["UAT & human sign-off"])
        self.assertIn("N/A", result["provenance"]["reason"])

    def test_project_snapshot_reports_measured_zero_only_when_all_sources_are_available(self) -> None:
        result = self._project_snapshot({
            "Traceability Summary": self._component("0%", "requirements linked"),
            "Automated Execution": self._component("0", "test executions"),
            "Regulatory Compliance": self._component("0", "mapped controls with evidence"),
            "UAT Results & Sign-off": self._component("0", "recorded sign-offs"),
        })

        self.assertEqual({"value": "0/4", "label": "verified evidence categories"}, result["metric"])
        self.assertNotIn("reason", result["provenance"])

    def test_workspace_snapshot_aggregates_project_scoped_source_metrics(self) -> None:
        workspace = SimpleNamespace(id="quality-evidence-workspace")
        projects = [
            self.project,
            SimpleNamespace(
                id="quality-evidence-project-2",
                workspace_id=workspace.id,
                name="Second Project",
                configuration={},
            ),
        ]
        metrics = {
            (projects[0].id, "Traceability Summary"): self._component("0%", "requirements linked"),
            (projects[0].id, "Automated Execution"): self._component("2", "test executions"),
            (projects[0].id, "Regulatory Compliance"): self._component("0", "mapped controls with evidence"),
            (projects[0].id, "UAT Results & Sign-off"): self._component("N/A", "recorded sign-offs", "No persisted UAT sessions exist."),
            (projects[1].id, "Traceability Summary"): self._component("25%", "requirements linked"),
            (projects[1].id, "Automated Execution"): self._component("0", "test executions"),
            (projects[1].id, "Regulatory Compliance"): self._component("0", "mapped controls with evidence"),
            (projects[1].id, "UAT Results & Sign-off"): self._component("1", "recorded sign-offs"),
        }
        db = Mock()
        db.scalars.side_effect = [
            Mock(all=Mock(return_value=projects)),
            Mock(all=Mock(return_value=[])),
            Mock(all=Mock(return_value=[])),
        ]

        def return_component(db, project, title, source_rows, evidence_rows=None, **kwargs):
            return metrics[(project.id, title)]

        with (
            patch("app.project_card_metrics._live_source_rows", return_value=[]),
            patch("app.project_card_metrics._metric_value", side_effect=return_component),
        ):
            result = project_card_metrics._workspace_metric_value(db, workspace, "Quality Evidence Snapshot")

        self.assertEqual({"value": "3/4", "label": "verified evidence categories"}, result["metric"])
        self.assertEqual("quality-evidence-workspace", result["provenance"]["workspace_id"])
        details = {item["label"]: item["value"] for item in result["details"]}
        self.assertIn("1 of 2 workspace projects", details["Requirement traceability"])
        self.assertIn("1 of 2 workspace projects", details["UAT & human sign-off"])

    def test_workspace_snapshot_with_no_projects_is_na_not_zero(self) -> None:
        db = Mock()
        db.scalars.return_value.all.return_value = []

        result = project_card_metrics._workspace_metric_value(
            db,
            SimpleNamespace(id="empty-quality-evidence-workspace"),
            "Quality Evidence Snapshot",
        )

        self.assertEqual("N/A", result["metric"]["value"])
        self.assertIn("all four evidence categories", result["description"].casefold())
        self.assertEqual(4, len(result["details"]))


if __name__ == "__main__":
    unittest.main()
