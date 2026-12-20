"""The Monday-morning summary email for admins (research doc journey C: review usage; §5 alerts without spam).

One email per workspace per week, only when something happened. It says how the week went, what still
needs someone, which workflows were busiest, what FlowPilot did and how much of the plan is used.
"""

import html
import logging
from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redis import get_redis
from app.engine import clock
from app.engine.executor import admin_emails
from app.models import Run, RunStatus, Workflow, Workspace
from app.services import email, plans
from app.services.impact import impact

log = logging.getLogger(__name__)
BAD = [RunStatus.failed, RunStatus.unknown, RunStatus.timed_out]


def _week(db: Session, ws: Workspace, start, end) -> dict:
    row = db.execute(select(func.count(), func.sum(case((Run.status == RunStatus.succeeded, 1), else_=0)),
                            func.sum(case((Run.status.in_(BAD), 1), else_=0)))
                     .where(Run.workspace_id == ws.id, Run.is_test.is_(False), Run.created_at >= start,
                            Run.created_at < end)).one()  # fmt: skip
    total, ok, bad = int(row[0] or 0), int(row[1] or 0), int(row[2] or 0)
    return {"runs": total, "ok": ok, "bad": bad, "rate": round(100 * ok / (ok + bad), 1) if ok + bad else None}


def build(db: Session, ws: Workspace) -> dict | None:
    end = clock.now()
    start = end - timedelta(days=7)
    this, prev = _week(db, ws, start, end), _week(db, ws, start - timedelta(days=7), start)
    attention = db.execute(select(Run, Workflow.name).join(Workflow, Workflow.id == Run.workflow_id)
                           .where(Run.workspace_id == ws.id, Run.is_test.is_(False), Run.needs_attention.is_(True))
                           .order_by(Run.created_at.desc()).limit(5)).all()  # fmt: skip
    if this["runs"] == 0 and not attention:
        return None  # nothing happened: no email
    busiest = db.execute(select(Workflow.name, func.count(Run.id),
                                func.sum(case((Run.status.in_(BAD), 1), else_=0)))
                         .join(Run, Run.workflow_id == Workflow.id)
                         .where(Run.workspace_id == ws.id, Run.is_test.is_(False), Run.created_at >= start)
                         .group_by(Workflow.name).order_by(func.count(Run.id).desc()).limit(5)).all()  # fmt: skip
    return {"ws": ws, "this": this, "prev": prev, "attention": attention, "busiest": busiest,
            "impact": impact(db, ws.id, start), "usage": plans.usage(db, ws), "start": start, "end": end}  # fmt: skip


def render(d: dict) -> tuple[str, str, str]:
    ws, t, p, app = d["ws"], d["this"], d["prev"], get_settings().frontend_url.rstrip("/")
    change = ""
    if p["runs"]:
        diff = round(100 * (t["runs"] - p["runs"]) / p["runs"])
        change = f" ({'+' if diff >= 0 else ''}{diff}% on the week before)"
    rate = f"{t['rate']}% succeeded" if t["rate"] is not None else "none finished yet"
    lines = [f"{t['runs']:,} live runs this week{change}, {rate}."]
    imp = d["impact"]
    if imp["tasks"]:
        lines.append(f"FlowPilot did {imp['tasks']:,} tasks for you, about {imp['hours_saved']} hours of work.")
    if d["attention"]:
        lines.append(f"{len(d['attention'])} run(s) still need someone to look at them:")
        lines += [f"  • {name}: {r.attention_reason or r.status.value} ({app}/runs/{r.short_id})"
                  for r, name in d["attention"]]  # fmt: skip
    else:
        lines.append("Nothing is waiting for anyone. 👍")
    if d["busiest"]:
        lines.append("Busiest workflows:")
        lines += [f"  • {n}: {c:,} runs" + (f", {b} failed" if b else "") for n, c, b in d["busiest"]]
    m = d["usage"]["meters"]["runs"]
    lines.append(f"Plan: {d['usage']['plan']['label']}, {m['used']:,} of {m['limit']:,} runs used this month.")
    subject = f"{ws.name}: your week on FlowPilot ({t['runs']:,} runs, {rate})"
    text = (
        "\n".join(lines) + f"\n\nOpen FlowPilot: {app}/dashboard\nTurn these emails off in Settings → Failure alerts.\n"
    )
    body = "".join(f"<p style='margin:0 0 10px'>{html.escape(x)}</p>" if not x.startswith("  •")
                   else f"<p style='margin:0 0 6px 14px'>{html.escape(x.strip())}</p>" for x in lines)  # fmt: skip
    html_out = (f"<div style='font-family:system-ui,sans-serif;font-size:14px;line-height:1.5;color:#1a0f2e'>"
                f"<h2 style='margin:0 0 12px'>Your week on FlowPilot</h2>{body}"
                f"<p><a href='{app}/dashboard' style='background:#7a2e6f;color:#fff;padding:10px 16px;border-radius:8px;"
                f"text-decoration:none'>Open the dashboard</a></p>"
                f"<p style='color:#777;font-size:12px'>Turn these emails off in Settings → Failure alerts.</p></div>")  # fmt: skip
    return subject, text, html_out


def send_for(db: Session, ws: Workspace, to: list[str] | None = None, *, force: bool = False) -> bool:
    if not force and not (ws.alert_settings or {}).get("weekly_summary", True):
        return False
    d = build(db, ws)
    if d is None:
        return False
    recipients = to or admin_emails(db, ws.id)
    if not recipients:
        return False
    if not force:
        key = f"weekly:{ws.id}:{clock.now().strftime('%G-W%V')}"
        if not get_redis().set(key, "1", nx=True, ex=8 * 24 * 3600):
            return False  # already sent this week
    subject, text, html_out = render(d)
    email.queue(email.OutgoingEmail(to=", ".join(recipients), subject=subject, text=text, html=html_out))
    return True


def send_all(db: Session) -> int:
    sent = 0
    for ws in db.scalars(select(Workspace)):
        try:
            sent += send_for(db, ws)
        except Exception:  # noqa: BLE001 - one workspace's problem mustn't stop the others
            log.exception("Weekly summary failed for %s", ws.id)
    return sent
