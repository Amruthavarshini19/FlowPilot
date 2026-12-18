import logging
from typing import Literal

from fastapi import APIRouter, Response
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
