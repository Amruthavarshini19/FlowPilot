"""The building blocks a workflow is made of (research doc §3, P0 set).

Each block declares:
  - its settings model (validated with Pydantic before anything runs),
  - the form fields the editor shows,
  - its output handles (for branches: "true"/"false"; loops: "each"/"done"),
  - what it does when a run reaches it.
"""

import ipaddress
import json
import smtplib
import socket
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
from croniter import croniter
from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.config import get_settings
from app.engine import templating
from app.engine.errors import StepError, permanent, retryable, unknown

# ---- Shared types ------------------------------------------------------------------


@dataclass
class RunContext:
    """What a block can see while it runs."""

    vars: dict  # template variables: trigger, steps, item, loop, workflow, now
    is_test: bool
    tester_email: str | None
    workspace_id: str
    now: datetime = field(default_factory=lambda: datetime.now(UTC))
    run_id: str | None = None
    node_id: str | None = None


@dataclass
class NodeResult:
    output: dict
    handle: str | None = "next"  # which outgoing arrow to follow; None ends this branch


@dataclass
class Wait:
    """Returned by blocks that pause the run (delay / wait until)."""

    until: datetime
    output: dict


ADVANCED_FIELDS = {"idempotency_field", "signature_required", "timeout_seconds", "safe_to_repeat", "send_in_test",
                   "retries", "query", "headers", "body_type"}  # fmt: skip


def _field(key: str, label: str, kind: str, **extra) -> dict:
    return {"key": key, "label": label, "kind": kind, **extra}


class NodeType:
    type: ClassVar[str]
    label: ClassVar[str]
    category: ClassVar[Literal["trigger", "action", "logic", "data", "ai"]]
    description: ClassVar[str]
    icon: ClassVar[str]
    handles: ClassVar[list[str]] = ["next"]
    # Exits that depend on the settings (AI classify: one per label). {"from": <config key>, "extra": [...]}
    dynamic_handles: ClassVar[dict | None] = None
    fields: ClassVar[list[dict]] = []
    Config: ClassVar[type[BaseModel]]
    side_effect: ClassVar[bool] = False  # sends something to the outside world
    default_retries: ClassVar[int] = 0

    @classmethod
    def describe(cls) -> dict:
        return {
            "type": cls.type,
            "label": cls.label,
            "category": cls.category,
            "description": cls.description,
            "icon": cls.icon,
            "handles": cls.handles,
            "dynamic_handles": cls.dynamic_handles,
            # "advanced" settings are tucked away in the editor's simple view.
            "fields": [{**f, "advanced": True} if f["key"] in ADVANCED_FIELDS else f for f in cls.fields],
            "defaults": cls.Config().model_dump(mode="json"),
        }

    @classmethod
    def handles_for(cls, config: dict | None) -> list[str]:
        """The exits this step has with these settings."""
        return cls.handles

    @classmethod
    def parse_config(cls, raw: dict) -> BaseModel:
        return cls.Config.model_validate(raw or {})

    def execute(self, config: BaseModel, ctx: RunContext) -> NodeResult | Wait:  # pragma: no cover
        raise NotImplementedError


RETRY_FIELD = _field(
    "retries",
    "Retries on temporary errors",
    "select",
    options=[{"value": n, "label": f"{n} retries" if n else "Don't retry"} for n in (0, 1, 2, 3, 5)],
    help="Waits 30 s, 2 min, then 10 min between tries. Bad input is never retried.",
)

# ---- Triggers ----------------------------------------------------------------------


class WebhookConfig(BaseModel):
    signature_required: bool = False
    idempotency_field: str = Field(default="", max_length=120)


class WebhookTrigger(NodeType):
    type = "trigger.webhook"
    label = "Webhook"
    category = "trigger"
    icon = "webhook"
    description = "Starts when another app or a form sends data to this workflow's unique URL."
    Config = WebhookConfig
    fields = [
        _field(
            "idempotency_field",
            "Duplicate check field (optional)",
            "text",
            placeholder="body.payment_id",
            help="If two events carry the same value here, only the first starts a run. "
            "An Idempotency-Key header works too.",
        ),
        _field(
            "signature_required",
            "Require a signature",
            "toggle",
            help="Reject requests without a valid X-FlowPilot-Signature (HMAC-SHA256 of the body).",
        ),
    ]


WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class ScheduleConfig(BaseModel):
    frequency: Literal["every_minutes", "hourly", "daily", "weekly", "monthly", "cron"] = "daily"
    every_minutes: int = Field(default=15, ge=5, le=720)
    minute: int = Field(default=0, ge=0, le=59)
    time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    weekdays: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(default_factory=lambda: ["mon"])
    day_of_month: int = Field(default=1, ge=1, le=28)
    cron: str = ""
    timezone: str = "Asia/Kolkata"

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        ZoneInfo(v)
        return v

    def to_cron(self) -> str:
        hh, mm = (int(x) for x in self.time.split(":"))
        match self.frequency:
            case "every_minutes":
                return f"*/{self.every_minutes} * * * *"
            case "hourly":
                return f"{self.minute} * * * *"
            case "daily":
                return f"{mm} {hh} * * *"
            case "weekly":
                days = ",".join(str(WEEKDAYS.index(d) + 1) for d in self.weekdays or ["mon"])
                return f"{mm} {hh} * * {days.replace('7', '0')}"
            case "monthly":
                return f"{mm} {hh} {self.day_of_month} * *"
            case _:
                if not croniter.is_valid(self.cron):
                    raise ValueError("Not a valid cron expression")
                return self.cron

    def next_after(self, after: datetime) -> datetime:
        tz = ZoneInfo(self.timezone)
        nxt = croniter(self.to_cron(), after.astimezone(tz)).get_next(datetime)
        return nxt.astimezone(UTC)


class ScheduleTrigger(NodeType):
    type = "trigger.schedule"
    label = "Schedule"
    category = "trigger"
    icon = "clock"
    description = "Starts at set times, like every day at 9 PM IST or every Monday."
    Config = ScheduleConfig
    fields = [
        _field(
            "frequency",
            "Repeat",
            "select",
            options=[
                {"value": "every_minutes", "label": "Every few minutes"},
                {"value": "hourly", "label": "Every hour"},
                {"value": "daily", "label": "Every day"},
                {"value": "weekly", "label": "Every week"},
                {"value": "monthly", "label": "Every month"},
                {"value": "cron", "label": "Custom (cron)"},
            ],
        ),
        _field("every_minutes", "Every how many minutes", "number", min=5, show_if={"frequency": "every_minutes"}),
        _field("minute", "At minute past the hour", "number", min=0, max=59, show_if={"frequency": "hourly"}),
        _field("time", "Time (24-hour)", "time", show_if={"frequency": ["daily", "weekly", "monthly"]}),
        _field(
            "weekdays",
            "On",
            "multiselect",
            options=[{"value": d, "label": d.title()} for d in WEEKDAYS],
            show_if={"frequency": "weekly"},
        ),
        _field("day_of_month", "Day of the month", "number", min=1, max=28, show_if={"frequency": "monthly"}),
        _field("cron", "Cron expression", "text", placeholder="0 21 * * 1-5", show_if={"frequency": "cron"}),
        _field(
            "timezone",
            "Timezone",
            "select",
            options=[
                {"value": "Asia/Kolkata", "label": "India (IST)"},
                {"value": "Asia/Dubai", "label": "Dubai"},
                {"value": "Asia/Singapore", "label": "Singapore"},
                {"value": "Europe/London", "label": "London"},
                {"value": "America/New_York", "label": "New York"},
                {"value": "UTC", "label": "UTC"},
            ],
        ),
    ]


class ManualConfig(BaseModel):
    sample_input: str = Field(default='{\n  "name": "Priya Raman",\n  "amount": 8450\n}', max_length=20_000)


class ManualTrigger(NodeType):
    type = "trigger.manual"
    label = "Run manually"
    category = "trigger"
    icon = "play"
    description = "Starts when someone clicks Run, with the data you give it."
    Config = ManualConfig
    fields = [_field("sample_input", "Sample data (JSON)", "json", help="Used when you click Test run.")]


# ---- Actions -----------------------------------------------------------------------


class EmailConfig(BaseModel):
    to: str = Field(default="", max_length=2000)
    cc: str = Field(default="", max_length=2000)
    reply_to: str = Field(default="", max_length=320)
    subject: str = Field(default="", max_length=500)
    body: str = Field(default="", max_length=50_000)
    retries: int = Field(default=3, ge=0, le=5)


def _addresses(raw: Any, label: str) -> list[str]:
    items = raw if isinstance(raw, list) else str(raw or "").replace(";", ",").split(",")
    out = []
    for item in (str(i).strip() for i in items):
        if not item:
            continue
        try:
            out.append(validate_email(item, check_deliverability=False).normalized)
        except EmailNotValidError as exc:
            raise permanent(
                "EMAIL_ADDRESS_INVALID",
                f"{label} address “{item}” is not a valid email address.",
                field=label.lower(),
                value=item,
                reason=str(exc),
            ) from exc
    return out


class SendEmail(NodeType):
    type = "action.email"
    label = "Send email"
    category = "action"
    icon = "mail"
    description = "Sends an email through your workspace's email account."
    side_effect = True
    default_retries = 3
    Config = EmailConfig
    fields = [
        _field("to", "To", "text", placeholder="{{ trigger.body.email }}", template=True, required=True),
        _field("cc", "Cc (optional)", "text", template=True),
        _field("subject", "Subject", "text", template=True, required=True),
        _field("body", "Message", "textarea", template=True, required=True, rows=8),
        _field("reply_to", "Reply-to (optional)", "text", template=True),
        RETRY_FIELD,
    ]

    def execute(self, config: EmailConfig, ctx: RunContext) -> NodeResult:
        from app.services import email as mailer

        to = _addresses(config.to, "To")
        cc = _addresses(config.cc, "Cc")
        if not to:
            raise permanent("EMAIL_NO_RECIPIENT", "There is no recipient. The To field came out empty.")
        subject = (config.subject or "").strip() or "(no subject)"
        body = config.body or ""
        intended = {"to": to, "cc": cc}
        if ctx.is_test:
            # Test runs never email real customers: they go to the person testing, clearly marked.
            if not ctx.tester_email:
                raise permanent("TEST_NO_TESTER", "A test run needs a signed-in person to send test emails to.")
            body = f"[Test run: in a live run this goes to {', '.join(to + cc)}]\n\n{body}"
            subject = f"[TEST] {subject}"
            to, cc = [ctx.tester_email], []
        msg = mailer.OutgoingEmail(to=", ".join(to), subject=subject, text=body, cc=", ".join(cc) or None)
        if config.reply_to:
            msg.reply_to = _addresses(config.reply_to, "Reply-to")[0]
        try:
            mailer.deliver(msg)
        except smtplib.SMTPRecipientsRefused as exc:
            raise permanent("EMAIL_ADDRESS_REJECTED", "The mail server refused the recipient address.",
                            refused=list(exc.recipients)) from exc  # fmt: skip
        except smtplib.SMTPAuthenticationError as exc:
            raise permanent(
                "EMAIL_LOGIN_FAILED",
                "The email account rejected the login. Check SMTP_USER and SMTP_PASSWORD in .env.",
            ) from exc
        except smtplib.SMTPResponseException as exc:
            kind_temp = 400 <= exc.smtp_code < 500
            err = retryable if kind_temp else permanent
            raise err(f"SMTP_{exc.smtp_code}", f"The mail server answered {exc.smtp_code}: "
                      f"{exc.smtp_error.decode(errors='replace')[:200]}") from exc  # fmt: skip
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError, TimeoutError) as exc:
            # The message was not accepted, so trying again can't create a duplicate.
            raise retryable("EMAIL_SERVER_UNREACHABLE", f"Couldn't reach the mail server: {exc}") from exc
        return NodeResult(
            {
                "sent": True,
                "to": to,
                "cc": cc,
                "subject": subject,
                "test_redirected": intended if ctx.is_test else None,
            }
        )


class HttpConfig(BaseModel):
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str = Field(default="", max_length=2000)
    headers: list[dict] = Field(default_factory=list)  # [{"key":..., "value":...}]
    query: list[dict] = Field(default_factory=list)
    body_type: Literal["json", "form", "text", "none"] = "json"
    body: str = Field(default="", max_length=100_000)
    timeout_seconds: int = Field(default=15, ge=1, le=60)
    retries: int = Field(default=3, ge=0, le=5)
    safe_to_repeat: bool = False  # POST/PATCH the receiver de-duplicates (e.g. Idempotency-Key)
    send_in_test: bool = False


_IDEMPOTENT_METHODS = {"GET", "PUT", "DELETE", "HEAD", "OPTIONS"}
MAX_RESPONSE_BYTES = 1_000_000


def _check_destination(url: str) -> None:
    """Block requests to this server's own network (SSRF), unless explicitly allowed for development."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise permanent("HTTP_BAD_URL", f"“{url[:200]}” is not a full http(s) address.")
    if get_settings().http_allow_private_hosts:
        return
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise retryable("HTTP_DNS_FAILED", f"Couldn't find the server “{parts.hostname}”.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise permanent(
                "HTTP_PRIVATE_ADDRESS",
                f"“{parts.hostname}” points to a private network address, which workflows may not call.",
            )


def _pairs(items: list[dict]) -> dict[str, str]:
    return {str(i.get("key", "")).strip(): str(i.get("value", "")) for i in items if str(i.get("key", "")).strip()}


class HttpRequest(NodeType):
    type = "action.http"
    label = "HTTP request"
    category = "action"
    icon = "code"
    description = "Calls any website or app API. The escape hatch for apps without a built-in block."
    side_effect = True
    default_retries = 3
    Config = HttpConfig
    fields = [
        _field(
            "method",
            "Method",
            "select",
            options=[{"value": m, "label": m} for m in HttpConfig.model_fields["method"].annotation.__args__],
        ),  # noqa: E501
        _field("url", "URL", "text", placeholder="https://api.example.com/orders", template=True, required=True),
        _field("query", "Query parameters", "keyvalue", template=True),
        _field("headers", "Headers", "keyvalue", template=True),
        _field(
            "body_type",
            "Body",
            "select",
            options=[
                {"value": "json", "label": "JSON"},
                {"value": "form", "label": "Form"},
                {"value": "text", "label": "Plain text"},
                {"value": "none", "label": "No body"},
            ],
            show_if={"method": ["POST", "PUT", "PATCH", "DELETE"]},
        ),
        _field(
            "body",
            "Body content",
            "textarea",
            template=True,
            rows=6,
            show_if={"method": ["POST", "PUT", "PATCH", "DELETE"]},
        ),  # fmt: skip
        _field("timeout_seconds", "Timeout (seconds)", "number", min=1, max=60),
        RETRY_FIELD,
        _field(
            "safe_to_repeat",
            "Safe to repeat",
            "toggle",
            help="Turn on only if the receiving app ignores duplicates. Otherwise a timeout on POST is "
            "reported as Unknown outcome instead of being retried.",
            show_if={"method": ["POST", "PATCH"]},
        ),
        _field(
            "send_in_test",
            "Send during test runs",
            "toggle",
            help="Off: test runs show what would be sent without calling the app (GET requests always run).",
        ),
    ]

    def execute(self, config: HttpConfig, ctx: RunContext) -> NodeResult:
        method = config.method
        url = str(config.url or "").strip()
        headers = _pairs(config.headers)
        params = _pairs(config.query)
        content, data, json_body = None, None, None
        if method != "GET" and config.body_type != "none" and config.body:
            if config.body_type == "json":
                try:
                    json_body = json.loads(config.body) if isinstance(config.body, str) else config.body
                except json.JSONDecodeError as exc:
                    raise permanent("HTTP_BODY_NOT_JSON", f"The body is not valid JSON: {exc}") from exc
            elif config.body_type == "form":
                data = {k: v for k, _, v in (line.partition("=") for line in config.body.splitlines()) if k}
            else:
                content = config.body

        request_preview = {"method": method, "url": url, "query": params, "headers": _mask(headers),
                           "body": json_body if json_body is not None else (data or content)}  # fmt: skip
        if ctx.is_test and method not in ("GET", "HEAD") and not config.send_in_test:
            return NodeResult({"skipped_in_test": True, "request": request_preview, "status": None, "body": None})

        _check_destination(url)
        started = time.monotonic()
        try:
            with httpx.Client(timeout=config.timeout_seconds, follow_redirects=True, max_redirects=5) as client:
                # Keep any query already in the URL (httpx would replace it with `params`) and add the rest.
                target = httpx.URL(url).copy_merge_params(params) if params else url
                resp = client.request(method, target, headers=headers, json=json_body, data=data,
                                      content=content)  # fmt: skip
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # Nothing reached the server, so retrying is always safe.
            raise retryable("HTTP_CONNECT_FAILED", f"Couldn't connect to {urlsplit(url).hostname}: {exc}") from exc
        except httpx.TimeoutException as exc:
            if method in _IDEMPOTENT_METHODS or config.safe_to_repeat:
                raise retryable("HTTP_TIMEOUT", f"No answer within {config.timeout_seconds} s.") from exc
            raise unknown(
                "HTTP_TIMEOUT_AFTER_SEND",
                f"The {method} request was sent but no answer came within {config.timeout_seconds} s. "
                "It may or may not have been processed, so it was not repeated automatically.",
            ) from exc
        except httpx.HTTPError as exc:
            raise retryable("HTTP_NETWORK_ERROR", f"Network error: {exc}") from exc

        elapsed_ms = int((time.monotonic() - started) * 1000)
        raw = resp.content[:MAX_RESPONSE_BYTES]
        try:
            body: Any = json.loads(raw) if raw else None
        except ValueError:
            body = raw.decode(errors="replace")
        result = {"status": resp.status_code, "ok": resp.is_success, "headers": dict(resp.headers), "body": body,
                  "elapsed_ms": elapsed_ms, "request": request_preview}  # fmt: skip
        if resp.is_success:
            return NodeResult(result)
        detail = {"status": resp.status_code, "body": body if not isinstance(body, str) else body[:2000]}
        if resp.status_code == 429 or resp.status_code >= 500:
            raise retryable(f"HTTP_{resp.status_code}", f"The server answered {resp.status_code}.", **detail)
        raise permanent(f"HTTP_{resp.status_code}", f"The server rejected the request ({resp.status_code}).",
                        **detail)  # fmt: skip


def _mask(headers: dict) -> dict:
    secret_words = ("authorization", "token", "key", "secret", "password", "cookie")
    return {k: ("••••" if any(w in k.lower() for w in secret_words) else v) for k, v in headers.items()}


# ---- Logic -------------------------------------------------------------------------

Operator = Literal[
    "equals", "not_equals", "contains", "not_contains", "starts_with", "ends_with",
    "greater_than", "less_than", "at_least", "at_most", "is_empty", "is_not_empty",
]  # fmt: skip

OPERATOR_OPTIONS = [
    {"value": "equals", "label": "is"},
    {"value": "not_equals", "label": "is not"},
    {"value": "contains", "label": "contains"},
    {"value": "not_contains", "label": "does not contain"},
    {"value": "starts_with", "label": "starts with"},
    {"value": "ends_with", "label": "ends with"},
    {"value": "greater_than", "label": "is greater than"},
    {"value": "less_than", "label": "is less than"},
    {"value": "at_least", "label": "is at least"},
    {"value": "at_most", "label": "is at most"},
    {"value": "is_empty", "label": "is empty"},
    {"value": "is_not_empty", "label": "is not empty"},
]


class Rule(BaseModel):
    left: Any = ""
    operator: Operator = "equals"
    right: Any = ""


class RulesConfig(BaseModel):
    match: Literal["all", "any"] = "all"
    rules: list[Rule] = Field(default_factory=lambda: [Rule()], max_length=20)


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return float(v)
    try:
        return float(str(v).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, str | list | dict) and len(v) == 0)


def check_rule(left: Any, op: str, right: Any) -> bool:
    if op == "is_empty":
        return _empty(left)
    if op == "is_not_empty":
        return not _empty(left)
    ln, rn = _num(left), _num(right)
    if op in ("greater_than", "less_than", "at_least", "at_most"):
        if ln is None or rn is None:
            return False
        return {"greater_than": ln > rn, "less_than": ln < rn, "at_least": ln >= rn, "at_most": ln <= rn}[op]
    if op in ("equals", "not_equals"):
        same = (
            (ln == rn) if ln is not None and rn is not None else str(left).strip().lower() == str(right).strip().lower()
        )
        return same if op == "equals" else not same
    ls, rs = ("" if left is None else str(left)).lower(), ("" if right is None else str(right)).lower()
    if isinstance(left, list):
        hit = any(str(x).lower() == rs for x in left)
    else:
        hit = {"contains": rs in ls, "not_contains": rs in ls, "starts_with": ls.startswith(rs),
               "ends_with": ls.endswith(rs)}[op]  # fmt: skip
    return not hit if op == "not_contains" else hit


def evaluate_rules(config: RulesConfig) -> tuple[bool, list[dict]]:
    checked = [
        {"left": r.left, "operator": r.operator, "right": r.right, "result": check_rule(r.left, r.operator, r.right)}
        for r in config.rules
    ]
    results = [c["result"] for c in checked]
    passed = all(results) if config.match == "all" else any(results)
    return passed, checked


RULE_FIELDS = [
    _field(
        "match",
        "Match",
        "select",
        options=[{"value": "all", "label": "All rules"}, {"value": "any", "label": "Any rule"}],
    ),  # fmt: skip
    _field("rules", "Rules", "rules", template=True, operators=OPERATOR_OPTIONS),
]


class Condition(NodeType):
    type = "logic.condition"
    label = "If / else"
    category = "logic"
    icon = "branch"
    description = "Sends the run down the Yes or No path, e.g. “Is the order above ₹5,000?”."
    handles = ["true", "false"]
    Config = RulesConfig
    fields = RULE_FIELDS

    def execute(self, config: RulesConfig, ctx: RunContext) -> NodeResult:
        passed, checked = evaluate_rules(config)
        return NodeResult({"result": passed, "rules": checked}, handle="true" if passed else "false")


class FilterConfig(RulesConfig):
    stop_reason: str = Field(default="Didn't match the filter", max_length=200)


class Filter(NodeType):
    type = "logic.filter"
    label = "Filter"
    category = "logic"
    icon = "filter"
    description = "Continues only when the rules match; otherwise ends the run with a logged reason."
    Config = FilterConfig
    fields = RULE_FIELDS + [_field("stop_reason", "Reason to log when it stops", "text", template=True)]

    def execute(self, config: FilterConfig, ctx: RunContext) -> NodeResult:
        passed, checked = evaluate_rules(config)
        out = {"passed": passed, "rules": checked}
        if not passed:
            out["stopped"] = config.stop_reason
        return NodeResult(out, handle="next" if passed else None)


class DelayConfig(BaseModel):
    mode: Literal["for", "until"] = "for"
    amount: int = Field(default=10, ge=1, le=43_200)
    unit: Literal["minutes", "hours", "days"] = "minutes"
    until: str = Field(default="", max_length=200)
    timezone: str = "Asia/Kolkata"


MAX_DELAY = timedelta(days=30)


class Delay(NodeType):
    type = "logic.delay"
    label = "Delay"
    category = "logic"
    icon = "hourglass"
    description = "Waits for a while (e.g. 2 days) or until a date. Survives server restarts."
    Config = DelayConfig
    fields = [
        _field(
            "mode",
            "Wait",
            "select",
            options=[
                {"value": "for", "label": "For a length of time"},
                {"value": "until", "label": "Until a date and time"},
            ],
        ),  # fmt: skip
        _field("amount", "Amount", "number", min=1, show_if={"mode": "for"}),
        _field(
            "unit",
            "Unit",
            "select",
            options=[{"value": u, "label": u.title()} for u in ("minutes", "hours", "days")],
            show_if={"mode": "for"},
        ),  # fmt: skip
        _field(
            "until",
            "Until",
            "text",
            template=True,
            placeholder="2026-12-24 09:00 or {{ trigger.body.date }}",
            show_if={"mode": "until"},
        ),  # fmt: skip
    ]

    def execute(self, config: DelayConfig, ctx: RunContext) -> Wait:
        if config.mode == "for":
            until = ctx.now + timedelta(**{config.unit: config.amount})
        else:
            parsed = templating._parse_dt(str(config.until).strip().replace(" ", "T", 1))
            if parsed is None:
                raise permanent("DELAY_BAD_DATE", f"“{config.until}” is not a date and time I can read.")
            if parsed.tzinfo is UTC and "+" not in str(config.until) and "Z" not in str(config.until):
                parsed = parsed.replace(tzinfo=ZoneInfo(config.timezone))  # a plain local time means local
            until = max(parsed.astimezone(UTC), ctx.now)
        if until - ctx.now > MAX_DELAY:
            raise permanent("DELAY_TOO_LONG", "Delays can be at most 30 days.")
        return Wait(until=until, output={"waited_until": until.isoformat()})


class LoopConfig(BaseModel):
    items: Any = ""
    max_items: int = Field(default=100, ge=1, le=500)


class Loop(NodeType):
    type = "logic.loop"
    label = "Loop over a list"
    category = "logic"
    icon = "repeat"
    description = "Runs the steps on the “Each item” path once per item. One item failing doesn't stop the rest."
    handles = ["each", "done"]
    Config = LoopConfig
    fields = [
        _field(
            "items",
            "List to loop over",
            "text",
            template=True,
            placeholder="{{ trigger.body.attendees }}",
            required=True,
        ),  # fmt: skip
        _field("max_items", "Stop after this many items", "number", min=1, max=500),
    ]


# ---- Data --------------------------------------------------------------------------


class SetFieldsConfig(BaseModel):
    fields: list[dict] = Field(default_factory=lambda: [{"key": "", "value": ""}], max_length=50)


class SetFields(NodeType):
    type = "data.set"
    label = "Set fields"
    category = "data"
    icon = "braces"
    description = "Builds new fields from earlier data: rename, combine, format as ₹ or IST dates."
    Config = SetFieldsConfig
    fields = [_field("fields", "Fields", "keyvalue", template=True,
                     help="Use filters like {{ trigger.body.amount | inr }} or {{ trigger.body.phone | phone_in }}.")]  # fmt: skip  # noqa: E501

    def execute(self, config: SetFieldsConfig, ctx: RunContext) -> NodeResult:
        out: dict[str, Any] = {}
        for item in config.fields:
            key = str(item.get("key", "")).strip()
            if not key:
                continue
            target = out
            parts = key.split(".")
            for p in parts[:-1]:  # "customer.name" builds nested objects
                target = target.setdefault(p, {})
            target[parts[-1]] = item.get("value")
        return NodeResult(out)


# ---- Registry ----------------------------------------------------------------------

NODE_TYPES: dict[str, type[NodeType]] = {
    n.type: n
    for n in (
        WebhookTrigger,
        ScheduleTrigger,
        ManualTrigger,
        SendEmail,
        HttpRequest,
        Condition,
        Filter,
        Delay,
        Loop,
        SetFields,
    )  # fmt: skip
}


def _register_integrations() -> None:
    from app.engine.ai_nodes import AI_NODES
    from app.engine.integrations import INTEGRATION_NODES
    from app.engine.sheets import SHEETS_NODES

    for n in [*SHEETS_NODES, *INTEGRATION_NODES, *AI_NODES]:
        NODE_TYPES[n.type] = n


_register_integrations()


def get_node_type(type_key: str) -> type[NodeType]:
    try:
        return NODE_TYPES[type_key]
    except KeyError as exc:
        raise permanent("UNKNOWN_BLOCK", f"“{type_key}” is not a block FlowPilot knows.") from exc


def config_errors(type_key: str, raw: dict) -> list[str]:
    try:
        get_node_type(type_key).parse_config(raw)
    except StepError as exc:
        return [exc.message]
    except ValidationError as exc:
        return [f"{'.'.join(str(p) for p in e['loc']) or 'settings'}: {e['msg']}" for e in exc.errors()]
    except ValueError as exc:
        return [str(exc)]
    return []
