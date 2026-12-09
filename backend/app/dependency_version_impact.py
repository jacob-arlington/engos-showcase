"""Conservative ecosystem-specific comparison of advisory ranges to inventories."""

from collections.abc import Iterable, Mapping
import re

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version
from semantic_version import NpmSpec, Version as NpmVersion


_PYTHON_ECOSYSTEMS = frozenset({"pip", "pypi"})
_STABLE_SEMVER_ECOSYSTEMS = frozenset({"go", "rust"})
_ALLOWED_PEP440_OPERATORS = frozenset({"~=", "==", "!=", "<=", ">=", "<", ">"})
_MAX_PACKAGE_NAME_LENGTH = 200
_MAX_VERSION_LENGTH = 128
_MAX_RANGE_LENGTH = 512


def _ecosystem_key(value: object) -> str:
    ecosystem = value.strip().casefold() if isinstance(value, str) else ""
    return "python" if ecosystem in _PYTHON_ECOSYSTEMS else ecosystem


def _package_key(value: object, ecosystem: str) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > _MAX_PACKAGE_NAME_LENGTH:
        return None
    name = value.strip()
    if ecosystem == "python":
        normalized = str(canonicalize_name(name))
        return normalized or None
    if ecosystem == "go":
        # Go module import paths are case-sensitive identifiers.
        return name
    if ecosystem == "maven":
        # Maven coordinates are compared as the exact groupId:artifactId pair.
        return name
    return name.casefold()


def _maven_node_package_key(node: Mapping[str, object]) -> str | None:
    name = node.get("name")
    group = node.get("group")
    if not isinstance(name, str) or not name.strip():
        return None
    clean_name = name.strip()
    if ":" in clean_name or not isinstance(group, str) or not group.strip():
        return _package_key(clean_name, "maven")
    return _package_key(f"{group.strip()}:{clean_name}", "maven")


def _maven_numeric_version(value: object) -> tuple[int, ...] | None:
    if not isinstance(value, str) or not value or len(value) > _MAX_VERSION_LENGTH:
        return None
    if re.fullmatch(r"\d{1,32}(?:\.\d{1,32}){0,15}", value) is None:
        return None
    parts = [int(part) for part in value.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _maven_version_in_range(version: object, vulnerable_range: str) -> bool:
    """Match only numeric Maven versions in one bounded interval or a closed exact range."""
    parsed_version = _maven_numeric_version(version)
    if parsed_version is None:
        return False

    exact = re.fullmatch(r"\[\s*(\d{1,32}(?:\.\d{1,32}){0,15})\s*\]", vulnerable_range)
    if exact is not None:
        return parsed_version == _maven_numeric_version(exact.group(1))

    interval = re.fullmatch(
        r"(?P<left>\[|\()\s*(?P<lower>\d{1,32}(?:\.\d{1,32}){0,15})\s*,\s*"
        r"(?P<upper>\d{1,32}(?:\.\d{1,32}){0,15})\s*(?P<right>\]|\))",
        vulnerable_range,
    )
    if interval is None:
        # Open bounds, unions, recommended versions, and qualified versions
        # require Maven's complete version-range implementation.
        return False
    lower = _maven_numeric_version(interval.group("lower"))
    upper = _maven_numeric_version(interval.group("upper"))
    if lower is None or upper is None or lower > upper:
        return False
    if parsed_version < lower or (parsed_version == lower and interval.group("left") == "("):
        return False
    if parsed_version > upper or (parsed_version == upper and interval.group("right") == ")"):
        return False
    return True


def _stable_semver_comparator_range(value: str, ecosystem: str) -> str | None:
    """Normalize only comma-separated stable x.y.z comparator clauses.

    npm accepts a much broader range grammar than the Go vulnerability data and
    Cargo constraints this calculation promises to recognize. Keep those
    ecosystems to the shared comparator subset; everything else stays review-only.
    """
    clauses = value.split(",")
    if not clauses:
        return None
    normalized: list[str] = []
    for clause in clauses:
        match = re.fullmatch(r"\s*(<=|>=|==|!=|=|<|>)\s*(v?)(\d+\.\d+\.\d+)\s*", clause)
        if match is None:
            return None
        operator, version_prefix, version = match.groups()
        if version_prefix and ecosystem != "go":
            return None
        normalized.append(f"{'=' if operator == '==' else operator}{version}")
    return " ".join(normalized)


def matching_dependency_nodes(
    ecosystem: object,
    package_name: object,
    nodes: Iterable[Mapping[str, object]],
) -> list[Mapping[str, object]]:
    """Return same-ecosystem package nodes, normalizing Python package aliases."""
    ecosystem_key = _ecosystem_key(ecosystem)
    package_key = _package_key(package_name, ecosystem_key)
    if not ecosystem_key or package_key is None:
        return []

    matches: list[Mapping[str, object]] = []
    for node in nodes:
        node_ecosystem = _ecosystem_key(node.get("ecosystem"))
        if node_ecosystem != ecosystem_key:
            continue
        node_package_key = (
            _maven_node_package_key(node)
            if ecosystem_key == "maven"
            else _package_key(node.get("name"), ecosystem_key)
        )
        if node_package_key == package_key:
            matches.append(node)
    return matches


def has_confirmed_vulnerable_version(
    *,
    ecosystem: object,
    vulnerable_range: object,
    matching_nodes: Iterable[Mapping[str, object]],
) -> bool:
    """Confirm matches only for package ecosystems with explicitly supported range grammars.

    False means "not confirmed; keep for review", never "unaffected" or "safe".
    """
    if not isinstance(vulnerable_range, str) or not vulnerable_range.strip():
        return False
    if len(vulnerable_range) > _MAX_RANGE_LENGTH:
        return False

    ecosystem_key = _ecosystem_key(ecosystem)
    if ecosystem_key == "maven":
        normalized_range = vulnerable_range.strip()
        if len(normalized_range) > _MAX_RANGE_LENGTH:
            return False
        return any(
            _maven_version_in_range(node.get("version"), normalized_range)
            for node in matching_nodes
        )

    if ecosystem_key in {"npm", *_STABLE_SEMVER_ECOSYSTEMS}:
        # GitHub's Dependabot range uses commas between comparator clauses,
        # while npm's semver parser expresses the same AND clauses with spaces.
        if ecosystem_key == "npm":
            normalized_range = re.sub(
                r"\s+",
                " ",
                re.sub(
                    r"(<=|>=|==|!=|=|<|>)\s+",
                    r"\1",
                    vulnerable_range.strip().replace(",", " "),
                ),
            ).strip()
        else:
            normalized_range = _stable_semver_comparator_range(vulnerable_range.strip(), ecosystem_key)
            if normalized_range is None:
                return False
        try:
            npm_spec = NpmSpec(normalized_range)
        except (TypeError, ValueError):
            return False
        for node in matching_nodes:
            raw_version = node.get("version")
            if not isinstance(raw_version, str) or not raw_version.strip() or len(raw_version) > _MAX_VERSION_LENGTH:
                continue
            normalized_version = raw_version.strip()
            if ecosystem_key == "go":
                if normalized_version.startswith("v"):
                    normalized_version = normalized_version[1:]
                elif normalized_version.startswith("V"):
                    continue
            try:
                version = NpmVersion(normalized_version)
            except ValueError:
                continue
            if ecosystem_key in _STABLE_SEMVER_ECOSYSTEMS and version.prerelease:
                continue
            if npm_spec.match(version):
                return True
        return False

    if ecosystem_key != "python":
        return False

    try:
        specifiers = SpecifierSet(vulnerable_range.strip())
    except InvalidSpecifier:
        return False
    if not specifiers or any(item.operator not in _ALLOWED_PEP440_OPERATORS for item in specifiers):
        return False

    for node in matching_nodes:
        raw_version = node.get("version")
        if not isinstance(raw_version, str) or not raw_version.strip() or len(raw_version) > _MAX_VERSION_LENGTH:
            continue
        try:
            version = Version(raw_version.strip())
        except InvalidVersion:
            continue
        if specifiers.contains(version, prereleases=True):
            return True
    return False
