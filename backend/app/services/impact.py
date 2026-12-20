"""What FlowPilot did for a workspace: tasks automated and an honest estimate of the time it saved.

A "task" is a step that did real work for someone (sent an email, posted to Slack, wrote a sheet row, called
an app, made an AI decision, collected an approval). Checks and data-shaping steps aren't counted. The minutes
are conservative estimates of doing the same thing by hand, shown to users with this explanation.
"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Run, StepRun, StepStatus

MINUTES = {
    "action.email": 3.0,  # write and send a message
    "action.slack": 1.5,
    "action.http": 2.0,  # copy data into another app
    "sheets.add_row": 2.0,
    "sheets.update_row": 2.0,
    "sheets.find_row": 1.0,
    "sheets.get_rows": 1.0,
    "ai.classify": 1.5,  # read and sort a message
    "ai.summarize": 3.0,
    "ai.extract": 2.0,
    "logic.approval": 3.0,  # chase someone for a decision
}
EXPLANATION = (
    "Counted from steps that did real work in live runs: emails, Slack posts, sheet rows, app calls, AI decisions "
    "and approvals. Estimated at 1–3 minutes each, what doing it by hand usually takes. Checks and data steps "
    "aren't counted. Test runs never count."
)


def impact(db: Session, workspace_id, since: datetime, until: datetime | None = None) -> dict:
    q = (select(StepRun.node_type, func.count()).join(Run, Run.id == StepRun.run_id)
         .where(Run.workspace_id == workspace_id, Run.is_test.is_(False), Run.created_at >= since,
                StepRun.status == StepStatus.succeeded, StepRun.node_type.in_(list(MINUTES)))
         .group_by(StepRun.node_type))  # fmt: skip
    if until is not None:
        q = q.where(Run.created_at < until)
    counts = dict(db.execute(q).all())
    tasks = sum(counts.values())
    minutes = sum(MINUTES[k] * n for k, n in counts.items())
    return {"tasks": int(tasks), "minutes_saved": round(minutes), "hours_saved": round(minutes / 60, 1),
            "by_type": {k: int(v) for k, v in counts.items()}, "how": EXPLANATION}  # fmt: skip
