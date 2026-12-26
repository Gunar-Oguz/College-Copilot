"""
Load test: 1,000 simulated users, at most 50 at a time, against a running CollegeCopilot server.

Each simulated user visits like a real one: the home page and chat page, the subscription/limits call,
a school search, two school profiles (API and page), a compare, one question to /ask, and (6 in 10 users,
signed in) their profile, a reach/match/safety school list and a saved school. Every user has its own
IP address (sent in the header named by --ip-header, which the server must trust through
CLIENT_IP_HEADER) and, when signed in, its own sign-in token for tests/load/fake_supabase.py.

The AI must be off: run the server with tests/load/qa_server.py, which replaces the Claude calls with a
canned answer, so a run costs nothing. See tests/load/README.md.

    python tests/load/load_test.py --users 1000 --concurrency 50 --base http://127.0.0.1:8000
"""

import argparse
import asyncio
import json
import random
import statistics
import time
from collections import defaultdict

import httpx

SCHOOLS = [110662, 110635, 166027, 166683, 243744, 123961, 236948, 240444, 190150, 130794, 199120, 228778,
           145637, 170976, 204796, 134130, 139959, 215062, 186131, 221999]
SEARCHES = ["ucla", "stanford", "texas", "michigan", "state university", "college of", "boston", "berkeley"]
QUESTIONS = ["What's the acceptance rate at UCLA?", "Cheapest public schools in Ohio",
             "Compare MIT and Stanford graduation rates", "Best value colleges for nursing in Texas"]


def pct(values, p):
    if not values:
        return None
    values = sorted(values)
    k = max(0, min(len(values) - 1, round(p / 100 * len(values) + 0.5) - 1))
    return values[k]


class Stats:
    def __init__(self):
        self.lat = defaultdict(list)
        self.errors = defaultdict(int)
        self.codes = defaultdict(lambda: defaultdict(int))

    def add(self, name, ms, status, ok):
        self.lat[name].append(ms)
        self.codes[name][status] += 1
        if not ok:
            self.errors[name] += 1


async def call(client, stats, name, method, url, expect=(200,), **kw):
    started = time.perf_counter()
    try:
        r = await client.request(method, url, **kw)
        status = r.status_code
    except httpx.HTTPError as e:
        status = type(e).__name__
    ms = (time.perf_counter() - started) * 1000
    stats.add(name, ms, status, status in expect)
    return status


async def user_session(i, client, stats, signed_in_share, ask):
    ip = f"10.{(i >> 16) & 255}.{(i >> 8) & 255}.{i & 255}"
    headers = {ARGS.ip_header: ip}
    signed_in = random.random() < signed_in_share
    auth = {**headers, "Authorization": f"Bearer qa-18_plus-load-{i}"} if signed_in else headers
    a, b = random.sample(SCHOOLS, 2)
    await call(client, stats, "page /", "GET", "/", headers=headers)
    await call(client, stats, "page /chat", "GET", "/chat", headers=headers)
    await call(client, stats, "GET /api/subscription", "GET", "/api/subscription", headers=auth)
    await call(client, stats, "GET /api/schools/search", "GET", "/api/schools/search",
               params={"q": random.choice(SEARCHES)}, headers=headers)
    await call(client, stats, "GET /api/school/{id}", "GET", f"/api/school/{a}", expect=(200, 404), headers=auth)
    await call(client, stats, "page /school/{id}", "GET", f"/school/{b}", expect=(200, 404), headers=headers)
    await call(client, stats, "GET /api/compare", "GET", "/api/compare", params={"ids": f"{a},{b}"},
               expect=(200, 404), headers=headers)
    if ask:
        await call(client, stats, "POST /ask (AI mocked)", "POST", "/ask",
                   json={"question": random.choice(QUESTIONS)}, headers=auth)
    if signed_in:
        await call(client, stats, "GET /me/profile", "GET", "/me/profile", headers=auth)
        body = {"sat": random.randint(1000, 1550), "home_zip": random.choice(["94720", "90024", "78701"]),
                "max_distance_miles": random.choice([None, 300, 1000]), "budget": random.choice([None, 25000])}
        await call(client, stats, "POST /me/school-list", "POST", "/me/school-list",
                   json={k: v for k, v in body.items() if v is not None}, headers=auth)
        await call(client, stats, "PUT /me/favorites/{id}", "PUT", f"/me/favorites/{a}", headers=auth)
    await call(client, stats, "page /lists", "GET", "/lists", headers=headers)


async def main():
    stats = Stats()
    sem = asyncio.Semaphore(ARGS.concurrency)
    limits = httpx.Limits(max_connections=ARGS.concurrency, max_keepalive_connections=ARGS.concurrency)
    async with httpx.AsyncClient(base_url=ARGS.base, timeout=60, limits=limits) as client:
        async def one(i):
            async with sem:
                await user_session(i, client, stats, ARGS.signed_in, not ARGS.no_ask)

        started = time.perf_counter()
        await asyncio.gather(*(one(i) for i in range(ARGS.users)))
        wall = time.perf_counter() - started

    total = sum(len(v) for v in stats.lat.values())
    errors = sum(stats.errors.values())
    every = [ms for v in stats.lat.values() for ms in v]
    report = {"users": ARGS.users, "concurrency": ARGS.concurrency, "requests": total, "seconds": round(wall, 1),
              "requests_per_second": round(total / wall, 1), "error_rate": round(errors / total, 4),
              "p50_ms": round(pct(every, 50)), "p95_ms": round(pct(every, 95)), "p99_ms": round(pct(every, 99)),
              "endpoints": {}}
    for name in sorted(stats.lat, key=lambda n: -pct(stats.lat[n], 95)):
        v = stats.lat[name]
        report["endpoints"][name] = {"n": len(v), "p50_ms": round(pct(v, 50)), "p95_ms": round(pct(v, 95)),
                                     "mean_ms": round(statistics.mean(v)), "errors": stats.errors[name],
                                     "status": dict(stats.codes[name])}
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--users", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--signed-in", type=float, default=0.6, help="share of users who are signed in")
    parser.add_argument("--ip-header", default="x-qa-ip", help="must match the server's CLIENT_IP_HEADER")
    parser.add_argument("--no-ask", action="store_true", help="skip /ask")
    parser.add_argument("--seed", type=int, default=1)
    ARGS = parser.parse_args()
    random.seed(ARGS.seed)
    asyncio.run(main())
