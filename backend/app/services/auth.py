"""Sign-up, email verification, login sessions and password reset."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import ratelimit, security
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, Unauthorized
from app.models import OneTimeToken, RefreshSession, TokenPurpose, User
from app.services import audit, email

RESEND_COOLDOWN_SECONDS = 30
# A refresh token used again within this window is treated as two tabs racing, not theft.
REFRESH_RACE_GRACE = timedelta(seconds=30)


def now() -> datetime:
    return datetime.now(UTC)


def find_user_by_email(db: Session, email_addr: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email_addr.lower()))


# ---- Sign-up and verification ----------------------------------------------------


def signup(db: Session, *, name: str, email_addr: str, password: str, ip: str | None) -> User:
    ratelimit.hit(f"signup:ip:{ip}", limit=20, window_seconds=3600)
    if find_user_by_email(db, email_addr):
        raise Conflict("An account with this email already exists. Log in instead.", code="email_taken")
    user = User(name=name, email=email_addr, password_hash=security.hash_password(password))
    db.add(user)
    db.flush()
    audit.record(db, "user.signed_up", actor_id=user.id, object_type="user", object_id=user.id, ip=ip)
    send_verification_code(db, user, enforce_cooldown=False)
    return user


def send_verification_code(db: Session, user: User, *, enforce_cooldown: bool = True) -> None:
    if user.is_verified:
        raise AppError("Your email is already verified.", code="already_verified")
    if enforce_cooldown:
        ratelimit.cooldown(f"resend:{user.id}", RESEND_COOLDOWN_SECONDS, "Please wait before asking for another code.")
        ratelimit.hit(f"resend:hour:{user.id}", limit=10, window_seconds=3600)
    # Only the newest code works.
    db.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.user_id == user.id,
            OneTimeToken.purpose == TokenPurpose.verify_email,
            OneTimeToken.used_at.is_(None),
        )
        .values(used_at=now())
    )
    code = security.new_email_code()
    db.add(
        OneTimeToken(
            user_id=user.id,
            purpose=TokenPurpose.verify_email,
            token_hash=security.hash_token(code),
            expires_at=now() + security.EMAIL_CODE_TTL,
        )
    )
    db.flush()
    _after_commit(db, lambda: email.queue(email.verification_code_email(user.email, user.name, code)))


def verify_email(db: Session, user: User, code: str, ip: str | None) -> None:
    if user.is_verified:
        return
    token = db.scalar(
        select(OneTimeToken)
        .where(
            OneTimeToken.user_id == user.id,
            OneTimeToken.purpose == TokenPurpose.verify_email,
            OneTimeToken.used_at.is_(None),
        )
        .order_by(OneTimeToken.created_at.desc())
        .with_for_update()
    )
    if token is None or token.expires_at < now():
        raise AppError("This code has expired. Request a new one.", code="code_expired")
    if token.attempts >= security.EMAIL_CODE_MAX_ATTEMPTS:
        raise AppError("Too many wrong attempts. Request a new code.", code="code_locked")
    if token.token_hash != security.hash_token(code):
        token.attempts += 1
        db.commit()
        left = security.EMAIL_CODE_MAX_ATTEMPTS - token.attempts
        raise AppError(
            "That code isn't right." + (f" {left} attempts left." if left else " Request a new code."),
            code="code_invalid" if left else "code_locked",
            details={"attempts_left": left},
        )
    token.used_at = now()
    user.email_verified_at = now()
    audit.record(db, "user.email_verified", actor_id=user.id, object_type="user", object_id=user.id, ip=ip)


# ---- Login sessions -----------------------------------------------------------------


@dataclass
class IssuedSession:
    access_token: str
    refresh_token: str
    persistent: bool
    expires_at: datetime


def _issue(
    db: Session, user: User, *, persistent: bool, family_id: uuid.UUID | None, user_agent: str | None, ip: str | None
) -> IssuedSession:
    refresh = security.new_opaque_token()
    ttl = security.REFRESH_TTL_PERSISTENT if persistent else security.REFRESH_TTL_SESSION
    family_id = family_id or uuid.uuid4()
    session = RefreshSession(
        user_id=user.id,
        token_hash=security.hash_token(refresh),
        family_id=family_id,
        persistent=persistent,
        expires_at=now() + ttl,
        user_agent=(user_agent or "")[:300] or None,
        ip=ip,
    )
    db.add(session)
    return IssuedSession(security.create_access_token(user.id, family_id), refresh, persistent, session.expires_at)


def login(
    db: Session, *, email_addr: str, password: str, remember: bool, user_agent: str | None, ip: str | None
) -> tuple[User, IssuedSession]:
    ratelimit.hit(f"login:email:{email_addr}", limit=10, window_seconds=900)
    ratelimit.hit(f"login:ip:{ip}", limit=50, window_seconds=900)
    user = find_user_by_email(db, email_addr)
    if not security.verify_password(password, user.password_hash if user else None) or user is None:
        raise Unauthorized("Email or password is incorrect.", code="invalid_credentials")
    if security.needs_rehash(user.password_hash):  # type: ignore[arg-type]
        user.password_hash = security.hash_password(password)
    user.last_login_at = now()
    issued = _issue(db, user, persistent=remember, family_id=None, user_agent=user_agent, ip=ip)
    audit.record(db, "user.logged_in", actor_id=user.id, object_type="user", object_id=user.id, ip=ip)
    return user, issued


def start_session(db: Session, user: User, *, user_agent: str | None, ip: str | None) -> IssuedSession:
    """Log a user in right after sign-up."""
    user.last_login_at = now()
    return _issue(db, user, persistent=True, family_id=None, user_agent=user_agent, ip=ip)


def refresh(db: Session, refresh_token: str | None, *, user_agent: str | None, ip: str | None) -> IssuedSession:
    if not refresh_token:
        raise Unauthorized("Please log in again.", code="not_authenticated")
    session = db.scalar(
        select(RefreshSession).where(RefreshSession.token_hash == security.hash_token(refresh_token)).with_for_update()
    )
    if session is None or session.revoked_at is not None or session.expires_at < now():
        raise Unauthorized("Your session has ended. Please log in again.", code="session_expired")
    if session.replaced_at is not None:
        # Has anything newer in this login been used since this token was replaced? If not, the browser
        # most likely never received the new token (a request cut off by a page change or a restart) and
        # this is the same browser, not a thief.
        newer_used = db.scalar(
            select(func.count()).select_from(RefreshSession).where(
                RefreshSession.family_id == session.family_id, RefreshSession.replaced_at > session.replaced_at)
        )  # fmt: skip
        if newer_used == 0 and now() - session.replaced_at >= REFRESH_RACE_GRACE:
            db.execute(
                update(RefreshSession)
                .where(RefreshSession.family_id == session.family_id, RefreshSession.revoked_at.is_(None),
                       RefreshSession.replaced_at.is_(None), RefreshSession.id != session.id)
                .values(revoked_at=now())
            )  # fmt: skip
            user = db.get(User, session.user_id)
            if user is None:
                raise Unauthorized("Please log in again.", code="not_authenticated")
            return _issue(db, user, persistent=session.persistent, family_id=session.family_id,
                          user_agent=user_agent, ip=ip)  # fmt: skip
        if now() - session.replaced_at < REFRESH_RACE_GRACE:
            # A second request (another tab, or one that left before the new cookie was stored) used the
            # token that was just rotated. Give it a fresh token of its own: answering 401 here would leave
            # that browser holding the old token, and its next refresh would look like theft and end the
            # whole login (seen on a real machine).
            user = db.get(User, session.user_id)
            if user is None:
                raise Unauthorized("Please log in again.", code="not_authenticated")
            return _issue(db, user, persistent=session.persistent, family_id=session.family_id,
                          user_agent=user_agent, ip=ip)  # fmt: skip
        # An old token came back after a newer one was already in use: assume it was stolen and end every
        # session from that login.
        db.execute(
            update(RefreshSession)
            .where(RefreshSession.family_id == session.family_id, RefreshSession.revoked_at.is_(None))
            .values(revoked_at=now())
        )
        audit.record(db, "session.reuse_detected", actor_id=session.user_id, object_type="user",
                     object_id=session.user_id, ip=ip, summary={"user_agent": (user_agent or "")[:200]})  # fmt: skip
        db.commit()
        raise Unauthorized("Your session has ended. Please log in again.", code="session_reused")

    user = db.get(User, session.user_id)
    if user is None:
        raise Unauthorized("Please log in again.", code="not_authenticated")
    session.replaced_at = now()
    return _issue(db, user, persistent=session.persistent, family_id=session.family_id, user_agent=user_agent, ip=ip)


def logout(db: Session, refresh_token: str | None) -> None:
    if not refresh_token:
        return
    session = db.scalar(select(RefreshSession).where(RefreshSession.token_hash == security.hash_token(refresh_token)))
    if session and session.revoked_at is None:
        db.execute(
            update(RefreshSession)
            .where(RefreshSession.family_id == session.family_id, RefreshSession.revoked_at.is_(None))
            .values(revoked_at=now())
        )


# ---- Password reset -----------------------------------------------------------------


def forgot_password(db: Session, email_addr: str, ip: str | None) -> None:
    """Always succeeds from the caller's view, so it can't be used to discover accounts."""
    ratelimit.hit(f"forgot:email:{email_addr}", limit=5, window_seconds=3600)
    ratelimit.hit(f"forgot:ip:{ip}", limit=30, window_seconds=3600)
    user = find_user_by_email(db, email_addr)
    if user is None:
        return
    token = security.new_opaque_token()
    db.add(
        OneTimeToken(
            user_id=user.id,
            purpose=TokenPurpose.reset_password,
            token_hash=security.hash_token(token),
            expires_at=now() + security.RESET_TOKEN_TTL,
        )
    )
    link = f"{get_settings().frontend_url}/reset-password?token={token}"
    _after_commit(db, lambda: email.queue(email.password_reset_email(user.email, user.name, link)))


def reset_password(db: Session, token: str, new_password: str, ip: str | None) -> None:
    row = db.scalar(
        select(OneTimeToken)
        .where(
            OneTimeToken.token_hash == security.hash_token(token),
            OneTimeToken.purpose == TokenPurpose.reset_password,
        )
        .with_for_update()
    )
    if row is None or row.used_at is not None or row.expires_at < now():
        raise AppError("This reset link is invalid or has expired. Request a new one.", code="reset_invalid")
    user = db.get(User, row.user_id)
    assert user is not None
    row.used_at = now()
    user.password_hash = security.hash_password(new_password)
    if user.email_verified_at is None:
        user.email_verified_at = now()  # they just proved they own the inbox
    # Sign out everywhere: whoever knew the old password loses access.
    db.execute(
        update(RefreshSession)
        .where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now())
    )
    audit.record(db, "user.password_reset", actor_id=user.id, object_type="user", object_id=user.id, ip=ip)


# ---- helpers ------------------------------------------------------------------------


def _after_commit(db: Session, fn) -> None:
    """Run `fn` only once the transaction commits (don't email a code that was rolled back)."""
    from sqlalchemy import event

    @event.listens_for(db, "after_commit", once=True)
    def _run(_session):  # noqa: ANN001
        fn()
