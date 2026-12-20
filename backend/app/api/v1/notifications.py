import uuid

from fastapi import APIRouter, status

from app.api.deps import DB, VerifiedUser
from app.services import notifications

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def list_notifications(user: VerifiedUser, db: DB) -> dict:
    return notifications.listing(db, user)


@router.post("/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def read_one(notification_id: uuid.UUID, user: VerifiedUser, db: DB) -> None:
    notifications.mark_read(db, user, notification_id)
    db.commit()


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
def read_all(user: VerifiedUser, db: DB) -> None:
    notifications.mark_read(db, user)
    db.commit()
