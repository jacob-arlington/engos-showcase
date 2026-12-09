"""Verify an SBOM file against its GitHub immutable release attestation."""
import hashlib
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.artifact_ingestion import EvidenceParseError, MAX_ARTIFACT_BYTES, parse_evidence


GITHUB_RELEASE_SIGNER = "https://dotcom.releases.github.com"
RELEASE_PREDICATE_TYPES = {
    "https://in-toto.io/attestation/release/v0.1",
    "https://in-toto.io/attestation/release/v0.2",
}
MAX_SBOM_VERIFY_SECONDS = 30
MAX_GITHUB_SBOM_ASSETS_PER_REPOSITORY = 5
MAX_GITHUB_RELEASE_ASSET_INVENTORY = 100
GITHUB_SBOM_ATTESTATION_SYNC_BUDGET_SECONDS = 60
SBOM_ASSET_NAMING_POLICY = "declared_json_sbom_names_v1"


def is_declared_sbom_asset_name(name: str) -> bool:
    normalized = name.casefold()
    return normalized in {"sbom.json", "bom.json"} or normalized.endswith((".spdx.json", ".cdx.json", ".cyclonedx.json", ".sbom.json"))


def _redact_release_downloads(record: logging.LogRecord) -> bool:
    message = record.getMessage()
    if re.search(r"https://(?:release-assets|objects)\.githubusercontent\.com/", message):
        record.msg = re.sub(r'https://(?:release-assets|objects)\.githubusercontent\.com/[^\s"]+', "[GitHub release asset download]", message)
        record.args = ()
    return True


logging.getLogger("httpx").addFilter(_redact_release_downloads)


def download_sbom_release_asset(
    repository: str, asset: dict[str, Any], token: str, *, deadline: float | None = None,
) -> bytes:
    """Bound the download and keep the GitHub token off signed download hosts."""
    asset_id = asset.get("id")
    size = asset.get("size")
    if (not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
            or type(asset_id) is not int or asset_id < 1
            or type(size) is not int or not 0 < size <= MAX_ARTIFACT_BYTES or not token):
        raise ValueError("sbom_asset_identity_invalid")
    end = deadline if deadline is not None else time.monotonic() + MAX_SBOM_VERIFY_SECONDS

    def remaining() -> float:
        seconds = end - time.monotonic()
        if seconds <= 0:
            raise ValueError("sbom_asset_download_budget_exhausted")
        return min(20.0, seconds)

    def read(response: httpx.Response) -> bytes:
        if response.status_code != 200:
            raise ValueError("sbom_asset_download_unavailable")
        content = bytearray()
        for chunk in response.iter_bytes():
            remaining()
            content.extend(chunk)
            if len(content) > MAX_ARTIFACT_BYTES or len(content) > size:
                raise ValueError("sbom_asset_download_size_mismatch")
        if len(content) != size:
            raise ValueError("sbom_asset_download_size_mismatch")
        return bytes(content)

    try:
        with httpx.Client(timeout=remaining(), follow_redirects=False) as client:
            with client.stream("GET", f"https://api.github.com/repos/{repository}/releases/assets/{asset_id}",
                               headers={"Authorization": "Bearer " + token, "Accept": "application/octet-stream", "X-GitHub-Api-Version": "2026-03-10"}) as response:
                if response.status_code == 200:
                    return read(response)
                if response.status_code != 302:
                    raise ValueError("sbom_asset_download_unavailable")
                location = response.headers.get("location", "")
        try:
            parsed = urlparse(location)
            allowed = (parsed.scheme == "https" and parsed.hostname in {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
                       and not parsed.username and not parsed.password and parsed.port in {None, 443} and not parsed.fragment)
        except ValueError:
            allowed = False
        if not allowed:
            raise ValueError("sbom_asset_download_host_invalid")
        with httpx.Client(timeout=remaining(), follow_redirects=False, trust_env=False) as anonymous:
            with anonymous.stream("GET", location) as response:
                return read(response)
    except httpx.HTTPError:
        raise ValueError("sbom_asset_download_unavailable") from None


def verify_sbom_release_asset(
    content: bytes,
    asset: dict[str, Any],
    repository: str,
    tag: str,
    release_id: int,
    token: str,
    *,
    deadline: float | None = None,
) -> dict[str, Any]:
    """Retain bounded metadata only, never SBOM contents, tokens or CLI output.

    This proves that GitHub signed these SBOM bytes as a release asset. It does
    not prove build provenance, an SPDX predicate claim, or component completeness.
    """
    name = asset.get("name")
    asset_id = asset.get("id")
    if (
        not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
        or not isinstance(tag, str) or not tag or len(tag) > 128
        or any(ord(character) < 32 for character in tag)
        or type(release_id) is not int or release_id < 1
        or type(asset_id) is not int or asset_id < 1
        or not isinstance(name, str) or not name or len(name) > 255
        or any(character in name for character in ("/", "\\"))
        or any(ord(character) < 32 for character in name)
        or type(asset.get("size")) is not int or asset["size"] != len(content)
        or not content or len(content) > MAX_ARTIFACT_BYTES
    ):
        raise ValueError("sbom_asset_identity_invalid")
    digest = hashlib.sha256(content).hexdigest()
    if asset.get("digest") is not None and asset["digest"] != "sha256:" + digest:
        raise ValueError("sbom_asset_digest_mismatch")
    try:
        document = json.loads(content)
        if not isinstance(document, dict):
            raise ValueError
        if str(document.get("spdxVersion", "")).startswith("SPDX-"):
            format_name = "spdx"
            version = document["spdxVersion"]
        elif document.get("bomFormat") == "CycloneDX":
            format_name = "cyclonedx"
            version = document.get("specVersion")
        else:
            raise ValueError
        if not isinstance(version, str) or not version or len(version) > 40:
            raise ValueError
        evidence = parse_evidence(format_name, name, content)
    except (ValueError, TypeError, EvidenceParseError):
        raise ValueError("sbom_asset_document_invalid") from None

    remaining = deadline - time.monotonic() if deadline is not None else MAX_SBOM_VERIFY_SECONDS
    if not token or remaining <= 0:
        raise ValueError("sbom_asset_verification_unavailable")
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": "/tmp", "GH_CONFIG_DIR": "/tmp/engos-gh-config",
        "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "GH_TOKEN": token,
    }
    with tempfile.TemporaryDirectory(prefix="engos-sbom-") as directory:
        path = Path(directory) / "subject.json"
        path.write_bytes(content)
        try:
            result = subprocess.run(
                ["gh", "release", "verify-asset", "--repo", repository, "--format", "json", "--", tag, str(path)],
                capture_output=True, text=True, errors="replace", check=False,
                timeout=min(MAX_SBOM_VERIFY_SECONDS, remaining), env=environment,
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("sbom_asset_verification_unavailable") from None
    if result.returncode != 0 or len(result.stdout) > 2 * 1024 * 1024:
        raise ValueError("sbom_asset_verification_failed")
    try:
        verification = json.loads(result.stdout)["verificationResult"]
        statement = verification["statement"]
        predicate = statement["predicate"]
        certificate = verification["signature"]["certificate"]
        subjects = statement["subject"]
        if (
            statement.get("_type") != "https://in-toto.io/Statement/v1"
            or statement.get("predicateType") not in RELEASE_PREDICATE_TYPES
            or predicate.get("repository") != repository or predicate.get("tag") != tag
            or str(predicate.get("databaseId")) != str(release_id)
            or certificate.get("subjectAlternativeName") != GITHUB_RELEASE_SIGNER
            or not isinstance(certificate.get("certificateIssuer"), str) or not certificate["certificateIssuer"]
            or not isinstance(verification.get("verifiedTimestamps"), list) or not verification["verifiedTimestamps"]
            or not isinstance(subjects, list)
            or sum(isinstance(subject, dict) and subject.get("name") == name and subject.get("digest") == {"sha256": digest} for subject in subjects) != 1
        ):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError):
        raise ValueError("sbom_asset_verified_identity_mismatch") from None
    return {
        "source": "github_release_sbom_asset", "status": "verified",
        "repository": repository, "tag_name": tag, "release_id": str(release_id), "asset_id": str(asset_id),
        "asset_name": name, "sha256": digest, "size_bytes": len(content),
        "sbom_format": format_name, "format_version": version,
        "component_count": evidence["summary"]["component_count"],
        "verification_method": "gh_release_verify_asset", "signer": GITHUB_RELEASE_SIGNER,
        "predicate_type": statement["predicateType"], "verified_at": datetime.now(timezone.utc).isoformat(),
    }
