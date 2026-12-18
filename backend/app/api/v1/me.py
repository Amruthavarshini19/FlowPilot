from fastapi import APIRouter

from app.api.deps import DB, CurrentUser
from app.schemas.account import MeOut, UpdateMeIn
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
