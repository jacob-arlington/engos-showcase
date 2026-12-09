"""In-process HTTP request metrics in the Prometheus text format.

Route labels use the matched route template (not the raw path) so IDs never become label values.
The /metrics endpoint answers only clients on loopback or private networks.
"""
import ipaddress
import threading
import time
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
_lock = threading.Lock()
_requests: dict[tuple[str, str, str], int] = defaultdict(int)
_duration_buckets: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0] * len(BUCKETS))
_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
_duration_count: dict[tuple[str, str], int] = defaultdict(int)
_started = time.time()
router = APIRouter()


def _route_label(request: Request) -> str:
    route = request.scope.get('route')
    path = getattr(route, 'path', None)
    return path if isinstance(path, str) and path else 'unmatched'


def record(method: str, route: str, status: int, seconds: float) -> None:
    status_class = f"{status // 100}xx"
    with _lock:
        _requests[(method, route, status_class)] += 1
        key = (method, route)
        for index, bound in enumerate(BUCKETS):
            if seconds <= bound:
                _duration_buckets[key][index] += 1
        _duration_sum[key] += seconds
        _duration_count[key] += 1


async def metrics_middleware(request: Request, call_next):
    if request.url.path == '/metrics':
        return await call_next(request)
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        record(request.method, _route_label(request), status, time.perf_counter() - started)


def _escape(value: str) -> str:
    return value.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


def render() -> str:
    lines = ['# HELP engos_http_requests_total HTTP requests handled by the EngOS API.', '# TYPE engos_http_requests_total counter']
    with _lock:
        requests = dict(_requests)
        buckets = {key: list(value) for key, value in _duration_buckets.items()}
        sums, counts = dict(_duration_sum), dict(_duration_count)
    for (method, route, status), value in sorted(requests.items()):
        lines.append(f'engos_http_requests_total{{method="{_escape(method)}",route="{_escape(route)}",status="{status}"}} {value}')
    lines += ['# HELP engos_http_request_duration_seconds EngOS API request duration.', '# TYPE engos_http_request_duration_seconds histogram']
    for (method, route), values in sorted(buckets.items()):
        labels = f'method="{_escape(method)}",route="{_escape(route)}"'
        for bound, value in zip(BUCKETS, values):
            lines.append(f'engos_http_request_duration_seconds_bucket{{{labels},le="{bound}"}} {value}')
        lines.append(f'engos_http_request_duration_seconds_bucket{{{labels},le="+Inf"}} {counts[(method, route)]}')
        lines.append(f'engos_http_request_duration_seconds_sum{{{labels}}} {sums[(method, route)]}')
        lines.append(f'engos_http_request_duration_seconds_count{{{labels}}} {counts[(method, route)]}')
    lines += ['# HELP engos_process_start_time_seconds Start time of the EngOS API process.', '# TYPE engos_process_start_time_seconds gauge',
              f'engos_process_start_time_seconds {_started}']
    return '\n'.join(lines) + '\n'


def _private_client(request: Request) -> bool:
    host = request.client.host if request.client else ''
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host == 'testclient'
    return (address.is_private or address.is_loopback) and not address.is_link_local


@router.get('/metrics', include_in_schema=False)
def metrics(request: Request) -> PlainTextResponse:
    if request.headers.get('x-forwarded-for') or not _private_client(request):
        raise HTTPException(404, 'Not found.')
    return PlainTextResponse(render(), media_type='text/plain; version=0.0.4')
