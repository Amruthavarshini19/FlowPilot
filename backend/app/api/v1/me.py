import uuid

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser
from app.schemas.account import MeOut, Password, UpdateMeIn
from app.services import auth as auth_service
from app.services.account import me_payload

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=MeOut)
def get_me(user: CurrentUser, db: DB) -> MeOut:
    """The signed-in user and the workspaces they belong to."""
    return me_payload(db, user)


@router.patch("", response_model=MeOut)
def update_me(body: UpdateMeIn, user: CurrentUser, db: DB) -> MeOut:
    if body.name is not None:
        user.name = body.name
    if body.timezone is not None:
        user.timezone = body.timezone
    db.commit()
    return me_payload(db, user)


# ---- Security: password and signed-in devices ---------------------------------------------


def _current_family(request, db) -> str | None:
    from app.api.deps import ACCESS_COOKIE
    from app.core import security

    return security.session_id_of(request.cookies.get(ACCESS_COOKIE))


@router.get("/security")
def security_overview(request: Request, user: CurrentUser, db: DB) -> dict:
    """Whether the account has a password, whether Google is linked, and every signed-in device."""
    from sqlalchemy import func, select

    from app.models import RefreshSession

    now = auth_service.now()
    rows = db.execute(
        select(RefreshSession.family_id, func.min(RefreshSession.created_at), func.max(RefreshSession.created_at))
        .where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None),
               RefreshSession.expires_at > now, RefreshSession.replaced_at.is_(None))
        .group_by(RefreshSession.family_id).order_by(func.max(RefreshSession.created_at).desc())
    ).all()  # fmt: skip
    current = _current_family(request, db)
    sessions = []
    for fam, _first, last in rows:
        latest = db.scalar(select(RefreshSession).where(RefreshSession.family_id == fam)
                           .order_by(RefreshSession.created_at.desc()).limit(1))  # fmt: skip
        first = db.scalar(select(func.min(RefreshSession.created_at)).where(RefreshSession.family_id == fam))
        sessions.append({"id": str(fam), "device": _device(latest.user_agent), "ip": str(latest.ip) if latest.ip else None,
                         "signed_in_at": first, "last_active_at": last, "current": str(fam) == current,
                         "remembered": latest.persistent})  # fmt: skip
    return {"has_password": user.password_hash is not None, "google_linked": user.google_sub is not None,
            "email": user.email, "sessions": sessions}  # fmt: skip


def _device(ua: str | None) -> str:
    ua = ua or ""
    browser = next((b for k, b in (("Edg/", "Edge"), ("Claude/", "Claude app"), ("Chrome/", "Chrome"),
                                   ("Firefox/", "Firefox"), ("Safari/", "Safari")) if k in ua), "Browser")  # fmt: skip
    system = next((s for k, s in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"),
                                  ("iPad", "iPad"), ("Mac OS", "Mac"), ("Linux", "Linux")) if k in ua), "")  # fmt: skip
    return f"{browser} on {system}" if system else browser


@router.delete("/sessions/{family_id}", status_code=status.HTTP_204_NO_CONTENT)
def sign_out_device(family_id: uuid.UUID, request: Request, user: CurrentUser, db: DB) -> None:
    from sqlalchemy import update

    from app.api.deps import client_ip
    from app.models import RefreshSession
    from app.services import audit

    db.execute(update(RefreshSession).where(RefreshSession.user_id == user.id, RefreshSession.family_id == family_id,
                                            RefreshSession.revoked_at.is_(None)).values(revoked_at=auth_service.now()))  # fmt: skip
    audit.record(db, "session.revoked", actor_id=user.id, object_type="user", object_id=user.id,
                 ip=client_ip(request), summary={"session": str(family_id)})  # fmt: skip
    db.commit()


@router.post("/sessions/sign-out-others", status_code=status.HTTP_204_NO_CONTENT)
def sign_out_others(request: Request, user: CurrentUser, db: DB) -> None:
    from app.api.deps import client_ip
    from app.services import audit

    n = _revoke_others(db, user, _current_family(request, db))
    audit.record(db, "session.revoked_others", actor_id=user.id, object_type="user", object_id=user.id,
                 ip=client_ip(request), summary={"sessions": n})  # fmt: skip
    db.commit()


def _revoke_others(db, user, keep: str | None) -> int:
    from sqlalchemy import update

    from app.models import RefreshSession

    q = update(RefreshSession).where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
    if keep:
        q = q.where(RefreshSession.family_id != uuid.UUID(keep))
    return db.execute(q.values(revoked_at=auth_service.now())).rowcount


class PasswordIn(BaseModel):
    current_password: str | None = Field(default=None, max_length=128)
    new_password: Password


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: PasswordIn, request: Request, user: CurrentUser, db: DB) -> None:
    """Change the password (or set one, for accounts made with Google). Signs out every other device."""
    from app.api.deps import client_ip
    from app.core import ratelimit, security
    from app.core.errors import AppError
    from app.services import audit, email

    ratelimit.hit(f"password-change:{user.id}", limit=10, window_seconds=3600)
    had = user.password_hash is not None
    if had and not security.verify_password(body.current_password or "", user.password_hash):
        raise AppError("Your current password is incorrect.", code="wrong_password", status_code=400)
    user.password_hash = security.hash_password(body.new_password)
    n = _revoke_others(db, user, _current_family(request, db))
    audit.record(db, "user.password_changed" if had else "user.password_set", actor_id=user.id, object_type="user",
                 object_id=user.id, ip=client_ip(request), summary={"signed_out_devices": n})  # fmt: skip
    db.commit()
    email.queue(email.OutgoingEmail(
        to=user.email, subject="Your FlowPilot password was " + ("changed" if had else "set"),
        text=f"Hi {user.name},\n\nThe password for your FlowPilot account was just {'changed' if had else 'set'}. "
             f"{'Other devices were signed out.' if n else ''}\n\nIf this wasn't you, reset your password now from "
             "the login page and tell your workspace admin.\n"))  # fmt: skip
