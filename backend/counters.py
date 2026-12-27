"""
Shared rate-limit counters: in memory by default, in Redis when REDIS_URL is set.

With several server processes (uvicorn workers) or after a redeploy, in-memory counters are per
process and start from zero. Redis keeps one set of counters for every process, so a visitor's
20 requests a minute are 20 across the whole app, not 20 per worker. Any Redis works; Upstash's
free tier is enough (use its rediss:// URL). Nothing is needed locally: without REDIS_URL the
in-memory store is used, exactly as before.

The interface is small on purpose:
  allow(key, limit, window) -> bool   at most `limit` hits per `window` seconds
  clear()                             forget the counts (tests)

Daily question counts and the site-wide free caps are not here: they are already in PostgreSQL
(plans.usage_tracking, one atomic statement per question), so they are shared by every worker and
survive redeploys without Redis.

Redis is never a single point of failure: if it can't be reached, the call is answered by a
per-process memory store and a warning is logged (at most once a minute).

Redis commands per call: one INCR, plus one EXPIRE the first time a key is seen in its window, so a
rate-limited request costs 1-2 commands. Upstash's free tier allows 500,000 commands a month, which
is roughly 8,000 rate-limited requests a day.
"""

import logging
import os
import threading
import time
from collections import deque
from typing import Protocol

logger = logging.getLogger(__name__)


class CounterStore(Protocol):
    def allow(self, key: str, limit: int, window: float) -> bool: ...
    def clear(self) -> None: ...


class MemoryStore:
    """Per-process counters (sliding window for allow()). Thread-safe."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float) -> bool:
        if limit <= 0:  # 0 turns the limit off
            return True
        now = self._clock()
        with self._lock:
            if len(self._hits) > 10000:  # forget visitors who have gone quiet
                self._hits = {k: q for k, q in self._hits.items() if q and q[-1] > now - window}
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()


class RedisStore:
    """Counters shared by every process through Redis (fixed windows), with a memory fallback."""

    def __init__(self, client, prefix: str = "cc:", clock=time.time):
        self._redis = client
        self._prefix = prefix
        self._clock = clock
        self._fallback = MemoryStore()
        self._warned_at = 0.0

    def _failed(self, exc: Exception) -> None:
        now = time.monotonic()
        if now - self._warned_at > 60:
            self._warned_at = now
            logger.warning("Redis unavailable, using per-process counters: %s", exc)

    def _incr(self, key: str, ttl: int) -> int:
        count = int(self._redis.incr(key))
        if count == 1:
            self._redis.expire(key, ttl)
        return count

    def allow(self, key: str, limit: int, window: float) -> bool:
        if limit <= 0:
            return True
        # Fixed window: at most `limit` hits per window slot (a burst at a slot boundary can reach 2x).
        slot = int(self._clock() // window)
        try:
            return self._incr(f"{self._prefix}rl:{key}:{slot}", int(window) + 1) <= limit
        except Exception as exc:  # any Redis or network error: never block visitors because of Redis
            self._failed(exc)
            return self._fallback.allow(key, limit, window)

    def clear(self) -> None:
        self._fallback.clear()

    def ping(self) -> bool:
        """True when Redis answers (for /health/deep)."""
        try:
            return bool(self._redis.ping())
        except Exception:
            return False


_store: CounterStore | None = None
_store_lock = threading.Lock()


def make_store(url: str | None = None) -> CounterStore:
    """RedisStore for a REDIS_URL (needs the redis package), else MemoryStore."""
    url = url if url is not None else os.getenv("REDIS_URL", "").strip()
    if not url:
        return MemoryStore()
    import redis  # only needed when REDIS_URL is set

    client = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=1, health_check_interval=30)
    return RedisStore(client, prefix=os.getenv("REDIS_PREFIX", "cc:"))


def get_store() -> CounterStore:
    """The process-wide store, made on first use."""
    global _store
    with _store_lock:
        if _store is None:
            _store = make_store()
            logger.info("Counters: %s", type(_store).__name__)
        return _store


def set_store(store: CounterStore | None) -> None:
    """Replace the process-wide store (tests)."""
    global _store
    with _store_lock:
        _store = store
