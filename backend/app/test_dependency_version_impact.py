import unittest

from app.dependency_version_impact import has_confirmed_vulnerable_version, matching_dependency_nodes


class DependencyVersionImpactTests(unittest.TestCase):
    def test_pip_alert_matches_pypi_inventory_version_inside_pep440_range(self) -> None:
        nodes = [{"ecosystem": "PyPI", "name": "Django", "version": "2.0.1"}]
        matching = matching_dependency_nodes("pip", "django", nodes)

        self.assertEqual(1, len(matching))
        self.assertTrue(has_confirmed_vulnerable_version(
            ecosystem="pip",
            vulnerable_range=">=2.0.0, <2.0.2",
            matching_nodes=matching,
        ))

    def test_version_outside_range_remains_review_not_safe(self) -> None:
        nodes = [{"ecosystem": "pypi", "name": "django", "version": "2.0.2"}]
        matching = matching_dependency_nodes("pip", "django", nodes)

        self.assertFalse(has_confirmed_vulnerable_version(
            ecosystem="pip",
            vulnerable_range=">=2.0.0, <2.0.2",
            matching_nodes=matching,
        ))

    def test_python_name_aliases_match_without_crossing_into_npm(self) -> None:
        nodes = [
            {"ecosystem": "PyPI", "name": "my_package", "version": "1.2.3"},
            {"ecosystem": "npm", "name": "my-package", "version": "1.2.3"},
        ]

        self.assertEqual(1, len(matching_dependency_nodes("pip", "my-package", nodes)))
        self.assertEqual([], matching_dependency_nodes("npm", "my_package", nodes))
        npm_matching = matching_dependency_nodes("npm", "my-package", nodes)
        self.assertTrue(has_confirmed_vulnerable_version(
            ecosystem="npm",
            vulnerable_range="<2.0.0",
            matching_nodes=npm_matching,
        ))

    def test_npm_uses_semver_ranges_with_comparators_caret_tilde_and_unions(self) -> None:
        cases = (
            ("2.0.5", ">= 1.0.0, < 2.0.0 || >= 2.0.1, < 2.1.0", True),
            ("1.9.9", "^1.2.0", True),
            ("1.2.99", "~1.2.0", True),
            ("1.3.0", "~1.2.0", False),
            ("2.0.0", ">= 1.0.0, < 2.0.0", False),
        )
        for version, vulnerable_range, expected in cases:
            with self.subTest(version=version, vulnerable_range=vulnerable_range):
                matching = matching_dependency_nodes(
                    "npm", "@EngOS/runtime", [{"ecosystem": "npm", "name": "@engos/runtime", "version": version}],
                )
                self.assertEqual(1, len(matching))
                self.assertEqual(expected, has_confirmed_vulnerable_version(
                    ecosystem="npm",
                    vulnerable_range=vulnerable_range,
                    matching_nodes=matching,
                ))

    def test_npm_prereleases_invalid_ranges_and_missing_versions_remain_unconfirmed(self) -> None:
        cases = (
            ("1.2.3-beta.1", ">= 1.0.0, < 2.0.0"),
            ("1.2.3", ">= 1.0.0, <"),
            ("v1.2.3", "< 2.0.0"),
            (None, "< 2.0.0"),
        )
        for version, vulnerable_range in cases:
            with self.subTest(version=version, vulnerable_range=vulnerable_range):
                matching = matching_dependency_nodes(
                    "npm", "runtime", [{"ecosystem": "npm", "name": "runtime", "version": version}],
                )
                self.assertFalse(has_confirmed_vulnerable_version(
                    ecosystem="npm",
                    vulnerable_range=vulnerable_range,
                    matching_nodes=matching,
                ))

    def test_supported_comparators_do_not_treat_other_ecosystems_as_npm(self) -> None:
        nodes = [{"ecosystem": "npm", "name": "runtime", "version": "1.2.3"}]
        self.assertFalse(has_confirmed_vulnerable_version(
            ecosystem="maven",
            vulnerable_range="< 2.0.0",
            matching_nodes=nodes,
        ))

    def test_go_comparator_ranges_normalize_v_prefixes_and_match_case_sensitive_modules(self) -> None:
        nodes = [{"ecosystem": "go", "name": "github.com/Example/Module", "version": "v0.51.0"}]
        matching = matching_dependency_nodes("go", "github.com/Example/Module", nodes)

        self.assertEqual(1, len(matching))
        self.assertTrue(has_confirmed_vulnerable_version(
            ecosystem="go",
            vulnerable_range="< v0.52.0",
            matching_nodes=matching,
        ))
        self.assertEqual([], matching_dependency_nodes("go", "github.com/example/module", nodes))

    def test_rust_comparator_ranges_cover_stable_crate_versions_only(self) -> None:
        stable = matching_dependency_nodes(
            "rust", "serde", [{"ecosystem": "rust", "name": "serde", "version": "1.0.219"}],
        )
        self.assertTrue(has_confirmed_vulnerable_version(
            ecosystem="rust",
            vulnerable_range=">= 1.0.0, < 1.1.0",
            matching_nodes=stable,
        ))

        prerelease = matching_dependency_nodes(
            "rust", "serde", [{"ecosystem": "rust", "name": "serde", "version": "1.0.219-alpha.1"}],
        )
        self.assertFalse(has_confirmed_vulnerable_version(
            ecosystem="rust",
            vulnerable_range=">= 1.0.0, < 1.1.0",
            matching_nodes=prerelease,
        ))

    def test_maven_bounded_numeric_ranges_match_exact_group_artifact_and_numeric_version(self) -> None:
        nodes = [{
            "ecosystem": "maven",
            "group": "org.example",
            "name": "runtime",
            "version": "1.2.0",
        }]
        matching = matching_dependency_nodes("Maven", "org.example:runtime", nodes)

        self.assertEqual(1, len(matching))
        self.assertTrue(has_confirmed_vulnerable_version(
            ecosystem="maven",
            vulnerable_range="[1.2,1.3.0)",
            matching_nodes=matching,
        ))
        self.assertTrue(has_confirmed_vulnerable_version(
            ecosystem="maven",
            vulnerable_range="[1.2.0]",
            matching_nodes=matching,
        ))
        self.assertFalse(has_confirmed_vulnerable_version(
            ecosystem="maven",
            vulnerable_range="(1.2.0,1.3.0]",
            matching_nodes=matching,
        ))

    def test_maven_qualifiers_unbounded_or_union_ranges_and_other_groups_stay_review_only(self) -> None:
        nodes = [{
            "ecosystem": "maven", "group": "org.example", "name": "runtime", "version": "1.2.0-RC1",
        }]
        matching = matching_dependency_nodes("maven", "org.example:runtime", nodes)
        for vulnerable_range in (
            "[1.0,2.0)",
            "(,2.0]",
            "[1.0,1.1],[1.2,1.3)",
            "[1.0-RC1,2.0)",
        ):
            with self.subTest(vulnerable_range=vulnerable_range):
                self.assertFalse(has_confirmed_vulnerable_version(
                    ecosystem="maven",
                    vulnerable_range=vulnerable_range,
                    matching_nodes=matching,
                ))

        self.assertEqual([], matching_dependency_nodes(
            "maven",
            "org.other:runtime",
            [{"ecosystem": "maven", "group": "org.example", "name": "runtime", "version": "1.2.0"}],
        ))
        self.assertEqual([], matching_dependency_nodes(
            "maven",
            "org.example:Runtime",
            [{"ecosystem": "maven", "group": "org.example", "name": "runtime", "version": "1.2.0"}],
        ))

    def test_go_and_rust_reject_non_comparator_ranges_and_other_ecosystems_stay_review_only(self) -> None:
        for ecosystem in ("go", "rust"):
            matching = matching_dependency_nodes(
                ecosystem, "package", [{"ecosystem": ecosystem, "name": "package", "version": "1.2.3"}],
            )
            for vulnerable_range in ("^1.0.0", ">=1.0.0 || <0.5.0", "[1.0.0,2.0.0)"):
                with self.subTest(ecosystem=ecosystem, vulnerable_range=vulnerable_range):
                    self.assertFalse(has_confirmed_vulnerable_version(
                        ecosystem=ecosystem,
                        vulnerable_range=vulnerable_range,
                        matching_nodes=matching,
                    ))

        nuget = matching_dependency_nodes(
            "nuget", "Example.Package", [{"ecosystem": "nuget", "name": "Example.Package", "version": "1.2.3"}],
        )
        self.assertFalse(has_confirmed_vulnerable_version(
            ecosystem="nuget",
            vulnerable_range="[1.0.0,2.0.0)",
            matching_nodes=nuget,
        ))

    def test_missing_versions_and_unsupported_or_invalid_ranges_require_review(self) -> None:
        nodes = [
            {"ecosystem": "pypi", "name": "django"},
            {"ecosystem": "pypi", "name": "django", "version": "not-a-version"},
        ]
        matching = matching_dependency_nodes("pip", "django", nodes)
        for vulnerable_range in (None, "", "=== arbitrary", "< 1.0 || >= 2.0"):
            with self.subTest(vulnerable_range=vulnerable_range):
                self.assertFalse(has_confirmed_vulnerable_version(
                    ecosystem="pip",
                    vulnerable_range=vulnerable_range,
                    matching_nodes=matching,
                ))


if __name__ == "__main__":
    unittest.main()
