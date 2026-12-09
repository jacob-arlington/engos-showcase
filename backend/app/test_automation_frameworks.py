import unittest

from fastapi import HTTPException

from app.automation_frameworks import normalize_test_framework_settings
from app.integration_api import _onboarding_configuration
from app.models import Project


class TestAutomationFrameworkSettings(unittest.TestCase):
    def test_framework_names_are_canonical_deduplicated_and_none_is_exclusive(self) -> None:
        normalized = normalize_test_framework_settings({
            "testFrameworks": ["playwright", "Playwright", "None"],
            "testFrameworkLanguages": {},
        })

        self.assertEqual(["Playwright"], normalized["testFrameworks"])
        self.assertEqual({}, normalized["testFrameworkLanguages"])

    def test_single_language_frameworks_are_resolved_without_guessing(self) -> None:
        normalized = normalize_test_framework_settings({
            "testFrameworks": ["Pytest", "JUnit", "K6", "Postman"],
            "testFrameworkLanguages": {},
        })

        self.assertEqual({
            "Pytest": "Python",
            "JUnit": "Java",
            "K6": "JavaScript",
            "Postman": "JavaScript",
        }, normalized["testFrameworkLanguages"])

    def test_multilanguage_framework_requires_explicit_compatible_mapping(self) -> None:
        normalized = normalize_test_framework_settings({
            "testFrameworks": ["Playwright", "Cypress"],
            "testFrameworkLanguages": {"Playwright": "Python", "Cypress": "TypeScript"},
        })

        self.assertEqual({"Playwright": "Python", "Cypress": "TypeScript"}, normalized["testFrameworkLanguages"])
        incomplete = normalize_test_framework_settings({"testFrameworks": ["Playwright"]})
        self.assertEqual({}, incomplete["testFrameworkLanguages"])

    def test_invalid_framework_or_language_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            normalize_test_framework_settings({"testFrameworks": ["Unknown Framework"]})
        with self.assertRaises(ValueError):
            normalize_test_framework_settings({
                "testFrameworks": ["Pytest"],
                "testFrameworkLanguages": {"Pytest": "Java"},
            })

    def test_existing_framework_settings_are_preserved_when_omitted(self) -> None:
        normalized = normalize_test_framework_settings(
            {},
            existing={
                "testFrameworks": ["Playwright"],
                "testFrameworkLanguages": {"Playwright": "TypeScript"},
            },
        )

        self.assertEqual(["Playwright"], normalized["testFrameworks"])
        self.assertEqual({"Playwright": "TypeScript"}, normalized["testFrameworkLanguages"])

    def test_onboarding_persists_normalized_pairs_and_rejects_incompatible_languages(self) -> None:
        saved = _onboarding_configuration({
            "testFrameworks": ["playwright", "pytest"],
            "testFrameworkLanguages": {"PLAYWRIGHT": "typescript"},
        })
        self.assertEqual(["Playwright", "Pytest"], saved["testFrameworks"])
        self.assertEqual({"Playwright": "TypeScript", "Pytest": "Python"}, saved["testFrameworkLanguages"])

        with self.assertRaises(HTTPException) as error:
            _onboarding_configuration({
                "testFrameworks": ["Pytest"],
                "testFrameworkLanguages": {"Pytest": "Java"},
            })
        self.assertEqual(422, error.exception.status_code)

    def test_onboarding_keeps_existing_pairs_if_an_older_client_omits_them(self) -> None:
        existing = Project(configuration={
            "testFrameworks": ["Playwright"],
            "testFrameworkLanguages": {"Playwright": "Python"},
        })
        saved = _onboarding_configuration({}, existing_project=existing)
        self.assertEqual(["Playwright"], saved["testFrameworks"])
        self.assertEqual({"Playwright": "Python"}, saved["testFrameworkLanguages"])


if __name__ == "__main__":
    unittest.main()
