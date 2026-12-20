"""Small key-value cache with TTLs.

In memory by default (fine for one gunicorn worker). Set REDIS_URL (for example a
free Upstash Redis) to share the cache and the daily AI budget across restarts.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import OrderedDict
from typing import Any

log = logging.getLogger(__name__)


class MemoryCache:
    def __init__(self, max_items: int = 2000):
        self._data: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._lock = threading.Lock()
        self.max_items = max_items

    def get(self, key: str) -> Any | None:
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            expires, value = item
            if expires < time.time():
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return json.loads(value)

    def set(self, key: str, value: Any, ttl: int) -> None:
        with self._lock:
            self._data[key] = (time.time() + ttl, json.dumps(value))
            self._data.move_to_end(key)
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)

    def incr(self, key: str, ttl: int) -> int:
        with self._lock:
            expires, value = self._data.get(key, (0, "0"))
            count = (int(value) if expires >= time.time() else 0) + 1
            self._data[key] = (expires if expires >= time.time() else time.time() + ttl, str(count))
            return count

    def peek_count(self, key: str) -> int:
        value = self.get(key)
        return int(value) if value else 0


class RedisCache:
    def __init__(self, url: str):
        import redis  # only needed when REDIS_URL is set

        self._r = redis.Redis.from_url(url, socket_timeout=2, decode_responses=True)
        self._r.ping()

    def get(self, key: str) -> Any | None:
        try:
            value = self._r.get(key)
            return json.loads(value) if value else None
        except Exception as e:  # cache problems must never break a request
            log.warning("redis get failed: %s", e)
            return None

    def set(self, key: str, value: Any, ttl: int) -> None:
        try:
            self._r.set(key, json.dumps(value), ex=ttl)
        except Exception as e:
            log.warning("redis set failed: %s", e)

    def incr(self, key: str, ttl: int) -> int:
        try:
            pipe = self._r.pipeline()
            pipe.incr(key)
            pipe.expire(key, ttl, nx=True)
            return int(pipe.execute()[0])
        except Exception as e:
            log.warning("redis incr failed: %s", e)
            return 0

    def peek_count(self, key: str) -> int:
        try:
            return int(self._r.get(key) or 0)
        except Exception:
            return 0


def make_cache(redis_url: str | None):
    if redis_url:
        try:
            cache = RedisCache(redis_url)
            log.info("using Redis cache")
            return cache
        except Exception as e:
            log.warning("Redis unavailable (%s); falling back to memory cache", e)
    return MemoryCache()
