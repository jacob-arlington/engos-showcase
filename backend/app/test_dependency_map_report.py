import unittest
from types import SimpleNamespace

from app.project_card_metrics import _dependency_graph_snapshot, _dependency_map_analysis


class DependencyMapReportTests(unittest.TestCase):
    def graph(self, declared=True, count=2):
        return _dependency_graph_snapshot({"dependency_graph": {
            "schema_version": 1, "relationships_declared": declared,
            "nodes": [{"id": f"node:{index}", "name": f"package-{index}", "version": "1.0", "credential": "must-not-leak"} for index in range(count)],
            "edges": [{"from": "node:0", "to": "node:1"}, {"from": "node:1", "to": "missing"}],
        }})

    def test_only_sanitized_package_fields_and_valid_declared_edges_are_exposed(self):
        result = _dependency_map_analysis([(SimpleNamespace(id="p", name="Project"), "Indexed SBOM", self.graph())])
        project = result["projects"][0]
        self.assertEqual([{"from": "node:0", "to": "node:1"}], project["edges"])
        self.assertEqual({"id", "name", "version", "group", "ecosystem", "type"}, set(project["nodes"][0]))
        self.assertNotIn("must-not-leak", str(result))
        self.assertFalse(project["nodes_truncated"])
        self.assertFalse(result["projects_truncated"])

    def test_relationships_are_withheld_when_the_source_does_not_declare_them(self):
        project = _dependency_map_analysis([(SimpleNamespace(id="p"), "SBOM", self.graph(False))])["projects"][0]
        self.assertEqual([], project["edges"])
        self.assertFalse(project["relationships_declared"])
        self.assertEqual(2, len(project["nodes"]))

    def test_bounds_apply_to_the_whole_response_and_keep_edges_inside_the_sample(self):
        graph = self.graph(count=2500)
        result = _dependency_map_analysis([(SimpleNamespace(id=str(index)), "SBOM", graph) for index in range(21)])
        self.assertEqual(20, len(result["projects"]))
        self.assertTrue(result["projects_truncated"])
        self.assertEqual(2500, sum(len(item["nodes"]) for item in result["projects"]))
        self.assertTrue(result["projects"][1]["nodes_truncated"])
        self.assertTrue(result["projects"][1]["edges_truncated"])
        for project in result["projects"]:
            ids = {node["id"] for node in project["nodes"]}
            self.assertTrue(all(edge["from"] in ids and edge["to"] in ids for edge in project["edges"]))


if __name__ == "__main__":
    unittest.main()
