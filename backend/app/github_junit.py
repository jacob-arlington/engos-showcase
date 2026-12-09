"""Bounded, read-only JUnit downloads; retain counts, never report contents."""
import io
import logging
import re
import zipfile
from urllib.parse import urlparse

from app.artifact_ingestion import MAX_ARTIFACT_BYTES, MAX_JUNIT_CASES, MAX_JUNIT_TIMING_CASES, EvidenceParseError, parse_evidence


def _redact_signed_downloads(record):
    message = record.getMessage()
    if ".blob.core.windows.net" in message:
        record.msg = re.sub(r"https://(?:productionresultssa[a-z0-9]+|dgpproduction)\.blob\.core\.windows\.net/[^\s\"]+",
                            "[GitHub artifact download]", message)
        record.args = ()
    return True


logging.getLogger("httpx").addFilter(_redact_signed_downloads)


def _read_artifact_reports(client, repo, artifact_id, headers, artifact_format, *, include_flaky_keys=False, include_timing_samples=False):
    response = client.get(f"https://api.github.com/repos/{repo}/actions/artifacts/{artifact_id}/zip",
                          headers=headers, follow_redirects=False)
    if response.status_code != 302:
        raise ValueError("junit_download_unavailable")
    location = response.headers.get("location", "")
    url = urlparse(location)
    if (url.scheme != "https" or url.username or url.password or url.port not in {None, 443}
            or not re.fullmatch(r"productionresultssa[a-z0-9]+\.blob\.core\.windows\.net", url.hostname or "")):
        raise ValueError("junit_download_host_invalid")
    # Never forward the GitHub App token to the signed blob download URL.
    content = bytearray()
    request = client.build_request("GET", location)
    request.headers.pop("Authorization", None)
    download = client.send(request, stream=True, follow_redirects=False)
    try:
        if download.status_code != 200:
            raise ValueError("junit_download_unavailable")
        for chunk in download.iter_bytes():
            content.extend(chunk)
            if len(content) > MAX_ARTIFACT_BYTES:
                raise ValueError("junit_archive_too_large")
    finally:
        download.close()
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            files = [item for item in archive.infolist() if not item.is_dir()]
            if not files or len(files) > 20 or sum(item.file_size for item in files) > MAX_ARTIFACT_BYTES:
                raise ValueError("junit_archive_limits_exceeded")
            summaries = []
            for item in files:
                path = item.filename.replace("\\", "/")
                if (path.startswith("/") or ".." in path.split("/") or ":" in path
                        or item.flag_bits & 1 or (item.external_attr >> 16) & 0o170000 == 0o120000):
                    raise ValueError("junit_archive_entry_invalid")
                if not path.lower().endswith({"junit": (".xml",), "sarif": (".sarif",), "lcov": (".info", ".lcov"), "cobertura": (".xml",)}[artifact_format]):
                    if artifact_format == "junit":
                        continue  # CI may bundle bounded diagnostics with JUnit XML.
                    raise ValueError("junit_archive_entry_invalid")
                summaries.append(parse_evidence(artifact_format, path, archive.read(item), include_flaky_keys=include_flaky_keys, include_timing_samples=include_timing_samples)["summary"])
            if not summaries:
                raise ValueError("junit_archive_entry_invalid")
            return summaries
    except (zipfile.BadZipFile, EvidenceParseError, RuntimeError) as exc:
        raise ValueError("junit_report_invalid") from None


def read_junit_artifact(client, repo, artifact_id, headers, *, include_flaky_keys=False, include_timing_samples=False):
    totals = {key: 0 for key in ("tests", "passed", "failures", "errors", "skipped")}
    flaky_keys = set()
    flaky_complete = True
    durations = []
    timings_complete = True
    for summary in _read_artifact_reports(client, repo, artifact_id, headers, "junit", include_flaky_keys=include_flaky_keys, include_timing_samples=include_timing_samples):
        for key in totals:
            totals[key] += summary[key]
        if include_flaky_keys:
            keys = summary.get("_flaky_case_keys")
            if keys is None:
                flaky_complete = False
            else:
                flaky_keys.update(keys)
                if len(flaky_keys) > MAX_JUNIT_CASES:
                    flaky_complete = False
                    flaky_keys.clear()
        if include_timing_samples:
            samples = summary.get("_duration_samples")
            if not isinstance(samples, list) or len(samples) != summary["tests"] or len(durations) + len(samples) > MAX_JUNIT_TIMING_CASES:
                timings_complete = False
                durations.clear()
            elif timings_complete:
                durations.extend(samples)
    if totals["tests"] != sum(totals[key] for key in ("passed", "failures", "errors", "skipped")):
        raise ValueError("junit_outcomes_invalid")
    if include_flaky_keys:
        totals["_flaky_case_keys"] = flaky_keys if flaky_complete else None
    if include_timing_samples:
        totals["_duration_samples"] = durations if timings_complete else None
    return totals


def read_sarif_artifact(client, repo, artifact_id, headers):
    summaries = _read_artifact_reports(client, repo, artifact_id, headers, "sarif")
    if len(summaries) != 1:
        raise ValueError("sarif_requires_one_report")
    return summaries[0]


def read_coverage_artifact(client, repo, artifact_id, headers, artifact_format):
    if artifact_format not in {"lcov", "cobertura"}:
        raise ValueError("coverage_format_invalid")
    summaries = _read_artifact_reports(client, repo, artifact_id, headers, artifact_format)
    if len(summaries) != 1:
        raise ValueError("coverage_requires_one_report")
    return summaries[0]
