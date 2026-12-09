import unittest

from app.automation_artifacts import (
    AUTOMATION_ARTIFACT_GENERATION_VERSION,
    automation_artifact_fingerprint,
    clean_automation_generation_result,
    configured_test_framework,
)


class AutomationArtifactHelperTests(unittest.TestCase):
    def test_framework_must_be_selected_and_have_an_explicit_onboarding_language(self) -> None:
        configuration = {
            "testFrameworks": ["Playwright", "Pytest"],
            "testFrameworkLanguages": {"Playwright": "TypeScript", "Pytest": "Python"},
        }

        self.assertEqual(
            ("Playwright", "TypeScript"),
            configured_test_framework(configuration, "playwright", "typescript"),
        )
        with self.assertRaises(ValueError):
            configured_test_framework(configuration, "Cypress", "TypeScript")
        with self.assertRaises(ValueError):
            configured_test_framework(
                {"testFrameworks": ["Playwright"], "testFrameworkLanguages": {}},
                "Playwright",
                "TypeScript",
            )

    def test_artifact_fingerprint_binds_the_approved_case_framework_and_language(self) -> None:
        fingerprint = automation_artifact_fingerprint("case-review-fingerprint", "Playwright", "TypeScript")

        self.assertEqual(64, len(fingerprint))
        self.assertNotEqual(
            fingerprint,
            automation_artifact_fingerprint("case-review-fingerprint", "Playwright", "JavaScript"),
        )
        self.assertNotEqual(
            fingerprint,
            automation_artifact_fingerprint("different-case", "Playwright", "TypeScript"),
        )
        self.assertTrue(AUTOMATION_ARTIFACT_GENERATION_VERSION)

    def test_generation_result_sanitizes_filename_and_keeps_missing_context_explicit(self) -> None:
        artifact = clean_automation_generation_result(
            {
                "filename": "../../private/Sign In.ts",
                "code": "test('sign in', async ({ page }) => {});",
                "missing_context": ["The application URL was not configured."],
            },
            framework="Playwright",
            language="TypeScript",
        )

        self.assertEqual("Sign-In.spec.ts", artifact["file_name"])
        self.assertEqual("needs_context", artifact["status"])
        self.assertEqual(["The application URL was not configured."], artifact["missing_context"])
        self.assertIn("test('sign in'", artifact["source_code"])

    def test_empty_code_cannot_become_a_draft_or_claim_execution(self) -> None:
        artifact = clean_automation_generation_result(
            {"filename": "suite.py", "code": "  ", "missing_context": []},
            framework="Pytest",
            language="Python",
        )

        self.assertEqual("needs_context", artifact["status"])
        self.assertEqual("", artifact["source_code"])
        self.assertTrue(artifact["missing_context"])
        self.assertIn("execut", artifact["execution_status"].casefold())


if __name__ == "__main__":
    unittest.main()
