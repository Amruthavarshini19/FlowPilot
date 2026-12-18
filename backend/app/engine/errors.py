"""How a step can fail, which decides whether the engine retries it (research doc §5)."""

from typing import Literal

ErrorClass = Literal["retryable", "permanent", "unknown"]


class StepError(Exception):
    """A step did not succeed.

    retryable  – temporary (network error, timeout before sending, 5xx, 429): try again after a wait.
    permanent  – will fail the same way again (bad input, 4xx, invalid email): stop and report.
    unknown    – the request may have been carried out but we can't confirm it: never retry
                 automatically, a person must check (avoids double charges or duplicate messages).
    """

    def __init__(self, code: str, message: str, *, kind: ErrorClass, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.kind = kind
        self.details = details or {}

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "kind": self.kind, "details": self.details}


def retryable(code: str, message: str, **details) -> StepError:
    return StepError(code, message, kind="retryable", details=details)


def permanent(code: str, message: str, **details) -> StepError:
    return StepError(code, message, kind="permanent", details=details)


def unknown(code: str, message: str, **details) -> StepError:
    return StepError(code, message, kind="unknown", details=details)
