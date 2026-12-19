"""Error tracking for FlowPilot itself (research doc §5 "Observability of FlowPilot itself").

Unhandled API errors and crashed blocks are counted and the latest ones kept in Redis, so the operator sees
platform problems at /api/v1/health/metrics before users report them.
"""

import json
import time

from app.core.redis import get_redis

RECENT_KEY = "metrics:errors:recent"
KEEP = 50


def record_error(source: str, where: str, exc: BaseException) -> None:
    try:
        r = get_redis()
        pipe = r.pipeline()
        pipe.hincrby("metrics:errors:total", source, 1)
        pipe.lpush(RECENT_KEY, json.dumps({"at": time.time(), "source": source, "where": where[:200],
                                           "error": exc.__class__.__name__, "message": str(exc)[:300]}))  # fmt: skip
        pipe.ltrim(RECENT_KEY, 0, KEEP - 1)
        pipe.execute()
    except Exception:  # noqa: BLE001,S110 - tracking must never cause a second failure
        pass


def errors() -> dict:
    r = get_redis()
    totals = {k: int(v) for k, v in (r.hgetall("metrics:errors:total") or {}).items()}
    recent = [json.loads(x) for x in r.lrange(RECENT_KEY, 0, 9)]
    return {"totals": totals, "recent": recent}
