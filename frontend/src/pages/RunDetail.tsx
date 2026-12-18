import { useState } from "react";
import { AlertTriangle, ArrowRight, Ban, Check, ChevronDown, RefreshCcw, Sparkles, Workflow } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge, Button, IconTile } from "@/components/ui";
import { FormError } from "@/components/forms";
import { HANDLE_LABEL, Json, RunStatusBadge, StatusIcon, TRIGGER_LABEL, ago, duration, until } from "@/components/run";
import { api, TERMINAL, type RunDetail as Run, type RunSummary, type StepRecord } from "@/lib/api";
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
                  ? `Went down “${HANDLE_LABEL[step.handle] ?? step.handle}”`
                  : step.attempts.length > 1
                    ? `${step.attempts.length} attempts`
                    : step.node_type.replace(/^\w+\./, "").replace(/_/g, " ")}
          </span>
        </div>
        <small>{duration(step.duration_ms)}</small>
        <ChevronDown className="chev" />
      </button>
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
            {(["output", "input", "attempts"] as const).map((t) => (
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
            <b>{r.status === "unknown" ? "Check before replaying" : "Needs attention"}</b>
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
          <div className="aiExplain muted">
            <div>
              <IconTile>
                <Sparkles />
              </IconTile>
              <span>
                <b>Why did this fail?</b>
                <small>Plain-language explanations from FlowPilot AI arrive in Phase 5.</small>
              </span>
              <span className="soon">Soon</span>
            </div>
          </div>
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
