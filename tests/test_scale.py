"""
Tests for running several workers: shared rate-limit counters (backend/counters.py), the database pool cap
(backend/database.py), the worker count (backend/serve.py) and the free AI budget setting (backend/plans.py).

No Redis or network: a small fake client stands in for redis-py.
"""

import importlib
import threading
import time

import psycopg2
import pytest

import counters
import database
import main
import plans
import serve


class FakeRedis:
    """The redis-py calls RedisStore uses, shared between 'processes' like a real server."""

    def __init__(self):
        self.data: dict[str, int] = {}
        self.ttl: dict[str, int] = {}
        self.calls = 0
        self.down = False

    def _check(self):
        self.calls += 1
        if self.down:
            raise ConnectionError("redis down")

    def incr(self, key):
        self._check()
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    def expire(self, key, seconds):
        self._check()
        self.ttl[key] = seconds
        return True


def test_memory_store_sliding_window():
    now = [0.0]
    store = counters.MemoryStore(clock=lambda: now[0])
    assert store.allow("k", 2, 60) and store.allow("k", 2, 60)
    assert not store.allow("k", 2, 60)
    now[0] = 61
    assert store.allow("k", 2, 60)
    assert store.allow("other", 2, 60)
    assert store.allow("k", 0, 60)  # 0 = off


def test_redis_store_is_shared_between_workers():
    redis = FakeRedis()
    now = [1000.0]
    worker_a = counters.RedisStore(redis, clock=lambda: now[0])
    worker_b = counters.RedisStore(redis, clock=lambda: now[0])
    assert worker_a.allow("ask:1.2.3.4", 3, 60)
    assert worker_b.allow("ask:1.2.3.4", 3, 60)
    assert worker_a.allow("ask:1.2.3.4", 3, 60)
    assert not worker_b.allow("ask:1.2.3.4", 3, 60)  # the 4th request, whichever worker gets it
    assert all(ttl == 61 for ttl in redis.ttl.values())  # keys expire on their own
    now[0] += 60  # next window
    assert worker_b.allow("ask:1.2.3.4", 3, 60)


def test_redis_store_costs_one_or_two_commands_per_request():
    redis = FakeRedis()
    store = counters.RedisStore(redis, clock=lambda: 0.0)
    store.allow("k", 10, 60)
    assert redis.calls == 2  # INCR + EXPIRE for a new key
    store.allow("k", 10, 60)
    assert redis.calls == 3  # INCR only


def test_redis_outage_falls_back_to_memory_and_never_blocks():
    redis = FakeRedis()
    redis.down = True
    store = counters.RedisStore(redis, clock=lambda: 0.0)
    assert store.allow("k", 2, 60) and store.allow("k", 2, 60)
    assert not store.allow("k", 2, 60)  # the per-process fallback still limits


def test_make_store_uses_memory_without_redis_url(monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert isinstance(counters.make_store(), counters.MemoryStore)
    assert isinstance(counters.make_store(""), counters.MemoryStore)


def test_app_rate_limiter_uses_the_shared_store(monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(counters, "_store", counters.RedisStore(redis, clock=lambda: 0.0))
    limiter = main.RateLimiter(2)
    assert limiter.allow("ask:ip") and limiter.allow("ask:ip")
    assert not limiter.allow("ask:ip")
    assert any(key.startswith("cc:rl:w60:ask:ip") for key in redis.data)


# ---------- Database pool cap ----------

class FakeConn:
    closed = False

    def rollback(self):
        pass

    def reset(self):
        pass

    def close(self):
        self.closed = True


def test_pool_caps_open_connections_and_waits(monkeypatch):
    monkeypatch.setattr(database, "_connect", FakeConn)
    pool = database._Pool(size=2, max_open=2, timeout=0.2)
    got = []
    first = []

    def hold():
        conn, ticket = pool.take()
        got.append(conn)
        time.sleep(0.3)
        pool.give_back(conn, ticket)

    threads = [threading.Thread(target=hold) for _ in range(2)]
    for t in threads:
        t.start()
    time.sleep(0.05)
    with pytest.raises(database.PoolExhausted):
        pool.take()  # both connections busy for longer than the timeout
    for t in threads:
        t.join()
    conn, ticket = pool.take()  # free again
    first.append(conn)
    pool.give_back(conn, ticket)
    assert isinstance(database.PoolExhausted("x"), psycopg2.OperationalError)  # handled like other DB errors


def test_pool_lets_a_thread_nest_connections_without_waiting_on_itself(monkeypatch):
    monkeypatch.setattr(database, "_connect", FakeConn)
    pool = database._Pool(size=1, max_open=1, timeout=0.1)
    outer = pool.take()
    inner = pool.take()  # the same thread already holds one: no deadlock
    pool.give_back(*inner)
    pool.give_back(*outer)
    again = pool.take()  # the permit came back
    pool.give_back(*again)
    assert pool._held == {}


def test_pool_without_cap(monkeypatch):
    monkeypatch.setattr(database, "_connect", FakeConn)
    pool = database._Pool(size=1, max_open=0)
    tickets = [pool.take() for _ in range(5)]
    assert all(ticket is None for _, ticket in tickets)


def test_startup_lock_is_a_no_op_on_duckdb(duck_db):
    with database.startup_lock():
        pass


# ---------- Workers ----------

def test_default_workers_follow_memory():
    gb = 1024 ** 3
    assert serve.default_workers(2 * gb) == 3       # Render Standard
    assert serve.default_workers(512 * 1024 ** 2) == 1  # Render Starter
    assert serve.default_workers(8 * gb) == serve.MAX_WORKERS
    assert serve.default_workers(None) == 1


def test_worker_count_env_and_cgroup(tmp_path):
    limit = tmp_path / "memory.max"
    limit.write_text(str(2 * 1024 ** 3))
    assert serve.worker_count({}, files=(str(limit),)) == 3
    assert serve.worker_count({"WEB_CONCURRENCY": "2"}, files=(str(limit),)) == 2
    limit.write_text("max")
    assert serve.worker_count({}, files=(str(limit),)) == 1
    assert serve.worker_count({}, files=(str(tmp_path / "missing"),)) == 1


# ---------- Free AI budget ----------

def test_free_cap_has_a_launch_default_and_env_override(monkeypatch):
    try:
        monkeypatch.delenv("FREE_QUESTIONS_DAILY_CAP", raising=False)
        assert importlib.reload(plans).FREE_QUESTIONS_DAILY_CAP == plans.LAUNCH_FREE_QUESTIONS_DAILY_CAP == 100
        monkeypatch.setenv("FREE_QUESTIONS_DAILY_CAP", "250")
        assert importlib.reload(plans).FREE_QUESTIONS_DAILY_CAP == 250
        monkeypatch.setenv("FREE_QUESTIONS_DAILY_CAP", "0")
        assert importlib.reload(plans).FREE_QUESTIONS_DAILY_CAP == 0  # no cap
    finally:
        monkeypatch.setenv("FREE_QUESTIONS_DAILY_CAP", "0")
        importlib.reload(plans)
