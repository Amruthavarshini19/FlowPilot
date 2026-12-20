"""Create and read in-app notifications. Creating never raises: a missed bell must not break a run."""

import logging
import uuid
from collections.abc import Iterable

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.engine import clock
from app.models import Membership, MembershipStatus, Notification, Role, User, Workspace

log = logging.getLogger(__name__)


def notify(db: Session, user_ids: Iterable[uuid.UUID], *, workspace_id: uuid.UUID | None, kind: str, title: str,
           body: str | None = None, link: str | None = None, group_key: str | None = None) -> None:  # fmt: skip
    try:
        with db.begin_nested():
            for uid in dict.fromkeys(user_ids):
                if group_key:
                    existing = db.scalar(select(Notification).where(
                        Notification.user_id == uid, Notification.group_key == group_key,
                        Notification.read_at.is_(None)))  # fmt: skip
                    if existing is not None:  # still unread: bump it instead of adding another
                        existing.count += 1
                        existing.title, existing.body, existing.link = title[:200], (body or "")[:500] or None, link
                        existing.created_at = clock.now()
                        continue
                db.add(Notification(user_id=uid, workspace_id=workspace_id, kind=kind, title=title[:200],
                                    body=(body or "")[:500] or None, link=link, group_key=group_key))  # fmt: skip
    except Exception:  # noqa: BLE001
        log.warning("Couldn't create a notification", exc_info=True)


def member_ids(db: Session, workspace_id: uuid.UUID, *, roles: tuple[Role, ...] | None = None) -> list[uuid.UUID]:
    q = select(Membership.user_id).where(Membership.workspace_id == workspace_id,
                                         Membership.status == MembershipStatus.active)  # fmt: skip
    if roles:
        q = q.where(Membership.role.in_(roles))
    return list(db.scalars(q))


def member_by_email(db: Session, workspace_id: uuid.UUID, email_addr: str) -> uuid.UUID | None:
    return db.scalar(select(User.id).join(Membership, Membership.user_id == User.id).where(
        Membership.workspace_id == workspace_id, Membership.status == MembershipStatus.active,
        func.lower(User.email) == (email_addr or "").strip().lower()))  # fmt: skip


def listing(db: Session, user: User, limit: int = 30) -> dict:
    rows = db.execute(select(Notification, Workspace.name).outerjoin(Workspace, Workspace.id == Notification.workspace_id)
                      .where(Notification.user_id == user.id).order_by(Notification.created_at.desc())
                      .limit(limit)).all()  # fmt: skip
    unread = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None))) or 0  # fmt: skip
    return {
        "unread": unread,
        "items": [
            {
                "id": str(n.id),
                "kind": n.kind,
                "title": n.title,
                "body": n.body,
                "link": n.link,
                "count": n.count,
                "read": n.read_at is not None,
                "created_at": n.created_at,
                "workspace_id": str(n.workspace_id) if n.workspace_id else None,
                "workspace_name": ws_name,
            }
            for n, ws_name in rows
        ],  # fmt: skip
    }


def mark_read(db: Session, user: User, notification_id: uuid.UUID | None = None) -> None:
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if notification_id:
        q = q.where(Notification.id == notification_id)
    db.execute(q.values(read_at=clock.now()))
