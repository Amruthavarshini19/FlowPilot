import { useState } from "react";
import { Activity, AlertTriangle, ArrowRight, Check, History, LayoutTemplate, ShieldCheck, Sparkles, Workflow } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Badge, Button, IconTile } from "@/components/ui";
import { RunStatusBadge, TRIGGER_LABEL, WorkflowStatusBadge, ago, duration } from "@/components/run";
import { api, type Stats, type Workspace } from "@/lib/api";
import { firstName, formatDateTime, formatNumber, greeting } from "@/lib/format";
import { useStats, useTemplates, useWs } from "@/lib/queries";
import { useMe } from "@/lib/session";

function change(now: number, before: number, unit = "%"): string {
  if (!before) return now ? "New this period" : "No runs yet";
  const diff = unit === "%" ? ((now - before) / before) * 100 : now - before;
  const arrow = diff > 0 ? "↑" : diff < 0 ? "↓" : "→";
  return `${arrow} ${Math.abs(Math.round(diff * 10) / 10)}${unit === "%" ? "%" : " pts"} vs previous period`;
}

function Chart({ series }: { series: Stats["series"] }) {
  const W = 680;
  const H = 190;
  const max = Math.max(4, ...series.map((d) => d.runs));
  const step = series.length > 1 ? W / (series.length - 1) : W;
  const pts = series.map((d, i) => [i * step, H - (d.runs / max) * (H - 12)] as const);
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const ticks = [max, Math.round((max * 2) / 3), Math.round(max / 3), 0];
  const labelEvery = Math.ceil(series.length / 8);
  return (
    <div className="chart">
      <div className="yLabels">
        {ticks.map((t, i) => (
          <span key={i}>{formatNumber(t)}</span>
        ))}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label="Runs per day">
        <defs>
          <linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity=".35" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path className="area" d={`${line} L${W},${H} L0,${H}Z`} />
        <path className="line" d={line} />
        {pts.map(([x, y], i) => (
          <circle key={i} cx={x} cy={y} r={3} className={series[i].failed ? "dotFailed" : "dotOk"}>
            <title>{`${series[i].label}: ${series[i].runs} runs, ${series[i].failed} failed`}</title>
          </circle>
        ))}
      </svg>
      <div className="xLabels">
        {series.map((d, i) => (
          <span key={d.date}>{i % labelEvery === 0 || i === series.length - 1 ? d.label : ""}</span>
        ))}
      </div>
    </div>
  );
}

function GettingStarted({ goals }: { goals: string[] }) {
  const navigate = useNavigate();
  const templates = useTemplates();
  const suggested = (templates.data ?? []).filter((t) => !goals.length || t.goals.some((g) => goals.includes(g))).slice(0, 3);
  return (
    <article className="panel gettingStarted">
      <div className="panelHead">
        <div>
          <h3>Start with a template</h3>
          <p>Picked for what you said you want to automate. Each one runs for real once you publish it.</p>
        </div>
        <Button variant="ghost" onClick={() => navigate("/templates")}>
          All templates <ArrowRight />
        </Button>
      </div>
      <div className="suggestGrid">
        {suggested.map((t) => (
          <button key={t.key} className="suggestCard" onClick={() => navigate(`/templates?open=${t.key}`)}>
            <IconTile>
              <LayoutTemplate />
            </IconTile>
            <b>{t.name}</b>
            <small>{t.description}</small>
            <span className="metaTag">{t.apps.join(" · ")}</span>
          </button>
        ))}
      </div>
    </article>
  );
}

function Stat({ label, value, note, icon, tone }: { label: string; value: string; note: string; icon: React.ReactNode; tone?: string }) {
  return (
    <article className="statCard">
      <div>
        <span>{label}</span>
        <IconTile>{icon}</IconTile>
      </div>
      <strong>{value}</strong>
      <small className={tone}>{note}</small>
    </article>
  );
}

type Checklist = { steps: Array<{ key: string; label: string; hint: string; link: string; done: boolean }>; done: number; total: number };

/** First steps, ticked from what has really happened in the workspace. Hides itself when done or dismissed. */
function FirstSteps() {
  const { base, ws } = useWs();
  const id = ws?.id ?? "";
  const navigate = useNavigate();
  const key = `fp_checklist_hidden:${id}`;
  const [hidden, setHidden] = useState(() => {
    try {
      return localStorage.getItem(key) === "1";
    } catch {
      return false;
    }
  });
  const q = useQuery({ queryKey: ["getting-started", base], queryFn: () => api<Checklist>(`${base}/getting-started`), enabled: !!base && !hidden });
  const c = q.data;
  if (hidden || !c || c.done === c.total) return null;
  const next = c.steps.find((s) => !s.done);
  return (
    <article className="panel firstSteps">
      <div className="panelHead">
        <div>
          <h3>Get FlowPilot working for you</h3>
          <p>
            {c.done} of {c.total} done. Each step ticks itself when it really happens.
          </p>
        </div>
        <Button
          variant="ghost"
          onClick={() => {
            try {
              localStorage.setItem(key, "1");
            } catch {
              /* ignore */
            }
            setHidden(true);
          }}
        >
          Hide
        </Button>
      </div>
      <div className="stepsBar" aria-hidden="true">
        <i style={{ width: `${(c.done / c.total) * 100}%` }} />
      </div>
      <ol className="firstStepList">
        {c.steps.map((st) => (
          <li key={st.key} className={st.done ? "done" : st === next ? "next" : ""}>
            <span className="tick">{st.done ? <Check /> : null}</span>
            <div>
              <b>{st.label}</b>
              <small>{st.hint}</small>
            </div>
            {!st.done && (
              <Button variant={st === next ? "primary" : "ghost"} onClick={() => navigate(st.link)}>
                {st === next ? "Start" : "Open"} <ArrowRight />
              </Button>
            )}
          </li>
        ))}
      </ol>
    </article>
  );
}

export function Dashboard() {
  const navigate = useNavigate();
  const { data: me } = useMe();
  const { base } = useWs();
  const [days, setDays] = useState<7 | 30>(7);
  const stats = useStats(days);
  const ws = useQuery({ queryKey: ["workspace", base], queryFn: () => api<Workspace>(base), enabled: !!base });
  const s = stats.data;

  return (
    <>
      <div className="pageHeading">
        <div>
          <Badge>{formatDateTime(new Date()).toUpperCase()}</Badge>
          <h1>
            {greeting()}, {firstName(me?.user.name ?? "")}
          </h1>
          <p>Here's how your automations are doing.</p>
        </div>
        <Button variant="secondary" onClick={() => setDays(days === 7 ? 30 : 7)}>
          <History /> Last {days} days
        </Button>
      </div>

      <FirstSteps />
      {s && s.total_workflows === 0 && <GettingStarted goals={ws.data?.goals ?? []} />}

      <div className="statGrid">
        <Stat label={`Runs, last ${days} days`} value={s ? formatNumber(s.runs.total) : "–"} note={s ? change(s.runs.total, s.previous.total) : ""} icon={<Activity />} />
        <Stat
          label="Success rate"
          value={s?.runs.success_rate != null ? `${s.runs.success_rate}%` : "–"}
          note={s?.runs.success_rate != null && s.previous.success_rate != null ? change(s.runs.success_rate, s.previous.success_rate, "pts") : `${s?.runs.succeeded ?? 0} succeeded, ${s?.runs.failed ?? 0} failed`}
          icon={<ShieldCheck />}
        />
        <Stat label="Needs attention" value={s ? String(s.needs_attention) : "–"} note={s?.needs_attention ? "Replay or dismiss them" : "All clear"} icon={<AlertTriangle />} tone={s?.needs_attention ? "bad" : ""} />
        <Stat label="Live workflows" value={s ? String(s.active_workflows) : "–"} note={s ? `${s.total_workflows} in total` : ""} icon={<Workflow />} />
      </div>
      {s && s.impact.tasks > 0 && (
        <article className="panel impactBanner">
          <Sparkles />
          <div>
            <b>
              FlowPilot did {formatNumber(s.impact.tasks)} tasks for you in the last {days} days, about{" "}
              {s.impact.hours_saved >= 1 ? `${s.impact.hours_saved} hours` : `${s.impact.minutes_saved} minutes`} of work.
            </b>
            <small>{s.impact.how}</small>
          </div>
        </article>
      )}

      <div className="dashboardGrid">
        <article className="panel chartPanel">
          <div className="panelHead">
            <div>
              <h3>Runs over time</h3>
              <p>Last {days} days · live runs only · IST dates</p>
            </div>
            <Badge tone="success">
              <span className="pulse" /> Live
            </Badge>
          </div>
          {s ? <Chart series={s.series} /> : <p className="emptyNote">Loading…</p>}
        </article>
        <article className="panel attention">
          <div className="panelHead">
            <div>
              <h3>Needs attention</h3>
              <p>Runs that need a decision</p>
            </div>
            <Badge tone={s?.needs_attention ? "error" : "success"}>{s?.needs_attention ?? 0}</Badge>
          </div>
          {s?.attention.length === 0 && <p className="emptyNote">Nothing needs attention. Failed runs show up here right away.</p>}
          {s?.attention.map((r) => (
            <button key={r.id} onClick={() => navigate(`/runs/${r.short_id}`)}>
              <span className={r.status === "unknown" ? "unknown" : "errorDot"}>
                <AlertTriangle />
              </span>
              <div>
                <b>{r.workflow_name}</b>
                <small>
                  {r.attention_reason} · {ago(r.created_at)}
                </small>
              </div>
              <Sparkles />
              <em>Open</em>
            </button>
          ))}
          <Button variant="ghost" onClick={() => navigate("/runs?tab=attention")}>
            View all <ArrowRight />
          </Button>
        </article>
      </div>

      {s && s.by_workflow.length > 0 && (
        <article className="panel recent byWorkflow">
          <div className="panelHead">
            <div>
              <h3>By workflow</h3>
              <p>
                Last {days} days · live runs · typical run {s.duration.median_seconds != null ? duration(s.duration.median_seconds * 1000) : "–"}, slowest 5%{" "}
                {s.duration.p95_seconds != null ? `over ${duration(s.duration.p95_seconds * 1000)}` : "–"}
                {s.ai_calls > 0 ? ` · ${formatNumber(s.ai_calls)} FlowPilot AI decisions` : ""}
              </p>
            </div>
          </div>
          <table>
            <thead>
              <tr>
                <th>Workflow</th>
                <th>Runs</th>
                <th>Success</th>
                <th>Typical time</th>
                <th>Last run</th>
              </tr>
            </thead>
            <tbody>
              {s.by_workflow.map((w) => (
                <tr key={w.id} onClick={() => navigate(`/runs?workflow=${w.id}`)} className="clickable">
                  <td>
                    <b>{w.name}</b> {w.status !== "active" && <WorkflowStatusBadge status={w.status} />}
                  </td>
                  <td>{formatNumber(w.runs)}</td>
                  <td className={w.failed ? "bad" : ""}>{w.success_rate != null ? `${w.success_rate}%` : "–"}{w.failed ? ` · ${w.failed} failed` : ""}</td>
                  <td>{w.median_seconds != null ? duration(w.median_seconds * 1000) : "–"}</td>
                  <td>{ago(w.last_run_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </article>
      )}

      <article className="panel recent">
        <div className="panelHead">
          <div>
            <h3>Recent runs</h3>
            <p>Live and test activity in this workspace</p>
          </div>
          <Button variant="ghost" onClick={() => navigate("/runs")}>
            View all <ArrowRight />
          </Button>
        </div>
        {s?.recent.length === 0 ? (
          <p className="emptyNote">No runs yet. Publish a workflow or press Test run to see the first one here.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Workflow</th>
                <th>Run</th>
                <th>Status</th>
                <th>Trigger</th>
                <th>Duration</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody>
              {s?.recent.map((r) => (
                <tr key={r.id} onClick={() => navigate(`/runs/${r.short_id}`)}>
                  <td>
                    <IconTile>
                      <Workflow />
                    </IconTile>
                    <b>{r.workflow_name}</b>
                  </td>
                  <td>
                    <code>{r.short_id}</code>
                    {r.is_test && <span className="testTag">TEST</span>}
                  </td>
                  <td>
                    <RunStatusBadge status={r.status} />
                  </td>
                  <td>{TRIGGER_LABEL[r.trigger_type] ?? r.trigger_type}</td>
                  <td>{duration(r.duration_ms)}</td>
                  <td>{ago(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </article>
    </>
  );
}
