"""Passwords, login tokens, and one-time codes."""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

ACCESS_TOKEN_TTL = timedelta(minutes=15)
REFRESH_TTL_PERSISTENT = timedelta(days=30)  # "Remember me"
REFRESH_TTL_SESSION = timedelta(days=1)
EMAIL_CODE_TTL = timedelta(minutes=10)
EMAIL_CODE_MAX_ATTEMPTS = 5
RESET_TOKEN_TTL = timedelta(hours=1)

_hasher = PasswordHasher()
# Used so a login for an unknown email still spends the same time as a real check.
_DUMMY_HASH = _hasher.hash("timing-equaliser")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID | None = None) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "iat": now, "exp": now + ACCESS_TOKEN_TTL, "type": "access"}
    if session_id:
        payload["sid"] = str(session_id)  # which signed-in device this is (Settings → Security)
    return jwt.encode(payload, get_settings().secret_key.get_secret_value(), algorithm="HS256")


class TokenError(Exception):
    def __init__(self, code: str):
        self.code = code


def decode_access_token(token: str) -> uuid.UUID:
    try:
        payload = jwt.decode(token, get_settings().secret_key.get_secret_value(), algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("invalid_token") from exc
    if payload.get("type") != "access":
        raise TokenError("invalid_token")
    return uuid.UUID(payload["sub"])


def session_id_of(token: str | None) -> str | None:
    """The device id inside a valid access token, if any."""
    try:
        payload = jwt.decode(token or "", get_settings().secret_key.get_secret_value(), algorithms=["HS256"])
    except jwt.InvalidTokenError:
        return None
    return payload.get("sid")


def new_opaque_token() -> str:
    """Random token for refresh sessions and reset links."""
    return secrets.token_urlsafe(32)


def new_email_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_token(token: str) -> str:
    """Keyed hash so a database leak doesn't reveal usable tokens or codes."""
    key = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()
