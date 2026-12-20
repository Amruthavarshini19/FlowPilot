"""Every launch template is checked end to end against the engine, a local Google Sheets stand-in and the
real email code path. (On top of this, each one is run for real against Google and Gmail.)"""

from datetime import timedelta

from app.engine import clock
from app.engine.templates import TEMPLATES
from app.engine.templating import IST
from app.services import email
from tests.engine_helpers import add_google_connection, api, hook, run_detail, steps_by_node, tick

SID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
URL = f"https://docs.google.com/spreadsheets/d/{SID}/edit"
OWNER = "priya@madrasthreads.in"


def _from_template(client, ws, key: str) -> dict:
    """Create from a template, paste the sheet link into every Sheets step, publish."""
    res = client.post(f"{api(ws)}/workflows", json={"template_key": key})
    assert res.status_code == 201, res.text
    wf = res.json()
    d = wf["draft_definition"]
    for n in d["nodes"]:
        if n["type"].startswith("sheets."):
            n["config"]["spreadsheet"] = URL
        if n["type"] == "action.http" and not n["config"].get("url"):
            n["config"]["url"] = "https://example.com/api"  # the user's own URL
    res = client.patch(f"{api(ws)}/workflows/{wf['id']}", json={"definition": d})
    assert res.json()["issues"] == [], res.json()["issues"]
    res = client.post(f"{api(ws)}/workflows/{wf['id']}/publish", json={})
    assert res.status_code == 200, res.text
    return res.json()


def _today(days: int = 0) -> str:
    return (clock.now().astimezone(IST).date() + timedelta(days=days)).isoformat()


def _sent(subject_start: str) -> list:
    return [m for m in email.outbox if m.subject.startswith(subject_start)]


def test_every_template_is_valid_once_the_sheet_is_chosen(client, ws, fake_google):
    add_google_connection(ws)
    assert len(TEMPLATES) >= 13
    for t in TEMPLATES:
        wf = _from_template(client, ws, t["key"])
        assert wf["active_version"] == 1, t["key"]


def test_support_triage(client, ws, fake_google, frozen):
    add_google_connection(ws)
    head = ["Ticket", "Received", "Name", "Email", "Subject", "Category", "Urgency", "Status"]
    fake_google.sheets[SID] = {"Tickets": [head]}
    wf = _from_template(client, ws, "support_triage")
    email.outbox.clear()

    urgent = hook(client, wf, {"name": "Arjun", "email": "arjun@example.com", "subject": "Refund not received",
                               "message": "Returned 10 days ago. Urgent please."}).json()  # fmt: skip
    calm = hook(client, wf, {"name": "Meera", "email": "meera@example.com", "subject": "Question",
                             "message": "Do you stitch blouses?"}).json()  # fmt: skip
    for r in (urgent, calm):
        assert run_detail(client, ws, r["run_id"])["status"] == "succeeded"
    rows = fake_google.sheets[SID]["Tickets"]
    assert rows[1][0] == "T-" + urgent["run_id"][4:]
    assert rows[1][5:] == ["Billing", "Urgent", "Open"]
    assert rows[2][5:] == ["Unclassified", "Normal", "Open"]  # never dropped
    acks = _sent("We got your request")
    assert {m.to for m in acks} == {"arjun@example.com", "meera@example.com"}
    assert "4 business hours" in acks[0].text and "1 business day" in acks[1].text
    alerts = _sent("URGENT")
    assert len(alerts) == 1 and alerts[0].to == OWNER and "billing ticket" in alerts[0].subject


def test_overdue_invoice_reminders(client, ws, fake_google, frozen):
    add_google_connection(ws)
    head = ["Invoice", "Customer", "Email", "Amount", "Due date", "Status", "Last reminded"]
    fake_google.sheets[SID] = {"Invoices": [
        head,
        ["INV-1", "Kavya", "kavya@example.com", "1250", _today(-3), "Unpaid", ""],
        ["INV-2", "Arjun", "arjun@example.com", "48000", _today(-20), "Unpaid", ""],
        ["INV-3", "Meera", "meera@example.com", "900", _today(-40), "Paid", ""],
        ["INV-4", "Ravi", "ravi@example.com", "700", _today(-10), "Disputed", ""],
        ["INV-5", "Sana", "sana@example.com", "300", _today(1), "Unpaid", ""],  # not due yet
        ["INV-6", "Dev", "dev@example.com", "500", _today(-5), "Unpaid", _today()],  # reminded today
    ]}  # fmt: skip
    wf = _from_template(client, ws, "overdue_invoices")
    email.outbox.clear()

    res = client.post(f"{api(ws)}/workflows/{wf['id']}/run", json={"body": {}})
    run = run_detail(client, ws, res.json()["short_id"])
    assert run["status"] == "succeeded" and not run["needs_attention"], run
    assert [m.to for m in _sent("Reminder: invoice")] == ["kavya@example.com"]
    assert "₹1,250" in _sent("Reminder: invoice")[0].subject
    firm = _sent("Overdue: invoice INV-2")
    assert len(firm) == 1 and "(20 days)" in firm[0].subject
    owner = _sent("Arjun: ₹48,000 overdue 20 days")
    assert len(owner) == 1 and owner[0].to == OWNER and "phone call" not in owner[0].text
    rows = fake_google.sheets[SID]["Invoices"]
    reminded = {r[0] for r in rows[1:] if r[6] and r[0] != "INV-6"}
    assert reminded == {"INV-1", "INV-2"}

    email.outbox.clear()  # same day again: nobody is reminded twice
    client.post(f"{api(ws)}/workflows/{wf['id']}/run", json={"body": {}})
    assert email.outbox == []


def test_employee_onboarding_follows_the_start_date(client, ws, frozen):
    wf = _from_template(client, ws, "employee_onboarding")
    email.outbox.clear()
    start = _today(3)
    run_id = hook(client, wf, {"name": "Sneha", "email": "sneha@example.com", "role": "Support executive",
                               "manager_email": "lead@example.com", "start_date": start}).json()["run_id"]  # fmt: skip
    run = run_detail(client, ws, run_id)
    assert run["status"] == "waiting"
    assert {m.to for m in email.outbox} == {OWNER, "lead@example.com", "sneha@example.com"}  # all three at once

    frozen.advance(days=2)
    tick()
    assert _sent("Sneha starts today") == []
    frozen.advance(days=2)  # past 9 AM on the start date
    tick()
    assert len(_sent("Sneha starts today")) == 1
    assert run_detail(client, ws, run_id)["status"] == "waiting"
    frozen.advance(days=7)
    tick()
    week = _sent("Week 1 check-in")
    assert len(week) == 1 and week[0].cc == "sneha@example.com"
    assert run_detail(client, ws, run_id)["status"] == "succeeded"


def test_event_registration_dedupes_waitlists_and_skips_cancelled(client, ws, fake_google, frozen):
    add_google_connection(ws)
    fake_google.sheets[SID] = {"Attendees": [["Ticket", "Registered", "Name", "Email", "Phone", "Status"]]}
    wf = _from_template(client, ws, "event_registration")
    email.outbox.clear()
    event_at = f"{_today(3)}T17:00:00+05:30"

    def register(name):
        body = {"name": name, "email": f"{name.lower()}@example.com", "phone": "9876543210",
                "event": "Diwali Mela", "event_date": event_at, "capacity": 2}  # fmt: skip
        return hook(client, wf, body).json()["run_id"]

    kavya = register("Kavya")
    again = register("Kavya")  # repeat sign-up
    arjun = register("Arjun")
    meera = register("Meera")  # event full
    rows = fake_google.sheets[SID]["Attendees"]
    assert [(r[2], r[5]) for r in rows[1:]] == [("Kavya", "Confirmed"), ("Arjun", "Confirmed"),
                                                ("Meera", "Waitlist")]  # fmt: skip
    assert rows[1][4] == "+919876543210"
    assert run_detail(client, ws, again)["status"] == "succeeded"
    assert steps_by_node(run_detail(client, ws, again))[("already", None)]["handle"] == "found"
    assert len(_sent("You're registered")) == 2 and len(_sent("You're on the waitlist")) == 1
    assert run_detail(client, ws, meera)["status"] == "succeeded"
    assert run_detail(client, ws, kavya)["status"] == "waiting"

    rows[1][5] = "Cancelled"  # Kavya drops out
    frozen.advance(days=2, hours=12)  # past 10 AM the day before
    tick()
    assert [m.to for m in _sent("Tomorrow: Diwali Mela")] == ["arjun@example.com"]
    k = run_detail(client, ws, kavya)
    assert k["status"] == "succeeded"
    assert steps_by_node(k)[("not_cancelled_1", None)]["output"]["stopped"] == "Registration was cancelled"

    frozen.advance(days=1)  # past 3 PM on the day
    tick()
    assert [m.to for m in _sent("Starting soon")] == ["arjun@example.com"]
    assert run_detail(client, ws, arjun)["status"] == "succeeded"


def test_date_filters_read_indian_dates(frozen):
    from app.engine import templating as t

    today = clock.now().astimezone(IST).date()
    assert t.days_since(today.isoformat()) == 0
    assert t.days_since((today - timedelta(days=5)).strftime("%d/%m/%Y")) == 5  # day first, as typed in India
    assert t.days_since((today - timedelta(days=2)).strftime("%d %b %Y")) == 2
    assert t.days_until((today + timedelta(days=4)).isoformat()) == 4
    assert t.days_since("") is None and t.days_since("soon") is None
    assert t.add_days("2026-12-31", 1) == "2027-01-01"
    assert t.add_hours("2026-12-24T17:00:00+05:30", -2) == "2026-12-24T15:00+05:30"
    assert t.add_hours("2026-12-24 17:00", -2) == "2026-12-24T15:00+05:30"  # plain time means IST
    assert t.render("{{ d | days_since }}", {"d": today.isoformat()}) == "0"


def test_same_day_registration_skips_the_day_before_reminder(client, ws, fake_google, frozen):
    add_google_connection(ws)
    fake_google.sheets[SID] = {"Attendees": [["Ticket", "Registered", "Name", "Email", "Phone", "Status"]]}
    # Start at 9 AM IST so "5 hours from now" is still today whenever the suite runs.
    now_ist = clock.now().astimezone(IST)
    frozen.advance(seconds=(now_ist.replace(hour=9, minute=0, second=0, microsecond=0) - now_ist).total_seconds())
    wf = _from_template(client, ws, "event_registration")
    email.outbox.clear()
    later_today = (clock.now() + timedelta(hours=5)).astimezone(IST).isoformat(timespec="minutes")
    body = {"name": "Sana", "email": "sana@example.com", "phone": "9876543210", "event": "Open mic",
            "event_date": later_today, "capacity": 10}  # fmt: skip
    run_id = hook(client, wf, body).json()["run_id"]
    assert run_detail(client, ws, run_id)["status"] == "waiting"
    assert _sent("Tomorrow") == []  # never "see you tomorrow" for an event later today
    frozen.advance(hours=3, minutes=1)
    tick()
    assert [m.to for m in _sent("Starting soon")] == ["sana@example.com"]
