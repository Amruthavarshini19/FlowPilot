"""FlowPilot AI: one careful way to ask the model for something (research doc §3.5).

Every call follows the same rules:
  - structured output only: the model must answer in JSON that passes a Pydantic schema;
    a bad answer is retried once with the validation error, then reported, never used blindly;
  - sensitive data is removed before sending (secrets, card numbers, Aadhaar numbers), text is cut to a limit;
  - a token limit per call and a monthly call limit per workspace;
  - every call is logged (masked) in ai_calls, so failures can be explained.
"""

import contextlib
import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redis import get_redis
from app.db.session import SessionLocal
from app.models import AiCall, Plan, Workspace

log = logging.getLogger(__name__)

# Overrides of the plan's monthly AI calls (tests set these); normally empty: services/plans decides.
MONTHLY_LIMIT: dict[Plan, int] = {}
MAX_INPUT_CHARS = 12_000
LOG_CHARS = 4_000


class AIError(Exception):
    """kind: "retryable" (busy / timed out / network), "permanent" (not set up, limit, refused, bad answer)."""

    def __init__(self, code: str, message: str, *, kind: str = "permanent"):
        super().__init__(message)
        self.code, self.message, self.kind = code, message, kind


# ---- Removing sensitive data -------------------------------------------------------------

_CARD = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
_AADHAAR = re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b")
_OTP = re.compile(r"(?i)\b(otp|one[- ]time (?:password|code)|cvv|pin(?!\s*code))\b([^\d\n]{0,12}?)(\d{3,8})\b")


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n = n * 2 - 9 if n > 4 else n * 2
        total, alt = total + n, not alt
    return total % 10 == 0


def redact(text: str, secrets: list[str] | None = None) -> str:
    """What never leaves FlowPilot: stored secrets, card numbers, Aadhaar numbers, OTPs/PINs/CVVs."""
    for s in sorted((s for s in secrets or [] if s and len(s) >= 4), key=len, reverse=True):
        text = text.replace(s, "[secret removed]")

    def card(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return "[card number removed]" if 13 <= len(digits) <= 19 and _luhn_ok(digits) else m.group(0)

    text = _CARD.sub(card, text)
    text = _AADHAAR.sub("[Aadhaar number removed]", text)
    return _OTP.sub(lambda m: f"{m.group(1)}{m.group(2)}[removed]", text)


def clip(text: str, limit: int = MAX_INPUT_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + "\n[…cut: the rest was too long to send]"


def _short(value: Any, limit: int = LOG_CHARS) -> Any:
    raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return raw if len(raw) <= limit else raw[:limit] + "…"


# ---- Limits ------------------------------------------------------------------------------


def _month_start() -> datetime:
    from zoneinfo import ZoneInfo

    ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    return ist.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def usage(db: Session, workspace: Workspace) -> dict:
    used = db.scalar(select(func.count()).select_from(AiCall).where(
        AiCall.workspace_id == workspace.id, AiCall.created_at >= _month_start(),
        AiCall.status.in_(("ok", "invalid")))) or 0  # fmt: skip
    from app.services import plans

    limit = MONTHLY_LIMIT.get(workspace.plan, plans.spec(workspace).ai_calls)
    return {"used": used, "limit": limit, "configured": configured(), "model": current_model()}


def configured() -> bool:
    key = get_settings().groq_api_key
    return bool(key and key.get_secret_value().strip())


# ---- Model choice ------------------------------------------------------------------------

_MODEL_KEY = "ai:model"


def current_model() -> str:
    try:
        return get_redis().get(_MODEL_KEY) or get_settings().groq_model
    except Exception:  # noqa: BLE001 - Redis down: use the configured model
        return get_settings().groq_model


def _headers() -> dict:
    return {"Authorization": f"Bearer {get_settings().groq_api_key.get_secret_value().strip()}"}


def _pick_fallback(exclude: str) -> str | None:
    """The configured model was retired: choose the first available one from the fallback list."""
    s = get_settings()
    try:
        res = httpx.get(f"{s.groq_base_url}/models", headers=_headers(), timeout=10)
        res.raise_for_status()
        available = {m.get("id") for m in res.json().get("data", []) if m.get("active", True)}
    except (httpx.HTTPError, ValueError):
        return None
    for m in s.groq_fallback_models:
        if m in available and m != exclude:
            with contextlib.suppress(Exception):
                get_redis().set(_MODEL_KEY, m, ex=7 * 24 * 3600)
            log.warning("AI model %s unavailable; using %s", exclude, m)
            return m
    return None


def check() -> dict:
    """Does the key work? Used by the AI status endpoint and the setup check."""
    if not configured():
        return {"configured": False, "ok": False, "message": "GROQ_API_KEY isn't set in .env."}
    s = get_settings()
    try:
        res = httpx.get(f"{s.groq_base_url}/models", headers=_headers(), timeout=10)
    except httpx.HTTPError as exc:
        return {"configured": True, "ok": False, "message": f"Couldn't reach Groq: {exc.__class__.__name__}"}
    if res.status_code == 401:
        return {"configured": True, "ok": False, "message": "Groq rejected the API key. Check GROQ_API_KEY in .env."}
    if res.status_code >= 400:
        return {"configured": True, "ok": False, "message": f"Groq answered {res.status_code}."}
    ids = {m.get("id") for m in res.json().get("data", [])}
    model = current_model()
    if model not in ids:
        model = _pick_fallback(model) or model
    return {"configured": True, "ok": model in ids, "model": model,
            "message": "Connected to Groq." if model in ids else "No usable model found on Groq."}  # fmt: skip


# ---- The call ----------------------------------------------------------------------------


def _reasons(model: str) -> bool:
    return model.startswith(("openai/gpt-oss", "qwen/qwen3", "deepseek"))


def _post(model: str, messages: list[dict], max_tokens: int, temperature: float) -> httpx.Response:
    s = get_settings()
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
            "response_format": {"type": "json_object"}}  # fmt: skip
    if _reasons(model):
        # Reasoning models think before answering; keep that short and leave room for the answer itself.
        body.update(reasoning_effort="low", include_reasoning=False, max_tokens=max_tokens + 1500)
    try:
        res = httpx.post(f"{s.groq_base_url}/chat/completions", json=body, headers=_headers(), timeout=40)
        if res.status_code == 400 and "reasoning" in res.text.lower() and "reasoning_effort" in body:
            # The model doesn't take these options after all: ask plainly.
            for k in ("reasoning_effort", "include_reasoning"):
                body.pop(k, None)
            res = httpx.post(f"{s.groq_base_url}/chat/completions", json=body, headers=_headers(), timeout=40)
        return res
    except httpx.TimeoutException as exc:
        raise AIError("AI_TIMEOUT", "FlowPilot AI took too long to answer.", kind="retryable") from exc
    except httpx.HTTPError as exc:
        raise AIError("AI_UNREACHABLE", "Couldn't reach FlowPilot AI (Groq).", kind="retryable") from exc


def _error_for(res: httpx.Response) -> AIError:
    try:
        err = res.json().get("error", {})
    except ValueError:
        err = {}
    msg, code = str(err.get("message", ""))[:200], str(err.get("code", ""))
    if res.status_code == 401:
        return AIError("AI_KEY_REJECTED", "Groq rejected FlowPilot's API key. An admin needs to check GROQ_API_KEY.")
    if res.status_code == 429:
        return AIError("AI_BUSY", "FlowPilot AI is rate-limited right now; it will try again.", kind="retryable")
    if res.status_code >= 500:
        return AIError("AI_DOWN", f"FlowPilot AI (Groq) had an error ({res.status_code}).", kind="retryable")
    if code in ("model_not_found", "model_decommissioned") or "model" in msg.lower() and res.status_code == 404:
        return AIError("AI_MODEL_GONE", msg or "The AI model isn't available.")
    if code == "json_validate_failed":
        return AIError("AI_INVALID_OUTPUT", "FlowPilot AI didn't return valid JSON.")
    return AIError("AI_REFUSED", f"FlowPilot AI refused the request ({res.status_code}): {msg}")


def ask[T: BaseModel](
    *,
    workspace_id: uuid.UUID | str,
    kind: str,
    system: str,
    user: str,
    schema: type[T],
    check: Any = None,
    max_tokens: int = 700,
    temperature: float = 0.1,
    user_id: uuid.UUID | None = None,
    run_id: uuid.UUID | str | None = None,
    node_id: str | None = None,
    db: Session | None = None,
) -> T:
    """Ask once (plus one corrective retry), validate, log, return the parsed answer.

    `check(answer) -> str | None` adds rules a schema can't express; a returned message is sent back to the
    model as the reason its answer was rejected.
    """
    own = db is None
    db = db or SessionLocal()
    started = time.monotonic()
    record = AiCall(workspace_id=uuid.UUID(str(workspace_id)), user_id=user_id, kind=kind, node_id=node_id,
                    run_id=_run_uuid(run_id), status="error", attempts=0, input_tokens=0, output_tokens=0,
                    request={"system": _short(system, 1500), "user": _short(user)})  # fmt: skip
    try:
        ws = db.get(Workspace, record.workspace_id)
        if not configured():
            record.status = "not_configured"
            raise AIError("AI_NOT_CONFIGURED", "FlowPilot AI isn't set up: GROQ_API_KEY is missing.")
        u = usage(db, ws)
        if u["used"] + 1 >= 0.8 * u["limit"]:
            from app.services import plans

            plans._notify_once(ws, "ai_calls", "full" if u["used"] >= u["limit"] else "warning", u["used"] + 1,
                               u["limit"])  # fmt: skip
        if u["used"] >= u["limit"]:
            record.status = "limit"
            raise AIError("AI_LIMIT", f"This workspace used all {u['limit']} AI calls for this month.")

        model = current_model()
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        problem = ""
        for attempt in range(2):
            record.attempts = attempt + 1
            res = _post(model, messages, max_tokens, temperature)
            if res.status_code >= 400:
                err = _error_for(res)
                if err.code == "AI_MODEL_GONE":
                    replacement = _pick_fallback(model)
                    if replacement:
                        model = replacement
                        res = _post(model, messages, max_tokens, temperature)
                        if res.status_code >= 400:
                            raise _error_for(res)
                    else:
                        raise err
                elif err.code == "AI_INVALID_OUTPUT" and attempt == 0:
                    problem = "Your answer wasn't valid JSON."
                    messages += [{"role": "user", "content": problem + " Reply with one JSON object only."}]
                    continue
                else:
                    raise err
            record.model = model
            data = res.json()
            used = data.get("usage") or {}
            record.input_tokens += int(used.get("prompt_tokens") or 0)
            record.output_tokens += int(used.get("completion_tokens") or 0)
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            record.response = {"content": _short(content)}
            try:
                answer = schema.model_validate(json.loads(content))
                problem = (check(answer) if check else None) or ""
            except (ValueError, ValidationError) as exc:
                problem = _explain_invalid(exc)
            if not problem:
                record.status = "ok"
                return answer
            record.status = "invalid"
            record.error = problem[:500]
            messages += [{"role": "assistant", "content": content},
                         {"role": "user", "content": f"That answer was rejected: {problem} "
                                                     "Reply again with corrected JSON only."}]  # fmt: skip
        raise AIError("AI_INVALID_OUTPUT", f"FlowPilot AI's answer didn't pass the checks: {problem}")
    except AIError as exc:
        if record.status not in ("invalid", "limit", "not_configured"):
            record.status = "error"
        record.error = exc.message[:500]
        raise
    finally:
        record.latency_ms = int((time.monotonic() - started) * 1000)
        try:
            db.add(record)
            db.commit() if own else db.flush()
        except Exception:  # noqa: BLE001 - logging must never break the step
            log.exception("Couldn't record AI call")
            db.rollback()
        if own:
            db.close()


def _run_uuid(run_id: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(run_id)) if run_id else None
    except ValueError:
        return None


def _explain_invalid(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'answer'}: {e['msg']}" for e in exc.errors()[:6])
    return "it wasn't valid JSON"
