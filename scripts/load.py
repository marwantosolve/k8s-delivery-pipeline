#!/usr/bin/env python3
"""Send mixed traffic at the API so the dashboard has something to show.

Standard library only, so it runs anywhere python runs:

    python scripts/load.py --url http://127.0.0.1:8000 --token change-me-demo-token --duration 60 --workers 4
"""
from __future__ import annotations

import argparse
import json
import random
import threading
import time
import urllib.error
import urllib.request
from collections import Counter

RESULTS: Counter = Counter()
LOCK = threading.Lock()


def call(url: str, method: str = "GET", body: dict | None = None, token: str | None = None) -> int:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("X-API-Token", token)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return 0


def worker(base: str, token: str, stop_at: float) -> None:
    while time.time() < stop_at:
        choice = random.random()
        if choice < 0.45:
            status = call(f"{base}/health")
            name = "GET /health"
        elif choice < 0.60:
            status = call(f"{base}/api/tasks")
            name = "GET /api/tasks"
        elif choice < 0.75:
            status = call(f"{base}/api/tasks", "POST", {"title": f"load test {random.randint(1, 9999)}"}, token)
            name = "POST /api/tasks (valid)"
        elif choice < 0.83:
            status = call(f"{base}/api/tasks", "POST", {"title": "no token"})
            name = "POST /api/tasks (no token)"
        elif choice < 0.91:
            status = call(f"{base}/api/tasks", "POST", {"title": ""}, token)
            name = "POST /api/tasks (bad body)"
        else:
            status = call(f"{base}/api/tasks/missing-{random.randint(1, 99)}")
            name = "GET /api/tasks/{id} (missing)"
        with LOCK:
            RESULTS[f"{name} -> {status}"] += 1
        time.sleep(random.uniform(0.01, 0.08))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--token", default="change-me-demo-token")
    parser.add_argument("--duration", type=int, default=60, help="seconds")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    stop_at = time.time() + args.duration
    threads = [threading.Thread(target=worker, args=(args.url, args.token, stop_at)) for _ in range(args.workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    total = sum(RESULTS.values())
    print(f"{total} requests in {args.duration}s ({total / max(args.duration, 1):.1f}/s)")
    for key in sorted(RESULTS):
        print(f"  {key}: {RESULTS[key]}")


if __name__ == "__main__":
    main()
