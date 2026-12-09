"""Validate and reduce supported build evidence into safe, bounded summaries."""

from __future__ import annotations

import json
import hashlib
import math
import re
# Audited XML import: node type and exception only; parsing below uses defusedxml with DTD forbidden.
from xml.etree.ElementTree import Element, ParseError
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any


MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
MAX_COMPONENT_DEPTH = 64
MAX_JUNIT_CASES = 1000
MAX_JUNIT_TIMING_CASES = 10000
MAX_CUCUMBER_MESSAGES = 50000
MAX_CUCUMBER_SCENARIOS = 10000
MAX_BOM_GRAPH_NODES = 2500
MAX_BOM_GRAPH_EDGES = 10000
MAX_PACKAGE_LICENSES = 10
FORMAT_EXTENSIONS = {
    "junit": {".xml"},
    "cucumber_messages": {".ndjson", ".jsonl"},
    "cobertura": {".xml"},
    "lcov": {".info", ".lcov", ".txt"},
    "sarif": {".sarif", ".json"},
    "cyclonedx": {".json"},
    "spdx": {".json"},
}


class EvidenceParseError(ValueError):
    """A supported file was invalid, unsafe, or missing required measurements."""


def _integer(value: Any, field: str) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise EvidenceParseError(f"The report is missing a valid {field} value.") from None
    if result < 0:
        raise EvidenceParseError(f"The report contains an invalid {field} value.")
    return result


def _xml_root(content: bytes, expected: set[str]) -> Element:
    upper = content.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise EvidenceParseError("XML document types and entities are not accepted.")
    try:
        root = fromstring(content, forbid_dtd=True)
    except (ParseError, DefusedXmlException):
        raise EvidenceParseError("The XML report is malformed.") from None
    if root.tag.rsplit("}", 1)[-1].casefold() not in expected:
        raise EvidenceParseError("The XML document does not match the selected report format.")
    return root


def _xml_name(node: Element) -> str:
    return node.tag.rsplit("}", 1)[-1].casefold()


def _safe_test_text(value: Any, limit: int = 255) -> str:
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _suite_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _case_duration(value: str | None) -> float | None:
    try:
        duration = float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    if duration is None or not math.isfinite(duration) or duration < 0:
        return None
    return round(duration, 6)


def _junit(content: bytes, *, include_flaky_keys: bool = False, include_timing_samples: bool = False) -> dict[str, Any]:
    root = _xml_root(content, {"testsuite", "testsuites"})
    if not any(_xml_name(node) == "testcase" for node in root.iter()):
        raise EvidenceParseError("The JUnit report contains no test cases.")

    failures = errors = skipped = total = timestamped_cases = 0
    suite_timestamps: list[datetime] = []
    flaky_case_keys: set[str] = set()
    unidentified_flaky_cases = 0
    normalized_cases: list[dict[str, Any]] = []
    timing_samples: list[float] = []
    timings_complete = True
    flaky_tags = {"flakyfailure", "flakyerror", "rerunfailure", "rerunerror"}

    pending_nodes: list[tuple[Element, str, datetime | None]] = [(root, "", None)]
    while pending_nodes:
        node, suite_name, inherited_timestamp = pending_nodes.pop()
        tag = _xml_name(node)
        if tag == "testsuite":
            suite_name = _safe_test_text(node.attrib.get("name")) or suite_name
            inherited_timestamp = _suite_timestamp(node.attrib.get("timestamp")) or inherited_timestamp

        if tag == "testcase":
            total += 1
            duration = _case_duration(node.attrib.get("time"))
            if include_timing_samples:
                if duration is None or total > MAX_JUNIT_TIMING_CASES:
                    timings_complete = False
                    timing_samples.clear()
                elif timings_complete:
                    timing_samples.append(duration)
            child_tags = {_xml_name(child) for child in node}
            is_failure = "failure" in child_tags
            is_error = "error" in child_tags
            is_skipped = bool(child_tags & {"skipped", "disabled"})
            explicit_flaky = bool(child_tags & flaky_tags)
            failures += is_failure
            errors += is_error
            skipped += is_skipped

            classname = _safe_test_text(node.attrib.get("classname"))
            name = _safe_test_text(node.attrib.get("name"))
            case_key = None
            if classname or name:
                case_key = hashlib.sha256(f"{classname}\0{name}".encode("utf-8")).hexdigest()
            if inherited_timestamp is not None:
                timestamped_cases += 1
                suite_timestamps.append(inherited_timestamp)
            if explicit_flaky:
                if case_key:
                    flaky_case_keys.add(case_key)
                else:
                    unidentified_flaky_cases += 1

            if len(normalized_cases) < MAX_JUNIT_CASES:
                outcome = "error" if is_error else "failed" if is_failure else "skipped" if is_skipped else "passed"
                record: dict[str, Any] = {
                    "case_key": case_key,
                    "suite": suite_name or None,
                    "classname": classname or None,
                    "name": name or None,
                    "outcome": outcome,
                    "duration_seconds": duration,
                    "explicit_flaky": explicit_flaky,
                }
                if inherited_timestamp is not None:
                    record["execution_timestamp"] = inherited_timestamp.isoformat()
                normalized_cases.append(record)
            continue

        pending_nodes.extend((child, suite_name, inherited_timestamp) for child in reversed(list(node)))
    execution_started_at = None
    if total and timestamped_cases == total and suite_timestamps:
        execution_started_at = min(suite_timestamps).isoformat()
    result = {
        "kind": "test_result",
        "summary": {
            "tests": total,
            "passed": max(0, total - failures - errors - skipped),
            "failures": failures,
            "errors": errors,
            "skipped": skipped,
            "suite_count": sum(_xml_name(node) == "testsuite" for node in root.iter()),
            "execution_started_at": execution_started_at,
            "timestamped_cases": timestamped_cases,
            "test_cases_recorded": len(normalized_cases),
            "test_cases_truncated": total - len(normalized_cases),
            "explicit_flaky_count": len(flaky_case_keys) + unidentified_flaky_cases,
            "test_cases": normalized_cases,
        },
    }
    if include_flaky_keys:
        # These hashes are used only in memory to deduplicate shards of one run.
        # Do not persist test identifiers or count unidentified/truncated evidence.
        result["summary"]["_flaky_case_keys"] = (
            sorted(flaky_case_keys) if not unidentified_flaky_cases and len(flaky_case_keys) <= MAX_JUNIT_CASES else None
        )
    if include_timing_samples:
        # Used in memory to combine shards; never persisted as individual case data.
        result["summary"]["_duration_samples"] = timing_samples if timings_complete else None
    return result


def _cucumber_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, dict):
        raise EvidenceParseError(f"The Cucumber report is missing a valid {field} timestamp.")
    seconds = value.get("seconds")
    nanos = value.get("nanos")
    if type(seconds) is not int or type(nanos) is not int or not 0 <= nanos <= 999_999_999:
        raise EvidenceParseError(f"The Cucumber report contains an invalid {field} timestamp.")
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc).replace(microsecond=nanos // 1000)
    except (OverflowError, OSError, ValueError):
        raise EvidenceParseError(f"The Cucumber report contains an out-of-range {field} timestamp.") from None


def _cucumber_messages(content: bytes) -> dict[str, Any]:
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise EvidenceParseError("The Cucumber Messages report must be UTF-8 NDJSON.") from None

    lines = text.splitlines()
    if not lines or len(lines) > MAX_CUCUMBER_MESSAGES:
        raise EvidenceParseError("The Cucumber Messages report is empty or exceeds the message limit.")

    pickles: set[str] = set()
    test_cases: dict[str, dict[str, Any]] = {}
    started: dict[str, dict[str, Any]] = {}
    step_results: dict[str, dict[str, str]] = {}
    case_finished: dict[str, bool] = {}
    run_finished: tuple[bool, datetime] | None = None
    total_step_count = 0

    def required_id(payload: dict[str, Any], field: str) -> str:
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > 512:
            raise EvidenceParseError(f"The Cucumber report contains an invalid {field} identifier.")
        return value

    for line in lines:
        if not line.strip():
            continue
        try:
            envelope = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise EvidenceParseError("The Cucumber Messages report contains malformed NDJSON.") from None
        if not isinstance(envelope, dict) or len(envelope) != 1:
            raise EvidenceParseError("Each Cucumber Messages line must contain exactly one envelope payload.")
        event_name, payload = next(iter(envelope.items()))
        if not isinstance(payload, dict):
            raise EvidenceParseError("Each Cucumber Messages envelope payload must be a JSON object.")

        if event_name == "pickle":
            pickle_id = required_id(payload, "id")
            if pickle_id in pickles:
                raise EvidenceParseError("The Cucumber report contains a duplicate scenario identifier.")
            pickles.add(pickle_id)
        elif event_name == "testCase":
            case_id = required_id(payload, "id")
            pickle_id = required_id(payload, "pickleId")
            raw_steps = payload.get("testSteps")
            if not isinstance(raw_steps, list) or not raw_steps:
                raise EvidenceParseError("The Cucumber report contains a test case without executable steps.")
            step_ids = [required_id(step, "id") for step in raw_steps if isinstance(step, dict)]
            if len(step_ids) != len(raw_steps) or len(step_ids) != len(set(step_ids)):
                raise EvidenceParseError("The Cucumber report contains invalid or duplicate test-step identifiers.")
            total_step_count += len(step_ids)
            if total_step_count > MAX_CUCUMBER_MESSAGES:
                raise EvidenceParseError("The Cucumber report exceeds the executable-step limit.")
            if case_id in test_cases:
                raise EvidenceParseError("The Cucumber report contains a duplicate test-case identifier.")
            test_cases[case_id] = {"pickle_id": pickle_id, "step_ids": set(step_ids)}
        elif event_name == "testCaseStarted":
            attempt_id = required_id(payload, "id")
            case_id = required_id(payload, "testCaseId")
            attempt = payload.get("attempt")
            if type(attempt) is not int or attempt < 0:
                raise EvidenceParseError("The Cucumber report contains an invalid retry attempt number.")
            _cucumber_timestamp(payload.get("timestamp"), "scenario start")
            if attempt_id in started:
                raise EvidenceParseError("The Cucumber report contains a duplicate scenario-attempt identifier.")
            started[attempt_id] = {"case_id": case_id, "attempt": attempt}
            step_results[attempt_id] = {}
        elif event_name == "testStepFinished":
            attempt_id = required_id(payload, "testCaseStartedId")
            step_id = required_id(payload, "testStepId")
            result = payload.get("testStepResult")
            status = result.get("status") if isinstance(result, dict) else None
            allowed_statuses = {"UNKNOWN", "PASSED", "SKIPPED", "PENDING", "UNDEFINED", "AMBIGUOUS", "FAILED"}
            if not isinstance(status, str) or status.upper() not in allowed_statuses:
                raise EvidenceParseError("The Cucumber report contains an unsupported test-step status.")
            if not isinstance(result, dict) or not isinstance(result.get("duration"), dict):
                raise EvidenceParseError("The Cucumber report contains an incomplete test-step result.")
            _cucumber_timestamp(payload.get("timestamp"), "test-step finish")
            results = step_results.setdefault(attempt_id, {})
            if step_id in results:
                raise EvidenceParseError("The Cucumber report contains a duplicate result for a test step.")
            results[step_id] = status.upper()
        elif event_name == "testCaseFinished":
            attempt_id = required_id(payload, "testCaseStartedId")
            retry = payload.get("willBeRetried")
            if type(retry) is not bool:
                raise EvidenceParseError("The Cucumber report is missing a valid retry completion marker.")
            _cucumber_timestamp(payload.get("timestamp"), "scenario finish")
            if attempt_id in case_finished:
                raise EvidenceParseError("The Cucumber report contains duplicate scenario completion events.")
            case_finished[attempt_id] = retry
        elif event_name == "testRunFinished":
            success = payload.get("success")
            if type(success) is not bool or run_finished is not None:
                raise EvidenceParseError("The Cucumber report must contain one valid completed run event.")
            finished_at = _cucumber_timestamp(payload.get("timestamp"), "run finish")
            run_finished = (success, finished_at)

    if run_finished is None or not started:
        raise EvidenceParseError("The Cucumber report must contain executed scenarios and a completed run event.")
    if set(case_finished) != set(started) or set(step_results) != set(started):
        raise EvidenceParseError("The Cucumber report contains unfinished scenario attempts.")

    attempts_by_case: dict[str, list[tuple[int, str, bool]]] = {}
    for attempt_id, attempt in started.items():
        case_id = attempt["case_id"]
        test_case = test_cases.get(case_id)
        if test_case is None or test_case["pickle_id"] not in pickles:
            raise EvidenceParseError("The Cucumber report contains an execution without its scenario definition.")
        results = step_results.get(attempt_id, {})
        if set(results) != test_case["step_ids"]:
            raise EvidenceParseError("The Cucumber report contains an incomplete scenario-step inventory.")
        attempts_by_case.setdefault(case_id, []).append((attempt["attempt"], attempt_id, case_finished[attempt_id]))

    if len(attempts_by_case) > MAX_CUCUMBER_SCENARIOS:
        raise EvidenceParseError("The Cucumber report exceeds the scenario limit.")

    counts = {"passed": 0, "failed": 0, "skipped": 0, "pending": 0, "unknown": 0}
    retried_scenarios = 0
    for attempts in attempts_by_case.values():
        attempts.sort(key=lambda item: item[0])
        if [item[0] for item in attempts] != list(range(len(attempts))):
            raise EvidenceParseError("The Cucumber report contains a non-contiguous retry sequence.")
        if any(item[2] != (index < len(attempts) - 1) for index, item in enumerate(attempts)):
            raise EvidenceParseError("The Cucumber report has inconsistent final/retry attempt markers.")
        retried_scenarios += len(attempts) > 1
        final_attempt_id = attempts[-1][1]
        statuses = set(step_results[final_attempt_id].values())
        if statuses & {"FAILED", "AMBIGUOUS"}:
            counts["failed"] += 1
        elif statuses & {"PENDING", "UNDEFINED"}:
            counts["pending"] += 1
        elif "UNKNOWN" in statuses:
            counts["unknown"] += 1
        elif statuses == {"SKIPPED"}:
            counts["skipped"] += 1
        else:
            counts["passed"] += 1

    run_success, finished_at = run_finished
    if run_success and (counts["failed"] or counts["pending"] or counts["unknown"]):
        raise EvidenceParseError("The Cucumber run-success flag conflicts with the final scenario outcomes.")

    return {
        "kind": "test_result",
        "summary": {
            "scenario_count": len(attempts_by_case),
            "passed_scenarios": counts["passed"],
            "failed_scenarios": counts["failed"],
            "skipped_scenarios": counts["skipped"],
            "pending_scenarios": counts["pending"],
            "unknown_scenarios": counts["unknown"],
            "retried_scenarios": retried_scenarios,
            "run_success": run_success,
            "run_finished_at": finished_at.isoformat(timespec="microseconds"),
        },
    }


def _cobertura(content: bytes) -> dict[str, Any]:
    root = _xml_root(content, {"coverage"})
    total = _integer(root.attrib.get("lines-valid"), "lines-valid")
    covered = _integer(root.attrib.get("lines-covered"), "lines-covered")
    if total == 0 or covered > total:
        raise EvidenceParseError("The Cobertura report has no valid line-coverage denominator.")
    summary: dict[str, Any] = {
        "total_lines": total,
        "covered_lines": covered,
        "line_coverage_percent": round(covered * 100 / total, 2),
    }
    branches = root.attrib.get("branches-valid")
    if branches is not None:
        branch_total = _integer(branches, "branches-valid")
        branch_covered = _integer(root.attrib.get("branches-covered"), "branches-covered")
        if branch_covered > branch_total:
            raise EvidenceParseError("The Cobertura report contains invalid branch counts.")
        summary.update({
            "total_branches": branch_total,
            "covered_branches": branch_covered,
            "branch_coverage_percent": round(branch_covered * 100 / branch_total, 2) if branch_total else None,
        })
    return {"kind": "coverage_report", "summary": summary}


def _lcov(content: bytes) -> dict[str, Any]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise EvidenceParseError("The LCOV report must be UTF-8 text.") from None
    counts: dict[str, int] = {"LF": 0, "LH": 0, "BRF": 0, "BRH": 0}
    records = 0
    for line in text.splitlines():
        if line == "end_of_record":
            records += 1
            continue
        key, separator, raw = line.partition(":")
        if separator and key in counts:
            counts[key] += _integer(raw, key)
    if counts["LF"] == 0 or counts["LH"] > counts["LF"] or counts["BRH"] > counts["BRF"]:
        raise EvidenceParseError("The LCOV report has missing or inconsistent coverage totals.")
    summary: dict[str, Any] = {
        "total_lines": counts["LF"],
        "covered_lines": counts["LH"],
        "line_coverage_percent": round(counts["LH"] * 100 / counts["LF"], 2),
        "file_count": records,
    }
    if counts["BRF"]:
        summary.update({
            "total_branches": counts["BRF"],
            "covered_branches": counts["BRH"],
            "branch_coverage_percent": round(counts["BRH"] * 100 / counts["BRF"], 2),
        })
    return {"kind": "coverage_report", "summary": summary}


def _sarif_severity(result: dict[str, Any], rule_map: dict[str, dict[str, Any]]) -> str:
    rule_id = str(result.get("ruleId") or "")
    rule = rule_map.get(rule_id, {})
    properties = rule.get("properties") if isinstance(rule.get("properties"), dict) else {}
    security_severity = properties.get("security-severity")
    try:
        score = float(security_severity)
    except (TypeError, ValueError):
        score = None
    if score is not None:
        return "critical" if score >= 9 else "high" if score >= 7 else "medium" if score >= 4 else "low"
    level = str(result.get("level") or rule.get("defaultConfiguration", {}).get("level") or "warning").casefold()
    return {"error": "high", "warning": "medium", "note": "low", "none": "low"}.get(level, "medium")


def _sarif(content: bytes) -> dict[str, Any]:
    document = _json(content)
    if not isinstance(document, dict) or not isinstance(document.get("runs"), list):
        raise EvidenceParseError("The SARIF report must contain a runs array.")
    findings = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    suppressed = 0
    result_count = 0
    tools: set[str] = set()
    scan_notifications = 0
    source_coverage = None
    for run in document["runs"]:
        if not isinstance(run, dict):
            continue
        coverage = (run.get("properties") or {}).get("engos_coverage") if isinstance(run.get("properties"), dict) else None
        if coverage is not None:
            names = ("expected_source_files", "scanned_source_files", "missing_source_files", "scanner_errors")
            if not isinstance(coverage, dict) or coverage.get("schema_version") != 1 or any(
                type(coverage.get(name)) is not int or coverage[name] < 0 for name in names
            ) or coverage["expected_source_files"] < 1 or coverage["scanned_source_files"] + coverage["missing_source_files"] != coverage["expected_source_files"]:
                raise EvidenceParseError("The SARIF source-coverage counts are invalid.")
            if len(document["runs"]) == 1:
                source_coverage = {name: coverage[name] for name in names}
        invocations = run.get("invocations", [])
        for invocation in invocations if isinstance(invocations, list) else []:
            if not isinstance(invocation, dict):
                continue
            if invocation.get("executionSuccessful") is False:
                raise EvidenceParseError("The SARIF report contains an unsuccessful scanner invocation.")
            notifications = invocation.get("toolExecutionNotifications", [])
            scan_notifications += sum(
                1 for notification in notifications if isinstance(notification, dict)
                and notification.get("level") in {"warning", "error"}
            ) if isinstance(notifications, list) else 0
        driver = run.get("tool", {}).get("driver", {}) if isinstance(run.get("tool"), dict) else {}
        if isinstance(driver, dict) and isinstance(driver.get("name"), str):
            tools.add(driver["name"][:120])
        rules = driver.get("rules", []) if isinstance(driver, dict) else []
        rule_map = {str(rule.get("id")): rule for rule in rules if isinstance(rule, dict) and rule.get("id") is not None}
        results = run.get("results", [])
        if not isinstance(results, list):
            continue
        for result in results:
            if not isinstance(result, dict):
                continue
            if result.get("suppressions"):
                suppressed += 1
                continue
            findings[_sarif_severity(result, rule_map)] += 1
            result_count += 1
    return {
        "kind": "security_scan",
        "summary": {
            "findings_total": result_count,
            "suppressed_findings": suppressed,
            "by_severity": findings,
            "tool_names": sorted(tools),
            "scan_warning_or_error_notifications": scan_notifications,
            **({"source_coverage": source_coverage} if source_coverage is not None else {}),
        },
    }


def _json(content: bytes) -> Any:
    try:
        return json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise EvidenceParseError("The report is not valid UTF-8 JSON.") from None


def _component_rows(value: Any, depth: int = 0) -> list[dict[str, Any]]:
    if depth > MAX_COMPONENT_DEPTH:
        raise EvidenceParseError("The CycloneDX component tree is nested too deeply.")
    components: list[dict[str, Any]] = []
    if not isinstance(value, list):
        return components
    for item in value:
        if not isinstance(item, dict):
            continue
        components.append(item)
        components.extend(_component_rows(item.get("components"), depth + 1))
    return components


def _license_values(values: Any) -> tuple[set[str], bool]:
    licenses: set[str] = set()
    truncated = False
    if not isinstance(values, list):
        return licenses, truncated
    for item in values:
        if not isinstance(item, dict):
            continue
        license_item = item.get("license", item)
        if isinstance(license_item, dict):
            value = license_item.get("id") or license_item.get("expression") or license_item.get("name")
        else:
            value = license_item
        if isinstance(value, str) and value.strip():
            truncated = truncated or len(value.strip()) > 160
            cleaned = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", value)).strip()
            if cleaned:
                licenses.add(cleaned[:160])
    return licenses, truncated


def _license_ids(values: Any) -> set[str]:
    return _license_values(values)[0]


def _safe_package_text(value: Any, limit: int = 180) -> str:
    if not isinstance(value, str):
        return ""
    text = re.sub(r"[\x00-\x1f\x7f]", " ", value)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _package_ecosystem(package: dict[str, Any], format_name: str) -> str:
    package_url = package.get("purl")
    if not isinstance(package_url, str) and format_name == "spdx":
        external_refs = package.get("externalRefs")
        if isinstance(external_refs, list):
            package_url = next((
                item.get("referenceLocator")
                for item in external_refs
                if isinstance(item, dict)
                and str(item.get("referenceType") or "").casefold() == "purl"
                and isinstance(item.get("referenceLocator"), str)
            ), None)
    if not isinstance(package_url, str):
        return ""
    match = re.match(r"^pkg:([A-Za-z0-9.+_-]+)(?:/|$)", package_url.strip(), flags=re.IGNORECASE)
    return match.group(1).casefold()[:48] if match else ""


def _dependency_graph(
    packages: list[dict[str, Any]],
    *,
    package_id_field: str,
    relationships: Any,
    format_name: str,
) -> dict[str, Any]:
    """Keep a bounded, safe package graph without persisting provider reference IDs."""
    nodes: list[dict[str, Any]] = []
    reference_to_node: dict[str, str] = {}
    nodes_truncated = False
    for index, package in enumerate(packages):
        name = _safe_package_text(package.get("name"))
        if not name:
            continue
        version = _safe_package_text(package.get("version") or package.get("versionInfo"), 100)
        package_type = _safe_package_text(package.get("type") or package.get("primaryPackagePurpose") or "package", 64)
        group = _safe_package_text(package.get("group"), 120)
        ecosystem = _package_ecosystem(package, format_name)
        if format_name == "cyclonedx":
            raw_licenses, licenses_truncated = _license_values(package.get("licenses"))
        else:
            raw_licenses = set()
            licenses_truncated = False
            for field in ("licenseDeclared", "licenseConcluded"):
                value = package.get(field)
                if not isinstance(value, str) or value in {"NOASSERTION", "NONE"}:
                    continue
                licenses_truncated = licenses_truncated or len(value.strip()) > 160
                cleaned = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", value)).strip()
                if cleaned:
                    raw_licenses.add(cleaned[:160])
        licenses_truncated = licenses_truncated or len(raw_licenses) > MAX_PACKAGE_LICENSES
        normalized_licenses = sorted(raw_licenses, key=str.casefold)[:MAX_PACKAGE_LICENSES]
        raw_reference = package.get(package_id_field)
        reference = raw_reference.strip() if isinstance(raw_reference, str) and raw_reference.strip() else ""
        identity = f"{format_name}\0{reference}" if reference else f"{format_name}\0{index}\0{group}\0{ecosystem}\0{name}\0{version}\0{package_type}"
        node_id = "sha256:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        if len(nodes) >= MAX_BOM_GRAPH_NODES:
            nodes_truncated = True
            continue
        nodes.append({
            "id": node_id,
            "name": name,
            "version": version,
            "type": package_type,
            "group": group,
            "ecosystem": ecosystem,
            "licenses": normalized_licenses,
            "licenses_truncated": licenses_truncated,
            "license_evidence_missing": not normalized_licenses,
        })
        if reference:
            reference_to_node[reference] = node_id

    edges: list[dict[str, str]] = []
    edge_keys: set[tuple[str, str]] = set()
    edges_truncated = False
    if isinstance(relationships, list):
        for relationship in relationships:
            if not isinstance(relationship, dict):
                continue
            if format_name == "cyclonedx":
                source_ref = relationship.get("ref")
                targets = relationship.get("dependsOn", [])
                edge_pairs = [(source_ref, target) for target in targets] if isinstance(targets, list) else []
            else:
                relationship_type = str(relationship.get("relationshipType") or "").upper()
                source_ref = relationship.get("spdxElementId")
                target_ref = relationship.get("relatedSpdxElement")
                if relationship_type == "DEPENDS_ON":
                    edge_pairs = [(source_ref, target_ref)]
                elif relationship_type == "DEPENDENCY_OF":
                    edge_pairs = [(target_ref, source_ref)]
                else:
                    edge_pairs = []
            for raw_source, raw_target in edge_pairs:
                if not isinstance(raw_source, str) or not isinstance(raw_target, str):
                    continue
                source_id = reference_to_node.get(raw_source)
                target_id = reference_to_node.get(raw_target)
                if not source_id or not target_id:
                    continue
                key = (source_id, target_id)
                if key in edge_keys:
                    continue
                if len(edges) >= MAX_BOM_GRAPH_EDGES:
                    edges_truncated = True
                    break
                edge_keys.add(key)
                edges.append({"from": source_id, "to": target_id})
            if edges_truncated:
                break

    return {
        "schema_version": 2,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "relationships_declared": isinstance(relationships, list),
        "nodes": nodes,
        "edges": edges,
        "nodes_truncated": nodes_truncated,
        "edges_truncated": edges_truncated,
    }


def _cyclonedx(content: bytes) -> dict[str, Any]:
    document = _json(content)
    if not isinstance(document, dict) or str(document.get("bomFormat", "")).casefold() != "cyclonedx":
        raise EvidenceParseError("The JSON document does not identify itself as a CycloneDX BOM.")
    components = _component_rows(document.get("components"))
    licenses = set().union(*(_license_ids(component.get("licenses")) for component in components)) if components else set()
    vulnerabilities = document.get("vulnerabilities", [])
    vulnerability_count = len(vulnerabilities) if isinstance(vulnerabilities, list) else 0
    type_counts: dict[str, int] = {}
    for component in components:
        component_type = str(component.get("type") or "unknown").casefold()[:64]
        type_counts[component_type] = type_counts.get(component_type, 0) + 1
    dependency_graph = _dependency_graph(
        components,
        package_id_field="bom-ref",
        relationships=document.get("dependencies"),
        format_name="cyclonedx",
    )
    return {
        "kind": "sbom_component",
        "summary": {
            "component_count": len(components),
            "license_count": len(licenses),
            "component_types": type_counts,
            "vulnerability_count": vulnerability_count,
            "serial_number_present": bool(document.get("serialNumber")),
            "dependency_graph": dependency_graph,
        },
    }


def _spdx(content: bytes) -> dict[str, Any]:
    document = _json(content)
    if not isinstance(document, dict) or not str(document.get("spdxVersion", "")).startswith("SPDX-"):
        raise EvidenceParseError("The JSON document does not identify itself as SPDX.")
    packages = document.get("packages", [])
    if not isinstance(packages, list):
        raise EvidenceParseError("The SPDX packages field must be an array.")
    package_rows = [item for item in packages if isinstance(item, dict)]
    licenses: set[str] = set()
    for package in packages:
        if not isinstance(package, dict):
            continue
        for field in ("licenseDeclared", "licenseConcluded"):
            license_value = package.get(field)
            if isinstance(license_value, str) and license_value not in {"NOASSERTION", "NONE"}:
                licenses.add(license_value[:160])
    relationships = document.get("relationships")
    dependency_graph = _dependency_graph(
        package_rows,
        package_id_field="SPDXID",
        relationships=relationships,
        format_name="spdx",
    )
    return {
        "kind": "sbom_component",
        "summary": {
            "component_count": len(package_rows),
            "license_count": len(licenses),
            "relationship_count": len(relationships) if isinstance(relationships, list) else 0,
            "spdx_version": str(document.get("spdxVersion"))[:40],
            "dependency_graph": dependency_graph,
        },
    }


def safe_filename(filename: str | None) -> str:
    base = PurePosixPath((filename or "").replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" .")[:255]
    return cleaned or "evidence-report"


def parse_evidence(artifact_format: str, filename: str | None, content: bytes, *, include_flaky_keys: bool = False, include_timing_samples: bool = False) -> dict[str, Any]:
    normalized_format = artifact_format.strip().casefold()
    if normalized_format not in FORMAT_EXTENSIONS:
        raise EvidenceParseError("Choose a supported report format.")
    if not content:
        raise EvidenceParseError("The uploaded report is empty.")
    if len(content) > MAX_ARTIFACT_BYTES:
        raise EvidenceParseError("The uploaded report exceeds the 10 MiB limit.")
    suffix = PurePosixPath((filename or "").replace("\\", "/")).suffix.casefold()
    if suffix not in FORMAT_EXTENSIONS[normalized_format]:
        raise EvidenceParseError("The file extension does not match the selected report format.")

    parser = {
        "junit": _junit,
        "cucumber_messages": _cucumber_messages,
        "cobertura": _cobertura,
        "lcov": _lcov,
        "sarif": _sarif,
        "cyclonedx": _cyclonedx,
        "spdx": _spdx,
    }[normalized_format]
    parsed = (_junit(content, include_flaky_keys=include_flaky_keys, include_timing_samples=include_timing_samples)
              if normalized_format == "junit" and (include_flaky_keys or include_timing_samples) else parser(content))
    return {
        "format": normalized_format,
        "kind": parsed["kind"],
        "filename": safe_filename(filename),
        "byte_size": len(content),
        "summary": parsed["summary"],
    }
