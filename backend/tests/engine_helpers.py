"""Shared helpers for engine tests: a real local HTTP server and a controllable clock."""

import json
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.engine import clock, executor
from app.engine.sweeper import sweep
from tests.conftest import create_workspace, verified_user


class FakeApi:
    """A real HTTP server on 127.0.0.1. Queue responses with .respond(status, body, delay)."""

    def __init__(self):
        self.responses: list[tuple[int, object, float]] = []
        self.requests: list[dict] = []
        api = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("content-length") or 0)
                body = self.rfile.read(length).decode() if length else ""
                api.requests.append({"method": self.command, "path": self.path, "body": body,
                                     "headers": dict(self.headers)})  # fmt: skip
                status, payload, delay = api.responses.pop(0) if api.responses else (200, {"ok": True}, 0)
                if delay:
                    time.sleep(delay)
                data = json.dumps(payload).encode()
                try:
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _handle

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def respond(self, status: int, body: object = None, delay: float = 0) -> None:
        self.responses.append((status, body if body is not None else {}, delay))

    def close(self):
        self.server.shutdown()


@pytest.fixture
def fake_api():
    api = FakeApi()
    yield api
    api.close()


class Clock:
    def __init__(self, monkeypatch):
        self.offset = timedelta()
        real = clock.now.__wrapped__ if hasattr(clock.now, "__wrapped__") else clock.now
        monkeypatch.setattr(clock, "now", lambda: real() + self.offset)

    def advance(self, **kw):
        self.offset += timedelta(**kw)


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(executor, "_sleep", lambda s: None)  # loop retries don't really wait
    return Clock(monkeypatch)


@pytest.fixture
def ws(client):
    verified_user(client)
    w = create_workspace(client)
    return w["id"]


def api(ws_id: str) -> str:
    return f"/api/v1/workspaces/{ws_id}"


def make_workflow(client, ws_id, *, template=None, definition=None, name=None, publish=True) -> dict:
    res = client.post(f"{api(ws_id)}/workflows", json={"template_key": template, "definition": definition,
                                                        "name": name})  # fmt: skip
    assert res.status_code == 201, res.text
    wf = res.json()
    if publish:
        res = client.post(f"{api(ws_id)}/workflows/{wf['id']}/publish", json={})
        assert res.status_code == 200, res.text
        wf = res.json()
    return wf


def hook(client, wf: dict, body=None, headers=None, raw: bytes | None = None):
    path = "/api/v1/hooks/" + wf["webhook_url"].rsplit("/", 1)[1]
    if raw is not None:
        return client.post(path, content=raw, headers=headers or {})
    return client.post(path, json=body or {}, headers=headers or {})


def run_detail(client, ws_id, run_id) -> dict:
    res = client.get(f"{api(ws_id)}/runs/{run_id}")
    assert res.status_code == 200, res.text
    return res.json()


def tick() -> dict:
    """One sweeper pass (what Celery beat does every 5 seconds)."""
    return sweep()


def steps_by_node(detail: dict) -> dict:
    return {(s["node_id"], s["item_index"]): s for s in detail["steps"]}


class FakeGoogle:
    """A local stand-in for Google's token and Sheets REST endpoints, holding sheets in memory."""

    def __init__(self):
        import re as _re
        from urllib.parse import parse_qs, unquote, urlsplit

        self.sheets: dict[str, dict[str, list[list]]] = {}
        self.revoked: set[str] = set()
        self.calls: list[str] = []
        self.valid_tokens = {"tok-1"}
        g = self

        def parse_range(path):
            raw = unquote(path.split("/values/", 1)[1].split("?")[0])
            raw = raw.split(":append")[0]
            tab, _, a1 = raw.partition("!")
            return tab.strip("'"), a1

        def user_entered(v):
            """Mimic how Sheets reads USER_ENTERED input, which is what bit us for real."""
            if not isinstance(v, str):
                return v
            if v.startswith("'"):
                return v[1:]  # apostrophe = keep as text
            if v.startswith("="):
                return "FORMULA:" + v
            if _re.fullmatch(r"[+-]?\d+(\.\d+)?", v):
                return str(float(v)).removesuffix(".0") if "." in v else str(int(v))  # loses + and leading 0
            return v

        g.user_entered = user_entered

        def col_index(letters):
            n = 0
            for ch in letters:
                n = n * 26 + (ord(ch) - 64)
            return n - 1

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status, payload):
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                n = int(self.headers.get("content-length") or 0)
                return self.rfile.read(n).decode() if n else ""

            def _handle(self):
                path = self.path
                body = self._body()
                g.calls.append(f"{self.command} {urlsplit(path).path}")
                if path.startswith("/token"):
                    form = {k: v[0] for k, v in parse_qs(body).items()}
                    if form.get("grant_type") == "refresh_token":
                        if form["refresh_token"] in g.revoked:
                            return self._send(400, {"error": "invalid_grant"})
                        g.valid_tokens.add("tok-refreshed")
                        return self._send(200, {"access_token": "tok-refreshed", "expires_in": 3600})
                    id_token = jwt_encode({"email": "amruthavpt@gmail.com"})
                    g.valid_tokens.add("tok-new")
                    return self._send(
                        200,
                        {
                            "access_token": "tok-new",
                            "refresh_token": "ref-new",
                            "expires_in": 3599,
                            "scope": "openid email https://www.googleapis.com/auth/spreadsheets",
                            "id_token": id_token,
                        },
                    )
                if self.headers.get("authorization", "").removeprefix("Bearer ") not in g.valid_tokens:
                    return self._send(401, {"error": {"message": "Invalid Credentials"}})
                m = _re.match(r"/spreadsheets/([^/?]+)", path)
                sid = m.group(1) if m else ""
                if sid not in g.sheets:
                    return self._send(404, {"error": {"message": "Requested entity was not found."}})
                book = g.sheets[sid]
                if "/values:batchUpdate" in path:
                    payload = json.loads(body or "{}")
                    assert payload.get("valueInputOption") == "USER_ENTERED"
                    for item in payload["data"]:
                        tab, _, a1 = item["range"].partition("!")
                        rows = book[tab.strip("'")]
                        cm = _re.fullmatch(r"([A-Z]+)(\d+)", a1)
                        col, n = col_index(cm.group(1)), int(cm.group(2))
                        while len(rows) < n:
                            rows.append([])
                        row = rows[n - 1]
                        while len(row) <= col:
                            row.append("")
                        row[col] = user_entered(item["values"][0][0])
                    return self._send(200, {"totalUpdatedCells": len(payload["data"])})
                if "/values/" not in path:
                    return self._send(200, {"sheets": [{"properties": {"title": t}} for t in book]})
                tab, a1 = parse_range(path)
                if tab not in book:
                    return self._send(400, {"error": {"message": f"Unable to parse range: {tab}"}})
                rows = book[tab]
                if self.command == "GET":
                    if a1 == "1:1":
                        return self._send(200, {"values": rows[:1]})
                    return self._send(200, {"values": rows})
                payload = json.loads(body or "{}")
                if self.command == "POST":  # append
                    rows.append([user_entered(v) for v in payload["values"][0]])
                    n = len(rows)
                    return self._send(200, {"updates": {"updatedRange": f"'{tab}'!A{n}:Z{n}"}})
                if self.command == "PUT":
                    n = int(_re.match(r"A(\d+)", a1).group(1))
                    while len(rows) < n:
                        rows.append([])
                    rows[n - 1] = [user_entered(v) for v in payload["values"][0]]
                    return self._send(200, {"updatedRange": f"'{tab}'!{a1}"})
                return self._send(405, {})

            do_GET = do_POST = do_PUT = _handle

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


def jwt_encode(claims: dict) -> str:
    import jwt as _jwt

    return _jwt.encode(claims, "google-signs-this", algorithm="HS256")


@pytest.fixture
def fake_google(monkeypatch):
    from app.core.config import get_settings

    g = FakeGoogle()
    s = get_settings()
    monkeypatch.setattr(s, "google_sheets_api", g.url)
    monkeypatch.setattr(s, "google_token_url", g.url + "/token")
    monkeypatch.setattr(s, "google_client_id", "client-123.apps.googleusercontent.com")
    from pydantic import SecretStr

    monkeypatch.setattr(s, "google_client_secret", SecretStr("GOCSPX-test"))
    yield g
    g.close()


def add_google_connection(ws_id: str, *, access="tok-1", refresh="ref-1", expires_in_s=3600) -> str:
    import json as _json
    from datetime import UTC, datetime, timedelta

    from app.core import crypto
    from app.db.session import SessionLocal
    from app.models import Connection

    with SessionLocal() as db:
        c = Connection(
            workspace_id=ws_id,
            provider="google",
            account="amruthavpt@gmail.com",
            scopes="openid email https://www.googleapis.com/auth/spreadsheets",
            credentials_enc=crypto.encrypt(
                _json.dumps(
                    {
                        "access_token": access,
                        "refresh_token": refresh,
                        "expires_at": (datetime.now(UTC) + timedelta(seconds=expires_in_s)).isoformat(),
                    }
                )
            ),
        )
        db.add(c)
        db.commit()
        return str(c.id)
