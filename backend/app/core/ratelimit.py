"""Fixed-window rate limits stored in Redis."""

from app.core.errors import AppError
from app.core.redis import get_redis


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"


DEFAULT_MESSAGE = "Too many attempts. Please wait and try again."


def hit(key: str, *, limit: int, window_seconds: int, message: str = DEFAULT_MESSAGE) -> None:
    """Count one attempt for `key`; raise RateLimited once `limit` is passed within the window."""
    r = get_redis()
    full_key = f"rl:{key}"
    pipe = r.pipeline()
    pipe.incr(full_key)
    pipe.ttl(full_key)
    count, ttl = pipe.execute()
    if ttl == -1:  # new key (or one that lost its expiry)
        r.expire(full_key, window_seconds)
        ttl = window_seconds
    if count > limit:
        raise RateLimited(message, details={"retry_after": max(int(ttl), 1)})


def cooldown(key: str, seconds: int, message: str) -> None:
    """Allow an action at most once per `seconds` (e.g. resending a code)."""
    r = get_redis()
    if not r.set(f"cd:{key}", "1", nx=True, ex=seconds):
        remaining = r.ttl(f"cd:{key}")
        raise RateLimited(message, details={"retry_after": max(int(remaining), 1)})
