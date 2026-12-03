#!/usr/bin/env python3
"""Baseline numbers of the backend (step B2). Standard library only, read-only calls.

Measures, one call after the other and then with several callers at once:

  login                  the token endpoint of the auth service (BCrypt)
  session check          GET /oauth2/user/session: what the backend asks the auth service for the
                         login token of EVERY request
  backend, public        GET /api/docs.json: the framework alone, no login needed
  backend, whoami        GET /whoami: needs a login and does nothing else
                         (= public + the cost of checking the login)
  backend, typical       POST /tasks/status: a route with some work of its own

The difference between "whoami" and "public" is what login checking costs per request.

    python3 tools/bench.py --auth-url https://host:8443/auth --daas-url https://host \\
        --user admin@design.local --scope admin --insecure [--calls 100] [--save bench.json]

The password is asked for (or DAAS_SMOKE_PASSWORD). `--selftest` checks the script itself.
"""

import argparse
import getpass
import json
import math
import os
import statistics
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import smoke  # noqa: E402  (same folder)


def percentile(values: list[float], pct: float) -> float:
    """The pct-th percentile (nearest rank) of a non-empty list"""
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(pct / 100 * len(ordered)) - 1))
    return ordered[rank]


def summary(name: str, times: list[float], seconds: float = 0.0) -> dict:
    """Milliseconds: median, 95th percentile, slowest, and calls per second when `seconds` is the
    wall time of calls that ran at the same time"""
    ms = [t * 1000 for t in times]
    result = {
        "name": name,
        "calls": len(ms),
        "median_ms": round(statistics.median(ms), 2),
        "p95_ms": round(percentile(ms, 95), 2),
        "max_ms": round(max(ms), 2),
    }
    if seconds:
        result["per_second"] = round(len(ms) / seconds, 1)
    return result


def timed(call, count: int, warmup: int = 3) -> list[float]:
    for _ in range(warmup):
        call()
    times = []
    for _ in range(count):
        started = time.perf_counter()
        call()
        times.append(time.perf_counter() - started)
    return times


def concurrent(call, callers: int, each: int) -> tuple[list[float], float]:
    """`callers` threads call `each` times; returns every call's time and the wall time"""
    times: list[float] = []
    lock = threading.Lock()

    def work():
        mine = []
        for _ in range(each):
            started = time.perf_counter()
            call()
            mine.append(time.perf_counter() - started)
        with lock:
            times.extend(mine)

    threads = [threading.Thread(target=work) for _ in range(callers)]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return times, time.perf_counter() - started


def run(args) -> int:
    client = smoke.Client(args.auth_url, args.daas_url, args.cafile, args.insecure, args.timeout)
    results = []

    def get(url, authorized):
        headers = {"Authorization": client.token} if authorized else {}
        status, _, _ = client._send(urllib.request.Request(url, headers=headers))
        if status != 200:
            raise SystemExit(f"{url} answered {status}")

    def session_check():
        get(f"{args.auth_url}/oauth2/user/session", True)

    def public():
        get(f"{args.daas_url}/api/docs.json", False)

    def whoami():
        get(f"{args.daas_url}/whoami", True)

    def typical():
        client.daas("/tasks/status")

    password = args.password or getpass.getpass("Password: ")
    started = time.perf_counter()
    client.login(args.user, password, args.client_id, args.scope)
    results.append(summary("login (token endpoint)", [time.perf_counter() - started]))

    for name, call in (
        ("session check (auth service, per request)", session_check),
        ("backend, public route", public),
        ("backend, whoami (login check only)", whoami),
        ("backend, typical route (/tasks/status)", typical),
    ):
        results.append(summary(name, timed(call, args.calls)))
    for name, call in (
        ("backend, public route", public),
        ("backend, whoami (login check only)", whoami),
        ("session check", session_check),
    ):
        times, wall = concurrent(call, args.callers, max(1, args.calls // args.callers))
        results.append(summary(f"{name}, {args.callers} callers at once", times, wall))

    print(f"{'what (times in ms)':<56}{'calls':>6}{'median':>9}{'p95':>9}{'max':>9}{'per s':>8}")
    for row in results:
        print(
            f"{row['name']:<56}{row['calls']:>6}{row['median_ms']:>9.1f}{row['p95_ms']:>9.1f}"
            f"{row['max_ms']:>9.1f}{row.get('per_second', ''):>8}"
        )
    if args.save:
        with open(args.save, "w", encoding="utf-8") as stream:
            json.dump(results, stream, indent=2)
        print(f"saved: {args.save}")
    return 0


def selftest() -> int:
    ok = percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5 and percentile([7], 95) == 7
    row = summary("x", [0.001, 0.002, 0.003])
    ok = ok and row["median_ms"] == 2.0 and row["max_ms"] == 3.0 and "per_second" not in row
    ok = ok and summary("x", [0.001] * 10, 2.0)["per_second"] == 5.0
    server = smoke.fake_server("ok-baseimage")
    base = f"http://127.0.0.1:{server.server_port}"
    args = argparse.Namespace(
        auth_url=f"{base}/auth", daas_url=base, user="u", password="secret",
        client_id="test-client", scope="user", cafile=None, insecure=False, timeout=10,
        calls=8, callers=2, save="",
    )
    ok = run(args) == 0 and ok
    server.shutdown()
    print("SELFTEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--auth-url")
    ap.add_argument("--daas-url")
    ap.add_argument("--user")
    ap.add_argument("--password", default=os.environ.get("DAAS_SMOKE_PASSWORD", ""))
    ap.add_argument("--client-id", default="test-client")
    ap.add_argument("--scope", default="user", choices=["user", "admin"])
    ap.add_argument("--cafile")
    ap.add_argument("--insecure", action="store_true")
    ap.add_argument("--timeout", type=int, default=30)
    ap.add_argument("--calls", type=int, default=100, help="calls per measurement")
    ap.add_argument("--callers", type=int, default=8, help="callers at once for the second part")
    ap.add_argument("--save", default="", help="write the numbers as JSON to this file")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not (args.auth_url and args.daas_url and args.user):
        ap.error("--auth-url, --daas-url and --user are needed")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
