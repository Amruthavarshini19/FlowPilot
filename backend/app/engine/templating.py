"""Variables in step settings, e.g. "Hi {{ trigger.body.name }}, we got {{ trigger.body.amount | inr }}".

Runs in a Jinja sandbox: users can read data and use filters, but cannot call Python code.
"""

import json
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import ChainableUndefined, TemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment

IST = ZoneInfo("Asia/Kolkata")
_WHOLE_EXPR = re.compile(r"^\s*\{\{(.+?)\}\}\s*$", re.S)


class TemplateProblem(Exception):
    """A step setting has a broken {{ }} expression. Not retryable: the workflow needs fixing."""


# ---- India formatters (research doc §3.4) -----------------------------------------


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("₹", "").strip())
    except InvalidOperation:
        return None


def group_indian(n: Decimal) -> str:
    """1234567.5 -> '12,34,567.50' (lakh/crore grouping)."""
    negative = n < 0
    n = abs(n)
    whole, _, frac = f"{n:.2f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        whole = f"{head},{tail}"
    out = whole if frac == "00" else f"{whole}.{frac}"
    return f"-{out}" if negative else out


def inr(value: Any) -> str:
    """Rupees: 125000 -> '₹1,25,000'."""
    d = _to_decimal(value)
    return f"₹{group_indian(d)}" if d is not None else str(value or "")


def inr_paise(value: Any) -> str:
    """Paise (how payment gateways send amounts): 12500000 -> '₹1,25,000'."""
    d = _to_decimal(value)
    return inr(d / 100) if d is not None else str(value or "")


def lakh(value: Any) -> str:
    d = _to_decimal(value)
    return group_indian(d) if d is not None else str(value or "")


def _parse_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, int | float) or (isinstance(value, str) and value.strip().isdigit()):
        ts = float(value)
        dt = datetime.fromtimestamp(ts / 1000 if ts > 1e12 else ts, UTC)  # seconds or milliseconds
    elif isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def date_ist(value: Any) -> str:
    """'18 Dec 2026'"""
    dt = _parse_dt(value)
    return dt.astimezone(IST).strftime("%d %b %Y") if dt else str(value or "")


def datetime_ist(value: Any) -> str:
    """'18 Dec 2026, 4:05 PM IST'"""
    dt = _parse_dt(value)
    if not dt:
        return str(value or "")
    local = dt.astimezone(IST)
    return local.strftime("%d %b %Y, ") + local.strftime("%I:%M %p").lstrip("0") + " IST"


_DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d %b, %Y")


def _parse_date(value: Any) -> date | None:
    """A calendar date in IST. Reads ISO dates and the Indian day-first forms people type in sheets."""
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=IST)).astimezone(IST).date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        if len(text) == 10:
            return date.fromisoformat(text)
        dt = _parse_dt(text)
        if dt is None:
            return None
        return (dt if "+" in text[10:] or text.endswith("Z") else dt.replace(tzinfo=IST)).astimezone(IST).date()
    text = text.split(",")[0] if re.match(r"^\d{1,2} [A-Za-z]{3} \d{4},", text) else text  # "18 Dec 2026, 9:09 PM IST"
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _today_ist() -> date:
    from app.engine import clock

    return clock.now().astimezone(IST).date()


def days_since(value: Any) -> int | None:
    """Whole days from that date to today (IST). 0 = today, 3 = three days ago, negative = in the future."""
    d = _parse_date(value)
    return (_today_ist() - d).days if d else None


def days_until(value: Any) -> int | None:
    d = _parse_date(value)
    return (d - _today_ist()).days if d else None


def add_days(value: Any, days: Any = 0) -> str:
    """'2026-12-18' + 7 -> '2026-12-25'. Use with a delay: “until {{ trigger.body.start | add_days(7) }} 10:00”."""
    d = _parse_date(value)
    try:
        n = int(float(days))
    except (TypeError, ValueError):
        n = 0
    return (d + timedelta(days=n)).isoformat() if d else ""


def add_hours(value: Any, hours: Any = 0) -> str:
    """'2026-12-24T17:00:00+05:30' - 2 hours -> '2026-12-24T15:00:00+05:30' (a plain time is read as IST)."""
    text = str(value or "").strip().replace(" ", "T", 1)
    dt = _parse_dt(text)
    if dt is None:
        return ""
    if not ("+" in text[10:] or text.endswith("Z")):
        dt = dt.replace(tzinfo=IST)
    try:
        n = float(hours)
    except (TypeError, ValueError):
        n = 0
    return (dt + timedelta(hours=n)).astimezone(IST).isoformat(timespec="minutes")


def phone_in(value: Any) -> str:
    """Normalise Indian mobile numbers to +91XXXXXXXXXX; anything else is returned unchanged."""
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 10 and digits[0] in "6789":
        return "+91" + digits
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return "+" + digits
    if len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        return "+91" + digits[1:]
    return str(value or "")


GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def is_gstin(value: Any) -> bool:
    return bool(GSTIN_RE.match(str(value or "").strip().upper()))


def _tojson(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class _DataFirstEnvironment(ImmutableSandboxedEnvironment):
    """`body.items` means the field called "items", not the dict's .items method."""

    def getattr(self, obj, attribute):
        if isinstance(obj, dict):
            if attribute in obj:
                return obj[attribute]
            return self.undefined(obj=obj, name=attribute)
        return super().getattr(obj, attribute)


_env = _DataFirstEnvironment(undefined=ChainableUndefined, autoescape=False)
_env.filters.update(
    inr=inr,
    inr_paise=inr_paise,
    lakh=lakh,
    date_ist=date_ist,
    datetime_ist=datetime_ist,
    phone_in=phone_in,
    days_since=days_since,
    days_until=days_until,
    add_days=add_days,
    add_hours=add_hours,
    json=_tojson,
)
_env.tests["gstin"] = is_gstin


def render(template: str, ctx: dict) -> str:
    try:
        return _env.from_string(template).render(**ctx)
    except TemplateError as exc:
        raise TemplateProblem(f"Can't read the expression in “{template[:80]}”: {exc}") from exc


def evaluate(expression: str, ctx: dict) -> Any:
    try:
        value = _env.compile_expression(expression, undefined_to_none=True)(**ctx)
    except TemplateError as exc:
        raise TemplateProblem(f"Can't read the expression “{expression[:80]}”: {exc}") from exc
    return None if isinstance(value, ChainableUndefined) else value


def resolve(value: Any, ctx: dict) -> Any:
    """Fill in variables. A setting that is exactly one {{ expression }} keeps its real type (list, number)."""
    if isinstance(value, str):
        if "{{" not in value and "{%" not in value:
            return value
        m = _WHOLE_EXPR.match(value)
        if m and "{{" not in m.group(1):
            return evaluate(m.group(1), ctx)
        return render(value, ctx)
    if isinstance(value, list):
        return [resolve(v, ctx) for v in value]
    if isinstance(value, dict):
        return {k: resolve(v, ctx) for k, v in value.items()}
    return value
