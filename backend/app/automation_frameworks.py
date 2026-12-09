"""Canonical framework/language choices used by onboarding and Test Forge."""

from __future__ import annotations

from typing import Any


TEST_FRAMEWORK_LANGUAGE_OPTIONS: dict[str, tuple[str, ...]] = {
    "Jest": ("JavaScript", "TypeScript"),
    "Pytest": ("Python",),
    "Playwright": ("JavaScript", "TypeScript", "Python", "Java", "C#"),
    "Cypress": ("JavaScript", "TypeScript"),
    "Mocha": ("JavaScript", "TypeScript"),
    "JUnit": ("Java",),
    "Selenium": ("JavaScript", "TypeScript", "Python", "Java", "C#"),
    "Vitest": ("JavaScript", "TypeScript"),
    "K6": ("JavaScript",),
    "Postman": ("JavaScript",),
    "None": (),
}

_FRAMEWORKS_BY_KEY = {framework.casefold(): framework for framework in TEST_FRAMEWORK_LANGUAGE_OPTIONS}
_LANGUAGES_BY_FRAMEWORK = {
    framework: {language.casefold(): language for language in languages}
    for framework, languages in TEST_FRAMEWORK_LANGUAGE_OPTIONS.items()
}


def normalize_test_framework_settings(
    configuration: dict[str, Any],
    *,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize the project framework/language selection without guessing ambiguous pairs."""
    existing_configuration = existing if isinstance(existing, dict) else {}
    raw_frameworks = configuration.get("testFrameworks", existing_configuration.get("testFrameworks", []))
    if not isinstance(raw_frameworks, list) or len(raw_frameworks) > len(TEST_FRAMEWORK_LANGUAGE_OPTIONS):
        raise ValueError("Select test frameworks from the supported list.")

    frameworks: list[str] = []
    for raw_framework in raw_frameworks:
        if not isinstance(raw_framework, str):
            raise ValueError("Test framework names must be text.")
        framework = _FRAMEWORKS_BY_KEY.get(raw_framework.strip().casefold())
        if framework is None:
            raise ValueError("A selected test framework is not supported.")
        if framework not in frameworks:
            frameworks.append(framework)
    if "None" in frameworks and len(frameworks) > 1:
        frameworks.remove("None")

    raw_languages = configuration.get(
        "testFrameworkLanguages",
        existing_configuration.get("testFrameworkLanguages", {}),
    )
    if not isinstance(raw_languages, dict) or len(raw_languages) > len(TEST_FRAMEWORK_LANGUAGE_OPTIONS):
        raise ValueError("Test framework languages must be a framework-to-language map.")

    provided_languages: dict[str, str] = {}
    for raw_framework, raw_language in raw_languages.items():
        if not isinstance(raw_framework, str):
            raise ValueError("Test framework language keys must be text.")
        framework = _FRAMEWORKS_BY_KEY.get(raw_framework.strip().casefold())
        if framework is None:
            raise ValueError("A test framework language mapping uses an unsupported framework.")
        if framework not in frameworks:
            continue
        if not isinstance(raw_language, str):
            raise ValueError("Test language names must be text.")
        language = _LANGUAGES_BY_FRAMEWORK[framework].get(raw_language.strip().casefold())
        if language is None:
            raise ValueError(f"{raw_language} is not supported by {framework}.")
        provided_languages[framework] = language

    for framework in frameworks:
        choices = TEST_FRAMEWORK_LANGUAGE_OPTIONS[framework]
        if len(choices) == 1:
            selected = provided_languages.get(framework)
            if selected is not None and selected != choices[0]:
                raise ValueError(f"{selected} is not supported by {framework}.")
            provided_languages[framework] = choices[0]

    return {
        "testFrameworks": frameworks,
        "testFrameworkLanguages": provided_languages,
    }
