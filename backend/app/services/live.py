"""Live updates: whenever a run or one of its steps is saved, tell anyone watching (research doc §5, step 9).

Hooked into SQLAlchemy commits, so every code path that changes a run (the engine, replays, cancels, the
sweeper) announces it without having to remember to. Messages go through Redis pub/sub, so the API process
serving a browser hears about changes made by any worker.

Channels:
- fp:run:<run uuid>      one run changed (its status or any of its steps)
- fp:ws:<workspace uuid> some run in the workspace changed (for the runs list and dashboard)

Publishing never raises: a live-update hiccup must not break a run.
"""

import json
import logging

from sqlalchemy import event
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

_KEY = "fp_live_changes"


def run_channel(run_id) -> str:
    return f"fp:run:{run_id}"


def workspace_channel(workspace_id) -> str:
    return f"fp:ws:{workspace_id}"


def _collect(session: Session, _flush_context) -> None:
    from app.models import Notification, Run, StepRun

    changes: dict = session.info.setdefault(_KEY, {})
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Notification) and obj.workspace_id is not None:
            changes[("notification", obj.workspace_id)] = (obj.workspace_id, "notification")
            continue
        if isinstance(obj, Run) and obj.id is not None:
            changes[obj.id] = (obj.workspace_id, getattr(obj.status, "value", obj.status))
        elif isinstance(obj, StepRun) and obj.run_id is not None:
            changes.setdefault(obj.run_id, (None, None))


def _publish(session: Session) -> None:
    changes: dict = session.info.pop(_KEY, None) or {}
    if not changes:
        return
    try:
        from app.core.redis import get_redis

        r = get_redis()
        with r.pipeline(transaction=False) as pipe:
            for run_id, (workspace_id, status) in changes.items():
                if isinstance(run_id, tuple):  # a notification: only the workspace stream cares
                    pipe.publish(workspace_channel(workspace_id), json.dumps({"notification": True}))
                    continue
                msg = json.dumps({"run_id": str(run_id), "status": status})
                pipe.publish(run_channel(run_id), msg)
                if workspace_id is not None:
                    pipe.publish(workspace_channel(workspace_id), msg)
            pipe.execute()
    except Exception:  # noqa: BLE001 - never let live updates break the engine
        log.warning("live update not published", exc_info=True)


def _forget(session: Session) -> None:
    session.info.pop(_KEY, None)


_installed = False


def install() -> None:
    """Listen on every session. Safe to call more than once."""
    global _installed
    if _installed:
        return
    event.listen(Session, "after_flush", _collect)
    event.listen(Session, "after_commit", _publish)
    event.listen(Session, "after_soft_rollback", lambda session, _tx: _forget(session))
    _installed = True
