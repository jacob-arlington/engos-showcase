import json
import unittest

from app.artifact_ingestion import EvidenceParseError, MAX_ARTIFACT_BYTES, MAX_BOM_GRAPH_NODES, MAX_JUNIT_CASES, MAX_JUNIT_TIMING_CASES, parse_evidence


class EvidenceParsingTests(unittest.TestCase):
    def test_utf16_entity_and_document_type_reports_are_rejected(self):
        unsafe = '<!DOCTYPE testsuite [<!ENTITY payload "expanded">]><testsuite><testcase name="&payload;"/></testsuite>'
        for encoding in ("utf-8", "utf-16", "utf-16-be"):
            with self.subTest(encoding=encoding), self.assertRaises(EvidenceParseError):
                parse_evidence("junit", "unsafe.xml", unsafe.encode(encoding))

    def test_junit_counts_cases_by_outcome(self):
        content = b"""<testsuites><testsuite><testcase/><testcase><failure/></testcase><testcase><error/></testcase><testcase><skipped/></testcase></testsuite></testsuites>"""
        result = parse_evidence("junit", "run.xml", content)
        self.assertEqual(result["kind"], "test_result")
        self.assertEqual(
            {key: result["summary"][key] for key in ("tests", "passed", "failures", "errors", "skipped", "suite_count")},
            {"tests": 4, "passed": 1, "failures": 1, "errors": 1, "skipped": 1, "suite_count": 1},
        )

    def test_junit_normalizes_case_results_and_only_persists_safe_metadata(self):
        content = b"""<testsuites><testsuite name="auth" timestamp="2026-09-30T10:00:00+08:00">
            <testcase classname="engos.AuthTests" name="login works" time="0.25"/>
            <testcase classname="engos.AuthTests" name="retry then pass" time="0.5"><flakyFailure message="private detail">secret output</flakyFailure></testcase>
            <testcase classname="engos.AuthTests" name="rejects invalid token"><failure message="private detail">secret stack trace</failure></testcase>
            <testcase classname="engos.AuthTests" name="skips unsupported flow"><skipped/></testcase>
        </testsuite></testsuites>"""

        summary = parse_evidence("junit", "run.xml", content)["summary"]

        self.assertEqual(summary["execution_started_at"], "2026-09-30T02:00:00+00:00")
        self.assertEqual(summary["timestamped_cases"], 4)
        self.assertEqual(summary["test_cases_recorded"], 4)
        self.assertEqual(summary["test_cases_truncated"], 0)
        self.assertEqual(summary["explicit_flaky_count"], 1)
        self.assertEqual(
            [(case["name"], case["outcome"], case["explicit_flaky"]) for case in summary["test_cases"]],
            [
                ("login works", "passed", False),
                ("retry then pass", "passed", True),
                ("rejects invalid token", "failed", False),
                ("skips unsupported flow", "skipped", False),
            ],
        )
        self.assertEqual(summary["test_cases"][0]["duration_seconds"], 0.25)
        self.assertEqual(summary["test_cases"][0]["execution_timestamp"], "2026-09-30T02:00:00+00:00")
        self.assertNotIn("secret output", str(summary))
        self.assertNotIn("secret stack trace", str(summary))
        self.assertNotIn("private detail", str(summary))

    def test_junit_case_details_are_bounded_but_aggregate_counts_are_preserved(self):
        cases = "".join(f'<testcase classname="pkg.Tests" name="case-{index}"/>' for index in range(MAX_JUNIT_CASES + 1))
        content = f"<testsuite>{cases}</testsuite>".encode()

        summary = parse_evidence("junit", "large-suite.xml", content)["summary"]

        self.assertEqual(summary["tests"], MAX_JUNIT_CASES + 1)
        self.assertEqual(summary["test_cases_recorded"], MAX_JUNIT_CASES)
        self.assertEqual(summary["test_cases_truncated"], 1)
        self.assertEqual(len(summary["test_cases"]), MAX_JUNIT_CASES)

    def test_junit_timing_samples_are_explicit_bounded_and_cover_cases_past_detail_cap(self):
        for count, expected in ((MAX_JUNIT_CASES + 1, MAX_JUNIT_CASES + 1), (MAX_JUNIT_TIMING_CASES + 1, None)):
            with self.subTest(count=count):
                content = ('<testsuite>' + '<testcase name="private" time="0.25"/>' * count + '</testsuite>').encode()
                summary = parse_evidence('junit', 'timed.xml', content, include_timing_samples=True)['summary']
                samples = summary['_duration_samples']
                if expected is None:
                    self.assertIsNone(samples)
                else:
                    self.assertEqual(expected, len(samples))
                    self.assertTrue(all(item == 0.25 for item in samples))
                self.assertEqual(MAX_JUNIT_CASES, len(summary['test_cases']))
        plain = parse_evidence('junit', 'timed.xml', b'<testsuite><testcase time="1"/></testsuite>')['summary']
        self.assertNotIn('_duration_samples', plain)

    def test_junit_rejects_naive_suite_times_as_untrusted_execution_metadata(self):
        content = b'<testsuite timestamp="2026-09-30T10:00:00"><testcase classname="pkg.Tests" name="test" time="NaN"/></testsuite>'

        summary = parse_evidence("junit", "naive-time.xml", content)["summary"]

        self.assertIsNone(summary["execution_started_at"])
        self.assertEqual(summary["timestamped_cases"], 0)
        self.assertIsNone(summary["test_cases"][0]["duration_seconds"])
        self.assertNotIn("execution_timestamp", summary["test_cases"][0])

    def test_cucumber_messages_reduce_final_scenario_attempts_to_safe_counts(self):
        timestamp = {"seconds": 1791158400, "nanos": 123000000}
        messages = [
            {"pickle": {"id": "pickle-pass", "name": "Private customer scenario", "uri": "features/private.feature"}},
            {"pickle": {"id": "pickle-retry", "name": "Private retried scenario", "uri": "features/private.feature"}},
            {"testCase": {"id": "case-pass", "pickleId": "pickle-pass", "testSteps": [{"id": "step-pass", "pickleStepId": "pickle-step-pass"}]}},
            {"testCase": {"id": "case-retry", "pickleId": "pickle-retry", "testSteps": [{"id": "step-retry", "pickleStepId": "pickle-step-retry"}]}},
            {"testCaseStarted": {"id": "attempt-pass", "testCaseId": "case-pass", "attempt": 0, "timestamp": timestamp}},
            {"testStepFinished": {"testCaseStartedId": "attempt-pass", "testStepId": "step-pass", "testStepResult": {"status": "PASSED", "duration": {"seconds": 0, "nanos": 1000}}, "timestamp": timestamp}},
            {"testCaseFinished": {"testCaseStartedId": "attempt-pass", "timestamp": timestamp, "willBeRetried": False}},
            {"testCaseStarted": {"id": "attempt-retry-0", "testCaseId": "case-retry", "attempt": 0, "timestamp": timestamp}},
            {"testStepFinished": {"testCaseStartedId": "attempt-retry-0", "testStepId": "step-retry", "testStepResult": {"status": "FAILED", "duration": {"seconds": 0, "nanos": 2000}, "message": "private failure text"}, "timestamp": timestamp}},
            {"testCaseFinished": {"testCaseStartedId": "attempt-retry-0", "timestamp": timestamp, "willBeRetried": True}},
            {"testCaseStarted": {"id": "attempt-retry-1", "testCaseId": "case-retry", "attempt": 1, "timestamp": timestamp}},
            {"testStepFinished": {"testCaseStartedId": "attempt-retry-1", "testStepId": "step-retry", "testStepResult": {"status": "PASSED", "duration": {"seconds": 0, "nanos": 3000}}, "timestamp": timestamp}},
            {"testCaseFinished": {"testCaseStartedId": "attempt-retry-1", "timestamp": timestamp, "willBeRetried": False}},
            {"attachment": {"body": "private attachment body", "contentEncoding": "IDENTITY", "mediaType": "text/plain"}},
            {"testRunFinished": {"success": True, "timestamp": timestamp}},
        ]
        content = "\n".join(json.dumps(message) for message in messages).encode()

        parsed = parse_evidence("cucumber_messages", "execution.ndjson", content)

        self.assertEqual("test_result", parsed["kind"])
        self.assertEqual(
            {
                "scenario_count": 2,
                "passed_scenarios": 2,
                "failed_scenarios": 0,
                "skipped_scenarios": 0,
                "pending_scenarios": 0,
                "unknown_scenarios": 0,
                "retried_scenarios": 1,
                "run_success": True,
                "run_finished_at": "2026-10-05T00:00:00.123000+00:00",
            },
            parsed["summary"],
        )
        self.assertNotIn("Private customer scenario", str(parsed["summary"]))
        self.assertNotIn("private failure text", str(parsed["summary"]))
        self.assertNotIn("private attachment body", str(parsed["summary"]))

    def test_cucumber_messages_reject_malformed_or_incomplete_runs(self):
        with self.assertRaises(EvidenceParseError):
            parse_evidence("cucumber_messages", "invalid.ndjson", b"not-json\n")

        messages = [
            {"pickle": {"id": "pickle-1", "name": "scenario", "uri": "features/a.feature"}},
            {"testCase": {"id": "case-1", "pickleId": "pickle-1", "testSteps": [{"id": "step-1"}]}},
            {"testCaseStarted": {"id": "attempt-1", "testCaseId": "case-1", "attempt": 0, "timestamp": {"seconds": 1791158400, "nanos": 0}}},
            {"testStepFinished": {"testCaseStartedId": "attempt-1", "testStepId": "step-1", "testStepResult": {"status": "PASSED", "duration": {"seconds": 0, "nanos": 1000}}, "timestamp": {"seconds": 1791158400, "nanos": 0}}},
            {"testCaseFinished": {"testCaseStartedId": "attempt-1", "timestamp": {"seconds": 1791158400, "nanos": 0}, "willBeRetried": False}},
        ]
        with self.assertRaises(EvidenceParseError):
            parse_evidence("cucumber_messages", "incomplete.ndjson", "\n".join(json.dumps(message) for message in messages).encode())

    def test_cobertura_and_lcov_calculate_weighted_line_coverage_inputs(self):
        cobertura = parse_evidence("cobertura", "coverage.xml", b'<coverage lines-valid="20" lines-covered="15" branches-valid="4" branches-covered="3"/>')
        self.assertEqual(cobertura["summary"]["line_coverage_percent"], 75.0)
        self.assertEqual(cobertura["summary"]["covered_branches"], 3)

        lcov = parse_evidence("lcov", "lcov.info", b"SF:a.py\nLF:10\nLH:8\nBRF:2\nBRH:1\nend_of_record\nSF:b.py\nLF:10\nLH:5\nend_of_record\n")
        self.assertEqual(lcov["summary"]["total_lines"], 20)
        self.assertEqual(lcov["summary"]["covered_lines"], 13)
        self.assertEqual(lcov["summary"]["line_coverage_percent"], 65.0)

    def test_sarif_preserves_warning_count_without_code_and_rejects_failed_execution(self):
        document = {"version": "2.1.0", "runs": [{
            "tool": {"driver": {"name": "Semgrep OSS"}}, "results": [],
            "invocations": [{"executionSuccessful": True, "toolExecutionNotifications": [
                {"level": "warning", "message": {"text": "PRIVATE_SOURCE_MUST_NOT_BE_RETAINED"}},
                {"level": "note"},
            ]}],
        }]}
        summary = parse_evidence("sarif", "real.sarif", json.dumps(document).encode())["summary"]
        self.assertEqual(0, summary["findings_total"])
        self.assertEqual(1, summary["scan_warning_or_error_notifications"])
        self.assertNotIn("PRIVATE_SOURCE_MUST_NOT_BE_RETAINED", json.dumps(summary))
        document["runs"][0]["invocations"][0]["executionSuccessful"] = False
        with self.assertRaises(EvidenceParseError):
            parse_evidence("sarif", "failed.sarif", json.dumps(document).encode())

    def test_sarif_source_coverage_requires_consistent_nonnegative_integer_counts(self):
        coverage = {"schema_version": 1, "expected_source_files": 189, "scanned_source_files": 189,
                    "missing_source_files": 0, "scanner_errors": 0}
        document = {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "Semgrep OSS"}},
            "results": [], "properties": {"engos_coverage": coverage}}]}
        summary = parse_evidence("sarif", "scan.sarif", json.dumps(document).encode())["summary"]
        self.assertEqual(189, summary["source_coverage"]["scanned_source_files"])
        for invalid in (True, -1, "189", 188):
            coverage["scanned_source_files"] = invalid
            with self.assertRaises(EvidenceParseError):
                parse_evidence("sarif", "scan.sarif", json.dumps(document).encode())

    def test_sarif_normalizes_severity_and_excludes_suppressed_findings(self):
        document = {
            "version": "2.1.0",
            "runs": [{
                "tool": {"driver": {"name": "scanner", "rules": [
                    {"id": "SEC-1", "properties": {"security-severity": "9.1"}},
                ]}},
                "results": [
                    {"ruleId": "SEC-1", "level": "warning"},
                    {"ruleId": "OTHER", "level": "error"},
                    {"ruleId": "SEC-1", "suppressions": [{"kind": "external"}]},
                ],
            }],
        }
        result = parse_evidence("sarif", "scan.sarif", json.dumps(document).encode())
        self.assertEqual(result["summary"]["findings_total"], 2)
        self.assertEqual(result["summary"]["suppressed_findings"], 1)
        self.assertEqual(result["summary"]["by_severity"], {"critical": 1, "high": 1, "medium": 0, "low": 0})

    def test_cyclonedx_and_spdx_count_components_and_licenses(self):
        cyclonedx = {
            "bomFormat": "CycloneDX",
            "components": [{
                "type": "library", "bom-ref": "pkg:npm/@engos/app@1.0.0", "purl": "pkg:npm/@engos/app@1.0.0", "name": "@engos/app", "version": "1.0.0",
                "licenses": [{"license": {"id": "MIT"}}],
                "components": [{
                    "type": "library", "bom-ref": "pkg:npm/runtime@2.0.0", "purl": "pkg:pypi/runtime@2.0.0", "name": "runtime", "version": "2.0.0",
                    "licenses": [{"license": {"id": "Apache-2.0"}}],
                }],
            }],
            "dependencies": [{"ref": "pkg:npm/@engos/app@1.0.0", "dependsOn": ["pkg:npm/runtime@2.0.0"]}],
        }
        bom = parse_evidence("cyclonedx", "bom.json", json.dumps(cyclonedx).encode())
        self.assertEqual(bom["summary"]["component_count"], 2)
        self.assertEqual(bom["summary"]["license_count"], 2)
        graph = bom["summary"]["dependency_graph"]
        self.assertEqual(graph["schema_version"], 2)
        self.assertEqual(graph["node_count"], 2)
        self.assertEqual(graph["edge_count"], 1)
        self.assertEqual(graph["nodes"][0]["name"], "@engos/app")
        self.assertEqual(graph["nodes"][0]["ecosystem"], "npm")
        self.assertEqual(graph["nodes"][0]["licenses"], ["MIT"])
        self.assertEqual(graph["nodes"][1]["licenses"], ["Apache-2.0"])
        self.assertEqual(graph["nodes"][1]["ecosystem"], "pypi")
        self.assertNotIn("pkg:npm/@engos/app@1.0.0", json.dumps(graph))

        spdx = {"spdxVersion": "SPDX-2.3", "packages": [
            {"SPDXID": "SPDXRef-App", "name": "engos-app", "versionInfo": "1.0.0", "licenseDeclared": "MIT", "licenseConcluded": "MIT", "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:npm/engos-app@1.0.0"}]},
            {"SPDXID": "SPDXRef-Runtime", "name": "runtime", "versionInfo": "2.0.0", "licenseDeclared": "Apache-2.0", "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:pypi/runtime@2.0.0"}]},
        ], "relationships": [{
            "spdxElementId": "SPDXRef-App", "relationshipType": "DEPENDS_ON", "relatedSpdxElement": "SPDXRef-Runtime",
        }]}
        package_report = parse_evidence("spdx", "packages.json", json.dumps(spdx).encode())
        self.assertEqual(package_report["summary"]["component_count"], 2)
        self.assertEqual(package_report["summary"]["license_count"], 2)
        self.assertEqual(package_report["summary"]["relationship_count"], 1)
        self.assertEqual(package_report["summary"]["dependency_graph"]["edge_count"], 1)
        self.assertEqual(package_report["summary"]["dependency_graph"]["nodes"][0]["ecosystem"], "npm")
        self.assertEqual(package_report["summary"]["dependency_graph"]["schema_version"], 2)
        self.assertEqual(package_report["summary"]["dependency_graph"]["nodes"][0]["licenses"], ["MIT"])
        self.assertEqual(package_report["summary"]["dependency_graph"]["nodes"][1]["licenses"], ["Apache-2.0"])
        self.assertNotIn("SPDXRef-App", json.dumps(package_report["summary"]["dependency_graph"]))

    def test_sbom_dependency_graph_nodes_are_bounded(self):
        document = {
            "bomFormat": "CycloneDX",
            "components": [
                {"type": "library", "bom-ref": f"pkg:npm/library-{index}@1.0.0", "name": f"library-{index}", "version": "1.0.0"}
                for index in range(MAX_BOM_GRAPH_NODES + 1)
            ],
        }

        graph = parse_evidence("cyclonedx", "large-bom.json", json.dumps(document).encode())["summary"]["dependency_graph"]

        self.assertEqual(graph["node_count"], MAX_BOM_GRAPH_NODES)
        self.assertEqual(len(graph["nodes"]), MAX_BOM_GRAPH_NODES)
        self.assertTrue(graph["nodes_truncated"])
        self.assertFalse(graph["relationships_declared"])

    def test_rejects_mismatched_or_unsafe_inputs_and_oversized_files(self):
        cases = [
            ("junit", "report.json", b"{}"),
            ("junit", "report.xml", b"<!DOCTYPE tests [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><testsuite>&x;</testsuite>"),
            ("cobertura", "report.xml", b"<coverage lines-valid='0' lines-covered='0'/>") ,
            ("unknown", "report.bin", b"x"),
        ]
        for artifact_format, filename, content in cases:
            with self.subTest(artifact_format=artifact_format, filename=filename):
                with self.assertRaises(EvidenceParseError):
                    parse_evidence(artifact_format, filename, content)
        with self.assertRaises(EvidenceParseError):
            parse_evidence("lcov", "large.info", b"x" * (MAX_ARTIFACT_BYTES + 1))

    def test_rejects_deep_json_and_component_trees(self):
        deeply_nested_json = (b"[" * 1100) + b"0" + (b"]" * 1100)
        with self.assertRaises(EvidenceParseError):
            parse_evidence("spdx", "deep.json", deeply_nested_json)

        component = {"type": "library"}
        root = component
        for _ in range(66):
            child = {"type": "library"}
            root["components"] = [child]
            root = child
        document = {"bomFormat": "CycloneDX", "components": [component]}
        with self.assertRaises(EvidenceParseError):
            parse_evidence("cyclonedx", "deep.json", json.dumps(document).encode())

    def test_filename_is_reduced_to_a_safe_basename(self):
        result = parse_evidence("lcov", r"C:\\private\\..\\coverage.info", b"SF:a.py\nLF:1\nLH:1\nend_of_record\n")
        self.assertEqual(result["filename"], "coverage.info")


if __name__ == "__main__":
    unittest.main()
