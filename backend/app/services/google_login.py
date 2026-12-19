"""Sign in with Google (OpenID Connect, authorization-code flow).

Uses the same Google OAuth client as the Sheets connection, but only asks for openid/email/profile.
The account is matched by Google's permanent id; the first time, by Google-verified email. A new email
creates an account that is already verified (Google checked the address).
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.redis import get_redis
from app.models import User
from app.services import audit
from app.services import auth as auth_service
from app.services.google import AUTH_URL, _require_config, is_configured

SCOPES = ["openid", "email", "profile"]
STATE_TTL = 600
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}

__all__ = ["is_configured", "redirect_uri", "start_url", "finish"]


def redirect_uri() -> str:
    return f"{get_settings().public_url.rstrip('/')}/api/v1/auth/google/callback"


def _safe_next(path: str | None) -> str:
    """Only paths inside the app, never another site."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return ""
    return path[:300]


def start_url(next_path: str | None, ip: str | None) -> str:
    ratelimit.hit(f"google-login:ip:{ip}", limit=30, window_seconds=600)
    client_id, _ = _require_config()
    key, nonce = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
    get_redis().set(f"google-login:{key}", nonce, ex=STATE_TTL)  # single use
    state = jwt.encode({"k": key, "next": _safe_next(next_path), "exp": datetime.now(UTC) + timedelta(seconds=STATE_TTL)},
                       get_settings().secret_key.get_secret_value(), algorithm="HS256")  # fmt: skip
    params = {"client_id": client_id, "redirect_uri": redirect_uri(), "response_type": "code",
              "scope": " ".join(SCOPES), "state": state, "nonce": nonce, "prompt": "select_account"}  # fmt: skip
    return f"{AUTH_URL}?{urlencode(params)}"


def _read_state(state: str | None) -> tuple[str, str]:
    try:
        data = jwt.decode(state or "", get_settings().secret_key.get_secret_value(), algorithms=["HS256"])
    except jwt.InvalidTokenError as exc:
        raise AppError("The Google sign-in took too long. Please try again.", code="oauth_state") from exc
    r = get_redis()
    nonce = r.get(f"google-login:{data['k']}")
    if not nonce or not r.delete(f"google-login:{data['k']}"):
        raise AppError("This Google sign-in was already used. Please try again.", code="oauth_state")
    return nonce, data.get("next") or ""


def _claims(code: str, nonce: str) -> dict:
    client_id, client_secret = _require_config()
    res = httpx.post(get_settings().google_token_url, timeout=15, data={
        "code": code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect_uri(), "grant_type": "authorization_code"})  # fmt: skip
    if res.status_code != 200:
        raise AppError("Google didn't accept the sign-in. Please try again.", code="oauth_exchange_failed")
    # The ID token came straight from Google's token endpoint over TLS, so its signature needn't be checked
    # (OpenID Connect Core 3.1.3.7); its contents still must be.
    c = jwt.decode(res.json().get("id_token", ""), options={"verify_signature": False})
    if c.get("iss") not in ISSUERS or c.get("aud") != client_id or c.get("nonce") != nonce:
        raise AppError("Google's answer didn't match this sign-in.", code="oauth_invalid")
    if int(c.get("exp", 0)) < datetime.now(UTC).timestamp():
        raise AppError("Google's answer expired. Please try again.", code="oauth_invalid")
    if not c.get("email") or not c.get("email_verified"):
        raise AppError("Your Google account's email isn't verified, so it can't be used to sign in.",
                       code="google_email_unverified")  # fmt: skip
    return c


def finish(db: Session, *, code: str | None, state: str | None, user_agent: str | None, ip: str | None):
    """Returns (user, issued session, next path, created)."""
    nonce, next_path = _read_state(state)
    c = _claims(code or "", nonce)
    sub, email_addr = str(c["sub"]), str(c["email"]).strip()
    user = db.scalar(select(User).where(User.google_sub == sub))
    created = False
    if user is None:
        user = db.scalar(select(User).where(func.lower(User.email) == email_addr.lower()))
        if user is not None:
            user.google_sub = sub  # same verified address: link the Google sign-in to the existing account
            audit.record(db, "user.google_linked", actor_id=user.id, object_type="user", object_id=user.id, ip=ip)
        else:
            name = (c.get("name") or email_addr.split("@")[0])[:120]
            user = User(id=uuid.uuid4(), name=name, email=email_addr, password_hash=None, auth_provider="google",
                        google_sub=sub)  # fmt: skip
            db.add(user)
            db.flush()
            created = True
            audit.record(db, "user.signed_up", actor_id=user.id, object_type="user", object_id=user.id, ip=ip,
                         summary={"via": "google"})  # fmt: skip
    if user.email_verified_at is None:
        user.email_verified_at = auth_service.now()  # Google verified this address
    user.last_login_at = auth_service.now()
    issued = auth_service._issue(db, user, persistent=True, family_id=None, user_agent=user_agent, ip=ip)
    audit.record(db, "user.logged_in", actor_id=user.id, object_type="user", object_id=user.id, ip=ip,
                 summary={"via": "google"})  # fmt: skip
    return user, issued, next_path, created
