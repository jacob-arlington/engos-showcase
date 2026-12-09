"""Bounded change history for selected GitHub repository dependency graphs.

GitHub's SBOM export only returns the current graph, and each selected
repository keeps one ``github_dependency_graph`` source record that every sync
overwrites. This module compares the previous completed graph with the new one
at write time and carries a small, validated history in the record payload.

History is EngOS-observed evidence: it records what changed between two
completed syncs, not when the repository changed or why. A comparison is only
made when both graphs are complete (not truncated); otherwise the entry says
the comparison was withheld instead of reporting partial differences.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

HISTORY_SCHEMA_VERSION = 1
MAX_HISTORY_ENTRIES = 10
MAX_ITEMS_PER_ENTRY = 5
MAX_BASELINE_COMPONENTS = 2500

ComponentKey = tuple[str, str, str]


def _iso(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value).split())[:limit] if isinstance(value, str) else ""


def _component_label(ecosystem: str, group: str, name: str) -> str:
    if group and not name.casefold().startswith(f"{group.casefold()}/"):
        name = f"{group}/{name}"
    return f"{name} ({ecosystem})" if ecosystem else name


def components_from_graph(graph: dict[str, Any]) -> dict[ComponentKey, dict[str, Any]]:
    """Map version-independent package identity to its label and versions."""
    components: dict[ComponentKey, dict[str, Any]] = {}
    for node in graph.get("nodes", [])[:MAX_BASELINE_COMPONENTS]:
        name = _clean(node.get("name"), 180)
        if not name:
            continue
        ecosystem = _clean(node.get("ecosystem"), 48).casefold()
        group = _clean(node.get("group"), 120)
        key = (ecosystem, group.casefold(), name.casefold())
        entry = components.setdefault(key, {"label": _component_label(ecosystem, group, name), "versions": set()})
        entry["versions"].add(_clean(node.get("version"), 100))
    return components


def _baseline_from_components(components: dict[ComponentKey, dict[str, Any]]) -> list[list[str]]:
    return [
        [key[0], key[1], key[2], entry["label"], *sorted(entry["versions"])[:20]]
        for key, entry in sorted(components.items())
    ][:MAX_BASELINE_COMPONENTS]


def _components_from_baseline(rows: Any) -> dict[ComponentKey, dict[str, Any]] | None:
    if not isinstance(rows, list) or len(rows) > MAX_BASELINE_COMPONENTS:
        return None
    components: dict[ComponentKey, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 4 or not all(isinstance(item, str) for item in row):
            return None
        components[(row[0], row[1], row[2])] = {"label": row[3][:400], "versions": set(row[4:])}
    return components


def _version_text(versions: set[str]) -> str:
    shown = sorted(version for version in versions if version)
    return ", ".join(shown[:3]) + (f" (+{len(shown) - 3})" if len(shown) > 3 else "") if shown else "unversioned"


def diff_components(
    before: dict[ComponentKey, dict[str, Any]],
    after: dict[ComponentKey, dict[str, Any]],
) -> dict[str, Any]:
    added = sorted(after.keys() - before.keys())
    removed = sorted(before.keys() - after.keys())
    changed = sorted(key for key in before.keys() & after.keys() if before[key]["versions"] != after[key]["versions"])
    return {
        "added_count": len(added),
        "removed_count": len(removed),
        "version_changed_count": len(changed),
        "added": [after[key]["label"] for key in added[:MAX_ITEMS_PER_ENTRY]],
        "removed": [before[key]["label"] for key in removed[:MAX_ITEMS_PER_ENTRY]],
        "version_changed": [
            {
                "package": after[key]["label"],
                "from": _version_text(before[key]["versions"]),
                "to": _version_text(after[key]["versions"]),
            }
            for key in changed[:MAX_ITEMS_PER_ENTRY]
        ],
    }


def _valid_entry(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    if _parse_iso(entry.get("observed_at")) is None or _parse_iso(entry.get("previous_observed_at")) is None:
        return False
    if entry.get("comparable") is False:
        return isinstance(entry.get("reason"), str)
    counts = ("added_count", "removed_count", "version_changed_count")
    if any(type(entry.get(name)) is not int or entry[name] < 0 for name in counts):
        return False
    lists = (entry.get("added"), entry.get("removed"), entry.get("version_changed"))
    if any(not isinstance(items, list) or len(items) > MAX_ITEMS_PER_ENTRY for items in lists):
        return False
    if any(not isinstance(item, str) for item in entry["added"] + entry["removed"]):
        return False
    return all(
        isinstance(item, dict) and all(isinstance(item.get(field), str) for field in ("package", "from", "to"))
        for item in entry["version_changed"]
    )


def read_graph_history(payload: Any) -> dict[str, Any] | None:
    """Return validated history from a dependency graph payload, or None."""
    history = payload.get("graph_history") if isinstance(payload, dict) else None
    if not isinstance(history, dict) or history.get("schema_version") != HISTORY_SCHEMA_VERSION:
        return None
    tracked_since = _parse_iso(history.get("tracked_since"))
    entries = history.get("entries")
    if tracked_since is None or not isinstance(entries, list) or len(entries) > MAX_HISTORY_ENTRIES:
        return None
    if not all(_valid_entry(entry) for entry in entries):
        return None
    observed_at = _parse_iso(history.get("observed_at"))
    comparisons = history.get("comparisons")
    return {
        "tracked_since": tracked_since.isoformat(),
        "observed_at": observed_at.isoformat() if observed_at else None,
        "comparisons": comparisons if type(comparisons) is int and comparisons >= 0 else 0,
        "entries": entries,
    }


def carry_dependency_graph_history(
    previous_payload: Any,
    previous_graph: dict[str, Any] | None,
    previous_observed_at: datetime | None,
    new_payload: dict[str, Any],
    new_graph: dict[str, Any] | None,
    observed_at: datetime,
) -> dict[str, Any]:
    """Return ``new_payload`` with history carried from the previous payload.

    ``previous_graph`` and ``new_graph`` are normalized graphs (see
    ``project_card_metrics._dependency_graph_snapshot``) or None when the
    payload is not a completed, validated graph.
    """
    previous = previous_payload.get("graph_history") if isinstance(previous_payload, dict) else None
    previous = previous if isinstance(previous, dict) and previous.get("schema_version") == HISTORY_SCHEMA_VERSION else {}
    entries = [entry for entry in previous.get("entries", []) if _valid_entry(entry)][-MAX_HISTORY_ENTRIES:] if isinstance(previous.get("entries"), list) else []
    comparisons = previous.get("comparisons") if type(previous.get("comparisons")) is int else 0

    # The last completed graph is either the previous payload's own graph, or
    # a baseline carried through an intervening pending/unavailable report.
    baseline: dict[ComponentKey, dict[str, Any]] | None = None
    baseline_at: datetime | None = None
    baseline_truncated = False
    if previous_graph is not None:
        baseline = components_from_graph(previous_graph)
        baseline_at = _parse_iso(previous.get("observed_at")) or previous_observed_at
        baseline_truncated = bool(previous_graph.get("nodes_truncated"))
    elif isinstance(previous.get("baseline"), dict):
        baseline = _components_from_baseline(previous["baseline"].get("components"))
        baseline_at = _parse_iso(previous["baseline"].get("observed_at"))
        baseline_truncated = previous["baseline"].get("truncated") is True
    if baseline_at is not None and (baseline_at.tzinfo is None or baseline_at.utcoffset() is None):
        baseline_at = baseline_at.replace(tzinfo=timezone.utc)
    tracked_since = _parse_iso(previous.get("tracked_since"))

    history: dict[str, Any] = {"schema_version": HISTORY_SCHEMA_VERSION}
    if new_graph is None:
        # Keep the last completed graph so the next completed sync can still be compared.
        if baseline is not None and baseline_at is not None:
            history["baseline"] = {
                "observed_at": _iso(baseline_at),
                "truncated": baseline_truncated,
                "components": _baseline_from_components(baseline),
            }
        if tracked_since is None and baseline_at is None:
            return dict(new_payload)
        history.update({
            "tracked_since": _iso(tracked_since or baseline_at),
            "observed_at": _iso(baseline_at) if baseline_at else None,
            "comparisons": comparisons,
            "entries": entries,
        })
        return {**new_payload, "graph_history": history}

    if baseline is not None and baseline_at is not None:
        comparisons += 1
        if baseline_truncated or new_graph.get("nodes_truncated"):
            entries.append({
                "observed_at": _iso(observed_at),
                "previous_observed_at": _iso(baseline_at),
                "comparable": False,
                "reason": "A dependency graph was truncated to API limits, so differences were not calculated.",
            })
        else:
            change = diff_components(baseline, components_from_graph(new_graph))
            if change["added_count"] or change["removed_count"] or change["version_changed_count"]:
                entries.append({"observed_at": _iso(observed_at), "previous_observed_at": _iso(baseline_at), **change})
    history.update({
        "tracked_since": _iso(tracked_since or baseline_at or observed_at),
        "observed_at": _iso(observed_at),
        "comparisons": comparisons,
        "entries": entries[-MAX_HISTORY_ENTRIES:],
    })
    return {**new_payload, "graph_history": history}
