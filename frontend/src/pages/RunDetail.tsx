import { useState } from "react";
import { AlertTriangle, ArrowRight, Ban, Check, ChevronDown, RefreshCcw, Sparkles, Wand2, Workflow } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge, Button, IconTile } from "@/components/ui";
import { FormError } from "@/components/forms";
import { Json, RunStatusBadge, StatusIcon, TRIGGER_LABEL, ago, duration, until } from "@/components/run";
import { api, TERMINAL, type Explanation, type RunDetail as Run, type RunSummary, type StepRecord } from "@/lib/api";
import { handleLabel } from "@/lib/handles";
import { runStory } from "@/lib/story";
import { Term } from "@/components/Term";
import { useViewMode } from "@/lib/viewMode";
import { formatDateTime } from "@/lib/format";
import { useNodeTypes, useRun, useWs } from "@/lib/queries";
import { FlowCanvas, type StepStatus } from "@/components/canvas";

const RANK: Record<string, number> = { failed: 6, unknown: 5, retrying: 4, running: 3, waiting: 2, succeeded: 1, skipped: 0 };

/** One colour per box: a loop body step that failed for any item shows as failed. */
export function statusByNode(steps: StepRecord[]): Record<string, StepStatus> {
  const out: Record<string, StepStatus> = {};
  for (const s of steps) {
    const cur = out[s.node_id];
    if (!cur || (RANK[s.status] ?? 0) > (RANK[cur] ?? 0)) out[s.node_id] = s.status;
  }
  return out;
}

const KIND_HELP = {
  retryable: "Temporary problem. FlowPilot retries these automatically.",
  permanent: "Won't fix itself by retrying. Change the data or the step, then replay.",
  unknown: "This step may or may not have done its work. Check the other system before replaying.",
};

function StepCard({ step, open, onToggle }: { step: StepRecord; open: boolean; onToggle: () => void }) {
  const mode = useViewMode();
  const [tab, setTab] = useState<"output" | "input" | "attempts">(step.error ? "attempts" : "output");
  const failed = ["failed", "unknown"].includes(step.status);
  return (
    <div className={`step ${step.status} ${open ? "open" : ""}`} data-node={step.node_id}>
      <button className="stepHead" onClick={onToggle} aria-expanded={open}>
        <span className="stepDot">
          <StatusIcon status={step.status} />
        </span>
        <div>
          <b>
            {step.name}
            {step.item_index !== null && <span className="itemTag">item {step.item_index + 1}</span>}
          </b>
          <span>
            {step.status === "retrying" && step.next_attempt_at
              ? `Retrying in ${until(step.next_attempt_at)} (attempt ${step.attempts.length + 1})`
              : step.status === "waiting" && step.next_attempt_at
                ? `Waiting until ${formatDateTime(step.next_attempt_at)}`
                : step.handle && step.handle !== "next"
                  ? `Went down “${handleLabel(step.handle)}”`
                  : step.attempts.length > 1
                    ? `${step.attempts.length} attempts`
                    : step.node_type.replace(/^\w+\./, "").replace(/_/g, " ")}
          </span>
        </div>
        <small>{duration(step.duration_ms)}</small>
        <ChevronDown className="chev" />
      </button>
      {step.status === "succeeded" && <AiStepSummary step={step} />}
      {failed && step.error && (
        <div className="stepError">
          <code>{step.error.code}</code>
          <p>{step.error.message}</p>
          <small>{KIND_HELP[step.error.kind]}</small>
        </div>
      )}
      {open && (
        <div className="stepBody">
          <div className="tabs small">
            {(mode === "advanced" ? (["output", "input", "attempts"] as const) : (["output", "attempts"] as const)).map((t) => (
              <button key={t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>
                {t === "output" ? "Output" : t === "input" ? "Settings used" : `Attempts (${step.attempts.length})`}
              </button>
            ))}
          </div>
          {tab === "output" && <Json value={step.output} />}
          {tab === "input" && <Json value={step.input} />}
          {tab === "attempts" && (
            <ol className="attemptList">
              {step.attempts.length === 0 && <li>No attempts recorded (this step completes without sending anything).</li>}
              {step.attempts.map((a) => (
                <li key={a.number} className={a.status}>
                  <b>Attempt {a.number}</b> · {a.status} · {formatDateTime(a.started_at)}
                  {a.error && <p>{a.error.message}</p>}
                  {a.wait_seconds ? <small>Waited {duration(a.wait_seconds * 1000)} before the next attempt</small> : null}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}


function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "(empty)";
  return typeof v === "string" ? v : JSON.stringify(v);
}

/** What an AI step decided, readable without opening the JSON (research UC-01: class badge and confidence). */
function AiStepSummary({ step }: { step: StepRecord }) {
  const o = (step.output ?? {}) as Record<string, unknown>;
  if (step.node_type === "ai.classify" && o.label !== undefined) {
    const conf = Number(o.confidence ?? 0);
    return (
      <div className="aiResult">
        <Badge tone={o.needs_review ? "warning" : "info"}>{String(o.label ?? "No label")}</Badge>
        <span className={`confidence ${conf >= 85 ? "high" : conf >= Number(o.threshold ?? 70) ? "ok" : "low"}`}><Term name="confidence">{conf}% sure</Term></span>
        {o.urgency === "high" && <Badge tone="error">Urgent</Badge>}
        {o.needs_review ? <small>Below {String(o.threshold)}%: sent to Needs review instead of guessing.</small> : null}
        {o.reason ? <p>{String(o.reason)}</p> : null}
      </div>
    );
  }
  if (step.node_type === "ai.summarize" && typeof o.summary === "string") {
    const original = String((step.input as Record<string, unknown> | null)?.text ?? "");
    return (
      <div className="aiResult sideBySide">
        <div>
          <label>Original</label>
          <p>{original.length > 600 ? original.slice(0, 600) + "…" : original}</p>
        </div>
        <div>
          <label>AI summary{o.detected_language ? ` · from ${String(o.detected_language)}` : ""}</label>
          <p>{o.summary}</p>
          {Array.isArray(o.bullets) && o.bullets.length > 0 && (
            <ul>
              {(o.bullets as string[]).map((b) => (
                <li key={b}>{b}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
    );
  }
  if (step.node_type === "ai.extract" && o.fields && typeof o.fields === "object") {
    const conf = (o.confidence ?? {}) as Record<string, number>;
    const missing = (o.missing ?? []) as string[];
    return (
      <div className="aiResult">
        <table className="extractTable">
          <tbody>
            {Object.entries(o.fields as Record<string, unknown>).map(([k, v]) => (
              <tr key={k} className={missing.includes(k) ? "missing" : ""}>
                <th>{k}</th>
                <td>{missing.includes(k) ? "Not found" : show(v)}</td>
                <td>{missing.includes(k) ? "" : `${conf[k] ?? 0}%`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return null;
}

function valueText(v: unknown): string {
  if (Array.isArray(v)) return v.map((p) => (p && typeof p === "object" ? Object.values(p).join(" → ") : String(p))).join(", ");
  return show(v);
}

/** “Why did this fail?”: FlowPilot AI's plain-language cause and fix; a suggested change applies only on a click. */
function ExplainPanel({ run }: { run: Run }) {
  const { base, canEdit } = useWs();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [confirming, setConfirming] = useState(false);
  const explain = useMutation({
    mutationFn: (refresh: boolean) => api<Explanation>(`${base}/runs/${run.short_id}/explain`, { method: "POST", body: { refresh } }),
    onSuccess: (data) => qc.setQueryData(["run", base, run.short_id], (old: Run | undefined) => (old ? { ...old, explanation: data } : old)),
  });
  const apply = useMutation({
    mutationFn: () => api<RunSummary>(`${base}/runs/${run.short_id}/apply-fix`, { method: "POST" }),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["runs"] });
      qc.invalidateQueries({ queryKey: ["run-counts"] });
      qc.invalidateQueries({ queryKey: ["workflow"] });
      navigate(`/runs/${data.short_id}`);
    },
  });
  const ex = explain.data ?? run.explanation;
  const failed = ["failed", "unknown"].includes(run.status) || run.needs_attention;
  if (!failed) return null;

  if (!ex)
    return (
      <div className="aiExplain">
        <div>
          <IconTile>
            <Sparkles />
          </IconTile>
          <span>
            <b>Why did this fail?</b>
            <small>FlowPilot AI reads the failed step and explains it in plain words.</small>
          </span>
        </div>
        {explain.isPending && <p className="aiThinking">Reading the failed step…</p>}
        <FormError error={explain.error} />
        <div>
          <Button onClick={() => explain.mutate(false)} disabled={explain.isPending}>
            <Sparkles /> {explain.isPending ? "Thinking…" : "Explain this failure"}
          </Button>
        </div>
      </div>
    );

  return (
    <div className="aiExplain">
      <div>
        <IconTile>
          <Sparkles />
        </IconTile>
        <span>
          <b>Why did this fail?</b>
          <small>
            {ex.category_label}
            {ex.step ? ` · step “${ex.step.name}”` : ""}
          </small>
        </span>
      </div>
      <h3>What happened</h3>
      <p>{ex.cause}</p>
      <h3>What to do</h3>
      <p>{ex.fix}</p>
      <p className="aiNote">{ex.retry_will_help ? "Replaying with the same input may work once the cause is fixed or has passed." : "Replaying the same input won't help until the cause is fixed."}</p>
      {ex.change && !ex.applied && (
        <div className="fixBox">
          <b>
            Suggested change to “{ex.change.step_name}”: {ex.change.field_label}
          </b>
          <div className="fixDiff">
            <del>{valueText(ex.change.old)}</del>
            <ins>{valueText(ex.change.new)}</ins>
          </div>
          {ex.change.why && <small>{ex.change.why}</small>}
          {canEdit &&
            (confirming ? (
              <div className="fixConfirm">
                <span>
                  {run.is_test || !run.version
                    ? "This changes the step in your draft (nothing is published) and starts a new test run with the same input."
                    : "This publishes a new version with only this change, then replays this run with the same input."}
                </span>
                <Button variant="ghost" onClick={() => setConfirming(false)} disabled={apply.isPending}>
                  Cancel
                </Button>
                <Button onClick={() => apply.mutate()} disabled={apply.isPending}>
                  <Wand2 /> {apply.isPending ? "Applying…" : "Apply and replay"}
                </Button>
              </div>
            ) : (
              <Button onClick={() => setConfirming(true)}>
                <Wand2 /> Apply fix and replay
              </Button>
            ))}
          <FormError error={apply.error} />
        </div>
      )}
      {ex.applied && (
        <p className="aiNote">
          Fix applied by {ex.applied.by}{ex.applied.published ? " and published" : " to the draft"}; replayed as <Link to={`/runs/${ex.applied.new_run}`}>{ex.applied.new_run}</Link>.
        </p>
      )}
      <div>
        <Button variant="ghost" onClick={() => explain.mutate(true)} disabled={explain.isPending}>
          <RefreshCcw /> {explain.isPending ? "Thinking…" : "Explain again"}
        </Button>
      </div>
      <FormError error={explain.error} />
      <small className="aiFoot">FlowPilot AI can be wrong. Nothing changes unless you click.</small>
    </div>
  );
}

export function RunDetail() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { base, canEdit } = useWs();
  const run = useRun(runId);
  const nodeTypes = useNodeTypes();
  const [openSteps, setOpen] = useState<Set<string>>(new Set());

  const action = useMutation({
    mutationFn: (what: "replay" | "cancel" | "dismiss") => api<RunSummary | Run>(`${base}/runs/${runId}/${what}`, { method: "POST" }),
    onSuccess: (data, what) => {
      qc.invalidateQueries({ queryKey: ["run-counts"] });
      qc.invalidateQueries({ queryKey: ["runs"] });
      if (what === "replay") navigate(`/runs/${data.short_id}`);
      else qc.setQueryData(["run", base, runId], data);
    },
  });

  if (run.isLoading) return <p className="emptyNote">Loading run…</p>;
  if (run.isError || !run.data)
    return (
      <div className="emptyState">
        <h3>Run not found</h3>
        <p>It may belong to another workspace, or the link is wrong.</p>
        <Button onClick={() => navigate("/runs")}>Back to runs</Button>
      </div>
    );

  const r = run.data;
  const finished = TERMINAL.includes(r.status);
  const toggle = (id: string) => {
    const next = new Set(openSteps);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setOpen(next);
  };

  return (
    <>
      <div className="runHeader">
        <Button variant="ghost" onClick={() => navigate("/runs")}>
          <ArrowRight className="back" /> Runs
        </Button>
        <div>
          <h1>
            <Link to={`/workflows/${r.workflow_id}`}>{r.workflow_name}</Link>
          </h1>
          <code>{r.short_id}</code>
          {r.is_test && <span className="testTag">TEST</span>}
          {r.version && <span className="metaTag">v{r.version}</span>}
          {r.replay_of && (
            <span className="metaTag">
              replay of <Link to={`/runs/${r.replay_of}`}>{r.replay_of}</Link>
            </span>
          )}
        </div>
        <RunStatusBadge status={r.status} />
        <span>
          {TRIGGER_LABEL[r.trigger_type] ?? r.trigger_type} · {duration(r.duration_ms)} · {formatDateTime(r.created_at)}
        </span>
        {canEdit && !finished && (
          <Button variant="secondary" onClick={() => action.mutate("cancel")} disabled={action.isPending}>
            <Ban /> Cancel
          </Button>
        )}
        {canEdit && finished && (
          <Button variant="secondary" onClick={() => action.mutate("replay")} disabled={action.isPending}>
            <RefreshCcw /> Replay
          </Button>
        )}
      </div>
      <FormError error={action.error} />

      {r.needs_attention && (
        <div className="attentionBanner">
          <AlertTriangle />
          <div>
            <b>{r.status === "unknown" ? <Term name="unknown outcome">Check before replaying</Term> : <Term name="needs attention">Needs attention</Term>}</b>
            <p>{r.attention_reason}</p>
          </div>
          {canEdit && (
            <div className="bannerActions">
              <Button variant="ghost" onClick={() => action.mutate("dismiss")}>
                <Check /> Mark handled
              </Button>
              <Button onClick={() => action.mutate("replay")}>
                <RefreshCcw /> Replay with same input
              </Button>
            </div>
          )}
        </div>
      )}

      <section className="panel runStory" aria-label="What happened">
        <h3>What happened</h3>
        <ol>
          {runStory(r).map((l, i) => (
            <li key={i} className={l.tone}>
              {l.text}
            </li>
          ))}
        </ol>
      </section>

      {nodeTypes.data && r.definition?.nodes?.length > 0 && (
        <section className="runCanvas" aria-label="Workflow map for this run">
          <FlowCanvas
            def={r.definition}
            types={Object.fromEntries(nodeTypes.data.map((t) => [t.type, t]))}
            status={statusByNode(r.steps)}
            onSelect={(id) => {
              if (!id) return;
              const ids = r.steps.filter((s) => s.node_id === id).map((s) => s.id);
              setOpen(new Set([...openSteps, ...ids]));
              document.querySelector(`[data-node="${CSS.escape(id)}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
            }}
          />
        </section>
      )}

      <div className="runDetail">
        <section className="runTimeline">
          <div className="liveLine">
            {!finished ? (
              <Badge tone={run.live ? "success" : "neutral"}>
                <span className="pulse" /> {run.live ? "Live" : "Checking every few seconds"}
              </Badge>
            ) : (
              <Badge>Finished {ago(r.finished_at)}</Badge>
            )}
            <span>All times in IST</span>
          </div>
          {r.steps.map((s) => (
            <StepCard key={s.id} step={s} open={openSteps.has(s.id)} onToggle={() => toggle(s.id)} />
          ))}
          {r.status === "queued" && <p className="emptyNote">Waiting for a worker to pick this run up…</p>}
        </section>
        <section className="runInspector">
          <ExplainPanel run={r} />
          <article className="panel logPanel">
            <div className="panelHead padded">
              <div>
                <h3>Trigger data</h3>
                <p>Exactly what started this run. Replays use the same data.</p>
              </div>
              <Workflow />
            </div>
            <Json value={r.input} />
          </article>
        </section>
      </div>
    </>
  );
}
