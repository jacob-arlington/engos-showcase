"""Hourly 7-day Prometheus series synced per selected metric, and the observability cards built on them.

Every card reads only `prometheus_trend_series` records whose `prometheus_trend_sync` marker says the
window is complete. Units come from the metric name via prometheus_semantics; nothing is inferred
from raw counters.
"""
import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone
from statistics import fmean, pstdev
from typing import Any

from app.prometheus_semantics import (
    prometheus_metric_supports_availability,
    prometheus_metric_supports_p95_latency,
    prometheus_metric_supports_throughput,
)

TREND_WINDOW_SECONDS = 7 * 24 * 3600
TREND_STEP_SECONDS = 3600
TREND_MAX_SERIES = 20
TREND_MIN_POINTS = 120  # at least 5 of the 7 days must be present
TREND_MAX_AGE = timedelta(hours=3)
SOURCE = 'selected_prometheus_hourly_7_day_series'


def trend_records(record, resource_id: str, metric: str, response: Any, start_epoch: int, end_epoch: int, *, unavailable: bool = False):
    """Build hourly series records plus a completeness marker from a query_range response."""
    result = None
    if not unavailable and isinstance(response, dict) and response.get('status') == 'success':
        data = response.get('data')
        if isinstance(data, dict) and data.get('resultType') == 'matrix':
            result = data.get('result')
    complete = isinstance(result, list) and 0 < len(result) <= TREND_MAX_SERIES
    records, series_ids = [], []
    for item in result if complete else []:
        labels = item.get('metric') if isinstance(item, dict) else None
        values = item.get('values') if isinstance(item, dict) else None
        if not isinstance(labels, dict) or not isinstance(values, list):
            complete = False
            break
        points = []
        for pair in values:
            try:
                stamp, value = int(float(pair[0])), float(pair[1])
            except (TypeError, ValueError, IndexError):
                continue
            if math.isfinite(value) and start_epoch <= stamp <= end_epoch:
                points.append([stamp, value])
        series_id = hashlib.sha256(json.dumps(labels, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        service = labels.get('service') if isinstance(labels.get('service'), str) else None
        created = record('prometheus_trend_series', f'{metric}:{series_id}', metric, {
            'source': 'prometheus', 'metric_name': metric, 'series_id': series_id, 'service': service,
            'step_seconds': TREND_STEP_SECONDS, 'points': points}, updated=datetime.fromtimestamp(end_epoch, tz=timezone.utc).isoformat())
        if created is not None:
            records.append(created); series_ids.append(created.external_id)
    marker = record('prometheus_trend_sync', resource_id, metric, {
        'source': 'prometheus', 'status': 'completed' if complete else 'unavailable', 'metric_name': metric,
        'series_ids': series_ids, 'window_complete': complete, 'window_start': start_epoch, 'window_end': end_epoch,
        'step_seconds': TREND_STEP_SECONDS}, updated=datetime.fromtimestamp(end_epoch, tz=timezone.utc).isoformat())
    return records + ([marker] if marker is not None else [])


def current_series(rows, now=None):
    """Series from the latest complete, fresh trend marker for each selected metric resource."""
    now = now or datetime.now(timezone.utc)
    markers = {}
    for row in rows:
        if row.object_type == 'prometheus_trend_sync' and isinstance(row.payload, dict):
            key = str(row.resource_id)
            if key not in markers or (row.payload.get('window_end') or 0) > (markers[key].payload.get('window_end') or 0):
                markers[key] = row
    series, gaps = {}, []
    by_id = {str(row.external_id): row for row in rows if row.object_type == 'prometheus_trend_series' and isinstance(row.payload, dict)}
    for marker in markers.values():
        payload = marker.payload
        end = payload.get('window_end')
        if payload.get('window_complete') is not True or not isinstance(end, int) or now - datetime.fromtimestamp(end, tz=timezone.utc) > TREND_MAX_AGE:
            gaps.append(str(payload.get('metric_name') or marker.title))
            continue
        for series_id in payload.get('series_ids') or []:
            row = by_id.get(str(series_id))
            if row is not None and len(row.payload.get('points') or []) >= TREND_MIN_POINTS:
                series.setdefault(str(payload.get('metric_name')), []).append(row.payload)
    return series, gaps, (max((m.payload.get('window_end') for m in markers.values() if isinstance(m.payload.get('window_end'), int)), default=None))


def _split(points, end):
    recent = [value for stamp, value in points if stamp > end - 24 * 3600]
    prior = [value for stamp, value in points if stamp <= end - 24 * 3600]
    return recent, prior


def _unit(metric):
    if prometheus_metric_supports_p95_latency(metric):
        return 'ms' if re.search(r'(^|_)(ms|milliseconds?)(_|$)', metric) else 's'
    if prometheus_metric_supports_throughput(metric):
        return '/s'
    return ''


def _fmt(metric, value):
    unit = _unit(metric)
    if unit == 's':
        return f'{value * 1000:.0f} ms'
    if prometheus_metric_supports_availability(metric) or metric.endswith('_ratio'):
        return f'{value * 100:.2f}%'
    return f'{value:.3g}{(" " + unit) if unit and unit != "/s" else unit}'


def _card(card_id, title, value, label, description, status_line, details, record_count, project_id, workspace_id):
    return {'id': card_id, 'title': title, 'metric': {'value': value, 'label': label}, 'description': description,
        'status_line': status_line, 'details': details, 'source': 'project_live_data',
        'provenance': {'source': SOURCE, 'project_id': project_id, 'workspace_id': workspace_id, 'mapping_status': 'mapped',
            'record_count': record_count, 'calculated_at': datetime.now(timezone.utc).isoformat()}}


def _na(title, card_id, reason, label, project_id, workspace_id):
    from app.project_card_metrics import _na as base_na
    result = base_na(title, reason, card_id, source=SOURCE, label=label)
    result['provenance'].update(project_id=project_id, workspace_id=workspace_id)
    return result


def _changes(series, end, keep):
    out = []
    for metric, items in sorted(series.items()):
        if not keep(metric):
            continue
        for item in items:
            recent, prior = _split(item['points'], end)
            if len(recent) >= 12 and len(prior) >= 72 and fmean(prior) != 0:
                out.append((metric, item.get('service'), fmean(recent), fmean(prior), (fmean(recent) - fmean(prior)) / abs(fmean(prior)) * 100))
    return out


def trend_card(title, rows, *, latency_only=False, project_id=None, workspace_id=None):
    card_id = 'performance_trends' if latency_only else 'trend_analysis'
    label = 'p95 change, last 24 h vs prior 6 days' if latency_only else 'largest change, last 24 h vs prior 6 days'
    series, gaps, end = current_series(rows)
    if not series:
        reason = 'Select Prometheus metrics and sync; hourly 7-day history is needed.' if not gaps else f'The latest 7-day history for {gaps[0]} is incomplete or older than 3 hours; sync again.'
        return _na(title, card_id, reason, label, project_id, workspace_id)
    changes = _changes(series, end, prometheus_metric_supports_p95_latency if latency_only else (lambda metric: True))
    if not changes:
        return _na(title, card_id, 'No selected latency series has enough hourly history in both windows.' if latency_only
                   else 'No selected series has enough hourly history in both windows.', label, project_id, workspace_id)
    biggest = max(changes, key=lambda item: abs(item[4]))
    details = [{'label': metric + (' (' + service + ')' if service else ''), 'value': f"{change:+.0f}% · {_fmt(metric, recent)} vs {_fmt(metric, prior)}"}
               for metric, service, recent, prior, change in sorted(changes, key=lambda item: -abs(item[4]))[:10]]
    description = ('Mean of each selected p95 latency series over the last 24 hours compared with the prior 6 days, from hourly Prometheus samples. '
                   'Percentiles are not averaged across series.' if latency_only else
                   'Mean of each selected Prometheus series over the last 24 hours compared with the prior 6 days, from hourly samples. A change is not a judgement that something is wrong.')
    return _card(card_id, title, f"{biggest[4]:+.0f}%", label, description, f"Largest change: {biggest[0]}", details, len(changes), project_id, workspace_id)


def anomaly_card(title, rows, *, project_id=None, workspace_id=None):
    label = 'hours outside 3σ in the last 24 h'
    series, gaps, end = current_series(rows)
    if not series:
        return _na(title, 'anomaly_detection', 'Select Prometheus metrics and sync; hourly 7-day history is needed.' if not gaps
                   else f'The latest 7-day history for {gaps[0]} is incomplete or older than 3 hours; sync again.', label, project_id, workspace_id)
    total, details, checked = 0, [], 0
    for metric, items in sorted(series.items()):
        for item in items:
            recent, prior = _split(item['points'], end)
            if len(prior) < 72 or len(recent) < 12:
                continue
            mean, sigma = fmean(prior), pstdev(prior)
            checked += 1
            if sigma == 0:
                outliers = [value for value in recent if value != mean]
            else:
                outliers = [value for value in recent if abs(value - mean) > 3 * sigma]
            total += len(outliers)
            if outliers:
                worst = max(outliers, key=lambda value: abs(value - mean))
                details.append({'label': metric, 'value': f"{len(outliers)} h · worst {_fmt(metric, worst)} vs baseline {_fmt(metric, mean)}"})
    if not checked:
        return _na(title, 'anomaly_detection', 'No selected series has enough hourly history to set a baseline.', label, project_id, workspace_id)
    details.append({'label': 'Series checked', 'value': str(checked)})
    return _card('anomaly_detection', title, str(total), label,
        'Hourly samples in the last 24 hours that fall more than three standard deviations from the prior 6 days of the same series. '
        'This flags unusual values; it does not explain them.', f'{checked} selected series checked', details, checked, project_id, workspace_id)


def scalability_card(title, rows, *, project_id=None, workspace_id=None):
    label = 'peak request rate in 7 days'
    series, gaps, end = current_series(rows)
    throughput = [(metric, item) for metric, items in series.items() if prometheus_metric_supports_throughput(metric) for item in items]
    latency = [(metric, item) for metric, items in series.items() if prometheus_metric_supports_p95_latency(metric) for item in items]
    if not throughput:
        return _na(title, 'scalability_insights', 'Select a Prometheus request-rate metric (named per second) and sync its 7-day history.', label, project_id, workspace_id)
    metric, item = max(throughput, key=lambda pair: max(value for _, value in pair[1]['points']))
    peak_stamp, peak = max(item['points'], key=lambda point: point[1])
    median = sorted(value for _, value in item['points'])[len(item['points']) // 2]
    details = [{'label': 'Typical hour (median)', 'value': _fmt(metric, median)},
               {'label': 'Peak hour', 'value': f"{_fmt(metric, peak)} at {datetime.fromtimestamp(peak_stamp, tz=timezone.utc).strftime('%Y-%m-%d %H:00 UTC')}"}]
    for lat_metric, lat in latency[:3]:
        at_peak = [value for stamp, value in lat['points'] if stamp == peak_stamp]
        typical = sorted(value for _, value in lat['points'])[len(lat['points']) // 2]
        if at_peak:
            details.append({'label': f'{lat_metric} at peak', 'value': f"{_fmt(lat_metric, at_peak[0])} (typical {_fmt(lat_metric, typical)})"})
    return _card('scalability_insights', title, _fmt(metric, peak), label,
        'Highest hourly request rate in the last 7 days and the p95 latency observed in that same hour, from selected Prometheus series. '
        'This shows how the service behaved at its busiest; it is not a capacity limit.', f"Peak is {peak / median:.1f}× the typical hour" if median else 'Typical hour is zero',
        details, len(throughput) + len(latency), project_id, workspace_id)


def _releases(rows):
    out = []
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        if row.object_type == 'release' and payload.get('source') == 'github' and payload.get('draft') is False:
            try:
                published = datetime.fromisoformat(str(payload.get('published_at')).replace('Z', '+00:00'))
            except ValueError:
                continue
            out.append((published.timestamp(), str(payload.get('tag_name') or row.title)))
    return sorted(out)


def downtime_card(title, rows, *, project_id=None, workspace_id=None):
    label = 'hours below 100% availability in 7 days'
    series, gaps, end = current_series(rows)
    availability = [(metric, item) for metric, items in series.items() if prometheus_metric_supports_availability(metric) for item in items]
    if not availability:
        return _na(title, 'downtime_impact', 'Select a Prometheus availability ratio metric and sync its 7-day history.', label, project_id, workspace_id)
    releases = _releases(rows)
    hours, after_release, details = 0, 0, []
    for metric, item in availability:
        limit = 100.0 if 'percent' in metric else 1.0
        down = [(stamp, value) for stamp, value in item['points'] if value < limit]
        hours += len(down)
        for stamp, _ in down:
            if any(0 <= stamp - published <= 2 * 3600 for published, _ in releases):
                after_release += 1
        worst = min((value for _, value in item['points']), default=limit)
        name = metric + (' (' + item['service'] + ')' if item.get('service') else '')
        details.append({'label': name, 'value': f'{len(down)} h below 100% · lowest {worst:g}'})
    details.append({'label': 'Within 2 h after a GitHub release', 'value': f"{after_release} h" if releases else 'N/A · no published GitHub release synced'})
    return _card('downtime_impact', title, str(hours), label,
        'Hours in the last 7 days where the hourly availability ratio was below 100%, and how many of them began within two hours after a published GitHub release. '
        'Timing alone does not prove a release caused the downtime.', f"{after_release} of {hours} h followed a release" if releases else 'No releases to correlate',
        details, len(availability), project_id, workspace_id)


def release_quality_card(title, rows, *, project_id=None, workspace_id=None):
    label = 'releases with a higher error ratio afterwards'
    series, gaps, end = current_series(rows)
    errors = [(metric, item) for metric, items in series.items() if 'error' in metric and metric.endswith('_ratio') for item in items]
    if not errors:
        return _na(title, 'release_quality', 'Select a Prometheus error ratio metric and sync its 7-day history.', label, project_id, workspace_id)
    releases = [(stamp, tag) for stamp, tag in _releases(rows) if end and end - TREND_WINDOW_SECONDS + 24 * 3600 <= stamp <= end - 24 * 3600]
    if not releases:
        return _na(title, 'release_quality', 'No published GitHub release has a full 24 hours of error data on both sides inside the 7-day window.', label, project_id, workspace_id)
    metric, item = errors[0]
    worse, details = 0, []
    for stamp, tag in releases:
        before = [value for point, value in item['points'] if stamp - 24 * 3600 <= point < stamp]
        after = [value for point, value in item['points'] if stamp <= point < stamp + 24 * 3600]
        if len(before) < 12 or len(after) < 12:
            details.append({'label': tag, 'value': 'N/A · not enough samples around the release'})
            continue
        b, a = fmean(before), fmean(after)
        worse += a > b
        details.append({'label': tag, 'value': f"{_fmt(metric, a)} after vs {_fmt(metric, b)} before"})
    return _card('release_quality', title, f"{worse} of {len(releases)}", label,
        'Mean error ratio in the 24 hours after each published GitHub release compared with the 24 hours before, from hourly Prometheus samples. '
        'A higher ratio after a release is a signal to look at, not proof the release caused it.', f"Measured with {metric}", details, len(releases), project_id, workspace_id)


PLANNING_THRESHOLD = 0.70


def scalability_planning_card(title, rows, *, project_id=None, workspace_id=None):
    """Peak share of measured capacity over 7 days and, if load is growing, days until 70%."""
    from app.prometheus_semantics import prometheus_metric_supports_utilization
    label = 'peak share of measured capacity in 7 days'
    series, gaps, end = current_series(rows)
    utilization = [(metric, item) for metric, items in series.items() if prometheus_metric_supports_utilization(metric) for item in items]
    if not utilization:
        return _na(title, 'scalability_planning', 'Select a Prometheus capacity utilization ratio metric (load divided by a measured capacity) and sync its 7-day history.',
                   label, project_id, workspace_id)
    metric, item = max(utilization, key=lambda pair: max(value for _, value in pair[1]['points']))
    scale = 100.0 if 'percent' in metric or 'percentage' in metric else 1.0
    points = [(stamp, value / scale) for stamp, value in item['points']]
    peak = max(value for _, value in points)
    days = {}
    for stamp, value in points:
        days.setdefault(int(stamp // 86400), []).append(value)
    daily = [fmean(values) for _, values in sorted(days.items()) if len(values) >= 12]
    details = [{'label': 'Planning threshold', 'value': f'{PLANNING_THRESHOLD:.0%} of measured capacity'},
               {'label': 'Peak hour', 'value': f'{peak:.2%}'}]
    status = 'Not enough daily history to project growth'
    if len(daily) >= 3:
        n = len(daily)
        x_mean, y_mean = (n - 1) / 2, fmean(daily)
        slope = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(daily)) / sum((i - x_mean) ** 2 for i in range(n))
        details.append({'label': 'Daily mean trend', 'value': f'{slope:+.4%} of capacity per day over {n} days'})
        if peak >= PLANNING_THRESHOLD:
            status = 'Peak load already reached the planning threshold'
        elif slope > 0:
            days_left = (PLANNING_THRESHOLD - peak) / slope
            status = f'At the current trend, peak load reaches {PLANNING_THRESHOLD:.0%} in about {days_left:.0f} days'
        else:
            status = 'Load is flat or falling; no date to reach the planning threshold'
    return _card('scalability_planning', title, f'{peak:.1%}', label,
        'Highest hourly load in the last 7 days as a share of the API capacity measured by load test, with a linear trend of daily means. '
        'Capacity comes from a recorded load test, not from production limits; the projection assumes the recent trend continues.',
        status, details, len(utilization), project_id, workspace_id)
