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


# Simple keyword rules until the AI classifier arrives (Phase 5). Anything unmatched is “Unclassified”,
# never dropped (research doc UC-08).
_TEXT = "(trigger.body.subject ~ ' ' ~ trigger.body.message) | lower"
_URGENT_TEST = " or ".join(f"'{w}' in {_TEXT}" for w in ("urgent", "asap", "not working", "immediately", "angry"))
_CATEGORY = (
    "{% set t = " + _TEXT + " %}"
    "{% if 'refund' in t or 'payment' in t or 'invoice' in t or 'charged' in t %}Billing"
    "{% elif 'delivery' in t or 'shipping' in t or 'courier' in t or 'order' in t %}Delivery"
    "{% elif 'login' in t or 'password' in t or 'error' in t or 'not working' in t %}Technical"
    "{% else %}Unclassified{% endif %}"
)
_URGENCY = "{{ 'Urgent' if (" + _URGENT_TEST + ") else 'Normal' }}"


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
        "key": "enquiry_router_ai",
        "name": "Enquiry router with AI",
        "category": "Sales and leads",
        "use_case": "UC-01",
        "description": "FlowPilot AI reads each website enquiry and sorts it into sales, support, partnership or "
        "spam. Sales leads reach you with a two-line summary; anything the AI isn't sure about (under 70% "
        "confidence) goes to you for review instead of guessing.",
        "apps": ["Webhook", "FlowPilot AI", "Email"],
        "goals": ["enquiries_leads", "support_tickets"],
        "needs": ["ai"],
        "sample_input": {
            "name": "Kavya Nair",
            "email": "kavya@example.com",
            "phone": "98765 43210",
            "message": "Hi, we need 40 cotton kurtas in mixed sizes for a college event on 28 Dec. "
            "Can you share prices and whether you can deliver to Kochi by then?",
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
                    "sort",
                    "ai.classify",
                    "AI: what kind of enquiry?",
                    text="{{ trigger.body.message }}",
                    labels=[
                        {"key": "Sales", "value": "Wants to buy, asks for prices, a quote, bulk order or availability"},
                        {"key": "Support", "value": "Already a customer: a problem with an order, delivery, refund"},
                        {
                            "key": "Partnership",
                            "value": "Wants to work with us: reseller, collaboration, supplier, influencer",
                        },
                        {"key": "Spam", "value": "Ads, SEO offers, scams, or nothing to do with our business"},
                    ],
                    min_confidence=70,
                ),  # fmt: skip
                _n(
                    "brief",
                    "ai.summarize",
                    "AI: two-line summary",
                    text="{{ trigger.body.message }}",
                    style="two_lines",
                    max_words=40,
                    instructions="What they want, how many, and by when.",
                ),  # fmt: skip
                _n(
                    "tell_sales",
                    "action.email",
                    "Tell me about the lead",
                    to=OWNER,
                    subject="New sales lead: {{ trigger.body.name | default('Someone', true) }}"
                    "{{ ' (urgent)' if steps.sort.urgency == 'high' else '' }}",
                    body="{{ steps.brief.summary }}\n\n"
                    "Name: {{ trigger.body.name }}\nPhone: {{ trigger.body.phone | phone_in }}\n"
                    "Email: {{ trigger.body.email }}\n\nTheir message:\n{{ trigger.body.message }}\n\n"
                    "FlowPilot AI: Sales, {{ steps.sort.confidence }}% sure. {{ steps.sort.reason }}",
                ),  # fmt: skip
                _n(
                    "tell_support",
                    "action.email",
                    "Forward to support",
                    to=OWNER,
                    subject="Support request from {{ trigger.body.name | default('a customer', true) }}",
                    reply_to="{{ trigger.body.email }}",
                    body="{{ trigger.body.name }} ({{ trigger.body.phone | phone_in }}, {{ trigger.body.email }}) "
                    "wrote:\n\n{{ trigger.body.message }}\n\nUrgency (FlowPilot AI): {{ steps.sort.urgency }}",
                ),  # fmt: skip
                _n(
                    "tell_partner",
                    "action.email",
                    "Tell me about the partnership",
                    to=OWNER,
                    subject="Partnership enquiry from {{ trigger.body.name | default('someone', true) }}",
                    reply_to="{{ trigger.body.email }}",
                    body="{{ trigger.body.name }} ({{ trigger.body.email }}) wrote:\n\n{{ trigger.body.message }}",
                ),  # fmt: skip
                _n(
                    "spam",
                    "data.set",
                    "Log it as spam and stop",
                    fields=[{"key": "spam_reason", "value": "{{ steps.sort.reason }}"}],
                ),  # fmt: skip
                _n(
                    "review",
                    "action.email",
                    "Ask me to sort it",
                    to=OWNER,
                    subject="Needs review: enquiry from {{ trigger.body.name | default('someone', true) }}",
                    reply_to="{{ trigger.body.email }}",
                    body="FlowPilot AI wasn't sure about this one. Best guess: {{ steps.sort.label }} "
                    "({{ steps.sort.confidence }}% sure). {{ steps.sort.reason }}\n\n"
                    "{{ trigger.body.name }} ({{ trigger.body.phone | phone_in }}, {{ trigger.body.email }}) wrote:"
                    "\n\n{{ trigger.body.message }}",
                ),  # fmt: skip
            ],
            "edges": [
                _e("enquiry", "has_contact"),
                _e("has_contact", "sort"),
                _e("sort", "brief", "sales"),
                _e("brief", "tell_sales"),
                _e("sort", "tell_support", "support"),
                _e("sort", "tell_partner", "partnership"),
                _e("sort", "spam", "spam"),
                _e("sort", "review", "needs_review"),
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
    {
        "key": "support_triage",
        "name": "Support ticket triage",
        "category": "Support",
        "use_case": "UC-08",
        "description": "Each support request gets a ticket number, a category and an urgency, is logged in your "
        "Google Sheet, and the customer gets an acknowledgement. Urgent ones alert you at once.",
        "apps": ["Webhook", "Google Sheets", "Email"],
        "goals": ["support_tickets"],
        "needs": ["google"],
        "sample_input": {
            "name": "Arjun Rao",
            "email": "arjun@example.com",
            "subject": "Refund not received",
            "message": "I returned my order 10 days ago and the refund is still not here. Please help, it's urgent.",
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n("ticket", "trigger.webhook", "Support request received"),
                _n(
                    "sort",
                    "data.set",
                    "Number and sort it",
                    fields=[
                        {"key": "ticket_no", "value": "T-{{ run.id[4:] }}"},
                        {"key": "category", "value": _CATEGORY},
                        {"key": "urgency", "value": _URGENCY},
                        {
                            "key": "reply_within",
                            "value": "{{ '4 business hours' if (" + _URGENT_TEST + ") else '1 business day' }}",
                        },
                    ],
                ),  # fmt: skip
                _n(
                    "log",
                    "sheets.add_row",
                    "Add it to the ticket sheet",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    values=[
                        {"key": "Ticket", "value": "{{ steps.sort.ticket_no }}"},
                        {"key": "Received", "value": "{{ now | datetime_ist }}"},
                        {"key": "Name", "value": "{{ trigger.body.name }}"},
                        {"key": "Email", "value": "{{ trigger.body.email }}"},
                        {"key": "Subject", "value": "{{ trigger.body.subject }}"},
                        {"key": "Category", "value": "{{ steps.sort.category }}"},
                        {"key": "Urgency", "value": "{{ steps.sort.urgency }}"},
                        {"key": "Status", "value": "Open"},
                    ],
                ),  # fmt: skip
                _n(
                    "acknowledge",
                    "action.email",
                    "Acknowledge the customer",
                    to="{{ trigger.body.email }}",
                    reply_to=OWNER,
                    subject="We got your request ({{ steps.sort.ticket_no }})",
                    body="Hi {{ trigger.body.name }},\n\nThanks for writing to us. Your ticket number is "
                    "{{ steps.sort.ticket_no }}. We'll reply within {{ steps.sort.reply_within }}.\n\n"
                    "You wrote:\n{{ trigger.body.message }}",
                ),  # fmt: skip
                _n(
                    "is_urgent",
                    "logic.condition",
                    "Is it urgent?",
                    rules=[{"left": "{{ steps.sort.urgency }}", "operator": "equals", "right": "Urgent"}],
                ),  # fmt: skip
                _n(
                    "alert",
                    "action.email",
                    "Alert me",
                    to=OWNER,
                    subject="URGENT {{ steps.sort.category | lower }} ticket {{ steps.sort.ticket_no }} from "
                    "{{ trigger.body.name }}",
                    body="{{ trigger.body.name }} ({{ trigger.body.email }}) wrote:\n\n{{ trigger.body.subject }}\n"
                    "{{ trigger.body.message }}\n\nThey were told to expect a reply within 4 business hours.",
                ),  # fmt: skip
            ],
            "edges": [
                _e("ticket", "sort"),
                _e("sort", "log"),
                _e("log", "acknowledge"),
                _e("acknowledge", "is_urgent"),
                _e("is_urgent", "alert", "true"),
            ],  # fmt: skip
        },
    },
    {
        "key": "overdue_invoices",
        "name": "Overdue invoice reminders",
        "category": "Finance",
        "use_case": "UC-12",
        "description": "Every day at 10 AM IST, read your invoice sheet (Invoice, Customer, Email, Amount, Due date, "
        "Status, Last reminded). Unpaid invoices get a polite reminder; after 15 days a firmer one, and you're "
        "told. Paid or Disputed ones are skipped, and nobody is reminded twice in a day.",
        "apps": ["Schedule", "Google Sheets", "Email"],
        "goals": ["payments_invoices", "reminders_followups"],
        "needs": ["google"],
        "sample_input": {},
        "definition": {
            "nodes": [
                _n("daily", "trigger.schedule", "Every day at 10 AM", frequency="daily", time="10:00"),
                _n(
                    "invoices",
                    "sheets.get_rows",
                    "Read the invoice sheet",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                ),  # fmt: skip
                _n(
                    "each_invoice", "logic.loop", "For each invoice", items="{{ steps.invoices.rows }}", max_items=200
                ),  # fmt: skip
                _n(
                    "is_due",
                    "logic.filter",
                    "Unpaid, overdue, not reminded today",
                    match="all",
                    rules=[
                        {"left": "{{ item.Status }}", "operator": "not_equals", "right": "Paid"},
                        {"left": "{{ item.Status }}", "operator": "not_equals", "right": "Disputed"},
                        {"left": "{{ item.Email }}", "operator": "is_not_empty", "right": ""},
                        {"left": "{{ item['Due date'] | days_since }}", "operator": "at_least", "right": "1"},
                        {
                            "left": "{{ (item['Last reminded'] | days_since) != 0 }}",
                            "operator": "equals",
                            "right": "true",
                        },
                    ],
                    stop_reason="Paid, disputed, not yet due, or already reminded today",
                ),  # fmt: skip
                _n(
                    "how_late",
                    "logic.condition",
                    "Overdue 15 days or more?",
                    rules=[{"left": "{{ item['Due date'] | days_since }}", "operator": "at_least", "right": "15"}],
                ),
                _n(
                    "gentle",
                    "action.email",
                    "Send a polite reminder",
                    to="{{ item.Email }}",
                    reply_to=OWNER,
                    subject="Reminder: invoice {{ item.Invoice }} for {{ item.Amount | inr }}",
                    body="Hi {{ item.Customer }},\n\nA friendly reminder that invoice {{ item.Invoice }} for "
                    "{{ item.Amount | inr }} was due on {{ item['Due date'] }}. If you've already paid, please "
                    "ignore this and thank you!\n\nJust reply to this email with any questions.",
                ),  # fmt: skip
                _n(
                    "firm",
                    "action.email",
                    "Send a firmer reminder",
                    to="{{ item.Email }}",
                    reply_to=OWNER,
                    subject="Overdue: invoice {{ item.Invoice }} ({{ item['Due date'] | days_since }} days)",
                    body="Hi {{ item.Customer }},\n\nInvoice {{ item.Invoice }} for {{ item.Amount | inr }} is now "
                    "{{ item['Due date'] | days_since }} days overdue (due {{ item['Due date'] }}). Please arrange "
                    "payment, or reply to let us know if there's a problem with it.",
                ),  # fmt: skip
                _n(
                    "tell_owner",
                    "action.email",
                    "Tell me",
                    to=OWNER,
                    subject="{{ item.Customer }}: {{ item.Amount | inr }} overdue {{ item['Due date'] | days_since }} "
                    "days",
                    body="A firmer reminder went to {{ item.Customer }} ({{ item.Email }}) for invoice "
                    "{{ item.Invoice }}.{% if (item['Due date'] | days_since) >= 30 %}\n\nIt's over 30 days "
                    "overdue: time for a phone call.{% endif %}",
                ),  # fmt: skip
                _n(
                    "mark",
                    "sheets.update_row",
                    "Note the reminder in the sheet",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    match_column="Invoice",
                    match_value="{{ item.Invoice }}",
                    values=[{"key": "Last reminded", "value": "{{ today }}"}],
                    add_if_missing=False,
                ),  # fmt: skip
            ],
            "edges": [
                _e("daily", "invoices"),
                _e("invoices", "each_invoice"),
                _e("each_invoice", "is_due", "each"),
                _e("is_due", "how_late"),
                _e("how_late", "gentle", "false"),
                _e("how_late", "firm", "true"),
                _e("firm", "tell_owner"),
                _e("gentle", "mark"),
                _e("tell_owner", "mark"),
            ],  # fmt: skip
        },
    },
    {
        "key": "employee_onboarding",
        "name": "Employee onboarding",
        "category": "HR",
        "use_case": "UC-21",
        "description": "When a new hire is added, ask IT for their accounts, send the manager a checklist and the "
        "hire a welcome note, all at once. Then check in on day 1 and day 7, timed from the start date.",
        "apps": ["Webhook", "Email", "Delay"],
        "goals": ["hr_approvals"],
        "sample_input": {
            "name": "Sneha Iyer",
            "email": "sneha@example.com",
            "role": "Customer support executive",
            "manager_email": "manager@example.com",
            "start_date": "2027-01-04",
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n("hired", "trigger.webhook", "New hire added"),
                _n(
                    "it",
                    "action.email",
                    "Ask IT for accounts",
                    to=OWNER,
                    subject="Accounts needed for {{ trigger.body.name }} by {{ trigger.body.start_date | date_ist }}",
                    body="Please set up email, chat and tool accounts for {{ trigger.body.name }} "
                    "({{ trigger.body.role }}), starting {{ trigger.body.start_date | date_ist }}.",
                ),  # fmt: skip
                _n(
                    "checklist",
                    "action.email",
                    "Send the manager a checklist",
                    to="{{ trigger.body.manager_email }}",
                    subject="Onboarding checklist for {{ trigger.body.name }}",
                    body="{{ trigger.body.name }} joins as {{ trigger.body.role }} on "
                    "{{ trigger.body.start_date | date_ist }}.\n\nBefore day 1:\n- Plan their first week\n"
                    "- Pick a buddy\n- Share the team calendar\n\nOn day 1:\n- Welcome meeting\n- Walk through tools"
                    "\n- Set 30-day goals",
                ),  # fmt: skip
                _n(
                    "welcome",
                    "action.email",
                    "Welcome the new hire",
                    to="{{ trigger.body.email }}",
                    reply_to="{{ trigger.body.manager_email }}",
                    subject="Welcome aboard, {{ trigger.body.name }}!",
                    body="Hi {{ trigger.body.name }},\n\nWe're delighted you're joining us as "
                    "{{ trigger.body.role }}. See you on {{ trigger.body.start_date | date_ist }} at 9:30 AM. "
                    "Reply to this email if you have any questions before then.",
                ),  # fmt: skip
                _n(
                    "until_day1",
                    "logic.delay",
                    "Wait for day 1",
                    mode="until",
                    until="{{ trigger.body.start_date }} 09:00",
                ),  # fmt: skip
                _n(
                    "day1",
                    "action.email",
                    "Day 1 reminder",
                    to="{{ trigger.body.manager_email }}",
                    subject="{{ trigger.body.name }} starts today",
                    body="{{ trigger.body.name }} starts today as {{ trigger.body.role }}. Don't forget the welcome "
                    "meeting and the tools walkthrough.",
                ),  # fmt: skip
                _n(
                    "until_day7",
                    "logic.delay",
                    "Wait a week",
                    mode="until",
                    until="{{ trigger.body.start_date | add_days(7) }} 10:00",
                ),  # fmt: skip
                _n(
                    "day7",
                    "action.email",
                    "Week 1 check-in",
                    to="{{ trigger.body.manager_email }}",
                    cc="{{ trigger.body.email }}",
                    subject="Week 1 check-in: {{ trigger.body.name }}",
                    body="It's been a week since {{ trigger.body.name }} started. A good time for a short check-in: "
                    "what's going well, what's confusing, and is anything still missing?",
                ),  # fmt: skip
            ],
            "edges": [
                _e("hired", "it"),
                _e("hired", "checklist"),
                _e("hired", "welcome"),
                _e("welcome", "until_day1"),
                _e("until_day1", "day1"),
                _e("day1", "until_day7"),
                _e("until_day7", "day7"),
            ],  # fmt: skip
        },
    },
    {
        "key": "event_registration",
        "name": "Event registration and reminders",
        "category": "Education and clubs",
        "use_case": "UC-23",
        "description": "Registrations go into your attendee sheet with a ticket code. Repeat sign-ups are ignored, "
        "and once the event is full people go on a waitlist. Confirmed attendees get reminders a day and two "
        "hours before, unless you've marked them Cancelled.",
        "apps": ["Webhook", "Google Sheets", "Email", "Delay"],
        "goals": ["events_clubs", "reminders_followups"],
        "needs": ["google"],
        "sample_input": {
            "name": "Kavya Nair",
            "email": "kavya@example.com",
            "phone": "98765 43210",
            "event": "Diwali Mela 2026",
            "event_date": "2026-12-24T17:00:00+05:30",
            "capacity": 100,
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n("registered", "trigger.webhook", "Registration form submitted"),
                _n(
                    "already",
                    "sheets.find_row",
                    "Already registered?",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    match_column="Email",
                    match_value="{{ trigger.body.email }}",
                ),  # fmt: skip
                _n(
                    "attendees",
                    "sheets.get_rows",
                    "Count the confirmed seats",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                ),  # fmt: skip
                _n(
                    "has_seat",
                    "logic.condition",
                    "Seats left?",
                    rules=[
                        {
                            "left": "{{ steps.attendees.rows | selectattr('Status', 'equalto', 'Confirmed') | list "
                            "| length }}",
                            "operator": "less_than",
                            "right": "{{ trigger.body.capacity | default(100, true) }}",
                        }
                    ],
                ),  # fmt: skip
                _n(
                    "confirm_row",
                    "sheets.add_row",
                    "Add to the attendee list",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    values=[
                        {"key": "Ticket", "value": "EV-{{ run.id[4:] }}"},
                        {"key": "Registered", "value": "{{ now | datetime_ist }}"},
                        {"key": "Name", "value": "{{ trigger.body.name }}"},
                        {"key": "Email", "value": "{{ trigger.body.email }}"},
                        {"key": "Phone", "value": "{{ trigger.body.phone | phone_in }}"},
                        {"key": "Status", "value": "Confirmed"},
                    ],
                ),  # fmt: skip
                _n(
                    "confirm_mail",
                    "action.email",
                    "Send the confirmation",
                    to="{{ trigger.body.email }}",
                    reply_to=OWNER,
                    subject="You're registered for {{ trigger.body.event }} (EV-{{ run.id[4:] }})",
                    body="Hi {{ trigger.body.name }},\n\nYou're in! {{ trigger.body.event }} is on "
                    "{{ trigger.body.event_date | datetime_ist }}. Your ticket code is EV-{{ run.id[4:] }}.\n\n"
                    "We'll send you a reminder before it starts.",
                ),  # fmt: skip
                _n(
                    "early",
                    "logic.condition",
                    "Registered at least a day ahead?",
                    rules=[
                        {"left": "{{ trigger.body.event_date | days_until }}", "operator": "at_least", "right": "1"}
                    ],
                ),
                _n(
                    "until_day_before",
                    "logic.delay",
                    "Wait until the day before",
                    mode="until",
                    until="{{ trigger.body.event_date | add_days(-1) }} 10:00",
                ),  # fmt: skip
                _n(
                    "still_on_1",
                    "sheets.find_row",
                    "Still coming?",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    match_column="Email",
                    match_value="{{ trigger.body.email }}",
                ),  # fmt: skip
                _n(
                    "not_cancelled_1",
                    "logic.filter",
                    "Not cancelled",
                    rules=[{"left": "{{ steps.still_on_1.row.Status }}", "operator": "equals", "right": "Confirmed"}],
                    stop_reason="Registration was cancelled",
                ),  # fmt: skip
                _n(
                    "remind_day",
                    "action.email",
                    "Remind them the day before",
                    to="{{ trigger.body.email }}",
                    subject="Tomorrow: {{ trigger.body.event }}",
                    body="Hi {{ trigger.body.name }},\n\nSee you tomorrow at {{ trigger.body.event }}, "
                    "{{ trigger.body.event_date | datetime_ist }}. Your ticket code is EV-{{ run.id[4:] }}.",
                ),  # fmt: skip
                _n(
                    "until_2h",
                    "logic.delay",
                    "Wait until 2 hours before",
                    mode="until",
                    until="{{ trigger.body.event_date | add_hours(-2) }}",
                ),  # fmt: skip
                _n(
                    "still_on_2",
                    "sheets.find_row",
                    "Still coming? (again)",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    match_column="Email",
                    match_value="{{ trigger.body.email }}",
                ),  # fmt: skip
                _n(
                    "not_cancelled_2",
                    "logic.filter",
                    "Not cancelled (again)",
                    rules=[{"left": "{{ steps.still_on_2.row.Status }}", "operator": "equals", "right": "Confirmed"}],
                    stop_reason="Registration was cancelled",
                ),  # fmt: skip
                _n(
                    "remind_2h",
                    "action.email",
                    "Remind them 2 hours before",
                    to="{{ trigger.body.email }}",
                    subject="Starting soon: {{ trigger.body.event }}",
                    body="Hi {{ trigger.body.name }},\n\n{{ trigger.body.event }} starts in about 2 hours. "
                    "Show ticket code EV-{{ run.id[4:] }} at the entrance.",
                ),  # fmt: skip
                _n(
                    "waitlist_row",
                    "sheets.add_row",
                    "Add to the waitlist",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="",
                    values=[
                        {"key": "Ticket", "value": "WL-{{ run.id[4:] }}"},
                        {"key": "Registered", "value": "{{ now | datetime_ist }}"},
                        {"key": "Name", "value": "{{ trigger.body.name }}"},
                        {"key": "Email", "value": "{{ trigger.body.email }}"},
                        {"key": "Phone", "value": "{{ trigger.body.phone | phone_in }}"},
                        {"key": "Status", "value": "Waitlist"},
                    ],
                ),  # fmt: skip
                _n(
                    "waitlist_mail",
                    "action.email",
                    "Tell them they're on the waitlist",
                    to="{{ trigger.body.email }}",
                    reply_to=OWNER,
                    subject="You're on the waitlist for {{ trigger.body.event }}",
                    body="Hi {{ trigger.body.name }},\n\n{{ trigger.body.event }} is full right now, so you're on "
                    "the waitlist. We'll email you if a seat opens up.",
                ),  # fmt: skip
            ],
            "edges": [
                _e("registered", "already"),
                _e("already", "attendees", "not_found"),
                _e("attendees", "has_seat"),
                _e("has_seat", "confirm_row", "true"),
                _e("confirm_row", "confirm_mail"),
                _e("confirm_mail", "early"),
                _e("early", "until_day_before", "true"),
                _e("early", "until_2h", "false"),  # same-day sign-ups skip the "see you tomorrow" email
                _e("until_day_before", "still_on_1"),
                _e("still_on_1", "not_cancelled_1", "found"),
                _e("not_cancelled_1", "remind_day"),
                _e("remind_day", "until_2h"),
                _e("until_2h", "still_on_2"),
                _e("still_on_2", "not_cancelled_2", "found"),
                _e("not_cancelled_2", "remind_2h"),
                _e("has_seat", "waitlist_row", "false"),
                _e("waitlist_row", "waitlist_mail"),
            ],  # fmt: skip
        },
    },
    {
        "key": "leave_approval",
        "name": "Leave request approval",
        "category": "HR",
        "use_case": "UC-22",
        "description": "A leave request checks the person's balance in your sheet (tab “Leave balances”: Email, Name, "
        "Balance), then asks their manager to approve. Reminder after 2 days, passed to a backup after 4. "
        "On approval the balance is updated and the employee is told; nothing is ever rejected automatically.",
        "apps": ["Webhook", "Google Sheets", "Email", "Approval"],
        "goals": ["hr_approvals"],
        "needs": ["google"],
        "sample_input": {
            "name": "Sneha Iyer",
            "email": "sneha@example.com",
            "manager_email": "manager@example.com",
            "backup_email": "hr@example.com",
            "from": "2027-01-06",
            "to": "2027-01-08",
            "days": 3,
            "reason": "Family function in Madurai",
        },  # fmt: skip
        "definition": {
            "nodes": [
                _n("request", "trigger.webhook", "Leave request submitted"),
                _n(
                    "balance",
                    "sheets.find_row",
                    "Look up their leave balance",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="Leave balances",
                    match_column="Email",
                    match_value="{{ trigger.body.email }}",
                ),  # fmt: skip
                _n(
                    "enough",
                    "logic.condition",
                    "Enough leave left?",
                    rules=[
                        {
                            "left": "{{ steps.balance.row.Balance }}",
                            "operator": "at_least",
                            "right": "{{ trigger.body.days }}",
                        }
                    ],
                ),  # fmt: skip
                _n(
                    "ask",
                    "logic.approval",
                    "Ask the manager",
                    title="Leave for {{ trigger.body.name }}: {{ trigger.body.days }} days "
                    "({{ trigger.body.from | date_ist }} to {{ trigger.body.to | date_ist }})",
                    details="{{ trigger.body.name }} ({{ trigger.body.email }}) asked for leave.\n"
                    "Reason: {{ trigger.body.reason }}\n"
                    "Balance before this request: {{ steps.balance.row.Balance }} days.",
                    approver="{{ trigger.body.manager_email }}",
                    backup="{{ trigger.body.backup_email }}",
                    remind_after_hours=48,
                    escalate_after_hours=96,
                    expire_after_hours=168,
                ),  # fmt: skip
                _n(
                    "deduct",
                    "sheets.update_row",
                    "Update the balance",
                    connection_id=GOOGLE,
                    spreadsheet="",
                    tab="Leave balances",
                    match_column="Email",
                    match_value="{{ trigger.body.email }}",
                    values=[
                        {
                            "key": "Balance",
                            "value": "{{ '%g' | format((steps.balance.row.Balance | float) - "
                            "(trigger.body.days | float)) }}",
                        }
                    ],
                    add_if_missing=False,
                ),  # fmt: skip
                _n(
                    "approved_mail",
                    "action.email",
                    "Tell the employee it's approved",
                    to="{{ trigger.body.email }}",
                    reply_to="{{ trigger.body.manager_email }}",
                    subject="Your leave from {{ trigger.body.from | date_ist }} is approved",
                    body="Hi {{ trigger.body.name }},\n\n{{ steps.ask.decided_by }} approved your leave from "
                    "{{ trigger.body.from | date_ist }} to {{ trigger.body.to | date_ist }} ({{ trigger.body.days }} "
                    "days).{% if steps.ask.comment %}\n\nTheir note: {{ steps.ask.comment }}{% endif %}\n\nLeave left: "
                    "{{ '%g' | format((steps.balance.row.Balance | float) - (trigger.body.days | float)) }} days.",
                ),  # fmt: skip
                _n(
                    "rejected_mail",
                    "action.email",
                    "Tell the employee it's declined",
                    to="{{ trigger.body.email }}",
                    reply_to="{{ trigger.body.manager_email }}",
                    subject="Your leave request for {{ trigger.body.from | date_ist }} was declined",
                    body="Hi {{ trigger.body.name }},\n\n{{ steps.ask.decided_by }} declined your leave request "
                    "for {{ trigger.body.from | date_ist }} to {{ trigger.body.to | date_ist }}."
                    "{% if steps.ask.comment %}\n\nTheir note: {{ steps.ask.comment }}{% endif %}\n\n"
                    "Your balance is unchanged. Reply to talk it over.",
                ),  # fmt: skip
                _n(
                    "no_decision",
                    "action.email",
                    "Flag that nobody decided",
                    to=OWNER,
                    cc="{{ trigger.body.email }}",
                    subject="No decision on leave for {{ trigger.body.name }}",
                    body="Nobody approved or declined {{ trigger.body.name }}'s leave request "
                    "({{ trigger.body.from | date_ist }} to {{ trigger.body.to | date_ist }}) within 7 days, even "
                    "after a reminder and passing it to the backup. Please follow up in person.",
                ),  # fmt: skip
                _n(
                    "short",
                    "action.email",
                    "Tell the employee the balance is too low",
                    to="{{ trigger.body.email }}",
                    subject="Not enough leave balance for {{ trigger.body.days }} days",
                    body="Hi {{ trigger.body.name }},\n\nYou asked for {{ trigger.body.days }} days, but your "
                    "balance is {{ steps.balance.row.Balance }} days, so the request wasn't sent to your manager. "
                    "Reply if you think the balance is wrong.",
                ),  # fmt: skip
                _n(
                    "unknown_person",
                    "action.email",
                    "Flag an unknown employee",
                    to=OWNER,
                    subject="Leave request from {{ trigger.body.email }}: not in the balance sheet",
                    body="{{ trigger.body.name }} ({{ trigger.body.email }}) asked for leave, but there's no row "
                    "for them in “Leave balances”. Add them and ask them to submit again.",
                ),  # fmt: skip
            ],
            "edges": [
                _e("request", "balance"),
                _e("balance", "enough", "found"),
                _e("balance", "unknown_person", "not_found"),
                _e("enough", "ask", "true"),
                _e("enough", "short", "false"),
                _e("ask", "deduct", "approved"),
                _e("deduct", "approved_mail"),
                _e("ask", "rejected_mail", "rejected"),
                _e("ask", "no_decision", "expired"),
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
