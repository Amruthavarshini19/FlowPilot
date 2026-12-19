import logging
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import get_settings
from app.core.redis import get_redis
from app.db.session import get_engine

log = logging.getLogger(__name__)
router = APIRouter(tags=["system"])

Check = Literal["ok", "error"]


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    checks: dict[str, Check]


def _check_database() -> Check:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        log.warning("Health check: database unreachable", exc_info=True)
        return "error"


def _check_redis() -> Check:
    try:
        get_redis().ping()
        return "ok"
    except Exception:
        log.warning("Health check: redis unreachable", exc_info=True)
        return "error"


@router.get("/health", response_model=Health)
def health(response: Response) -> Health:
    """Liveness plus dependency checks. Returns 503 when a dependency is down."""
    checks = {"database": _check_database(), "redis": _check_redis()}
    ok = all(v == "ok" for v in checks.values())
    if not ok:
        response.status_code = 503
    return Health(status="ok" if ok else "degraded", version=get_settings().version, checks=checks)


def _metrics() -> dict:
    """Queue depth, run throughput and failure rate, durations and AI health over the last hour."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import case, func, select

    from app.core.observe import errors
    from app.db.session import SessionLocal
    from app.models import AiCall, Run, RunStatus

    since = datetime.now(UTC) - timedelta(hours=1)
    r = get_redis()
    with SessionLocal() as db:
        by_status = dict(db.execute(select(Run.status, func.count()).where(Run.created_at >= since)
                                    .group_by(Run.status)).all())  # fmt: skip
        in_flight = dict(db.execute(select(Run.status, func.count()).where(Run.status.in_(
            [RunStatus.queued, RunStatus.running, RunStatus.retrying, RunStatus.waiting])).group_by(Run.status)).all())  # fmt: skip
        oldest_queued = db.scalar(select(func.min(Run.created_at)).where(Run.status == RunStatus.queued))
        secs = func.extract("epoch", Run.finished_at - Run.started_at)
        p50, p95 = db.execute(select(func.percentile_cont(0.5).within_group(secs),
                                     func.percentile_cont(0.95).within_group(secs))
                              .where(Run.finished_at >= since, Run.started_at.is_not(None))).one()  # fmt: skip
        ai = db.execute(select(func.count(), func.sum(case((AiCall.status == "ok", 1), else_=0)),
                               func.percentile_cont(0.95).within_group(AiCall.latency_ms))
                        .where(AiCall.created_at >= since)).one()  # fmt: skip
    finished = sum(v for k, v in by_status.items() if k in (RunStatus.succeeded, RunStatus.failed, RunStatus.unknown))
    failed = by_status.get(RunStatus.failed, 0) + by_status.get(RunStatus.unknown, 0)
    return {
        "queue_depth": r.llen("celery"),
        "runs_last_hour": {k.value: v for k, v in by_status.items()},
        "runs_in_flight": {k.value: v for k, v in in_flight.items()},
        "oldest_queued_seconds": round((datetime.now(UTC) - oldest_queued).total_seconds(), 1) if oldest_queued else 0,
        "failure_rate_last_hour": round(failed / finished, 4) if finished else 0.0,
        "run_seconds_p50": round(float(p50), 3) if p50 is not None else None,
        "run_seconds_p95": round(float(p95), 3) if p95 is not None else None,
        "ai_calls_last_hour": int(ai[0] or 0),
        "ai_ok_last_hour": int(ai[1] or 0),
        "ai_latency_ms_p95": round(float(ai[2]), 1) if ai[2] is not None else None,
        "errors": errors(),
    }


def _prometheus(m: dict) -> str:
    lines = [
        "# HELP flowpilot_queue_depth Jobs waiting in the worker queue.",
        "# TYPE flowpilot_queue_depth gauge",
        f"flowpilot_queue_depth {m['queue_depth']}",
        "# TYPE flowpilot_oldest_queued_seconds gauge",
        f"flowpilot_oldest_queued_seconds {m['oldest_queued_seconds']}",
        "# TYPE flowpilot_failure_rate_last_hour gauge",
        f"flowpilot_failure_rate_last_hour {m['failure_rate_last_hour']}",
        "# TYPE flowpilot_runs_last_hour gauge",
    ]
    lines += [f'flowpilot_runs_last_hour{{status="{k}"}} {v}' for k, v in m["runs_last_hour"].items()]
    lines.append("# TYPE flowpilot_runs_in_flight gauge")
    lines += [f'flowpilot_runs_in_flight{{status="{k}"}} {v}' for k, v in m["runs_in_flight"].items()]
    for key in ("run_seconds_p50", "run_seconds_p95", "ai_latency_ms_p95"):
        if m[key] is not None:
            lines += [f"# TYPE flowpilot_{key} gauge", f"flowpilot_{key} {m[key]}"]
    lines += ["# TYPE flowpilot_ai_calls_last_hour gauge", f"flowpilot_ai_calls_last_hour {m['ai_calls_last_hour']}",
              "# TYPE flowpilot_errors_total counter"]  # fmt: skip
    lines += [f'flowpilot_errors_total{{source="{k}"}} {v}' for k, v in m["errors"]["totals"].items()]
    return "\n".join(lines) + "\n"


@router.get("/health/metrics")
def metrics(request: Request, format: str = "json"):
    """Platform metrics for whoever runs FlowPilot. Needs METRICS_TOKEN as a Bearer token when one is set;
    without one it's only served in development."""
    import hmac

    from fastapi.responses import JSONResponse, PlainTextResponse

    from app.core.errors import AppError

    s = get_settings()
    token = s.metrics_token.get_secret_value() if s.metrics_token else ""
    given = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if token:
        if not hmac.compare_digest(token, given):
            raise AppError("A metrics token is required.", code="unauthorized", status_code=401)
    elif s.is_production:
        raise AppError("Set METRICS_TOKEN to read platform metrics.", code="forbidden", status_code=403)
    m = _metrics()
    if format == "prometheus":
        return PlainTextResponse(_prometheus(m), media_type="text/plain; version=0.0.4")
    return JSONResponse(m)
