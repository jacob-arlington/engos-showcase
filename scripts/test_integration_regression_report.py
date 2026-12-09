import io
import unittest
from run_integration_regressions import ReportResult


class IntegrationReportTests(unittest.TestCase):
    def run_fixture(self, method):
        class Fixture(unittest.TestCase):
            test_fixture = method
        return unittest.TextTestRunner(stream=io.StringIO(), resultclass=ReportResult).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Fixture))

    def test_success_and_skip_are_not_failures(self):
        passed = self.run_fixture(lambda case: case.assertTrue(True))
        self.assertTrue(passed.wasSuccessful())
        self.assertEqual(1, len(passed.cases))
        self.assertEqual([], list(passed.cases[0]))
        skipped = self.run_fixture(lambda case: case.skipTest("fixture skip"))
        self.assertTrue(skipped.wasSuccessful())
        self.assertIsNotNone(skipped.cases[0].find("skipped"))

    def test_failure_and_error_remain_failed_in_junit(self):
        failed = self.run_fixture(lambda case: case.assertEqual(1, 2))
        self.assertFalse(failed.wasSuccessful())
        self.assertIsNotNone(failed.cases[0].find("failure"))
        def raise_error(case):
            raise RuntimeError("fixture error")
        errored = self.run_fixture(raise_error)
        self.assertFalse(errored.wasSuccessful())
        self.assertIsNotNone(errored.cases[0].find("error"))

    def test_failed_subtest_is_not_reported_as_a_passing_case(self):
        def subtest(case):
            with case.subTest(account="new"):
                case.assertEqual("new", "old")
        result = self.run_fixture(subtest)
        self.assertFalse(result.wasSuccessful())
        self.assertIsNotNone(result.cases[0].find("failure"))
