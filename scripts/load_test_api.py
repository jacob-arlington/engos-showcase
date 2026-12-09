"""Measure the EngOS API's sustained request capacity on one authenticated endpoint.

Ramps concurrency in steps and reports, per step, the sustained requests/second, p95 latency and error
rate. Capacity is the highest sustained rate whose p95 stays within the objective with under 1% errors.
Run it only against a local or test instance, with a dedicated test persona.
"""
import argparse
import json
import statistics
import threading
import time
import urllib.error
import urllib.request


def run_step(url, headers, concurrency, seconds):
    stop = time.monotonic() + seconds
    latencies, errors, lock = [], [0], threading.Lock()

    def worker():
        while time.monotonic() < stop:
            started = time.perf_counter()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as response:
                    response.read()
                    ok = 200 <= response.status < 300
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                ok = False
            elapsed = time.perf_counter() - started
            with lock:
                latencies.append(elapsed)
                if not ok:
                    errors[0] += 1

    threads = [threading.Thread(target=worker) for _ in range(concurrency)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    count = len(latencies)
    p95 = statistics.quantiles(latencies, n=20)[18] if count >= 20 else max(latencies, default=0)
    return {'concurrency': concurrency, 'requests': count, 'rps': round(count / seconds, 2),
            'p95_ms': round(p95 * 1000, 1), 'error_rate': round(errors[0] / count, 4) if count else 1.0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', required=True)
    parser.add_argument('--header', action='append', default=[], help='Name: value')
    parser.add_argument('--steps', default='1,2,4,8,16,32')
    parser.add_argument('--seconds', type=int, default=20)
    parser.add_argument('--p95-objective-ms', type=float, default=500)
    args = parser.parse_args()
    headers = dict(item.split(': ', 1) for item in args.header)
    results = []
    for concurrency in [int(value) for value in args.steps.split(',')]:
        result = run_step(args.url, headers, concurrency, args.seconds)
        results.append(result)
        print(json.dumps(result), flush=True)
        if result['error_rate'] >= 0.01 or result['p95_ms'] > args.p95_objective_ms * 2:
            break
    passing = [row for row in results if row['p95_ms'] <= args.p95_objective_ms and row['error_rate'] < 0.01]
    capacity = max(passing, key=lambda row: row['rps']) if passing else None
    print(json.dumps({'capacity_rps': capacity['rps'] if capacity else None, 'at_concurrency': capacity['concurrency'] if capacity else None,
                      'p95_objective_ms': args.p95_objective_ms, 'steps': len(results)}), flush=True)


if __name__ == '__main__':
    main()
