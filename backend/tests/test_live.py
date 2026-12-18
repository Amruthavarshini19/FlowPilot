"""Live run updates over server-sent events."""

import json
import threading
import time

import pytest

from app.api.v1 import live as live_api
from app.services import email
from tests.conftest import create_workspace, verified_user
from tests.engine_helpers import api, hook, make_workflow, tick

SIMPLE = {
    "nodes": [
        {"id": "start", "type": "trigger.webhook", "name": "Hook", "config": {}},
        {"id": "tidy", "type": "data.set", "name": "Tidy", "config": {"fields": [{"key": "x", "value": "1"}]}},
    ],
    "edges": [{"source": "start", "target": "tidy"}],
}


@pytest.fixture
def short_streams(monkeypatch):
    monkeypatch.setattr(live_api, "MAX_STREAM_SECONDS", 3)


def _events(text: str) -> list[tuple[str, object]]:
    out = []
    for block in text.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line and not line.startswith(":"))
        if "event" in lines:
            out.append((lines["event"], json.loads(lines["data"])))
    return out


def _later(seconds: float, fn) -> threading.Thread:
    def go():
        time.sleep(seconds)
        fn()

    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t


def test_finished_run_sends_its_state_and_ends(client, ws, short_streams):
    wf = make_workflow(client, ws, definition=SIMPLE, publish=False)
    run_id = client.post(f"{api(ws)}/workflows/{wf['id']}/test", json={"body": {"x": 1}}).json()["short_id"]
    started = time.monotonic()
    res = client.get(f"{api(ws)}/runs/{run_id}/events")
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/event-stream")
    events = _events(res.text)
    assert [e for e, _ in events] == ["run", "end"]
    assert events[0][1]["short_id"] == run_id and events[0][1]["steps"]
    assert time.monotonic() - started < 2  # closed straight away, didn't wait for the time limit


def test_waiting_run_streams_each_change(client, ws, frozen, short_streams):
    wf = make_workflow(client, ws, template="lead_followup")
    email.outbox.clear()
    run_id = hook(client, wf, {"name": "Arjun", "email": "arjun@example.com"}).json()["run_id"]

    def wake():
        frozen.advance(days=2, minutes=1)
        tick()

    t = _later(0.7, wake)
    res = client.get(f"{api(ws)}/runs/{run_id}/events")
    t.join()
    events = _events(res.text)
    statuses = [d["status"] for e, d in events if e == "run"]
    assert statuses[0] == "waiting" and statuses[-1] == "succeeded"
    assert events[-1] == ("end", {"status": "succeeded"})
    final = [d for e, d in events if e == "run"][-1]
    assert [s["status"] for s in final["steps"]][-1] == "succeeded"


def test_workspace_stream_announces_new_runs(client, ws, short_streams):
    wf = make_workflow(client, ws, definition=SIMPLE)
    fired = {}
    _later(0.7, lambda: fired.setdefault("run", hook(client, wf, {"x": 1}).json()["run_id"]))
    res = client.get(f"{api(ws)}/events")
    events = _events(res.text)
    assert events[0] == ("ready", {})
    changed = [r["run_id"] for e, d in events if e == "runs" for r in d]
    assert fired["run"][4:].lower() in {c[:8] for c in changed}


def test_streams_need_a_member_login(client, ws):
    other = client.__class__(client.app)
    assert other.get(f"{api(ws)}/events").status_code == 401
    verified_user(other, "stranger@example.com", "Stranger")
    create_workspace(other, "Elsewhere")
    assert other.get(f"{api(ws)}/events").status_code == 404
    assert other.get(f"{api(ws)}/runs/run_00000000/events").status_code == 404
