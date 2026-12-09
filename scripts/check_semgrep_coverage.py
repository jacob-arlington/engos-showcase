"""Validate observed scanner coverage and attach bounded counts to real SARIF."""
import argparse
import json
from pathlib import Path
import subprocess


SOURCE_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".cjs", ".mjs", ".cts", ".mts", ".py"}


def check_coverage(report, tracked):
    expected = {path for path in tracked if Path(path).suffix.casefold() in SOURCE_EXTENSIONS}
    scanned = {path.removeprefix("/src/").removeprefix("./") for path in report.get("paths", {}).get("scanned", [])}
    if report.get("errors"):
        raise ValueError("Scanner errors or parsing warnings remain")
    missing = expected - scanned
    if not expected or missing:
        raise ValueError(f"Tracked source coverage missing: {sorted(missing)}")
    return {"schema_version": 1, "expected_source_files": len(expected), "scanned_source_files": len(expected & scanned),
            "missing_source_files": len(missing), "scanner_errors": len(report.get("errors", [])),
            "scope": "all tracked JavaScript/TypeScript/Python files; not a vulnerability-free verdict"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("json_report")
    parser.add_argument("sarif_report")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    tracked = subprocess.check_output(["git", "-c", f"safe.directory={root}", "ls-files", "-z"], cwd=root).decode().split("\0")
    report = json.loads(Path(args.json_report).read_text(encoding="utf-8"))
    coverage = check_coverage(report, tracked)
    sarif_path = Path(args.sarif_report)
    sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
    assert len(sarif.get("runs", [])) == 1, "One real scan is required"
    sarif["runs"][0].setdefault("properties", {})["engos_coverage"] = coverage
    sarif_path.write_text(json.dumps(sarif), encoding="utf-8")
    print(json.dumps(coverage))
