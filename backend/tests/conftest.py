import os

# Tests always use their own database and Redis db, never the dev data.
# Set before the app reads settings. Override with TEST_DATABASE_URL / TEST_REDIS_URL.
os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://flowpilot:flowpilot@localhost:5432/flowpilot_test"
)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
# Tests run a real HTTP server on 127.0.0.1 for the HTTP block to call.
os.environ["HTTP_ALLOW_PRIVATE_HOSTS"] = "true"

import re  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.redis import get_redis  # noqa: E402
from app.db.session import get_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.services import email  # noqa: E402
from app.worker.celery_app import celery_app  # noqa: E402

pytest_plugins = ["tests.engine_helpers"]

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def _database():
    """Build the test schema from the real migrations, once per test session."""
    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config("alembic.ini"), "head")
    celery_app.conf.task_always_eager = True
    yield


@pytest.fixture(autouse=True)
def _clean_state():
    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    get_redis().flushdb()
    email.outbox.clear()
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(), base_url="http://testserver")


def last_code() -> str:
    """The 6-digit code from the most recent verification email."""
    msg = next(m for m in reversed(email.outbox) if "verification code" in m.subject)
    return re.search(r"\b(\d{6})\b", msg.subject).group(1)


def signup(client: TestClient, email_addr: str = "priya@madrasthreads.in", name: str = "Priya Raman") -> dict:
    res = client.post("/api/v1/auth/signup", json={"name": name, "email": email_addr, "password": PASSWORD})
    assert res.status_code == 201, res.text
    return res.json()


def verified_user(client: TestClient, email_addr: str = "priya@madrasthreads.in", name: str = "Priya Raman") -> dict:
    signup(client, email_addr, name)
    res = client.post("/api/v1/auth/verify-email", json={"code": last_code()})
    assert res.status_code == 200, res.text
    return res.json()


def create_workspace(client: TestClient, name: str = "Madras Threads", plan: str = "business", **extra) -> dict:
    """New workspaces start on Starter; most tests aren't about limits, so they run on Business
    unless they ask for another plan (tests/test_plans.py)."""
    res = client.post("/api/v1/workspaces", json={"name": name, **extra})
    assert res.status_code == 201, res.text
    ws = res.json()
    if plan != "starter":
        import uuid

        from app.db.session import SessionLocal
        from app.models import Plan, Workspace

        with SessionLocal() as db:
            db.get(Workspace, uuid.UUID(ws["id"])).plan = Plan(plan)
            db.commit()
        ws["plan"] = plan
    return ws
