"""Team management: invitations, roles and removal (research doc §8 Membership; Segment 10 admin jobs)."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import ratelimit, security
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.models import Invitation, Membership, MembershipStatus, Role, User, Workspace
from app.services import audit, email

INVITE_TTL = timedelta(days=7)
ROLE_WORDS = {Role.admin: "an admin", Role.editor: "an editor", Role.viewer: "a viewer"}
ROLE_CAN = {
    Role.admin: "manage the workspace, its members and connections, and build and run workflows",
    Role.editor: "build, test and run workflows",
    Role.viewer: "see workflows and runs, and approve requests sent to you, without changing anything",
}


def now() -> datetime:
    return datetime.now(UTC)


def _after_commit(db: Session, fn) -> None:
    from sqlalchemy import event

    @event.listens_for(db, "after_commit", once=True)
    def _run(_session):  # noqa: ANN001
        fn()


def _invite_link(token: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/invite/{token}"


def _invite_email(inv: Invitation, ws: Workspace, inviter: User, token: str) -> email.OutgoingEmail:
    return email.button_email(
        inv.email,
        f"{inviter.name} invited you to {ws.name} on FlowPilot",
        [
            f"{inviter.name} ({inviter.email}) invited you to join the “{ws.name}” workspace on FlowPilot "
            f"as {ROLE_WORDS[inv.role]}.",
            f"As {ROLE_WORDS[inv.role]} you can {ROLE_CAN[inv.role]}.",
            "The invitation is valid for 7 days. If you don't have a FlowPilot account yet, you can create one "
            "from the link with this email address.",
        ],
        "Accept the invitation",
        _invite_link(token),
    )


def _active_admins(db: Session, ws_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count()).select_from(Membership).where(
            Membership.workspace_id == ws_id, Membership.role == Role.admin,
            Membership.status == MembershipStatus.active)
    ) or 0  # fmt: skip


def invitation_out(inv: Invitation) -> dict:
    state = "accepted" if inv.accepted_at else "revoked" if inv.revoked_at else (
        "expired" if inv.expires_at < now() else "pending")  # fmt: skip
    return {"id": inv.id, "email": inv.email, "role": inv.role, "status": state, "created_at": inv.created_at,
            "last_sent_at": inv.last_sent_at, "expires_at": inv.expires_at}  # fmt: skip


def list_invitations(db: Session, ws: Workspace) -> list[dict]:
    rows = db.scalars(
        select(Invitation)
        .where(Invitation.workspace_id == ws.id, Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None))
        .order_by(Invitation.created_at.desc())
    )
    return [invitation_out(i) for i in rows]


def invite(db: Session, ws: Workspace, inviter: User, email_addr: str, role: Role, ip: str | None) -> Invitation:
    ratelimit.hit(f"invite:{ws.id}", limit=30, window_seconds=3600)
    member = db.scalar(
        select(Membership).join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id == ws.id, func.lower(User.email) == email_addr.lower())
    )  # fmt: skip
    if member is not None:
        raise Conflict(f"{email_addr} is already a member of this workspace.", code="already_member")
    # One live invitation per address: inviting again replaces the old link.
    for old in db.scalars(
        select(Invitation).where(Invitation.workspace_id == ws.id, func.lower(Invitation.email) == email_addr.lower(),
                                 Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None))
    ):  # fmt: skip
        old.revoked_at = now()
    db.flush()
    from app.services import plans

    plans.check_seat(db, ws)
    token = security.new_opaque_token()
    inv = Invitation(workspace_id=ws.id, email=email_addr.lower(), role=role, token_hash=security.hash_token(token),
                     invited_by_id=inviter.id, expires_at=now() + INVITE_TTL, last_sent_at=now())  # fmt: skip
    db.add(inv)
    db.flush()
    audit.record(db, "member.invited", actor_id=inviter.id, workspace_id=ws.id, object_type="invitation",
                 object_id=inv.id, summary={"email": inv.email, "role": role.value}, ip=ip)  # fmt: skip
    existing = db.scalar(select(User.id).where(func.lower(User.email) == inv.email))
    if existing:
        from app.services import notifications

        notifications.notify(db, [existing], workspace_id=None, kind="invitation",
                             title=f"{inviter.name} invited you to {ws.name}",
                             body=f"As {role.value}. Open the invitation email to join.")  # fmt: skip
    msg = _invite_email(inv, ws, inviter, token)
    _after_commit(db, lambda: email.queue(msg))
    return inv


def resend(db: Session, ws: Workspace, inviter: User, invitation_id: uuid.UUID, ip: str | None) -> Invitation:
    inv = db.get(Invitation, invitation_id)
    if inv is None or inv.workspace_id != ws.id or inv.accepted_at or inv.revoked_at:
        raise NotFound("Invitation not found.")
    ratelimit.hit(f"invite:resend:{inv.id}", limit=5, window_seconds=3600)
    token = security.new_opaque_token()  # a fresh link; the old one stops working
    inv.token_hash = security.hash_token(token)
    inv.expires_at = now() + INVITE_TTL
    inv.last_sent_at = now()
    audit.record(db, "member.invite_resent", actor_id=inviter.id, workspace_id=ws.id, object_type="invitation",
                 object_id=inv.id, summary={"email": inv.email}, ip=ip)  # fmt: skip
    msg = _invite_email(inv, ws, inviter, token)
    _after_commit(db, lambda: email.queue(msg))
    return inv


def revoke(db: Session, ws: Workspace, actor: User, invitation_id: uuid.UUID, ip: str | None) -> None:
    inv = db.get(Invitation, invitation_id)
    if inv is None or inv.workspace_id != ws.id or inv.accepted_at or inv.revoked_at:
        raise NotFound("Invitation not found.")
    inv.revoked_at = now()
    audit.record(db, "member.invite_revoked", actor_id=actor.id, workspace_id=ws.id, object_type="invitation",
                 object_id=inv.id, summary={"email": inv.email}, ip=ip)  # fmt: skip


def _by_token(db: Session, token: str) -> Invitation:
    inv = db.scalar(select(Invitation).where(Invitation.token_hash == security.hash_token(token)))
    if inv is None or inv.revoked_at:
        raise NotFound("This invitation link isn't valid. It may have been replaced by a newer one.",
                       code="invite_invalid")  # fmt: skip
    return inv


def preview(db: Session, token: str) -> dict:
    """What the invite page shows before signing in. Reveals only what the email already said."""
    ratelimit.hit(f"invite:preview:{security.hash_token(token)[:16]}", limit=60, window_seconds=3600)
    inv = _by_token(db, token)
    ws = db.get(Workspace, inv.workspace_id)
    inviter = db.get(User, inv.invited_by_id) if inv.invited_by_id else None
    has_account = db.scalar(select(User.id).where(func.lower(User.email) == inv.email)) is not None
    return {
        "workspace_name": ws.name if ws else "",
        "email": inv.email,
        "role": inv.role,
        "invited_by": inviter.name if inviter else None,
        "status": invitation_out(inv)["status"],
        "has_account": has_account,
    }


def accept(db: Session, user: User, token: str, ip: str | None) -> Workspace:
    inv = _by_token(db, token)
    if inv.accepted_at:
        if inv.accepted_by_id == user.id:
            return db.get(Workspace, inv.workspace_id)  # clicking the link twice is fine
        raise Conflict("This invitation has already been used.", code="invite_used")
    if inv.expires_at < now():
        raise AppError("This invitation has expired. Ask an admin to send a new one.", code="invite_expired",
                       status_code=410)  # fmt: skip
    if user.email.lower() != inv.email.lower():
        raise Forbidden(f"This invitation is for {inv.email}. Log in with that email address to accept it.",
                        code="invite_wrong_account")  # fmt: skip
    ws = db.get(Workspace, inv.workspace_id)
    if ws is None:
        raise NotFound("Workspace not found.")
    existing = db.scalar(select(Membership).where(Membership.workspace_id == ws.id, Membership.user_id == user.id))
    if existing is None:
        db.add(Membership(workspace_id=ws.id, user_id=user.id, role=inv.role, status=MembershipStatus.active))
    inv.accepted_at = now()
    inv.accepted_by_id = user.id
    audit.record(db, "member.joined", actor_id=user.id, workspace_id=ws.id, object_type="user", object_id=user.id,
                 summary={"role": inv.role.value, "via": "invitation"}, ip=ip)  # fmt: skip
    return ws


def change_role(db: Session, ws: Workspace, actor: User, user_id: uuid.UUID, role: Role, ip: str | None) -> Membership:
    m = db.scalar(select(Membership).where(Membership.workspace_id == ws.id, Membership.user_id == user_id))
    if m is None:
        raise NotFound("Member not found.")
    if m.role == role:
        return m
    if m.role == Role.admin and role != Role.admin and _active_admins(db, ws.id) <= 1:
        raise Conflict("A workspace needs at least one admin. Make someone else an admin first.", code="last_admin")
    old = m.role
    m.role = role
    audit.record(db, "member.role_changed", actor_id=actor.id, workspace_id=ws.id, object_type="user",
                 object_id=user_id, summary={"from": old.value, "to": role.value}, ip=ip)  # fmt: skip
    return m


def remove_member(db: Session, ws: Workspace, actor: User, user_id: uuid.UUID, ip: str | None) -> None:
    m = db.scalar(select(Membership).where(Membership.workspace_id == ws.id, Membership.user_id == user_id))
    if m is None:
        raise NotFound("Member not found.")
    if m.role == Role.admin and _active_admins(db, ws.id) <= 1:
        msg = ("You're the only admin. Make someone else an admin before leaving." if actor.id == user_id
               else "A workspace needs at least one admin.")  # fmt: skip
        raise Conflict(msg, code="last_admin")
    db.delete(m)
    # Logins elsewhere keep working, but every request checks membership, so access ends immediately.
    action = "member.left" if actor.id == user_id else "member.removed"
    audit.record(db, action, actor_id=actor.id, workspace_id=ws.id, object_type="user", object_id=user_id, ip=ip)
