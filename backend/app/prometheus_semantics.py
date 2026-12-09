"""Validated, explicitly configured Prometheus service identity labels."""

import hashlib
import math
import re
from typing import Any


PROMETHEUS_SERVICE_LABEL_METADATA_KEY = "_engos_prometheus_service_label"
PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY = "_engos_prometheus_outage_threshold"
PROMETHEUS_P95_OBJECTIVE_MS_METADATA_KEY = "_engos_prometheus_p95_objective_ms"
PROMETHEUS_THROUGHPUT_UNIT_METADATA_KEY = "_engos_prometheus_throughput_unit"
PROMETHEUS_QUERY_MAPPING_METADATA_KEY = "_engos_prometheus_query_mapping"
PROMETHEUS_UTILIZATION_TARGET_PERCENT_METADATA_KEY = "_engos_prometheus_utilization_target_percent"
PROMETHEUS_THROUGHPUT_UNIT_LABELS = {
    "requests_per_second": "requests/s",
    "operations_per_second": "operations/s",
    "events_per_second": "events/s",
    "transactions_per_second": "transactions/s",
    "items_per_second": "items/s",
    "bytes_per_second": "bytes/s",
}
PROMETHEUS_HISTORY_WINDOW_SECONDS = 7 * 24 * 60 * 60
PROMETHEUS_HISTORY_STEP_SECONDS = 15 * 60
PROMETHEUS_HISTORY_MAX_SERIES = 100
PROMETHEUS_HISTORY_EXPECTED_SAMPLES = PROMETHEUS_HISTORY_WINDOW_SECONDS // PROMETHEUS_HISTORY_STEP_SECONDS + 1
PROMETHEUS_HISTORY_MAX_AGE_SECONDS = 2 * PROMETHEUS_HISTORY_STEP_SECONDS
PROMETHEUS_CURRENT_SAMPLE_MAX_AGE_SECONDS = 15 * 60
_PROMETHEUS_LABEL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def clean_prometheus_service_label_key(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Prometheus service label keys must be text.")
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) > 80 or not _PROMETHEUS_LABEL_NAME.fullmatch(cleaned):
        raise ValueError("Enter an exact Prometheus label key using letters, digits, and underscores.")
    return cleaned


def clean_prometheus_query_mapping(value: Any, metric_name: Any) -> dict[str, str] | None:
    if not isinstance(value, dict):
        raise ValueError("Prometheus query mappings must include an exact label key and identity.")
    raw_label_key = value.get("label_key")
    raw_identity = value.get("identity")
    if raw_label_key is None and raw_identity is None:
        return None
    if not isinstance(raw_label_key, str) or not isinstance(raw_identity, str):
        raise ValueError("Enter both the exact Prometheus query label key and query identity, or leave both blank.")
    label_key = clean_prometheus_service_label_key(raw_label_key)
    identity = raw_identity.strip()
    if not label_key or not identity:
        if not label_key and not identity:
            return None
        raise ValueError("Enter both the exact Prometheus query label key and query identity, or leave both blank.")
    if len(identity) > 255 or any(ord(character) < 32 or ord(character) == 127 for character in identity):
        raise ValueError("Prometheus query identities must be at most 255 characters and contain no control characters.")
    metric_is_agent_target_health = isinstance(metric_name, str) and metric_name.strip().casefold() == "up"
    if not prometheus_metric_supports_p95_latency(metric_name) and not metric_is_agent_target_health:
        raise ValueError("Exact Prometheus query mappings require a latency/duration metric or the standard up target-health metric.")
    return {"label_key": label_key, "identity": identity}


def configured_prometheus_query_mapping(metadata: Any, metric_name: Any) -> tuple[dict[str, str] | None, str | None]:
    if not isinstance(metadata, dict):
        return None, None
    raw_mapping = metadata.get(PROMETHEUS_QUERY_MAPPING_METADATA_KEY)
    if raw_mapping is None:
        return None, None
    try:
        return clean_prometheus_query_mapping(raw_mapping, metric_name), None
    except ValueError:
        return None, "The saved Prometheus query mapping is invalid; correct it in onboarding and sync again."


def prometheus_query_mapping_fingerprint(metric_name: Any, metadata: Any = None) -> str:
    mapping, error = configured_prometheus_query_mapping(metadata, metric_name)
    if error:
        canonical = "!invalid"
    elif mapping is None:
        canonical = "!missing"
    else:
        canonical = "\x1f".join((mapping["label_key"], mapping["identity"]))
    return hashlib.sha256(
        f"engos-prometheus-query-mapping-v1\x1f{metric_name or ''}\x1f{canonical}".encode("utf-8")
    ).hexdigest()


def prometheus_metric_supports_availability(metric_name: Any) -> bool:
    if not isinstance(metric_name, str) or not metric_name.strip():
        return False
    normalized = re.sub(r"[^a-z0-9]+", "_", metric_name.casefold()).strip("_")
    tokens = set(normalized.split("_"))
    has_signal = bool({"uptime", "availability"} & tokens)
    has_unit = bool({"ratio", "fraction", "percent", "percentage"} & tokens)
    return has_signal and has_unit


def prometheus_metric_supports_p95_latency(metric_name: Any) -> bool:
    if not isinstance(metric_name, str) or not metric_name.strip():
        return False
    normalized = re.sub(r"[^a-z0-9]+", "_", metric_name.casefold()).strip("_")
    tokens = set(normalized.split("_"))
    has_latency = bool({"latency", "duration"} & tokens)
    has_unit = bool({"seconds", "second", "sec", "s", "milliseconds", "millisecond", "ms"} & tokens)
    return has_latency and has_unit


def prometheus_metric_supports_throughput(metric_name: Any) -> bool:
    """Accept only metric names that explicitly describe a rate, not a counter total."""
    if not isinstance(metric_name, str) or not metric_name.strip():
        return False
    normalized = re.sub(r"[^a-z0-9]+", "_", metric_name.casefold()).strip("_")
    tokens = set(normalized.split("_"))
    if {"total", "counter"} & tokens:
        return False
    explicit_rate_unit = "per_second" in normalized or "per_sec" in normalized
    rate_name = bool({"rate", "rps", "qps", "throughput"} & tokens)
    return explicit_rate_unit or rate_name


def prometheus_metric_supports_utilization(metric_name: Any) -> bool:
    if not isinstance(metric_name, str) or not metric_name.strip():
        return False
    normalized = re.sub(r"[^a-z0-9]+", "_", metric_name.casefold()).strip("_")
    tokens = set(normalized.split("_"))
    if {"total", "counter"} & tokens:
        return False
    has_utilization_signal = bool({"usage", "utilization", "utilisation"} & tokens)
    has_ratio_unit = bool({"ratio", "fraction"} & tokens)
    has_percent_unit = bool({"percent", "percentage"} & tokens)
    return has_utilization_signal and (has_ratio_unit ^ has_percent_unit)


def clean_prometheus_utilization_target_percent(value: Any, metric_name: Any) -> float:
    if not prometheus_metric_supports_utilization(metric_name):
        raise ValueError("Utilization targets require a Prometheus usage/utilization metric with explicit ratio or percentage units.")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError("The Prometheus utilization target must be a finite percentage.")
    target = float(value)
    if not 0 < target <= 100:
        raise ValueError("The Prometheus utilization target must be greater than 0 and no more than 100 percent.")
    return target


def configured_prometheus_utilization_target_percent(metadata: Any, metric_name: Any) -> tuple[float | None, str | None]:
    if not isinstance(metadata, dict):
        return None, None
    raw_target = metadata.get(PROMETHEUS_UTILIZATION_TARGET_PERCENT_METADATA_KEY)
    if raw_target is None:
        return None, None
    try:
        return clean_prometheus_utilization_target_percent(raw_target, metric_name), None
    except ValueError:
        return None, "The saved Prometheus utilization target is invalid; correct it in onboarding and sync again."


def prometheus_utilization_mapping_fingerprint(metric_name: Any, metadata: Any = None) -> str:
    service_label_key, service_error = configured_prometheus_service_identity(metadata)
    target_percent, target_error = configured_prometheus_utilization_target_percent(metadata, metric_name)
    canonical = "\x1f".join((
        str(metric_name or ""),
        service_label_key or "!missing-service-label",
        format(target_percent, ".17g") if target_percent is not None else "!missing-target",
        str(PROMETHEUS_CURRENT_SAMPLE_MAX_AGE_SECONDS),
        "maximum-individual-current-service-series",
        "!invalid" if service_error or target_error else "valid",
    ))
    return hashlib.sha256(
        f"engos-prometheus-utilization-v1\x1f{canonical}".encode("utf-8")
    ).hexdigest()


def clean_prometheus_throughput_unit(value: Any, metric_name: Any) -> str:
    if not prometheus_metric_supports_throughput(metric_name):
        raise ValueError("Throughput mappings require an explicitly rate-named Prometheus metric; cumulative counters are not accepted.")
    if not isinstance(value, str) or value not in PROMETHEUS_THROUGHPUT_UNIT_LABELS:
        raise ValueError("Choose a supported Prometheus throughput unit per second.")
    return value


def configured_prometheus_throughput_unit(metadata: Any, metric_name: Any) -> tuple[str | None, str | None]:
    if not isinstance(metadata, dict):
        return None, None
    raw_unit = metadata.get(PROMETHEUS_THROUGHPUT_UNIT_METADATA_KEY)
    if raw_unit is None:
        return None, None
    try:
        return clean_prometheus_throughput_unit(raw_unit, metric_name), None
    except ValueError:
        return None, "The saved Prometheus throughput mapping is invalid; correct it in onboarding and sync again."


def prometheus_availability_value_limit(metric_name: Any) -> float | None:
    if not prometheus_metric_supports_availability(metric_name):
        return None
    normalized = re.sub(r"[^a-z0-9]+", "_", str(metric_name).casefold()).strip("_")
    tokens = set(normalized.split("_"))
    return 1.0 if {"ratio", "fraction"} & tokens else 100.0


def clean_prometheus_outage_threshold(value: Any, metric_name: Any) -> float:
    limit = prometheus_availability_value_limit(metric_name)
    if limit is None:
        raise ValueError("Only explicitly named Prometheus availability-ratio, fraction, or percentage metrics can define outage thresholds.")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError("The Prometheus outage threshold must be a finite number.")
    threshold = float(value)
    if not 0 <= threshold <= limit:
        unit = "0 to 1" if limit == 1.0 else "0 to 100"
        raise ValueError(f"The outage threshold for this metric must be between {unit}.")
    return threshold


def configured_prometheus_outage_threshold(metadata: Any, metric_name: Any) -> tuple[float | None, str | None]:
    if not isinstance(metadata, dict):
        return None, None
    raw_threshold = metadata.get(PROMETHEUS_OUTAGE_THRESHOLD_METADATA_KEY)
    if raw_threshold is None:
        return None, None
    try:
        return clean_prometheus_outage_threshold(raw_threshold, metric_name), None
    except ValueError:
        return None, "The saved Prometheus outage threshold is invalid; correct it in onboarding and sync again."


def clean_prometheus_p95_objective_ms(value: Any, metric_name: Any) -> float:
    if not prometheus_metric_supports_p95_latency(metric_name):
        raise ValueError("A p95 objective requires an explicitly named latency or duration metric with seconds or milliseconds units.")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError("The Prometheus p95 objective must be a finite number of milliseconds.")
    objective = float(value)
    if not 0 < objective <= 3_600_000:
        raise ValueError("The Prometheus p95 objective must be greater than 0 and no more than 3,600,000 milliseconds.")
    return objective


def configured_prometheus_p95_objective_ms(metadata: Any, metric_name: Any) -> tuple[float | None, str | None]:
    if not isinstance(metadata, dict):
        return None, None
    raw_objective = metadata.get(PROMETHEUS_P95_OBJECTIVE_MS_METADATA_KEY)
    if raw_objective is None:
        return None, None
    try:
        return clean_prometheus_p95_objective_ms(raw_objective, metric_name), None
    except ValueError:
        return None, "The saved Prometheus p95 objective is invalid; correct it in onboarding and sync again."


def prometheus_history_mapping_fingerprint(metric_name: Any, metadata: Any = None) -> str:
    service_label_key, service_error = configured_prometheus_service_identity(metadata)
    threshold, threshold_error = configured_prometheus_outage_threshold(metadata, metric_name)
    p95_objective, p95_objective_error = configured_prometheus_p95_objective_ms(metadata, metric_name)
    canonical = "\x1f".join((
        str(metric_name or ""),
        service_label_key or "!missing-service-label",
        format(threshold, ".17g") if threshold is not None else "!missing-outage-threshold",
        str(PROMETHEUS_HISTORY_WINDOW_SECONDS),
        str(PROMETHEUS_HISTORY_STEP_SECONDS),
        "!invalid" if service_error or threshold_error or p95_objective_error else "valid",
        *([f"p95-objective-ms:{format(p95_objective, '.17g')}"] if p95_objective is not None else []),
    ))
    return hashlib.sha256(f"engos-prometheus-history-v1\x1f{canonical}".encode("utf-8")).hexdigest()


def configured_prometheus_service_identity(metadata: Any) -> tuple[str | None, str | None]:
    if not isinstance(metadata, dict):
        return None, None
    raw_key = metadata.get(PROMETHEUS_SERVICE_LABEL_METADATA_KEY)
    if raw_key is None:
        return None, None
    try:
        key = clean_prometheus_service_label_key(raw_key)
    except ValueError:
        return None, "The saved Prometheus service label mapping is invalid; correct it in onboarding and sync again."
    return key or None, None


def prometheus_service_identity(labels: Any, label_key: str | None) -> str | None:
    if not label_key or not isinstance(labels, dict):
        return None
    value = labels.get(label_key)
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 255 or any(ord(character) < 32 or ord(character) == 127 for character in cleaned):
        return None
    return cleaned
