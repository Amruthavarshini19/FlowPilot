"""Google Sheets blocks (research doc §3.2: match by key column, not row number; clear errors when
headers change). Talks to the real Sheets REST API with the workspace's connected Google account.
"""

import contextlib
import re
import uuid
from typing import Any, Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.engine import clock
from app.engine.errors import permanent, retryable, unknown
from app.engine.nodes import NodeResult, NodeType, RunContext, _field

MAX_ROWS = 5000
SHEET_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]+)")


def spreadsheet_id(value: str) -> str:
    """Accepts the full Sheets URL people copy from the browser, or just the id."""
    value = (value or "").strip()
    m = SHEET_ID_RE.search(value)
    if m:
        return m.group(1)
    if re.fullmatch(r"[a-zA-Z0-9-_]{20,}", value):
        return value
    raise permanent("SHEETS_BAD_LINK", "Paste the spreadsheet's link from your browser's address bar.")


def col_letter(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA"""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


class _Sheets:
    """A tiny client for one spreadsheet tab. Refreshes the Google login when needed."""

    def __init__(self, connection_id: str, workspace_id: str, sheet_url: str, tab: str):
        from app.models import Connection, ConnectionStatus

        self.db = SessionLocal()
        try:
            conn = self.db.get(Connection, uuid.UUID(connection_id)) if connection_id else None
        except ValueError:
            conn = None
        if conn is None or str(conn.workspace_id) != workspace_id:
            self.db.close()
            raise permanent("CONNECTION_MISSING", "Choose a connected Google account in this step's settings.")
        if conn.status == ConnectionStatus.broken:
            self.db.close()
            raise permanent("CONNECTION_EXPIRED", f"The Google connection for {conn.account} has expired. "
                            "Reconnect it on the Connections page, then replay this run.")  # fmt: skip
        self.conn = conn
        self.sid = spreadsheet_id(sheet_url)
        self.tab = (tab or "").strip()
        self.base = f"{get_settings().google_sheets_api}/spreadsheets/{self.sid}"

    def close(self):
        self.conn.last_used_at = clock.now()
        self.db.commit()
        self.db.close()

    def _call(self, method: str, path: str, *, writes: bool, append: bool = False, **kw) -> dict:
        from app.services import google

        for attempt in (1, 2):
            token = google.access_token(self.db, self.conn, force_refresh=attempt == 2)
            try:
                res = httpx.request(method, f"{self.base}{path}", headers={"Authorization": f"Bearer {token}"},
                                    timeout=20, **kw)  # fmt: skip
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                raise retryable("SHEETS_UNREACHABLE", f"Couldn't reach Google Sheets: {exc}") from exc
            except httpx.TimeoutException as exc:
                if append:  # an append may have landed; adding it again would duplicate the row
                    raise unknown("SHEETS_TIMEOUT_AFTER_SEND", "Google Sheets didn't answer in time. The row may "
                                  "or may not have been added, so it wasn't repeated. Check the sheet.") from exc  # fmt: skip
                raise retryable("SHEETS_TIMEOUT", "Google Sheets didn't answer in time.") from exc
            if res.status_code == 401 and attempt == 1:
                continue  # token rejected: refresh once and try again
            break
        if res.is_success:
            return res.json() if res.content else {}
        msg = ""
        with contextlib.suppress(ValueError):
            msg = res.json().get("error", {}).get("message", "")
        code = res.status_code
        if code == 403:
            raise permanent("SHEETS_NO_ACCESS", f"{self.conn.account} can't open this spreadsheet. Share it with "
                            "that account (Editor) or connect the account that owns it.")  # fmt: skip
        if code == 404:
            raise permanent("SHEETS_NOT_FOUND", "That spreadsheet wasn't found. Check the link.")
        if code == 400 and "Unable to parse range" in msg:
            raise permanent("SHEETS_TAB_NOT_FOUND", f"There's no tab called “{self.tab}” in this spreadsheet.")
        if code == 429:
            raise retryable("SHEETS_RATE_LIMITED", "Google Sheets asked us to slow down.")
        if code >= 500:
            if append and writes:
                raise unknown("SHEETS_ERROR_AFTER_SEND", f"Google Sheets had an error ({code}) while adding the "
                              "row. It may or may not have been added, so it wasn't repeated.")  # fmt: skip
            raise retryable(f"SHEETS_{code}", f"Google Sheets had a temporary error ({code}).")
        raise permanent(f"SHEETS_{code}", f"Google Sheets rejected the request: {msg or code}")

    def resolve_tab(self) -> str:
        if not self.tab:
            meta = self._call("GET", "?fields=sheets.properties.title", writes=False)
            self.tab = meta["sheets"][0]["properties"]["title"]
        return self.tab

    def _range(self, a1: str = "") -> str:
        return "/values/" + quote(f"'{self.resolve_tab()}'" + (f"!{a1}" if a1 else ""), safe="")

    def headers(self) -> list[str]:
        data = self._call("GET", self._range("1:1"), writes=False)
        row = (data.get("values") or [[]])[0]
        headers = [str(h).strip() for h in row]
        if not any(headers):
            raise permanent("SHEETS_NO_HEADERS", f"Row 1 of “{self.tab}” must contain column names.")
        return headers

    def rows(self) -> tuple[list[str], list[list[str]]]:
        data = self._call("GET", self._range(f"A1:ZZ{MAX_ROWS + 1}"), writes=False)
        values = data.get("values") or []
        if not values or not any(values[0]):
            raise permanent("SHEETS_NO_HEADERS", f"Row 1 of “{self.tab}” must contain column names.")
        return [str(h).strip() for h in values[0]], values[1:]

    def append(self, row: list) -> dict:
        return self._call(
            "POST", self._range("A1") + ":append",
            params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
            json={"values": [row]}, writes=True, append=True,
        )  # fmt: skip

    def write_cells(self, number: int, cells: dict[int, Any]) -> dict:
        """Write only the given columns of one row, so other cells (and their formulas) stay untouched."""
        tab = self.resolve_tab()
        data = [{"range": f"'{tab}'!{col_letter(i)}{number}", "values": [[v]]} for i, v in sorted(cells.items())]
        return self._call("POST", "/values:batchUpdate", json={"valueInputOption": "USER_ENTERED", "data": data},
                          writes=True)  # fmt: skip

    def write_row(self, number: int, row: list) -> dict:
        a1 = f"A{number}:{col_letter(len(row) - 1)}{number}"
        return self._call("PUT", self._range(a1), params={"valueInputOption": "USER_ENTERED"},
                          json={"values": [row]}, writes=True)  # fmt: skip


def _pairs(items: list[dict]) -> dict[str, Any]:
    return {str(i.get("key", "")).strip(): i.get("value") for i in items if str(i.get("key", "")).strip()}


def _check_columns(given: list[str], headers: list[str], tab: str) -> None:
    lower = {h.lower() for h in headers}
    missing = [c for c in given if c.lower() not in lower]
    if missing:
        raise permanent("SHEETS_COLUMN_MISSING",
                        f"Column “{missing[0]}” isn't in row 1 of “{tab}”. Columns there: {', '.join(h for h in headers if h)}.",  # noqa: E501
                        missing=missing, columns=headers)  # fmt: skip


_PLAIN_NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?")


def _cell(value: Any) -> Any:
    """Turn a value into a cell. Text is kept exactly as written.

    Cells are written with USER_ENTERED so real numbers stay numbers. Text Google would
    otherwise change is protected with a leading apostrophe (which Sheets hides):
    - "+919847012345" or "098765" would become numbers and lose the + or the 0;
    - text starting with = + - @ could run as a formula (form data is untrusted).
    """
    if value is None:
        return ""
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, list | dict):
        import json

        value = json.dumps(value, ensure_ascii=False)
    text = str(value)
    if _PLAIN_NUMBER.fullmatch(text):
        return text
    if text[:1] in ("=", "+", "-", "@", "'") or re.fullmatch(r"0\d+", text):
        return "'" + text
    return text


def _shown(value: Any) -> Any:
    """The value as the sheet shows it (without the protecting apostrophe)."""
    return value[1:] if isinstance(value, str) and value.startswith("'") else value


def _row_dict(headers: list[str], row: list) -> dict:
    return {h: (row[i] if i < len(row) else "") for i, h in enumerate(headers) if h}


def _written_dict(headers: list[str], row: list) -> dict:
    return {h: _shown(v) for h, v in _row_dict(headers, row).items()}


def _find(headers: list[str], rows: list[list], column: str, value: Any) -> tuple[int, list] | None:
    idx = next((i for i, h in enumerate(headers) if h.lower() == column.strip().lower()), None)
    if idx is None:
        _check_columns([column], headers, "the sheet")
    target = str(value if value is not None else "").strip().lower()
    for n, row in enumerate(rows, start=2):  # row 1 is the header
        cell = str(row[idx] if idx < len(row) else "").strip().lower()
        if cell == target:
            return n, row
    return None


class SheetsBase(BaseModel):
    connection_id: str = ""
    spreadsheet: str = Field(default="", max_length=500)
    tab: str = Field(default="", max_length=100)


class AddRowConfig(SheetsBase):
    values: list[dict] = Field(default_factory=lambda: [{"key": "", "value": ""}])
    retries: int = Field(default=3, ge=0, le=5)
    send_in_test: bool = False


class UpdateRowConfig(AddRowConfig):
    match_column: str = Field(default="", max_length=100)
    match_value: Any = ""
    add_if_missing: bool = True


class FindRowConfig(SheetsBase):
    match_column: str = Field(default="", max_length=100)
    match_value: Any = ""


class GetRowsConfig(SheetsBase):
    limit: int = Field(default=500, ge=1, le=MAX_ROWS)


def _sheet_fields(extra: list[dict], *, write: bool) -> list[dict]:
    base = [
        _field("connection_id", "Google account", "connection", provider="google", required=True),
        _field(
            "spreadsheet",
            "Spreadsheet link",
            "text",
            required=True,
            placeholder="https://docs.google.com/spreadsheets/d/…",
        ),  # fmt: skip
        _field("tab", "Tab name (optional)", "text", placeholder="First tab if empty"),
    ]
    tail = []
    if write:
        tail = [
            _field("retries", "Retries on temporary errors", "select",
                   options=[{"value": n, "label": f"{n} retries" if n else "Don't retry"} for n in (0, 1, 2, 3, 5)]),
            _field("send_in_test", "Write to the sheet during test runs", "toggle",
                   help="Off: test runs show the row that would be written without changing your sheet."),
        ]  # fmt: skip
    return base + extra + tail


class SheetsAddRow(NodeType):
    type = "sheets.add_row"
    label = "Add row to Google Sheet"
    category = "action"
    icon = "sheets"
    description = "Adds a row, filling columns by their names in row 1."
    side_effect = True
    default_retries = 3
    Config = AddRowConfig
    fields = _sheet_fields([_field("values", "Columns", "keyvalue", template=True, key_label="Column name",
                                   help="Column names must match row 1 of the sheet.")], write=True)  # fmt: skip

    def execute(self, config: AddRowConfig, ctx: RunContext) -> NodeResult:
        values = _pairs(config.values)
        if ctx.is_test and not config.send_in_test:
            return NodeResult({"skipped_in_test": True, "row": values})
        sheet = _Sheets(config.connection_id, ctx.workspace_id, config.spreadsheet, config.tab)
        try:
            headers = sheet.headers()
            _check_columns(list(values), headers, sheet.tab)
            by_lower = {k.lower(): v for k, v in values.items()}
            row = [_cell(by_lower.get(h.lower())) if h else "" for h in headers]
            res = sheet.append(row)
        finally:
            sheet.close()
        updated = (res.get("updates") or {}).get("updatedRange", "")
        m = re.search(r"![A-Z]+(\d+)", updated)
        return NodeResult({"added": True, "tab": sheet.tab, "row_number": int(m.group(1)) if m else None,
                           "row": _written_dict(headers, row)})  # fmt: skip


class SheetsUpdateRow(NodeType):
    type = "sheets.update_row"
    label = "Update row in Google Sheet"
    category = "action"
    icon = "sheets"
    description = "Finds the row whose key column matches (e.g. Order ID) and updates it, or adds it."
    side_effect = True
    default_retries = 3
    Config = UpdateRowConfig
    fields = _sheet_fields([
        _field("match_column", "Find the row where column", "text", required=True, placeholder="Order ID"),
        _field("match_value", "equals", "text", template=True, required=True, placeholder="{{ trigger.body.order_id }}"),
        _field("values", "Set these columns", "keyvalue", template=True, key_label="Column name"),
        _field("add_if_missing", "Add a new row if none matches", "toggle"),
    ], write=True)  # fmt: skip

    def execute(self, config: UpdateRowConfig, ctx: RunContext) -> NodeResult:
        values = _pairs(config.values)
        if ctx.is_test and not config.send_in_test:
            return NodeResult({"skipped_in_test": True, "match": {config.match_column: config.match_value},
                               "set": values})  # fmt: skip
        sheet = _Sheets(config.connection_id, ctx.workspace_id, config.spreadsheet, config.tab)
        try:
            headers, rows = sheet.rows()
            _check_columns(list(values) + [config.match_column], headers, sheet.tab)
            found = _find(headers, rows, config.match_column, config.match_value)
            by_lower = {k.lower(): v for k, v in values.items()}
            if found:
                number, existing = found
                cells = {i: _cell(by_lower[h.lower()]) for i, h in enumerate(headers) if h and h.lower() in by_lower}
                sheet.write_cells(number, cells)
                row = [cells[i] if i in cells else (existing[i] if i < len(existing) else "")
                       for i in range(len(headers))]  # fmt: skip
                return NodeResult({"updated": True, "added": False, "row_number": number, "tab": sheet.tab,
                                   "row": _written_dict(headers, row)})  # fmt: skip
            if not config.add_if_missing:
                raise permanent("SHEETS_ROW_NOT_FOUND",
                                f"No row in “{sheet.tab}” where {config.match_column} is “{config.match_value}”.")  # fmt: skip
            by_lower.setdefault(config.match_column.lower(), config.match_value)
            row = [_cell(by_lower.get(h.lower())) if h else "" for h in headers]
            sheet.append(row)
            return NodeResult({"updated": False, "added": True, "tab": sheet.tab, "row": _written_dict(headers, row)})
        finally:
            sheet.close()


class SheetsFindRow(NodeType):
    type = "sheets.find_row"
    label = "Find row in Google Sheet"
    category = "action"
    icon = "sheets"
    description = "Looks up a row by a key column. Continues on “Found” or “Not found”."
    handles = ["found", "not_found"]
    Config = FindRowConfig
    default_retries = 3
    fields = _sheet_fields([
        _field("match_column", "Find the row where column", "text", required=True, placeholder="Email"),
        _field("match_value", "equals", "text", template=True, required=True, placeholder="{{ trigger.body.email }}"),
    ], write=False)  # fmt: skip

    def execute(self, config: FindRowConfig, ctx: RunContext) -> NodeResult:
        sheet = _Sheets(config.connection_id, ctx.workspace_id, config.spreadsheet, config.tab)
        try:
            headers, rows = sheet.rows()
            found = _find(headers, rows, config.match_column, config.match_value)
        finally:
            sheet.close()
        if not found:
            return NodeResult({"found": False, "row": None}, handle="not_found")
        number, row = found
        return NodeResult({"found": True, "row_number": number, "row": _row_dict(headers, row)}, handle="found")


class SheetsGetRows(NodeType):
    type = "sheets.get_rows"
    label = "Get rows from Google Sheet"
    category = "action"
    icon = "sheets"
    description = "Reads rows as a list (e.g. to loop over stock levels or attendees)."
    Config = GetRowsConfig
    default_retries = 3
    fields = _sheet_fields([_field("limit", "At most this many rows", "number", min=1, max=MAX_ROWS)], write=False)

    def execute(self, config: GetRowsConfig, ctx: RunContext) -> NodeResult:
        sheet = _Sheets(config.connection_id, ctx.workspace_id, config.spreadsheet, config.tab)
        try:
            headers, rows = sheet.rows()
        finally:
            sheet.close()
        items = [{**_row_dict(headers, r), "_row": i} for i, r in enumerate(rows[: config.limit], start=2)
                 if any(str(c).strip() for c in r)]  # fmt: skip
        return NodeResult({"rows": items, "count": len(items), "columns": [h for h in headers if h],
                           "tab": sheet.tab, "read_at": clock.now().isoformat()})  # fmt: skip


SHEETS_NODES = [SheetsAddRow, SheetsUpdateRow, SheetsFindRow, SheetsGetRows]
_ = Literal  # re-exported types only
