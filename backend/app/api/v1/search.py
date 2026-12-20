"""One search box for the whole workspace (Ctrl/⌘ K): workflows, runs, people and templates."""

import re
from datetime import timedelta

from fastapi import APIRouter, Query
from sqlalchemy import String, cast, or_, select

from app.api.deps import DB, Viewer
from app.engine import clock, templates
from app.models import Membership, MembershipStatus, Run, User, Workflow
from app.services import runs as run_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["search"])


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/search")
def search(access: Viewer, db: DB, q: str = Query(min_length=1, max_length=100)) -> dict:
    ws, q = access.workspace, q.strip()
    pat = _like(q)
    wfs = db.execute(select(Workflow).where(Workflow.workspace_id == ws.id,
                                            or_(Workflow.name.ilike(pat), Workflow.description.ilike(pat)))
                     .order_by(Workflow.updated_at.desc()).limit(6)).scalars().all()  # fmt: skip

    # Runs: by run id ("run_68067DF6" or part of it), or by anything in the data that started them
    # (a customer's name, an order number), over the last 90 days.
    hexpart = re.sub(r"^run_", "", q, flags=re.I).lower()
    by_id = len(hexpart) >= 4 and re.fullmatch(r"[0-9a-f-]+", hexpart) is not None
    recent = clock.now() - timedelta(days=90)
    cond = cast(Run.input, String).ilike(pat)
    if by_id:
        cond = or_(cond, cast(Run.id, String).like(hexpart + "%"))
    runs = db.execute(select(Run, Workflow.name).join(Workflow, Workflow.id == Run.workflow_id)
                      .where(Run.workspace_id == ws.id, Run.created_at >= recent, cond)
                      .order_by(Run.created_at.desc()).limit(6)).all()  # fmt: skip

    people = db.execute(select(User.name, User.email, Membership.role).join(Membership, Membership.user_id == User.id)
                        .where(Membership.workspace_id == ws.id, Membership.status == MembershipStatus.active,
                               or_(User.name.ilike(pat), User.email.ilike(pat))).limit(5)).all()  # fmt: skip

    ql = q.lower()
    tpls = [t for t in templates.list_templates()
            if ql in t["name"].lower() or ql in t["description"].lower() or ql in t.get("category", "").lower()][:5]  # fmt: skip
    return {
        "workflows": [
            {"id": str(w.id), "name": w.name, "status": w.status.value, "trigger_type": w.trigger_type} for w in wfs
        ],  # fmt: skip
        "runs": [run_service.run_summary(r, n) for r, n in runs],
        "people": [{"name": n, "email": e, "role": r.value} for n, e, r in people],
        "templates": [{"key": t["key"], "name": t["name"], "category": t.get("category")} for t in tpls],
        "counts": {"runs_searched_days": 90},
    }
