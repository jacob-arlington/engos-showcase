"""Small, explicit license-policy rules for dependency inventory cards."""

from __future__ import annotations

import re
from typing import Any


_POLICY_MODES = {"allowlist", "denylist"}
_LICENSE_TEXT = re.compile(r"[A-Za-z0-9.+():_ /-]{1,160}\Z")
_COMPOUND_EXPRESSION = re.compile(r"\b(?:AND|OR|WITH)\b", re.IGNORECASE)
MAX_LICENSE_RULES = 100


def normalize_license_policy(value: Any) -> dict[str, Any] | None:
    """Validate and normalize a saved project license policy; empty means unset."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("License policy must be an object or null.")
    mode = value.get("mode")
    if mode in (None, "") and not value.get("allow") and not value.get("deny"):
        return None
    if not isinstance(mode, str) or mode.strip().casefold() not in _POLICY_MODES:
        raise ValueError("Choose an allowlist or denylist license policy.")
    mode = mode.strip().casefold()

    cleaned_lists: dict[str, list[str]] = {}
    for field in ("allow", "deny"):
        raw_values = value.get(field, [])
        if not isinstance(raw_values, list) or len(raw_values) > MAX_LICENSE_RULES:
            raise ValueError("Each license policy list can contain at most 100 entries.")
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in raw_values:
            if not isinstance(raw, str) or any(ord(character) < 32 or ord(character) == 127 for character in raw):
                raise ValueError("License policy entries must be plain-text identifiers or expressions.")
            entry = " ".join(raw.split())
            if not _LICENSE_TEXT.fullmatch(entry):
                raise ValueError("Each license policy entry must contain 1 to 160 supported characters.")
            key = entry.casefold()
            if key in seen:
                raise ValueError("License policy entries must be unique.")
            seen.add(key)
            cleaned.append(entry)
        cleaned_lists[field] = cleaned

    if mode == "allowlist":
        if not cleaned_lists["allow"]:
            raise ValueError("Add at least one allowed license before saving an allowlist.")
        if cleaned_lists["deny"]:
            raise ValueError("A project policy must use either an allowlist or a denylist, not both.")
    else:
        if not cleaned_lists["deny"]:
            raise ValueError("Add at least one restricted license before saving a denylist.")
        if cleaned_lists["allow"]:
            raise ValueError("A project policy must use either an allowlist or a denylist, not both.")

    return {"version": 1, "mode": mode, **cleaned_lists}


def classify_package_license(
    licenses: Any,
    *,
    licenses_truncated: bool,
    license_evidence_missing: bool,
    policy: dict[str, Any],
) -> str:
    """Return aligned, restricted, or review without parsing SPDX expressions heuristically."""
    if licenses_truncated or license_evidence_missing or not isinstance(licenses, list) or not licenses:
        return "review"
    values = [" ".join(value.split()) for value in licenses if isinstance(value, str) and value.strip()]
    if len(values) != len(licenses) or not values:
        return "review"
    normalized = [value.casefold() for value in values]
    denied = {value.casefold() for value in policy.get("deny", [])}
    allowed = {value.casefold() for value in policy.get("allow", [])}
    denied_matches = [value for value in normalized if value in denied]
    if denied_matches:
        # Multiple SPDX declarations can express alternatives or contradictory
        # evidence. Do not label a package restricted without resolving that
        # structure; surface it for human review instead.
        return "restricted" if len(normalized) == 1 else "review"

    if policy["mode"] == "allowlist":
        if all(value in allowed for value in normalized):
            return "aligned"
        return "review"

    # A denylist only establishes absence for simple expressions. Compound SPDX
    # expressions require legal/policy-aware parsing and therefore stay in review.
    if any(_COMPOUND_EXPRESSION.search(value) for value in values):
        return "review"
    return "aligned"
