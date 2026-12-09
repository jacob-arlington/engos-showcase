"""Run isolated integration regressions and emit real JUnit results for CI."""
import argparse
import os
import sys
import time
import unittest
# Audited XML import: serialization of locally generated test results; no XML input is parsed here.
from xml.etree.ElementTree import Element, SubElement, ElementTree
from pathlib import Path

MODULES = ["test_integration_regression_report"] + [f"app.{name}" for name in (
    "test_integration_flow", "test_github_app", "test_integration_oauth_api",
    "test_provider_oauth", "test_integration_ingestion", "test_github_coverage",
    "test_github_junit", "test_github_sarif", "test_github_sbom_attestation", "test_card_metrics",
    "test_artifact_ingestion", "test_provider_evidence", "test_risk_assessment_policy",
    "test_risk_assessment_schema", "test_risk_assessment_api", "test_quality_score_policy",
    "test_quality_score_evidence", "test_quality_score_api", "test_risk_reduction_api", "test_strategic_risk_api", "test_analysis_provenance", "test_ai_recommendations")]


class ReportResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = []

    def startTest(self, test):
        self.started = time.monotonic()
        self.case = Element("testcase", classname=test.__class__.__module__ + "." + test.__class__.__name__, name=test._testMethodName)
        super().startTest(test)

    def stopTest(self, test):
        self.case.set("time", f"{time.monotonic() - self.started:.6f}")
        self.cases.append(self.case)
        super().stopTest(test)

    def addFailure(self, test, err):
        SubElement(self.case, "failure").text = self._exc_info_to_string(err, test)
        super().addFailure(test, err)

    def addError(self, test, err):
        SubElement(self.case, "error").text = self._exc_info_to_string(err, test)
        super().addError(test, err)

    def addSkip(self, test, reason):
        SubElement(self.case, "skipped", message=reason)
        super().addSkip(test, reason)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            SubElement(self.case, "failure" if issubclass(err[0], test.failureException) else "error",
                message=str(subtest)).text = self._exc_info_to_string(err, test)
        super().addSubTest(test, subtest, err)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--junit", default="test-results/integration-regressions.xml")
    parser.add_argument("--all", action="store_true", help="Include all offline backend tests; live acceptance remains opt-in.")
    args = parser.parse_args()
    # Fixtures use a fresh key, never the deployment's encryption key or vault.
    from cryptography.fernet import Fernet
    os.environ["INTEGRATION_ENCRYPTION_KEY"] = Fernet.generate_key().decode("ascii")
    os.environ["DATABASE_URL"] = "sqlite://"
    started = time.monotonic()
    if args.all:
        import app
        package = Path(app.__file__).parent
        tests = unittest.TestSuite([
            unittest.defaultTestLoader.loadTestsFromName("test_integration_regression_report"),
            unittest.defaultTestLoader.discover(str(package), pattern="test_*.py", top_level_dir=str(package.parent)),
        ])
    else:
        tests = unittest.defaultTestLoader.loadTestsFromNames(MODULES)
    result = unittest.TextTestRunner(resultclass=ReportResult).run(tests)
    suite = Element("testsuite", name="EngOS integration regressions", tests=str(len(result.cases)),
        failures=str(sum(case.find("failure") is not None for case in result.cases)),
        errors=str(sum(case.find("error") is not None for case in result.cases)),
        skipped=str(len(result.skipped)), time=f"{time.monotonic() - started:.6f}")
    suite.extend(result.cases)
    destination = Path(args.junit)
    destination.parent.mkdir(parents=True, exist_ok=True)
    ElementTree(suite).write(destination, encoding="utf-8", xml_declaration=True)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
