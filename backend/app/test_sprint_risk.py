import unittest
from datetime import datetime, timezone

from app.project_card_metrics import _sprint_risk_evidence


class SprintRiskTests(unittest.TestCase):
    def test_blocked_and_overdue_are_independent_signals_not_predictions(self):
        now = datetime(2026, 10, 11, 12, tzinfo=timezone.utc)
        payload = {"source": "jira", "start_date": "2026-10-05T00:00:00Z", "end_date": "2026-10-16T12:00:00Z",
            "done_mapping_available": True, "blocked_mapping_available": True}
        unfinished = [{"state": "in_progress", "blocked": False}]
        self.assertEqual([], _sprint_risk_evidence(payload, unfinished, now)["reasons"])
        blocked = [{"state": "in_progress", "blocked": True}]
        self.assertEqual(["unfinished blocked work"], _sprint_risk_evidence(payload, blocked, now)["reasons"])
        late = {**payload, "end_date": "2026-10-10T12:00:00Z"}
        self.assertEqual(["past end date with unfinished work"], _sprint_risk_evidence(late, unfinished, now)["reasons"])
        self.assertEqual(2, len(_sprint_risk_evidence(late, blocked, now)["reasons"]))
        completed = [{"state": "completed", "blocked": True}]
        self.assertEqual([], _sprint_risk_evidence(late, completed, now)["reasons"])

    def test_ado_finish_day_is_inclusive_and_unknown_data_is_not_healthy(self):
        payload = {"source": "azure_devops", "start_date": "2026-10-05T00:00:00Z", "end_date": "2026-10-11T00:00:00Z",
            "done_mapping_available": True, "blocked_mapping_available": True}
        items = [{"state": "not_started", "blocked": False}]
        self.assertEqual([], _sprint_risk_evidence(payload, items, datetime(2026, 10, 11, 23, 59, tzinfo=timezone.utc))["reasons"])
        self.assertTrue(_sprint_risk_evidence(payload, items, datetime(2026, 10, 12, tzinfo=timezone.utc))["reasons"])
        now = datetime(2026, 10, 11, 12, tzinfo=timezone.utc)
        one_day = {**payload, "start_date": "2026-10-11T00:00:00Z"}
        self.assertTrue(_sprint_risk_evidence(one_day, items, now)["available"])
        self.assertEqual([], _sprint_risk_evidence(one_day, items, now)["reasons"])
        for missing in ["start_date", "end_date", "done_mapping_available", "blocked_mapping_available"]:
            invalid = {key: value for key, value in payload.items() if key != missing}
            self.assertFalse(_sprint_risk_evidence(invalid, items, now)["available"])
        for changes in [{"end_date": "not-a-date"}, {"end_date": "2026-10-01T00:00:00Z"}, {"end_date": "2026-10-11T00:00:00"}]:
            self.assertFalse(_sprint_risk_evidence({**payload, **changes}, items, now)["available"])
        self.assertFalse(_sprint_risk_evidence(payload, [{"state": "unknown", "blocked": False}], now)["available"])

