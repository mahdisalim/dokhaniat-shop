"""Small fixed-window rate limiter (Redis, with in-process fallback).

Keys are per IP and per identifier. Limits can be tuned with env vars
RL_<RULE>_<SCOPE>=<count>/<seconds>, e.g. RL_LOGIN_IP=20/900.
"""
from __future__ import annotations

import hashlib
import logging
import math
import os
import threading
import time

from fastapi import HTTPException, Request

log = logging.getLogger("isense.ratelimit")

# rule -> scope -> (limit, window_seconds)
DEFAULTS: dict[str, dict[str, tuple[int, int]]] = {
    "login": {"ip": (20, 900), "id": (5, 900)},          # id counts failed attempts only
    "register": {"ip": (10, 3600), "id": (5, 3600)},
    "otp_send": {"ip": (10, 3600), "id": (5, 3600)},     # every endpoint that sends a code
    "otp_send_day": {"ip": (30, 86400), "global": (500, 86400)},  # #4 daily caps (cost / SMS bombing)
    "otp_verify": {"ip": (30, 900), "id": (10, 900)},    # verify / reset with a code
    "password_change": {"user": (10, 900)},
    "consult": {"ip": (10, 3600), "user": (5, 3600)},   # orders: POST /consultations
    "ticket": {"ip": (10, 3600), "user": (5, 3600)},    # orders: POST /tickets
    "guest_cart": {"ip": (60, 3600)},                     # orders: new guest carts only
}

MSG_429 = "تعداد تلاش‌ها بیش از حد است. لطفاً {minutes} دقیقه دیگر دوباره تلاش کنید."


def _limit_for(rule: str, scope: str) -> tuple[int, int] | None:
    env = os.environ.get(f"RL_{rule.upper()}_{scope.upper()}")
    if env:
        try:
            a, b = env.split("/", 1)
            return int(a), int(b)
        except ValueError:
            log.warning("bad rate limit env for %s/%s", rule, scope)
    return DEFAULTS.get(rule, {}).get(scope)


class _MemoryStore:
    def __init__(self):
        self._d: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def incr(self, key: str, window: int) -> tuple[int, int]:
        now = time.time()
        with self._lock:
            n, exp = self._d.get(key, (0, now + window))
            if exp <= now:
                n, exp = 0, now + window
            n += 1
            self._d[key] = (n, exp)
            return n, max(1, int(exp - now))

    def get(self, key: str) -> tuple[int, int]:
        now = time.time()
        with self._lock:
            n, exp = self._d.get(key, (0, now))
            if exp <= now:
                return 0, 0
            return n, max(1, int(exp - now))

    def delete(self, key: str) -> None:
        with self._lock:
            self._d.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


class _RedisStore:
    def __init__(self, url: str):
        import redis  # type: ignore

        self.r = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)

    def incr(self, key: str, window: int) -> tuple[int, int]:
        pipe = self.r.pipeline()
        pipe.incr(key)
        pipe.expire(key, window, nx=True)
        pipe.ttl(key)
        n, _, ttl = pipe.execute()
        return int(n), max(1, int(ttl if ttl and ttl > 0 else window))

    def get(self, key: str) -> tuple[int, int]:
        pipe = self.r.pipeline()
        pipe.get(key)
        pipe.ttl(key)
        v, ttl = pipe.execute()
        return (int(v) if v else 0), max(0, int(ttl or 0))

    def delete(self, key: str) -> None:
        self.r.delete(key)


_store = None
_memory = _MemoryStore()


def store():
    global _store
    if _store is None:
        url = os.environ.get("REDIS_URL", "")
        if not url or url.startswith("memory"):
            _store = _memory
        else:
            try:
                s = _RedisStore(url)
                s.r.ping()
                _store = s
            except Exception:
                log.warning("rate limiter: redis unavailable, using in-process store")
                return _memory  # retry redis on next call
    return _store


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        log.exception("rate limiter backend error; failing open for this call")
        return None


import contextvars

_ip_var: contextvars.ContextVar[str] = contextvars.ContextVar("isense_client_ip", default="")


def install_ip_context(app) -> None:
    """Remember the caller IP for helpers that have no Request (orders guest cart)."""

    @app.middleware("http")
    async def _remember_ip(request: Request, call_next):
        tok = _ip_var.set(client_ip(request))
        try:
            return await call_next(request)
        finally:
            _ip_var.reset(tok)


def current_ip() -> str:
    return _ip_var.get() or "unknown"


def client_ip(request: Request) -> str:
    # The shop gateway overwrites X-Real-IP with the real client address.
    ip = (request.headers.get("x-real-ip") or "").strip()
    if not ip and request.client:
        ip = request.client.host or ""
    return ip[:64] or "unknown"


def _key(rule: str, scope: str, value: str) -> str:
    digest = hashlib.sha256(value.strip().lower().encode()).hexdigest()[:32]
    return f"rl:{rule}:{scope}:{digest}"


def too_many(retry_after: int) -> HTTPException:
    minutes = max(1, math.ceil(retry_after / 60))
    msg = MSG_429.format(minutes=minutes)
    return HTTPException(
        status_code=429,
        detail={"message_fa": msg, "message": msg, "code": "rate_limited", "retry_after": retry_after},
        headers={"Retry-After": str(retry_after)},
    )


def hit(rule: str, scope: str, value: str) -> None:
    """Count one event; raise 429 if the window is over the limit."""
    lim = _limit_for(rule, scope)
    if not lim or not value:
        return
    limit, window = lim
    res = _safe(store().incr, _key(rule, scope, value), window)
    if res and res[0] > limit:
        raise too_many(res[1])


def check(rule: str, scope: str, value: str) -> None:
    """Raise 429 if already at/over the limit (without counting)."""
    lim = _limit_for(rule, scope)
    if not lim or not value:
        return
    limit, _ = lim
    res = _safe(store().get, _key(rule, scope, value))
    if res and res[0] >= limit:
        raise too_many(res[1] or 60)


def count(rule: str, scope: str, value: str) -> None:
    lim = _limit_for(rule, scope)
    if not lim or not value:
        return
    _safe(store().incr, _key(rule, scope, value), lim[1])


def reset(rule: str, scope: str, value: str) -> None:
    if value:
        _safe(store().delete, _key(rule, scope, value))
