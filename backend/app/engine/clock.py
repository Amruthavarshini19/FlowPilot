from datetime import UTC, datetime


def now() -> datetime:
    """The engine's clock. Tests move it forward to check delays and retries without waiting."""
    return datetime.now(UTC)
