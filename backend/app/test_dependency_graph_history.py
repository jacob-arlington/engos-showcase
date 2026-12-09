"""Change history carried between overwritten GitHub dependency graph payloads."""
import unittest
from datetime import datetime, timedelta, timezone

from app.dependency_graph_history import (
    MAX_HISTORY_ENTRIES,
    MAX_ITEMS_PER_ENTRY,
    carry_dependency_graph_history,
    read_graph_history,
)
from app.project_card_metrics import _dependency_graph_snapshot

T0 = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)


def payload(*nodes, status="completed", truncated=False):
    return {"source": "github", "status": status, "dependency_graph": {
        "schema_version": 1, "node_count": len(nodes), "edge_count": 0, "relationships_declared": True,
        "nodes": [{"id": f"n{index}", "name": name, "version": version, "type": "library", "group": "", "ecosystem": ecosystem}
                  for index, (ecosystem, name, version) in enumerate(nodes)],
        "edges": [], "nodes_truncated": truncated, "edges_truncated": False,
    }} if status == "completed" else {"source": "github", "status": status, "report_id": "test-only-report"}


def carry(previous, new, observed_at, previous_observed_at=None):
    graph = lambda value: _dependency_graph_snapshot(value) if isinstance(value, dict) and value.get("status") == "completed" else None
    return carry_dependency_graph_history(previous, graph(previous), previous_observed_at, new, graph(new), observed_at)


class DependencyGraphHistoryTests(unittest.TestCase):
    def test_first_completed_graph_starts_tracking_without_inventing_a_change(self):
        result = carry(None, payload(("npm", "react", "18.3.1")), T0)
        history = read_graph_history(result)
        self.assertEqual(T0.isoformat(), history["tracked_since"])
        self.assertEqual([], history["entries"])
        self.assertEqual(0, history["comparisons"])
        self.assertEqual("completed", result["status"])

    def test_added_removed_and_version_changes_are_recorded_against_previous_sync(self):
        before = carry(None, payload(("npm", "react", "18.3.1"), ("npm", "left-pad", "1.0.0")), T0)
        after = carry(before, payload(("npm", "react", "19.0.0"), ("pypi", "requests", "2.32.3")), T0 + timedelta(days=1))
        history = read_graph_history(after)
        self.assertEqual(1, history["comparisons"])
        entry = history["entries"][0]
        self.assertEqual(T0.isoformat(), entry["previous_observed_at"])
        self.assertEqual((1, 1, 1), (entry["added_count"], entry["removed_count"], entry["version_changed_count"]))
        self.assertEqual(["requests (pypi)"], entry["added"])
        self.assertEqual(["left-pad (npm)"], entry["removed"])
        self.assertEqual([{"package": "react (npm)", "from": "18.3.1", "to": "19.0.0"}], entry["version_changed"])

    def test_unchanged_sync_counts_comparison_but_records_no_change(self):
        first = carry(None, payload(("npm", "react", "18.3.1")), T0)
        second = carry(first, payload(("npm", "react", "18.3.1")), T0 + timedelta(hours=1))
        history = read_graph_history(second)
        self.assertEqual(1, history["comparisons"])
        self.assertEqual([], history["entries"])
        self.assertEqual(T0.isoformat(), history["tracked_since"])

    def test_legacy_graph_without_history_is_compared_using_its_ingest_time(self):
        legacy = payload(("npm", "react", "18.3.1"))
        result = carry(legacy, payload(("npm", "react", "19.0.0")), T0 + timedelta(days=1), previous_observed_at=T0)
        entry = read_graph_history(result)["entries"][0]
        self.assertEqual(T0.isoformat(), entry["previous_observed_at"])
        self.assertEqual(1, entry["version_changed_count"])

    def test_pending_report_carries_baseline_so_next_completed_sync_is_still_compared(self):
        first = carry(None, payload(("npm", "react", "18.3.1")), T0)
        pending = carry(first, payload(status="pending"), T0 + timedelta(hours=1))
        self.assertEqual("pending", pending["status"])
        self.assertNotIn("dependency_graph", pending)
        self.assertEqual(T0.isoformat(), pending["graph_history"]["baseline"]["observed_at"])
        completed = carry(pending, payload(("npm", "react", "18.3.1"), ("npm", "vite", "7.0.0")), T0 + timedelta(hours=2))
        history = read_graph_history(completed)
        self.assertNotIn("baseline", completed["graph_history"])
        self.assertEqual(["vite (npm)"], history["entries"][0]["added"])
        self.assertEqual(T0.isoformat(), history["entries"][0]["previous_observed_at"])

    def test_truncated_graph_withholds_diff_instead_of_reporting_partial_changes(self):
        first = carry(None, payload(("npm", "react", "18.3.1")), T0)
        truncated = carry(first, payload(("npm", "vite", "7.0.0"), truncated=True), T0 + timedelta(hours=1))
        entry = read_graph_history(truncated)["entries"][0]
        self.assertFalse(entry["comparable"])
        self.assertIn("truncated", entry["reason"])
        self.assertNotIn("added", entry)

    def test_history_and_item_lists_are_bounded(self):
        current = carry(None, payload(("npm", "base", "1.0.0")), T0)
        for index in range(MAX_HISTORY_ENTRIES + 3):
            nodes = [("npm", f"pkg-{index}-{item}", "1.0.0") for item in range(MAX_ITEMS_PER_ENTRY + 4)]
            current = carry(current, payload(*nodes), T0 + timedelta(hours=index + 1))
        history = read_graph_history(current)
        self.assertEqual(MAX_HISTORY_ENTRIES, len(history["entries"]))
        self.assertEqual(MAX_HISTORY_ENTRIES + 3, history["comparisons"])
        self.assertTrue(all(len(entry["added"]) <= MAX_ITEMS_PER_ENTRY for entry in history["entries"]))
        self.assertEqual(MAX_ITEMS_PER_ENTRY + 4, history["entries"][-1]["added_count"])

    def test_malformed_history_is_rejected_by_reader(self):
        base = carry(None, payload(("npm", "react", "18.3.1")), T0)
        for broken in (
            {**base["graph_history"], "schema_version": 99},
            {**base["graph_history"], "tracked_since": "yesterday"},
            {**base["graph_history"], "entries": [{"observed_at": T0.isoformat(), "added_count": -1}]},
            {**base["graph_history"], "entries": [{}] * (MAX_HISTORY_ENTRIES + 1)},
        ):
            self.assertIsNone(read_graph_history({**base, "graph_history": broken}))
        self.assertIsNone(read_graph_history({"status": "completed"}))


if __name__ == "__main__":
    unittest.main()
