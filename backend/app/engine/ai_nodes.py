"""AI steps (research doc §3.5): classify, summarise, extract fields.

They follow the rules for every AI step: structured output only, validated before use, confidence shown,
low confidence routed to a person, a length limit per call, sensitive data removed before sending, and
the call logged (masked). AI steps only read and write data inside FlowPilot; anything customer-facing
goes through a normal send step, where an approval can sit in front of it.
"""

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.engine.errors import StepError
from app.engine.nodes import RETRY_FIELD, NodeResult, NodeType, RunContext, _field
from app.services import ai

NEEDS_REVIEW = "needs_review"


def handle_key(label: str) -> str:
    """'Sales lead' -> 'sales_lead': the exit an arrow leaves from."""
    return re.sub(r"[^a-z0-9]+", "_", str(label).strip().lower()).strip("_")[:40] or "other"


def _step_error(exc: ai.AIError) -> StepError:
    return StepError(exc.code, exc.message, kind="retryable" if exc.kind == "retryable" else "permanent")


def _text(raw: str, ctx: RunContext) -> str:
    return ai.clip(ai.redact(str(raw or ""), list((ctx.vars.get("secrets") or {}).values())))


def _as_text(v):
    """A whole object (e.g. {{ trigger.body }}) is fine to read: send it as JSON text."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False, default=str)


def _call(ctx: RunContext, kind: str, **kw):
    try:
        return ai.ask(workspace_id=ctx.workspace_id, kind=kind, run_id=ctx.run_id, node_id=ctx.node_id, **kw)
    except ai.AIError as exc:
        raise _step_error(exc) from exc


# ---- Classify ---------------------------------------------------------------------------


class ClassifyConfig(BaseModel):
    text: str = Field(default="", max_length=20_000)
    labels: list[dict] = Field(default_factory=lambda: [
        {"key": "Sales", "value": "Wants to buy, asks about prices or a quote"},
        {"key": "Support", "value": "An existing customer with a problem"},
        {"key": "Spam", "value": "Ads, scams, or nothing to do with us"},
    ], max_length=10)  # fmt: skip
    instructions: str = Field(default="", max_length=2000)
    min_confidence: int = Field(default=70, ge=0, le=100)
    retries: int = Field(default=2, ge=0, le=5)

    @field_validator("text", mode="before")
    @classmethod
    def _text(cls, v):
        return _as_text(v)

    @field_validator("labels")
    @classmethod
    def _two_labels(cls, v: list[dict]) -> list[dict]:
        names = [str(x.get("key", "")).strip() for x in v if str(x.get("key", "")).strip()]
        if len(names) < 2:
            raise ValueError("Add at least two labels to choose from.")
        keys = [handle_key(n) for n in names]
        if len(set(keys)) != len(keys):
            raise ValueError("Two labels are the same.")
        if NEEDS_REVIEW in keys:
            raise ValueError("“Needs review” is added automatically; use another label name.")
        return v

    def names(self) -> list[str]:
        return [str(x.get("key", "")).strip() for x in self.labels if str(x.get("key", "")).strip()]


class ClassifyAnswer(BaseModel):
    label: str
    confidence: int = Field(ge=0, le=100)
    reason: str = Field(max_length=400)
    urgency: Literal["low", "normal", "high"] = "normal"


class Classify(NodeType):
    type = "ai.classify"
    label = "AI: Classify"
    category = "ai"
    icon = "tags"
    description = "Picks one label from your list, with a confidence score. Unsure answers go to Needs review."
    Config = ClassifyConfig
    default_retries = 2
    dynamic_handles = {"from": "labels", "extra": [NEEDS_REVIEW]}
    handles = [NEEDS_REVIEW]  # plus one exit per label (handles_for)
    fields = [
        _field("text", "Text to classify", "textarea", template=True, required=True,
               placeholder="{{ trigger.body.message }}"),
        _field("labels", "Labels", "keyvalue", key_label="Label",
               help="One exit per label. The description helps the AI choose; keep it short."),
        _field("instructions", "Extra guidance (optional)", "textarea", rows=2,
               placeholder="Treat any mention of a refund as Support."),
        _field("min_confidence", "Send to Needs review below", "select",
               options=[{"value": n, "label": f"{n}% confidence"} for n in (50, 60, 70, 80, 90)]),
        RETRY_FIELD,
    ]  # fmt: skip

    @classmethod
    def handles_for(cls, config: dict | None) -> list[str]:
        labels = (config or {}).get("labels") or []
        keys = [handle_key(x.get("key", "")) for x in labels if str(x.get("key", "")).strip()]
        return [*dict.fromkeys(keys), NEEDS_REVIEW]

    def execute(self, config: ClassifyConfig, ctx: RunContext) -> NodeResult:
        names = config.names()
        text = _text(config.text, ctx)
        if not text.strip():
            return NodeResult({"label": None, "confidence": 0, "reason": "The text was empty.", "needs_review": True,
                               "labels": names}, handle=NEEDS_REVIEW)  # fmt: skip
        listing = "\n".join(f"- {n}: {str(x.get('value', '')).strip() or '(no description)'}"
                            for n, x in zip(names, config.labels, strict=False))  # fmt: skip
        system = (
            "You sort short business messages for a small Indian company. Messages may be in English, Hindi, "
            "Tamil or a mix. Choose exactly one label from the list. Be honest about uncertainty: confidence is "
            "0-100, where 90+ means obvious, 50-70 means a judgement call, below 50 means a guess. "
            "Also rate urgency: high only if the sender says it's urgent, something is broken, or money/time is "
            'at stake now. Reply with JSON: {"label": "<one label exactly as written>", "confidence": <int>, '
            '"reason": "<one short sentence>", "urgency": "low|normal|high"}.'
        )
        user = f"Labels:\n{listing}\n"
        if config.instructions.strip():
            user += f"\nGuidance from the workflow owner:\n{config.instructions.strip()}\n"
        user += f'\nMessage:\n"""\n{text}\n"""'

        def check(a: ClassifyAnswer) -> str | None:
            if a.label.strip().lower() not in [n.lower() for n in names]:
                return f"label must be exactly one of: {', '.join(names)}"
            return None

        a = _call(ctx, "classify", system=system, user=user, schema=ClassifyAnswer, check=check, max_tokens=200)
        label = next(n for n in names if n.lower() == a.label.strip().lower())
        unsure = a.confidence < config.min_confidence
        out = {"label": label, "confidence": a.confidence, "reason": a.reason, "urgency": a.urgency,
               "needs_review": unsure, "threshold": config.min_confidence, "labels": names}  # fmt: skip
        return NodeResult(out, handle=NEEDS_REVIEW if unsure else handle_key(label))


# ---- Summarise --------------------------------------------------------------------------


class SummarizeConfig(BaseModel):
    text: str = Field(default="", max_length=50_000)
    style: Literal["two_lines", "paragraph", "bullets"] = "two_lines"
    max_words: int = Field(default=40, ge=10, le=300)
    language: str = Field(default="English", max_length=40)
    instructions: str = Field(default="", max_length=1000)
    retries: int = Field(default=2, ge=0, le=5)

    @field_validator("text", mode="before")
    @classmethod
    def _text(cls, v):
        return _as_text(v)


class SummaryAnswer(BaseModel):
    summary: str = Field(min_length=1, max_length=4000)
    bullets: list[str] = Field(default_factory=list, max_length=10)
    detected_language: str = Field(default="", max_length=40)


_STYLE = {
    "two_lines": "at most two short sentences",
    "paragraph": "one short paragraph",
    "bullets": "3 to 5 bullet points (put them in `bullets`, and a one-sentence overview in `summary`)",
}


class Summarize(NodeType):
    type = "ai.summarize"
    label = "AI: Summarise"
    category = "ai"
    icon = "text"
    description = "Turns a long message, report or notes into a short summary, in English or another language."
    Config = SummarizeConfig
    default_retries = 2
    fields = [
        _field("text", "Text to summarise", "textarea", template=True, required=True,
               placeholder="{{ trigger.body.message }}"),
        _field("style", "Style", "select", options=[
            {"value": "two_lines", "label": "Two lines"}, {"value": "paragraph", "label": "Short paragraph"},
            {"value": "bullets", "label": "Bullet points"}]),
        _field("max_words", "Length limit (words)", "number", min=10, max=300),
        _field("language", "Write the summary in", "select", options=[
            {"value": v, "label": v} for v in ("English", "Hindi", "Tamil", "Telugu", "Kannada", "Malayalam",
                                               "Marathi", "Bengali", "Gujarati")]),
        _field("instructions", "Focus on (optional)", "textarea", rows=2,
               placeholder="What the customer wants and by when."),
        RETRY_FIELD,
    ]  # fmt: skip

    def execute(self, config: SummarizeConfig, ctx: RunContext) -> NodeResult:
        text = _text(config.text, ctx)
        if not text.strip():
            return NodeResult({"summary": "", "bullets": [], "note": "The text was empty."})
        limit = config.max_words
        system = (
            f"You summarise business text for a busy owner. Write {_STYLE[config.style]}, in {config.language}, "
            f"no more than {limit} words in total. Use only facts in the text; never add names, numbers, dates or "
            "promises that aren't there. Keep amounts and dates exactly as written. The text may be in any "
            'Indian language or English. Reply with JSON: {"summary": "...", "bullets": ["..."], '
            '"detected_language": "<language of the original>"}.'
        )
        user = (f"Focus on: {config.instructions.strip()}\n\n" if config.instructions.strip() else "") + \
            f'Text:\n"""\n{text}\n"""'  # fmt: skip

        def check(a: SummaryAnswer) -> str | None:
            words = len((a.summary + " " + " ".join(a.bullets)).split())
            if words > int(limit * 1.3) + 5:
                return f"it has {words} words; the limit is {limit}"
            numbers = set(re.findall(r"\d[\d,.]*\d|\d", a.summary + " " + " ".join(a.bullets)))
            source = text.replace(",", "")
            invented = [n for n in numbers if n.replace(",", "").rstrip(".") not in source]
            if invented:
                return f"these numbers aren't in the text: {', '.join(invented[:5])}"
            return None

        a = _call(ctx, "summarize", system=system, user=user, schema=SummaryAnswer, check=check,
                  max_tokens=min(1200, limit * 4 + 150))  # fmt: skip
        return NodeResult({"summary": a.summary.strip(), "bullets": [b.strip() for b in a.bullets if b.strip()],
                           "language": config.language, "detected_language": a.detected_language,
                           "words": len(a.summary.split())})  # fmt: skip


# ---- Extract fields ---------------------------------------------------------------------


class ExtractConfig(BaseModel):
    text: str = Field(default="", max_length=50_000)
    fields: list[dict] = Field(default_factory=lambda: [
        {"key": "order_id", "value": "The order number, like ORD-1042"},
        {"key": "amount", "value": "Amount in rupees, as a number"},
    ], max_length=20)  # fmt: skip
    retries: int = Field(default=2, ge=0, le=5)

    @field_validator("text", mode="before")
    @classmethod
    def _text(cls, v):
        return _as_text(v)

    @field_validator("fields")
    @classmethod
    def _names(cls, v: list[dict]) -> list[dict]:
        keys = [str(x.get("key", "")).strip() for x in v if str(x.get("key", "")).strip()]
        if not keys:
            raise ValueError("Add at least one field to extract.")
        bad = [k for k in keys if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", k)]
        if bad:
            raise ValueError(f"Field names can use letters, digits and _ only: {', '.join(bad)}")
        reserved = [k for k in keys if k in ("fields", "confidence", "missing")]
        if reserved:
            raise ValueError(f"“{reserved[0]}” is used by FlowPilot; choose another field name.")
        return v


class ExtractedField(BaseModel):
    value: str | float | int | bool | None = None
    confidence: int = Field(default=0, ge=0, le=100)


class ExtractAnswer(BaseModel):
    fields: dict[str, ExtractedField]


class Extract(NodeType):
    type = "ai.extract"
    label = "AI: Extract fields"
    category = "ai"
    icon = "scan"
    description = "Pulls named details (order ID, amount, date, GSTIN…) out of text. Missing ones are flagged."
    Config = ExtractConfig
    default_retries = 2
    handles = ["complete", "incomplete"]
    fields = [
        _field("text", "Text to read", "textarea", template=True, required=True, placeholder="{{ trigger.body.message }}"),
        _field("fields", "Fields to find", "keyvalue", key_label="Field name",
               help="Name each field (letters, digits, _) and say what to look for."),
        RETRY_FIELD,
    ]  # fmt: skip

    def execute(self, config: ExtractConfig, ctx: RunContext) -> NodeResult:
        wanted = {str(x["key"]).strip(): str(x.get("value", "")).strip() for x in config.fields
                  if str(x.get("key", "")).strip()}  # fmt: skip
        text = _text(config.text, ctx)
        system = (
            "You copy details out of business text. For each requested field give the value exactly as it appears "
            "(numbers as numbers, without ₹ or commas; dates as written) and a confidence 0-100. If a field isn't "
            "in the text, use null with confidence 0. Never guess or invent a value. Reply with JSON: "
            '{"fields": {"<name>": {"value": ..., "confidence": <int>}}} with every requested name.'
        )
        user = "Fields:\n" + "\n".join(f"- {k}: {d or '(no description)'}" for k, d in wanted.items()) + \
            f'\n\nText:\n"""\n{text}\n"""'  # fmt: skip

        def check(a: ExtractAnswer) -> str | None:
            missing = [k for k in wanted if k not in a.fields]
            return f"include every field, even if null: {', '.join(missing)}" if missing else None

        a = _call(ctx, "extract", system=system, user=user, schema=ExtractAnswer, check=check, max_tokens=600)
        values, confidence, missing = {}, {}, []
        for k in wanted:
            f = a.fields[k]
            empty = f.value is None or (isinstance(f.value, str) and not f.value.strip())
            values[k] = None if empty else f.value
            confidence[k] = 0 if empty else f.confidence
            if empty:
                missing.append(k)
        return NodeResult({**values, "fields": values, "confidence": confidence, "missing": missing},
                          handle="incomplete" if missing else "complete")  # fmt: skip


AI_NODES = [Classify, Summarize, Extract]
