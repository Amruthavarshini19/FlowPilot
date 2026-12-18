"""Google OAuth (sign in with a Google account, keep a refreshable token) and token handling.

Flow: /connections/google/start → Google consent screen → /connections/google/callback →
tokens are exchanged server-side and stored encrypted on a Connection row.
"""

import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.redis import get_redis
from app.engine import clock
from app.engine.errors import permanent, retryable
from app.models import Connection, ConnectionStatus

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = ["openid", "email", "https://www.googleapis.com/auth/spreadsheets"]
STATE_TTL = 600


def redirect_uri() -> str:
    return f"{get_settings().public_url.rstrip('/')}/api/v1/connections/google/callback"


def _require_config() -> tuple[str, str]:
    s = get_settings()
    if not s.google_client_id or not s.google_client_secret:
        raise AppError(
            "Google isn't set up yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env and restart.",
            code="google_not_configured",
            status_code=503,
        )
    return s.google_client_id, s.google_client_secret.get_secret_value()


def is_configured() -> bool:
    s = get_settings()
    return bool(s.google_client_id and s.google_client_secret)


def start_url(workspace_id: uuid.UUID, user_id: uuid.UUID, return_to: str) -> str:
    client_id, _ = _require_config()
    nonce = secrets.token_urlsafe(16)
    get_redis().set(f"oauth-state:{nonce}", "1", ex=STATE_TTL)  # single use
    state = jwt.encode(
        {
            "ws": str(workspace_id),
            "u": str(user_id),
            "n": nonce,
            "r": return_to,
            "exp": datetime.now(UTC) + timedelta(seconds=STATE_TTL),
        },  # fmt: skip
        get_settings().secret_key.get_secret_value(),
        algorithm="HS256",
    )
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",  # we need a refresh token for runs at 2 AM
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def read_state(state: str) -> dict:
    try:
        data = jwt.decode(state, get_settings().secret_key.get_secret_value(), algorithms=["HS256"])
    except jwt.InvalidTokenError as exc:
        raise AppError("This sign-in link expired. Start again from Connections.", code="oauth_state") from exc
    if not get_redis().delete(f"oauth-state:{data['n']}"):
        raise AppError("This sign-in link was already used. Start again from Connections.", code="oauth_state")
    return data


def exchange_code(code: str) -> dict:
    client_id, client_secret = _require_config()
    res = httpx.post(
        get_settings().google_token_url,
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
        },  # fmt: skip
        timeout=15,
    )
    if res.status_code != 200:
        raise AppError(f"Google refused the sign-in: {res.text[:200]}", code="oauth_exchange_failed")
    tokens = res.json()
    claims = jwt.decode(tokens["id_token"], options={"verify_signature": False})  # came straight from Google over TLS
    return {
        "email": claims.get("email"),
        "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token"),
        "expires_at": (clock.now() + timedelta(seconds=int(tokens.get("expires_in", 3600)))).isoformat(),
        "scope": tokens.get("scope", ""),
    }


def save_connection(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, data: dict) -> Connection:
    if "spreadsheets" not in data["scope"]:
        raise AppError("Google didn't grant access to Sheets. Tick the Sheets box on the consent screen.",
                       code="scope_missing")  # fmt: skip
    conn = db.scalar(select(Connection).where(Connection.workspace_id == workspace_id, Connection.provider == "google",
                                              Connection.account == data["email"]))  # fmt: skip
    creds = {"access_token": data["access_token"], "refresh_token": data["refresh_token"],
             "expires_at": data["expires_at"]}  # fmt: skip
    if conn is None:
        if not creds["refresh_token"]:
            raise AppError("Google didn't send a refresh token. Remove FlowPilot from your Google account's "
                           "third-party access and connect again.", code="no_refresh_token")  # fmt: skip
        conn = Connection(workspace_id=workspace_id, provider="google", account=data["email"], created_by_id=user_id,
                          credentials_enc="")  # fmt: skip
        db.add(conn)
    elif not creds["refresh_token"]:  # Google only sends it the first time; keep the one we have
        creds["refresh_token"] = json.loads(crypto.decrypt(conn.credentials_enc)).get("refresh_token")
    conn.credentials_enc = crypto.encrypt(json.dumps(creds))
    conn.scopes = data["scope"]
    conn.status = ConnectionStatus.healthy
    conn.last_error = None
    conn.last_checked_at = clock.now()
    db.flush()
    return conn


def access_token(db: Session, conn: Connection, *, force_refresh: bool = False) -> str:
    """A valid access token, refreshed when it's about to expire. Marks the connection broken if revoked."""
    creds = json.loads(crypto.decrypt(conn.credentials_enc))
    expires = datetime.fromisoformat(creds["expires_at"])
    if not force_refresh and expires - clock.now() > timedelta(seconds=90):
        return creds["access_token"]
    client_id, client_secret = _require_config()
    try:
        res = httpx.post(
            get_settings().google_token_url,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": creds["refresh_token"],
            },  # fmt: skip
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise retryable("GOOGLE_UNREACHABLE", f"Couldn't reach Google to refresh the login: {exc}") from exc
    if res.status_code in (400, 401):
        conn.status = ConnectionStatus.broken
        conn.last_error = "Google ended this login (it expired or access was removed). Reconnect it."
        conn.last_checked_at = clock.now()
        db.commit()
        raise permanent("CONNECTION_EXPIRED", f"The Google connection for {conn.account} has expired. "
                        "Reconnect it on the Connections page, then replay this run.")  # fmt: skip
    if res.status_code != 200:
        raise retryable("GOOGLE_TOKEN_ERROR", f"Google answered {res.status_code} while refreshing the login.")
    data = res.json()
    creds["access_token"] = data["access_token"]
    creds["expires_at"] = (clock.now() + timedelta(seconds=int(data.get("expires_in", 3600)))).isoformat()
    conn.credentials_enc = crypto.encrypt(json.dumps(creds))
    conn.status = ConnectionStatus.healthy
    conn.last_error = None
    conn.last_checked_at = clock.now()
    db.commit()
    return creds["access_token"]


def check_health(db: Session, conn: Connection) -> None:
    """Refresh the token now so an expired login is flagged before it breaks a run (research doc §5)."""
    try:
        access_token(db, conn, force_refresh=True)
    except Exception as exc:  # noqa: BLE001 - we record any failure on the connection
        if conn.status != ConnectionStatus.broken:
            conn.last_error = str(exc)[:500]
            conn.last_checked_at = clock.now()
            db.commit()
