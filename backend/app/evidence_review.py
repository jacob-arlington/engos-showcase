"""Content fingerprints for human review of persisted evidence links."""

import hashlib
import json

from app.models import AcceptanceCriterion, EvidenceArtifact, EvidenceRequirementLink, Requirement


def evidence_link_fingerprint(
    artifact: EvidenceArtifact,
    requirement: Requirement,
    criterion: AcceptanceCriterion | None,
    link: EvidenceRequirementLink,
) -> str:
    source = {
        "version": 1,
        "artifact_id": artifact.id,
        "artifact_sha256": artifact.sha256,
        "requirement_id": requirement.id,
        "requirement_key": requirement.external_key,
        "requirement_title": requirement.title,
        "requirement_description": requirement.description,
        "criterion_id": criterion.id if criterion else None,
        "criterion_text": criterion.text if criterion else None,
        "relation_type": link.relation_type,
    }
    encoded = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
