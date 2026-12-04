"""
DeskForecast load test.

Measures how fast the running app answers ticket submissions and ticket
list requests, first one at a time (normal load) and then with many
simultaneous users (peak load, e.g. the first week of a semester).

Uses only the Python standard library, so nothing extra to install.

Usage (with the app already running in another window):
    python scripts/load_test.py --email loadtest@test.edu --password yourpassword

The account must already exist (create a requester at /register).
Every submitted ticket is really saved, so run this against a local
test database, not shared data.

Results print as a Markdown table you can paste into docs/metrics.md.
"""

import argparse
import base64
import json
import statistics
import threading
import time
import urllib.error
import urllib.request

SAMPLE_TICKETS = [
    "I cant log into my account after the password reset",
    "The printer on the second floor is jammed",
    "My laptop screen is cracked",
    "Wifi keeps disconnecting in room 204",
    "Excel crashes every time I open a shared file",
    "Cannot access the SharePoint site for my team",
    "I got a suspicious email asking for my password",
    "Projector in the library will not turn on",
]


def make_request(base_url, auth_header, method, path, body=None):
    """Send one request. Returns (seconds, http_status, error_text)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base_url + path, data=data, method=method)
    req.add_header("Authorization", auth_header)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            resp.read()
            return time.perf_counter() - start, resp.status, ""
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors="replace")[:200]
        return time.perf_counter() - start, exc.code, text
    except Exception as exc:  # connection refused, timeout, etc.
        return time.perf_counter() - start, 0, str(exc)[:200]


def submit_ticket(base_url, auth_header, n):
    description = SAMPLE_TICKETS[n % len(SAMPLE_TICKETS)]
    return make_request(base_url, auth_header, "POST", "/api/tickets",
                        {"title": f"Load test {n}",
                         "description": description})


def list_tickets(base_url, auth_header, _n):
    return make_request(base_url, auth_header, "GET", "/api/tickets")


def run_round(action, base_url, auth_header, users, requests_per_user):
    """
    Start `users` threads at the same moment; each sends
    `requests_per_user` requests back to back.
    """
    results = []
    lock = threading.Lock()
    barrier = threading.Barrier(users)

    def worker(user_index):
        barrier.wait()  # everyone starts together
        for i in range(requests_per_user):
            outcome = action(base_url, auth_header,
                             user_index * requests_per_user + i)
            with lock:
                results.append(outcome)

    wall_start = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(u,))
               for u in range(users)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.perf_counter() - wall_start
    return results, wall


def summarize(label, users, results, wall):
    times_ms = sorted(r[0] * 1000 for r in results)
    ok = [r for r in results if 200 <= r[1] < 300]
    failed = [r for r in results if not 200 <= r[1] < 300]
    p95 = times_ms[max(0, int(len(times_ms) * 0.95) - 1)]
    return {
        "label": label,
        "users": users,
        "requests": len(results),
        "ok": len(ok),
        "failed": len(failed),
        "avg_ms": statistics.mean(times_ms),
        "p95_ms": p95,
        "max_ms": times_ms[-1],
        "per_sec": len(results) / wall if wall else 0,
        "errors": sorted({f"{r[1]}: {r[2]}" for r in failed}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--url", default="http://127.0.0.1:5000")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--levels", default="1,5,10,25,50",
                        help="comma-separated numbers of simultaneous users")
    parser.add_argument("--requests-per-user", type=int, default=10)
    args = parser.parse_args()

    token = base64.b64encode(
        f"{args.email}:{args.password}".encode()).decode()
    auth_header = f"Basic {token}"

    # Fail fast with a clear message if the app or account isn't ready.
    _, status, text = make_request(args.url, auth_header, "GET", "/api/me")
    if status != 200:
        raise SystemExit(f"Can't use the app at {args.url} with that "
                         f"account (status {status}): {text}\n"
                         "Is `python app.py` running, and does the "
                         "account exist?")

    levels = [int(x) for x in args.levels.split(",")]
    rows = []
    for action, name in ((submit_ticket, "Submit ticket (POST)"),
                         (list_tickets, "List tickets (GET)")):
        for users in levels:
            print(f"Running {name} with {users} simultaneous user(s)...")
            results, wall = run_round(action, args.url, auth_header,
                                      users, args.requests_per_user)
            rows.append(summarize(name, users, results, wall))

    print("\n## DeskForecast load test results\n")
    print(f"Server: {args.url} · {args.requests_per_user} requests per "
          f"user · run {time.strftime('%Y-%m-%d %H:%M')}\n")
    print("| Action | Simultaneous users | Requests | Succeeded | Failed "
          "| Avg (ms) | 95th pct (ms) | Max (ms) | Requests/sec |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['label']} | {r['users']} | {r['requests']} | {r['ok']} "
              f"| {r['failed']} | {r['avg_ms']:.0f} | {r['p95_ms']:.0f} "
              f"| {r['max_ms']:.0f} | {r['per_sec']:.1f} |")

    errors = [e for r in rows for e in r["errors"]]
    if errors:
        print("\nErrors seen (status: message):")
        for e in sorted(set(errors)):
            print(f"- {e}")
    else:
        print("\nNo failed requests.")


if __name__ == "__main__":
    main()
