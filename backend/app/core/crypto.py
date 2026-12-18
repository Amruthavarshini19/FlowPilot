"""Encryption for secrets stored in the database (webhook secrets now, app connections in Phase 4)."""

import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings


@lru_cache
def _fernet() -> Fernet:
    settings = get_settings()
    if settings.encryption_key:
        return Fernet(settings.encryption_key.get_secret_value().encode())
    # No dedicated key configured: derive one from SECRET_KEY so development works out of the box.
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"flowpilot-secrets", info=b"fernet").derive(
        settings.secret_key.get_secret_value().encode()
    )
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:  # pragma: no cover - only if keys were changed
        raise RuntimeError("Stored secret can't be decrypted; was ENCRYPTION_KEY changed?") from exc
