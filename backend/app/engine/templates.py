"""Starter workflows (research doc §9), built only from blocks that work for real today.

`__OWNER_EMAIL__` is replaced with the email of the person who creates the workflow.
"""

from copy import deepcopy

OWNER = "__OWNER_EMAIL__"
GOOGLE = "__GOOGLE_CONNECTION__"


def _n(id: str, type: str, name: str, **config) -> dict:
    return {"id": id, "type": type, "name": name, "config": config}


def _e(source: str, target: str, handle: str = "next") -> dict:
    return {"source": source, "target": target, "handle": handle}


TEMPLATES: list[dict] = [
    {
        "key": "enquiry_alert",
        "name": "Enquiry alert",
        "category": "Sales and leads",
        "use_case": "UC-01",
        "description": "A website enquiry form sends its data here. FlowPilot tidies it up, emails you at once "
        "(flagging urgent ones), and thanks the customer.",
        "apps": ["Webhook", "Email"],
        "goals": ["enquiries_leads", "support_tickets"],
        "sample_input": {
            "name": "Kavya Nair",
            "email": "kavya@example.com",
            "phone": "98765 43210",
            "message": "Urgent: need 40 kurtas for an event next week.",
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n("enquiry", "trigger.webhook", "Enquiry form submitted"),
                _n(
                    "has_contact",
                    "logic.filter",
                    "Has an email or phone?",
                    match="any",
                    rules=[
                        {"left": "{{ trigger.body.email }}", "operator": "is_not_empty", "right": ""},
                        {"left": "{{ trigger.body.phone }}", "operator": "is_not_empty", "right": ""},
                    ],
                    stop_reason="Enquiry had no email or phone, so nobody can reply.",
                ),  # fmt: skip
                _n(
                    "lead",
                    "data.set",
                    "Tidy up the enquiry",
                    fields=[
                        {"key": "name", "value": "{{ trigger.body.name | default('Someone', true) }}"},
                        {"key": "phone", "value": "{{ trigger.body.phone | phone_in }}"},
                        {"key": "email", "value": "{{ trigger.body.email }}"},
                        {"key": "message", "value": "{{ trigger.body.message }}"},
                        {"key": "received", "value": "{{ now | datetime_ist }}"},
                    ],
                ),  # fmt: skip
                _n(
                    "is_urgent",
                    "logic.condition",
                    "Marked urgent?",
                    match="any",
                    rules=[{"left": "{{ steps.lead.message }}", "operator": "contains", "right": "urgent"}],
                ),  # fmt: skip
                _n(
                    "alert_urgent",
                    "action.email",
                    "Alert me: urgent",
                    to=OWNER,
                    subject="Urgent enquiry from {{ steps.lead.name }}",
                    body="{{ steps.lead.name }} ({{ steps.lead.phone }}, {{ steps.lead.email }}) wrote at "
                    "{{ steps.lead.received }}:\n\n{{ steps.lead.message }}",
                ),  # fmt: skip
                _n(
                    "alert_normal",
                    "action.email",
                    "Tell me about it",
                    to=OWNER,
                    subject="New enquiry from {{ steps.lead.name }}",
                    body="{{ steps.lead.name }} ({{ steps.lead.phone }}, {{ steps.lead.email }}) wrote at "
                    "{{ steps.lead.received }}:\n\n{{ steps.lead.message }}",
                ),  # fmt: skip
                _n(
                    "thank_customer",
                    "action.email",
                    "Thank the customer",
                    to="{{ steps.lead.email }}",
                    subject="Thanks for reaching out, {{ steps.lead.name }}",
                    body="Hi {{ steps.lead.name }},\n\nThanks for your message. We've received it and will get "
                    "back to you shortly.\n\nWarm regards",
                ),  # fmt: skip
            ],
            "edges": [
                _e("enquiry", "has_contact"),
                _e("has_contact", "lead"),
                _e("lead", "is_urgent"),
                _e("is_urgent", "alert_urgent", "true"),
                _e("is_urgent", "alert_normal", "false"),
                _e("alert_urgent", "thank_customer"),
                _e("alert_normal", "thank_customer"),
            ],
        },
    },
    {
        "key": "payment_receipt",
        "name": "Payment received → receipt",
        "category": "Finance",
        "use_case": "UC-11",
        "description": "When your payment gateway reports a captured payment, email the customer a receipt in "
        "₹ and tell you about high-value orders. The payment ID stops duplicate receipts.",
        "apps": ["Webhook", "Email"],
        "goals": ["payments_invoices", "orders_shipping"],
        "sample_input": {
            "payment_id": "pay_QX12AB34",
            "order_id": "ORD-1842",
            "status": "captured",
            "amount": 845000,
            "customer": {"name": "Kavya Nair", "email": "kavya@example.com"},
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n("payment", "trigger.webhook", "Payment event received", idempotency_field="body.payment_id"),
                _n(
                    "captured",
                    "logic.filter",
                    "Only captured payments",
                    rules=[{"left": "{{ trigger.body.status }}", "operator": "equals", "right": "captured"}],
                    stop_reason="Not a captured payment",
                ),  # fmt: skip
                _n(
                    "receipt",
                    "action.email",
                    "Email the receipt",
                    to="{{ trigger.body.customer.email }}",
                    subject="Payment received: {{ trigger.body.amount | inr_paise }}",
                    body="Hi {{ trigger.body.customer.name }},\n\nWe've received your payment of "
                    "{{ trigger.body.amount | inr_paise }} for order {{ trigger.body.order_id }} on "
                    "{{ now | datetime_ist }}.\n\nPayment ID: {{ trigger.body.payment_id }}\n\nThank you!",
                ),  # fmt: skip
                _n(
                    "high_value",
                    "logic.condition",
                    "Above ₹5,000?",
                    rules=[{"left": "{{ trigger.body.amount }}", "operator": "at_least", "right": "500000"}],
                ),  # fmt: skip
                _n(
                    "tell_owner",
                    "action.email",
                    "Tell me about it",
                    to=OWNER,
                    subject="High-value payment: {{ trigger.body.amount | inr_paise }}",
                    body="{{ trigger.body.customer.name }} paid {{ trigger.body.amount | inr_paise }} for order "
                    "{{ trigger.body.order_id }} ({{ trigger.body.payment_id }}).",
                ),  # fmt: skip
            ],
            "edges": [
                _e("payment", "captured"),
                _e("captured", "receipt"),
                _e("receipt", "high_value"),
                _e("high_value", "tell_owner", "true"),
            ],
        },
    },
    {
        "key": "lead_followup",
        "name": "Lead follow-up sequence",
        "category": "Sales and leads",
        "use_case": "UC-02",
        "description": "Send a new lead an introduction right away, wait 2 days, then send a friendly follow-up. "
        "The wait survives restarts.",
        "apps": ["Webhook", "Email"],
        "goals": ["enquiries_leads", "reminders_followups"],
        "sample_input": {"name": "Arjun Mehta", "email": "arjun@example.com"},
        "definition": {
            "nodes": [
                _n("new_lead", "trigger.webhook", "New lead added", idempotency_field="body.email"),
                _n(
                    "intro",
                    "action.email",
                    "Send the introduction",
                    to="{{ trigger.body.email }}",
                    subject="Hello {{ trigger.body.name }}!",
                    body="Hi {{ trigger.body.name }},\n\nThanks for your interest. Here's a quick introduction "
                    "to what we do...\n\nRegards",
                ),  # fmt: skip
                _n("wait", "logic.delay", "Wait 2 days", mode="for", amount=2, unit="days"),
                _n(
                    "follow_up",
                    "action.email",
                    "Send the follow-up",
                    to="{{ trigger.body.email }}",
                    subject="Following up, {{ trigger.body.name }}",
                    body="Hi {{ trigger.body.name }},\n\nJust checking in: do you have any questions?\n\nRegards",
                ),  # fmt: skip
            ],
            "edges": [_e("new_lead", "intro"), _e("intro", "wait"), _e("wait", "follow_up")],
        },
    },
    {
        "key": "webhook_relay",
        "name": "Webhook relay",
        "category": "Developers",
        "use_case": "UC-28",
        "description": "Receive a webhook from one system, reshape the JSON, and forward it to another API. "
        "Server errors are retried; bad data is not. Failed events can be replayed.",
        "apps": ["Webhook", "HTTP"],
        "goals": ["developer_webhooks"],
        "sample_input": {"event": "order.created", "data": {"id": 1842, "total": 8450, "phone": "9876543210"}},
        "definition": {
            "nodes": [
                _n("incoming", "trigger.webhook", "Event from system A"),
                _n(
                    "mapped",
                    "data.set",
                    "Reshape the data",
                    fields=[
                        {"key": "type", "value": "{{ trigger.body.event }}"},
                        {"key": "order.id", "value": "{{ trigger.body.data.id }}"},
                        {"key": "order.total", "value": "{{ trigger.body.data.total | inr }}"},
                        {"key": "order.phone", "value": "{{ trigger.body.data.phone | phone_in }}"},
                    ],
                ),  # fmt: skip
                _n(
                    "forward",
                    "action.http",
                    "Send to system B",
                    method="POST",
                    url="https://httpbin.org/post",
                    body_type="json",
                    body="{{ steps.mapped | json }}",
                    headers=[{"key": "Idempotency-Key", "value": "{{ run.id }}"}],
                    safe_to_repeat=True,
                ),  # fmt: skip
            ],
            "edges": [_e("incoming", "mapped"), _e("mapped", "forward")],
        },
    },
    {
        "key": "uptime_monitor",
        "name": "Uptime monitor",
        "category": "Developers",
        "use_case": "UC-26",
        "description": "Check a website every 5 minutes. If it's down, the run fails and FlowPilot alerts you; "
        "if it's slow, you get an email.",
        "apps": ["Schedule", "HTTP", "Email"],
        "goals": ["developer_webhooks"],
        "sample_input": {},
        "definition": {
            "nodes": [
                _n("every_5_min", "trigger.schedule", "Every 5 minutes", frequency="every_minutes", every_minutes=5),
                _n(
                    "check",
                    "action.http",
                    "Check the website",
                    method="GET",
                    url="https://example.com",
                    timeout_seconds=10,
                    retries=1,
                ),  # fmt: skip
                _n(
                    "slow",
                    "logic.condition",
                    "Slower than 3 seconds?",
                    rules=[{"left": "{{ steps.check.elapsed_ms }}", "operator": "greater_than", "right": "3000"}],
                ),  # fmt: skip
                _n(
                    "tell_slow",
                    "action.email",
                    "Tell me it's slow",
                    to=OWNER,
                    subject="Slow response from {{ steps.check.request.url }}",
                    body="It took {{ steps.check.elapsed_ms }} ms to answer at {{ now | datetime_ist }}.",
                ),  # fmt: skip
            ],
            "edges": [_e("every_5_min", "check"), _e("check", "slow"), _e("slow", "tell_slow", "true")],
        },
    },
    {
        "key": "daily_summary",
        "name": "Daily sales summary",
        "category": "Reports",
        "use_case": "UC-14",
        "description": "Every evening at 9 PM IST, fetch today's numbers from your store's API and email "
        "yourself a summary in ₹ with lakh formatting.",
        "apps": ["Schedule", "HTTP", "Email"],
        "goals": ["reports_summaries", "orders_shipping", "payments_invoices"],
        "sample_input": {},
        "definition": {
            "nodes": [
                _n("nightly", "trigger.schedule", "Every day at 9 PM", frequency="daily", time="21:00"),
                _n(
                    "fetch",
                    "action.http",
                    "Fetch today's sales",
                    method="GET",
                    url="",
                    headers=[{"key": "Accept", "value": "application/json"}],
                ),  # fmt: skip
                _n(
                    "summary",
                    "action.email",
                    "Email the summary",
                    to=OWNER,
                    subject="Sales for {{ today }}",
                    body="Today's summary ({{ today }}):\n\n{{ steps.fetch.body | json }}",
                ),  # fmt: skip
            ],
            "edges": [_e("nightly", "fetch"), _e("fetch", "summary")],
        },
    },
    {
        "key": "event_reminders",
        "name": "Event reminders",
        "category": "Education and clubs",
        "use_case": "UC-23",
        "description": "Email a reminder to every attendee on a list. One bad address doesn't stop the rest; "
        "you get a summary of who was reached.",
        "apps": ["Manual", "Email"],
        "goals": ["events_clubs", "reminders_followups"],
        "sample_input": {
            "event": "Diwali Mela 2026",
            "date": "2026-12-24T17:00:00+05:30",
            "attendees": [
                {"name": "Kavya", "email": "kavya@example.com"},
                {"name": "Arjun", "email": "arjun@example.com"},
            ],
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n(
                    "start",
                    "trigger.manual",
                    "Run with the attendee list",
                    sample_input='{\n  "event": "Diwali Mela 2026",\n  "date": "2026-12-24T17:00:00+05:30",\n'
                    '  "attendees": [\n    {"name": "Kavya", "email": "kavya@example.com"}\n  ]\n}',
                ),  # fmt: skip
                _n("each_attendee", "logic.loop", "For each attendee", items="{{ trigger.body.attendees }}"),
                _n(
                    "remind",
                    "action.email",
                    "Send the reminder",
                    to="{{ item.email }}",
                    subject="Reminder: {{ trigger.body.event }}",
                    body="Hi {{ item.name }},\n\nA reminder that {{ trigger.body.event }} is on "
                    "{{ trigger.body.date | datetime_ist }}. See you there!",
                ),  # fmt: skip
                _n(
                    "report",
                    "action.email",
                    "Email me the summary",
                    to=OWNER,
                    subject="Reminders sent for {{ trigger.body.event }}",
                    body="Sent {{ steps.each_attendee.succeeded }} of {{ steps.each_attendee.total }} reminders. "
                    "{{ steps.each_attendee.failed }} failed.",
                ),  # fmt: skip
            ],
            "edges": [
                _e("start", "each_attendee"),
                _e("each_attendee", "remind", "each"),
                _e("each_attendee", "report", "done"),
            ],  # fmt: skip
        },
    },
    {
        "key": "enquiry_to_sheet",
        "name": "Save enquiries to Google Sheets",
        "category": "Sales and leads",
        "use_case": "UC-01",
        "description": "Every enquiry form submission becomes a row in your Google Sheet, with the phone in +91 "
        "format and the time in IST, and you get an email.",
        "apps": ["Webhook", "Google Sheets", "Email"],
        "goals": ["enquiries_leads", "support_tickets"],
        "needs": ["google"],
        "sample_input": {
            "name": "Kavya Nair",
            "email": "kavya@example.com",
            "phone": "98765 43210",
            "message": "Do you ship to Kochi?",
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n("enquiry", "trigger.webhook", "Enquiry form submitted"),
                _n(
                    "save",
                    "sheets.add_row",
                    "Add it to my sheet",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    values=[
                        {"key": "Received", "value": "{{ now | datetime_ist }}"},
                        {"key": "Name", "value": "{{ trigger.body.name }}"},
                        {"key": "Phone", "value": "{{ trigger.body.phone | phone_in }}"},
                        {"key": "Email", "value": "{{ trigger.body.email }}"},
                        {"key": "Message", "value": "{{ trigger.body.message }}"},
                    ],
                ),  # fmt: skip
                _n(
                    "tell_me",
                    "action.email",
                    "Tell me about it",
                    to=OWNER,
                    subject="New enquiry from {{ trigger.body.name }} (row {{ steps.save.row_number }})",
                    body="{{ trigger.body.name }} wrote:\n\n{{ trigger.body.message }}\n\nSaved to your sheet.",
                ),  # fmt: skip
            ],
            "edges": [_e("enquiry", "save"), _e("save", "tell_me")],
        },
    },
    {
        "key": "low_stock_alert",
        "name": "Low stock alert from Google Sheets",
        "category": "Operations",
        "use_case": "UC-16",
        "description": "Every morning at 9 AM IST, read your stock sheet (columns Item, Stock, Reorder level) and "
        "email yourself about each item at or below its reorder level.",
        "apps": ["Schedule", "Google Sheets", "Email"],
        "goals": ["orders_shipping", "reports_summaries"],
        "needs": ["google"],
        "sample_input": {},
        "definition": {
            "nodes": [
                _n("morning", "trigger.schedule", "Every day at 9 AM", frequency="daily", time="09:00"),
                _n("stock", "sheets.get_rows", "Read the stock sheet", connection_id=GOOGLE, spreadsheet="", tab=""),
                _n("each_item", "logic.loop", "For each item", items="{{ steps.stock.rows }}"),
                _n(
                    "is_low",
                    "logic.condition",
                    "At or below reorder level?",
                    rules=[{"left": "{{ item.Stock }}", "operator": "at_most", "right": "{{ item['Reorder level'] }}"}],
                ),  # fmt: skip
                _n(
                    "alert",
                    "action.email",
                    "Email me about it",
                    to=OWNER,
                    subject="Low stock: {{ item.Item }} ({{ item.Stock }} left)",
                    body="{{ item.Item }} is down to {{ item.Stock }} (reorder level {{ item['Reorder level'] }}).\n"
                    "Checked {{ now | datetime_ist }}.",
                ),  # fmt: skip
            ],
            "edges": [
                _e("morning", "stock"),
                _e("stock", "each_item"),
                _e("each_item", "is_low", "each"),
                _e("is_low", "alert", "true"),
            ],  # fmt: skip
        },
    },
]

BLANK = {
    "nodes": [_n("start", "trigger.manual", "Run manually")],
    "edges": [],
}


def list_templates() -> list[dict]:
    return [{k: v for k, v in t.items()} for t in TEMPLATES]


def get_template(key: str) -> dict | None:
    return next((t for t in TEMPLATES if t["key"] == key), None)


def instantiate(definition: dict, owner_email: str, google_connection_id: str | None = None) -> dict:
    """A fresh copy with the creator's email (and Google account, if connected) filled in."""

    def fill(value):
        if isinstance(value, str):
            return value.replace(OWNER, owner_email).replace(GOOGLE, google_connection_id or "")
        if isinstance(value, list):
            return [fill(v) for v in value]
        if isinstance(value, dict):
            return {k: fill(v) for k, v in value.items()}
        return value

    return fill(deepcopy(definition))
