"""Runs a workflow, one step at a time, and records everything that happens.

The rules come from the research doc §5 and §8.2:
- Progress is saved after every step, so a crash or restart never loses or repeats finished work.
- A step that talks to the outside world writes a “dispatching” marker *before* it acts. If the worker
  dies mid-send we find that marker, and mark the step “Unknown outcome” instead of sending twice.
- Temporary errors are retried after 30 s, 2 min, then 10 min. Permanent errors stop the run at once.
- Waits (delays, retry back-off) are stored in the database; a sweeper wakes them up, so they survive
  restarts and never depend on a timer in memory.
- Anything that fails, or can't be confirmed, lands in “Needs attention” and alerts the workspace.
"""

import contextlib
import logging
import time
import uuid
from datetime import timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.redis import get_redis
from app.db.session import SessionLocal
from app.engine import clock, templating
from app.engine.errors import StepError, permanent
from app.engine.graph import Graph, Node
from app.engine.nodes import NODE_TYPES, NodeResult, RunContext, Wait
from app.models import (
    TERMINAL_RUN_STATUSES,
    AttemptStatus,
    Membership,
    Run,
    RunStatus,
    StepAttempt,
    StepRun,
    StepStatus,
    User,
    Workflow,
)

log = logging.getLogger(__name__)

BACKOFF_SECONDS = [30, 120, 600]  # research doc §5: e.g. 30 s, 2 min, 10 min
LOOP_RETRY_SECONDS = [2, 5, 10]  # items inside a loop retry quickly, in place
RUN_LEASE = timedelta(minutes=10)  # a running run not touched for this long is picked up again
SECRET_WORDS = ("password", "secret", "token", "authorization", "api_key", "apikey", "cookie")


class _Stop(Exception):
    """The run can't go further right now (waiting, retrying later, or finished with a problem)."""


# ---- Entry point ---------------------------------------------------------------------


def advance(run_id: str | uuid.UUID) -> None:
    """Move a run forward as far as it can go. Safe to call any number of times, from any worker."""
    lock = get_redis().lock(f"run-lock:{run_id}", timeout=900, blocking=False)
    if not lock.acquire(blocking=False):
        return  # another worker is already on it
    try:
        with SessionLocal() as db:
            run = db.get(Run, uuid.UUID(str(run_id)))
            if run is None or run.status in TERMINAL_RUN_STATUSES:
                return
            with contextlib.suppress(_Stop):
                _Runner(db, run).go()
    finally:
        with contextlib.suppress(Exception):  # the lock may have expired; nothing to release
            lock.release()


# ---- The runner ----------------------------------------------------------------------


class _Runner:
    def __init__(self, db: Session, run: Run):
        self.db = db
        self.run = run
        self.graph = Graph.load(run.definition)
        self.workflow = db.get(Workflow, run.workflow_id)
        self._secrets: dict[str, str] | None = None
        self.tester_email = None
        if run.is_test and run.started_by_id:
            user = db.get(User, run.started_by_id)
            self.tester_email = user.email if user else None

    # -- bookkeeping --

    def _steps(self) -> dict[tuple[str, int], StepRun]:
        rows = self.db.scalars(select(StepRun).where(StepRun.run_id == self.run.id)).all()
        return {(s.node_id, s.item_index): s for s in rows}

    def _next_sequence(self) -> int:
        current = self.db.scalar(select(func.max(StepRun.sequence)).where(StepRun.run_id == self.run.id))
        return (current or 0) + 1

    def _new_step(self, node: Node, item_index: int = -1, status: StepStatus = StepStatus.running) -> StepRun:
        step = StepRun(
            run_id=self.run.id,
            node_id=node.id,
            node_type=node.type,
            node_name=node.name or NODE_TYPES[node.type].label,
            item_index=item_index,
            sequence=self._next_sequence(),
            status=status,
            started_at=clock.now(),
            attempts=0,
        )
        self.db.add(step)
        self.db.flush()
        return step

    def _secret_values(self) -> dict[str, str]:
        if self._secrets is None:
            from app.services import secrets

            self._secrets = secrets.load(self.db, self.run.workspace_id)
        return self._secrets

    def _hide(self, value):
        from app.services import secrets

        return secrets.hide(value, list(self._secret_values().values()))

    def _vars(self, extra: dict | None = None) -> dict:
        ctx = self.run.context or {}
        now = clock.now()
        base = {
            "trigger": (self.run.input or {}),
            "steps": dict(ctx.get("steps", {})),
            "workflow": {"id": str(self.run.workflow_id), "name": self.workflow.name if self.workflow else ""},
            "run": {"id": self.run.short_id, "is_test": self.run.is_test},
            "now": now.isoformat(),
            "today": templating.date_ist(now),
            "secrets": self._secret_values(),
        }
        if extra:
            base.update(extra)
        return base

    def _save_output(self, node_id: str, output: dict) -> None:
        ctx = dict(self.run.context or {})
        steps = dict(ctx.get("steps", {}))
        steps[node_id] = output
        ctx["steps"] = steps
        self.run.context = ctx

    def _lease(self) -> None:
        self.run.next_wake_at = clock.now() + RUN_LEASE

    # -- main loop --

    def go(self) -> None:
        run = self.run
        if run.started_at is None:
            self._start()
        if run.status == RunStatus.cancelled:
            return
        run.status = RunStatus.running
        self._lease()
        self.db.commit()

        while run.frontier:
            node_id = run.frontier[0]
            node = self.graph.nodes[node_id]
            if node.type == "logic.delay":
                self._delay(node)
            elif node.type == "logic.approval":
                self._approval(node)
            elif node.type == "logic.loop":
                self._loop(node)
            else:
                self._step(node)
        self._finish()

    def _start(self) -> None:
        run = self.run
        trigger = self.graph.trigger
        run.started_at = clock.now()
        if trigger is None:
            self._fail_run(None, permanent("NO_TRIGGER", "This workflow has no trigger."))
        step = self._new_step(trigger, status=StepStatus.succeeded)
        step.output = run.input or {}
        step.handle = "next"
        step.started_at = run.started_at
        step.finished_at = run.started_at
        step.duration_ms = 0
        self._save_output(trigger.id, run.input or {})
        run.frontier = self.graph.next_nodes(trigger.id, "next")

    def _advance_frontier(self, node_id: str, handle: str | None) -> None:
        done = {k[0] for k in self._steps() if k[1] == -1}
        frontier = [n for n in self.run.frontier if n != node_id]
        for target in self.graph.next_nodes(node_id, handle):
            if target not in frontier and target not in done:
                frontier.append(target)
        self.run.frontier = frontier

    def _finish(self) -> None:
        run = self.run
        run.status = RunStatus.succeeded
        run.finished_at = clock.now()
        run.next_wake_at = None
        if self.workflow:
            self.workflow.last_run_at = run.finished_at
        self.db.commit()
        if run.needs_attention:
            _queue_alert(run)

    # -- one ordinary step (with retries) --

    def _step(self, node: Node) -> None:
        steps = self._steps()
        step = steps.get((node.id, -1))
        now = clock.now()
        if step and step.status in (StepStatus.retrying,) and step.next_attempt_at and step.next_attempt_at > now:
            self._park(RunStatus.retrying, step.next_attempt_at)
        outcome, retries = self._attempt(node, step, item_index=-1, extra_vars=None)
        step = self._steps()[(node.id, -1)]
        if isinstance(outcome, NodeResult):
            self._save_output(node.id, self._hide(outcome.output))
            self._advance_frontier(node.id, outcome.handle)
            self._lease()
            self.db.commit()
            return
        err: StepError = outcome
        if err.kind == "retryable" and step.attempts <= retries:
            wait = BACKOFF_SECONDS[min(step.attempts - 1, len(BACKOFF_SECONDS) - 1)]
            step.status = StepStatus.retrying
            step.next_attempt_at = clock.now() + timedelta(seconds=wait)
            step.attempt_log[-1].wait_seconds = wait
            self._park(RunStatus.retrying, step.next_attempt_at)
        if err.kind == "unknown":
            self._unknown_run(step, err)
        if err.kind == "retryable":
            err.message = f"{err.message} Gave up after {step.attempts} attempts."
        self._fail_run(step, err)

    def _attempt(
        self, node: Node, step: StepRun | None, *, item_index: int, extra_vars: dict | None
    ) -> tuple[NodeResult | StepError, int]:
        """Run a block once. Returns its result or the error, plus how many retries it's allowed."""
        nt = NODE_TYPES[node.type]
        if step is None:
            step = self._new_step(node, item_index)
        # A previous attempt started sending and never reported back (worker crash / restart).
        if nt.side_effect and step.attempt_log and step.attempt_log[-1].status == AttemptStatus.dispatching:
            last = step.attempt_log[-1]
            last.status = AttemptStatus.unknown
            last.finished_at = clock.now()
            err = StepError(
                "OUTCOME_UNKNOWN",
                "The worker stopped while this step was sending, so it may or may not have gone out. "
                "It was not sent again automatically.",
                kind="unknown",
            )
            last.error = err.to_dict()
            return err, 0

        retries = nt.default_retries
        try:
            resolved = templating.resolve(node.config, self._vars(extra_vars))
            config = nt.parse_config(resolved)
            retries = getattr(config, "retries", retries)
        except templating.TemplateProblem as exc:
            return self._record_failure(step, permanent("TEMPLATE_ERROR", str(exc)), new_attempt=True), 0
        except ValidationError as exc:
            msg = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
            err = permanent("BAD_SETTINGS", f"After filling in the variables, the settings aren't valid: {msg}")
            return self._record_failure(step, err, new_attempt=True), 0

        attempt = StepAttempt(
            step_run_id=step.id,
            number=step.attempts + 1,
            status=AttemptStatus.dispatching,
            started_at=clock.now(),
        )
        step.attempt_log.append(attempt)
        step.attempts += 1
        step.status = StepStatus.running
        step.input = self._hide(_mask(resolved))
        step.next_attempt_at = None
        self._lease()
        # Committed before acting: this is the marker that prevents duplicate sends after a crash.
        self.db.commit()

        ctx = RunContext(
            vars=self._vars(extra_vars),
            is_test=self.run.is_test,
            tester_email=self.tester_email,
            workspace_id=str(self.run.workspace_id),
            run_id=str(self.run.id),
            node_id=node.id,
        )
        started = time.monotonic()
        try:
            result = nt().execute(config, ctx)
        except StepError as exc:
            return self._record_failure(step, exc, new_attempt=False, attempt=attempt, started=started), retries
        except Exception as exc:  # a bug in a block: report it plainly, don't retry blindly
            log.exception("Block %s crashed in run %s", node.type, self.run.id)
            from app.core.observe import record_error

            record_error("worker", f"{node.type} in {self.run.short_id}", exc)

            err = permanent("INTERNAL_ERROR", f"FlowPilot hit an internal error in this step: {exc.__class__.__name__}")
            return self._record_failure(step, err, new_attempt=False, attempt=attempt, started=started), 0

        attempt.status = AttemptStatus.succeeded
        attempt.finished_at = clock.now()
        step.status = StepStatus.succeeded
        step.output = self._hide(result.output)
        step.handle = result.handle
        step.error = None
        step.finished_at = attempt.finished_at
        step.duration_ms = int((time.monotonic() - started) * 1000)
        return result, retries

    def _record_failure(
        self,
        step: StepRun,
        err: StepError,
        *,
        new_attempt: bool,
        attempt: StepAttempt | None = None,
        started: float | None = None,
    ) -> StepError:
        if new_attempt:
            attempt = StepAttempt(step_run_id=step.id, number=step.attempts + 1, status=AttemptStatus.failed,
                                  started_at=clock.now())  # fmt: skip
            step.attempt_log.append(attempt)
            step.attempts += 1
        assert attempt is not None
        attempt.status = AttemptStatus.unknown if err.kind == "unknown" else AttemptStatus.failed
        err.message = self._hide(err.message)
        attempt.error = self._hide(err.to_dict())
        attempt.finished_at = clock.now()
        step.error = err.to_dict()
        step.status = StepStatus.failed
        step.finished_at = attempt.finished_at
        if started is not None:
            step.duration_ms = int((time.monotonic() - started) * 1000)
        self.db.flush()
        self.db.refresh(step)
        return err

    # -- waits --

    def _park(self, status: RunStatus, wake_at) -> None:
        self.run.status = status
        self.run.next_wake_at = wake_at
        self.db.commit()
        _schedule_wake(self.run.id, wake_at)
        raise _Stop

    def _delay(self, node: Node) -> None:
        step = self._steps().get((node.id, -1))
        now = clock.now()
        if step and step.status == StepStatus.waiting:
            if step.next_attempt_at and step.next_attempt_at > now:
                self._park(RunStatus.waiting, step.next_attempt_at)
            step.status = StepStatus.succeeded
            step.finished_at = now
            step.handle = "next"
            step.duration_ms = int((now - step.started_at).total_seconds() * 1000)
            self._save_output(node.id, step.output or {})
            self._advance_frontier(node.id, "next")
            self.db.commit()
            return
        nt = NODE_TYPES[node.type]
        step = step or self._new_step(node)
        try:
            config = nt.parse_config(templating.resolve(node.config, self._vars()))
            wait = nt().execute(config, RunContext(vars={}, is_test=self.run.is_test, tester_email=None,
                                                   workspace_id=str(self.run.workspace_id), now=now))  # fmt: skip
        except (StepError, templating.TemplateProblem, ValidationError) as exc:
            err = exc if isinstance(exc, StepError) else permanent("BAD_SETTINGS", str(exc))
            self._fail_run(self._record_failure(step, err, new_attempt=True) and step, err)
        assert isinstance(wait, Wait)
        step.status = StepStatus.waiting
        step.attempts = 1
        step.input = {"until": wait.until.isoformat()}
        step.output = wait.output
        step.next_attempt_at = wait.until
        self._park(RunStatus.waiting, wait.until)

    def _approval(self, node: Node) -> None:
        from app.engine import approvals
        from app.models import ApprovalStatus

        step = self._steps().get((node.id, -1))
        if step and step.status == StepStatus.waiting:
            a = approvals.for_step(self.db, step)
            if a is None:  # pragma: no cover - the record is created in the same commit as the waiting step
                self._fail_run(step, permanent("APPROVAL_MISSING", "The approval request for this step is missing."))
            approvals.tick(self.db, a, self.run, tester_email=self.tester_email)
            if a.status == ApprovalStatus.pending:
                wake = approvals.next_wake(a)
                step.next_attempt_at = wake
                self._park(RunStatus.waiting, wake)
            now = clock.now()
            out = approvals.output(a)
            step.status = StepStatus.succeeded
            step.output = out
            step.handle = a.status.value if a.status != ApprovalStatus.cancelled else None
            step.finished_at = now
            step.next_attempt_at = None
            step.duration_ms = int((now - step.started_at).total_seconds() * 1000)
            self._save_output(node.id, out)
            self._advance_frontier(node.id, step.handle)
            self.db.commit()
            return
        nt = NODE_TYPES[node.type]
        step = step or self._new_step(node)
        try:
            resolved = templating.resolve(node.config, self._vars())
            config = nt.parse_config(resolved)
        except (templating.TemplateProblem, ValidationError) as exc:
            msg = str(exc) if isinstance(exc, templating.TemplateProblem) else "; ".join(
                e["msg"] for e in exc.errors())  # fmt: skip
            err = permanent("BAD_SETTINGS", msg)
            self._fail_run(self._record_failure(step, err, new_attempt=True) and step, err)
        if "@" not in config.approver:
            err = permanent("APPROVER_MISSING", f"“{config.approver}” isn't an email address, so nobody can be asked.")
            self._fail_run(self._record_failure(step, err, new_attempt=True) and step, err)
        a = approvals.create(self.db, self.run, step, node.id, config, tester_email=self.tester_email)
        step.status = StepStatus.waiting
        step.attempts = 1
        step.input = _mask(resolved)
        step.output = {"decision": "pending", "approver": a.approver_email, "backup": a.backup_email,
                       "expires_at": a.expires_at.isoformat(), "approval_id": str(a.id)}  # fmt: skip
        wake = approvals.next_wake(a)
        step.next_attempt_at = wake
        self._park(RunStatus.waiting, wake)

    # -- loops --

    def _loop(self, loop_node: Node) -> None:
        nt = NODE_TYPES[loop_node.type]
        step = self._steps().get((loop_node.id, -1)) or self._new_step(loop_node)
        try:
            config = nt.parse_config(templating.resolve(loop_node.config, self._vars()))
        except (templating.TemplateProblem, ValidationError) as exc:
            err = permanent("BAD_SETTINGS", str(exc))
            self._fail_run(self._record_failure(step, err, new_attempt=True) and step, err)
        items = config.items
        if isinstance(items, dict):
            items = list(items.values())
        if not isinstance(items, list):
            err = permanent(
                "LOOP_NOT_A_LIST", f"“List to loop over” must be a list, but it was {type(items).__name__}."
            )
            self._fail_run(self._record_failure(step, err, new_attempt=True) and step, err)
        total = len(items)
        items = items[: config.max_items]
        step.input = {"items": len(items), "total_in_list": total}
        step.attempts = max(step.attempts, 1)
        self.db.commit()

        body_entries = self.graph.next_nodes(loop_node.id, "each")
        results = []
        for index, item in enumerate(items):
            results.append(self._loop_item(loop_node, body_entries, index, item, len(items)))
            self._lease()
            self.db.commit()

        failed = [r for r in results if r["status"] != "succeeded"]
        output = {
            "total": len(items),
            "succeeded": len(items) - len(failed),
            "failed": len(failed),
            "skipped_over_limit": max(total - len(items), 0),
            "results": results,
        }
        step = self._steps()[(loop_node.id, -1)]
        step.status = StepStatus.succeeded
        step.output = output
        step.handle = "done"
        step.finished_at = clock.now()
        step.duration_ms = int((step.finished_at - step.started_at).total_seconds() * 1000)
        if failed:
            self.run.needs_attention = True
            self.run.attention_reason = (
                f"{len(failed)} of {len(items)} items failed in “{step.node_name}”. The other items went through."
            )
        self._save_output(loop_node.id, output)
        self._advance_frontier(loop_node.id, "done")
        self.db.commit()

    def _loop_item(self, loop_node: Node, entries: list[str], index: int, item: Any, total: int) -> dict:
        extra = {"item": item, "loop": {"index": index, "number": index + 1, "total": total}}
        local_steps: dict[str, Any] = {}
        queue = list(entries)
        visited: set[str] = set()
        while queue:
            nid = queue.pop(0)
            if nid in visited:
                continue
            visited.add(nid)
            node = self.graph.nodes[nid]
            extra["steps"] = {**(self.run.context or {}).get("steps", {}), **local_steps}
            existing = self._steps().get((nid, index))
            if existing and existing.status == StepStatus.succeeded:  # done before a restart: never redo
                local_steps[nid] = existing.output
                queue.extend(self.graph.next_nodes(nid, existing.handle))
                continue
            outcome, retries = self._attempt(node, existing, item_index=index, extra_vars=extra)
            step = self._steps()[(nid, index)]
            while isinstance(outcome, StepError) and outcome.kind == "retryable" and step.attempts <= retries:
                wait = LOOP_RETRY_SECONDS[min(step.attempts - 1, len(LOOP_RETRY_SECONDS) - 1)]
                step.attempt_log[-1].wait_seconds = wait
                self.db.commit()
                _sleep(wait)
                outcome, retries = self._attempt(node, step, item_index=index, extra_vars=extra)
                step = self._steps()[(nid, index)]
            self.db.commit()
            if isinstance(outcome, StepError):
                if outcome.kind == "unknown":
                    step.status = StepStatus.unknown
                    self.db.commit()
                return {"index": index, "status": "unknown" if outcome.kind == "unknown" else "failed",
                        "step": step.node_name, "error": outcome.to_dict()}  # fmt: skip
            local_steps[nid] = outcome.output
            queue.extend(self.graph.next_nodes(nid, outcome.handle))
        return {"index": index, "status": "succeeded"}

    # -- endings with problems --

    def _fail_run(self, step: StepRun | None, err: StepError) -> None:
        run = self.run
        run.status = RunStatus.failed
        run.error = {**err.to_dict(), "step": step.node_name if step else None,
                     "node_id": step.node_id if step else None}  # fmt: skip
        run.needs_attention = True
        run.attention_reason = f"{step.node_name if step else 'Run'}: {err.message}"[:300]
        run.finished_at = clock.now()
        run.next_wake_at = None
        if self.workflow:
            self.workflow.last_run_at = run.finished_at
        self.db.commit()
        _queue_alert(run)
        raise _Stop

    def _unknown_run(self, step: StepRun, err: StepError) -> None:
        run = self.run
        step.status = StepStatus.unknown
        run.status = RunStatus.unknown
        run.error = {**err.to_dict(), "step": step.node_name, "node_id": step.node_id}
        run.needs_attention = True
        run.attention_reason = f"{step.node_name}: outcome unknown. Check before retrying."[:300]
        run.finished_at = clock.now()
        run.next_wake_at = None
        self.db.commit()
        _queue_alert(run)
        raise _Stop


# ---- helpers --------------------------------------------------------------------------


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _mask(value: Any, key: str = "") -> Any:
    """Hide secrets in what we store about a step's input (research doc §5: never write secrets to logs)."""
    if any(w in key.lower() for w in SECRET_WORDS):
        return "••••"
    if isinstance(value, dict):
        if "key" in value and "value" in value and any(w in str(value["key"]).lower() for w in SECRET_WORDS):
            return {**value, "value": "••••"}
        return {k: _mask(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return value


def _schedule_wake(run_id: uuid.UUID, wake_at) -> None:
    from app.worker.celery_app import celery_app
    from app.worker.tasks import advance_run

    if celery_app.conf.task_always_eager:
        return  # tests drive time themselves through sweep()
    delay = max((wake_at - clock.now()).total_seconds(), 0)
    # Short waits get a timed task; long ones rely on the sweeper (Redis timers aren't durable for days).
    if delay <= 3000:
        advance_run.apply_async((str(run_id),), countdown=delay + 0.5)


def _queue_alert(run: Run) -> None:
    if run.is_test:
        return
    from app.worker.tasks import send_run_alert

    send_run_alert.delay(str(run.id))


def admin_emails(db: Session, workspace_id: uuid.UUID) -> list[str]:
    from app.models import MembershipStatus, Role

    return list(
        db.scalars(
            select(User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.workspace_id == workspace_id,
                Membership.role == Role.admin,
                Membership.status == MembershipStatus.active,
            )
        )
    )
