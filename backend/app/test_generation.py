from __future__ import annotations

import hashlib
import json


TEST_GENERATION_VERSION = "ri-tests-v1"
RI_ARTIFACT_GENERATION_VERSION = "ri-artifacts-v1"
TEST_CASE_DRIFT_DETECTED_ACTION = "ri.test_case.drift_detected"
TEST_CASE_DRIFT_RESOLVED_ACTION = "ri.test_case.drift_resolved"


def test_case_source_fingerprint(requirement_title: str, requirement_description: str, criterion_text: str) -> str:
    source = json.dumps(
        {
            "requirement_title": requirement_title.strip(),
            "requirement_description": requirement_description.strip(),
            "acceptance_criterion": criterion_text.strip(),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(source.encode("utf-8")).hexdigest()
