"""Provider usage parsing, privacy, persistence, and card aggregation tests."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.llm_usage import record_llm_usage
from app.models import LLMUsageEvent, PlatformCredentialConfig, Project, User, Workspace
from app.project_card_metrics import _metric_value, _workspace_metric_value
from app.provider import ProviderCompletion, ProviderError, ProviderUsage, complete_json_with_usage, complete_with_usage


class ProviderUsageParsingTests(unittest.TestCase):
    def test_usage_parser_accepts_consistent_nonnegative_integer_counters(self) -> None:
        parsed = ProviderUsage.from_payload({"prompt_tokens": 7, "completion_tokens": 5, "total_tokens": 12})
        self.assertEqual(ProviderUsage(7, 5, 12, "reported"), parsed)

    def test_usage_parser_rejects_boolean_negative_and_inconsistent_values(self) -> None:
        boolean_count = ProviderUsage.from_payload({"prompt_tokens": True, "completion_tokens": 5, "total_tokens": 6})
        self.assertEqual("partial", boolean_count.status)
        self.assertIsNone(boolean_count.prompt_tokens)
        self.assertEqual("invalid", ProviderUsage.from_payload({"prompt_tokens": 7, "completion_tokens": 5, "total_tokens": 99}).status)
        self.assertEqual("unavailable", ProviderUsage.from_payload({"prompt_tokens": -1}).status)

    def test_completion_exposes_only_content_and_validated_usage(self) -> None:
        response = SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "choices": [{"message": {"content": "  concise answer  "}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
                "provider_private_metadata": "must not be retained",
            },
        )
        with patch("app.provider.LLM_API_KEY", "temporary-test-secret"), \
                patch("app.provider.resolve_platform_values", side_effect=lambda _group, fallback, _db=None: dict(fallback)), \
                patch("app.provider.httpx.post", return_value=response):
            completion = complete_with_usage([{"role": "user", "content": "private prompt"}], session_id="ri-test")

        self.assertEqual("concise answer", completion.content)
        self.assertEqual(ProviderUsage(3, 4, 7, "reported"), completion.usage)
        self.assertNotIn("provider_private_metadata", completion.__dict__)
        self.assertNotIn("private prompt", repr(completion))

    def test_structured_parse_failure_preserves_validated_usage_for_accounting(self) -> None:
        usage = ProviderUsage(2, 1, 3, "reported")
        with patch("app.provider.complete_with_usage", return_value=ProviderCompletion("not json", usage)):
            with self.assertRaises(ProviderError) as caught:
                complete_json_with_usage([], session_id="ri-test")
        self.assertEqual(usage, caught.exception.usage)


class LLMUsageCardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(
            self.engine,
            tables=[User.__table__, Workspace.__table__, Project.__table__, LLMUsageEvent.__table__, PlatformCredentialConfig.__table__],
        )
        self.db = Session(self.engine)
        self.user = User(id="usage-user", subject="usage-user", display_name="Usage User", role="Admin")
        self.workspace = Workspace(id="usage-workspace", name="Usage Workspace", slug="usage-workspace")
        self.other_workspace = Workspace(id="other-usage-workspace", name="Other Usage Workspace", slug="other-usage-workspace")
        self.db.add_all([self.user, self.workspace, self.other_workspace])
        self.db.flush()
        self.project = Project(id="usage-project", workspace_id=self.workspace.id, name="Usage Project", slug="usage-project")
        self.other_project = Project(id="other-usage-project", workspace_id=self.other_workspace.id, name="Other Project", slug="other-project")
        self.db.add_all([self.project, self.other_project])
        self.db.flush()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def test_project_cards_show_only_measured_tokens_and_never_estimated_cost(self) -> None:
        record_llm_usage(
            self.db,
            ProviderUsage(11, 9, 20, "reported"),
            purpose="ri_chat",
            user_id=self.user.id,
            workspace_id=self.workspace.id,
            project_id=self.project.id,
        )
        self.db.flush()

        usage = _metric_value(self.db, self.project, "Usage & Billing", [])
        budget = _metric_value(self.db, self.project, "AI Budget", [])
        cost_centre = _metric_value(self.db, self.project, "AI Cost Centre", [])
        spend_budget = _metric_value(self.db, self.project, "AI Spend & Budget", [])

        self.assertEqual("20", usage["metric"]["value"])
        self.assertEqual("provider-reported tokens", usage["metric"]["label"])
        self.assertIn({"label": "Provider-reported cost", "value": "N/A · provider did not report cost"}, usage["details"])
        self.assertEqual("N/A", budget["metric"]["value"])
        self.assertEqual("provider cost not reported", budget["metric"]["label"])
        for card in (cost_centre, spend_budget):
            self.assertEqual("N/A", card["metric"]["value"])
            self.assertEqual("provider cost not reported", card["metric"]["label"])
            self.assertIn({"label": "Budget cap", "value": "N/A · no budget cap is configured"}, card["details"])
            self.assertIn({"label": "Total tokens", "value": "20"}, card["details"])
            self.assertIn("does not capture verified per-response costs", card["description"])
            self.assertIn("monthly spend or budget utilization is not inferred", card["description"])
        self.assertEqual(1, usage["provenance"]["record_count"])

    def test_unavailable_usage_remains_na_and_workspace_scope_does_not_cross_tenants(self) -> None:
        record_llm_usage(
            self.db,
            ProviderUsage(None, None, None, "unavailable"),
            purpose="ri_analysis",
            user_id=self.user.id,
            workspace_id=self.workspace.id,
            project_id=self.project.id,
        )
        self.db.flush()

        project_card = _metric_value(self.db, self.project, "Usage & Billing", [])
        selected_workspace = _workspace_metric_value(self.db, self.workspace, "Usage & Billing")
        other_workspace = _workspace_metric_value(self.db, self.other_workspace, "Usage & Billing")

        self.assertEqual("N/A", project_card["metric"]["value"])
        self.assertEqual("1", selected_workspace["details"][0]["value"])
        self.assertIn({"label": "Token counts reported", "value": "0 of 1 records"}, project_card["details"])
        self.assertEqual("N/A", other_workspace["metric"]["value"])
        self.assertEqual(0, other_workspace["provenance"]["record_count"])

    def test_usage_event_stores_no_prompt_completion_or_provider_payload(self) -> None:
        event = record_llm_usage(
            self.db,
            ProviderUsage(1, 2, 3, "reported"),
            purpose="ri_chat",
            user_id=self.user.id,
            workspace_id=self.workspace.id,
            project_id=self.project.id,
        )
        self.db.flush()

        saved = self.db.scalar(select(LLMUsageEvent).where(LLMUsageEvent.id == event.id))
        self.assertIsNotNone(saved)
        self.assertFalse({"prompt", "completion", "payload", "api_key"}.intersection(saved.__dict__))
        self.assertIsNone(saved.provider_reported_cost)
        self.assertIsNone(saved.provider_reported_currency)

    def test_recorded_usage_is_not_claimed_as_successful_responses(self) -> None:
        # Both successful responses and provider errors can persist usage with the same status.
        for _ in range(2):
            record_llm_usage(self.db, ProviderUsage(1, 2, 3, 'reported'), purpose='ri_chat', user_id=self.user.id,
                             workspace_id=self.workspace.id, project_id=self.project.id)
        self.db.flush()
        result = _metric_value(self.db, self.project, 'Usage & Billing', [])
        self.assertIn({'label':'Recorded provider usage events','value':'2'},result['details'])
        self.assertIn({'label':'RI Chat usage records','value':'2'},result['details'])
        self.assertIn('failed attempts',result['description'])
        self.assertNotIn('Completed model responses',str(result['details']))


if __name__ == "__main__":
    unittest.main()
