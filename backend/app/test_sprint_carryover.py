import unittest

import httpx

from app.integration_ingestion import _ado_carryover_evidence, _jira_carryover_evidence


class SprintCarryoverTests(unittest.TestCase):
    def test_jira_carryover_reconstructs_membership_and_status_at_actual_close(self):
        import json

        issues = [
            {"id": str(index), "fields": {"created": created, "customfield_10020": [{"id": 3}, {"id": 4}],
                "status": {"id": "done", "statusCategory": {"key": "done"}}}}
            for index, created in [(1, "2026-10-01T00:00:00Z"), (2, "2026-10-01T00:00:00Z"), (3, "2026-10-06T00:00:00Z"), (4, "2026-10-01T00:00:00Z")]
        ]
        issues[1]["fields"]["status"]["id"] = "open"
        history_complete = True

        def respond(request):
            if request.url.path.endswith("/sprint"):
                return httpx.Response(200, json={"isLast": True, "values": [{"id": 3, "state": "closed", "completeDate": "2026-10-04T00:00:00Z"}]})
            if request.url.path.endswith("/statuses"):
                return httpx.Response(200, json=[{"statuses": [
                    {"id": "done", "statusCategory": {"key": "done"}},
                    {"id": "open", "statusCategory": {"key": "new"}},
                ]}])
            self.assertEqual(["1", "2", "4"], json.loads(request.content)["issueIdsOrKeys"])
            return httpx.Response(200, json={"issueChangeLogs": [
                {"issueId": "1", "changeHistories": [{"created": "2026-10-06T00:00:00Z", "items": [
                    {"fieldId": "status", "from": "open", "to": "done", "fromString": "Open", "toString": "Done"},
                    {"fieldId": "customfield_10020", "from": "3", "to": "3,4"},
                ]}]},
                {"issueId": "2", "changeHistories": [{"created": "2026-10-06T00:00:00Z", "items": [
                    {"fieldId": "status", "from": "done", "to": "open", "fromString": "Done", "toString": "Open"},
                ]}]},
                {"issueId": "4", "changeHistories": [{"created": "2026-10-06T00:00:00Z", "items": [
                    {"fieldId": "customfield_10020", "from": "", "to": "3,4"},
                ]}]},
            ], **({} if history_complete else {"nextPageToken": "repeat"})})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            evidence = _jira_carryover_evidence(client, "https://jira.test", None, "2", "TEST",
                {"startDate": "2026-10-05T00:00:00Z"}, issues, "customfield_10020")
            self.assertTrue(evidence["carryover_available"])
            self.assertEqual(["1"], evidence["carryover_item_ids"])
            history_complete = False
            evidence = _jira_carryover_evidence(client, "https://jira.test", None, "2", "TEST",
                {"startDate": "2026-10-05T00:00:00Z"}, issues, "customfield_10020")
            self.assertFalse(evidence["carryover_available"])

    def test_jira_missing_or_ambiguous_boundary_fails_closed(self):
        invalid_inventories = [
            {"total": 2, "values": [{"id": 3, "state": "closed", "completeDate": "2026-10-04T00:00:00Z"}]},
            {"isLast": True, "values": [{"id": 3, "state": "closed"}]},
            {"isLast": True, "values": [{"id": index, "state": "closed", "completeDate": "2026-10-04T00:00:00Z"} for index in (2, 3)]},
        ]
        for inventory in invalid_inventories:
            with self.subTest(inventory=inventory), httpx.Client(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=inventory))) as client:
                evidence = _jira_carryover_evidence(client, "https://jira.test", None, "2", "TEST",
                    {"startDate": "2026-10-05T00:00:00Z"}, [], "customfield_10020")
                self.assertFalse(evidence["carryover_available"])
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
            200, json={"total": 0, "values": []}))) as client:
            evidence = _jira_carryover_evidence(client, "https://jira.test", None, "2", "TEST",
                {"startDate": "2026-10-05T00:00:00Z"}, [], None)
            self.assertTrue(evidence["carryover_available"])
            self.assertEqual([], evidence["carryover_item_ids"])

    def test_previous_iteration_state_is_read_at_finish_not_from_current_state(self):
        iteration = {"id": "current", "path": "Project\\Current", "attributes": {"startDate": "2026-10-05T00:00:00Z"}}
        current = {
            1: {"System.IterationPath": "Project\\Current", "System.CreatedDate": "2026-09-01T00:00:00Z"},
            2: {"System.IterationPath": "Project\\Current", "System.CreatedDate": "2026-09-01T00:00:00Z"},
            3: {"System.IterationPath": "Project\\Current", "System.CreatedDate": "2026-10-06T00:00:00Z"},
        }
        history = [
            {"id": 1, "fields": {"System.IterationPath": "Project\\Previous", "System.State": "Doing"}},
            {"id": 2, "fields": {"System.IterationPath": "Project\\Previous", "System.State": "Done"}},
        ]
        inventory_complete = True

        def respond(request):
            if request.url.path.endswith("/iterations"):
                return httpx.Response(200, json={"count": 2 if inventory_complete else 3, "value": [
                    {"id": "previous", "path": "Project\\Previous", "attributes": {
                        "timeFrame": "past", "finishDate": "2026-10-03T00:00:00Z"}},
                    iteration,
                ]})
            self.assertEqual("2026-10-03T00:00:00+00:00", request.url.params["asOf"])
            self.assertEqual("1,2", request.url.params["ids"])
            self.assertEqual("System.State,System.IterationPath", request.url.params["fields"])
            return httpx.Response(200, json={"value": history})

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            evidence = _ado_carryover_evidence(client, "https://dev.azure.com/test", None,
                "https://dev.azure.com/test/project/team/iterations", iteration, current, {"done"})
            self.assertTrue(evidence["carryover_available"])
            self.assertEqual(["1"], evidence["carryover_item_ids"])
            self.assertEqual("previous", evidence["previous_iteration_id"])
            for invalid in [history[:1], [history[0], history[0]], [{"id": 1, "fields": {}}, history[1]]]:
                history = invalid
                evidence = _ado_carryover_evidence(client, "https://dev.azure.com/test", None,
                    "https://dev.azure.com/test/project/team/iterations", iteration, current, {"done"})
                self.assertFalse(evidence["carryover_available"])
            inventory_complete = False
            evidence = _ado_carryover_evidence(client, "https://dev.azure.com/test", None,
                "https://dev.azure.com/test/project/team/iterations", iteration, current, {"done"})
            self.assertFalse(evidence["carryover_available"])

    def test_complete_inventory_with_no_prior_iteration_is_zero(self):
        with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
            200, json={"count": 0, "value": []}))) as client:
            evidence = _ado_carryover_evidence(client, "https://dev.azure.com/test", None,
                "https://dev.azure.com/test/project/team/iterations",
                {"path": "Project\\Current", "attributes": {"startDate": "2026-10-05T00:00:00Z"}}, {}, {"done"})
            self.assertTrue(evidence["carryover_available"])
            self.assertEqual([], evidence["carryover_item_ids"])
